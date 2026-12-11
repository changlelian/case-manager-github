from django.contrib.auth import get_user_model
from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from importlib import import_module
from rest_framework.test import APIClient

from .models import Project, ProjectCaseType, Version
from testcases.models import TestCase as Case


class ProjectCaseTypeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username='types_admin', password='test', role='admin')
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.member = User.objects.create_user(username='types_member', password='test', role='member')
        self.member.must_change_password = False
        self.member.save(update_fields=['must_change_password'])
        self.project = Project.objects.create(name='A', owner=self.admin)
        self.other = Project.objects.create(name='B', owner=self.admin)
        self.project.members.add(self.member)
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_new_projects_get_independent_defaults(self):
        self.assertEqual(self.project.case_types.count(), 6)
        self.assertEqual(self.other.case_types.count(), 6)
        self.assertEqual(self.project.case_types.get(is_default=True).code, 'functional')
        self.assertEqual(
            set(self.project.case_types.values_list('code', flat=True)),
            {'functional', 'performance', 'compatibility', 'usability', 'security', 'reliability'},
        )
        self.project.case_types.filter(code='security').update(name='安全检查')
        self.assertEqual(self.other.case_types.get(code='security').name, '安全性')

    def test_existing_project_defaults_are_updated_without_losing_custom_types(self):
        old_names = {
            'functional': '功能测试', 'performance': '性能测试',
            'compatibility': '兼容性测试', 'usability': '易用性测试',
        }
        for code, name in old_names.items():
            self.project.case_types.filter(code=code).update(name=name)
        self.project.case_types.filter(code__in=['security', 'reliability']).delete()
        self.project.case_types.filter(is_default=True).update(is_default=False)
        ProjectCaseType.objects.create(
            project=self.project, code='api', name='API 测试', is_default=True,
        )
        ProjectCaseType.objects.create(project=self.project, code='automation', name='自动化测试')
        ProjectCaseType.objects.create(project=self.project, code='ui', name='UI 测试')
        ProjectCaseType.objects.create(project=self.project, code='smoke', name='冒烟测试')

        migration = import_module('projects.migrations.0009_update_standard_case_types')
        migration.update_standard_types(apps, None)
        migration.update_standard_types(apps, None)

        self.assertEqual(self.project.case_types.get(is_default=True).code, 'functional')
        self.assertEqual(self.project.case_types.get(code='functional').name, '功能')
        self.assertTrue(self.project.case_types.get(code='security').is_enabled)
        self.assertTrue(self.project.case_types.get(code='reliability').is_enabled)
        self.assertFalse(self.project.case_types.get(code='api').is_enabled)
        self.assertFalse(self.project.case_types.get(code='automation').is_enabled)
        self.assertFalse(self.project.case_types.get(code='ui').is_enabled)
        self.assertTrue(self.project.case_types.get(code='smoke').is_enabled)

    def test_database_rejects_duplicate_code_name_and_default(self):
        for fields in (
            {'name': '重复代码', 'code': 'functional'},
            {'name': '功能', 'code': 'other_code'},
            {'name': '另一个默认', 'code': 'another_default', 'is_default': True},
        ):
            with self.subTest(fields=fields):
                with transaction.atomic(), self.assertRaises(IntegrityError):
                    ProjectCaseType.objects.create(project=self.project, **fields)

    def test_admin_crud_default_and_delete_protection(self):
        response = self.client.post('/api/case-types/', {
            'project': self.project.id, 'name': '冒烟测试', 'code': 'smoke', 'sort_order': 5,
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        case_type_id = response.data['id']
        duplicate = self.client.post('/api/case-types/', {
            'project': self.project.id, 'name': '冒烟测试', 'code': 'smoke_2',
        }, format='json')
        self.assertEqual(duplicate.status_code, 400)
        ambiguous_name = self.client.post('/api/case-types/', {
            'project': self.project.id, 'name': 'functional', 'code': 'other_alias',
        }, format='json')
        self.assertEqual(ambiguous_name.status_code, 400)
        self.client.post('/api/case-types/', {
            'project': self.project.id, 'name': 'security_suite', 'code': 'security_suite',
        }, format='json')
        ambiguous_code = self.client.post('/api/case-types/', {
            'project': self.project.id, 'name': '安全检查', 'code': 'security',
        }, format='json')
        self.assertEqual(ambiguous_code.status_code, 400)
        bad_code = self.client.patch(f'/api/case-types/{case_type_id}/', {'code': 'changed'}, format='json')
        self.assertEqual(bad_code.status_code, 400)
        direct_default = self.client.patch(f'/api/case-types/{case_type_id}/', {'is_default': True}, format='json')
        self.assertEqual(direct_default.status_code, 400)
        self.assertEqual(self.client.post(f'/api/case-types/{case_type_id}/set-default/').status_code, 200)
        self.assertEqual(self.project.case_types.get(is_default=True).code, 'smoke')
        default_case = self.client.post('/api/testcases/', {
            'project': self.project.id, 'title': '使用项目默认类型',
        }, format='json')
        self.assertEqual(default_case.status_code, 201, default_case.data)
        self.assertEqual(default_case.data['type'], 'smoke')
        cannot_disable = self.client.patch(f'/api/case-types/{case_type_id}/', {'is_enabled': False}, format='json')
        self.assertEqual(cannot_disable.status_code, 400)
        self.assertEqual(self.client.post(
            f'/api/case-types/{self.project.case_types.get(code="functional").id}/set-default/'
        ).status_code, 200)
        Case.objects.create(project=self.project, title='uses smoke', type='smoke')
        self.assertEqual(self.client.delete(f'/api/case-types/{case_type_id}/').status_code, 409)
        self.assertEqual(self.client.patch(f'/api/case-types/{case_type_id}/', {'is_enabled': False}, format='json').status_code, 200)

    def test_read_permissions_are_project_scoped_and_writes_admin_only(self):
        self.client.force_authenticate(user=self.member)
        response = self.client.get(f'/api/case-types/?project={self.project.id}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 6)
        self.assertEqual(self.client.get(f'/api/case-types/?project={self.other.id}').status_code, 404)
        self.assertEqual(self.client.get('/api/case-types/').status_code, 400)
        self.assertEqual(self.client.post('/api/case-types/', {
            'project': self.project.id, 'name': '自定义', 'code': 'custom',
        }, format='json').status_code, 403)

    def test_list_all_projects_respects_project_access(self):
        for user, projects in ((self.admin, [self.project, self.other]), (self.member, [self.project])):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user=user)
                response = self.client.get('/api/case-types/', {'project': 'all'})
                self.assertEqual(response.status_code, 200, response.data)
                self.assertCountEqual(
                    [row['id'] for row in response.data],
                    ProjectCaseType.objects.filter(project__in=projects).values_list('id', flat=True),
                )

    def test_case_validation_preserves_disabled_historical_type(self):
        smoke = ProjectCaseType.objects.create(project=self.project, name='冒烟测试', code='smoke')
        created = self.client.post('/api/testcases/', {'project': self.project.id, 'title': '默认用例'}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['type'], 'functional')
        invalid = self.client.post('/api/testcases/', {
            'project': self.other.id, 'title': '不支持', 'type': 'smoke',
        }, format='json')
        self.assertEqual(invalid.status_code, 400)
        smoke.is_enabled = False
        smoke.save()
        old = Case.objects.create(project=self.project, title='历史用例', type='smoke')
        unchanged = self.client.patch(f'/api/testcases/{old.id}/', {'title': '新标题', 'type': 'smoke'}, format='json')
        self.assertEqual(unchanged.status_code, 200, unchanged.data)
        move = self.client.patch(f'/api/testcases/{old.id}/', {'project': self.other.id}, format='json')
        self.assertEqual(move.status_code, 400)

    def test_import_export_and_cross_project_copy_use_target_types(self):
        smoke = ProjectCaseType.objects.create(project=self.project, name='冒烟测试', code='smoke')
        ProjectCaseType.objects.create(project=self.project, name='接口测试', code='api')
        ProjectCaseType.objects.create(project=self.project, name='api', code='interface_alias')
        source = Version.objects.create(project=self.project, name='v1')
        target = Version.objects.create(project=self.other, name='v2')
        case = Case.objects.create(project=self.project, version=source, title='复制用例', type='smoke')
        copied = self.client.post('/api/testcases/copy-from-version/', {
            'source_version': source.id, 'target_version': target.id,
        }, format='json')
        self.assertEqual(copied.status_code, 400)
        self.assertFalse(Case.objects.filter(version=target).exists())
        ProjectCaseType.objects.create(project=self.other, name='冒烟', code='smoke')
        copied = self.client.post('/api/testcases/copy-from-version/', {
            'source_version': source.id, 'target_version': target.id,
        }, format='json')
        self.assertEqual(copied.status_code, 200, copied.data)
        exported = self.client.get(f'/api/testcases/export/?ids={case.id}&export_format=csv')
        self.assertEqual(exported.status_code, 200)
        self.assertIn('冒烟测试', exported.content.decode('utf-8-sig'))
        upload = SimpleUploadedFile('cases.csv', '用例标题,用例类型\n有效,冒烟测试\n代码优先,api\n无效,未知类型\n'.encode('utf-8'))
        imported = self.client.post('/api/testcases/import/', {
            'project_id': self.project.id, 'file': upload,
        }, format='multipart')
        self.assertEqual(imported.status_code, 400, imported.data)
        self.assertEqual(imported.data['imported'], 0)
        self.assertEqual(len(imported.data['errors']), 1)
        self.assertFalse(Case.objects.filter(project=self.project, title='有效').exists())
        upload = SimpleUploadedFile('cases.csv', '用例标题,用例类型\n有效,冒烟测试\n代码优先,api\n'.encode('utf-8'))
        imported = self.client.post('/api/testcases/import/', {
            'project_id': self.project.id, 'file': upload,
        }, format='multipart')
        self.assertEqual(imported.status_code, 200, imported.data)
        self.assertEqual(imported.data['imported'], 2)
        self.assertEqual(Case.objects.get(project=self.project, title='有效').type, 'smoke')
        self.assertEqual(Case.objects.get(project=self.project, title='代码优先').type, 'api')
        smoke.is_enabled = False
        smoke.save()
        upload = SimpleUploadedFile('cases.csv', '用例标题,用例类型\n停用类型,冒烟测试\n'.encode('utf-8'))
        imported = self.client.post('/api/testcases/import/', {
            'project_id': self.project.id, 'file': upload,
        }, format='multipart')
        self.assertEqual(imported.status_code, 400, imported.data)
        self.assertEqual(imported.data['imported'], 0)
        self.assertEqual(len(imported.data['errors']), 1)

    def test_batch_update_checks_all_target_projects(self):
        ProjectCaseType.objects.create(project=self.project, name='冒烟测试', code='smoke')
        first = Case.objects.create(project=self.project, title='A')
        second = Case.objects.create(project=self.other, title='B')
        response = self.client.post('/api/testcases/batch-update/', {
            'ids': [first.id, second.id], 'data': {'type': 'smoke'},
        }, format='json')
        self.assertEqual(response.status_code, 400)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.type, 'functional')
        self.assertEqual(second.type, 'functional')

    def test_case_project_change_requires_target_access_and_matching_version(self):
        User = get_user_model()
        tester = User.objects.create_user(username='scoped_tester', password='test', role='tester')
        tester.must_change_password = False
        tester.save(update_fields=['must_change_password'])
        self.project.members.add(tester)
        case = Case.objects.create(project=self.project, title='原项目用例')
        version = Version.objects.create(project=self.project, name='source')
        mismatch = self.client.post('/api/testcases/', {
            'project': self.other.id, 'version': version.id, 'title': '错误版本',
        }, format='json')
        self.assertEqual(mismatch.status_code, 400)
        self.client.force_authenticate(user=tester)
        moved = self.client.patch(f'/api/testcases/{case.id}/', {
            'project': self.other.id, 'type': 'functional',
        }, format='json')
        self.assertEqual(moved.status_code, 403)
        case.refresh_from_db()
        self.assertEqual(case.project_id, self.project.id)
