from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from projects.models import Project, Version
from testcases.models import TestCase as TestCaseModel
from notifications.models import Notification

User = get_user_model()

class AssignNotificationTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        
        # Create Users
        self.admin = User.objects.create_superuser(username='admin', password='password', role='admin')
        self.assignee = User.objects.create_user(username='haoshuo', password='password', role='tester')
        
        # Create Project & Version
        # Note: owner field is required for Project
        self.project = Project.objects.create(name='Test Project', description='Desc', owner=self.admin)
        self.version = Version.objects.create(project=self.project, name='1.0')
        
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
