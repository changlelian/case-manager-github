from unittest.mock import patch

from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from system_settings.models import SystemSetting
from utils.notifications import send_configured_notifications, send_feishu_notification


class FeishuNotificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='notification-user')
        self.admin = User.objects.create_superuser(
            username='notification-admin',
            email='notification-admin@example.com',
            password='Password123',
            role='admin',
        )
        self.admin.must_change_password = False
        self.admin.save(update_fields=['must_change_password'])
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    @patch('utils.notifications.requests.post')
    def test_sends_a_feishu_interactive_card(self, mock_post):
        SystemSetting.objects.create(
            key='feishu_webhook',
            value='https://open.feishu.cn/open-apis/bot/v2/hook/test-token',
        )

        send_feishu_notification(
            self.user,
            '创建了项目测试用例 #12',
            'https://case-manager.example.com/testcases/12',
        )

        mock_post.assert_called_once()
        webhook_url, = mock_post.call_args.args
        self.assertEqual(webhook_url, 'https://open.feishu.cn/open-apis/bot/v2/hook/test-token')
        payload = mock_post.call_args.kwargs['json']
        self.assertEqual(payload['msg_type'], 'interactive')
        self.assertEqual(payload['card']['header']['title']['content'], '测试用例平台通知')
        self.assertIn('创建了项目测试用例 #12', payload['card']['elements'][0]['text']['content'])
        self.assertIn('https://case-manager.example.com/testcases/12', payload['card']['elements'][0]['text']['content'])

    @patch('utils.notifications.requests.post')
    def test_sends_to_each_configured_external_channel(self, mock_post):
        SystemSetting.objects.create(
            key='wecom_webhook',
            value='https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test-token',
        )
        SystemSetting.objects.create(
            key='feishu_webhook',
            value='https://open.feishu.cn/open-apis/bot/v2/hook/test-token',
        )

        send_configured_notifications(self.user, '更新了测试用例 #12')

        self.assertEqual(mock_post.call_count, 2)
        payloads = [call.kwargs['json'] for call in mock_post.call_args_list]
        self.assertTrue(any(payload.get('msgtype') == 'markdown' for payload in payloads))
        self.assertTrue(any(payload.get('msg_type') == 'interactive' for payload in payloads))

    @patch('system_settings.views.requests.post')
    def test_feishu_test_webhook_uses_a_feishu_card(self, mock_post):
        mock_post.return_value.status_code = status.HTTP_200_OK
        mock_post.return_value.json.return_value = {'code': 0}

        response = self.client.post(
            '/api/system/settings/test_webhook/',
            {
                'platform': 'feishu',
                'webhook_url': 'https://open.feishu.cn/open-apis/bot/v2/hook/test-token',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        payload = mock_post.call_args.kwargs['json']
        self.assertEqual(payload['msg_type'], 'interactive')
        self.assertEqual(payload['card']['header']['title']['content'], '测试用例平台测试通知')
