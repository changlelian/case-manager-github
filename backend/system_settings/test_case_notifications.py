from threading import Event
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from notifications.models import Notification
from projects.models import Project, Version
from system_settings.models import SystemSetting
from testcases.models import TestCase as Case
from utils.case_notifications import (
    EVENT_LABELS, notification_preferences, send_case_notification,
    send_grouped_case_notification,
)


@override_settings(FRONTEND_URL='http://example.test:5173')
class CaseNotificationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='manager', password='password', role='admin',
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.member = User.objects.create_user(
            username='member', password='password', role='tester',
        )
        self.member.must_change_password = False
        self.member.save(update_fields=['must_change_password'])
        self.project = Project.objects.create(name='智能焊接系统', owner=self.admin)
        self.project.members.add(self.member)
        self.version = Version.objects.create(
            project=self.project, name='v1.0.10-客户端自测',
            category=Version.Category.DEV_LIBRARY,
        )
        self.case = Case.objects.create(
            project=self.project, version=self.version,
            title='未授权APP 升级', module='平板授权认证',
            created_by=self.admin, updated_by=self.admin,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)
        SystemSetting.objects.create(
            key='feishu_webhook',
            value='https://open.feishu.cn/open-apis/bot/v2/hook/test',
        )

    @patch('utils.case_notifications.requests.post')
    def test_scoped_status_message_brackets_values_and_links_id(self, post):
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(
            self.admin, 'status', case=self.case,
            old_status='pending', new_status='pass',
        )
        self.assertEqual(post.call_count, 1)
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]', body)
        self.assertIn('用户 [manager]', body)
        self.assertIn(f'[[{self.case.pk}](http://example.test:5173/testcases/{self.case.pk})]', body)
        self.assertIn('[平板授权认证]', body)
        self.assertIn('[PEND-待执行] 修改为 [PASS-通过]', body)

    @patch('utils.case_notifications.requests.post')
    def test_existing_creation_notification_keeps_case_title(self, post):
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(self.admin, 'create', case=self.case)
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]', body)
        self.assertIn('[未授权APP 升级]', body)

    @patch('utils.case_notifications.requests.post')
    def test_disabling_an_event_suppresses_only_that_event(self, post):
        values = {key: True for key in EVENT_LABELS}
        values['status'] = False
        response = self.client.post(
            '/api/system/settings/notification-types/', values, format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(notification_preferences()['status'])
        send_case_notification(
            self.admin, 'status', case=self.case,
            old_status='pending', new_status='pass',
        )
        post.assert_not_called()
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(self.admin, 'edit', case=self.case)
        post.assert_called_once()

        endpoint = '/api/system/settings/notification-channels/'
        route = next(row for row in self.client.get(endpoint).data if row['id'] == 'legacy-feishu')
        self.assertNotIn('status', route['events'])
        response = self.client.post(endpoint, {
            'id': route['id'], 'device': 'feishu', 'name': route['name'], 'events': ['status'],
        }, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(notification_preferences()['status'])
        post.reset_mock()
        send_case_notification(
            self.admin, 'status', case=self.case, old_status='pending', new_status='pass',
        )
        post.assert_called_once()

    def test_preferences_are_admin_only_and_validate_all_keys(self):
        response = self.client.get('/api/system/settings/notification-types/')
        self.assertEqual(response.data, {key: True for key in EVENT_LABELS})
        invalid = self.client.post(
            '/api/system/settings/notification-types/', {'status': False}, format='json',
        )
        self.assertEqual(invalid.status_code, 400)
        self.client.force_authenticate(user=self.member)
        self.assertEqual(
            self.client.get('/api/system/settings/notification-types/').status_code, 403,
        )
        self.assertEqual(
            self.client.post(
                '/api/system/settings/update_setting/',
                {'key': 'notification_event_preferences', 'value': '{}'}, format='json',
            ).status_code, 403,
        )

    def test_device_configuration_adds_events_without_replacing_existing_configuration(self):
        endpoint = '/api/system/settings/notification-devices/'
        devices = self.client.get(endpoint).data
        self.assertEqual(set(devices), {'wecom', 'dingtalk', 'feishu', 'platform'})
        self.assertTrue(devices['feishu']['configured'])
        self.assertIn('create', devices['feishu']['events'])

        url = 'https://oapi.dingtalk.com/robot/send?access_token=example'
        response = self.client.post(endpoint, {
            'device': 'dingtalk', 'events': ['status'], 'mode': 'add', 'webhook_url': url,
        }, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['dingtalk'], {'events': ['status'], 'names': {}, 'configured': True})
        response = self.client.post(endpoint, {
            'device': 'dingtalk', 'events': ['edit', 'status'], 'mode': 'add',
        }, format='json')
        self.assertEqual(response.data['dingtalk']['events'], ['status', 'edit'])
        self.assertEqual(SystemSetting.objects.get(key='dingtalk_webhook').value, url)
        self.assertEqual(self.client.get(endpoint).data['dingtalk'], response.data['dingtalk'])
        self.assertEqual(response.data['feishu'], devices['feishu'])

        response = self.client.post(endpoint, {
            'device': 'dingtalk', 'events': ['unknown'],
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.client.force_authenticate(user=self.member)
        self.assertEqual(self.client.get(endpoint).status_code, 403)

    @patch('utils.case_notifications.requests.post')
    def test_custom_names_can_be_added_changed_and_cleared_per_device(self, post):
        post.return_value.json.return_value = {'code': 0}
        endpoint = '/api/system/settings/notification-devices/'
        SystemSetting.objects.create(key='notification_events_feishu', value='["status"]')
        before = self.client.get(endpoint).data
        self.assertEqual(before['feishu']['events'], ['status'])
        self.assertEqual(before['feishu']['names'], {})

        added = self.client.post(endpoint, {
            'device': 'feishu', 'events': ['edit'], 'mode': 'add', 'names': {'edit': '修改提醒'},
        }, format='json')
        self.assertEqual(added.status_code, 200)
        self.assertEqual(added.data['feishu']['names'], {'edit': '修改提醒'})
        renamed = self.client.post(endpoint, {
            'device': 'feishu', 'events': ['status', 'edit'], 'names': {'edit': ' 回归更新 '},
        }, format='json')
        self.assertEqual(renamed.data['feishu']['names'], {'edit': '回归更新'})
        self.assertEqual(renamed.data['wecom'], before['wecom'])
        self.assertEqual(self.client.get(endpoint).data, renamed.data)
        routes = self.client.get('/api/system/settings/notification-channels/').data
        named_route = next(route for route in routes if route['name'] == '回归更新')
        self.assertEqual(named_route['device'], 'feishu')
        self.assertEqual(named_route['events'], ['edit'])
        send_case_notification(self.admin, 'edit', case=self.case)
        self.assertEqual(
            post.call_args.kwargs['json']['card']['header']['title']['content'], '测试用例平台通知｜用例编辑',
        )

        invalid = self.client.post(endpoint, {
            'device': 'feishu', 'events': ['edit'], 'names': {'status': '错误类型'},
        }, format='json')
        self.assertEqual(invalid.status_code, 400)
        cleared = self.client.post(endpoint, {
            'device': 'feishu', 'events': ['status', 'edit'], 'names': {'edit': ''},
        }, format='json')
        self.assertEqual(cleared.data['feishu']['names'], {})
        send_case_notification(self.admin, 'edit', case=self.case)
        self.assertEqual(
            post.call_args.kwargs['json']['card']['header']['title']['content'], '测试用例平台通知｜用例编辑',
        )

    @patch('utils.case_notifications.requests.post')
    def test_same_device_routes_have_independent_labels_and_webhooks(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'errcode': 0, 'code': 0}
        endpoint = '/api/system/settings/notification-channels/'
        first = 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=first'
        second = 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=second'
        for name, url in (('版本提醒', first), ('回归提醒', second)):
            response = self.client.post(endpoint, {
                'device': 'wecom', 'name': name, 'events': ['edit'], 'webhook_url': url,
            }, format='json')
            self.assertEqual(response.status_code, 200)
        rules = {route['name']: route for route in self.client.get(endpoint).data}
        self.assertNotEqual(rules['版本提醒']['id'], rules['回归提醒']['id'])
        self.assertNotIn('webhook', rules['回归提醒'])

        duplicate = self.client.post(endpoint, {
            'device': 'wecom', 'name': '回归提醒', 'events': ['edit'],
        }, format='json')
        self.assertEqual(duplicate.status_code, 400)
        self.client.post(endpoint, {
            'id': rules['回归提醒']['id'], 'device': 'wecom', 'name': '回归组', 'events': ['edit'],
        }, format='json')
        test = self.client.post('/api/system/settings/test_webhook/', {
            'route_id': rules['回归提醒']['id'],
        }, format='json')
        self.assertEqual(test.status_code, 200)
        self.assertEqual(post.call_args.args[0], second)

        post.reset_mock()
        send_case_notification(self.admin, 'edit', case=self.case)
        wecom_calls = [call for call in post.call_args_list if call.args[0] in (first, second)]
        self.assertEqual([call.args[0] for call in wecom_calls], [first, second])
        for call in wecom_calls:
            title = call.kwargs['json']['markdown']['content'].splitlines()[0]
            self.assertEqual(title, '**测试用例平台通知 · 用例编辑**')

    @patch('utils.case_notifications.requests.post')
    def test_channel_switch_pauses_only_that_route_and_preserves_its_configuration(self, post):
        post.return_value.json.return_value = {'code': 0}
        endpoint = '/api/system/settings/notification-channels/'
        other_url = 'https://open.feishu.cn/open-apis/bot/v2/hook/other'
        created = self.client.post(endpoint, {
            'device': 'feishu', 'name': '其他通知', 'events': ['edit'], 'webhook_url': other_url,
        }, format='json')
        self.assertEqual(created.status_code, 200)
        route = next(row for row in created.data if row['id'] == 'legacy-feishu')
        self.assertTrue(route['enabled'])

        paused = self.client.patch(endpoint, {'id': route['id'], 'enabled': False}, format='json')
        self.assertEqual(paused.data, {'id': route['id'], 'enabled': False})
        saved = self.client.post(endpoint, {
            'id': route['id'], 'device': route['device'], 'name': '重命名通知', 'events': route['events'],
        }, format='json')
        self.assertEqual(saved.status_code, 200)
        saved_route = next(row for row in saved.data if row['id'] == route['id'])
        self.assertFalse(saved_route['enabled'])
        self.assertTrue(saved_route['configured'])
        self.assertEqual(saved_route['events'], route['events'])

        send_case_notification(self.admin, 'edit', case=self.case)
        post.assert_called_once()
        self.assertEqual(post.call_args.args[0], other_url)
        post.reset_mock()
        self.assertEqual(
            self.client.patch(endpoint, {'id': route['id'], 'enabled': True}, format='json').status_code, 200,
        )
        send_case_notification(self.admin, 'edit', case=self.case)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(
            self.client.patch(endpoint, {'id': 'legacy-dingtalk', 'enabled': True}, format='json').status_code, 400,
        )

    @patch('utils.case_notifications.requests.post')
    def test_sends_dingtalk_and_platform_notifications_only_for_configured_events(self, post):
        post.return_value.json.return_value = {'errcode': 0}
        endpoint = '/api/system/settings/notification-devices/'
        outsider = User.objects.create_user(username='outsider')
        self.client.post(endpoint, {'device': 'feishu', 'events': []}, format='json')
        self.client.post(endpoint, {'device': 'platform', 'events': ['status']}, format='json')
        url = 'https://oapi.dingtalk.com/robot/send?access_token=example'
        self.client.post(endpoint, {
            'device': 'dingtalk', 'events': ['status'], 'webhook_url': url,
        }, format='json')
        send_case_notification(self.admin, 'edit', case=self.case)
        post.assert_not_called()
        self.assertFalse(Notification.objects.exists())

        send_case_notification(self.admin, 'status', case=self.case, old_status='pending', new_status='pass')
        post.assert_called_once()
        self.assertEqual(post.call_args.args[0], url)
        self.assertIn('PASS-通过', post.call_args.kwargs['json']['markdown']['text'])
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.member)
        self.assertNotEqual(notification.recipient, outsider)
        self.assertEqual(notification.link, f'/testcases/{self.case.pk}')

    @patch('system_settings.views.requests.post')
    def test_device_test_sends_platform_notice_only_to_requester_and_rejects_invalid_webhook(self, post):
        endpoint = '/api/system/settings/test_webhook/'
        response = self.client.post(endpoint, {
            'platform': 'dingtalk', 'webhook_url': 'https://example.com/webhook',
        }, format='json')
        self.assertEqual(response.status_code, 400)
        response = self.client.post(endpoint, {'platform': 'platform'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Notification.objects.get().recipient, self.admin)
        post.assert_not_called()

    @patch('utils.case_notifications.requests.post')
    def test_batch_messages_group_modules_and_keep_version_scope(self, post):
        post.return_value.json.return_value = {'code': 0}
        second = Case.objects.create(
            project=self.project, version=self.version,
            title='第二条', module='平板授权认证',
        )
        third = Case.objects.create(
            project=self.project, version=self.version,
            title='第三条', module='设备连接',
        )
        send_grouped_case_notification(self.admin, 'delete', [self.case, second, third])
        self.assertEqual(post.call_count, 1)
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[平板授权认证（共 2 条）、设备连接（共 1 条）]', body)
        self.assertIn('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]', body)

    @patch('utils.case_notifications.requests.post')
    def test_comment_is_saved_before_its_webhook_and_status_still_notifies(self, post):
        post.return_value.json.return_value = {'code': 0}
        response = self.client.patch(
            f'/api/testcases/{self.case.pk}/', {'status': 'pass'}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        post.assert_called_once()
        status_body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[PEND-待执行] 修改为 [PASS-通过]', status_body)

        with self.captureOnCommitCallbacks() as callbacks:
            response = self.client.post(
                '/api/comments/',
                {'test_case': self.case.pk, 'content': '这是成员备注'},
                format='json',
            )
            self.assertEqual(response.status_code, 201)
            post.assert_called_once()
        self.assertEqual(len(callbacks), 1)

        started = Event()
        release = Event()
        finished = Event()

        def slow_post(*args, **kwargs):
            started.set()
            try:
                release.wait(5)
                return post.return_value
            finally:
                finished.set()

        post.side_effect = slow_post
        try:
            callbacks[0]()
            self.assertTrue(started.wait(5))
            self.assertFalse(finished.is_set())
            comments = self.client.get('/api/comments/', {'test_case': self.case.pk}).data
            self.assertEqual([comment['id'] for comment in comments], [response.data['id']])
        finally:
            release.set()
        self.assertTrue(finished.wait(5))
        self.assertEqual(post.call_count, 2)
        comment_body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('备注内容：[这是成员备注]', comment_body)

    @patch('utils.case_notifications.requests.post')
    def test_batch_delete_and_export_emit_real_module_totals(self, post):
        post.return_value.json.return_value = {'code': 0}
        second = Case.objects.create(
            project=self.project, version=self.version,
            title='第二条', module='设备连接',
        )
        response = self.client.get(
            '/api/testcases/export/', {'ids': f'{self.case.pk},{second.pk}', 'export_format': 'csv'},
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            '/api/testcases/batch-delete/',
            {'ids': [self.case.pk, second.pk]}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(post.call_count, 2)
        for call in post.call_args_list:
            body = call.kwargs['json']['card']['elements'][0]['text']['content']
            self.assertIn('[平板授权认证（共 1 条）、设备连接（共 1 条）]', body)

    @patch('utils.case_notifications.requests.post')
    def test_csv_import_sends_one_notification_with_actual_module_count(self, post):
        post.return_value.json.return_value = {'code': 0}
        uploaded = SimpleUploadedFile(
            'cases.csv',
            '模块名称,用例标题\n设备连接,新用例一\n设备连接,新用例二\n'.encode('utf-8-sig'),
            content_type='text/csv',
        )
        response = self.client.post(
            '/api/testcases/import/',
            {'file': uploaded, 'project_id': self.project.pk, 'version_id': self.version.pk},
            format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['imported'], 2)
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[设备连接（共 2 条）]', body)

    @patch('utils.case_notifications.requests.post')
    def test_assignment_message_lists_all_recipients_once(self, post):
        post.return_value.json.return_value = {'code': 0}
        send_case_notification(
            self.admin, 'assign', project=self.project, version=self.version,
            cases=[self.case.pk, 999], assignees=[self.admin, self.member],
        )
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('[2 条]', body)
        self.assertIn('[manager、member]', body)

    @patch('utils.case_notifications.requests.post')
    def test_batch_update_uses_new_module_in_edit_message(self, post):
        post.return_value.json.return_value = {'code': 0}
        response = self.client.post(
            '/api/testcases/batch-update/',
            {'ids': [self.case.pk], 'data': {'module': '设备连接'}},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        post.assert_called_once()
        body = post.call_args.kwargs['json']['card']['elements'][0]['text']['content']
        self.assertIn('模块名称为 [设备连接]', body)

    @patch('utils.case_notifications.requests.post')
    def test_grouping_never_combines_baseline_and_execution_versions(self, post):
        post.return_value.json.return_value = {'code': 0}
        baseline = Version.objects.create(
            project=self.project, name='v1.0.10-客户端自测',
            category=Version.Category.TEST_LIBRARY,
        )
        baseline_case = Case.objects.create(
            project=self.project, version=baseline,
            title='基线用例', module='设备连接',
        )
        send_grouped_case_notification(self.admin, 'export', [self.case, baseline_case])
        self.assertEqual(post.call_count, 2)
        bodies = [
            call.kwargs['json']['card']['elements'][0]['text']['content']
            for call in post.call_args_list
        ]
        self.assertTrue(any('[智能焊接系统 · 执行库 · v1.0.10-客户端自测]' in body for body in bodies))
        self.assertTrue(any('[智能焊接系统 · 基线库 · v1.0.10-客户端自测]' in body for body in bodies))
