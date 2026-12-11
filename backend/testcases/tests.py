from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from projects.models import Project, Version
from testcases.models import TestCase as TestCaseModel, TestCaseLog
from notifications.models import Notification

User = get_user_model()


class LibraryTotalsTest(TestCase):
    def test_member_counts_only_accessible_live_cases(self):
        owner = User.objects.create_user(username='library_owner', role='admin')
        member = User.objects.create_user(username='library_member', role='member')
        member.must_change_password = False
        member.save(update_fields=['must_change_password'])
        project = Project.objects.create(name='Shared project', owner=owner)
        project.members.add(member)
        other = Project.objects.create(name='Unshared project', owner=owner)
        baseline = Version.objects.create(project=project, name='Baseline', category=Version.Category.TEST_LIBRARY)
        execution = Version.objects.create(project=project, name='Execution', category=Version.Category.DEV_LIBRARY)
        TestCaseModel.objects.bulk_create([
            TestCaseModel(project=project, version=baseline, title='Baseline case'),
            TestCaseModel(project=project, version=execution, title='Execution case'),
            TestCaseModel(project=project, title='Unversioned case'),
            TestCaseModel(project=project, version=execution, title='Deleted case', is_deleted=True),
            TestCaseModel(project=other, title='Unshared case'),
        ])

        client = APIClient()
        client.force_authenticate(user=member)
        response = client.get('/api/testcases/library-totals/')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data, {'total': 3, 'case_library': 1, 'dev_library': 1})


class AssignNotificationTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        
        # Create Users
        self.admin = User.objects.create_superuser(username='admin', password='password', role='admin')
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.assignee = User.objects.create_user(username='haoshuo', password='password', role='tester')
        
        # Create Project & Version
        # Note: owner field is required for Project
        self.project = Project.objects.create(name='Test Project', description='Desc', owner=self.admin)
        self.version = Version.objects.create(
            project=self.project,
            name='1.0',
            category='dev_library',
        )
        
        # Create Test Cases
        self.case1 = TestCaseModel.objects.create(
            project=self.project,
            version=self.version,
            title='Case 1',
            priority='P0',
            status='active',
            created_by=self.admin
        )
        self.case2 = TestCaseModel.objects.create(
            project=self.project,
            version=self.version,
            title='Case 2',
            priority='P1',
            status='active',
            created_by=self.admin
        )

    def test_assign_cases_notification(self):
        self.client.force_authenticate(user=self.admin)
        
        url = '/api/testcases/assign-cases/'
        data = {
            'case_ids': [self.case1.id, self.case2.id],
            'user_id': self.assignee.id
        }
        
        response = self.client.post(url, data, format='json')
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('成功分配 2 条用例', response.data['message'])
        
        # Verify cases updated
        self.case1.refresh_from_db()
        self.case2.refresh_from_db()
        self.assertEqual(self.case1.assigned_to, self.assignee)
        self.assertEqual(self.case2.assigned_to, self.assignee)
        
        # Verify Notification Created
        notifications = Notification.objects.filter(recipient=self.assignee)
        self.assertEqual(notifications.count(), 1)
        
        notif = notifications.first()
        self.assertEqual(notif.title, '新任务分配')
        self.assertIn('admin 为您分配了 2 条测试用例', notif.message)
        # Check link format roughly
        self.assertTrue(f'/projects/{self.project.id}/testcases' in notif.link)


class BatchUpdatePermissionTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        
        # Create users
        self.admin = User.objects.create_user(username='admin_batch', password='password', role='admin', is_staff=True)
        self.tester_hao = User.objects.create_user(username='hao_batch', password='password', role='tester')
        self.tester_liu = User.objects.create_user(username='liu_batch', password='password', role='tester')
        self.tester_hao.must_change_password = False
        self.tester_hao.save(update_fields=['must_change_password'])
        
        # Create project and version
        self.project = Project.objects.create(name='Batch Project', owner=self.admin)
        self.version = Version.objects.create(project=self.project, name='v1.0')
        
        # Create test case assigned to Liu
        self.case_liu = TestCaseModel.objects.create(
            project=self.project,
            version=self.version,
            title='Case for Liu',
            assigned_to=self.tester_liu,
            created_by=self.admin,
            updated_by=self.admin
        )

    def test_hao_cannot_batch_update_liu_case(self):
        """
        Ensure a tester cannot batch update cases assigned to another tester.
        """
        self.client.force_authenticate(user=self.tester_hao)
        
        payload = {
            'ids': [self.case_liu.id],
            'data': {'priority': 'P0'}
        }
        
        response = self.client.post('/api/testcases/batch-update/', payload, format='json')
        
        # Expect 200 OK but 0 updated
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get('updated'), 0)
        
        self.case_liu.refresh_from_db()
        # Priority should NOT change
        self.assertNotEqual(self.case_liu.priority, 'P0')


class CopyFromVersionTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='copy_admin', password='password', role='admin'
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.source_project = Project.objects.create(
            name='Source Project', owner=self.admin
        )
        self.target_project = Project.objects.create(
            name='Target Project', owner=self.admin
        )
        self.baseline_version = Version.objects.create(
            project=self.source_project,
            name='baseline-v1',
            category='case_library',
        )
        self.execution_version = Version.objects.create(
            project=self.source_project,
            name='execution-v1',
            category='dev_library',
        )
        self.target_version = Version.objects.create(
            project=self.target_project,
            name='target-v1',
            category='case_library',
        )
        TestCaseModel.objects.create(
            project=self.source_project,
            version=self.baseline_version,
            module='接口模块',
            title='功能用例',
            priority='P0',
            type='functional',
            created_by=self.admin,
        )
        TestCaseModel.objects.create(
            project=self.source_project,
            version=self.baseline_version,
            module='性能模块',
            title='性能用例',
            priority='P1',
            type='performance',
            created_by=self.admin,
        )
        TestCaseModel.objects.create(
            project=self.source_project,
            version=self.baseline_version,
            module='隔离模块',
            title='未匹配用例',
            priority='P3',
            type='api',
            created_by=self.admin,
        )

    def test_copy_by_case_type_only_imports_selected_type_to_target_project(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post('/api/testcases/copy-from-version/', {
            'source_version': self.baseline_version.id,
            'target_version': self.target_version.id,
            'source_library': 'case_library',
            'import_type': 'case_type',
            'case_types': ['functional'],
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        copied_cases = TestCaseModel.objects.filter(version=self.target_version)
        self.assertEqual(copied_cases.count(), 1)
        self.assertEqual(copied_cases.first().title, '功能用例')
        self.assertEqual(copied_cases.first().project, self.target_project)

    def test_copy_rejects_source_version_from_another_library(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post('/api/testcases/copy-from-version/', {
            'source_version': self.execution_version.id,
            'target_version': self.target_version.id,
            'source_library': 'case_library',
            'import_type': 'all',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('source library', response.data['error'])

    def test_copy_combines_selected_import_criteria_without_duplicates(self):
        self.client.force_authenticate(user=self.admin)
        TestCaseModel.objects.create(
            project=self.target_project,
            version=self.target_version,
            module='接口模块',
            title='功能用例',
            priority='P0',
            type='functional',
            created_by=self.admin,
        )

        response = self.client.post('/api/testcases/copy-from-version/', {
            'source_version': self.baseline_version.id,
            'target_version': self.target_version.id,
            'source_library': 'case_library',
            'import_types': ['priority', 'case_type', 'module'],
            'priorities': ['P0'],
            'case_types': ['functional'],
            'modules': ['性能模块'],
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        copied_cases = TestCaseModel.objects.filter(version=self.target_version)
        self.assertEqual(copied_cases.count(), 2)
        self.assertEqual(response.data['imported_count'], 1)
        self.assertEqual(response.data['skipped_count'], 1)
        self.assertSetEqual(
            set(copied_cases.values_list('title', flat=True)),
            {'功能用例', '性能用例'},
        )

    def test_execution_operations_reject_baseline_versions(self):
        self.client.force_authenticate(user=self.admin)

        assignment_response = self.client.post('/api/testcases/assign-cases/', {
            'project_id': self.source_project.id,
            'version_id': self.baseline_version.id,
            'modules': ['接口模块'],
            'user_id': self.admin.id,
        }, format='json')
        statistics_response = self.client.get('/api/testcases/module-statistics/', {
            'project_id': self.source_project.id,
            'version_id': self.baseline_version.id,
        })

        self.assertEqual(assignment_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(statistics_response.status_code, status.HTTP_400_BAD_REQUEST)


class DashboardProjectFilterTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='dashboard_admin', password='password', role='admin'
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.project_a = Project.objects.create(name='项目 A', owner=self.admin)
        self.project_b = Project.objects.create(name='项目 B', owner=self.admin)
        self.version_a = Version.objects.create(project=self.project_a, name='v1.0')
        self.version_b = Version.objects.create(project=self.project_b, name='v2.0')
        self.case_a = TestCaseModel.objects.create(
            project=self.project_a, version=self.version_a, title='项目 A 用例', created_by=self.admin
        )
        TestCaseModel.objects.create(
            project=self.project_b, version=self.version_b, title='项目 B 用例', created_by=self.admin
        )

    def test_dashboard_project_filter_returns_only_selected_project_version_stats(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get('/api/testcases/dashboard-stats/', {
            'project': self.project_a.id,
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['version_stats'], [
            {'name': '项目 A v1.0', 'value': 1},
        ])

    def test_dashboard_log_includes_case_navigation_context(self):
        self.client.force_authenticate(user=self.admin)
        TestCaseLog.objects.create(
            test_case=self.case_a,
            operator=self.admin,
            action='update',
            content='更新用例',
        )

        response = self.client.get('/api/testcases/dashboard-stats/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        case_log = next(log for log in response.data['logs'] if log['test_case_id'] == self.case_a.id)
        self.assertEqual(case_log['project_id'], self.project_a.id)
        self.assertEqual(case_log['version_id'], self.version_a.id)
        self.assertEqual(case_log['library'], self.version_a.category)
        self.assertEqual(case_log['version_name'], self.version_a.name)


class TestCaseLogPaginationTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='log_pagination_admin', password='password', role='admin'
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.project = Project.objects.create(name='日志分页项目', owner=self.admin)
        self.version = Version.objects.create(project=self.project, name='v1.0')
        self.test_case = TestCaseModel.objects.create(
            project=self.project,
            version=self.version,
            title='日志分页用例',
            created_by=self.admin,
        )
        TestCaseLog.objects.bulk_create([
            TestCaseLog(
                test_case=self.test_case,
                operator=self.admin,
                action='Update',
                content=f'status: pending -> pass ({index})',
            )
            for index in range(55)
        ])

    def test_logs_are_paginated_and_limit_is_capped(self):
        self.client.force_authenticate(user=self.admin)
        url = f'/api/testcases/{self.test_case.id}/logs/'

        first_page = self.client.get(url, {'limit': 20, 'offset': 0})
        middle_page = self.client.get(url, {'limit': 20, 'offset': 20})
        last_page = self.client.get(url, {'limit': 20, 'offset': 40})
        capped_page = self.client.get(url, {'limit': 100, 'offset': 0})

        self.assertEqual(first_page.status_code, status.HTTP_200_OK)
        self.assertEqual(first_page.data['count'], 55)
        self.assertEqual(len(first_page.data['results']), 20)
        self.assertEqual(len(middle_page.data['results']), 20)
        self.assertEqual(len(last_page.data['results']), 15)
        self.assertEqual(len(capped_page.data['results']), 50)
