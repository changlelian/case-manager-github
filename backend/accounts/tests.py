from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from django.test import TestCase
from accounts.models import User

User = get_user_model()

class PasswordEnforcementTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        # Create a user with must_change_password=True (simulating initial user creation)
        self.user = User.objects.create_user(
            username='newuser', 
            password='InitialPassword123', 
            role='member'
        )
        self.user.must_change_password = True
        self.user.save()
        
    def test_login_returns_flag(self):
        """
        Verify that login response includes must_change_password flag
        """
        response = self.client.post('/api/auth/token/', {
            'username': 'newuser',
            'password': 'InitialPassword123'
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('must_change_password', response.data)
        self.assertTrue(response.data['must_change_password'])
        
    def test_change_password_complexity(self):
        """
        Verify password complexity rules: min 6 chars, mixed case
        """
        self.client.force_authenticate(user=self.user)
        url = '/api/users/change-password/'
        
        # 1. Too short
        response = self.client.post(url, {
            'old_password': 'InitialPassword123',
            'new_password': 'Short'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('error', response.data)
        self.assertIn('密码长度不能低于6位', response.data['error'])
        
        # 2. No mixed case (all lowercase)
        response = self.client.post(url, {
            'old_password': 'InitialPassword123',
            'new_password': 'alllowercase123'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('error', response.data)
        self.assertIn('密码必须包含大小写字母组合', response.data['error'])

        # 3. No mixed case (all uppercase)
        response = self.client.post(url, {
            'old_password': 'InitialPassword123',
            'new_password': 'ALLUPPERCASE123'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        
        # 4. Valid password
        response = self.client.post(url, {
            'old_password': 'InitialPassword123',
            'new_password': 'ValidPassword123'
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Verify flag is reset
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)

    def test_create_user_sets_flag(self):
        """
        Verify newly created users have must_change_password=True
        """
        self.admin = User.objects.create_superuser('admin', 'admin@test.com', 'password', role='admin')
        # Ensure admin doesn't need to change password, otherwise they are blocked
        self.admin.must_change_password = False
        self.admin.save()
        
        self.client.force_authenticate(user=self.admin)
        
        response = self.client.post('/api/users/', {
            'username': 'createduser',
            'password': 'Password123',
            'role': 'member'
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        
        created_user = User.objects.get(username='createduser')
        self.assertTrue(created_user.must_change_password)

    def test_reset_password_sets_flag(self):
        """
        Verify password reset sets must_change_password=True
        """
        self.admin = User.objects.create_superuser('admin2', 'admin2@test.com', 'password', role='admin')
        self.admin.must_change_password = False
        self.admin.save()
        
        target_user = User.objects.create_user('target', 'target@test.com', 'OldPass123')
        target_user.must_change_password = False
        target_user.save()
        
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(f'/api/users/{target_user.id}/reset-password/', {
            'new_password': 'NewPass123'
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        target_user.refresh_from_db()
        self.assertTrue(target_user.must_change_password)

    def test_delete_user_with_related_items(self):
        """
        Verify deleting user with related items (logs, comments) works
        """
        self.admin = User.objects.create_superuser('admin_del_rel', 'del_rel@test.com', 'password', role='admin')
        self.admin.must_change_password = False
        self.admin.save()
        
        user_to_delete = User.objects.create_user('deleterel', 'deleterel@test.com', 'pass')
        
        # Create related items
        # 1. UserActivityLog (CASCADE)
        from accounts.models import UserActivityLog
        UserActivityLog.objects.create(user=user_to_delete, action='Login')
        
        # 2. TestCaseComment (CASCADE) - Needs a test case
        from projects.models import Project, Version
        from testcases.models import TestCase, TestCaseComment
        project = Project.objects.create(name='Test Project', owner=self.admin, code='TP')
        version = Version.objects.create(project=project, name='V1.0')
        test_case = TestCase.objects.create(title='Case 1', project=project, created_by=self.admin, version=version)
        TestCaseComment.objects.create(test_case=test_case, author=user_to_delete, content='Comment')
        
        # 3. Created/Assigned TestCase (SET_NULL)
        TestCase.objects.create(title='Case 2', project=project, created_by=user_to_delete, assigned_to=user_to_delete, version=version)
        
        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(f'/api/users/{user_to_delete.id}/')
        
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(User.objects.filter(id=user_to_delete.id).exists())

    def test_delete_user_owning_project(self):
        """
        Verify deleting a user who owns a project works (cascade delete)
        """
        self.admin = User.objects.create_superuser('admin_owner', 'owner_del@test.com', 'password', role='admin')
        self.admin.must_change_password = False
        self.admin.save()
        
        owner_user = User.objects.create_user('project_owner', 'p_owner@test.com', 'pass')
        
        # Create project owned by this user
        from projects.models import Project, Version
        from testcases.models import TestCase, TestCaseComment, TestCaseLog
        from notifications.models import Notification
        
        project = Project.objects.create(name='Owner Project', owner=owner_user, code='OP')
        version = Version.objects.create(project=project, name='V1.0')
        
        # Create test case in this project
        tc = TestCase.objects.create(
            title='TC1', 
            project=project, 
            version=version, 
            created_by=owner_user,
            updated_by=owner_user,
            assigned_to=owner_user
        )
        
        # Create comment by owner on this TC
        TestCaseComment.objects.create(test_case=tc, author=owner_user, content='Comment by owner')
        
        # Create log by owner on this TC
        TestCaseLog.objects.create(test_case=tc, operator=owner_user, action='update', content='Log by owner')
        
        # Create notification for owner
        Notification.objects.create(recipient=owner_user, title='Test', message='Msg')
        
        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(f'/api/users/{owner_user.id}/')
        
        if response.status_code != status.HTTP_204_NO_CONTENT:
             print(f"Delete owner failed: {response.status_code}")
             print(f"Response data: {response.data}")
             
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(User.objects.filter(id=owner_user.id).exists())
        # Project should be deleted too (CASCADE)
        self.assertFalse(Project.objects.filter(id=project.id).exists())
        # TC should be deleted too
        self.assertFalse(TestCase.objects.filter(id=tc.id).exists())

    def test_access_denied_to_projects(self):
        """
        Verify that a user who needs to change password cannot access projects
        """
        user = User.objects.create_user('blocked_user', 'blocked@test.com', 'password')
        # Signal should set must_change_password = True
        self.assertTrue(user.must_change_password)
        
        self.client.force_authenticate(user=user)
        
        # Try to list projects
        response = self.client.get('/api/projects/')
        
        # Should be 403 Forbidden
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data['code'], 'password_change_required')
        
        # Try to change password (should be allowed)
        response = self.client.post('/api/users/change-password/', {
            'old_password': 'password',
            'new_password': 'NewPassword123'
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Now project access should be allowed
        # (Assuming the view returns 200 for empty list)
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)
        response = self.client.get('/api/projects/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)


