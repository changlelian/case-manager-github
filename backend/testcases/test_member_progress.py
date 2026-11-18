from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from projects.models import Project, Version
from testcases.models import TestCase as Case


User = get_user_model()


class MemberExecutionProgressTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='progress_admin', password='password', role='admin'
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.member = User.objects.create_user(
            username='progress_member', password='password', role='tester'
        )
        self.project = Project.objects.create(name='进度统计项目', owner=self.admin)
        self.project.members.add(self.member)
        self.version = Version.objects.create(
            project=self.project, name='v1', category=Version.Category.DEV_LIBRARY
        )
        self.cases = [
            Case.objects.create(
                project=self.project,
                version=self.version,
                assigned_to=self.member,
                title=f'用例 {index}',
                status=case_status,
                created_by=self.admin,
            )
            for index, case_status in enumerate(['pending', 'pass', 'fail', 'pending'], 1)
        ]
        self.client.force_authenticate(user=self.admin)

    def member_stats(self):
        response = self.client.get('/api/testcases/module-statistics/', {
            'project_id': self.project.pk,
            'version_id': self.version.pk,
        })
        self.assertEqual(response.status_code, 200)
        return next(row for row in response.data['users'] if row['id'] == self.member.pk)

    def test_na_counts_as_completed_member_progress(self):
        before = self.member_stats()
        self.assertEqual((before['executed'], before['total_assigned']), (2, 4))

        Case.objects.filter(pk=self.cases[-1].pk).update(status=Case.Status.NA)

        after = self.member_stats()
        self.assertEqual((after['pass'], after['fail'], after['na'], after['pending']), (1, 1, 1, 1))
        self.assertEqual((after['executed'], after['remaining'], after['total_assigned']), (3, 1, 4))
