import csv
import io
from importlib import import_module

from django.apps import apps

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from external_api.models import ExternalAPIKey
from projects.models import Project, Version
from testcases.models import TestCase as Case


class ExecutionMethodTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username='execution_method_admin', password='password', role='admin',
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.project = Project.objects.create(name='执行方式项目', owner=self.admin)
        self.source = Version.objects.create(project=self.project, name='baseline', category='case_library')
        self.target = Version.objects.create(project=self.project, name='execution', category='dev_library')
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_create_list_filter_and_update(self):
        manual = self.client.post('/api/testcases/', {
            'project': self.project.pk, 'version': self.target.pk, 'title': '人工用例',
        }, format='json')
        automated = self.client.post('/api/testcases/', {
            'project': self.project.pk, 'version': self.target.pk, 'title': '自动化用例',
            'execution_method': 'automated',
        }, format='json')
        self.assertEqual(manual.status_code, 201, manual.data)
        self.assertEqual(automated.status_code, 201, automated.data)
        self.assertEqual(manual.data['execution_method'], 'manual')
        self.assertEqual(automated.data['execution_method'], 'automated')
        listing = self.client.get('/api/testcases/', {
            'project': self.project.pk, 'execution_method': 'automated',
        })
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([case['id'] for case in listing.data['results']], [automated.data['id']])
        changed = self.client.patch(f"/api/testcases/{manual.data['id']}/", {
            'execution_method': 'automated',
        }, format='json')
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data['execution_method'], 'automated')
        invalid = self.client.patch(f"/api/testcases/{manual.data['id']}/", {
            'execution_method': 'scripted',
        }, format='json')
        self.assertEqual(invalid.status_code, 400)

    def test_import_export_and_copy_keep_execution_method(self):
        upload = SimpleUploadedFile(
            'cases.csv', '用例标题,用例类型,执行方式\n接口校验,功能,自动化\n'.encode('utf-8'),
        )
        imported = self.client.post('/api/testcases/import/', {
            'project_id': self.project.pk, 'version_id': self.source.pk, 'file': upload,
        }, format='multipart')
        self.assertEqual(imported.status_code, 200, imported.data)
        case = Case.objects.get(project=self.project, title='接口校验')
        self.assertEqual(case.execution_method, 'automated')
        exported = self.client.get('/api/testcases/export/', {
            'ids': case.pk, 'export_format': 'csv',
        })
        rows = list(csv.DictReader(io.StringIO(exported.content.decode('utf-8-sig'))))
        self.assertEqual(rows[0]['执行方式'], '自动化')
        copied = self.client.post('/api/testcases/copy-from-version/', {
            'source_version': self.source.pk, 'target_version': self.target.pk,
        }, format='json')
        self.assertEqual(copied.status_code, 200, copied.data)
        self.assertEqual(Case.objects.get(version=self.target, title='接口校验').execution_method, 'automated')

    def test_import_rejects_unknown_execution_method_before_writing(self):
        upload = SimpleUploadedFile(
            'cases.csv', '用例标题,执行方式\n有效,人工\n无效,脚本\n'.encode('utf-8'),
        )
        response = self.client.post('/api/testcases/import/', {
            'project_id': self.project.pk, 'file': upload,
        }, format='multipart')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data['imported'], 0)
        self.assertFalse(Case.objects.filter(project=self.project, title='有效').exists())

    def test_old_standard_type_label_still_imports(self):
        upload = SimpleUploadedFile(
            'old.csv', '用例标题,用例类型\n旧模板用例,功能测试\n'.encode('utf-8'),
        )
        response = self.client.post('/api/testcases/import/', {
            'project_id': self.project.pk, 'file': upload,
        }, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        case = Case.objects.get(project=self.project, title='旧模板用例')
        self.assertEqual(case.type, 'functional')
        self.assertEqual(case.execution_method, 'manual')

    def test_legacy_automation_type_backfills_execution_method(self):
        case = Case.objects.create(project=self.project, title='旧自动化用例', type='automation')
        migration = import_module('testcases.migrations.0014_testcase_execution_method')
        migration.backfill_legacy_automation(apps, None)
        case.refresh_from_db()
        self.assertEqual(case.type, 'automation')
        self.assertEqual(case.execution_method, 'automated')

    def test_external_read_api_includes_and_filters_execution_method(self):
        case = Case.objects.create(
            project=self.project, version=self.target, title='外部查询', execution_method='automated',
        )
        _, token = ExternalAPIKey.issue(
            name='execution_method_reader', projects=[self.project], created_by=self.admin,
        )
        external = APIClient()
        external.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        path = f'/api/external/v1/projects/{self.project.pk}/libraries/dev_library/versions/{self.target.pk}/testcases'
        response = external.get(path, {'execution_method': 'automated'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data'][0]['id'], case.pk)
        self.assertEqual(response.data['data'][0]['execution_method'], 'automated')
        self.assertEqual(external.get(path, {'execution_method': 'scripted'}).status_code, 400)
