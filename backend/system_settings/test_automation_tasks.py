import base64
import gzip
import json
import tempfile
from pathlib import Path
from django.db import connection
from django.test.utils import CaptureQueriesContext
from datetime import timedelta
from unittest.mock import patch

import requests

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import TestCase as DjangoTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from ai_assistant.models import AiModelConfig
from ai_assistant.services import encrypt_api_key
from projects.models import Project, Version
from testcases.models import TestCase

from .execution_nodes import issue_credential
from .models import AutomationElement, AutomationPage
from .models import ApplicationSkill, AutomationCaseReport, AutomationEvent, AutomationPlan, AutomationTask, ExecutionNode


class AutomationTaskTests(DjangoTestCase):
    path = '/api/automation/tasks/'
    worker_path = '/api/automation/worker/'

    def setUp(self):
        self.files = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(override_settings(AUTOMATION_MEDIA_ROOT=self.files))
        users = get_user_model()
        self.admin = users.objects.create_user(username='auto_admin', role='admin')
        self.tester = users.objects.create_user(username='auto_tester', role='tester')
        for user in (self.admin, self.tester):
            user.must_change_password = False
            user.save(update_fields=['must_change_password'])
        self.project = Project.objects.create(name='测试项目', owner=self.admin)
        self.project.members.add(self.tester)
        self.version = Version.objects.create(project=self.project, name='v1', category=Version.Category.DEV_LIBRARY)
        self.case = TestCase.objects.create(project=self.project, version=self.version, title='保存端口', module='端口',
                                            steps='填写并保存', expected='预期端口 8801', execution_method='automated')
        self.skill = ApplicationSkill.objects.create(project=self.project, library='dev_library', kind='module',
            module='端口', name='设备配置', body='开发中的草稿', revisions=[{
                'number': 1, 'name': '设备配置', 'kind': 'module', 'module': '端口',
                'library': 'dev_library', 'software_version': 'v1', 'body': '已经发布的正文',
            }])
        self.client = APIClient()
        self.client.force_authenticate(self.tester)
        self.node, self.worker = self.make_node('台架一')
        self.other_node, self.other_worker = self.make_node('台架二')
        self.target = {'project': self.project.pk, 'version': self.version.pk, 'device': None}
        self.payload = dict(self.target, name='端口回归', node=self.node.pk, cases=[self.case.pk])

    def make_node(self, name):
        token, digest = issue_credential()
        node = ExecutionNode.objects.create(created_by=self.tester, name=name, platform='windows', location='workstation',
                                            environments=['simulator'], credential_hash=digest, last_seen_at=timezone.now())
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        return node, client

    def create(self):
        result = self.client.post(self.path, self.payload, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        return result.data['id']

    def test_script_repository_selection_is_scoped_and_admin_only(self):
        from unittest.mock import patch
        from .script_assets import source
        url = self.path + 'assets/'
        body = dict(self.target, operation='repositories')
        self.assertEqual(self.client.post(url, body, format='json').status_code, 403)
        self.client.force_authenticate(self.admin)
        remote = b'https://user:secret@example.org/team/demo.git?secret=1'
        responses = {'rev-parse': b'a'*40, 'cat-file': b'', 'remote': remote}
        with patch('system_settings.script_assets.repositories', return_value={'demo': 'D:/demo'}), \
                patch('system_settings.script_assets.git', side_effect=lambda root, cmd, *args: responses[cmd]):
            data = self.client.post(url, body, format='json').data
            self.assertEqual(data['repositories'][0]['url'], 'https://example.org/team/demo.git')
            body.update(operation='configure', alias='../bad', commit='a'*40)
            self.assertEqual(self.client.post(url, body, format='json').status_code, 400)
            body.update(alias='demo', commit='b'*40)
            self.assertEqual(self.client.post(url, body, format='json').status_code, 400)
            body.update(commit='a'*40)
            self.assertEqual(self.client.post(url, body, format='json').status_code, 200)
            self.assertEqual(source(self.project), 'D:/demo')

    def test_repository_removed_or_switched_hides_history_from_current_routes(self):
        from .models import ScriptRelease, ScriptSource, ScriptBinding
        from .script_assets import source_key, routes, fingerprint, scripts_available
        self.client.force_authenticate(self.admin)
        url = self.path + 'assets/'
        with patch('system_settings.script_assets.repositories', return_value={'a': 'D:/a', 'b': 'D:/b'}):
            src = ScriptSource.objects.create(project=self.project, alias='a')
            row = dict(key='case-77', name='Demo', file='cases/demo.yaml', reason='')
            ScriptRelease.objects.create(project=self.project, source_key=source_key(self.project),
                                         repository='a', catalog=[], commit='b'*40)
            original = ScriptRelease.objects.create(project=self.project, source_key=source_key(self.project),
                                                     repository='a', catalog=[row], commit='a'*40)
            binding = dict(self.target, operation='bind', release=original.pk, key=row['key'],
                           case=self.case.pk, fingerprint=fingerprint(self.case))
            self.assertEqual(self.client.post(url, binding, format='json').status_code, 200)
            script = routes(self.project, self.version)[fingerprint(self.case)]
            self.assertTrue(scripts_available(self.project, [{'script': script}]))
            for alias in ('', 'b'):
                src.alias = alias
                src.save()
                result = self.client.get(url, dict(project=self.project.pk, version=self.version.pk)).data
                self.assertEqual(result['rows'], [])
                self.assertIsNone(result['release'])
                self.assertEqual(result['bindings'], [])
                self.assertEqual(len(result['history']), 2)
                self.assertEqual(routes(self.project, self.version), {})
                self.assertFalse(scripts_available(self.project, [{'script': script}]))
                self.assertEqual(self.client.post(url, binding, format='json').status_code, 400)
            second = ScriptRelease.objects.create(project=self.project, source_key=source_key(self.project),
                                                  repository='b', catalog=[row], commit=original.commit)
            self.assertEqual(self.client.get(url, dict(project=self.project.pk, version=self.version.pk)).data['release']['id'], second.pk)
            self.assertFalse(scripts_available(self.project, [{'script': script}]))
            self.assertEqual(ScriptBinding.objects.filter(release=original).count(), 1)
            src.alias = 'a'
            src.save()
            self.assertEqual(self.client.get(url, dict(project=self.project.pk, version=self.version.pk)).data['release']['id'], original.pk)

    def test_script_binding_survives_reimport_and_freezes_route(self):
        self.check_script_route('script')

    def test_hybrid_preserves_ai_snapshot_and_requires_capability(self):
        self.check_script_route('hybrid')

    def check_script_route(self, mode):
        from .models import ScriptRelease
        from .script_assets import source_key
        self.enterContext(patch('system_settings.script_assets.repositories', return_value={'default': 'D:/demo'}))
        from .script_assets import fingerprint
        row = dict(key='case-77', name='保存', file='cases/workpiece-library-creation/contracts.yaml', reason='')
        release = ScriptRelease.objects.create(project=self.project, source_key=source_key(self.project), catalog=[row], commit='a'*40)
        url = self.path + 'assets/'
        binding = dict(self.target, operation='bind', release=release.pk, key=row['key'],
                       case=self.case.pk, fingerprint=fingerprint(self.case))
        self.assertEqual(self.client.post(url, binding, format='json').status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(url, binding, format='json').status_code, 200)
        self.case.is_deleted = True
        self.case.save()
        self.case.pk = None
        self.case.is_deleted = False
        self.case.save()
        self.node.script_enabled = True
        self.node.script_commit = release.commit
        self.node.windows_launch = {'path': 'client.exe'}
        self.node.windows_project = self.project
        self.node.agent_version = 'automation-runner/1.44.0/midscene-desktop'
        self.node.save()
        self.payload.update(cases=[self.case.pk], execution_mode=mode)
        if mode == 'hybrid':
            self.assertIn('1.47', self.client.post(self.path+'preview/', self.payload, format='json').data['issues'][0])
            self.node.agent_version = 'automation-runner/1.47.0/midscene-desktop'
            self.node.save()
        preview = self.client.post(self.path+'preview/', self.payload, format='json').data
        self.assertEqual(preview['issues'], [])
        self.assertEqual(preview['cases'][0]['script']['key'], row['key'])
        self.payload['routing'] = preview['routing']
        task = AutomationTask.objects.get(pk=self.create())
        self.assertEqual('midscene_yaml' in task.cases[0], mode == 'hybrid')
        self.assertEqual(bool(task.cases[0]['script'].get('ai_fallback')), mode == 'hybrid')
        self.payload['execution_mode'] = 'hybrid'
        self.case.steps = 'changed'
        self.case.save()
        self.assertEqual(self.client.post(self.path, self.payload, format='json').status_code, 409)
        self.payload['execution_mode'] = 'script'
        self.assertEqual(self.client.post(self.path, self.payload, format='json').status_code, 400)
        claim = dict(project=self.project.pk, engine='midscene-desktop', windows_launch=self.node.windows_launch)
        url = self.worker_path+'claim/'
        self.assertEqual(self.worker.post(url, claim, format='json').status_code, 409)
        claim.update(script_project=self.project.pk, script_commit=release.commit, midscene_yaml=True, model_source='platform')
        if mode == 'hybrid':
            claim.update(midscene_test='midscene-test/v1', page_recovery=True, goal_preparation=True)
            self.assertEqual(self.worker.post(url, claim, format='json').status_code, 409)
            claim.update(script_ai_fallback=True)
        result = self.worker.post(url, claim, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertNotIn('options', result.data['cases'][0]['script'])
        self.assertEqual(result.data['cases'][0]['script']['commit'], release.commit)
        if mode == 'script':
            self.assertIsNone(result.data['vision_model'])

    def test_case_preview_reads_the_task_snapshot_and_respects_project_access(self):
        self.case.preconditions = '已打开设置'
        self.case.test_data = '名称 A  工位'
        self.case.save()
        pk = self.create()
        self.case.steps = '修改后的步骤'
        self.case.test_data = '修改后的数据'
        self.case.save()
        url = f'{self.path}{pk}/cases/'
        preview = self.client.get(f'{url}{self.case.pk}/')
        self.assertEqual(preview.status_code, 200)
        self.assertIn('no-store', preview['Cache-Control'])
        self.assertEqual(preview.data['id'], self.case.pk)
        self.assertEqual(preview.data['test_data'], '名称 A  工位')
        self.assertEqual(preview.data['preconditions'], '已打开设置')
        self.assertEqual(preview.data['steps'], '填写并保存')
        self.assertEqual(preview.data['expected'], '预期端口 8801')
        self.assertNotIn('skills', preview.data)
        self.assertNotIn('midscene_yaml', preview.data)
        self.assertNotIn('test_data', self.client.get(f'{self.path}{pk}/').data['cases'][0])
        self.assertEqual(self.client.get(f'{url}{self.case.pk + 1}/').status_code, 404)
        self.project.members.remove(self.tester)
        self.assertEqual(self.client.get(f'{url}{self.case.pk}/').status_code, 404)

    def test_delete_result_removes_events_and_screenshots_but_keeps_sources(self):
        plan = AutomationPlan.objects.create(project=self.project, version=self.version, name='保留计划')
        pk = self.create()
        AutomationTask.objects.filter(pk=pk).update(status='completed', plan=plan)
        event = AutomationEvent.objects.create(task_id=pk, sequence=1, case_id=self.case.pk, step='检查',
                                               outcome='passed', is_result=True, screenshot=b'jpeg', has_screenshot=True)
        url = f'{self.path}{pk}/'
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(f'{url}evidence/{event.pk}/').status_code, 404)
        self.assertFalse(AutomationEvent.objects.filter(pk=event.pk).exists())
        self.assertTrue(AutomationPlan.objects.filter(pk=plan.pk).exists())
        self.assertTrue(TestCase.objects.filter(pk=self.case.pk, is_deleted=False).exists())
        self.assertTrue(ExecutionNode.objects.filter(pk=self.node.pk).exists())

    def test_batch_delete_reports_preserves_execution_logs_and_excludes_fallback_replays(self):
        ids = [self.create() for _ in range(3)]
        AutomationTask.objects.filter(pk__in=ids).update(started_at=timezone.now(), status='completed')
        for pk in ids:
            AutomationEvent.objects.create(task_id=pk, case_id=self.case.pk, sequence=1, step='日志',
                                           outcome='passed', is_result=True, screenshot=b'jpeg', has_screenshot=True)
        for pk in (ids[0], ids[2]):
            AutomationCaseReport.objects.create(task_id=pk, case_id=self.case.pk, dump_gzip=b'dump')
        url = self.path + 'reports/batch-delete/'
        response = self.client.post(url, {'ids': ids[:2]}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['deleted'], 2)
        self.assertEqual(AutomationCaseReport.objects.get().task_id, ids[2])
        self.assertEqual([r['id'] for r in self.client.get(self.path + 'reports/').data['results']], ids[2:])
        for pk in ids[:2]:
            base = f'{self.path}{pk}/'
            self.assertEqual(self.client.get(base + 'report/').status_code, 404)
            self.assertEqual(self.client.get(base + f'report/{self.case.pk}/').status_code, 404)
            self.assertEqual(self.client.get(base).data['events'][0]['step'], '日志')
            self.assertEqual(AutomationEvent.objects.get(task_id=pk).screenshot, b'jpeg')
        self.assertEqual(self.client.post(url, {'ids': ids}, format='json').status_code, 404)
        self.assertEqual(AutomationCaseReport.objects.count(), 1)

    def test_batch_report_delete_rejects_live_missing_and_inaccessible_tasks_as_one_group(self):
        first, second = self.create(), self.create()
        AutomationTask.objects.filter(pk=first).update(started_at=timezone.now(), status='completed')
        url = self.path + 'reports/batch-delete/'
        payload = {'ids': [first, second]}
        self.assertEqual(self.client.post(url, {'ids': []}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 404)
        for state in ('running', 'cancelling'):
            AutomationTask.objects.filter(pk=second).update(started_at=timezone.now(), status=state)
            self.assertEqual(self.client.post(url, payload, format='json').status_code, 409)
        other = Project.objects.create(name='其他项目', owner=self.admin)
        AutomationTask.objects.filter(pk=second).update(project=other, status='completed')
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 404)
        self.assertEqual(self.client.get(self.path + 'reports/').data['count'], 1)

    def test_node_batch_delete_denies_foreign_nodes_is_atomic_and_keeps_task_snapshots(self):
        path = '/api/automation/execution-nodes/'
        url = path + 'batch-delete/'
        ids = [self.node.pk, self.other_node.pk]
        task = self.create()
        ExecutionNode.objects.filter(pk=self.other_node.pk).update(created_by=self.admin)
        self.assertEqual(self.client.post(url, {'ids': ids}, format='json').status_code, 404)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(url, {'ids': []}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, {'ids': [ids[1], 99999]}, format='json').status_code, 404)
        for state in ('queued', 'running', 'cancelling'):
            AutomationTask.objects.filter(pk=task).update(status=state)
            busy = {row['id']: row['has_unfinished_tasks'] for row in self.client.get(path).data}
            self.assertEqual(busy, {ids[0]: True, ids[1]: False})
            self.assertEqual(self.client.post(url, {'ids': ids}, format='json').status_code, 409)
            self.assertEqual(ExecutionNode.objects.count(), 2)
        AutomationTask.objects.filter(pk=task).update(status='completed')
        response = self.client.post(url, {'ids': ids}, format='json')
        self.assertEqual(response.data, {'deleted': 2})
        self.assertFalse(ExecutionNode.objects.exists())
        saved = AutomationTask.objects.get(pk=task)
        self.assertIsNone(saved.node_id)
        self.assertEqual(saved.node_name, self.node.name)
        self.assertIn(self.worker.post('/api/automation/heartbeat/', {}, format='json').status_code, (401, 403))

    def test_batch_delete_only_removes_selected_finished_results(self):
        ids = [self.create() for _ in range(4)]
        for pk, state in zip(ids, ['completed', 'interrupted', 'cancelled', 'completed']):
            AutomationTask.objects.filter(pk=pk).update(status=state)
        result = self.client.post(self.path + 'batch-delete/', {'ids': ids[:3]}, format='json')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data['deleted'], 3)
        self.assertEqual(list(AutomationTask.objects.values_list('pk', flat=True)), [ids[3]])

    def test_active_tasks_block_both_delete_actions_without_partial_deletion(self):
        finished, live = self.create(), self.create()
        AutomationTask.objects.filter(pk=finished).update(status='completed')
        for state in ['queued', 'running', 'cancelling']:
            AutomationTask.objects.filter(pk=live).update(status=state)
            self.assertEqual(self.client.delete(f'{self.path}{live}/').status_code, 409)
            result = self.client.post(self.path + 'batch-delete/', {'ids': [finished, live]}, format='json')
            self.assertEqual(result.status_code, 409)
            self.assertEqual(AutomationTask.objects.count(), 2)
            self.assertEqual(AutomationTask.objects.get(pk=live).status, state)

    def test_batch_delete_rejects_invalid_ids_and_inaccessible_projects(self):
        first, second = self.create(), self.create()
        other = Project.objects.create(name='其他项目', owner=self.admin)
        AutomationTask.objects.all().update(status='completed')
        AutomationTask.objects.filter(pk=second).update(project=other)
        url = self.path + 'batch-delete/'
        for payload in [{}, {'ids': []}, {'ids': '1'}, {'ids': [first, -1]}]:
            self.assertEqual(self.client.post(url, payload, format='json').status_code, 400)
        self.assertEqual(self.client.delete(f'{self.path}{second}/').status_code, 404)
        for pk in [second, second + 1000]:
            self.assertEqual(self.client.post(url, {'ids': [first, pk]}, format='json').status_code, 404)
        self.assertEqual(AutomationTask.objects.count(), 2)

    def claim(self, client):
        return client.post(self.worker_path + 'claim/', self.target, format='json')

    def test_explicit_recovery_policy_requires_a_guarded_runner_even_after_node_change(self):
        self.skill.revisions[0]['rules'] = {'failure_recovery': 'preserve'}
        self.skill.save()
        self.node.agent_version = 'automation-runner/1.21.2/midscene-desktop'
        self.node.save()
        preview = self.client.post(self.path + 'preview/', self.payload, format='json').data
        self.assertIn('1.22', ' '.join(preview['issues']))
        self.node.agent_version = 'automation-runner/1.22/midscene-desktop'
        self.node.save()
        self.create()
        self.target.update(engine='midscene-desktop', model_source='platform')
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.target['step_guard'] = True
        self.assertEqual(self.claim(self.worker).data['cases'][0]['policy']['failure_recovery'], 'preserve')

    def test_list_preparation_requires_matching_worker(self):
        self.case.preconditions = '列表里没有“夹具03”。'
        self.case.save()
        self.node.agent_version = 'automation-runner/1.19/midscene-desktop'
        self.node.save()
        preview = self.client.post(self.path + 'preview/', self.payload, format='json').data
        self.assertIn('1.37', preview['issues'][0])
        self.node.agent_version = 'automation-runner/1.37/midscene-desktop'
        self.node.save()
        self.create()
        self.target.update(engine='midscene-desktop', model_source='platform', midscene_yaml=True,
                           midscene_test='midscene-test/v1', page_recovery=True)
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.target['goal_preparation'] = True
        job = self.claim(self.worker).data
        self.assertEqual(job['cases'][0]['policy']['preparation']['planner'], 'midscene')
        self.assertEqual(job['cases'][0]['policy']['preparation']['list_mode'], 'select')

    def test_preparation_requires_capable_worker_and_records_blocked_separately(self):
        spec = {'mode': 'goal', 'planner': 'midscene', 'list_mode': 'select', 'max_actions': 10, 'timeout_seconds': 600}
        self.case.preconditions = '已进入设置页\n输入框可编辑'
        self.case.save()
        self.node.agent_version = 'automation-runner/1.17/midscene-desktop'
        self.node.save()
        issues = self.client.post(self.path + 'preview/', self.payload, format='json').data['issues']
        self.assertIn('1.37', issues[0])
        self.node.agent_version = 'automation-runner/1.37/midscene-desktop'
        self.node.save()
        pk = self.create()
        self.target.update(engine='midscene-desktop', model_source='platform', preparation=True)
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.target.update(midscene_yaml=True, midscene_test='midscene-test/v1', page_recovery=True,
                           goal_preparation=True)
        job = self.claim(self.worker).data
        self.assertEqual(job['cases'][0]['preconditions'], self.case.preconditions)
        self.assertEqual(job['cases'][0]['policy']['preparation'], spec)
        self.assertEqual(job['cases'][0]['yaml_precondition_starts'], [0, 2])
        issue = dict(field='preconditions', index=0, quote='已进入设置页', status='violation', reason='当前仍在首页')
        event = dict(case_id=self.case.pk, step='前置条件准备结束', outcome='blocked', actual='未进入设置页')
        first = self.send_update(job, 'event', event=dict(event, sequence=1, rule_issues=[issue]))
        self.assertEqual(first.status_code, 200, first.data)
        result = self.send_update(job, 'event', event=dict(event, step='用例结果', sequence=2, is_result=True))
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(self.send_update(job, 'finish').data['status'], 'completed')
        row = self.client.get(self.path + 'reports/').data['results'][0]
        self.assertEqual((row['blocked'], row['failed'], row['errors'], row['uncertain']), (1, 0, 0, 0))
        self.assertEqual(self.client.get(self.path + str(pk) + '/report/').data[0]['outcome'], 'blocked')

    def test_frozen_legacy_preparation_still_checks_runner_capabilities(self):
        pk = self.create()
        stored = AutomationTask.objects.get(pk=pk)
        spec = {'mode': 'case', 'planner': 'midscene', 'list_mode': 'select', 'max_actions': 10,
                'timeout_seconds': 180}
        stored.cases[0].update(preconditions='列表里没有同名记录')
        stored.cases[0]['policy'].update(preparation=spec, check_preconditions=True, verification='final')
        stored.save(update_fields=['cases'])
        self.target.update(engine='midscene-desktop', model_source='platform', preparation=True, case_preparation=True)
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.target['list_preparation'] = True
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.target['midscene_preparation'] = True
        self.assertEqual(self.claim(self.worker).data['cases'][0]['policy']['preparation'], spec)

    def test_original_snapshot_still_requires_its_explicit_controls(self):
        pk = self.create()
        stored = AutomationTask.objects.get(pk=pk)
        spec = {'targets': ['首页'], 'max_actions': 3, 'timeout_seconds': 60}
        stored.cases[0].update(preconditions='首页已打开')
        stored.cases[0]['policy'].update(preparation=spec, check_preconditions=True, verification='final')
        stored.save(update_fields=['cases'])
        self.target.update(engine='midscene-desktop', model_source='platform', preparation=True)
        response = self.claim(self.worker)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['cases'][0]['policy']['preparation'], spec)

    def test_module_exploration_scope_and_runner_capability(self):
        spec = dict(module='端口', goal='核对列表', targets=['端口列表'], rounds=1)
        for invalid in ([dict(spec, module='其他')], [spec, spec], [dict(spec, goal='  ')],
                        [dict(spec, rounds=6)], [dict(spec, targets=['连接传感器'])]):
            response = self.client.post(self.path, dict(self.payload, explorations=invalid), format='json')
            self.assertEqual(response.status_code, 400, response.data)
        self.payload['explorations'] = [spec]
        issues = self.client.post(self.path + 'preview/', self.payload, format='json').data['issues']
        self.assertIn('1.14', issues[0])
        self.node.agent_version = 'automation-runner/1.14/midscene-desktop'
        self.node.save()
        self.create()
        self.target.update(engine='midscene-desktop', model_source='platform')
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.assertEqual(AutomationTask.objects.get().status, 'queued')

    def test_multi_round_exploration_requires_capable_worker_and_preserves_rounds(self):
        self.payload['explorations'] = [dict(module='端口', goal='观察状态', rounds=4)]
        self.node.agent_version = 'automation-runner/1.14/midscene-desktop'
        self.node.save()
        issues = self.client.post(self.path + 'preview/', self.payload, format='json').data['issues']
        self.assertIn('1.15', issues[0])
        self.node.agent_version = 'automation-runner/1.15/midscene-desktop'
        self.node.save()
        self.create()
        self.target.update(engine='midscene-desktop', model_source='platform', module_exploration=True)
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.target.update(exploration_rounds=True)
        self.assertEqual(self.claim(self.worker).data['explorations'][0]['rounds'], 4)

    def test_exploration_has_separate_replay_and_does_not_change_case_verdict(self):
        spec = dict(module='端口', goal='观察端口列表', targets=['端口列表'], rounds=1)
        self.payload['explorations'] = [spec]
        self.target.update(module_exploration=True, skill_catalog=True)
        claim = self.claim_vision(version='1.14')
        self.assertEqual(claim['explorations'], [spec])
        event = dict(sequence=2, step='观察界面', outcome='uncertain', actual='待确认', exploration=1)
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 409)
        result = dict(sequence=1, case_id=self.case.pk, step='用例结果', outcome='passed', is_result=True)
        self.assertEqual(self.send_update(claim, 'event', event=result).data['case_outcome'], 'passed')
        for invalid in (dict(event, case_id=self.case.pk), dict(event, exploration=2), dict(event, is_result=True)):
            self.assertEqual(self.send_update(claim, 'event', event=invalid).status_code, 400)
        for _ in range(2):
            self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)
        self.assertEqual(self.send_update(claim, 'finish').data['status'], 'completed')
        url = self.path + str(claim['id']) + '/'
        detail = self.client.get(url).data
        self.assertEqual(detail['result_count'], 1)
        self.assertEqual(detail['explorations'], [spec])
        self.assertEqual(detail['events'][-1]['exploration'], 1)
        index = self.client.get(url + 'report/').data
        self.assertEqual([row['id'] for row in index], [self.case.pk, 'explore-1'])
        self.assertEqual(index[-1]['event_count'], 1)
        self.assertEqual(self.client.get(url + 'report/explore-1/').data['events'][0]['actual'], '待确认')
        self.assertEqual(len(self.client.get(url + f'report/{self.case.pk}/').data['events']), 1)
        self.assertEqual(self.client.get(url + 'report/explore-2/').status_code, 404)
        row = self.client.get(self.path + 'reports/').data['results'][0]
        self.assertEqual((row['passed'], row['uncertain'], row['errors']), (1, 0, 0))
        self.project.members.remove(self.tester)
        self.assertEqual(self.client.get(url + 'report/explore-1/').status_code, 404)

    def test_stopped_module_skips_exploration_even_if_node_sent_pass(self):
        self.payload['explorations'] = [dict(module='端口', goal='观察状态', rounds=1)]
        self.target.update(module_exploration=True)
        claim = self.claim_vision(version='1.14')
        self.send_update(claim, 'start_case', case_id=self.case.pk)
        AutomationTask.objects.filter(pk=claim['id']).update(stop_case_requested=True)
        result = dict(sequence=1, case_id=self.case.pk, step='用例结果', outcome='passed', is_result=True)
        self.assertEqual(self.send_update(claim, 'event', event=result).data['case_outcome'], 'stopped')
        event = dict(sequence=2, step='开始探索', outcome='passed', exploration=1)
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 409)
        event.update(step='跳过探索', outcome='uncertain')
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)

    def test_claim_shares_published_skill_bodies_and_keeps_case_rules_and_history(self):
        overview = ApplicationSkill.objects.create(
            project=self.project, library='dev_library', kind='overview', name='界面说明',
            body='未发布的内容', revisions=[{
                'number': 2, 'name': '界面说明', 'kind': 'overview', 'module': '',
                'library': 'dev_library', 'software_version': 'v1', 'body': '通用导航',
                'rules': {'forbidden_actions': '禁止删除。'},
            }],
        )
        self.node.agent_version = 'automation-runner/1.13/midscene-desktop'
        self.node.save()
        another = TestCase.objects.create(
            project=self.project, version=self.version, module=self.case.module, title='更改端口',
            steps='修改配置', expected='更改成功', execution_method='automated', test_data='第二组数据',
        )
        self.payload['cases'].append(another.pk)
        pk = self.create()
        original = AutomationTask.objects.get(pk=pk).cases
        overview.revisions.append(dict(overview.revisions[0], number=3, body='任务提交后发布'))
        overview.save()
        self.target.update(engine='midscene-desktop', skill_catalog=True)
        response = self.claim(self.worker)
        self.assertEqual(response.status_code, 200, response.data)
        catalog = response.data['skill_catalog']
        self.assertEqual([(row['id'], row['number']) for row in catalog], [(overview.pk, 2), (self.skill.pk, 1)])
        self.assertEqual([row['body'] for row in catalog], ['通用导航', '已经发布的正文'])
        self.assertEqual(len(response.data['cases']), 2)
        for case, source in zip(response.data['cases'], original):
            self.assertNotIn('skills', case)
            self.assertEqual(case['skill_refs'], [0, 1])
            self.assertEqual(case['policy']['forbidden_actions'], ['禁止删除。'])
            restored = case.copy()
            restored['skills'] = [catalog[i] for i in restored.pop('skill_refs')]
            self.assertEqual(restored, source)
        self.assertEqual(AutomationTask.objects.get(pk=pk).cases, original)

    def send_update(self, claim, operation, client=None, **kwargs):
        return (client or self.worker).post(
            f"{self.worker_path}tasks/{claim['id']}/",
            dict(lease=claim['lease'], operation=operation, **kwargs), format='json',
        )

    def rule_task(self):
        self.node.agent_version = 'automation-runner/1.6/midscene-desktop'
        self.node.save()
        self.skill.revisions[0]['rules'] = {'forbidden_actions': '禁止覆盖。禁止删除。'}
        self.skill.save()
        self.create()
        self.target['engine'] = 'midscene-desktop'
        return self.claim(self.worker).data

    @override_settings(AUTOMATION_SLOW_REQUEST_MS=0, AUTOMATION_SLOW_SQL_MS=0)
    def test_timing_headers_and_redacted_diagnostics(self):
        with self.assertLogs('automation.performance', level='WARNING') as records:
            response = self.client.get(self.path, {'search': 'private-search-value'})
        self.assertIn('queue;dur=', response['Server-Timing'])
        self.assertIn('model;dur=', response['Server-Timing'])
        self.assertIn('slow_sql=', records.output[0])
        self.assertNotIn('private-search-value', records.output[0])

    def test_poll_is_read_only_between_renewals_and_still_detects_stop(self):
        claim = self.rule_task()
        tasks = AutomationTask.objects.filter(pk=claim['id'])
        tasks.update(current_case_id=self.case.pk, stop_case_requested=True)
        with CaptureQueriesContext(connection) as queries:
            response = self.send_update(claim, 'poll')
        self.assertEqual(response.data['stop_case_id'], self.case.pk)
        self.assertFalse(any(q['sql'].startswith('UPDATE') for q in queries))
        tasks.update(lease_until=timezone.now() + timedelta(seconds=100))
        self.assertEqual(self.send_update(claim, 'poll').status_code, 200)
        self.assertGreater(tasks.get().lease_until, timezone.now() + timedelta(seconds=115))
        tasks.update(lease_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.send_update(claim, 'poll').status_code, 409)

    def test_delta_list_log_and_private_screenshot(self):
        claim = self.rule_task()
        pk = claim['id']
        url = f'{self.path}{pk}/'
        first = self.client.get(self.path, {'known': ''}).data
        self.assertEqual(first['ids'], [pk])
        known = {'known': next(iter(first['versions'].values()))}
        self.assertEqual(self.client.get(self.path, known).data['results'], [])
        image = bytes.fromhex('ffd8ff00ffd9')
        event = dict(sequence=2, step='检查', outcome='passed', screenshot=base64.b64encode(image).decode())
        for _ in range(2):
            self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)
        self.assertEqual(len(list(Path(self.files).rglob('*.jpg'))), 1)
        row = AutomationEvent.objects.get(task_id=pk)
        self.assertNotEqual(bytes(row.screenshot), image)
        evidence = url + f'evidence/{row.pk}/'
        self.assertEqual(self.client.get(evidence).content, image)
        self.assertEqual(len(self.client.get(url).data['events']), 1)
        self.assertEqual(self.client.get(url, {'after_id': row.pk}).data['events'], [])
        event.update(sequence=1, case_id=self.case.pk, is_result=True)
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)
        delta = self.client.get(url, {'after_id': row.pk}).data
        self.assertNotIn('cases', delta)
        self.assertEqual([e['sequence'] for e in delta['events']], [1])
        self.assertEqual(self.client.get(url, {'after_id': '-1'}).status_code, 400)
        self.assertEqual(self.client.get(self.path, known).data['results'][0]['result_count'], 1)
        self.send_update(claim, 'finish')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(list(Path(self.files).rglob('*.jpg')))
        self.assertEqual(self.client.get(self.path, known).data['ids'], [])

    def test_retired_element_library_ignores_legacy_worker_fields_and_keeps_logs(self):
        scope = dict(project=self.project, version=self.version, node=self.node, module=self.case.module)
        archived = AutomationElement.objects.create(**scope, name='旧控件', key='a' * 64, kind='tap')
        self.assertEqual(self.client.get('/api/automation/elements/').status_code, 404)
        self.assertEqual(self.client.get('/api/automation/elements/pages/').status_code, 404)
        claim = self.rule_task()
        start = self.send_update(claim, 'start_case', case_id=self.case.pk, element_keys=[archived.key],
                                 element_mode='actions', page_app='b' * 64)
        self.assertEqual(start.status_code, 200, start.data)
        self.assertFalse({'elements', 'element_reporting', 'element_mode', 'page_catalog'} & start.data.keys())
        event = dict(sequence=1, case_id=self.case.pk, step='步骤 1', outcome='passed', actual='操作完成',
                     element_step=1, elements=[{'key': archived.key, 'source': 'reuse'}],
                     page_map={'app': 'b' * 64, 'nodes': []})
        result = self.send_update(claim, 'event', event=event)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(AutomationEvent.objects.get(task_id=claim['id']).actual, '操作完成')
        self.assertEqual(list(AutomationElement.objects.values_list('pk', 'reuses')), [(archived.pk, 0)])
        self.assertFalse(AutomationPage.objects.exists())

    def test_case_report_is_bound_to_run_node_lease_and_project(self):
        claim = self.rule_task()
        pk = claim['id']
        url = f"{self.path}{pk}/report/"
        case_url = f"{url}{self.case.pk}/"
        report = {'sdkVersion': '1.19.2', 'executions': [{'name': '操作', 'tasks': []}]}
        body = gzip.compress(json.dumps(report).encode())

        def upload(client=self.worker, lease=claim['lease'], case_id=self.case.pk, blob=body):
            return client.post(f"{self.worker_path}tasks/{pk}/report/{case_id}/", blob,
                               content_type='application/gzip', HTTP_X_TASK_LEASE=lease)

        self.assertEqual(upload(self.other_worker).status_code, 404)
        self.assertEqual(upload(lease='expired').status_code, 404)
        self.assertEqual(upload(case_id=self.case.pk + 1).status_code, 400)
        for invalid in [b'<html>', gzip.compress(b'{}'), gzip.compress(b'[]')]:
            self.assertEqual(upload(blob=invalid).status_code, 400)
        self.assertEqual(upload().status_code, 204)
        self.assertEqual(upload().status_code, 204)
        self.assertEqual(AutomationCaseReport.objects.count(), 1)
        self.assertEqual(len(list(Path(self.files).rglob('*.json.gz'))), 1)
        self.assertNotEqual(bytes(AutomationCaseReport.objects.get().dump_gzip), body)
        self.assertTrue(self.client.get(url).data[0]['native'])
        data = self.client.get(case_url)
        self.assertEqual(data['Content-Encoding'], 'gzip')
        self.assertEqual(json.loads(gzip.decompress(data.content)), report)
        self.send_update(claim, 'finish', message='中断')
        self.assertEqual(upload().status_code, 404)
        self.project.members.remove(self.tester)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(case_url).status_code, 404)
        self.assertEqual(self.client.get(self.path + 'reports/').data['count'], 0)
        self.client.force_authenticate(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(f'{self.path}{pk}/').status_code, 204)
        self.assertFalse(AutomationCaseReport.objects.exists())
        self.assertFalse(list(Path(self.files).rglob('*.json.gz')))

    def test_report_only_removal_keeps_private_screenshot_and_discards_rejected_upload(self):
        claim = self.rule_task()
        pk = claim['id']
        case_id = self.case.pk
        body = gzip.compress(json.dumps({'sdkVersion': '1', 'executions': [{'tasks': []}]}).encode())
        upload = self.worker.post(f'{self.worker_path}tasks/{pk}/report/{case_id}/', body,
                                  content_type='application/gzip', HTTP_X_TASK_LEASE=claim['lease'])
        self.assertEqual(upload.status_code, 204)
        event = dict(sequence=1, step='截图', outcome='passed', screenshot='/9j/AP/Z', case_id=case_id)
        invalid = dict(event, case_id=case_id + 99)
        self.assertEqual(self.send_update(claim, 'event', event=invalid).status_code, 400)
        self.assertFalse(list(Path(self.files).rglob('*.jpg')))
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)
        self.send_update(claim, 'finish')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.path + 'reports/batch-delete/', {'ids': [pk]}, format='json')
            self.assertEqual(response.status_code, 200)
        self.assertFalse(list(Path(self.files).rglob('*.json.gz')))
        row = AutomationEvent.objects.get(task_id=pk)
        url = f'{self.path}{pk}/evidence/{row.pk}/'
        self.assertEqual(self.client.get(url).content, base64.b64decode(event['screenshot']))
        self.project.members.remove(self.tester)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_guard_interruption_is_visible_even_on_last_case_and_allows_retry(self):
        pk = self.create()
        claim = self.claim(self.worker).data
        event = dict(sequence=1, case_id=self.case.pk, is_result=True, step='用例结果',
                     outcome='uncertain', actual='操作已暂停。无法确认控件。')
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)
        response = self.send_update(claim, 'finish', requires_review=True, message='请核对现场。')
        self.assertEqual(response.data['status'], 'interrupted')
        self.assertEqual(AutomationTask.objects.get(pk=pk).message, '请核对现场。')
        self.assertEqual(self.client.post(f'{self.path}{pk}/retry/').status_code, 201)

    def test_uncertain_verdict_is_separate_from_failure_and_can_retry(self):
        pk = self.create()
        claim = self.claim(self.worker).data
        event = dict(sequence=1, case_id=self.case.pk, is_result=True, step='用例结果',
                     outcome='uncertain', actual='未拍到弹窗')
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)
        self.assertEqual(self.send_update(claim, 'finish').status_code, 200)
        row = self.client.get(self.path + 'reports/').data['results'][0]
        self.assertEqual((row['uncertain'], row['passed'], row['failed'], row['errors']), (1, 0, 0, 0))
        self.assertEqual(self.client.post(f'{self.path}{pk}/retry/').status_code, 201)

    def test_report_rows_include_distinct_runs_and_replay_only_saved_events(self):
        ids = [self.create(), self.create()]
        self.create()  # Not started.
        for pk, outcome in zip(ids, ['passed', 'failed']):
            AutomationTask.objects.filter(pk=pk).update(status='completed', started_at=timezone.now())
            AutomationEvent.objects.create(task_id=pk, sequence=1, step='检查环境', outcome='passed')
            AutomationEvent.objects.create(task_id=pk, sequence=2, step='用例结果', case_id=self.case.pk,
                                           is_result=True, outcome=outcome, has_screenshot=True, screenshot=b'jpeg')
        url = self.path + 'reports/'
        rows = self.client.get(url, {'search': '端口', 'status': 'completed', 'project': self.project.pk}).data['results']
        self.assertEqual([(r['id'], r['passed'], r['failed']) for r in rows], [(ids[1], 0, 1), (ids[0], 1, 0)])
        self.assertEqual(self.client.get(url).data['count'], 2)
        self.assertNotIn('cases', rows[0])
        self.assertFalse(rows[0]['has_native'])
        self.assertTrue(rows[0]['has_events'])
        self.assertFalse(self.client.get(f'{self.path}{ids[0]}/report/').data[0]['native'])
        events = self.client.get(f'{self.path}{ids[0]}/report/{self.case.pk}/').data['events']
        self.assertEqual([e['sequence'] for e in events], [1, 2])
        self.assertEqual(events[1]['image'], 'anBlZw==')

    def test_report_index_lists_all_cases_and_separates_shared_and_per_case_evidence(self):
        pk = self.create()
        ids = [self.case.pk + n for n in range(4)]
        snapshots = [dict(id=value, title='相同标题', module='工件库') for value in ids]
        AutomationTask.objects.filter(pk=pk).update(
            cases=snapshots, case_count=len(ids), current_case_id=ids[2], status='running',
            started_at=timezone.now(), lease_until=timezone.now() + timedelta(minutes=5),
        )
        for seq, case_id in enumerate([None, ids[0], ids[1], ids[0]], start=1):
            AutomationEvent.objects.create(task_id=pk, sequence=seq, case_id=case_id, step='检查',
                                           outcome='failed' if seq == 4 else 'passed', is_result=seq in (3, 4))
        AutomationCaseReport.objects.create(task_id=pk, case_id=ids[1], dump_gzip=b'compressed data')
        url = f'{self.path}{pk}/report/'
        entries = self.client.get(url).data
        self.assertEqual([e['id'] for e in entries], [*ids, 0])
        self.assertEqual([e.get('outcome') for e in entries[:4]], ['failed', 'passed', 'running', 'pending'])
        self.assertEqual([e['event_count'] for e in entries], [2, 1, 0, 0, 1])
        self.assertEqual(entries[0]['module'], '工件库')
        self.assertTrue(entries[1]['native'])
        self.assertNotIn('dump_gzip', entries[1])
        self.assertEqual([e['sequence'] for e in self.client.get(f'{url}0/').data['events']], [1])
        self.assertEqual([e['sequence'] for e in self.client.get(f'{url}{ids[0]}/').data['events']], [2, 4])
        self.assertEqual(self.client.get(f'{url}{ids[3]}/').status_code, 404)
        AutomationTask.objects.filter(pk=pk).update(status='interrupted', current_case_id=None)
        self.assertEqual(self.client.get(url).data[3]['outcome'], 'unstarted')

    def test_report_links_rule_issues_to_original_snapshot_only(self):
        claim = self.rule_task()
        self.skill.revisions[0].update(name='新修订', rules={'forbidden_actions': '禁止保存。'})
        self.skill.save()
        issue = dict(field='forbidden_actions', index=0, quote='禁止删除。', step_number=1,
                     status='violation', reason='步骤要求删除记录')
        event = dict(sequence=1, case_id=self.case.pk, step='技能禁止操作检查', outcome='error')
        for invalid in [dict(index=1), dict(quote='禁止保存。'), dict(step_number=2), dict(status='passed')]:
            event['rule_issues'] = [issue | invalid]
            self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 400)
        event['rule_issues'] = [issue, issue | dict(quote='禁止覆盖。', status='uncertain', reason='无法核对名称')]
        response = self.send_update(claim, 'event', event=event)
        self.assertEqual(response.status_code, 200, response.data)
        report = self.client.get(f"{self.path}{claim['id']}/").data
        first, second = report['events'][0]['rule_issues']
        self.assertEqual(first['skill'], dict(name='设备配置', number=1, id=self.skill.pk, kind='module'))
        self.assertEqual(first['action'], self.case.steps)
        self.assertEqual(first['rule'], '禁止覆盖。禁止删除。')
        self.assertEqual(second['status'], 'uncertain')

    def test_old_rule_error_shows_scope_without_inventing_a_violation(self):
        claim = self.rule_task()
        event = dict(sequence=1, case_id=self.case.pk, step='用例结果', outcome='error', is_result=True,
                     actual='无法确认用例符合技能的禁止操作限制，未操作软件。')
        self.send_update(claim, 'event', event=event)
        report = self.client.get(f"{self.path}{claim['id']}/").data
        issue, = report['events'][0]['rule_issues']
        self.assertEqual(issue['status'], 'legacy')
        self.assertEqual(issue['rule'], '禁止覆盖。禁止删除。')
        self.assertNotIn('quote', issue)

    def test_parallel_submission_and_task_stop_are_isolated_per_node(self):
        payload = dict(self.payload, nodes=[self.node.pk, self.other_node.pk])
        payload.pop('node')
        preview = self.client.post(self.path + 'preview/', payload, format='json')
        self.assertEqual(preview.data['issues'], [])
        self.assertEqual(len(preview.data['cases']), 1)
        created = self.client.post(self.path, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        tasks = created.data['tasks']
        self.assertEqual([task['node'] for task in tasks], payload['nodes'])
        first, second = self.claim(self.worker).data, self.claim(self.other_worker).data
        self.assertEqual(first['cases'], second['cases'])
        self.assertNotEqual(first['lease'], second['lease'])
        self.assertEqual(AutomationTask.objects.filter(status='running').count(), 2)
        self.create()
        self.assertEqual(self.claim(self.worker).status_code, 204)
        for claim, client in [(first, self.worker), (second, self.other_worker)]:
            self.assertEqual(self.send_update(claim, 'start_case', client, case_id=self.case.pk).status_code, 200)
        self.assertEqual(self.client.post(f"{self.path}{first['id']}/cancel/").data['status'], 'cancelling')
        self.assertEqual(self.send_update(first, 'poll').data['status'], 'cancelling')
        self.assertEqual(self.send_update(first, 'finish').data['status'], 'cancelled')
        self.assertEqual(self.send_update(first, 'finish').data['status'], 'cancelled')
        self.assertEqual(self.send_update(second, 'poll', self.other_worker).data['status'], 'running')
        event = dict(sequence=1, step='结果', case_id=self.case.pk, is_result=True, outcome='passed')
        self.send_update(second, 'event', self.other_worker, event=event)
        self.assertEqual(self.send_update(second, 'finish', self.other_worker).data['status'], 'completed')
        for task, outcome in zip(tasks, ['stopped', 'passed']):
            report = self.client.get(f"{self.path}{task['id']}/").data
            self.assertEqual([e['outcome'] for e in report['events']], [outcome])
            self.assertIsNone(report['current_case_id'])
        self.assertEqual(self.client.post(f"{self.path}{first['id']}/retry/").status_code, 201)

    def test_parallel_validation_fails_without_partial_submission(self):
        payload = dict(self.payload, nodes=[self.node.pk, self.other_node.pk])
        self.assertEqual(self.client.post(self.path, payload, format='json').status_code, 400)
        payload.pop('node')
        self.other_node.is_enabled = False
        self.other_node.save()
        for nodes in [[], [self.node.pk] * 2, [self.node.pk, self.other_node.pk]]:
            response = self.client.post(self.path, dict(payload, nodes=nodes), format='json')
            self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(AutomationTask.objects.exists())

    def test_stop_case_wins_over_late_results_and_never_stops_following_case(self):
        another = TestCase.objects.create(project=self.project, version=self.version, module=self.case.module,
            title='修改端口', steps='点击保存', expected='保存成功', execution_method='automated')
        self.payload['cases'].append(another.pk)
        pk = self.create()
        claim = self.claim(self.worker).data
        path = f'{self.path}{pk}/stop-case/'
        body = {'case_id': self.case.pk}
        self.assertEqual(self.client.post(path, body, format='json').status_code, 409)
        self.assertEqual(self.send_update(claim, 'start_case', case_id=self.case.pk).status_code, 200)
        self.assertEqual(self.send_update(claim, 'start_case', case_id=another.pk).status_code, 409)
        self.project.members.remove(self.tester)
        self.assertEqual(self.client.post(path, body, format='json').status_code, 404)
        self.project.members.add(self.tester)
        self.assertEqual(self.client.post(path, body, format='json').status_code, 200)
        self.assertEqual(self.send_update(claim, 'poll').data['stop_case_id'], self.case.pk)
        event = dict(sequence=1, step='结果', case_id=self.case.pk, is_result=True, outcome='passed')
        self.assertEqual(self.send_update(claim, 'event', event=event).status_code, 200)
        self.assertEqual(self.send_update(claim, 'start_case', case_id=another.pk).status_code, 200)
        self.assertEqual(self.client.post(path, body, format='json').status_code, 409)
        self.assertIsNone(self.send_update(claim, 'poll').data['stop_case_id'])
        self.send_update(claim, 'event', event=dict(event, case_id=another.pk, sequence=2))
        self.assertEqual(self.send_update(claim, 'finish').data['status'], 'completed')
        report = self.client.get(f'{self.path}{pk}/').data
        self.assertEqual([e['outcome'] for e in report['events']], ['stopped', 'passed'])
        self.assertEqual(self.client.post(f'{self.path}{pk}/retry/').data['case_count'], 1)

    def claim_vision(self, android=False, version='1.2'):
        self.target.update(engine='midscene-desktop', model_source='platform')
        if android:
            self.node.platform = 'android'
            self.node.android_project = self.project
            self.node.android_serial = 'emulator-5554'
            self.node.android_package = 'com.example.test'
            self.target = dict(engine='midscene-android', target=self.node.android_target, model_source='platform')
        runner_version = tuple(map(int, version.split('.')))
        if runner_version >= (1, 24):
            self.target.update(midscene_yaml=True, midscene_test='midscene-test/v1')
        if runner_version >= (1, 36):
            self.target.update(page_recovery=True, goal_preparation=runner_version >= (1, 37))
        self.node.agent_version = f'automation-runner/{version}/' + self.target['engine']
        self.node.save()
        pk = self.create()
        claim = self.claim(self.worker)
        self.assertEqual(claim.status_code, 200, claim.data)
        self.vision_url = f'{self.worker_path}tasks/{pk}/vision/'
        self.body = {'lease': claim.data['lease'], 'completion': {
            'model': 'qwen3.8-flash', 'stream': True, 'base_url': 'https://untrusted.invalid',
            'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': 'Check screenshot'},
                {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AA=='}}]}],
        }}
        return claim.data

    @staticmethod
    def create_model(name='qwen3.8-flash'):
        return AiModelConfig.objects.create(
            name=name, model_name=name, endpoint='https://models.example.com/v1/',
            api_key_encrypted=encrypt_api_key('private-model-token'), is_current=True, timeout_seconds=42,
        )

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post')
    def test_midscene_defaults_are_independent_of_chat_and_legacy_timeouts(self, post):
        model = self.create_model()
        claim = self.claim_vision(version='1.26')
        vision = claim['vision_model']
        self.assertTrue(vision['midscene_defaults'])
        self.assertEqual(vision['timeout_seconds'], 180)
        self.assertNotIn('step_timeout_seconds', vision)
        model.timeout_seconds = 35
        model.save()
        node = next(n for n in self.client.get(self.path + 'nodes/').data if n['id'] == self.node.pk)
        self.assertEqual(node['vision_model'], vision)
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'choices': [{'message': {'content': 'ok'}}]}
        self.assertEqual(self.worker.post(self.vision_url, self.body, format='json').status_code, 200)
        self.assertEqual(post.call_args.kwargs['timeout'], 180)
        self.assertNotIn('enable_thinking', post.call_args.kwargs['json'])
        self.body['completion']['enable_thinking'] = False
        self.assertEqual(self.worker.post(self.vision_url, self.body, format='json').status_code, 200)
        self.assertIs(post.call_args.kwargs['json']['enable_thinking'], False)
        self.send_update(claim, 'finish')
        report = self.client.get(f"{self.path}{claim['id']}/").data
        self.assertEqual(report['vision_model'], vision)
        android = self.claim_vision(android=True, version='1.26')
        self.assertEqual(android['vision_model'], vision)

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post', side_effect=requests.Timeout)
    def test_model_timeout_reports_the_request_limit_not_the_step_deadline(self, post):
        self.create_model()
        self.claim_vision(version='1.7')
        result = self.worker.post(self.vision_url, self.body, format='json')
        self.assertEqual(result.status_code, 400)
        self.assertIn('单次请求超时（42 秒）', result.data['detail'])
        self.assertIs(result.data['retryable'], True)
        self.assertNotIn('300', result.data['detail'])

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post')
    def test_vision_errors_distinguish_transient_failures_from_rejected_requests(self, post):
        self.create_model()
        self.claim_vision(version='1.39')
        for status in (401, 403, 404, 408, 429, 503):
            with self.subTest(status=status):
                post.return_value.status_code = status
                result = self.worker.post(self.vision_url, self.body, format='json')
                self.assertEqual(result.status_code, 400)
                self.assertIs(result.data['retryable'], status in (408, 429, 503))
        post.return_value.status_code = 429
        post.return_value.json.return_value = {'error': {'code': 'insufficient_quota'}}
        result = self.worker.post(self.vision_url, self.body, format='json')
        self.assertFalse(result.data['retryable'])
        for error, reason, retry in [
            (requests.ConnectionError(ConnectionResetError('secret')), '连接被重置', True),
            (requests.exceptions.ProxyError('secret'), '代理', True),
            (requests.exceptions.SSLError('secret'), 'TLS', False),
            (requests.exceptions.InvalidURL('secret'), '地址', False),
            (requests.ReadTimeout('secret'), '读取响应', True),
        ]:
            post.side_effect = error
            result = self.worker.post(self.vision_url, self.body, format='json')
            self.assertIs(result.data['retryable'], retry)
            self.assertIn(reason, result.data['detail'])
            self.assertNotIn('secret', result.data['detail'])

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post')
    def test_step_timeout_follows_new_claims_and_does_not_interrupt_active_tasks(self, post):
        model = self.create_model()
        claim = self.claim_vision(version='1.7')
        self.assertEqual(claim['vision_model'].get('step_timeout_seconds'), 300)
        model.step_timeout_seconds = 480
        model.save()
        node = next(n for n in self.client.get(self.path + 'nodes/').data if n['id'] == self.node.pk)
        self.assertEqual(node['vision_model']['step_timeout_seconds'], 480)
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'choices': [{'message': {'content': 'ok'}}]}
        self.assertEqual(self.worker.post(self.vision_url, self.body, format='json').status_code, 200)
        self.assertEqual(post.call_args.kwargs['timeout'], 42)
        self.send_update(claim, 'finish')
        report = self.client.get(f"{self.path}{claim['id']}/").data
        self.assertEqual(report['vision_model']['step_timeout_seconds'], 300)
        android = self.claim_vision(android=True, version='1.7')
        self.assertEqual(android['vision_model']['step_timeout_seconds'], 480)

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post')
    def test_vision_pins_model_at_claim_and_keeps_keys_on_platform(self, post):
        model = self.create_model()
        claim = self.claim_vision()
        expected = {'name': model.model_name, 'family': 'qwen3', 'timeout_seconds': 42}
        self.assertEqual(claim['vision_model'], expected)
        report = self.client.get(f"{self.path}{claim['id']}/").data
        self.assertEqual(report['vision_model'], expected)
        node = next(n for n in self.client.get(self.path + 'nodes/').data if n['id'] == self.node.pk)
        self.assertEqual(node['vision_model'], expected)
        model.is_current = False
        model.save()
        self.create_model('qwen3-vl-plus')
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'choices': [{'message': {'content': 'ok'}}], 'extra': 'private-model-token'}
        result = self.worker.post(self.vision_url, self.body, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['choices'][0]['message']['content'], 'ok')
        self.assertEqual(result['Cache-Control'], 'no-store')
        for value in [claim, report, node, result.data]:
            for secret in ['private-model-token', model.api_key_encrypted, 'signature', model.endpoint]:
                self.assertNotIn(secret, str(value))
        self.assertEqual(post.call_args.args[0], 'https://models.example.com/v1/chat/completions')
        opts = post.call_args.kwargs
        self.assertEqual(opts['headers']['Authorization'], 'Bearer private-model-token')
        self.assertEqual(opts['timeout'], 42)
        self.assertFalse(opts['allow_redirects'])
        self.assertEqual(opts['json'], dict(model=model.model_name, messages=self.body['completion']['messages'],
                                            stream=False, enable_thinking=False))
        self.worker.post(f"{self.worker_path}tasks/{claim['id']}/", dict(lease=claim['lease'], operation='finish'), format='json')
        self.create()
        self.assertEqual(self.claim(self.worker).data['vision_model']['family'], 'qwen3-vl')

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post')
    def test_model_invocation_requires_active_lease_and_pinned_destination(self, post):
        model = self.create_model()
        claim = self.claim_vision()
        def send(body, client=None):
            return (client or self.worker).post(self.vision_url, body, format='json').status_code
        self.assertEqual(send(self.body, self.other_worker), 404)
        self.assertEqual(send(dict(self.body, lease='wrong')), 404)
        self.assertIn(send(self.body, APIClient()), [401, 403])
        self.assertEqual(send(dict(self.body, completion=dict(self.body['completion'], model='another'))), 400)
        image = self.body['completion']['messages'][0]['content'][1]['image_url']
        image['url'] = 'https://external.invalid/screenshot'
        self.assertEqual(send(self.body), 400)
        image['url'] = 'data:image/png;base64,AA=='
        model.endpoint = 'https://another.example.com/v1'
        model.save()
        self.assertEqual(send(self.body), 400)
        model.is_enabled = model.is_current = False
        model.save()
        self.assertEqual(send(self.body), 400)
        task = AutomationTask.objects.filter(pk=claim['id'])
        task.update(lease_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(send(self.body), 404)
        task.update(status='cancelling', lease_until=timezone.now() + timedelta(seconds=60))
        self.assertEqual(send(self.body), 404)
        post.assert_not_called()

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post')
    def test_android_uses_platform_and_sanitizes_model_failures(self, post):
        self.create_model()
        self.assertEqual(self.claim_vision(android=True)['vision_model']['family'], 'qwen3')
        post.return_value.status_code = 401
        post.return_value.text = 'private-model-token'
        result = self.worker.post(self.vision_url, self.body, format='json')
        self.assertEqual(result.status_code, 400)
        self.assertIn('鉴权失败', result.data['detail'])
        self.assertNotIn('private-model-token', str(result.data))

    @override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
    @patch('ai_assistant.vision.requests.post')
    def test_stopping_during_vision_discards_the_late_model_action(self, post):
        self.create_model()
        claim = self.claim_vision()
        self.send_update(claim, 'start_case', case_id=self.case.pk)

        def stop_during_call(*args, **kwargs):
            response = self.client.post(f"{self.path}{claim['id']}/stop-case/", {'case_id': self.case.pk}, format='json')
            self.assertEqual(response.status_code, 200)
            return post.return_value

        post.side_effect = stop_during_call
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'choices': [{'message': {'content': 'delayed action'}}]}
        for _ in range(2):
            result = self.worker.post(self.vision_url, self.body, format='json')
            self.assertEqual(result.status_code, 409)
            self.assertNotIn('delayed action', str(result.data))
        post.assert_called_once()

    def test_missing_platform_model_is_actionable_and_legacy_claim_is_unaffected(self):
        self.create()
        legacy = self.claim(self.worker).data
        self.assertIsNone(legacy['vision_model'])
        self.worker.post(f"{self.worker_path}tasks/{legacy['id']}/", dict(lease=legacy['lease'], operation='finish'), format='json')
        self.assertIn('AI模型管理', self.claim_vision()['vision_model']['error'])

    def test_desktop_claims_versions_in_queue_order_even_with_old_config(self):
        launch = {'path': r'D:\Tracking\client.exe', 'arguments': [], 'wait_seconds': 10, 'close_after': False}
        self.node.windows_launch = launch
        self.node.windows_project = self.project
        self.node.agent_version = 'automation-runner/1.30.0/midscene-desktop'
        self.node.save()
        self.target = dict(project=self.project.pk, windows_launch=launch, engine='midscene-desktop')
        second = Version.objects.create(project=self.project, name='v2', category=Version.Category.DEV_LIBRARY)
        queued = []
        for version in (self.version, second):
            queued.append(AutomationTask.objects.create(
                project=self.project, version=version, version_name=version.name, node=self.node,
                node_name=self.node.name, windows_launch=launch, name=version.name, case_count=1,
                cases=[{'id': self.case.pk, 'title': version.name, 'skills': []}],
            ))
        # Omitting the version must not bypass the node's project or launch configuration.
        self.target['windows_launch'] = dict(launch, path=r'D:\Other\client.exe')
        self.assertEqual(self.claim(self.worker).status_code, 400)
        self.target['windows_launch'] = launch
        self.target['project'] = self.project.pk + 1
        self.assertEqual(self.claim(self.worker).status_code, 400)
        self.target['project'] = self.project.pk

        # A legacy desktop runner sends v2 even though the oldest task belongs to v1.
        self.target['version'] = second.pk
        first = self.claim(self.worker)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data['id'], queued[0].pk)
        self.assertEqual(first.data['project'], self.project.pk)
        self.assertEqual(first.data['version'], self.version.pk)
        self.assertEqual(first.data['version_name'], 'v1')
        self.assertEqual(first.data['cases'], queued[0].cases)
        del self.target['version']
        self.assertEqual(self.claim(self.worker).status_code, 204)
        self.assertEqual(self.send_update(first.data, 'finish', message='测试结束').status_code, 200)
        following = self.claim(self.worker)
        self.assertEqual(following.status_code, 200)
        self.assertEqual(following.data['id'], queued[1].pk)
        self.assertEqual(following.data['version'], second.pk)
        self.assertEqual(following.data['version_name'], 'v2')
        self.assertEqual(following.data['windows_launch'], launch)
        self.assertEqual(following.data['cases'], queued[1].cases)

    def test_project_claim_excludes_other_nodes_projects_and_baselines(self):
        other = Project.objects.create(name='other', owner=self.admin)
        foreign = Version.objects.create(project=other, name='v1', category=Version.Category.DEV_LIBRARY)
        baseline = Version.objects.create(project=self.project, name='base', category=Version.Category.TEST_LIBRARY)
        for project, version, node in [
            (other, foreign, self.node), (self.project, foreign, self.node),
            (self.project, baseline, self.node), (self.project, self.version, self.other_node),
        ]:
            AutomationTask.objects.create(project=project, version=version, node=node, cases=[], case_count=0)
        self.target = {'engine': 'midscene-desktop', 'project': self.project.pk}
        self.assertEqual(self.claim(self.worker).status_code, 204)
        self.assertEqual(AutomationTask.objects.filter(status='queued').count(), 4)
        self.target.pop('project')
        self.assertEqual(self.claim(self.worker).status_code, 400)

    def test_new_simulator_accepts_task_version_while_legacy_simulator_stays_pinned(self):
        task_id = self.create()
        self.target.update(engine='simulator', version=self.version.pk + 1)
        self.assertEqual(self.claim(self.worker).status_code, 204)
        self.target.pop('version')
        claimed = self.claim(self.worker)
        self.assertEqual(claimed.status_code, 200)
        self.assertEqual(claimed.data['id'], task_id)
        self.assertEqual(claimed.data['version'], self.version.pk)
        self.assertEqual(claimed.data['version_name'], self.version.name)

    def test_legacy_runner_device_does_not_filter_claims_or_cross_node_project_and_version(self):
        legacy_device = self.project.test_devices.create(name='旧设备')
        selected = self.project.test_devices.create(name='记录设备')
        TestCase.objects.filter(pk=self.case.pk).update(test_device=legacy_device)
        self.payload['device'] = selected.pk
        task_id = self.create()
        self.target['device'] = legacy_device.pk
        for wrong in ('project', 'version'):
            data = dict(self.target, **{wrong: self.target[wrong] + 1})
            self.assertEqual(self.worker.post(self.worker_path + 'claim/', data, format='json').status_code, 204)
        self.assertEqual(self.claim(self.other_worker).status_code, 204)
        selected.is_enabled = False
        selected.save()
        claimed = self.claim(self.worker)
        self.assertEqual(claimed.status_code, 200, claimed.data)
        self.assertEqual(claimed.data['id'], task_id)
        self.assertEqual(claimed.data['device_name'], selected.name)
        self.worker.post(f'{self.worker_path}tasks/{task_id}/',
                         {'lease': claimed.data['lease'], 'operation': 'finish', 'message': '模拟中断'}, format='json')
        selected.delete()
        retry = self.client.post(f'{self.path}{task_id}/retry/', {}, format='json')
        self.assertEqual(retry.status_code, 201, retry.data)
        self.target.pop('device')
        self.assertEqual(self.claim(self.worker).data['device_name'], '记录设备')

    def test_new_device_label_must_belong_to_the_project(self):
        other = Project.objects.create(name='其他项目', owner=self.admin)
        self.payload['device'] = other.test_devices.create(name='外部设备').pk
        self.assertEqual(self.client.post(self.path, self.payload, format='json').status_code, 400)

    def test_claim_and_report_keep_the_queued_snapshot(self):
        id = self.create()
        TestCase.objects.filter(pk=self.case.pk).update(expected='新的预期')
        self.assertEqual(self.claim(self.other_worker).status_code, 204)
        claimed = self.claim(self.worker).data
        self.assertEqual(claimed['id'], id)
        self.assertEqual(claimed['cases'][0]['expected'], '预期端口 8801')
        self.assertEqual(claimed['cases'][0]['skills'][0]['body'], '已经发布的正文')
        self.assertEqual(self.claim(self.worker).status_code, 204)
        update = f'{self.worker_path}tasks/{id}/'
        event = {'lease': claimed['lease'], 'operation': 'event', 'event': {
            'case_id': self.case.pk, 'step': '读回端口', 'sequence': 1, 'outcome': 'failed',
            'is_result': True, 'actual': '端口 8800',
        }}
        self.assertEqual(self.other_worker.post(update, event, format='json').status_code, 404)
        self.assertEqual(self.worker.post(update, event, format='json').status_code, 200)
        self.assertEqual(self.worker.post(update, event, format='json').status_code, 200)
        finish = self.worker.post(update, {'lease': claimed['lease'], 'operation': 'finish'}, format='json')
        self.assertEqual(finish.data['status'], 'completed')
        report = self.client.get(f'{self.path}{id}/').data
        self.assertEqual(report['result_count'], 1)
        self.assertEqual(report['events'][0]['actual'], '端口 8800')
        self.assertEqual(report['cases'][0]['skills'][0]['number'], 1)
        self.assertNotIn('body', report['cases'][0]['skills'][0])
        self.assertEqual(self.client.post(f'{self.path}{id}/retry/', {}, format='json').data['case_count'], 1)

    def test_sensor_setup_is_scoped_to_reviewed_preparation_and_a_capable_worker(self):
        setup = ('1、启动新版本激光跟踪软件，等待主界面和真实工件库列表加载完成\n'
                 '2、点击搜索传感器按钮、等待搜索传感器页面弹出\n'
                 '3、在传感器列表中点击被测传感器卡片，点击连接传感器\n4、检查工件库')
        TestCase.objects.filter(pk=self.case.pk).update(steps=setup)
        ApplicationSkill.objects.create(project=self.project, kind='overview', name='概览', revisions=[{
            'number': 1, 'name': '概览', 'kind': 'overview', 'library': self.version.category,
            'software_version': self.version.name, 'body': '检查连接', 'rules': {'reuse_sensor_ip': '192.0.2.1'},
        }])
        self.node.agent_version = 'automation-runner/1.9/midscene-desktop'
        self.node.save()
        self.assertIn('1.10', self.client.post(self.path + 'preview/', self.payload, format='json').data['issues'][0])
        self.node.agent_version = 'automation-runner/1.10/midscene-desktop'
        self.node.save()
        pk = self.create()
        self.target['engine'] = 'midscene-desktop'
        self.assertEqual(self.claim(self.worker).status_code, 409)
        self.target['sensor_setup'] = True
        job = self.claim(self.worker).data
        self.assertEqual(job['id'], pk)
        self.assertEqual(job['cases'][0]['policy']['sensor_setup'], {'ip': '192.0.2.1', 'first': 2, 'last': 3})
        self.assertEqual(job['cases'][0]['actions'], setup.splitlines())

    def test_structured_checks_block_submission_and_only_desktop_can_claim(self):
        revision = self.skill.revisions[-1]
        revision['rules'] = {'verification': 'step', 'require_data': True, 'require_device': True}
        self.skill.save()
        preview = self.client.post(self.path + 'preview/', self.payload, format='json').data
        self.assertIn('Midscene', preview['issues'][0])
        self.assertIn('测试数据', preview['issues'][1])
        self.assertIn('测试设备', preview['issues'][1])
        self.assertEqual(self.client.post(self.path, self.payload, format='json').status_code, 400)
        self.node.agent_version = 'automation-runner/1.1/midscene-desktop'
        self.node.save()
        self.payload['device'] = self.target['device'] = self.project.test_devices.create(name='设备').pk
        TestCase.objects.filter(pk=self.case.pk).update(test_data='端口 8801')
        task_id = self.create()
        revision['rules']['verification'] = 'final'
        self.skill.save()
        for engine in (None, 'simulator'):
            if engine:
                self.target['engine'] = engine
            self.assertEqual(self.claim(self.worker).status_code, 204)
        self.target['engine'] = 'midscene-desktop'
        claim = self.claim(self.worker).data
        self.assertEqual(claim['id'], task_id)
        self.assertEqual(claim['cases'][0]['policy']['verification'], 'step')
        self.assertEqual(claim['cases'][0]['assertions'], [self.case.expected])

    def test_conflicting_published_modes_are_blocked(self):
        self.node.agent_version = 'automation-runner/1.1/midscene-desktop'
        self.node.save()
        for mode in ('step', 'final'):
            revision = dict(self.skill.revisions[0], rules={'verification': mode})
            ApplicationSkill.objects.create(project=self.project, kind='module', module=self.case.module,
                                            name=mode, body='规则', revisions=[revision])
        result = self.client.post(self.path, self.payload, format='json')
        self.assertEqual(result.status_code, 400)
        self.assertIn('验证方式冲突', result.data['cases'][0])

    def test_node_ownership_checked_on_preview_submission_and_retry(self):
        pk = self.create()
        AutomationTask.objects.filter(pk=pk).update(status='completed')
        for creator in (self.admin, None):
            ExecutionNode.objects.filter(pk=self.node.pk).update(created_by=creator)
            self.assertEqual([n['id'] for n in self.client.get(self.path + 'nodes/').data], [self.other_node.pk])
            multi = dict(self.payload, nodes=[self.other_node.pk, self.node.pk])
            multi.pop('node')
            for body in (self.payload, multi):
                for url in (self.path, self.path + 'preview/'):
                    self.assertEqual(self.client.post(url, body, format='json').status_code, 400)
            self.assertEqual(self.client.post(f'{self.path}{pk}/retry/').status_code, 400)
        self.assertEqual(AutomationTask.objects.count(), 1)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.path, self.payload, format='json').status_code, 201)

    def test_reports_and_task_details_private_even_on_own_node(self):
        pk = self.create()
        AutomationTask.objects.filter(pk=pk).update(created_by=self.admin, started_at=timezone.now(), status='completed')
        base = f'{self.path}{pk}/'
        for suffix in ('', 'reports/'):
            self.assertEqual(self.client.get(self.path + suffix).data['count'], 0)
        for suffix in ('', 'report/', f'report/{self.case.pk}/'):
            self.assertEqual(self.client.get(base + suffix).status_code, 404)
        self.assertEqual(self.client.post(base + 'retry/').status_code, 404)
        self.assertEqual(self.client.post(self.path + 'reports/batch-delete/', {'ids': [pk]}, format='json').status_code, 404)
        AutomationTask.objects.filter(pk=pk).update(created_by=self.tester)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(self.path + 'reports/').data['count'], 1)
        self.assertEqual(self.client.get(base).status_code, 200)

    def test_preflight_permissions_and_cancellation(self):
        self.project.members.remove(self.tester)
        self.assertEqual(self.client.post(self.path, self.payload, format='json').status_code, 404)
        self.project.members.add(self.tester)
        TestCase.objects.filter(pk=self.case.pk).update(steps='')
        preview = self.client.post(self.path + 'preview/', self.payload, format='json')
        self.assertIn('缺少测试步骤', preview.data['issues'][0])
        self.assertEqual(self.client.post(self.path, self.payload, format='json').status_code, 400)
        TestCase.objects.filter(pk=self.case.pk).update(steps='点击保存')
        id = self.create()
        claimed = self.claim(self.worker).data
        self.assertEqual(self.client.post(f'{self.path}{id}/cancel/').data['status'], 'cancelling')
        update = f'{self.worker_path}tasks/{id}/'
        control = {'lease': claimed['lease'], 'operation': 'poll'}
        self.assertEqual(self.worker.post(update, control, format='json').data['status'], 'cancelling')
        finish = self.worker.post(update, dict(control, operation='finish'), format='json')
        self.assertEqual(finish.data['status'], 'cancelled')

    def test_interrupted_finish_replay_does_not_change_diagnostics_or_restart_task(self):
        task_id = self.create()
        claim = self.claim(self.worker).data
        reason = '平台视觉模型请求连接失败（UND_ERR_SOCKET），已重试 1 次。'
        first = self.send_update(claim, 'finish', message=reason)
        self.assertEqual(first.data['status'], 'interrupted')
        original = AutomationTask.objects.get(pk=task_id)
        duplicate = self.send_update(claim, 'finish', message='重复提交')
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.data['status'], 'interrupted')
        task = AutomationTask.objects.get(pk=task_id)
        self.assertEqual(task.message, reason)
        self.assertEqual(task.finished_at, original.finished_at)
        self.assertEqual(self.send_update(claim, 'poll').status_code, 409)
        self.assertEqual(self.send_update(claim, 'finish', client=self.other_worker).status_code, 404)

    def test_expired_lease_is_not_automatically_reclaimed(self):
        id = self.create()
        claim = self.claim(self.worker).data
        AutomationTask.objects.filter(pk=id).update(lease_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.claim(self.worker).status_code, 204)
        self.assertEqual(self.client.get(f'{self.path}{id}/').data['status'], 'interrupted')
        result = self.worker.post(f'{self.worker_path}tasks/{id}/', {'lease': claim['lease'], 'operation': 'poll'}, format='json')
        self.assertEqual(result.status_code, 409)

    def test_hardware_only_node_is_visible_but_cannot_be_selected(self):
        ExecutionNode.objects.filter(pk=self.node.pk).update(environments=['hardware'])
        response = self.client.get(self.path + 'nodes/')
        nodes = {node['id']: node for node in response.data}
        self.assertTrue(nodes[self.node.pk]['online'])
        self.assertFalse(nodes[self.node.pk]['selectable'])
        self.assertEqual(nodes[self.node.pk]['unavailable_reason'], '未勾选模拟器')
        self.assertTrue(nodes[self.other_node.pk]['selectable'])
        result = self.client.post(self.path, self.payload, format='json')
        self.assertEqual(result.status_code, 400)
        self.assertIn('未勾选模拟器', result.data['node'][0])

    def test_module_choices_only_include_automated_cases_in_the_selected_execution_version(self):
        baseline = Version.objects.create(project=self.project, name='基线', category=Version.Category.TEST_LIBRARY)
        ungrouped = TestCase.objects.create(project=self.project, version=self.version, title='无模块',
                                            execution_method='automated')
        TestCase.objects.create(project=self.project, version=self.version, title='人工用例', module=self.case.module)
        TestCase.objects.create(project=self.project, version=self.version, title='已删除', module=self.case.module,
                                execution_method='automated', is_deleted=True)
        TestCase.objects.create(project=self.project, version=baseline, title='基线用例', module=self.case.module,
                                execution_method='automated')

        path = self.path + 'modules/'
        scope = {'project': self.project.pk, 'version': self.version.pk}
        response = self.client.get(path, scope)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual({row['module']: row['case_ids'] for row in response.data},
                         {'': [ungrouped.pk], self.case.module: [self.case.pk]})
        self.assertEqual(self.client.get(path, {**scope, 'version': baseline.pk}).status_code, 400)
        self.project.members.remove(self.tester)
        self.assertEqual(self.client.get(path, scope).status_code, 404)

    def test_large_module_can_be_queued_and_report_steps_beyond_500(self):
        TestCase.objects.bulk_create([
            TestCase(project=self.project, version=self.version, title=f'保存端口 {index}', module=self.case.module,
                     steps=self.case.steps, expected=self.case.expected, execution_method='automated')
            for index in range(30)
        ])
        modules = self.client.get(self.path + 'modules/', {'project': self.project.pk, 'version': self.version.pk}).data
        self.payload['cases'] = modules[0]['case_ids']
        preview = self.client.post(self.path + 'preview/', self.payload, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(len(preview.data['cases']), 31)
        self.assertEqual(preview.data['issues'], [])

        task_id = self.create()
        claimed = self.claim(self.worker).data
        self.assertEqual(len(claimed['cases']), 31)
        result = self.worker.post(f'{self.worker_path}tasks/{task_id}/', {
            'lease': claimed['lease'], 'operation': 'event', 'event': {
                'sequence': 501, 'case_id': self.case.pk, 'step': '用例结果', 'outcome': 'passed', 'is_result': True,
            },
        }, format='json')
        self.assertEqual(result.status_code, 200, result.data)
