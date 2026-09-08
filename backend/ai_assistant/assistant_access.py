from django.db.models import Q

from accounts.models import User, UserActivityLog
from notifications.models import Notification
from projects.models import Project, Version
from system_settings.models import SystemSetting
from testcases.models import TestCase, TestCaseLog

from .models import AiModelConfig


# These tuples are the only model fields that later AI query tools may project.
# Keep full-text, credentials, endpoints, and notification content out of the
# model-facing payloads.
TEST_CASE_SAFE_FIELDS = (
    'id',
    'project_id',
    'version_id',
    'module',
    'test_item',
    'title',
    'priority',
    'type',
    'status',
    'assigned_to_id',
    'created_at',
    'updated_at',
)
VERSION_SAFE_FIELDS = (
    'id',
    'project_id',
    'name',
    'category',
    'status',
    'start_date',
    'release_date',
    'created_at',
    'updated_at',
)
PROJECT_SAFE_FIELDS = (
    'id',
    'name',
    'code',
    'department_id',
    'owner_id',
    'status',
    'start_at',
    'end_at',
    'created_at',
    'updated_at',
)
TEST_CASE_LOG_SAFE_FIELDS = (
    'id',
    'test_case_id',
    'operator_id',
    'action',
    'created_at',
)
ACTIVITY_LOG_SAFE_FIELDS = (
    'id',
    'user_id',
    'action',
    'created_at',
)
USER_SAFE_FIELDS = (
    'id',
    'username',
    'first_name',
    'last_name',
    'role',
    'department_id',
    'is_active',
    'date_joined',
)
SYSTEM_SETTING_SAFE_FIELDS = (
    'id',
    'key',
    'updated_at',
)
NOTIFICATION_CONFIG_SAFE_FIELDS = SYSTEM_SETTING_SAFE_FIELDS
NOTIFICATION_SAFE_FIELDS = ('is_read',)
AI_MODEL_SAFE_FIELDS = (
    'id',
    'name',
    'model_name',
    'timeout_seconds',
    'is_enabled',
    'is_current',
    'created_at',
    'updated_at',
)


def _is_authenticated(user):
    return bool(getattr(user, 'is_authenticated', False))


def has_ai_read_access(user):
    return (
        _is_authenticated(user)
        and getattr(user, 'must_change_password', True) is False
    )


def is_admin(user):
    return _is_authenticated(user) and (
        bool(getattr(user, 'is_superuser', False))
        or getattr(user, 'role', '') == User.Roles.ADMIN
    )


def accessible_projects(user):
    queryset = Project.objects.all().order_by('-created_at')
    if not has_ai_read_access(user):
        return queryset.none()
    if is_admin(user):
        return queryset
    return queryset.filter(Q(owner=user) | Q(members=user)).distinct()


def accessible_versions(user):
    queryset = Version.objects.all().order_by('-created_at')
    if not has_ai_read_access(user):
        return queryset.none()
    if is_admin(user):
        return queryset
    return queryset.filter(project__in=accessible_projects(user)).distinct()


def accessible_test_cases_for_agent(user):
    queryset = TestCase.objects.select_related(
        'project',
        'version',
        'assigned_to',
    ).filter(is_deleted=False).order_by('-created_at')
    if not has_ai_read_access(user):
        return queryset.none()
    if is_admin(user):
        return queryset
    return queryset.filter(project__in=accessible_projects(user)).distinct()


def accessible_test_case_logs(user):
    queryset = TestCaseLog.objects.select_related(
        'test_case',
        'operator',
    ).order_by('-created_at')
    if not has_ai_read_access(user):
        return queryset.none()
    return queryset.filter(
        test_case__in=accessible_test_cases_for_agent(user),
    )


def accessible_activity_logs(user):
    queryset = UserActivityLog.objects.select_related('user').order_by('-created_at')
    if not has_ai_read_access(user):
        return queryset.none()
    if is_admin(user):
        return queryset
    return queryset.filter(user=user)


def accessible_system_settings(user):
    if not has_ai_read_access(user) or not is_admin(user):
        return SystemSetting.objects.none()
    return SystemSetting.objects.all().order_by('key')


def accessible_ai_models(user):
    if not has_ai_read_access(user) or not is_admin(user):
        return AiModelConfig.objects.none()
    return AiModelConfig.objects.all()


def accessible_users(user):
    if not has_ai_read_access(user) or not is_admin(user):
        return User.objects.none()
    return User.objects.all().order_by('id')


def accessible_notifications(user):
    if not has_ai_read_access(user):
        return Notification.objects.none()
    return Notification.objects.filter(recipient=user).order_by('-created_at')
