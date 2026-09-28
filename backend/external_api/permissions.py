from rest_framework.permissions import BasePermission

from .models import ExternalAPIKey


class HasExternalKey(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, ExternalAPIKey)
