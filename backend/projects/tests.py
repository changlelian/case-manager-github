from django.contrib.auth import get_user_model
from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from importlib import import_module
from rest_framework.test import APIClient

from .models import Project, ProjectCaseType, ProjectTestDevice, Version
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


class ProjectTestDeviceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(username='device_admin', role='admin')
        self.member = user_model.objects.create_user(username='device_member', role='member')
        user_model.objects.filter(pk__in=[self.admin.pk, self.member.pk]).update(must_change_password=False)
        self.admin.refresh_from_db()
        self.member.refresh_from_db()
        self.project = Project.objects.create(name='项目 A', owner=self.admin)
        self.other = Project.objects.create(name='项目 B', owner=self.admin)
        self.project.members.add(self.member)
        self.device = ProjectTestDevice.objects.create(project=self.project, name='测试台')
        self.other_device = ProjectTestDevice.objects.create(project=self.other, name='测试台')
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def test_device_catalog_limits_reads_and_writes(self):
        self.assertEqual(self.api.get('/api/test-devices/').status_code, 200)
        response = self.api.post('/api/test-devices/', {'name': ' 新设备 ', 'project': self.project.id}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['name'], '新设备')
        self.assertEqual(response.data['project_name'], '项目 A')
        duplicate = self.api.post('/api/test-devices/', {'name': '测试台', 'project': self.project.id}, format='json')
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        self.api.force_authenticate(self.member)
        self.assertEqual({item['project'] for item in self.api.get('/api/test-devices/').data}, {self.project.id})
        self.assertEqual(self.api.get('/api/test-devices/', {'project': self.other.id}).data, [])
        self.assertEqual(self.api.delete(f'/api/test-devices/{self.device.id}/').status_code, 403)

    def test_use_case_devices_remain_project_scoped_and_keep_disabled_history(self):
        payload = {'title': '设备用例', 'project': self.project.id}
        cross_project = self.api.post('/api/testcases/', {**payload, 'test_device': self.other_device.id}, format='json')
        self.assertEqual(cross_project.status_code, 400, cross_project.data)
        response = self.api.post('/api/testcases/', {**payload, 'test_device': self.device.id}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        case_id = response.data['id']
        self.assertEqual(response.data['test_device_name'], self.device.name)
        row = self.api.get('/api/testcases/', {'project': self.project.id}).data['results'][0]
        self.assertEqual(row['test_device'], self.device.id)
        self.assertEqual(row['test_device_name'], self.device.name)

        device_path = f'/api/test-devices/{self.device.id}/'
        self.assertEqual(self.api.delete(device_path).status_code, 409)
        response = self.api.patch(device_path, {'name': '旧测试台', 'is_enabled': False}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        rejected = self.api.post('/api/testcases/', {**payload, 'test_device': self.device.id}, format='json')
        self.assertEqual(rejected.status_code, 400, rejected.data)
        case_path = f'/api/testcases/{case_id}/'
        changed = self.api.patch(case_path, {'title': '改标题', 'test_device': self.device.id}, format='json')
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data['test_device_name'], '旧测试台')
        moved = self.api.patch(case_path, {'project': self.other.id}, format='json')
        self.assertEqual(moved.status_code, 200, moved.data)
        self.assertIsNone(moved.data['test_device'])
        self.assertEqual(self.api.delete(device_path).status_code, 204)

    def test_multiple_device_selection_edit_history_and_clear(self):
        second = self.project.test_devices.create(name='第二台')
        third = self.project.test_devices.create(name='第三台')
        selected = [self.device.id, third.id, second.id]
        payload = {'title': '多设备用例', 'project': self.project.id, 'test_devices': selected + [second.id]}
        result = self.api.post('/api/testcases/', payload, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data['test_devices'], selected)
        self.assertEqual(result.data['test_device'], self.device.id)
        path = f"/api/testcases/{result.data['id']}/"
        row = self.api.get('/api/testcases/', {'project': self.project.id}).data['results'][0]
        self.assertEqual(row['test_device_name'], '测试台、第三台、第二台')
        self.assertEqual(row['test_devices'], selected)
        self.assertEqual(self.api.delete(f'/api/test-devices/{second.id}/').status_code, 409)
        invalid = self.api.patch(path, {'test_devices': [self.device.id, self.other_device.id]}, format='json')
        self.assertEqual(invalid.status_code, 400)
        self.api.patch(path, {'test_device': self.device.id, 'title': '旧版编辑'}, format='json')
        self.assertEqual(self.api.get(path).data['test_devices'], selected)
        second.is_enabled = False
        second.save()
        self.assertEqual(self.api.post('/api/testcases/', payload, format='json').status_code, 400)
        changed = self.api.patch(path, {'test_devices': [second.id, self.device.id]}, format='json')
        self.assertEqual(changed.data['test_device_name'], '第二台、测试台')
        self.assertIn('测试台、第三台、第二台 -> 第二台、测试台', Case.objects.get(pk=row['id']).logs.first().content)
        cleared = self.api.patch(path, {'test_devices': []}, format='json')
        self.assertEqual(cleared.data['test_devices'], [])
        self.assertIsNone(cleared.data['test_device'])
        self.assertEqual(self.api.delete(f'/api/test-devices/{second.id}/').status_code, 204)
        self.api.patch(path, {'test_devices': [self.device.id, third.id]}, format='json')
        self.assertEqual(self.api.patch(path, {'project': self.other.id}, format='json').data['test_devices'], [])

    def test_batch_replace_devices_preserves_order_and_clears_only_on_request(self):
        second = self.project.test_devices.create(name='测试台、备用')
        third = self.project.test_devices.create(name='第三台')
        cases = [
            Case.objects.create(project=self.project, title=category, test_device=self.device,
                                version=Version.objects.create(project=self.project, category=category, name=category))
            for category in (Version.Category.TEST_LIBRARY, Version.Category.DEV_LIBRARY)
        ]

        def update(data):
            response = self.api.post('/api/testcases/batch-update/', {
                'ids': [case.pk for case in cases], 'data': data,
            }, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['updated'], len(cases))

        update({'test_devices': [third.pk, self.device.pk, second.pk, third.pk]})
        rows = self.api.get('/api/testcases/', {'project': self.project.pk}).data['results']
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row['test_device'], third.pk)
            self.assertEqual(row['test_devices'], [third.pk, self.device.pk, second.pk])
            self.assertEqual(row['test_device_names'], ['第三台', '测试台', '测试台、备用'])
        update({'test_devices': [third.pk, second.pk]})
        for case in cases:
            self.assertIn('测试台、测试台、备用 -> 第三台、测试台、备用', case.logs.first().content)
        update({'module': '模块 A'})
        for case in cases:
            detail = self.api.get(f'/api/testcases/{case.pk}/').data
            self.assertEqual(detail['test_device_names'], ['第三台', '测试台、备用'])
            self.assertEqual(detail['module'], '模块 A')
        update({'test_devices': []})
        for case in cases:
            case.refresh_from_db()
            self.assertIsNone(case.test_device_id)
            self.assertEqual(case.test_device_ids, [])

    def test_batch_devices_reject_invalid_selections_without_partial_updates(self):
        disabled = self.project.test_devices.create(name='旧设备', is_enabled=False)
        case = Case.objects.create(project=self.project, title='A', test_device=self.device, module='旧模块')
        other = Case.objects.create(project=self.other, title='B')
        for ids, devices in [
            ([case.pk], [self.device.pk, self.other_device.pk]),
            ([case.pk], [disabled.pk]),
            ([case.pk], '1'),
            ([case.pk], None),
            ([case.pk, other.pk], []),
        ]:
            with self.subTest(ids=ids, devices=devices):
                response = self.api.post('/api/testcases/batch-update/', {
                    'ids': ids, 'data': {'test_devices': devices, 'module': '新模块'},
                }, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                case.refresh_from_db()
                self.assertEqual(case.test_device_ids, [self.device.pk])
                self.assertEqual(case.module, '旧模块')

    def test_batch_devices_respect_assignment_and_soft_delete(self):
        self.member.role = 'tester'
        self.member.save(update_fields=['role'])
        self.api.force_authenticate(self.member)
        assigned = Case.objects.create(project=self.project, title='本人', assigned_to=self.member)
        other = Case.objects.create(project=self.project, title='未分配')
        deleted = Case.objects.create(project=self.project, title='已删除', assigned_to=self.member, is_deleted=True)
        response = self.api.post('/api/testcases/batch-update/', {
            'ids': [assigned.pk, other.pk, deleted.pk], 'data': {'test_devices': [self.device.pk]},
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['updated'], 1)
        self.assertEqual(list(Case.objects.filter(test_device=self.device)), [assigned])

    def test_multiple_devices_survive_copy_and_spreadsheet_round_trip(self):
        source = Version.objects.create(project=self.project, name='基线')
        same = Version.objects.create(project=self.project, name='执行', category=Version.Category.DEV_LIBRARY)
        other = Version.objects.create(project=self.other, name='其他')
        extra = self.project.test_devices.create(name='0012')
        selected = [self.device.pk, extra.pk]
        case = self.api.post('/api/testcases/', {
            'project': self.project.pk, 'version': source.pk, 'title': '多设备', 'test_devices': selected,
        }, format='json').data
        for target, expected in [(same, selected), (other, [])]:
            response = self.api.post('/api/testcases/copy-from-version/', {
                'source_version': source.pk, 'target_version': target.pk,
            }, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(Case.objects.get(version=target).test_device_ids, expected)
        for kind in ('csv', 'xlsx'):
            exported = self.api.get('/api/testcases/export/', {'ids': case['id'], 'export_format': kind})
            self.assertEqual(exported.status_code, 200)
            target = Version.objects.create(project=self.project, name=kind)
            result = self.api.post('/api/testcases/import/', {
                'project_id': self.project.pk, 'version_id': target.pk,
                'file': SimpleUploadedFile('devices.' + kind, exported.content),
            })
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(Case.objects.get(version=target).test_device_ids, selected)

    def test_file_and_version_copy_keep_devices_in_the_destination_project(self):
        source = Version.objects.create(project=self.project, name='基线')
        same_project = Version.objects.create(project=self.project, name='执行', category=Version.Category.DEV_LIBRARY)
        other_project = Version.objects.create(project=self.other, name='跨项目')
        device = ProjectTestDevice.objects.create(project=self.project, name='0012')
        upload = SimpleUploadedFile('cases.csv', '用例标题,测试设备\n导入用例,0012\n'.encode(), content_type='text/csv')
        response = self.api.post('/api/testcases/import/', {
            'file': upload, 'project_id': self.project.id, 'version_id': source.id,
        })
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Case.objects.get(version=source).test_device_id, device.id)
        for version, expected in [(same_project, device.id), (other_project, None)]:
            response = self.api.post('/api/testcases/copy-from-version/', {
                'source_version': source.id, 'target_version': version.id,
            }, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(Case.objects.get(version=version).test_device_id, expected)
