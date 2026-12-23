"""Common project, execution library and permission checks for plans and tasks."""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import APIException, ValidationError

from projects.models import Project, Version
from testcases.models import TestCase


MAX_CASES = 32_767  # Portable range of AutomationTask.case_count.
EXECUTION_LIBRARY = Version.Category.DEV_LIBRARY


class TaskConflict(APIException):
    status_code = status.HTTP_409_CONFLICT


class BatchDeleteInput(serializers.Serializer):
    ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=2**63 - 1), allow_empty=False, max_length=1000,
    )

    def validate_ids(self, ids):
        return set(ids)


class CanRunAutomation(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_superuser or request.user.role in ('admin', 'manager', 'tester')


def creator_scope(user):
    if user.is_superuser or user.role == 'admin':
        return Q()
    return Q(created_by_id=user.pk) if user.pk else Q(pk__in=[])


def accessible_projects(user):
    if user.is_superuser or user.role == 'admin':
        return Project.objects.all()
    return Project.objects.filter(Q(owner=user) | Q(members=user)).distinct()


def automation_cases(project, version):
    return TestCase.objects.filter(
        project=project, version=version, is_deleted=False, execution_method=TestCase.ExecutionMethod.AUTOMATED,
    )


class AutomationScopeInput(serializers.Serializer):
    project = serializers.IntegerField(min_value=1)
    version = serializers.IntegerField(min_value=1)

    def validate(self, attrs):
        project = get_object_or_404(accessible_projects(self.context['request'].user), pk=attrs['project'])
        version = Version.objects.filter(pk=attrs['version'], project=project, category=EXECUTION_LIBRARY).first()
        if version is None:
            raise ValidationError({'version': '请选择该项目的执行库版本。'})
        return {**attrs, 'project': project, 'version': version}
