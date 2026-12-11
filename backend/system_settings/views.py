import requests
from django.conf import settings
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import SystemSetting
from .serializers import SystemSettingSerializer
from accounts.permissions import IsPasswordChangeDone
from notifications.models import Notification
from utils.case_notifications import (
    NOTIFICATION_ROUTES_KEY, notification_device_status, notification_preferences, notification_route_status,
    notification_routes, save_notification_device, save_notification_preferences, save_notification_route,
    set_notification_route_enabled,
)
from utils.notification_webhooks import WEBHOOK_SETTINGS, validate_webhook_url, webhook_payload, webhook_result_code


class IsSystemAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'
        )


class SystemSettingViewSet(viewsets.ModelViewSet):
    queryset = SystemSetting.objects.exclude(key=NOTIFICATION_ROUTES_KEY).order_by('key')
    serializer_class = SystemSettingSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, IsSystemAdmin]

    def get_queryset(self):
        # Only admin should see settings? Or at least only admin can edit.
        # For now, let's assume only admin can access this ViewSet.
        user = self.request.user
        if not (user.is_superuser or getattr(user, 'role', '') == 'admin'):
            return SystemSetting.objects.none()
        return self.queryset.all()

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

    @action(detail=False, methods=['get', 'post'], url_path='notification-devices')
    def notification_devices(self, request):
        if request.method == 'GET':
            return Response(notification_device_status())
        if not isinstance(request.data, dict):
            return Response({'error': '通知设备设置必须为对象'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(save_notification_device(request.data))
        except ValueError as error:
            return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['get', 'post'], url_path='notification-channels')
    def notification_channels(self, request):
        if request.method == 'GET':
            return Response(notification_route_status())
        if not isinstance(request.data, dict):
            return Response({'error': '通知配置必须为对象'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(save_notification_route(request.data))
        except ValueError as error:
            return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)

    @notification_channels.mapping.patch
    def change_notification_channel_state(self, request):
        if not isinstance(request.data, dict):
            return Response({'error': '通知配置必须为对象'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(set_notification_route_enabled(request.data.get('id'), request.data.get('enabled')))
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
        if key == NOTIFICATION_ROUTES_KEY:
            return Response({'error': '请通过通知渠道接口修改通知配置'}, status=status.HTTP_400_BAD_REQUEST)
            
        setting, created = SystemSetting.objects.get_or_create(key=key)
        setting.value = value
        setting.save()
        
        return Response({'status': 'success', 'value': setting.value})

    @action(detail=False, methods=['post'])
    def test_webhook(self, request):
        if not isinstance(request.data, dict):
            return Response({'error': '测试参数必须为对象'}, status=status.HTTP_400_BAD_REQUEST)
        platform = request.data.get('platform', 'wecom')
        url = request.data.get('webhook_url')
        if 'route_id' in request.data:
            route_id = request.data['route_id']
            route = notification_routes().get(route_id) if isinstance(route_id, str) else None
            if route is None:
                return Response({'error': '通知配置不存在'}, status=status.HTTP_404_NOT_FOUND)
            platform = route['device']
            url = route['webhook']
        title = '测试用例平台测试通知'
        message = '这是一条测试通知消息'
        if platform == 'platform':
            Notification.objects.create(recipient=request.user, title=title, message=message)
            return Response({'status': 'success'})
        if not isinstance(platform, str) or platform not in WEBHOOK_SETTINGS:
            return Response({'error': '不支持的通知设备'}, status=status.HTTP_400_BAD_REQUEST)

        if url is None:
            url = SystemSetting.objects.filter(key=WEBHOOK_SETTINGS[platform]).values_list('value', flat=True).first()
        try:
            url = validate_webhook_url(platform, url or '')
        except ValueError as error:
            return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)
        if not url:
            return Response({'error': '请先保存 Webhook 地址'}, status=status.HTTP_400_BAD_REQUEST)

        root = settings.FRONTEND_URL.rstrip('/')
        payload = webhook_payload(platform, title, f'[{message}]({root}/)')
        try:
            response = requests.post(url, json=payload, timeout=5, allow_redirects=False)
            if response.status_code == 200 and webhook_result_code(platform, response.json()) == 0:
                return Response({'status': 'success'})
        except (requests.RequestException, ValueError):
            pass
        return Response(
            {'error': '测试发送失败，请检查设备配置和机器人响应'},
            status=status.HTTP_400_BAD_REQUEST,
        )
