from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
import requests

from .models import SystemSetting
from .serializers import SystemSettingSerializer
from accounts.permissions import IsPasswordChangeDone

class SystemSettingViewSet(viewsets.ModelViewSet):
    queryset = SystemSetting.objects.all()
    serializer_class = SystemSettingSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]

    def get_queryset(self):
        # Only admin should see settings? Or at least only admin can edit.
        # For now, let's assume only admin can access this ViewSet.
        user = self.request.user
        if not (user.is_superuser or getattr(user, 'role', '') == 'admin'):
            return SystemSetting.objects.none()
        return SystemSetting.objects.all()

    @action(detail=False, methods=['post'])
    def update_setting(self, request):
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
        webhook_url = request.data.get('webhook_url')
        if not webhook_url:
            # Try to get from DB
            try:
                setting = SystemSetting.objects.get(key='wecom_webhook')
                webhook_url = setting.value
            except SystemSetting.DoesNotExist:
                return Response({'error': 'Webhook URL not provided and not set'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            # Send a markdown message to match the real notification format
            user = request.user
            username = user.first_name if user.first_name else user.username
            user_display = f"{username}用户"
            action_text = "这是一条测试通知消息"
            target_url = "http://localhost" # Dummy URL
            
            markdown_content = f"[测试用例平台]公告：{user_display}-[{action_text}]({target_url})"
            
            payload = {
                "msgtype": "markdown",
                "markdown": {
                    "content": markdown_content
                }
            }
            response = requests.post(webhook_url, json=payload, timeout=5)
            
            if response.status_code == 200:
                res_json = response.json()
                if res_json.get('errcode') == 0:
                    return Response({'status': 'success', 'message': 'Notification sent successfully'})
                else:
                    return Response({'error': f"WeCom Error: {res_json.get('errmsg')}"}, status=status.HTTP_400_BAD_REQUEST)
            else:
                 return Response({'error': f"HTTP Error: {response.status_code}"}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
