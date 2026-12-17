from base64 import b64decode
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test import override_settings
from django.core.management import call_command
from unittest.mock import patch
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from projects.models import Project, Version
from testcases.models import TestCase as Case, TestCaseAttachment, TestCaseComment, TestCaseLog
from .models import ExternalAPIKey, ExternalChangeEvent, ExternalRateBucket, ExternalRequestAudit


class ExternalAuthTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(username='external_admin', password='safe-password')
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.visible = Project.objects.create(name='visible', owner=self.admin)
        self.hidden = Project.objects.create(name='hidden', owner=self.admin)

    def test_external_projects_require_a_service_key(self):
        response = APIClient().get('/api/external/v1/projects')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'authentication_failed')

    def test_key_lists_only_whitelisted_projects_and_jwt_is_rejected(self):
        key, token = ExternalAPIKey.issue(name='report', projects=[self.visible], created_by=self.admin)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        response = client.get('/api/external/v1/projects')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['id'] for item in response.json()['data']], [self.visible.id])
        self.assertEqual(response['Cache-Control'], 'no-store')
        key.refresh_from_db()
        self.assertIsNotNone(key.last_used_at)
        self.assertNotIn(token, str(response.json()))

        jwt = str(RefreshToken.for_user(self.admin).access_token)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {jwt}')
        self.assertEqual(client.get('/api/external/v1/projects').status_code, 401)

    def test_inactive_and_expired_keys_are_rejected(self):
        from django.utils import timezone
        from datetime import timedelta
        key, token = ExternalAPIKey.issue(name='report', projects=[self.visible], created_by=self.admin)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        key.is_active = False
        key.save(update_fields=['is_active'])
        self.assertEqual(client.get('/api/external/v1/projects').status_code, 401)
        key.is_active = True
        key.expires_at = timezone.now() - timedelta(seconds=1)
        key.save(update_fields=['is_active', 'expires_at'])
        self.assertEqual(client.get('/api/external/v1/projects').status_code, 401)

    def test_admin_can_issue_and_rotate_key_but_ordinary_user_cannot(self):
        client = APIClient()
        member = get_user_model().objects.create_user(username='external_member', password='safe-password')
        client.force_authenticate(user=member)
        payload = {'name': 'report', 'project_ids': [self.visible.id]}
        self.assertEqual(client.post('/api/external-admin/v1/keys', payload, format='json').status_code, 403)
        client.force_authenticate(user=self.admin)
        issued = client.post('/api/external-admin/v1/keys', payload, format='json')
        self.assertEqual(issued.status_code, 201, issued.data)
        token = issued.json()['token']
        key_id = issued.json()['id']
        self.assertTrue(token.startswith('tcm_'))
        self.assertNotIn('key_hash', issued.json())
        self.assertNotIn('token', client.get('/api/external-admin/v1/keys').json()['data'][0])

        rotated = client.post(f'/api/external-admin/v1/keys/{key_id}/rotate')
        self.assertEqual(rotated.status_code, 200)
        self.assertNotEqual(rotated.json()['token'], token)
        self.assertEqual(rotated.json()['prefix'], rotated.json()['token'][:20])
        service = APIClient()
        service.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(service.get('/api/external/v1/projects').status_code, 401)
        client.post(f'/api/external-admin/v1/keys/{key_id}/deactivate')
        service.credentials(HTTP_AUTHORIZATION=f"Bearer {rotated.json()['token']}")
        self.assertEqual(service.get('/api/external/v1/projects').status_code, 401)

    def test_admin_can_delete_key_and_revoke_access_without_erasing_audit(self):
        key, token = ExternalAPIKey.issue(name='report', projects=[self.visible], created_by=self.admin)
        admin_path = f'/api/external-admin/v1/keys/{key.id}'
        service = APIClient()
        service.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        response = service.get('/api/external/v1/projects')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(service.delete(admin_path).status_code, 401)

        client = APIClient()
        member = get_user_model().objects.create_user(username='key_member', password='safe-password')
        member.must_change_password = False
        member.save(update_fields=['must_change_password'])
        client.force_authenticate(user=member)
        self.assertEqual(client.delete(admin_path).status_code, 403)
        self.assertTrue(ExternalAPIKey.objects.filter(pk=key.pk).exists())

        client.force_authenticate(user=self.admin)
        self.assertEqual(client.delete(admin_path).status_code, 204)
        self.assertEqual(client.delete(admin_path).status_code, 404)
        self.assertEqual(client.get('/api/external-admin/v1/keys').json()['data'], [])
        self.assertEqual(service.get('/api/external/v1/projects').status_code, 401)
        self.assertFalse(ExternalRateBucket.objects.filter(key_id=key.pk).exists())
        self.assertTrue(ExternalRequestAudit.objects.filter(request_id=response['X-Request-ID'], key_prefix=key.prefix).exists())

    @override_settings(EXTERNAL_API_RATE_LIMIT_PER_MINUTE=2)
    def test_rate_limit_and_audit_do_not_record_token_or_body(self):
        _, token = ExternalAPIKey.issue(name='limited', projects=[self.visible], created_by=self.admin)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(client.get('/api/external/v1/projects').status_code, 200)
        self.assertEqual(client.get('/api/external/v1/projects').status_code, 200)
        blocked = client.get('/api/external/v1/projects')
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.json()['error']['code'], 'rate_limited')
        self.assertIn('Retry-After', blocked)
        self.assertEqual(ExternalRequestAudit.objects.count(), 3)
        self.assertNotIn(token, str(list(ExternalRequestAudit.objects.values())))


class ExternalReadTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_superuser(username='read_admin', password='safe-password')
        self.assignee = user_model.objects.create_user(username='zhang', password='safe-password')
        self.project = Project.objects.create(name='智能焊接系统', owner=self.admin)
        self.other = Project.objects.create(name='其他项目', owner=self.admin)
        self.dev = Version.objects.create(project=self.project, category='dev_library', name='v2.0.0')
        self.base = Version.objects.create(project=self.project, category='case_library', name='v2.0.0')
        self.other_version = Version.objects.create(project=self.other, category='dev_library', name='v2.0.0')
        self.long_steps = '执行步骤\n' * 900
        self.passed = Case.objects.create(project=self.project, version=self.dev, title='通过用例', steps=self.long_steps,
                                          status='pass', priority='P1', assigned_to=self.assignee, created_by=self.admin)
        self.pending = Case.objects.create(project=self.project, version=self.dev, title='待执行用例',
                                           status='pending', assigned_to=self.assignee, created_by=self.admin)
        self.unassigned = Case.objects.create(project=self.project, version=self.dev, title='未分配', status='na', created_by=self.admin)
        self.baseline = Case.objects.create(project=self.project, version=self.base, title='基线用例', created_by=self.admin)
        self.unversioned = Case.objects.create(project=self.project, title='未归版本', created_by=self.admin)
        self.foreign = Case.objects.create(project=self.other, version=self.other_version, title='外部项目', created_by=self.admin)
        self.comment = TestCaseComment.objects.create(test_case=self.passed, author=self.admin, content='执行说明')
        self.log = TestCaseLog.objects.create(test_case=self.passed, operator=self.admin, action='Update', content='已更新')
        _, token = ExternalAPIKey.issue(name='report', projects=[self.project], created_by=self.admin)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.scope = f'/api/external/v1/projects/{self.project.id}/libraries/dev_library/versions/{self.dev.id}'

    def test_project_types_and_version_discovery(self):
        types = self.client.get(f'/api/external/v1/projects/{self.project.id}/case-types')
        self.assertEqual(types.status_code, 200)
        self.assertTrue(any(row['code'] == 'functional' for row in types.json()['data']))
        versions = self.client.get(f'/api/external/v1/projects/{self.project.id}/libraries/dev_library/versions')
        self.assertEqual(versions.status_code, 200)
        self.assertEqual([row['id'] for row in versions.json()['data']], [self.dev.id])
        self.assertEqual(versions.json()['data'][0]['testcase_count'], 3)

    def test_project_and_library_queries_keep_project_scope(self):
        root = '/api/external/v1'
        project_path = f'{root}/projects/{self.project.id}'
        self.project.members.add(self.assignee)
        project = self.client.get(project_path)
        self.assertEqual(project.status_code, 200)
        self.assertEqual(project.json()['data']['owner']['id'], self.admin.id)
        members = self.client.get(project_path + '/members').json()['data']
        self.assertEqual(members, [{'id': self.assignee.id, 'display_name': self.assignee.username}])
        self.assertEqual(self.client.get(f'{root}/projects/{self.other.id}/members').status_code, 403)
        projects = self.client.get(f'{root}/projects', {'name': '焊接', 'status': 'active'}).json()['data']
        self.assertEqual([row['id'] for row in projects], [self.project.id])

        types = self.client.get(f'{root}/case-types').json()['data']
        self.assertTrue(types)
        self.assertEqual({row['project_id'] for row in types}, {self.project.id})
        detail = self.client.get(f'{project_path}/case-types/{types[0]["id"]}').json()['data']
        self.assertEqual(detail, types[0])
        self.assertEqual(self.client.get(self.scope).json()['data']['testcase_count'], 3)
        self.assertEqual(self.client.get(self.scope.replace('dev_library', 'case_library')).status_code, 404)
        versions = self.client.get(f'{root}/versions', {'name': 'v2.0', 'status': 'planned'}).json()['data']
        self.assertEqual({row['id'] for row in versions}, {self.dev.id, self.base.id})
        self.assertEqual({row['project_name'] for row in versions}, {self.project.name})
        self.assertEqual(self.client.get(f'{root}/versions', {'project_id': self.other.id}).status_code, 403)
        self.assertEqual(self.client.post(project_path, {'name': 'Forbidden'}, format='json').status_code, 405)
        self.assertEqual(self.client.get(f'{root}/library-totals').json()['data'], {
            'total': 5, 'case_library': 1, 'dev_library': 3, 'unversioned': 1,
        })
        self.assertEqual(self.client.get(f'{project_path}/unversioned/testcases/{self.unversioned.id}').json()['data']['id'], self.unversioned.id)

    def test_case_queries_filter_titles_and_report_assignment_by_module(self):
        self.passed.module = '焊接'
        self.passed.test_item = '起弧'
        self.passed.save(update_fields=['module', 'test_item'])
        cases = self.client.get(self.scope + '/testcases', {'title': '通过', 'test_item': '起弧'}).json()['data']
        self.assertEqual([case['id'] for case in cases], [self.passed.id])
        rows = self.client.get(self.scope + '/module-statistics').json()['data']
        module = next(row for row in rows if row['module'] == '焊接')
        self.assertEqual((module['total'], module['assigned'], module['pass']), (1, 1, 1))
        self.assertEqual(module['assignees'], [{'id': self.assignee.id, 'display_name': self.assignee.username}])

    def test_attachment_queries_require_case_scope_and_return_bounded_chunks(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            content = b'attachment-test'
            attachment = TestCaseAttachment.objects.create(
                test_case=self.passed, name='notes.txt', size=len(content),
                file=SimpleUploadedFile('notes.txt', content),
            )
            path = self.scope + f'/testcases/{self.passed.id}/attachments'
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            metadata = response.json()['data'][0]
            self.assertEqual((metadata['id'], metadata['size']), (attachment.id, len(content)))
            self.assertNotIn('file', metadata)
            self.assertNotIn('file_url', metadata)

            read = f'{path}/{attachment.id}/content'
            first = self.client.get(read, {'limit': 4}).json()['data']
            self.assertEqual(first['next_offset'], 4)
            second = self.client.get(read, {'offset': first['next_offset']}).json()['data']
            self.assertIsNone(second['next_offset'])
            self.assertEqual(b64decode(first['content_base64']) + b64decode(second['content_base64']), content)
            self.assertEqual(self.client.get(read, {'limit': 32769}).status_code, 400)
            foreign_case = read.replace(f'/testcases/{self.passed.id}/', f'/testcases/{self.pending.id}/')
            self.assertEqual(self.client.get(foreign_case).status_code, 404)
            foreign_version = read.replace(self.scope, f'/api/external/v1/projects/{self.other.id}/libraries/dev_library/versions/{self.other_version.id}')
            self.assertEqual(self.client.get(foreign_version).status_code, 403)

    def test_version_count_does_not_expose_cases_from_another_project(self):
        _, token = ExternalAPIKey.issue(name='other-report', projects=[self.other], created_by=self.admin)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        Version.objects.filter(pk=self.dev.pk).update(project=self.other, name='moved-version')
        versions = client.get(f'/api/external/v1/projects/{self.other.id}/libraries/dev_library/versions')
        self.assertEqual(versions.status_code, 200)
        moved = next(row for row in versions.json()['data'] if row['id'] == self.dev.id)
        self.assertEqual(moved['testcase_count'], 0)
        cases = client.get(f'/api/external/v1/projects/{self.other.id}/libraries/dev_library/versions/{self.dev.id}/testcases')
        self.assertEqual(cases.json()['data'], [])

    def test_internal_api_rejects_moving_nonempty_version_to_another_project(self):
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        internal = APIClient()
        internal.force_authenticate(user=self.admin)
        response = internal.patch(f'/api/versions/{self.dev.id}/', {'project': self.other.id, 'name': 'moved-version'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.dev.refresh_from_db()
        self.assertEqual(self.dev.project_id, self.project.id)

    def test_complete_cases_are_scoped_and_never_truncated(self):
        response = self.client.get(self.scope + '/testcases')
        self.assertEqual(response.status_code, 200)
        rows = response.json()['data']
        self.assertEqual({row['id'] for row in rows}, {self.passed.id, self.pending.id, self.unassigned.id})
        passed = next(row for row in rows if row['id'] == self.passed.id)
        self.assertEqual(passed['steps'], self.long_steps)
        self.assertEqual(passed['project_name'], '智能焊接系统')
        self.assertEqual(passed['library'], 'dev_library')
        self.assertEqual(passed['version_name'], 'v2.0.0')
        self.assertEqual(passed['assignee'], {'id': self.assignee.id, 'display_name': 'zhang'})
        self.assertNotIn('attachments', passed)
        self.assertNotIn('file_url', str(passed))
        self.assertEqual(self.client.get(self.scope + f'/testcases/{self.baseline.id}').status_code, 404)
        self.assertEqual(self.client.get(self.scope + f'/testcases/{self.foreign.id}').status_code, 404)

    def test_cross_project_version_and_library_are_blocked(self):
        foreign_path = f'/api/external/v1/projects/{self.other.id}/libraries/dev_library/versions/{self.other_version.id}/testcases'
        self.assertEqual(self.client.get(foreign_path).status_code, 403)
        wrong_version = f'/api/external/v1/projects/{self.project.id}/libraries/dev_library/versions/{self.base.id}/testcases'
        self.assertEqual(self.client.get(wrong_version).status_code, 404)
        self.assertEqual(self.client.get(self.scope.replace('dev_library', 'bad_library') + '/testcases').status_code, 400)
        unknown = self.client.get('/api/external/v1/not-a-real-endpoint')
        self.assertEqual(unknown.status_code, 404)
        self.assertTrue(unknown['Content-Type'].startswith('application/json'))
        self.assertEqual(unknown.json()['error']['code'], 'resource_not_found')

    def test_comments_logs_and_unversioned_are_scoped(self):
        comments = self.client.get(self.scope + '/comments')
        self.assertEqual(comments.status_code, 200)
        self.assertEqual(comments.json()['data'][0]['testcase_id'], self.passed.id)
        logs = self.client.get(self.scope + '/logs')
        self.assertEqual(logs.status_code, 200)
        self.assertEqual(logs.json()['data'][0]['content'], '已更新')
        self.assertEqual(self.client.get(self.scope + f'/comments?testcase_id={self.baseline.id}').status_code, 404)
        unversioned = self.client.get(f'/api/external/v1/projects/{self.project.id}/unversioned/testcases')
        self.assertEqual(unversioned.status_code, 200)
        self.assertEqual([row['id'] for row in unversioned.json()['data']], [self.unversioned.id])
        self.assertIsNone(unversioned.json()['data'][0]['library'])

    def test_assignee_summary_and_execution_state_filters(self):
        response = self.client.get(self.scope + '/assignee-summary')
        self.assertEqual(response.status_code, 200)
        groups = {row['assignee']['id'] if row['assignee'] else None: row for row in response.json()['data']}
        mine = groups[self.assignee.id]
        self.assertEqual((mine['total'], mine['pass'], mine['pending'], mine['completed']), (2, 1, 1, 1))
        self.assertEqual(mine['completion_rate'], 0.5)
        self.assertEqual(mine['pass_rate'], 1.0)
        self.assertEqual(groups[None]['na'], 1)
        pending = self.client.get(self.scope + f'/testcases?assignee_id={self.assignee.id}&execution_state=pending')
        self.assertEqual([row['id'] for row in pending.json()['data']], [self.pending.id])
        base_scope = f'/api/external/v1/projects/{self.project.id}/libraries/case_library/versions/{self.base.id}'
        self.assertEqual(self.client.get(base_scope + '/assignee-summary').status_code, 400)
        self.assertEqual(self.client.get(base_scope + '/assignee-summary').json()['error']['code'],
                         'unsupported_library_for_assignee_summary')

    def test_rejects_unknown_filters_and_paginates_all_cases(self):
        self.assertEqual(self.client.get(self.scope + '/testcases?unknown=x').status_code, 400)
        self.assertEqual(self.client.get(self.scope + '/testcases?status=bogus').status_code, 400)
        seen = []
        cursor = None
        while True:
            response = self.client.get(self.scope + '/testcases', {'page_size': 1, **({'cursor': cursor} if cursor else {})})
            self.assertEqual(response.status_code, 200)
            seen.extend(row['id'] for row in response.json()['data'])
            cursor = response.json()['next_cursor']
            if not cursor:
                break
        self.assertEqual(seen, sorted([self.passed.id, self.pending.id, self.unassigned.id]))

    def test_version_rename_does_not_invalidate_list_cursor(self):
        first = self.client.get(self.scope + '/testcases', {'page_size': 1})
        self.assertIsNotNone(first.json()['next_cursor'])
        self.dev.name = 'renamed-version'
        self.dev.save(update_fields=['name'])
        continued = self.client.get(self.scope + '/testcases', {'page_size': 1, 'cursor': first.json()['next_cursor']})
        self.assertEqual(continued.status_code, 200)

    def test_statistics_and_method_restriction(self):
        stats = self.client.get(self.scope + '/statistics?group_by=status')
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.json()['total'], 3)
        self.assertEqual(stats.json()['data']['pass'], 1)
        self.assertEqual(self.client.post(self.scope + '/testcases', {}, format='json').status_code, 405)
        self.assertEqual(self.client.head(self.scope + '/testcases').status_code, 405)
        self.assertEqual(self.client.options(self.scope + '/testcases').status_code, 405)


class ExternalSyncTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(username='sync_admin', password='safe-password')
        self.project = Project.objects.create(name='sync project', owner=self.admin)
        self.dev = Version.objects.create(project=self.project, category='dev_library', name='v1')
        self.dev2 = Version.objects.create(project=self.project, category='dev_library', name='v2')
        self.case = Case.objects.create(project=self.project, version=self.dev, title='initial', created_by=self.admin)
        self.comment = TestCaseComment.objects.create(test_case=self.case, author=self.admin, content='first')
        self.log = TestCaseLog.objects.create(test_case=self.case, operator=self.admin, action='Create', content='created')
        _, token = ExternalAPIKey.issue(name='sync', projects=[self.project], created_by=self.admin)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.scope = f'/api/external/v1/projects/{self.project.id}/libraries/dev_library/versions/{self.dev.id}'

    def full_sync(self, page_size=1):
        cursor = None
        events = []
        while True:
            params = {'page_size': page_size, **({'cursor': cursor} if cursor else {})}
            response = self.client.get(self.scope + '/sync', params)
            self.assertEqual(response.status_code, 200, response.data)
            body = response.json()
            events.extend(body['data'])
            cursor = body.get('next_cursor')
            if not cursor:
                return events, body['sync_cursor']

    def test_full_sync_paginates_cases_comments_logs_then_delta_upserts(self):
        events, checkpoint = self.full_sync()
        self.assertEqual([(row['entity'], row['id']) for row in events],
                         [('testcase', self.case.id), ('comment', self.comment.id), ('log', self.log.id)])
        self.assertEqual(events[0]['data']['title'], 'initial')
        self.assertNotIn('attachments', str(events))
        self.case.title = 'changed'
        self.case.save()
        self.comment.content = 'edited'
        self.comment.save()
        delta = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 1})
        self.assertEqual(delta.status_code, 200, delta.data)
        all_events = list(delta.json()['data'])
        cursor = delta.json().get('next_cursor')
        while cursor:
            delta = self.client.get(self.scope + '/sync', {'cursor': cursor, 'page_size': 1})
            all_events.extend(delta.json()['data'])
            cursor = delta.json().get('next_cursor')
        self.assertTrue(any(row['entity'] == 'testcase' and row['data']['title'] == 'changed' for row in all_events))
        self.assertTrue(any(row['entity'] == 'comment' and row['data']['content'] == 'edited' for row in all_events))

    def test_version_rename_keeps_sync_cursor_and_refreshes_case_name(self):
        first = self.client.get(self.scope + '/sync', {'page_size': 1})
        self.assertIsNotNone(first.json()['next_cursor'])
        _, checkpoint = self.full_sync(page_size=10)
        self.dev.name = 'renamed-version'
        self.dev.save(update_fields=['name'])
        resumed = self.client.get(self.scope + '/sync', {'page_size': 1, 'cursor': first.json()['next_cursor']})
        self.assertEqual(resumed.status_code, 200)
        delta = self.client.get(self.scope + '/sync', {'page_size': 10, 'cursor': checkpoint})
        self.assertEqual(delta.status_code, 200)
        self.assertTrue(any(row['entity'] == 'testcase' and row['data']['version_name'] == 'renamed-version'
                            for row in delta.json()['data']))

    def test_delete_restore_and_move_emit_scope_specific_events(self):
        _, checkpoint = self.full_sync(page_size=10)
        self.case.is_deleted = True
        self.case.save()
        deleted = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertTrue(any(row['entity'] == 'testcase' and row['operation'] == 'delete' for row in deleted.json()['data']))
        checkpoint = deleted.json()['sync_cursor']
        self.case.is_deleted = False
        self.case.save()
        restored = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertTrue(any(row['entity'] == 'testcase' and row['operation'] == 'upsert' for row in restored.json()['data']))
        self.assertTrue(any(row['entity'] == 'comment' and row['operation'] == 'upsert' for row in restored.json()['data']))
        checkpoint = restored.json()['sync_cursor']
        self.case.version = self.dev2
        self.case.save()
        old_scope = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertTrue(any(row['entity'] == 'testcase' and row['operation'] == 'delete' for row in old_scope.json()['data']))
        self.assertTrue(any(row['entity'] == 'comment' and row['operation'] == 'delete' for row in old_scope.json()['data']))
        new_scope = f'/api/external/v1/projects/{self.project.id}/libraries/dev_library/versions/{self.dev2.id}'
        self.assertEqual([row['data']['title'] for row in self.client.get(new_scope + '/sync').json()['data'] if row['entity'] == 'testcase'], ['initial'])

    def test_comment_deletion_and_cursor_scope_binding(self):
        _, checkpoint = self.full_sync(page_size=10)
        self.comment.delete()
        response = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(row['entity'] == 'comment' and row['operation'] == 'delete' for row in response.json()['data']))
        other_scope = f'/api/external/v1/projects/{self.project.id}/libraries/dev_library/versions/{self.dev2.id}'
        self.assertEqual(self.client.get(other_scope + '/sync', {'cursor': checkpoint, 'page_size': 10}).status_code, 400)
        self.assertEqual(self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 2}).status_code, 400)

    @override_settings(EXTERNAL_SYNC_CURSOR_MAX_AGE_SECONDS=-1)
    def test_expired_sync_cursor_requires_full_restart(self):
        checkpoint = self.client.get(self.scope + '/sync', {'page_size': 10}).json()['sync_cursor']
        response = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertEqual(response.status_code, 410)
        self.assertEqual(response.json()['error']['code'], 'sync_cursor_expired')

    def test_cursor_from_newer_database_is_rejected_after_restore(self):
        _, checkpoint = self.full_sync(page_size=10)
        ExternalChangeEvent.objects.all().delete()
        response = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertEqual(response.status_code, 410)
        self.assertEqual(response.json()['error']['code'], 'sync_cursor_expired')

    def test_unversioned_sync_contains_only_unversioned_cases(self):
        unversioned = Case.objects.create(project=self.project, title='no version', created_by=self.admin)
        response = self.client.get(f'/api/external/v1/projects/{self.project.id}/unversioned/sync')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['id'] for row in response.json()['data'] if row['entity'] == 'testcase'], [unversioned.id])

    def test_deleting_version_moves_cases_into_unversioned_change_stream(self):
        unversioned_path = f'/api/external/v1/projects/{self.project.id}/unversioned/sync'
        checkpoint = self.client.get(unversioned_path, {'page_size': 10}).json()['sync_cursor']
        self.dev.delete()
        self.case.refresh_from_db()
        self.assertIsNone(self.case.version_id)
        delta = self.client.get(unversioned_path, {'cursor': checkpoint, 'page_size': 10})
        self.assertEqual(delta.status_code, 200)
        self.assertTrue(any(row['entity'] == 'testcase' and row['data']['id'] == self.case.id
                            for row in delta.json()['data']))

    def test_partial_save_event_uses_persisted_scope(self):
        _, checkpoint = self.full_sync(page_size=10)
        self.case.version = self.dev2
        self.case.status = 'pass'
        self.case.save(update_fields=['status'])
        self.case.refresh_from_db()
        self.assertEqual(self.case.version_id, self.dev.id)
        delta = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertTrue(any(row['entity'] == 'testcase' and row['operation'] == 'upsert'
                            and row['data']['status'] == 'pass' for row in delta.json()['data']))

    def test_username_change_refreshes_embedded_display_names(self):
        member = get_user_model().objects.create_user(username='before_name', password='safe-password')
        self.case.assigned_to = member
        self.case.save()
        comment = TestCaseComment.objects.create(test_case=self.case, author=member, content='member comment')
        log = TestCaseLog.objects.create(test_case=self.case, operator=member, action='Update', content='member log')
        _, checkpoint = self.full_sync(page_size=10)
        member.username = 'after_name'
        member.save(update_fields=['username'])
        delta = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        rows = delta.json()['data']
        self.assertTrue(any(row['entity'] == 'testcase' and row['data']['assignee']['display_name'] == 'after_name' for row in rows))
        self.assertTrue(any(row['entity'] == 'comment' and row['id'] == comment.id and row['data']['author']['display_name'] == 'after_name' for row in rows))
        self.assertTrue(any(row['entity'] == 'log' and row['id'] == log.id and row['data']['operator']['display_name'] == 'after_name' for row in rows))

    def test_user_deletion_refreshes_null_assignee_and_operator(self):
        member = get_user_model().objects.create_user(username='soon_deleted', password='safe-password')
        self.case.assigned_to = member
        self.case.save()
        comment = TestCaseComment.objects.create(test_case=self.case, author=member, content='will delete')
        log = TestCaseLog.objects.create(test_case=self.case, operator=member, action='Update', content='will null')
        _, checkpoint = self.full_sync(page_size=10)
        member.delete()
        delta = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        rows = delta.json()['data']
        self.assertTrue(any(row['entity'] == 'testcase' and row['data']['assignee'] is None for row in rows))
        self.assertTrue(any(row['entity'] == 'log' and row['id'] == log.id and row['data']['operator'] is None for row in rows))
        self.assertTrue(any(row['entity'] == 'comment' and row['id'] == comment.id and row['operation'] == 'delete' for row in rows))

    def test_internal_batch_update_and_delete_are_in_incremental_stream(self):
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        internal = APIClient()
        internal.force_authenticate(user=self.admin)
        _, checkpoint = self.full_sync(page_size=10)
        previous_update_time = self.case.updated_at
        changed = internal.post('/api/testcases/batch-update/',
                                {'ids': [self.case.id], 'data': {'status': 'pass'}}, format='json')
        self.assertEqual(changed.status_code, 200, changed.data)
        self.case.refresh_from_db()
        self.assertGreater(self.case.updated_at, previous_update_time)
        delta = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertTrue(any(row['entity'] == 'testcase' and row['data']['status'] == 'pass'
                            for row in delta.json()['data']))
        self.assertTrue(any(row['entity'] == 'log' for row in delta.json()['data']))
        checkpoint = delta.json()['sync_cursor']
        deleted = internal.post('/api/testcases/batch-delete/', {'ids': [self.case.id]}, format='json')
        self.assertEqual(deleted.status_code, 200, deleted.data)
        delta = self.client.get(self.scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertTrue(any(row['entity'] == 'testcase' and row['operation'] == 'delete'
                            for row in delta.json()['data']))

    def test_copy_from_version_produces_case_and_log_events(self):
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        baseline = Version.objects.create(project=self.project, category='case_library', name='baseline')
        Case.objects.create(project=self.project, version=baseline, title='copy source', created_by=self.admin)
        target_scope = f'/api/external/v1/projects/{self.project.id}/libraries/dev_library/versions/{self.dev2.id}'
        checkpoint = self.client.get(target_scope + '/sync', {'page_size': 10}).json()['sync_cursor']
        internal = APIClient()
        internal.force_authenticate(user=self.admin)
        copied = internal.post('/api/testcases/copy-from-version/', {
            'source_version': baseline.id, 'target_version': self.dev2.id,
            'source_library': 'case_library', 'import_types': ['all'],
        }, format='json')
        self.assertEqual(copied.status_code, 200, copied.data)
        delta = self.client.get(target_scope + '/sync', {'cursor': checkpoint, 'page_size': 10})
        self.assertEqual(delta.status_code, 200)
        self.assertTrue(any(row['entity'] == 'testcase' and row['data']['title'] == 'copy source'
                            for row in delta.json()['data']))
        self.assertTrue(any(row['entity'] == 'log' for row in delta.json()['data']))


class ExternalSchemaTests(TestCase):
    def test_external_schema_contains_only_external_read_routes(self):
        response = APIClient().get('/api/external/schema/', {'format': 'json'})
        self.assertEqual(response.status_code, 200)
        paths = response.json()['paths']
        self.assertIn('/api/external/v1/projects', paths)
        self.assertIn('/api/external/v1/versions', paths)
        self.assertIn('/api/external/v1/projects/{project_id}/members', paths)
        self.assertTrue(any(path.endswith('/attachments/{attachment_id}/content') for path in paths))
        self.assertTrue(all(set(operations) == {'get'} for operations in paths.values()))
        self.assertTrue(any('assignee-summary' in path for path in paths))
        self.assertFalse(any(path.startswith('/api/testcases') for path in paths))

    def test_schema_describes_case_fields_filters_sync_errors_and_examples(self):
        schema = APIClient().get('/api/external/schema/', {'format': 'json'}).json()
        case_path = '/api/external/v1/projects/{project_id}/libraries/{library}/versions/{version_id}/testcases'
        case_get = schema['paths'][case_path]['get']
        self.assertIn('status', {item['name'] for item in case_get['parameters']})
        response_ref = case_get['responses']['200']['content']['application/json']['schema']['$ref']
        response_schema = schema['components']['schemas'][response_ref.rsplit('/', 1)[-1]]
        case_ref = response_schema['properties']['data']['items']['$ref']
        self.assertIn('steps', schema['components']['schemas'][case_ref.rsplit('/', 1)[-1]]['properties'])
        self.assertIn('examples', case_get['responses']['200']['content']['application/json'])
        sync_get = schema['paths'][case_path.replace('testcases', 'sync')]['get']
        self.assertIn('410', sync_get['responses'])


class ExternalEventAtomicityTests(TestCase):
    def test_case_write_rolls_back_if_change_event_cannot_be_written(self):
        admin = get_user_model().objects.create_superuser(username='atomic_admin', password='safe-password')
        project = Project.objects.create(name='atomic project', owner=admin)
        with patch('external_api.change_events.publish', side_effect=RuntimeError('event storage unavailable')):
            with self.assertRaises(RuntimeError):
                Case.objects.create(project=project, title='must not persist', created_by=admin)
        self.assertFalse(Case.objects.filter(title='must not persist').exists())

    def test_user_rename_rolls_back_if_dependent_events_fail(self):
        admin = get_user_model().objects.create_superuser(username='owner', password='safe-password')
        member = get_user_model().objects.create_user(username='old_name', password='safe-password')
        project = Project.objects.create(name='atomic project', owner=admin)
        Case.objects.create(project=project, title='dependent', assigned_to=member, created_by=admin)
        member.username = 'new_name'
        with patch('external_api.change_events.publish_case', side_effect=RuntimeError('event failure')):
            with self.assertRaises(RuntimeError):
                member.save(update_fields=['username'])
        member.refresh_from_db()
        self.assertEqual(member.username, 'old_name')

    def test_version_rename_rolls_back_if_dependent_events_fail(self):
        admin = get_user_model().objects.create_superuser(username='version_owner', password='safe-password')
        project = Project.objects.create(name='atomic project', owner=admin)
        version = Version.objects.create(project=project, category='dev_library', name='old_name')
        Case.objects.create(project=project, version=version, title='dependent', created_by=admin)
        version.name = 'new_name'
        with patch('external_api.change_events.publish_case', side_effect=RuntimeError('event failure')):
            with self.assertRaises(RuntimeError):
                version.save(update_fields=['name'])
        version.refresh_from_db()
        self.assertEqual(version.name, 'old_name')


class ExternalRetentionTests(TestCase):
    def test_cleanup_prunes_old_rows_and_expires_cursor_with_missing_events(self):
        from datetime import timedelta
        from django.utils import timezone

        admin = get_user_model().objects.create_superuser(username='retention_admin', password='safe-password')
        project = Project.objects.create(name='retention project', owner=admin)
        version = Version.objects.create(project=project, category='dev_library', name='v1')
        Case.objects.create(project=project, version=version, title='case', created_by=admin)
        key, token = ExternalAPIKey.issue(name='retention', projects=[project], created_by=admin)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        path = f'/api/external/v1/projects/{project.id}/libraries/dev_library/versions/{version.id}/sync'
        checkpoint = client.get(path, {'page_size': 10}).json()['sync_cursor']
        old = timezone.now() - timedelta(days=40)
        event = ExternalChangeEvent.objects.create(project_id=project.id, library='dev_library', version_id=version.id,
                                                    entity='testcase', entity_id=999, operation='delete', occurred_at=old)
        ExternalRequestAudit.objects.create(key_prefix=key.prefix, request_id='req_old', path=path, method='GET',
                                            status_code=200, elapsed_ms=1, created_at=timezone.now() - timedelta(days=100))
        ExternalRateBucket.objects.create(key=key, minute=old, count=1)
        call_command('cleanup_external_api')
        self.assertFalse(ExternalChangeEvent.objects.filter(pk=event.pk).exists())
        from django.apps import apps
        self.assertEqual(apps.get_model('external_api', 'ExternalEventRetention').objects.get(pk=1).floor_event_id, event.pk)
        self.assertFalse(ExternalRequestAudit.objects.filter(request_id='req_old').exists())
        self.assertFalse(ExternalRateBucket.objects.filter(minute=old).exists())
        response = client.get(path, {'cursor': checkpoint, 'page_size': 10})
        self.assertEqual(response.status_code, 410)
        fresh = client.get(path, {'page_size': 10})
        self.assertEqual(fresh.status_code, 200)
        self.assertEqual(client.get(path, {'cursor': fresh.json()['sync_cursor'], 'page_size': 10}).status_code, 200)
