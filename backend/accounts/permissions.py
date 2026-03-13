from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied

class IsPasswordChangeDone(permissions.BasePermission):
    """
    Block access if user must change password, unless accessing change-password.
    """
    
    def has_permission(self, request, view):
        # If user is not authenticated, this permission doesn't care (IsAuthenticated handles it)
        if not request.user or not request.user.is_authenticated:
            return True # Let IsAuthenticated handle rejection if needed

        if getattr(request.user, 'must_change_password', False):
            # Exemptions:
            
            # 1. Change Password Action (for ViewSets)
            if getattr(view, 'action', None) == 'change_password':
                return True
                
            # 2. Logout (if it's a ViewSet action or specific view)
            if getattr(view, 'action', None) == 'logout':
                return True
                
            # 3. Check specific paths if necessary (e.g. for function based views)
            # But usually we rely on view.action for ViewSets.
            
            # Raise PermissionDenied with specific code and detail
            raise PermissionDenied({
                'code': 'password_change_required',
                'detail': 'You must change your password before proceeding.'
            })
        
        return True
