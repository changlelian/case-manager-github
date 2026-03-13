from django.contrib.auth import get_user_model
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .serializers import UserSerializer
from .permissions import IsPasswordChangeDone

User = get_user_model()


class IsAdminOrReadOnly(permissions.BasePermission):
    """
    Only admins can create/update/delete; others can read.
    """

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return request.user and request.user.is_authenticated
        return request.user and request.user.is_authenticated and request.user.role == User.Roles.ADMIN


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all().order_by('id')
    serializer_class = UserSerializer
    permission_classes = [IsPasswordChangeDone, IsAdminOrReadOnly]
    search_fields = ['username', 'email', 'first_name', 'last_name']
    filterset_fields = ['role', 'department', 'is_active']
    ordering_fields = ['id', 'date_joined']

    def perform_destroy(self, instance):
        if instance.role == 'admin' or instance.is_superuser:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Cannot delete admin user.")
        try:
            instance.delete()
        except Exception as e:
            import traceback
            traceback.print_exc()
            from rest_framework.exceptions import APIException
            raise APIException(f"Failed to delete user: {str(e)}")

    def get_permissions(self):
        if self.action == 'change_password':
            return [permissions.IsAuthenticated()]
        return super().get_permissions()

    @action(detail=False, methods=['get'])
    def me(self, request):
        serializer = self.get_serializer(request.user)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], url_path='change-password', permission_classes=[permissions.IsAuthenticated])
    def change_password(self, request):
        user = request.user
        old_password = request.data.get('old_password')
        new_password = request.data.get('new_password')
        
        if not old_password or not new_password:
            return Response({'error': 'Both old and new passwords are required'}, status=400)
        
        if not user.check_password(old_password):
            return Response({'error': 'Old password is incorrect'}, status=400)
            
        # Password Complexity Check
        import re
        if len(new_password) < 6:
            return Response({'error': '密码长度不能低于6位'}, status=400)
        
        if not re.search(r'[a-z]', new_password) or not re.search(r'[A-Z]', new_password):
             return Response({'error': '密码必须包含大小写字母组合'}, status=400)

        user.set_password(new_password)
        # Reset the flag after successful change
        user.must_change_password = False
        user.save()
        return Response({'status': 'Password changed successfully'})

    @action(detail=True, methods=['post'], url_path='reset-password', permission_classes=[IsAdminOrReadOnly])
    def reset_password(self, request, pk=None):
        user = self.get_object()
        new_password = request.data.get('new_password')
        
        print(f"Resetting password for user: {user.username} (ID: {user.id})")
        
        if not new_password:
            return Response({'error': 'New password is required'}, status=400)
            
        user.set_password(new_password)
        # Force password change on next login
        user.must_change_password = True
        user.save()
        print(f"Password reset saved for {user.username}")
        return Response({'status': 'Password reset successfully'})
