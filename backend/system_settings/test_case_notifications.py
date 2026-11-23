from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from projects.models import Project, Version
from system_settings.models import SystemSetting
from testcases.models import TestCase as Case
from utils.case_notifications import (
    EVENT_LABELS, notification_preferences, send_case_notification,
    send_grouped_case_notification,
)


@override_settings(FRONTEND_URL='http://example.test:5173')
class CaseNotificationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='manager', password='password', role='admin',
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.member = User.objects.create_user(
            username='member', password='password', role='tester',
        )
        self.member.must_change_password = False
        self.member.save(update_fields=['must_change_password'])
        self.project = Project.objects.create(name='智能焊接系统', owner=self.admin)
        self.project.members.add(self.member)
        self.version = Version.objects.create(
            project=self.project, name='v1.0.10-客户端自测',
            category=Version.Category.DEV_LIBRARY,
        )
        self.case = Case.objects.create(
            project=self.project, version=self.version,
            title='未授权APP 升级', module='平板授权认证',
            created_by=self.admin, updated_by=self.admin,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)
        SystemSetting.objects.create(
            key='feishu_webhook',
            value='https://open.feishu.cn/open-apis/bot/v2/hook/test',
        )

    @patch('utils.case_notifications.requests.post')
    def test_scoped_status_message_brackets_values_and_links_id(self, post):
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(
            self.admin, 'status', case=self.case,
            old_status='pending', new_status='pass',
        )
        self.assertEqual(post.call_count, 1)
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]', body)
        self.assertIn('用户 [manager]', body)
        self.assertIn(f'[[{self.case.pk}](http://example.test:5173/testcases/{self.case.pk})]', body)
        self.assertIn('[平板授权认证]', body)
        self.assertIn('[PEND-待执行] 修改为 [PASS-通过]', body)

    @patch('utils.case_notifications.requests.post')
    def test_existing_creation_notification_keeps_case_title(self, post):
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(self.admin, 'create', case=self.case)
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]', body)
        self.assertIn('[未授权APP 升级]', body)

    @patch('utils.case_notifications.requests.post')
    def test_disabling_an_event_suppresses_only_that_event(self, post):
        values = {key: True for key in EVENT_LABELS}
        values['status'] = False
        response = self.client.post(
            '/api/system/settings/notification-types/', values, format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(notification_preferences()['status'])
        send_case_notification(
            self.admin, 'status', case=self.case,
            old_status='pending', new_status='pass',
        )
        post.assert_not_called()
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(self.admin, 'edit', case=self.case)
        post.assert_called_once()

    def test_preferences_are_admin_only_and_validate_all_keys(self):
        response = self.client.get('/api/system/settings/notification-types/')
        self.assertEqual(response.data, {key: True for key in EVENT_LABELS})
        invalid = self.client.post(
            '/api/system/settings/notification-types/', {'status': False}, format='json',
        )
        self.assertEqual(invalid.status_code, 400)
        self.client.force_authenticate(user=self.member)
        self.assertEqual(
            self.client.get('/api/system/settings/notification-types/').status_code, 403,
        )
        self.assertEqual(
            self.client.post(
                '/api/system/settings/update_setting/',
                {'key': 'notification_event_preferences', 'value': '{}'}, format='json',
            ).status_code, 403,
        )

    @patch('utils.case_notifications.requests.post')
    def test_batch_messages_group_modules_and_keep_version_scope(self, post):
        post.return_value.json.return_value = {'code': 0}
        second = Case.objects.create(
            project=self.project, version=self.version,
            title='第二条', module='平板授权认证',
        )
        third = Case.objects.create(
            project=self.project, version=self.version,
            title='第三条', module='设备连接',
        )
        send_grouped_case_notification(self.admin, 'delete', [self.case, second, third])
        self.assertEqual(post.call_count, 1)
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[平板授权认证（共 2 条）、设备连接（共 1 条）]', body)
        self.assertIn('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]', body)

    @patch('utils.case_notifications.requests.post')
    def test_real_status_and_comment_actions_send_formatted_notifications(self, post):
        post.return_value.json.return_value = {'code': 0}
        response = self.client.patch(
            f'/api/testcases/{self.case.pk}/', {'status': 'pass'}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            '/api/comments/',
            {'test_case': self.case.pk, 'content': '这是成员备注'},
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(post.call_count, 2)
        status_body = post.call_args_list[0].kwargs['json']['card']['elements'][0]['text']['content']
        comment_body = post.call_args_list[1].kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[PEND-待执行] 修改为 [PASS-通过]', status_body)
        self.assertIn('备注内容：[这是成员备注]', comment_body)

    @patch('utils.case_notifications.requests.post')
    def test_batch_delete_and_export_emit_real_module_totals(self, post):
        post.return_value.json.return_value = {'code': 0}
        second = Case.objects.create(
            project=self.project, version=self.version,
            title='第二条', module='设备连接',
        )
        response = self.client.get(
            '/api/testcases/export/', {'ids': f'{self.case.pk},{second.pk}', 'export_format': 'csv'},
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            '/api/testcases/batch-delete/',
            {'ids': [self.case.pk, second.pk]}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(post.call_count, 2)
        for call in post.call_args_list:
            body = call.kwargs['json']['card']['elements'][0]['text']['content']
            self.assertIn('[平板授权认证（共 1 条）、设备连接（共 1 条）]', body)

    @patch('utils.case_notifications.requests.post')
    def test_csv_import_sends_one_notification_with_actual_module_count(self, post):
        post.return_value.json.return_value = {'code': 0}
        uploaded = SimpleUploadedFile(
            'cases.csv',
            '模块名称,用例标题\n设备连接,新用例一\n设备连接,新用例二\n'.encode('utf-8-sig'),
            content_type='text/csv',
        )
        response = self.client.post(
            '/api/testcases/import/',
            {'file': uploaded, 'project_id': self.project.pk, 'version_id': self.version.pk},
            format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['imported'], 2)
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[设备连接（共 2 条）]', body)

    @patch('utils.case_notifications.requests.post')
    def test_assignment_message_lists_all_recipients_once(self, post):
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(
            self.admin, 'assign', project=self.project, version=self.version,
            cases=[self.case.pk, 999], assignees=[self.admin, self.member],
        )
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[2 条]', body)
        self.assertIn('[manager、member]', body)

    @patch('utils.case_notifications.requests.post')
    def test_batch_update_uses_new_module_in_edit_message(self, post):
        post.return_value.json.return_value = {'code': 0}
        response = self.client.post(
            '/api/testcases/batch-update/',
            {'ids': [self.case.pk], 'data': {'module': '设备连接'}},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('模块名称为 [设备连接]', body)

    @patch('utils.case_notifications.requests.post')
    def test_grouping_never_combines_baseline_and_execution_versions(self, post):
        post.return_value.json.return_value = {'code': 0}
        baseline = Version.objects.create(
            project=self.project, name='v1.0.10-客户端自测',
            category=Version.Category.TEST_LIBRARY,
        )
        baseline_case = Case.objects.create(
            project=self.project, version=baseline,
            title='基线用例', module='设备连接',
        )
        send_grouped_case_notification(self.admin, 'export', [self.case, baseline_case])
        self.assertEqual(post.call_count, 2)
        bodies = [
            call.kwargs['json']['card']['elements'][0]['text']['content']
            for call in post.call_args_list
        ]
        self.assertTrue(any('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]' in body for body in bodies))
        self.assertTrue(any('[智能焊接系统 · 基线库 · v1.0.10-客户端自测]' in body for body in bodies))
