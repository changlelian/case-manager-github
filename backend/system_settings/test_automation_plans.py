import json
import yaml
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase as DjangoTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from projects.models import Project, ProjectTestDevice, Version
from testcases.models import TestCase
from .execution_nodes import issue_credential
from .models import ApplicationSkill, AutomationTask, ExecutionNode


class AutomationPlanTests(DjangoTestCase):
    plans = '/api/automation/plans/'
    tasks = '/api/automation/tasks/'

    def make_tester(self, name):
        user = get_user_model().objects.create_user(username=name, role='tester')
        user.must_change_password = False
        user.save(update_fields=['must_change_password'])
        return user

    def setUp(self):
        self.user = self.make_tester('qa')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.project = Project.objects.create(name='测试项目', owner=self.user)
        self.version = Version.objects.create(project=self.project, name='v1', category=Version.Category.DEV_LIBRARY)
        self.scope = {'project': self.project.pk, 'version': self.version.pk}
        self.case = self.make_case('修改名称')
        self.skill = ApplicationSkill.objects.create(
            project=self.project, kind='module', name='配置', module='设置', body='未发布的内容',
            revisions=[{'number': 1, 'name': '配置', 'kind': 'module', 'module': '设置',
                        'library': 'dev_library', 'software_version': 'v1', 'body': '已发布的内容'}],
        )
        token, digest = issue_credential()
        self.node = ExecutionNode.objects.create(
            created_by=self.user,
            name='节点', platform='windows', location='workstation', environments=['simulator'],
            credential_hash=digest, last_seen_at=timezone.now(), agent_version='automation-runner/1.1/midscene-desktop',
        )
        self.worker = APIClient()
        self.worker.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.body = dict(self.scope, cases=[self.case.pk], name='设置回归')

    def make_case(self, title):
        return TestCase.objects.create(
            project=self.project, version=self.version, execution_method='automated',
            title=title, module='设置', steps='打开设置<br>点击保存', expected='出现设置页\n显示保存成功',
        )

    def create(self):
        response = self.client.post(self.plans, self.body, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.id = response.data['id']
        self.path = f'{self.plans}{self.id}/'
        self.revision = response.data['revision']

    def post(self, operation, status=200, **data):
        response = self.client.post(self.path + operation + '/', {'revision': self.revision, **data}, format='json')
        self.assertEqual(response.status_code, status, response.data)
        if status == 200:
            self.revision = response.data['revision']
        return response.data

    def parse(self, **kwargs):
        self.post('parse', method='original', cases=self.body['cases'], **kwargs)

    def task(self, **extra):
        return dict(self.scope, name='回归任务', plan=self.id, node=self.node.pk, plan_revision=self.revision) | extra

    def test_private_approved_plan_cannot_be_submitted_by_project_peer(self):
        self.create()
        self.parse()
        self.post('approve')
        peer = self.make_tester('peer')
        self.project.members.add(peer)
        ExecutionNode.objects.filter(pk=self.node.pk).update(created_by=peer)
        self.client.force_authenticate(peer)
        self.assertEqual(self.client.get(self.plans).data['count'], 0)
        self.assertEqual(self.client.get(self.path).status_code, 404)
        for url in (self.tasks, self.tasks + 'preview/'):
            self.assertEqual(self.client.post(url, self.task(), format='json').status_code, 404)
        peer.role = 'admin'
        self.assertEqual(self.client.get(self.path).status_code, 200)
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 201)

    def test_failure_strategy_is_reviewed_frozen_and_reused_for_retry(self):
        self.body['cases'].append(self.make_case('检查结果').pk)
        self.create()
        self.assertEqual(self.client.get(self.path).data['failure_strategy'], 'continue')
        self.parse()
        self.post('approve')
        def edit(strategy):
            return self.client.patch(self.path, dict(self.body, revision=self.revision, failure_strategy=strategy),
                                     format='json')
        self.assertEqual(edit('other').status_code, 400)
        updated = edit('restart').data
        self.assertEqual((updated['failure_strategy'], updated['status']), ('restart', 'review'))
        self.revision = updated['revision']
        self.post('approve')
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 400)
        self.node.windows_project = self.project
        self.node.windows_launch = {'path': r'D:\Test\App.exe', 'wait_seconds': 5, 'arguments': [], 'close_after': False}
        self.node.agent_version = 'automation-runner/1.28/midscene-desktop'
        self.node.save()
        preview = self.client.post(self.tasks + 'preview/', self.task(), format='json')
        self.assertIn('1.29.0', str(preview.data['issues']))
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 400)
        self.node.agent_version = 'automation-runner/1.29.0/midscene-desktop'
        self.node.save()
        created = self.client.post(self.tasks, self.task(failure_strategy='continue'), format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['failure_strategy'], 'restart')
        self.assertEqual(edit('stop').data['failure_strategy'], 'stop')
        claim = '/api/automation/worker/claim/'
        payload = dict(self.scope, engine='midscene-desktop', model_source='platform', midscene_yaml=True,
                       midscene_test='midscene-test/v1', windows_launch=self.node.windows_launch)
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, case_failure_strategy=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        self.assertEqual(job.data['failure_strategy'], 'restart')
        task = AutomationTask.objects.get(pk=job.data['id'])
        task.status = AutomationTask.Status.INTERRUPTED
        task.save(update_fields=['status'])
        retry = self.client.post(f'{self.tasks}{task.id}/retry/', {}, format='json')
        self.assertEqual(retry.status_code, 201, retry.data)
        self.assertEqual(retry.data['failure_strategy'], 'restart')

    def test_midscene_retry_requires_a_capable_node_and_preserves_one_approved_case(self):
        self.node.windows_project = self.project
        self.node.windows_launch = {'path': r'D:\Test\App.exe', 'wait_seconds': 5, 'arguments': [], 'close_after': False}
        self.node.agent_version = 'automation-runner/1.29.0/midscene-desktop'
        self.node.save()
        self.body['failure_strategy'] = 'retry'
        self.create()
        self.parse()
        self.post('approve')
        preview = self.client.post(self.tasks + 'preview/', self.task(), format='json')
        self.assertIn('1.30.0', str(preview.data['issues']))
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 400)
        self.node.agent_version = 'automation-runner/1.30.0/midscene-desktop'
        self.node.save()
        created = self.client.post(self.tasks, self.task(), format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['failure_strategy'], 'retry')
        claim = '/api/automation/worker/claim/'
        payload = dict(self.scope, engine='midscene-desktop', model_source='platform', midscene_yaml=True,
                       midscene_test='midscene-test/v1', windows_launch=self.node.windows_launch, case_failure_strategy=True)
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, midscene_restart_retry=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        self.assertEqual(job.data['failure_strategy'], 'retry')
        self.assertEqual([case['id'] for case in job.data['cases']], [self.case.pk])
        url = f"/api/automation/worker/tasks/{job.data['id']}/"
        lease = job.data['lease']
        self.assertEqual(self.worker.post(url, dict(lease=lease, operation='start_case', case_id=self.case.pk),
                                          format='json').status_code, 200)
        for seq, outcome in enumerate(['failed', 'passed'], 1):
            event = dict(sequence=seq, case_id=self.case.pk, outcome=outcome, is_result=seq == 2,
                         step='首次执行结果' if seq == 1 else '用例结果')
            response = self.worker.post(url, dict(lease=lease, operation='event', event=event), format='json')
            self.assertEqual(response.status_code, 200, response.data)
            task = AutomationTask.objects.get(pk=job.data['id'])
            self.assertEqual(task.current_case_id, self.case.pk if seq == 1 else None)
        self.assertEqual(list(task.events.filter(is_result=True).values_list('outcome', flat=True)), ['passed'])

    def test_stop_strategy_allows_android_and_cannot_be_claimed_by_legacy_worker(self):
        self.node.platform = 'android'
        self.node.android_project = self.project
        self.node.android_package = 'com.example.app'
        self.node.android_serial = 'emulator-5554'
        self.node.agent_version = 'automation-runner/1.29/midscene-android'
        self.node.save()
        self.body['failure_strategy'] = 'stop'
        self.create()
        self.parse()
        self.post('approve')
        created = self.client.post(self.tasks, self.task(), format='json')
        self.assertEqual(created.status_code, 201, created.data)
        claim = '/api/automation/worker/claim/'
        payload = dict(target=self.node.android_target, engine='midscene-android', model_source='platform',
                       midscene_yaml=True, midscene_test='midscene-test/v1')
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, case_failure_strategy=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        self.assertEqual(job.data['failure_strategy'], 'stop')

    def test_yaml_from_review_through_claim_preserves_preconditions_order_and_inputs(self):
        self.case.preconditions = '首页已打开\n当前库为基准库A'
        self.case.steps = ('1、点击右侧“工件库管理”，选择“新增工件库”。\n'
                           '2、填好操作员和备注，在名称框一次粘贴全部 21 个字符。\n'
                           '3、点击“操作员”，再查看名称末尾。\n4、点击新建窗口的“取消”。\n'
                           '5、点击右侧当前库名，展开工件库列表。')
        self.case.test_data = '工件库名称　ABCD12345678901234567\n操作员　王工\n备注信息　一号工位\n前 20 个字符为 ABCD1234567890123456'
        self.case.expected = '窗口打开\n“确定”禁用，窗口保持打开。\n末位 7 可见\n窗口关闭\n列表未变'
        self.case.save()
        self.create()
        self.parse()
        self.post('approve')
        plan_yaml = self.client.get(self.path).data['items'][0]['midscene_yaml']
        script = yaml.safe_load(plan_yaml)
        self.assertEqual(set(script), {'beforeEach', 'cases'})
        self.assertEqual([n['aiAssert'] for n in script['beforeEach'] if 'aiAssert' in n],
                         self.case.preconditions.splitlines())
        self.assertTrue(any('aiAct' in n for n in script['beforeEach']))
        steps = script['cases'][0]['steps']
        self.assertEqual([n['aiAssert'] for n in steps if 'aiAssert' in n], self.case.expected.splitlines())
        self.assertEqual(steps[:2], [{'aiTap': '工件库管理'}, {'aiTap': '新增工件库'}])
        self.assertEqual(steps[3:6], [
            {'aiInput': {'prompt': '操作员', 'value': '王工'}}, {'aiInput': {'prompt': '备注信息', 'value': '一号工位'}},
            {'aiInput': {'prompt': '工件库名称', 'value': 'ABCD12345678901234567'}}])
        self.assertEqual(steps[7], {'aiTap': '操作员'})
        self.assertEqual(steps[9], {'aiTap': '取消'})
        self.assertNotIn('已发布的内容', plan_yaml)
        self.node.agent_version = 'automation-runner/1.37/midscene-desktop'
        self.node.save()
        body = self.task(midscene_yaml=True)
        preview = self.client.post(self.tasks + 'preview/', body, format='json')
        self.assertEqual(preview.data['cases'][0]['midscene_yaml'], plan_yaml)
        created = self.client.post(self.tasks, body, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        task = AutomationTask.objects.get(pk=created.data['id'])
        self.assertEqual(task.cases[0]['midscene_yaml'], plan_yaml)
        claim = '/api/automation/worker/claim/'
        payload = dict(self.scope, engine='midscene-desktop', model_source='platform', page_recovery=True)
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        self.assertEqual(self.worker.post(claim, dict(payload, midscene_yaml=True), format='json').status_code, 409)
        payload.update(midscene_yaml=True, midscene_test='midscene-test/v1')
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, goal_preparation=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        self.assertEqual(job.data['cases'][0]['midscene_yaml'], plan_yaml)
        self.assertEqual(job.data['cases'][0]['yaml_step_sizes'], [3, 4, 2, 2, 2])
        self.assertEqual(self.client.get(f'{self.tasks}{task.id}/yaml/{self.case.id}/').data['yaml'], plan_yaml)

    def test_yaml_direct_task_requires_capable_worker_and_preserves_ambiguous_steps(self):
        self.case.steps = '点击“首页”，然后根据提示决定是否返回\n在“编号”输入“0000123”'
        self.case.expected = '首页已打开'
        self.case.save()
        payload = dict(self.body, node=self.node.id, midscene_yaml=True)
        self.assertEqual(self.client.post(self.tasks, payload, format='json').status_code, 400)
        self.node.agent_version = 'automation-runner/1.24/midscene-desktop'
        self.node.save()
        self.assertEqual(self.client.post(self.tasks, payload, format='json').status_code, 400)
        self.node.agent_version = 'automation-runner/1.25/midscene-desktop'
        self.node.save()
        created = self.client.post(self.tasks, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        task = AutomationTask.objects.get(pk=created.data['id'])
        script = yaml.safe_load(task.cases[0]['midscene_yaml'])
        self.assertEqual(script['cases'][0]['steps'], [{'aiAct': self.case.steps.splitlines()[0]},
                         {'aiInput': {'prompt': '编号', 'value': '0000123'}}, {'aiAssert': '首页已打开'}])
        task.status = 'completed'
        task.save()
        self.case.steps = '变更后的动作'
        self.case.save()
        retry = self.client.post(f'{self.tasks}{task.id}/retry/', {}, format='json')
        self.assertEqual(retry.status_code, 201, retry.data)
        self.assertEqual(AutomationTask.objects.get(pk=retry.data['id']).cases, task.cases)

    def test_approved_plan_prepares_each_case_from_its_own_conditions(self):
        self.case.preconditions = '用户列表页可见'
        self.case.save()
        no_setup = self.make_case('直接打开设置')
        self.body['cases'].append(no_setup.pk)
        self.create()
        self.parse()
        self.post('approve')
        self.node.agent_version = 'automation-runner/1.37/midscene-desktop'
        self.node.save()
        reviewed = self.client.get(self.path).data['items']
        policies = {item['id']: item['policy'] for item in reviewed}
        self.assertEqual(policies[self.case.pk]['preparation']['mode'], 'goal')
        self.assertEqual(policies[self.case.pk]['preparation']['list_mode'], 'select')
        self.assertNotIn('preparation', policies[no_setup.pk])
        preview = self.client.post(self.tasks + 'preview/', self.task(), format='json').data
        self.assertFalse(preview['issues'])
        self.assertEqual(sum(bool(item['preparation']) for item in preview['cases']), 1)
        response = self.client.post(self.tasks, self.task(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        cases = {item['id']: item for item in AutomationTask.objects.get().cases}
        self.assertEqual(cases[self.case.pk]['preconditions'], self.case.preconditions)
        self.assertEqual(cases[self.case.pk]['policy']['preparation'], policies[self.case.pk]['preparation'])
        self.assertNotIn('preparation', cases[no_setup.pk]['policy'])
        self.assertEqual(cases[self.case.pk]['actions'], ['打开设置', '点击保存'])

    def test_exploration_uses_approved_modules_without_modifying_plan(self):
        self.create()
        self.parse()
        self.post('approve')
        self.node.agent_version = 'automation-runner/1.14/midscene-desktop'
        self.node.save()
        before = self.client.get(self.path).data
        spec = dict(module='设置', goal='观察文字截断', targets=[], rounds=1)
        response = self.client.post(self.tasks, self.task(explorations=[spec]), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        task = AutomationTask.objects.get(pk=response.data['id'])
        self.assertEqual(task.explorations, [spec])
        self.assertEqual(self.client.get(self.path).data, before)
        invalid = self.task(explorations=[dict(spec, module='计划外模块')])
        self.assertEqual(self.client.post(self.tasks, invalid, format='json').status_code, 400)

    def test_approved_plan_runs_on_two_servers_with_independent_launch_configs(self):
        self.create()
        self.parse()
        self.post('approve')
        _, digest = issue_credential()
        other = ExecutionNode.objects.create(
            created_by=self.user,
            name='服务器二', platform='windows', location='server', environments=['hardware'],
            credential_hash=digest, last_seen_at=timezone.now(), agent_version='automation-runner/1.3/midscene-desktop',
            windows_project=self.project, windows_launch={'path': r'D:\测试\client.exe'},
        )
        data = self.task(nodes=[self.node.pk, other.pk])
        data.pop('node')
        response = self.client.post(self.tasks, data, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        first, second = response.data['tasks']
        self.assertEqual(first['plan_revision'], self.revision)
        self.assertEqual(second['plan_revision'], self.revision)
        self.assertEqual(first['windows_app'], '')
        self.assertEqual(second['windows_app'], other.windows_launch['path'])
        self.assertEqual(AutomationTask.objects.get(pk=first['id']).cases,
                         AutomationTask.objects.get(pk=second['id']).cases)

    def test_windows_launch_pinned_to_project_task_and_worker(self):
        admin = APIClient()
        user = self.make_tester('node_owner')
        user.role = 'admin'
        admin.force_authenticate(user)
        url = f'/api/automation/execution-nodes/{self.node.pk}/'
        config = dict(path=r'D:\测试 目录\客户端.exe', arguments=['--mode', '测试 1'], wait_seconds=15, close_after=False)
        body = dict(windows_project=self.project.pk, environments=['hardware'],
                    windows_launch=dict(path='"D:/测试 目录/客户端.exe"', arguments=config['arguments']))
        for bad in ['client.exe', r'\\server\shared\client.exe', r'D:\..\test.exe', 'D:/app.exe -a', 'D:/app.bat']:
            result = admin.patch(url, body | {'windows_launch': {'path': bad}}, format='json')
            self.assertEqual(result.status_code, 400, bad)
        self.assertEqual(admin.patch(url, {'windows_launch': config}, format='json').status_code, 400)
        saved = admin.patch(url, body, format='json')
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(saved.data['windows_launch'], config)
        self.assertEqual(saved.data['status'], 'pending')
        listed = self.client.get(self.tasks + 'nodes/').data[0]
        self.assertFalse(listed['selectable'])
        self.assertEqual(listed['windows_launch'], config)
        heartbeat = '/api/automation/heartbeat/'
        beat = dict(agent_version=self.node.agent_version, windows_launch=config, project=self.project.pk)
        for change in [{'windows_launch': None}, {'project': self.project.pk + 1}, {'agent_version': 'simulator'}]:
            self.assertEqual(self.worker.post(heartbeat, beat | change, format='json').status_code, 400)
        self.assertEqual(self.worker.post(heartbeat, beat, format='json').status_code, 200)
        self.create()
        self.parse()
        self.post('approve')
        task = self.client.post(self.tasks, self.task(windows_launch={'path': 'D:/other.exe'}), format='json')
        self.assertEqual(task.status_code, 201, task.data)
        self.assertEqual(task.data['windows_app'], config['path'])
        clear = {'windows_launch': None, 'environments': ['simulator']}
        self.assertEqual(admin.patch(url, clear, format='json').status_code, 400)
        claim = '/api/automation/worker/claim/'
        request = dict(self.scope, engine='midscene-desktop', windows_launch=config)
        for change in [{'windows_launch': dict(config, arguments=[])}, {'engine': 'simulator'}, {'project': 9999}]:
            self.assertEqual(self.worker.post(claim, request | change, format='json').status_code, 400)
        job = self.worker.post(claim, request, format='json')
        self.assertEqual(job.status_code, 200, job.data)
        self.assertEqual(job.data['windows_launch'], config)
        update = f"/api/automation/worker/tasks/{task.data['id']}/"
        self.worker.post(update, dict(operation='finish', message='中断', lease=job.data['lease']), format='json')
        manual = admin.patch(url, clear, format='json')
        self.assertEqual(manual.status_code, 200, manual.data)
        self.assertIsNone(manual.data['windows_project'])
        self.assertEqual(self.worker.post(heartbeat, beat, format='json').status_code, 400)
        self.assertEqual(self.worker.post(heartbeat, {}, format='json').status_code, 200)
        self.assertEqual(self.client.post(f"{self.tasks}{task.data['id']}/retry/").status_code, 400)

    def test_windows_launch_project_isolation(self):
        other = Project.objects.create(name='其他项目', owner=self.make_tester('other_owner'))
        ExecutionNode.objects.filter(pk=self.node.pk).update(
            windows_project=other, windows_launch={'path': r'C:\other.exe'})
        self.assertEqual(self.client.get(self.tasks + 'nodes/').data, [])
        result = self.client.post(self.tasks, self.body | {'node': self.node.pk}, format='json')
        self.assertEqual(result.status_code, 400)
        self.assertIn('无权使用', result.data['node'][0])

    def test_android_target_pinned_from_registration_to_report(self):
        admin = APIClient()
        user = self.make_tester('node_owner')
        user.role = 'admin'
        admin.force_authenticate(user)
        path = '/api/automation/execution-nodes/'
        heartbeat = '/api/automation/heartbeat/'
        body = dict(name='安卓终端', platform='android', location='server', environments=['hardware'],
                    android_serial='emulator-5554', android_project=self.project.pk, android_package='com.example.test')
        for attrs in [{'android_serial': ''}, {'android_package': 'invalid package'}, {'android_project': None}]:
            self.assertEqual(admin.post(path, body | attrs, format='json').status_code, 400)
        result = self.client.post(path, body, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(admin.post(path, body | {'name': '重复'}, format='json').status_code, 400)
        key = result.data['id']
        worker = APIClient()
        worker.credentials(HTTP_AUTHORIZATION='Bearer ' + result.data['credential'])
        target = worker.get(heartbeat).data
        self.assertEqual(target, {'package': 'com.example.test', 'serial': 'emulator-5554', 'project': self.project.pk})
        self.assertEqual(worker.post(heartbeat, {}, format='json').status_code, 400)
        beat = dict(agent_version='automation-runner/1.1/midscene-android', target=target)
        self.assertEqual(worker.post(heartbeat, beat, format='json').status_code, 200)
        self.create()
        self.parse()
        self.post('approve')
        data = self.task(node=key)
        self.assertEqual(self.client.post(self.tasks + 'preview/', data, format='json').data['issues'], [])
        task = self.client.post(self.tasks, data, format='json')
        self.assertEqual(task.status_code, 201, task.data)
        self.assertEqual(task.data['android_package'], body['android_package'])
        new_target = {'android_package': 'com.example.other'}
        self.assertEqual(admin.patch(f'{path}{key}/', new_target, format='json').status_code, 400)
        claim = '/api/automation/worker/claim/'
        payload = dict(engine='midscene-android', target=target)
        self.assertEqual(worker.post(claim, dict(self.scope, engine='midscene-desktop'), format='json').status_code, 400)
        self.assertEqual(worker.post(claim, payload | {'target': {}}, format='json').status_code, 400)
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 400)
        job = worker.post(claim, payload, format='json')
        self.assertEqual(job.status_code, 200, job.data)
        self.assertEqual(job.data['android_target'], target)
        self.assertEqual(job.data['cases'][0]['actions'], ['打开设置', '点击保存'])
        self.assertEqual(worker.post(claim, payload, format='json').status_code, 204)
        update = f"/api/automation/worker/tasks/{task.data['id']}/"
        event = dict(sequence=1, step='用例结果', case_id=self.case.pk, is_result=True, outcome='failed')
        worker.post(update, dict(operation='event', lease=job.data['lease'], event=event), format='json')
        finished = worker.post(update, dict(operation='finish', lease=job.data['lease']), format='json')
        self.assertEqual(finished.data['status'], 'completed')
        self.assertEqual(admin.patch(f'{path}{key}/', new_target, format='json').data['status'], 'pending')
        self.assertEqual(worker.post(heartbeat, beat, format='json').status_code, 400)
        beat['target'] = worker.get(heartbeat).data
        self.assertEqual(worker.post(heartbeat, beat, format='json').status_code, 200)
        report_url = f"{self.tasks}{task.data['id']}/"
        self.assertEqual(self.client.get(report_url).data['android_package'], 'com.example.test')
        self.assertEqual(self.client.post(report_url + 'retry/').status_code, 400)

    def test_android_project_isolation(self):
        other = Project.objects.create(name='另一个项目', owner=self.make_tester('other_owner'))
        ExecutionNode.objects.filter(pk=self.node.pk).update(platform='android', android_project=other,
            android_serial='target-id', android_package='com.example.test', agent_version='1.1/midscene-android')
        self.assertEqual(self.client.get(self.tasks + 'nodes/').data, [])
        self.create()
        self.parse()
        self.post('approve')
        result = self.client.post(self.tasks, self.task(), format='json')
        self.assertEqual(result.status_code, 400)
        self.assertIn('无权使用', result.data['node'][0])

    def test_guard_rules_do_not_lock_review_to_final_verification(self):
        self.skill.revisions[0]['rules'] = {'ready_condition': '窗口就绪', 'forbidden_actions': '禁止删除'}
        self.skill.save()
        self.case.steps = '打开设置\n填写名称\n点击保存'
        self.case.save()
        self.create()
        self.parse()
        row = self.client.get(self.path).data['items'][0]
        self.assertEqual(row['policy']['verification'], 'auto')
        self.assertEqual(row['verification'], 'final')
        self.assertEqual(row['steps'][-1]['expected'], self.case.expected)
        self.assertEqual(row['policy']['forbidden_actions'], ['禁止删除'])
        self.post('edit-case', case=self.case.pk, verification='step', test_data='',
                  steps=[{'action': '打开设置', 'expected': '设置页可见'},
                         {'action': '填写名称', 'expected': '名称已填写'},
                         {'action': '点击保存', 'expected': '显示保存成功'}])
        self.post('approve', confirm_risks=True)
        response = self.client.post(self.tasks, self.task(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        snapshot = AutomationTask.objects.get().cases[0]
        self.assertEqual(snapshot['assertions'], ['设置页可见', '名称已填写', '显示保存成功'])
        self.assertEqual(snapshot['policy']['ready_condition'], ['窗口就绪'])
        self.assertEqual(snapshot['policy']['verification'], 'step')

    def test_review_edit_freeze_and_reuse(self):
        self.create()
        self.post('approve', status=400)
        self.parse()
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 400)
        data = self.post('edit-case', case=self.case.pk, steps=[{'action': '保存名称', 'expected': '名称为 A'}],
                         verification='step', test_data='A')
        self.assertEqual(data['items'][0]['source']['test_data'], '')
        self.assertEqual(self.post('approve')['status'], 'approved')
        first = self.task()
        self.assertEqual(self.client.post(self.tasks, self.task(cases=[self.case.pk]), format='json').status_code, 400)
        for _ in range(2):
            result = self.client.post(self.tasks, first, format='json')
            self.assertEqual(result.status_code, 201, result.data)
            self.assertEqual(result.data['plan_revision'], self.revision)
        self.assertEqual(AutomationTask.objects.count(), 2)
        changed = self.post('edit-case', case=self.case.pk, steps=[{'action': '改名', 'expected': '名称为 B'}],
                            verification='final', test_data='B')
        self.assertEqual(changed['status'], 'review')
        self.assertEqual(self.client.post(self.tasks, first, format='json').status_code, 409)
        self.assertEqual(self.client.delete(f'{self.path}?revision={self.revision}').status_code, 204)
        self.assertEqual(AutomationTask.objects.first().plan_name, '设置回归')
        claim = '/api/automation/worker/claim/'
        self.assertEqual(self.worker.post(claim, self.scope, format='json').status_code, 204)
        result = self.worker.post(claim, dict(self.scope, engine='midscene-desktop'), format='json')
        frozen = result.data['cases'][0]
        self.assertEqual(frozen['actions'], ['保存名称'])
        self.assertEqual(frozen['assertions'], ['名称为 A'])
        self.assertEqual(frozen['test_data'], 'A')
        self.assertEqual(frozen['skills'][0]['body'], '已发布的内容')

    @patch('system_settings.plan_steps._current_enabled_model')
    @patch('system_settings.plan_steps._post_model_messages')
    def test_reparse_one_or_all_preserves_other_edits_and_revokes_plan_approval(self, provider, model):
        second = self.make_case('只读')
        self.body['cases'].append(second.pk)
        self.create()
        self.post('parse', method='original', cases=[self.case.pk])
        self.post('approve', status=400)
        self.post('parse', method='original', cases=[second.pk])
        self.post('edit-case', case=second.pk, steps=[{'action': '人工操作', 'expected': '人工预期'}],
                  verification='final', test_data='人工数据')
        approved = self.post('approve')
        self.assertEqual(approved['parsed_count'], 2)
        self.assertEqual(approved['status'], 'approved')
        self.post('parse', status=409, method='ai', cases=[self.case.pk])
        provider.assert_not_called()
        provider.return_value = 'invalid'
        self.post('parse', status=400, method='ai', cases=[self.case.pk], replace_existing=True)
        self.assertEqual(self.client.get(self.path).data['status'], 'approved')
        provider.return_value = json.dumps({
            'steps': [{'action': '进入设置', 'expected': '设置页'}, {'action': '保存配置', 'expected': '保存成功'}],
            'verification': 'step', 'risks': [],
        })
        self.post('parse', method='ai', cases=[self.case.pk], replace_existing=True)
        detail = self.client.get(self.path).data
        self.assertEqual((detail['status'], detail['parsed_count']), ('review', 2))
        self.assertIsNone(detail['approved_at'])
        self.assertEqual(detail['items'][0]['steps'][0]['action'], '进入设置')
        self.assertEqual(detail['items'][1]['test_data'], '人工数据')
        self.assertEqual(detail['items'][1]['method'], 'manual')
        rejected = self.client.post(self.tasks, self.task(), format='json')
        self.assertEqual(rejected.status_code, 400)
        self.assertIn('请先审核执行计划', str(rejected.data))
        self.post('parse', method='ai', cases=[second.pk], replace_existing=True)
        self.assertEqual([i['method'] for i in self.post('approve')['items']], ['ai', 'ai'])
        self.parse(replace_existing=True)
        reparsed = self.client.get(self.path).data
        self.assertEqual(reparsed['status'], 'review')
        self.assertEqual([i['method'] for i in reparsed['items']], ['original', 'original'])
        self.assertEqual(reparsed['items'][1]['test_data'], second.test_data)
        self.assertEqual(reparsed['items'][0]['steps'][0]['action'], '打开设置')
        self.assertEqual(self.post('approve')['status'], 'approved')

    def test_changed_source_only_reparses_affected_cases(self):
        second = self.make_case('只读')
        self.body['cases'].append(second.pk)
        self.create()
        self.parse()
        self.post('edit-case', case=second.pk, steps=[{'action': '自定义动作', 'expected': '已修改'}],
                  verification='final', test_data='')
        self.post('approve')
        TestCase.objects.filter(pk=self.case.pk).update(status='pass')
        self.assertEqual(self.client.get(self.path).data['status'], 'approved')
        TestCase.objects.filter(pk=self.case.pk).update(steps='更新的操作')
        detail = self.client.get(self.path).data
        self.assertEqual((detail['status'], detail['parsed_count']), ('stale', 1))
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 409)
        self.parse(status=409)
        self.post('parse', method='original', cases=[self.case.pk])
        plan = self.post('approve', confirm_risks=True)
        self.assertEqual(plan['items'][1]['steps'][0]['action'], '自定义动作')
        self.skill.revisions.append({**self.skill.revisions[0], 'number': 2, 'rules': {'require_data': True}})
        self.skill.save()
        self.assertEqual(self.client.get(self.path).data['parsed_count'], 0)
        self.assertEqual(self.client.post(self.tasks + 'preview/', self.task(), format='json').status_code, 409)
        self.parse()
        self.post('approve', status=400, confirm_risks=True)
        TestCase.objects.filter(pk=second.pk).update(is_deleted=True)
        self.assertEqual(self.client.get(self.path).data['items'][1]['state'], 'missing')
        update = dict(self.body, cases=[self.case.pk], revision=self.revision)
        result = self.client.patch(self.path, update, format='json')
        self.assertEqual(result.data['case_count'], 1)
        self.assertEqual(self.client.patch(self.path, update, format='json').status_code, 409)

    def test_role_scope_and_execution_library(self):
        manual = self.make_case('手工')
        manual.execution_method = 'manual'
        manual.save()
        options = self.client.get(self.plans + 'options/', self.scope)
        self.assertEqual([case['id'] for case in options.data], [self.case.pk])
        body = dict(self.body, cases=[manual.pk])
        self.assertEqual(self.client.post(self.plans, body, format='json').status_code, 400)
        self.create()
        stranger = self.make_tester('other')
        self.client.force_authenticate(stranger)
        self.assertEqual(self.client.get(self.plans).data['count'], 0)
        self.assertEqual(self.client.get(self.path).status_code, 404)
        self.assertEqual(self.client.get(self.plans + 'options/', self.scope).status_code, 404)
        stranger.role = 'viewer'
        self.assertEqual(self.client.get(self.plans).status_code, 403)
        self.client.force_authenticate(self.user)
        self.version.category = Version.Category.TEST_LIBRARY
        self.version.save()
        self.assertEqual(self.client.post(self.plans, self.body, format='json').status_code, 400)
        self.assertEqual(self.client.get(self.path).data['status'], 'stale')

    @patch('system_settings.plan_steps._current_enabled_model')
    @patch('system_settings.plan_steps._post_model_messages')
    def test_model_proposal_failure_and_human_review(self, provider, model):
        self.create()
        provider.return_value = '模型返回了错误结果'
        self.post('parse', status=400, method='ai', cases=[self.case.pk])
        self.assertEqual(self.client.get(self.path).data['parsed_count'], 0)
        provider.return_value = json.dumps({
            'steps': [{'action': '保存配置', 'expected': '已保存'}], 'verification': 'final',
            'risks': ['输入值待确认'], 'test_data': '不应覆盖原始数据',
        })
        self.post('parse', method='ai', cases=[self.case.pk])
        payload = json.loads(provider.call_args.args[1][1]['content'])
        self.assertEqual(payload['skills'][0]['body'], '已发布的内容')
        self.assertEqual(payload['case']['title'], self.case.title)
        item = self.client.get(self.path).data['items'][0]
        self.assertEqual(item['test_data'], '')
        self.assertEqual(item['method'], 'ai')
        self.assertEqual([row['action'] for row in item['steps']], ['打开设置', '点击保存'])
        self.assertTrue(any('前序' in risk for risk in item['risks']))
        self.post('approve', status=400)
        self.post('approve', confirm_risks=True)
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 201)
        self.assertEqual(provider.call_count, 2)

    def test_yaml_literal_values_and_unconfirmed_actions_are_not_lost(self):
        from .midscene_yaml import build_yaml

        action = '点击“设置”，查看状态然后删除'
        source = build_yaml(dict(id=1, title='测试', preconditions='变量示例 $' + '{HOME}',
                                 actions=[action, '在“编号”输入“1e3”', '等待面板加载完成'],
                                 assertions=['页面打开', '已填写', '已显示'], policy={'verification': 'step'},
                                 test_data='环境变量示例 $' + '{HOME}'))
        self.assertNotIn('$' + '{', source)
        script = yaml.safe_load(source)
        self.assertEqual(script['beforeEach'], [{'aiAssert': '变量示例 $' + '{CM_DOLLAR}{HOME}'}])
        first, second, wait = script['cases'][0]['steps'][::2]
        self.assertEqual(first, {'aiAct': action})
        self.assertIn('"1e3"', source)
        self.assertEqual(second['aiInput']['value'], '1e3')
        self.assertEqual(wait, {'aiWaitFor': '面板加载完成'})

    def test_native_retry_compiles_frozen_inputs_and_preserves_two_space_presses(self):
        from .midscene_yaml import freeze_yaml

        case = dict(id=10617, title='连续空格', module='新建工件库', preconditions='已连接\n列表里没有“夹具03”。',
                    test_data='工件库名称　夹具03\n操作员　王工\n备注信息　A  工位',
                    actions=['按测试数据填写工件库名称和操作员标签下方的可编辑输入框。',
                             '在备注框输入 A，按两次空格键，再输入“工位”。'],
                    assertions=['名称正确', '备注保留两个空格'], policy={'verification': 'step'})
        legacy = freeze_yaml(case, native=False)
        self.assertIn('tasks:', legacy['midscene_yaml'])
        native = freeze_yaml(legacy)
        self.assertIs(freeze_yaml(native), native)
        self.assertNotIn('yaml_format', legacy)
        self.assertEqual(native['yaml_step_sizes'], [3, 5])
        doc = yaml.safe_load(native['midscene_yaml'])
        self.assertEqual(doc['beforeEach'], [{'aiAssert': t} for t in case['preconditions'].splitlines()])
        steps = doc['cases'][0]['steps']
        self.assertEqual([s['aiInput']['value'] for s in steps if 'aiInput' in s], ['夹具03', '王工', 'A', '工位'])
        self.assertEqual(steps[4:6], [{'aiKeyboardPress': 'Space'}] * 2)
        self.assertEqual(steps[6]['aiInput']['options']['mode'], 'typeOnly')
        enabled = dict(case, policy=dict(case['policy'], preparation={'list_mode': 'read'}))
        before = yaml.safe_load(freeze_yaml(enabled)['midscene_yaml'])['beforeEach']
        self.assertEqual([next(iter(s)) for s in before], ['aiAssert', 'aiAct', 'aiAssert', 'aiAct'])
        self.assertIn('不要选择', before[1]['aiAct'])
        # A conflicting name is an assertion failure, not a failed UI action.
        self.assertNotIn('夹具03', before[1]['aiAct'])
        self.assertNotIn('没有', before[1]['aiAct'])
        self.assertEqual(before[2], {'aiAssert': '列表里没有“夹具03”。'})
        named = dict(enabled, preconditions='1、设备列表里不存在“B”。')
        self.assertIn('设备列表', yaml.safe_load(freeze_yaml(named)['midscene_yaml'])['beforeEach'][0]['aiAct'])
        absent = dict(enabled, preconditions='3、本次新名称在列表中不存在。')
        self.assertNotIn('本次新名称', yaml.safe_load(freeze_yaml(absent)['midscene_yaml'])['beforeEach'][0]['aiAct'])

    def test_platform_skill_is_pinned_at_review_and_requires_a_compatible_midscene_worker(self):
        published = dict(number=1, name='通用', kind='platform', module='', software_version='', body='已审核')
        skill = ApplicationSkill.objects.create(kind='platform', name='通用', body='草稿', revisions=[published])
        self.create()
        self.parse()
        self.post('approve')
        body = self.task(midscene_yaml=True)
        self.node.agent_version = 'automation-runner/1.27/midscene-desktop'
        self.node.save()
        preview = self.client.post(self.tasks + 'preview/', body, format='json')
        self.assertIn('1.28', str(preview.data['issues']))
        self.node.agent_version = 'automation-runner/1.28/midscene-desktop'
        self.node.save()
        task = self.client.post(self.tasks, body, format='json')
        self.assertEqual(task.status_code, 201, task.data)
        skill.revisions.append(dict(published, number=2, body='后来发布'))
        skill.save()
        self.assertEqual(self.client.get(self.path).data['status'], 'stale')
        claim = '/api/automation/worker/claim/'
        payload = dict(self.scope, engine='midscene-desktop', model_source='platform',
                       midscene_yaml=True, midscene_test='midscene-test/v1', skill_catalog=True)
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, platform_skill=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        self.assertEqual(job.data['skill_catalog'][0]['body'], '已审核')
        self.assertEqual(job.data['cases'][0]['skill_refs'], [0, 1])

    def test_page_recovery_is_frozen_for_a_capable_node_even_without_preconditions(self):
        self.create()
        self.parse()
        self.post('approve')
        body = self.task(midscene_yaml=True)
        self.node.agent_version = 'automation-runner/1.35.0/midscene-desktop'
        self.node.save()
        preview = self.client.post(self.tasks + 'preview/', body, format='json')
        self.assertEqual(preview.data['page_recovery']['unsupported'], [self.node.name])
        self.node.agent_version = 'automation-runner/1.36.0/midscene-desktop'
        self.node.save()
        preview = self.client.post(self.tasks + 'preview/', body, format='json')
        self.assertEqual(preview.data['page_recovery']['unsupported'], [])
        self.assertIsNone(preview.data['cases'][0]['preparation'])
        task = self.client.post(self.tasks, body, format='json')
        self.assertEqual(task.status_code, 201, task.data)
        payload = dict(self.scope, engine='midscene-desktop', model_source='platform',
                       midscene_yaml=True, midscene_test='midscene-test/v1', skill_catalog=True)
        claim = '/api/automation/worker/claim/'
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, page_recovery=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        case = job.data['cases'][0]
        self.assertEqual(case['policy']['page_recovery'], {'max_actions': 3, 'timeout_seconds': 90})
        self.assertNotIn('preparation', case['policy'])
        self.assertEqual(case['midscene_yaml'], preview.data['cases'][0]['midscene_yaml'])

    def test_page_recovery_respects_disabled_preparation_and_lower_limits(self):
        from .automation_tasks import freeze_for_node, page_recovery_limits
        self.assertIsNone(page_recovery_limits({'enabled': False}))
        limits = page_recovery_limits({'enabled': True, 'max_actions': 1, 'timeout_seconds': 20})
        self.assertEqual(limits, {'max_actions': 1, 'timeout_seconds': 20})
        case = dict(id=1, title='查看', module='设置', actions=['打开'], expected='可见',
                    policy={'verification': 'final'})
        self.node.agent_version = 'automation-runner/1.36.0/midscene-android'
        self.assertEqual(freeze_for_node([case], self.node, limits)[0]['policy']['page_recovery'], limits)
        self.assertNotIn('page_recovery', case['policy'])
        self.node.agent_version = 'automation-runner/1.35.0/midscene-desktop'
        self.assertNotIn('page_recovery', freeze_for_node([case], self.node, limits)[0]['policy'])

    def test_frozen_sensor_tasks_keep_their_original_minimum_versions(self):
        from .automation_tasks import skill_runner_issue

        for sensor, minimum in [({'ip': '192.0.2.1'}, 27), ({'mode': 'skill'}, 33)]:
            cases = [{'policy': {'preparation': {'mode': 'case', 'planner': 'midscene', 'sensor': sensor}}}]
            self.node.agent_version = f'automation-runner/1.{minimum - 1}/midscene-desktop'
            self.assertIn(f'1.{minimum}', skill_runner_issue(self.node, cases))
            self.node.agent_version = f'automation-runner/1.{minimum}/midscene-desktop'
            self.assertIsNone(skill_runner_issue(self.node, cases))

    def test_sensor_preparation_requires_updated_worker_and_matches_plan_yaml(self):
        self.case.preconditions = '测试传感器已连接，激光已关闭。'
        self.case.save()
        ApplicationSkill.objects.create(project=self.project, kind='overview', name='应用', revisions=[{
            'number': 1, 'name': '应用', 'kind': 'overview', 'module': '', 'software_version': 'v1',
            'body': '按当前条件准备', 'rules': {'reuse_sensor_ip': '192.0.2.1'},
        }])
        self.create()
        self.parse()
        self.post('approve')
        source = self.client.get(self.path).data['items'][0]['midscene_yaml']
        self.assertIn('192.0.2.1', source)
        self.node.agent_version = 'automation-runner/1.26/midscene-desktop'
        self.node.save()
        body = self.task(midscene_yaml=True)
        preview = self.client.post(self.tasks + 'preview/', body, format='json')
        self.assertIn('1.37', str(preview.data['issues']))
        self.node.agent_version = 'automation-runner/1.37.0/midscene-desktop'
        self.node.save()
        task = self.client.post(self.tasks, body, format='json')
        self.assertEqual(task.status_code, 201, task.data)
        payload = dict(self.scope, engine='midscene-desktop', model_source='platform',
                       midscene_yaml=True, midscene_test='midscene-test/v1', skill_catalog=True, page_recovery=True, goal_preparation=True)
        claim = '/api/automation/worker/claim/'
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, sensor_preparation=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        case = job.data['cases'][0]
        self.assertEqual(case['midscene_yaml'], source)
        self.assertEqual(case['policy']['preparation']['sensor']['ip'], '192.0.2.1')

    def test_android_skill_plan_previews_creates_and_claims_without_windows_capabilities(self):
        self.node.platform = 'android'
        self.node.android_project = self.project
        self.node.android_serial = 'emulator-5554'
        self.node.android_package = 'com.example.test'
        self.node.agent_version = 'automation-runner/1.43.0/midscene-android'
        self.node.save()
        self.case.preconditions = '设置弹窗在最上层，工控机 IP 192.168.16.184 可见\n按钮显示断开连接'
        self.case.save()
        ApplicationSkill.objects.create(project=self.project, kind='overview', name='应用', revisions=[{
            'number': 1, 'name': '应用', 'kind': 'overview', 'module': '', 'software_version': 'v1',
            'body': '仅操作测试应用', 'rules': {'prepare_sensor': True},
        }])
        self.create()
        self.parse()
        self.post('approve')
        body = self.task(midscene_yaml=True)
        preview = self.client.post(self.tasks + 'preview/', body, format='json')
        self.assertEqual(preview.data['issues'], [])
        task = self.client.post(self.tasks, body, format='json')
        self.assertEqual(task.status_code, 201, task.data)
        payload = dict(engine='midscene-android', target=self.node.android_target, model_source='platform',
                       midscene_yaml=True, midscene_test='midscene-test/v1', skill_catalog=True,
                       page_recovery=True, goal_preparation=True, skill_preparation=True)
        claim = '/api/automation/worker/claim/'
        self.assertEqual(self.worker.post(claim, dict(payload, skill_preparation=False), format='json').status_code, 409)
        job = self.worker.post(claim, payload, format='json')
        self.assertEqual(job.status_code, 200, job.data)
        case = job.data['cases'][0]
        self.assertEqual(case['policy']['preparation']['skill_scope'], {})
        self.assertNotIn('sensor', case['policy']['preparation'])
        self.assertNotIn('传感器', case['midscene_yaml'])
        self.assertEqual([next(iter(s)) for s in yaml.safe_load(case['midscene_yaml'])['beforeEach']],
                         ['aiAct', 'aiAssert'] * 2)

    def test_skill_connection_without_ip_survives_review_and_requires_capability(self):
        # A connection indicator and a toolbar label describe the UI in case #40191.
        self.case.title = '创建后查看当前工件库和 JOB 数量'
        self.case.test_item = '工件库管理'
        self.case.preconditions = '1、激光跟踪软件已经启动，传感器已连接'
        self.case.steps = '确认目标真实传感器已连接，并查看工件库列表\n记录相关连接/运行状态'
        self.case.expected = ('左侧功能栏可见“搜索传感器、激光开/关、工件库”\n'
                              '顶部“传感器通讯”显示已连接，传感器连接、机器人连接与操作前基线相同')
        self.case.save()
        ApplicationSkill.objects.create(project=self.project, kind='overview', name='应用', revisions=[{
            'number': 1, 'name': '应用', 'kind': 'overview', 'module': '', 'software_version': 'v1',
            'body': '只允许测试台上的测试设备', 'rules': {'prepare_sensor': True},
        }])
        self.create()
        self.parse()
        self.post('approve')
        source = self.client.get(self.path).data['items'][0]['midscene_yaml']
        before = yaml.safe_load(source)['beforeEach']
        self.assertIn('应用 Skill 明确授权', before[0]['aiAct'])
        self.assertIn(self.case.title, before[0]['aiAct'])
        self.assertIn(self.case.test_item, before[0]['aiAct'])
        self.assertEqual(before[1], {'aiAssert': self.case.preconditions})
        body = self.task(midscene_yaml=True)
        self.node.agent_version = 'automation-runner/1.32.1/midscene-desktop'
        self.node.save()
        preview = self.client.post(self.tasks + 'preview/', body, format='json')
        self.assertIn('1.43', str(preview.data['issues']))
        self.node.agent_version = 'automation-runner/1.43.0/midscene-desktop'
        self.node.save()
        task = self.client.post(self.tasks, body, format='json')
        self.assertEqual(task.status_code, 201, task.data)
        payload = dict(self.scope, engine='midscene-desktop', model_source='platform',
                       midscene_yaml=True, midscene_test='midscene-test/v1', skill_catalog=True, page_recovery=True, goal_preparation=True, sensor_preparation=True)
        claim = '/api/automation/worker/claim/'
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        payload['skill_connection'] = True
        self.assertEqual(self.worker.post(claim, payload, format='json').status_code, 409)
        job = self.worker.post(claim, dict(payload, skill_preparation=True), format='json')
        self.assertEqual(job.status_code, 200, job.data)
        case = job.data['cases'][0]
        self.assertEqual(case['midscene_yaml'], source)
        self.assertEqual(case['policy']['preparation']['skill_scope'], {})

    def test_skill_connection_respects_target_and_application_scope(self):
        from .midscene_yaml import build_yaml
        from .skill_rules import apply_preparation, DEFAULT_PREPARATION

        skill = dict(kind='overview', rules={'prepare_sensor': True, 'reuse_sensor_ip': '192.0.2.2'})
        for overrides in [{}, {'test_data': '目标 192.0.2.3'}, {'actions': ['点击连接传感器']},
                          {'skills': [dict(skill, kind='module')]}, {'skills': [skill, dict(kind='overview',
                            rules={'prepare_sensor': True})]}, {'preconditions': '传感器未连接'}]:
            case = dict(id=42, title='查看名称', module='设置', preconditions='传感器已连接',
                        policy={'verification': 'final'}, skills=[skill],
                        actions=['点击详情'], expected='展示名称') | overrides
            issues = []
            apply_preparation(case, DEFAULT_PREPARATION, issues=issues)
            before = yaml.safe_load(build_yaml(case))['beforeEach']
            if 'test_data' in overrides or len(case['skills']) > 1:
                self.assertIn('IP', str(issues))
            else:
                self.assertEqual(issues, [])
            if overrides.get('preconditions') == '传感器未连接':
                self.assertIn('传感器未连接', before[0]['aiAct'])
            elif not overrides or 'actions' in overrides:
                self.assertIn('唯一匹配 IP 192.0.2.2', before[0]['aiAct'])
                self.assertEqual(before[1], {'aiAssert': '传感器已连接'})
            else:
                self.assertEqual(before, [{'aiAssert': case['preconditions']}])

    def test_generic_scope_preserves_published_prohibitions(self):
        from .skill_rules import apply_preparation, DEFAULT_PREPARATION

        for forbidden in ['禁止断开已有连接、重连或切换设备', '禁止连接传感器', '禁止连接和断开', '禁止搜索传感器']:
            case = dict(title='查看名称', module='设置', preconditions='客户端版本 5.0.1.14，测试传感器已连接',
                        test_data='报告服务器 192.0.2.5',
                        policy={'verification': 'final', 'forbidden_actions': [forbidden]},
                        skills=[dict(kind='overview', rules={'prepare_sensor': True})],
                        actions=['点击详情'], expected='展示名称')
            apply_preparation(case, DEFAULT_PREPARATION)
            self.assertNotIn('sensor', case['policy']['preparation'])
            self.assertEqual(case['policy']['forbidden_actions'], [forbidden])

    def test_midscene_prepares_each_case_goal_but_not_the_application_gate(self):
        from .midscene_yaml import freeze_yaml
        from .skill_rules import apply_preparation, DEFAULT_PREPARATION

        for goal in ['1、测试传感器已连接，激光已关闭。',
                     '1、操作员已在“搜索传感器”中选中测试设备并点击“连接传感器”。顶部显示已连接，激光关闭。']:
            case = dict(id=42, title='检查名称', module='设置', preconditions=goal + '\n报表处于按周展示模式',
                        skills=[dict(kind='overview', body='按说明连接', rules={'reuse_sensor_ip': '192.0.2.1'})],
                        policy={'verification': 'final', 'ready_condition': ['应用已加载']},
                        actions=['点击详情'], expected='展示名称')
            apply_preparation(case, DEFAULT_PREPARATION)
            frozen = freeze_yaml(case)
            before = yaml.safe_load(frozen['midscene_yaml'])['beforeEach']
            self.assertEqual([next(iter(n)) for n in before], ['aiAssert', 'aiAct', 'aiAssert', 'aiAct', 'aiAssert'])
            self.assertEqual(before[0]['aiAssert'], '应用已加载')
            self.assertIn('192.0.2.1', before[1]['aiAct'])
            self.assertIn('Skill', before[1]['aiAct'])
            self.assertEqual(before[2]['aiAssert'], goal)
            self.assertIn('报表处于按周展示模式', before[3]['aiAct'])
            self.assertEqual(before[4]['aiAssert'], '报表处于按周展示模式')
            self.assertEqual(frozen['policy']['preparation']['sensor'], {'ip': '192.0.2.1', 'condition': goal})
            self.assertNotIn('按说明连接', frozen['midscene_yaml'])
            self.assertIs(freeze_yaml(frozen), frozen)

    def test_midscene_cannot_infer_sensor_permission_from_free_text(self):
        from .midscene_yaml import build_yaml
        from .skill_rules import apply_preparation, DEFAULT_PREPARATION

        target = dict(kind='overview', rules={'reuse_sensor_ip': '192.0.2.1'})
        for overrides in [
            {'skills': []}, {'skills': [target, dict(kind='overview', rules={'reuse_sensor_ip': '192.0.2.2'})]},
            {'preconditions': '传感器未连接'}, {'preconditions': '传感器已断开'}, {'title': '重连传感器'},
            {'actions': ['点击连接传感器']}, {'test_data': '目标 IP 192.0.2.2'},
            {'policy': {'verification': 'final', 'forbidden_actions': ['禁止连接传感器']}},
        ]:
            case = dict(id=42, title='检查名称', module='设置', preconditions='传感器已连接',
                        policy={'verification': 'final'}, skills=[target],
                        actions=['点击详情'], expected='展示名称') | overrides
            apply_preparation(case, DEFAULT_PREPARATION)
            self.assertNotIn('sensor', case['policy']['preparation'], overrides)
            before = yaml.safe_load(build_yaml(case))['beforeEach']
            if case['preconditions'] in ('传感器未连接', '传感器已断开'):
                self.assertIn(case['preconditions'], before[0]['aiAct'])
                before = before[1:]
            self.assertEqual(before, [{'aiAssert': case['preconditions']}])

    def test_batch_delete_checks_all_plan_revisions_and_project_access_before_removing_any(self):
        self.create()
        first = {'id': self.id, 'revision': self.revision}
        self.create()
        second = {'id': self.id, 'revision': self.revision}
        self.parse()
        self.post('approve')
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 201)
        url = self.plans + 'batch-delete/'

        def delete(plans):
            return self.client.post(url, {'plans': plans}, format='json')

        self.assertEqual(delete([]).status_code, 400)
        self.assertEqual(delete([first, second]).status_code, 409)
        self.assertEqual(delete([first, {'id': second['id']}]).status_code, 400)
        self.assertEqual(delete([first, dict(second, id=99999)]).status_code, 404)
        other = self.make_tester('other_user')
        self.client.force_authenticate(other)
        second['revision'] = self.revision
        self.assertEqual(delete([first, second]).status_code, 404)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.plans).data['count'], 2)
        self.assertEqual(delete([first, second]).data, {'deleted': 2})
        self.assertEqual(self.client.get(self.plans).data['count'], 0)
        task = AutomationTask.objects.get()
        self.assertIsNone(task.plan_id)
        self.assertEqual(task.plan_name, self.body['name'])
        self.assertTrue(TestCase.objects.filter(pk=self.case.pk).exists())

    def test_missing_skill_invalidates_plan_and_blocks_approval(self):
        self.create()
        self.skill.delete()
        self.parse()
        self.post('approve', status=400)
        self.assertIn('缺少匹配的已发布模块skill', self.client.get(self.path).data['items'][0]['issues'])

    def test_multi_device_case_shows_all_names_and_rechecks_changes(self):
        first = self.project.test_devices.create(name='设备 A')
        second = self.project.test_devices.create(name='设备 B')
        TestCase.objects.filter(pk=self.case.pk).update(test_device=first)
        self.case.extra_device_links.create(device=second)
        options = self.client.get(self.plans + 'options/', self.scope)
        self.assertEqual(options.data[0]['device_name'], '设备 A、设备 B')
        self.create()
        self.parse()
        detail = self.post('approve')
        self.assertEqual(detail['items'][0]['source']['test_device_ids'], [first.pk, second.pk])
        self.assertEqual(detail['items'][0]['device_name'], '设备 A、设备 B')
        self.case.extra_device_links.all().delete()
        self.assertEqual(self.client.get(self.path).data['status'], 'stale')

    def test_mixed_device_plan_keeps_device_labels_without_restricting_dispatch(self):
        device = ProjectTestDevice.objects.create(project=self.project, name='一号设备')
        other = ProjectTestDevice.objects.create(project=self.project, name='二号设备')
        second = self.make_case('另一设备')
        TestCase.objects.filter(pk=self.case.pk).update(test_device=device)
        TestCase.objects.filter(pk=second.pk).update(test_device=other)
        self.body['cases'].append(second.pk)
        self.create()
        self.parse()
        detail = self.post('approve')
        self.assertEqual([i['device_name'] for i in detail['items']], [device.name, other.name])
        for data in (self.task(), self.task(device=other.pk)):
            preview = self.client.post(self.tasks + 'preview/', data, format='json')
            self.assertEqual(preview.data['issues'], [])
        created = self.client.post(self.tasks, self.task(device=other.pk), format='json')
        self.assertEqual(created.status_code, 201, created.data)
        claim = self.worker.post('/api/automation/worker/claim/', dict(self.scope, engine='midscene-desktop',
                                                                      device=None), format='json')
        self.assertEqual(claim.status_code, 200, claim.data)
        self.assertEqual(claim.data['id'], created.data['id'])
        self.assertEqual(claim.data['device_name'], other.name)
        ExecutionNode.objects.filter(pk=self.node.pk).update(agent_version='automation-runner/1.1/simulator')
        preview = self.client.post(self.tasks + 'preview/', self.task(device=device.pk), format='json')
        self.assertIn('Midscene', preview.data['issues'][0])
        self.assertEqual(self.client.post(self.tasks, self.task(device=device.pk), format='json').status_code, 400)

    def test_source_conflict_and_mandatory_verification(self):
        self.skill.revisions[0]['rules'] = {'verification': 'step'}
        self.skill.save()
        TestCase.objects.filter(pk=self.case.pk).update(title='点击取消', steps='输入名称\n点击确定')
        self.create()
        self.parse()
        row = self.client.get(self.path).data['items'][0]
        self.assertEqual(len(row['risks']), 2)
        self.assertEqual(row['verification'], 'step')
        self.post('edit-case', status=400, case=self.case.pk, steps=[{'action': '取消', 'expected': '未保存'}],
                  verification='final', test_data='')
        self.post('approve', status=400)
        self.post('approve', confirm_risks=True)
        self.version.name = 'v1.1'
        self.version.save()
        listing = self.client.get(self.plans, self.scope)
        self.assertEqual(listing.data['results'][0]['status'], 'stale')
        self.assertEqual(self.client.post(self.tasks, self.task(), format='json').status_code, 409)
