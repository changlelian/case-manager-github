from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from projects.models import Project, Version
from testcases.models import TestCase as Case

from .models import ApplicationSkill


class ApplicationSkillTests(TestCase):
    path = '/api/automation/application-skills/'

    def setUp(self):
        users = get_user_model()
        admin = users.objects.create_user(username='skill_admin', role='admin')
        member = users.objects.create_user(username='skill_member', role='member')
        users.objects.filter(pk__in=[admin.pk, member.pk]).update(must_change_password=False)
        admin.refresh_from_db()
        member.refresh_from_db()
        self.admin = APIClient()
        self.admin.force_authenticate(admin)
        self.member = APIClient()
        self.member.force_authenticate(member)
        self.projects = [Project.objects.create(name=name, owner=admin) for name in ('项目 A', '项目 B')]
        for project in self.projects:
            Version.objects.create(project=project, name='v4.3.1', category=Version.Category.TEST_LIBRARY)
        Version.objects.create(project=self.projects[0], name='v4.3.1', category=Version.Category.DEV_LIBRARY)

    def create_skill(self, project, **fields):
        response = self.admin.post(self.path, {
            'project': project.pk, 'name': '端口配置', 'kind': 'module', 'module': '配置',
            'software_version': 'v4.3.1', 'body': '初始技能正文', **fields,
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_projects_are_filtered_and_an_existing_skill_stays_with_its_project(self):
        first, second = (self.create_skill(project) for project in self.projects)
        for project, skill in zip(self.projects, (first, second)):
            response = self.admin.get(self.path, {'project': project.pk})
            self.assertEqual([item['id'] for item in response.data], [skill['id']])
        path = f"{self.path}{first['id']}/"
        self.assertEqual(self.admin.patch(path, {'project': self.projects[1].pk}, format='json').status_code, 400)
        self.assertEqual(self.member.get(self.path, {'project': self.projects[0].pk}).status_code, 403)
        self.assertEqual(self.admin.delete(path).status_code, 204)
        self.assertEqual(self.admin.get(path).status_code, 404)
        self.assertEqual(self.admin.get(f"{self.path}{second['id']}/").status_code, 200)

    def test_platform_rules_are_optional_global_and_only_use_published_revisions(self):
        for kind in ('module', 'overview'):
            skill = self.create_skill(self.projects[0], kind=kind)
            self.admin.post(f"{self.path}{skill['id']}/publish/")
        scopes = []
        for project in self.projects:
            version = project.versions.first()
            case = Case.objects.create(project=project, version=version, module='配置', title='查看',
                                       steps='打开', expected='显示')
            scopes.append(dict(project=project.pk, version=version.pk, case=case.pk))

        def preview(index=0):
            return self.admin.get(self.path + 'precheck/', scopes[index]).data

        data = dict(kind='platform', name='通用规则', body='规则一', rules={'require_data': True})
        self.assertEqual(self.member.post(self.path, data, format='json').status_code, 403)
        result = self.admin.post(self.path, data, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        pk = result.data['id']
        url = f'{self.path}{pk}/'
        self.assertEqual([s['id'] for s in self.admin.get(self.path, {'kind': 'platform'}).data], [pk])
        self.assertEqual([s['kind'] for s in preview()['skills']], ['overview', 'module'])
        self.assertFalse(preview()['policy']['require_data'])
        self.assertEqual(self.admin.post(url + 'publish/').status_code, 200)
        self.assertEqual([s['kind'] for s in preview()['skills']], ['platform', 'overview', 'module'])
        self.assertTrue(preview(1)['policy']['require_data'])
        self.assertIn('缺少匹配的已发布模块skill', preview(1)['issues'])
        self.assertEqual(self.admin.patch(url, {'body': '规则二'}, format='json').status_code, 200)
        self.assertEqual(preview()['skills'][0]['body'], '规则一')
        result = self.admin.post(url + 'publish/')
        self.assertEqual([r['body'] for r in result.data['revisions']], ['规则一', '规则二'])
        self.assertEqual(preview(1)['skills'][0]['number'], 2)
        self.assertEqual(self.admin.delete(url).status_code, 204)
        self.assertFalse(preview()['policy']['require_data'])
        self.assertEqual(preview(1)['skills'], [])

    def test_platform_and_project_skills_cannot_change_scope_or_share_a_sensor(self):
        data = dict(kind='platform', name='全局', body='通用约定')
        for field in [dict(project=self.projects[0].pk), dict(library='dev_library'),
                      dict(software_version='v1'), dict(module='配置'), dict(rules={'reuse_sensor_ip': '192.0.2.1'}),
                      dict(kind='overview', software_version='v4.3.1')]:
            self.assertEqual(self.admin.post(self.path, data | field, format='json').status_code, 400)
        platform = self.admin.post(self.path, data, format='json').data
        project = self.create_skill(self.projects[0])
        for skill, changes in [(platform, dict(kind='overview', project=self.projects[0].pk, software_version='v4.3.1')),
                               (project, dict(kind='platform', project=None, module='', software_version='')),
                               (project, dict(project=None))]:
            response = self.admin.patch(f"{self.path}{skill['id']}/", changes, format='json')
            self.assertEqual(response.status_code, 400)

    def test_same_precondition_and_module_do_not_share_permissions_between_projects(self):
        first, second = self.projects
        library = Version.Category.TEST_LIBRARY
        grant = self.create_skill(first, kind='overview', library=library, rules={'prepare_sensor': True})
        self.assertEqual(self.admin.post(f"{self.path}{grant['id']}/publish/").status_code, 200)
        for project in (first, second):
            version = project.versions.get(category=library)
            module = self.create_skill(project, library=library)
            self.assertEqual(self.admin.post(f"{self.path}{module['id']}/publish/").status_code, 200)
            case = Case.objects.create(project=project, version=version, module='配置', title='查看采集记录',
                                       preconditions='传感器已连接', steps='打开报表', expected='显示连接状态')
            result = self.admin.get(self.path + 'precheck/', dict(
                project=project.pk, version=version.pk, case=case.pk,
            ))
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.data['issues'], [])
            policy = result.data['policy']['preparation']
            if project == first:
                self.assertEqual(policy['skill_scope'], {})
            else:
                self.assertNotIn('sensor', policy)
                self.assertIn('未授权', policy['sensor_check_reason'])

    def test_preparation_mode_is_scoped_to_overview_and_clears_old_grant(self):
        skill = self.create_skill(self.projects[0], kind='overview', rules={'prepare_sensor': True})
        path = f"{self.path}{skill['id']}/"
        result = self.admin.patch(path, {'rules': {'preparation_mode': 'skill', 'reuse_sensor_ip': '192.0.2.5'}}, format='json')
        self.assertEqual(result.data['rules'], {'preparation_mode': 'skill', 'reuse_sensor_ip': '192.0.2.5'})
        result = self.admin.patch(path, {'rules': {'preparation_mode': 'check'}}, format='json')
        self.assertEqual(result.data['rules'], {'preparation_mode': 'check'})
        module = self.create_skill(self.projects[0], rules={'preparation_mode': 'skill'})
        self.assertNotIn('preparation_mode', module['rules'])

    def test_failure_recovery_requires_explicit_published_permission_and_preserve_wins(self):
        project = self.projects[0]
        version = project.versions.get(category=Version.Category.DEV_LIBRARY)
        case = Case.objects.create(project=project, version=version, module='配置', title='查看',
                                   steps='打开', expected='显示')
        scope = {'project': project.pk, 'version': version.pk, 'case': case.pk}
        def recovery():
            return self.admin.get(self.path + 'precheck/', scope).data['policy'].get('failure_recovery')
        module = self.create_skill(project, library=version.category, rules={'failure_recovery': 'cancel_empty'})
        self.assertIsNone(recovery())
        self.admin.post(f"{self.path}{module['id']}/publish/", {}, format='json')
        self.assertEqual(recovery(), 'cancel_empty')
        overview = self.create_skill(project, library=version.category, kind='overview',
                                     rules={'failure_recovery': 'preserve'})
        self.admin.post(f"{self.path}{overview['id']}/publish/", {}, format='json')
        self.assertEqual(recovery(), 'preserve')

    def test_precheck_uses_the_same_version_and_only_published_rules(self):
        project = self.projects[0]
        execution = project.versions.get(category=Version.Category.DEV_LIBRARY)
        baseline = project.versions.get(category=Version.Category.TEST_LIBRARY)
        case = Case.objects.create(project=project, version=execution, module='配置', title='修改',
                                   steps='打开\n保存', expected='可编辑<br />保存成功')
        Case.objects.create(project=project, version=execution, is_deleted=True, title='已删除')
        other = Case.objects.create(project=project, version=baseline, title='其他库')
        url = self.path + 'precheck/'
        scope = {'project': project.pk, 'version': execution.pk}
        self.assertEqual(self.member.get(url, scope).status_code, 403)
        self.assertEqual([item['id'] for item in self.admin.get(url, scope).data], [case.pk])
        self.assertEqual(self.admin.get(url, {**scope, 'case': other.pk}).status_code, 404)
        self.assertEqual(self.admin.get(url, {**scope, 'project': self.projects[1].pk}).status_code, 404)
        scope['case'] = case.pk
        module = self.create_skill(project, library=execution.category, rules={'verification': 'step'})
        self.assertTrue(self.admin.get(url, scope).data['issues'])
        overview = self.create_skill(project, library=execution.category, kind='overview',
                                     rules={'ready_condition': '窗口就绪', 'require_data': True})
        for skill in (module, overview, self.create_skill(project, library=baseline.category)):
            self.admin.post(f"{self.path}{skill['id']}/publish/", {}, format='json')
        path = f"{self.path}{module['id']}/"
        self.admin.patch(path, {'rules': {'verification': 'final'}, 'module': '其他模块'}, format='json')
        snapshot = self.admin.get(url, scope).data
        self.assertEqual([s['id'] for s in snapshot['skills']], [overview['id'], module['id']])
        self.assertEqual(snapshot['policy']['ready_condition'], ['窗口就绪'])
        self.assertEqual(snapshot['policy']['verification'], 'step')
        self.assertEqual(snapshot['actions'], ['打开', '保存'])
        self.assertEqual(snapshot['assertions'], ['可编辑', '保存成功'])
        self.assertEqual(snapshot['issues'], [f"技能要求填写测试数据（{overview['name']} · R1）"])
        case.test_data = '测试库'
        case.expected = '成功'
        case.save()
        self.assertIn('逐行对应', self.admin.get(url, scope).data['issues'][0])

    def test_platform_prepares_only_nonempty_case_conditions_without_a_skill_control_list(self):
        project = self.projects[0]
        version = project.versions.get(category=Version.Category.DEV_LIBRARY)
        case = Case.objects.create(project=project, version=version, module='配置', title='修改',
                                   preconditions='已进入设置页', steps='保存', expected='已保存')
        module = self.create_skill(project, library=version.category)
        self.admin.post(f"{self.path}{module['id']}/publish/", {}, format='json')
        policy_url = self.path + 'preparation-policy/'
        scope = {'project': project.pk, 'version': version.pk, 'case': case.pk}

        def policy():
            response = self.admin.get(self.path + 'precheck/', scope)
            self.assertEqual(response.status_code, 200, response.data)
            return response.data['policy']

        self.assertEqual(policy()['preparation'], {
            'mode': 'goal', 'planner': 'midscene', 'list_mode': 'select', 'max_actions': 10, 'timeout_seconds': 600,
        })
        settings = {'enabled': True, 'max_actions': 2, 'timeout_seconds': 80}
        self.assertEqual(self.member.post(policy_url, settings, format='json').status_code, 403)
        for bad in [dict(settings, max_actions=11), dict(settings, timeout_seconds=0),
                    dict(settings, targets=['设置'])]:
            self.assertEqual(self.admin.post(policy_url, bad, format='json').status_code, 400)
        self.assertEqual(self.admin.post(policy_url, settings, format='json').status_code, 200)
        self.assertEqual(self.admin.get(policy_url).data, dict(settings, list_mode='select'))
        self.assertEqual(policy()['preparation'], {
            'mode': 'goal', 'planner': 'midscene', 'list_mode': 'select', 'max_actions': 2, 'timeout_seconds': 80,
        })
        case.preconditions = '当前库为“测试_示例”。允许自动新建测试工件库“测试_示例”。'
        case.save()
        self.assertEqual(policy()['preparation']['list_mode'], 'select')
        self.assertNotIn('allow_test_data', policy()['preparation'])
        # An obsolete switch must neither restrict creation nor raise the operation budget.
        old = dict(settings, allow_test_data=True)
        self.assertEqual(self.admin.post(policy_url, old, format='json').status_code, 200)
        self.assertNotIn('allow_test_data', policy()['preparation'])
        self.assertEqual(policy()['preparation']['max_actions'], 2)
        for mode in ('read', 'off'):
            self.assertEqual(self.admin.post(policy_url, dict(settings, list_mode=mode), format='json').status_code, 200)
            self.assertEqual(policy()['preparation'].get('list_mode', 'off'), mode)
        self.assertEqual(self.admin.post(policy_url, dict(settings, list_mode='any'), format='json').status_code, 400)
        case.preconditions = '   '
        case.save()
        self.assertNotIn('preparation', policy())
        case.preconditions = '已进入设置页'
        case.save()
        self.admin.post(policy_url, dict(settings, enabled=False), format='json')
        self.assertNotIn('preparation', policy())
        self.assertFalse(policy()['check_preconditions'])

    def test_explicit_desktop_preconditions_cannot_be_omitted(self):
        project = self.projects[0]
        version = project.versions.get(category=Version.Category.DEV_LIBRARY)
        case = Case.objects.create(project=project, version=version, module='配置', title='修改',
                                   steps='保存', expected='已保存')
        skill = self.create_skill(project, library=version.category, rules={'check_preconditions': True})
        self.admin.post(f"{self.path}{skill['id']}/publish/", {}, format='json')
        scope = {'project': project.pk, 'version': version.pk, 'case': case.pk}
        url = self.path + 'precheck/'
        self.assertIn('前置条件', self.admin.get(url, scope).data['issues'][0])
        case.preconditions = '主界面可见'
        case.save()
        snapshot = self.admin.get(url, scope).data
        self.assertFalse(snapshot['issues'])
        self.assertEqual(snapshot['policy']['verification'], 'final')
        self.assertTrue(snapshot['policy']['check_preconditions'])

    def test_sensor_reuse_is_optional_and_never_replaces_connection_tests(self):
        project = self.projects[0]
        version = project.versions.get(category=Version.Category.DEV_LIBRARY)
        case = Case.objects.create(project=project, version=version, module='配置', title='读取配置',
                                   steps='连接传感器\n读取配置', expected='显示配置')
        skill = self.create_skill(project, kind='overview', rules={'reuse_sensor_ip': '192.0.2.1'})
        path = f"{self.path}{skill['id']}/"
        self.admin.post(path + 'publish/')
        scope = {'project': project.pk, 'version': version.pk, 'case': case.pk}

        def check(**changes):
            Case.objects.filter(pk=case.pk).update(**changes)
            return self.admin.get(self.path + 'precheck/', scope).data

        self.assertEqual(check()['policy']['sensor_setup']['last'], 1)
        self.assertNotIn('sensor_setup', check(title='连接传感器测试')['policy'])
        self.assertNotIn('sensor_setup', check(title='读取配置', test_item='重连测试')['policy'])
        self.assertNotIn('sensor_setup', check(test_item='', expected='传感器列表可见')['policy'])
        self.assertNotIn('sensor_setup', check(expected='显示配置', steps='连接传感器并保存\n读取配置')['policy'])
        self.assertNotIn('sensor_setup', check(steps='连接传感器\n必须执行连接检查')['policy'])
        self.assertIn('IP', check(steps=case.steps, test_data='传感器 192.0.2.2')['issues'][0])
        self.assertEqual(self.admin.patch(path, {'rules': {'reuse_sensor_ip': 'invalid'}}, format='json').status_code, 400)
        self.assertEqual(self.admin.patch(path, {'rules': {'reuse_sensor_ip': ''}}, format='json').status_code, 200)
        self.admin.post(path + 'publish/')
        self.assertNotIn('sensor_setup', check(test_data='')['policy'])

    def test_skill_sensor_connection_is_an_explicit_application_grant(self):
        skill = self.create_skill(self.projects[0], kind='overview', rules={'prepare_sensor': True})
        path = f"{self.path}{skill['id']}/"
        self.assertTrue(skill['rules']['prepare_sensor'])
        result = self.admin.patch(path, {'rules': {'reuse_sensor_ip': '192.0.2.7'}}, format='json')
        self.assertEqual(result.data['rules'], {'prepare_sensor': True, 'reuse_sensor_ip': '192.0.2.7'})
        disabled = self.admin.patch(path, {'rules': {'prepare_sensor': False}}, format='json')
        self.assertEqual(disabled.data['rules'], {'prepare_sensor': False})
        module = self.create_skill(self.projects[0], rules={'prepare_sensor': True})
        self.assertNotIn('prepare_sensor', module['rules'])

    def test_rules_reject_invalid_modes_and_keep_unchanged_constraints_on_patch(self):
        skill = self.create_skill(self.projects[0], rules={'require_data': True, 'ready_condition': '首页'})
        path = f"{self.path}{skill['id']}/"
        for invalid in ({'verification': 'unsupported'}, {'script': 'test'}, {'ready_condition': 'x' * 801}):
            self.assertEqual(self.admin.patch(path, {'rules': invalid}, format='json').status_code, 400)
        edited = self.admin.patch(path, {'rules': {'require_data': False}}, format='json')
        self.assertEqual(edited.data['rules'], {'require_data': False, 'ready_condition': '首页'})

    def test_saving_a_draft_preserves_published_revisions(self):
        skill = self.create_skill(self.projects[0])
        self.assertTrue(skill['has_draft'])
        self.assertEqual(skill['revisions'], [])
        path = f"{self.path}{skill['id']}/"
        published = self.admin.post(path + 'publish/', {}, format='json').data
        self.assertFalse(published['has_draft'])
        self.assertEqual(published['revisions'][0]['number'], 1)
        Version.objects.create(project=self.projects[0], name='v4.3.2')
        edited = self.admin.patch(path, {'body': '修改后的正文', 'software_version': 'v4.3.2'}, format='json').data
        self.assertTrue(edited['has_draft'])
        self.assertEqual(edited['software_version'], 'v4.3.2')
        self.assertEqual(edited['revisions'][0]['body'], '初始技能正文')
        self.assertEqual(edited['revisions'][0]['software_version'], 'v4.3.1')
        published = self.admin.post(path + 'publish/', {}, format='json').data
        self.assertEqual([item['number'] for item in published['revisions']], [1, 2])
        retried = self.admin.post(path + 'publish/', {}, format='json').data
        self.assertEqual(retried['revisions'], published['revisions'])

    def test_skill_requires_a_version_in_its_project_and_library(self):
        project = self.projects[1]
        data = {'project': project.pk, 'library': 'dev_library', 'name': '概览', 'kind': 'overview', 'body': '说明'}
        for version in ({}, {'software_version': ''}, {'software_version': 'v4.3.1'}):
            response = self.admin.post(self.path, {**data, **version}, format='json')
            self.assertEqual(response.status_code, 400)
            self.assertIn('software_version', response.data)

        legacy = ApplicationSkill.objects.create(project=project, library='case_library', name='旧草稿',
                                                 kind='overview', body='说明')
        path = f'{self.path}{legacy.pk}/'
        self.assertEqual(self.admin.post(path + 'publish/', {}, format='json').status_code, 400)
        self.assertEqual(self.admin.patch(path, {'software_version': 'v4.3.1'}, format='json').status_code, 200)
        self.assertEqual(self.admin.patch(path, {'software_version': ''}, format='json').status_code, 400)
        self.assertEqual(self.admin.post(path + 'publish/', {}, format='json').status_code, 200)

    def test_library_is_saved_on_the_skill_and_preserved_in_the_published_revision(self):
        legacy = self.create_skill(self.projects[0])
        self.assertEqual(legacy['library'], '')
        skill = self.create_skill(self.projects[0], library='case_library')
        path = f"{self.path}{skill['id']}/"
        self.assertEqual(skill['library'], 'case_library')
        published = self.admin.post(path + 'publish/', {}, format='json').data
        self.assertEqual(published['revisions'][0]['library'], 'case_library')
        edited = self.admin.patch(path, {'library': 'dev_library'}, format='json').data
        self.assertEqual(edited['library'], 'dev_library')
        self.assertEqual(edited['revisions'][0]['library'], 'case_library')
        invalid = self.admin.patch(path, {'library': 'unknown'}, format='json')
        self.assertEqual(invalid.status_code, 400)

    def test_module_choices_match_library_and_version_and_keep_the_selected_name(self):
        project, other_project = self.projects
        baseline = Version.objects.create(project=project, name='v1', category=Version.Category.TEST_LIBRARY)
        execution = Version.objects.create(project=project, name='v1', category=Version.Category.DEV_LIBRARY)
        next_version = Version.objects.create(project=project, name='v2', category=Version.Category.DEV_LIBRARY)
        other_execution = Version.objects.create(project=other_project, name='v1', category=Version.Category.DEV_LIBRARY)
        module = '端口设置 '
        Case.objects.bulk_create([
            Case(project=project, version=baseline, module='基线配置', title='基线用例'),
            Case(project=project, version=execution, module=module, title='执行用例'),
            Case(project=project, version=execution, module=module, title='重复模块'),
            Case(project=project, version=execution, module='已删除模块', title='已删除用例', is_deleted=True),
            Case(project=project, version=next_version, module='新版本配置', title='另一个执行版本'),
            Case(project=other_project, version=other_execution, module='其他项目配置', title='其他项目用例'),
        ])

        path = '/api/testcases/modules/'
        scope = {'project': project.pk, 'category': Version.Category.DEV_LIBRARY}
        response = self.admin.get(path, {**scope, 'version_name': 'v1'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, [module])
        self.assertCountEqual(self.admin.get(path, scope).data, [module, '新版本配置'])
        self.assertEqual(self.admin.get(path, {'project': project.pk, 'version': baseline.pk}).data, ['基线配置'])

        skill = self.create_skill(project, library=Version.Category.DEV_LIBRARY, software_version='v1', module=module)
        self.assertEqual(skill['module'], module)
        published = self.admin.post(f"{self.path}{skill['id']}/publish/", {}, format='json').data
        self.assertEqual(published['revisions'][0]['module'], module)
