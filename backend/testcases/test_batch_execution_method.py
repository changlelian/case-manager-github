from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from projects.models import Project, Version
from testcases.models import TestCase as Case, TestCaseLog


User = get_user_model()


class BatchExecutionMethodTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='batch_method_admin', password='password', role='admin'
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.member = User.objects.create_user(
            username='batch_method_member', password='password', role='tester'
        )
        self.member.must_change_password = False
        self.member.save(update_fields=['must_change_password'])
        self.other = User.objects.create_user(
            username='batch_method_other', password='password', role='tester'
        )
        self.project = Project.objects.create(name='批量执行方式项目', owner=self.admin)
        self.version = Version.objects.create(
            project=self.project, name='v1', category=Version.Category.DEV_LIBRARY
        )
        self.own_case = Case.objects.create(
            project=self.project, version=self.version, title='本人用例',
            assigned_to=self.member, created_by=self.admin,
        )
        self.other_case = Case.objects.create(
            project=self.project, version=self.version, title='他人用例',
            assigned_to=self.other, created_by=self.admin,
        )

    def update_methods(self, ids, method):
        return self.client.post('/api/testcases/batch-update/', {
            'ids': ids, 'data': {'execution_method': method},
        }, format='json')

    def test_admin_can_batch_update_execution_method_and_record_changes(self):
        self.client.force_authenticate(user=self.admin)

        response = self.update_methods([self.own_case.pk, self.other_case.pk], 'automated')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['updated'], 2)
        self.assertEqual(
            list(Case.objects.filter(pk__in=[self.own_case.pk, self.other_case.pk])
                 .order_by('pk').values_list('execution_method', flat=True)),
            ['automated', 'automated'],
        )
        self.assertEqual(TestCaseLog.objects.filter(
            test_case_id__in=[self.own_case.pk, self.other_case.pk]
        ).count(), 2)

    def test_rejects_invalid_execution_method_without_changing_cases(self):
        self.client.force_authenticate(user=self.admin)

        response = self.update_methods([self.own_case.pk], 'invalid')

        self.assertEqual(response.status_code, 400)
        self.own_case.refresh_from_db()
        self.assertEqual(self.own_case.execution_method, Case.ExecutionMethod.MANUAL)

    def test_tester_can_only_batch_update_assigned_cases(self):
        self.client.force_authenticate(user=self.member)

        response = self.update_methods([self.own_case.pk, self.other_case.pk], 'automated')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['updated'], 1)
        self.own_case.refresh_from_db()
        self.other_case.refresh_from_db()
        self.assertEqual(self.own_case.execution_method, Case.ExecutionMethod.AUTOMATED)
        self.assertEqual(self.other_case.execution_method, Case.ExecutionMethod.MANUAL)
