import csv
import io

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook
from rest_framework.test import APIClient

from projects.models import Project, Version
from testcases.models import TestCase as Case


class ExportCaseIdTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        admin = get_user_model().objects.create_superuser(
            username='export_id_admin', password='password', role='admin',
        )
        admin.must_change_password = False
        admin.save(update_fields=['must_change_password'])
        self.client.force_authenticate(user=admin)
        project = Project.objects.create(name='导出项目', owner=admin)
        version = Version.objects.create(
            project=project, name='v1', category=Version.Category.DEV_LIBRARY,
        )
        self.case = Case.objects.create(
            project=project, version=version, module='轨迹显示',
            title='导出 ID 用例', created_by=admin,
        )
        self.project_id = project.pk
        self.version_id = version.pk

    def test_selected_csv_export_starts_with_case_id(self):
        response = self.client.get(
            f'/api/testcases/export/?ids={self.case.pk}&export_format=csv',
        )
        self.assertEqual(response.status_code, 200)
        rows = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(rows[0][:2], ['ID', '模块名称'])
        self.assertEqual(rows[1][:2], [str(self.case.pk), '轨迹显示'])

    def test_filtered_excel_export_starts_with_case_id(self):
        response = self.client.get(
            '/api/testcases/export/',
            {
                'project': self.project_id,
                'version': self.version_id,
                'export_format': 'xlsx',
            },
        )
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), read_only=True)
        try:
            rows = workbook.active.values
            self.assertEqual(next(rows)[:2], ('ID', '模块名称'))
            self.assertEqual(next(rows)[:2], (self.case.pk, '轨迹显示'))
        finally:
            workbook.close()
