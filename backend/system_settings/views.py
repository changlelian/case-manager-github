from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
import requests

from .models import SystemSetting
from .serializers import SystemSettingSerializer
from accounts.permissions import IsPasswordChangeDone
from utils.case_notifications import notification_preferences, save_notification_preferences


class IsSystemAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'
        )


class SystemSettingViewSet(viewsets.ModelViewSet):
    queryset = SystemSetting.objects.order_by('key')
    serializer_class = SystemSettingSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, IsSystemAdmin]

    def get_queryset(self):
        # Only admin should see settings? Or at least only admin can edit.
        # For now, let's assume only admin can access this ViewSet.
        user = self.request.user
        if not (user.is_superuser or getattr(user, 'role', '') == 'admin'):
            return SystemSetting.objects.none()
        return SystemSetting.objects.order_by('key')

    @action(detail=False, methods=['get', 'post'], url_path='notification-types')
    def notification_types(self, request):
        if not (request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'):
            return Response({'error': 'Permission denied'}, status=status.HTTP_403_FORBIDDEN)
        if request.method == 'GET':
            return Response(notification_preferences())
        try:
            return Response(save_notification_preferences(request.data))
        except ValueError as error:
            return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'])
    def update_setting(self, request):
        if not (request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'):
            return Response({'error': 'Permission denied'}, status=status.HTTP_403_FORBIDDEN)
        key = request.data.get('key')
        value = request.data.get('value')
        
        if not key:
            return Response({'error': 'Key is required'}, status=status.HTTP_400_BAD_REQUEST)
            
        setting, created = SystemSetting.objects.get_or_create(key=key)
        setting.value = value
        setting.save()
        
        return Response({'status': 'success', 'value': setting.value})

    @action(detail=False, methods=['post'])
    def test_webhook(self, request):
        if not (request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'):
            return Response({'error': 'Permission denied'}, status=status.HTTP_403_FORBIDDEN)
        platform = request.data.get('platform', 'wecom')
        channel_settings = {
            'wecom': 'wecom_webhook',
            'feishu': 'feishu_webhook',
        }
        if platform not in channel_settings:
            return Response({'error': 'Unsupported notification platform'}, status=status.HTTP_400_BAD_REQUEST)

        webhook_url = request.data.get('webhook_url')
        if not webhook_url:
            try:
                setting = SystemSetting.objects.get(key=channel_settings[platform])
                webhook_url = setting.value
            except SystemSetting.DoesNotExist:
                return Response({'error': 'Webhook URL not provided and not set'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = request.user
            username = user.first_name if user.first_name else user.username
            user_display = f"{username}用户"
            action_text = "这是一条测试通知消息"
            target_url = "http://localhost"

            if platform == 'feishu':
                payload = {
                    'msg_type': 'interactive',
                    'card': {
                        'header': {
                            'template': 'blue',
                            'title': {'tag': 'plain_text', 'content': '测试用例平台测试通知'},
                        },
                        'elements': [{
                            'tag': 'div',
                            'text': {
                                'tag': 'lark_md',
                                'content': f'**{user_display}** [{action_text}]({target_url})',
                            },
                        }],
                    },
                }
            else:
                markdown_content = f"[测试用例平台]公告：{user_display}-[{action_text}]({target_url})"
                payload = {
                    "msgtype": "markdown",
                    "markdown": {
                        "content": markdown_content,
                    },
                }

            response = requests.post(webhook_url, json=payload, timeout=5)
            if response.status_code != 200:
                return Response({'error': f"HTTP Error: {response.status_code}"}, status=status.HTTP_400_BAD_REQUEST)

            res_json = response.json()
            if platform == 'feishu':
                if res_json.get('code') == 0:
                    return Response({'status': 'success', 'message': 'Notification sent successfully'})
                return Response({'error': f"Feishu Error: {res_json.get('msg', 'Unknown error')}"}, status=status.HTTP_400_BAD_REQUEST)

            if res_json.get('errcode') == 0:
                return Response({'status': 'success', 'message': 'Notification sent successfully'})
            return Response({'error': f"WeCom Error: {res_json.get('errmsg')}"}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
