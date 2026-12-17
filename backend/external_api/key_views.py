from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPasswordChangeDone
from projects.models import Project

from .models import ExternalAPIKey


class IsExternalKeyAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and (
            request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'
        ))


ADMIN_KEY_PERMISSIONS = [IsAuthenticated, IsPasswordChangeDone, IsExternalKeyAdmin]


class IssueKeyInput(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    project_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_project_ids(self, ids):
        if len(set(ids)) != len(ids) or Project.objects.filter(id__in=ids).count() != len(ids):
            raise serializers.ValidationError('项目列表包含重复或不存在的 ID。')
        return ids


def key_data(key):
    return {
        'id': key.id, 'name': key.name, 'prefix': key.prefix,
        'is_active': key.is_active, 'expires_at': key.expires_at,
        'project_ids': list(key.projects.order_by('id').values_list('id', flat=True)),
        'created_at': key.created_at, 'last_used_at': key.last_used_at,
    }


class AdminKeyView(APIView):
    permission_classes = ADMIN_KEY_PERMISSIONS
    http_method_names = ['get', 'post', 'head', 'options']

    def get(self, request):
        return Response({'data': [key_data(key) for key in ExternalAPIKey.objects.all().order_by('id')]})

    @transaction.atomic
    def post(self, request):
        payload = IssueKeyInput(data=request.data)
        payload.is_valid(raise_exception=True)
        key, token = ExternalAPIKey.issue(
            name=payload.validated_data['name'],
            projects=Project.objects.filter(id__in=payload.validated_data['project_ids']),
            created_by=request.user,
            expires_at=payload.validated_data.get('expires_at'),
        )
        return Response({**key_data(key), 'token': token}, status=status.HTTP_201_CREATED)


class AdminKeyDetailView(APIView):
    permission_classes = ADMIN_KEY_PERMISSIONS
    http_method_names = ['delete', 'options']

    @transaction.atomic
    def delete(self, request, key_id):
        key = get_object_or_404(ExternalAPIKey.objects.select_for_update(), pk=key_id)
        key.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminKeyActionView(APIView):
    permission_classes = ADMIN_KEY_PERMISSIONS
    http_method_names = ['post', 'options']

    @transaction.atomic
    def post(self, request, key_id, action):
        key = get_object_or_404(ExternalAPIKey.objects.select_for_update(), pk=key_id)
        if action == 'deactivate':
            key.is_active = False
            key.save(update_fields=['is_active'])
            return Response(key_data(key))
        if action == 'rotate':
            token = key.rotate()
            return Response({**key_data(key), 'token': token})
        return Response({'detail': 'Unknown action'}, status=404)
