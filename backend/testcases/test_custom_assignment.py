from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.test import TestCase
from rest_framework.test import APIClient

from notifications.models import Notification
from projects.models import Project, Version
from testcases.models import TestCase as Case, TestCaseLog


User = get_user_model()
BASE = '/api/custom-assignments/'


class CustomAssignmentTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = self.user('custom_admin', 'admin', superuser=True)
        self.manager = self.user('custom_manager', 'manager')
        self.tester = self.user('custom_tester', 'tester')
        self.member = self.user('custom_member', 'tester')
        self.outsider = self.user('custom_outsider', 'manager')
        self.project = Project.objects.create(name='焊接项目', owner=self.admin)
        self.project.members.add(self.manager, self.member)
        self.version = Version.objects.create(project=self.project, name='v1', category=Version.Category.DEV_LIBRARY)
        self.baseline = Version.objects.create(project=self.project, name='v1', category=Version.Category.TEST_LIBRARY)
        self.other_project = Project.objects.create(name='其他项目', owner=self.admin)
        self.other_version = Version.objects.create(project=self.other_project, name='v1', category=Version.Category.DEV_LIBRARY)
        self.pending = self.case('轨迹显示用例', '轨迹显示')
        self.reassigned = self.case('焊接控制用例', '焊接控制', owner=self.member)
        self.passed = self.case('已有通过结果', '系统设置', status='pass', owner=self.member)
        self.na = self.case('已有待确定结果', '系统设置', status='na', owner=self.member)
        self.foreign = self.case('其他项目用例', '轨迹显示', project=self.other_project, version=self.other_version)
        self.baseline_case = self.case('基线用例', '轨迹显示', version=self.baseline)
        Notification.objects.all().delete()
        self.client.force_authenticate(user=self.admin)

    @staticmethod
    def user(username, role, superuser=False):
        if superuser:
            user = User.objects.create_superuser(username=username, password='password', role=role)
        else:
            user = User.objects.create_user(username=username, password='password', role=role)
        user.must_change_password = False
        user.save(update_fields=['must_change_password'])
        return user

    def case(self, title, module, status='pending', owner=None, project=None, version=None):
        return Case.objects.create(
            project=project or self.project,
            version=version or self.version,
            title=title,
            module=module,
            priority='P0',
            status=status,
            assigned_to=owner,
            created_by=self.admin,
        )

    def scope(self, **overrides):
        return {'project_id': self.project.pk, 'version_id': self.version.pk, **overrides}

    def selection(self, ids, **overrides):
        return self.scope(**{'user_id': self.manager.pk, 'case_ids': ids, **overrides})

    def test_case_list_is_scoped_paginated_and_pending_by_default(self):
        response = self.client.get(BASE + 'cases/', self.scope(page_size=2))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)
        self.assertSetEqual(
            {row['id'] for row in response.data['results']},
            {self.pending.pk, self.reassigned.pk},
        )
        self.assertSetEqual(
            set(response.data['results'][0]),
            {'id', 'title', 'module', 'priority', 'status', 'assigned_to', 'assigned_to_name', 'updated_at'},
        )
        unassigned = self.client.get(BASE + 'cases/', self.scope(assignee='unassigned'))
        self.assertEqual([row['id'] for row in unassigned.data['results']], [self.pending.pk])
        filtered = self.client.get(BASE + 'cases/', self.scope(include_executed='true', module='系统设置', title='通过'))
        self.assertEqual([row['id'] for row in filtered.data['results']], [self.passed.pk])

    def test_case_list_can_filter_uncategorized_and_search_by_id(self):
        uncategorized = self.case('未分类用例', '')
        response = self.client.get(BASE + 'cases/', self.scope(module='__uncategorized'))
        self.assertEqual([row['id'] for row in response.data['results']], [uncategorized.pk])
        by_id = self.client.get(BASE + 'cases/', self.scope(title=str(self.pending.pk)))
        self.assertEqual([row['id'] for row in by_id.data['results']], [self.pending.pk])

    def test_baseline_and_unauthorized_users_cannot_use_custom_assignment(self):
        baseline = self.client.get(BASE + 'cases/', self.scope(version_id=self.baseline.pk))
        self.assertEqual(baseline.status_code, 400)
        self.client.force_authenticate(user=self.tester)
        self.assertEqual(self.client.get(BASE + 'cases/', self.scope()).status_code, 403)
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.client.get(BASE + 'cases/', self.scope()).status_code, 403)
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.get(BASE + 'cases/', self.scope()).status_code, 200)

    def test_preview_is_read_only_and_describes_selected_cases(self):
        response = self.client.post(BASE + 'preview/', self.selection([self.pending.pk, self.reassigned.pk]), format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['total'], 2)
        self.assertEqual(response.data['new_count'], 1)
        self.assertEqual(response.data['reassigned_count'], 1)
        self.assertEqual(response.data['executed_count'], 0)
        self.assertEqual(response.data['module_count'], 2)
        self.assertTrue(response.data['preview_token'])
        self.pending.refresh_from_db()
        self.assertIsNone(self.pending.assigned_to_id)
        self.assertEqual(TestCaseLog.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_preview_rejects_invalid_scope_recipient_and_selection_without_partial_success(self):
        examples = [
            self.selection([self.pending.pk, self.foreign.pk]),
            self.selection([self.pending.pk, self.baseline_case.pk]),
            self.selection([self.pending.pk, self.pending.pk]),
            self.selection([]),
            self.selection([self.pending.pk], user_id=self.outsider.pk),
            self.selection([self.pending.pk], version_id=self.baseline.pk),
        ]
        for payload in examples:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post(BASE + 'preview/', payload, format='json').status_code, 400)
        self.assertEqual(TestCaseLog.objects.count(), 0)

    def test_confirm_assigns_selected_cases_only_and_keeps_module_data(self):
        preview = self.client.post(BASE + 'preview/', self.selection([self.pending.pk, self.reassigned.pk]), format='json')
        response = self.client.post(BASE + 'confirm/', {'preview_token': preview.data['preview_token']}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['assigned_count'], 2)
        self.pending.refresh_from_db()
        self.reassigned.refresh_from_db()
        self.passed.refresh_from_db()
        self.assertEqual(self.pending.assigned_to_id, self.manager.pk)
        self.assertEqual(self.reassigned.assigned_to_id, self.manager.pk)
        self.assertEqual(self.pending.module, '轨迹显示')
        self.assertEqual(self.reassigned.module, '焊接控制')
        self.assertEqual(self.passed.assigned_to_id, self.member.pk)
        self.assertEqual(TestCaseLog.objects.count(), 2)
        self.assertEqual(Notification.objects.filter(recipient=self.manager).count(), 1)

    def test_completed_cases_require_explicit_visibility_and_reset_confirmation(self):
        payload = self.selection([self.passed.pk, self.na.pk])
        self.assertEqual(self.client.post(BASE + 'preview/', payload, format='json').status_code, 409)
        preview = self.client.post(BASE + 'preview/', {**payload, 'include_executed': True}, format='json')
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data['executed_count'], 2)
        token = preview.data['preview_token']
        blocked = self.client.post(BASE + 'confirm/', {'preview_token': token}, format='json')
        self.assertEqual(blocked.status_code, 400)
        self.passed.refresh_from_db()
        self.assertEqual(self.passed.status, 'pass')
        confirmed = self.client.post(BASE + 'confirm/', {'preview_token': token, 'reset_executed': True}, format='json')
        self.assertEqual(confirmed.status_code, 200)
        self.passed.refresh_from_db()
        self.na.refresh_from_db()
        self.assertEqual(self.passed.status, 'pending')
        self.assertEqual(self.na.status, 'pending')

    def test_confirm_rejects_changed_case_and_invalid_token(self):
        preview = self.client.post(BASE + 'preview/', self.selection([self.pending.pk, self.reassigned.pk]), format='json')
        self.reassigned.status = 'pass'
        self.reassigned.save(update_fields=['status', 'updated_at'])
        response = self.client.post(BASE + 'confirm/', {'preview_token': preview.data['preview_token']}, format='json')
        self.assertEqual(response.status_code, 409)
        self.pending.refresh_from_db()
        self.assertIsNone(self.pending.assigned_to_id)
        self.assertEqual(TestCaseLog.objects.count(), 0)
        self.assertEqual(self.client.post(BASE + 'confirm/', {'preview_token': 'invalid'}, format='json').status_code, 400)

    @patch('testcases.custom_assignment.connection', vendor='sqlite')
    def test_confirm_returns_conflict_and_rolls_back_on_sqlite_lock(self, _sqlite):
        preview = self.client.post(BASE + 'preview/', self.selection([self.pending.pk]), format='json')
        with patch('testcases.custom_assignment.TestCaseLog.objects.bulk_create', side_effect=OperationalError('database is locked')):
            response = self.client.post(BASE + 'confirm/', {'preview_token': preview.data['preview_token']}, format='json')
        self.assertEqual(response.status_code, 409)
        self.pending.refresh_from_db()
        self.assertIsNone(self.pending.assigned_to_id)
        self.assertEqual(TestCaseLog.objects.count(), 0)

    def test_average_preview_and_confirm_split_cases_evenly_in_member_order(self):
        extra = [self.case(f'补充用例 {index}', '轨迹显示') for index in range(3)]
        case_ids = [case.pk for case in [*extra, self.reassigned, self.pending]]
        user_ids = [self.manager.pk, self.member.pk, self.admin.pk]
        payload = self.scope(mode='average', user_ids=user_ids, case_ids=case_ids)

        preview = self.client.post(BASE + 'preview/', payload, format='json')
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data['mode'], 'average')
        self.assertEqual([row['count'] for row in preview.data['distribution']], [2, 2, 1])
        for index, row in enumerate(preview.data['distribution']):
            self.assertEqual(row['user_id'], user_ids[index])
            self.assertEqual(row['case_ids'], sorted(case_ids)[index::3])
        self.pending.refresh_from_db()
        self.assertIsNone(self.pending.assigned_to_id)

        confirmed = self.client.post(BASE + 'confirm/', {'preview_token': preview.data['preview_token']}, format='json')
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(confirmed.data['assigned_count'], 4)
        self.assertEqual(confirmed.data['unchanged_count'], 1)
        for row in preview.data['distribution']:
            self.assertSetEqual(
                set(Case.objects.filter(pk__in=row['case_ids'], assigned_to_id=row['user_id']).values_list('pk', flat=True)),
                set(row['case_ids']),
            )
        self.assertEqual(TestCaseLog.objects.count(), 4)
        self.assertSetEqual(set(Notification.objects.values_list('recipient_id', flat=True)), set(user_ids))

    def test_average_validates_members_and_requires_explicit_reset(self):
        invalid_payloads = [
            self.scope(mode='average', user_ids=[], case_ids=[self.pending.pk]),
            self.scope(mode='average', user_ids=[self.manager.pk, self.manager.pk], case_ids=[self.pending.pk]),
            self.scope(mode='average', user_ids=[self.manager.pk, self.outsider.pk], case_ids=[self.pending.pk]),
            self.scope(mode='average', user_ids=[self.manager.pk, self.member.pk], case_ids=[self.pending.pk]),
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post(BASE + 'preview/', payload, format='json').status_code, 400)

        payload = self.scope(
            mode='average', user_ids=[self.manager.pk, self.member.pk],
            case_ids=[self.pending.pk, self.passed.pk],
        )
        self.assertEqual(self.client.post(BASE + 'preview/', payload, format='json').status_code, 409)
        preview = self.client.post(BASE + 'preview/', {**payload, 'include_executed': True}, format='json')
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data['executed_count'], 1)
        token = preview.data['preview_token']
        self.assertEqual(self.client.post(BASE + 'confirm/', {'preview_token': token}, format='json').status_code, 400)
        confirmed = self.client.post(BASE + 'confirm/', {'preview_token': token, 'reset_executed': True}, format='json')
        self.assertEqual(confirmed.status_code, 200)
        self.passed.refresh_from_db()
        self.assertEqual(self.passed.status, 'pending')
