from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import OperationalError, connection, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.permissions import IsPasswordChangeDone
from external_api.change_events import publish_bulk_cases, publish_bulk_logs
from notifications.models import Notification
from projects.models import Version
from utils.notifications import send_configured_notifications
from utils.pagination import StandardResultsSetPagination

from .models import TestCase, TestCaseLog


User = get_user_model()
PREVIEW_SALT = 'custom-case-assignment-preview'
MAX_SELECTED_CASES = 500


class AssignmentCaseSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.CharField(source='assigned_to.username', read_only=True)

    class Meta:
        model = TestCase
        fields = ['id', 'title', 'module', 'priority', 'status', 'assigned_to', 'assigned_to_name', 'updated_at']


class CustomAssignmentViewSet(viewsets.GenericViewSet):
    """A separate assignment flow; the existing module assignment API is untouched."""

    queryset = TestCase.objects.none()
    serializer_class = AssignmentCaseSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]
    pagination_class = StandardResultsSetPagination

    def _scope(self, request, project_id, version_id):
        try:
            project_id, version_id = int(project_id), int(version_id)
        except (TypeError, ValueError):
            raise ValidationError({'scope': '项目和执行版本均为必填项'})
        if project_id <= 0 or version_id <= 0:
            raise ValidationError({'scope': '项目和执行版本均为必填项'})
        version = Version.objects.select_related('project').filter(pk=version_id).first()
        if not version or version.project_id != project_id:
            raise ValidationError({'scope': '项目和执行版本不匹配'})
        if version.category != Version.Category.DEV_LIBRARY:
            raise ValidationError({'version_id': '只能分配执行库版本中的用例'})
        user = request.user
        if not (user.is_superuser or getattr(user, 'role', '') in ('admin', 'manager')):
            raise PermissionDenied('无权分配测试任务')
        if not (user.is_superuser or getattr(user, 'role', '') == 'admin'):
            if version.project.owner_id != user.pk and not version.project.members.filter(pk=user.pk).exists():
                raise PermissionDenied('无权分配该项目的测试任务')
        return version

    @staticmethod
    def _bool(value, field):
        if value in (True, 'true', '1', 1):
            return True
        if value in (False, None, 'false', '0', 0, ''):
            return False
        raise ValidationError({field: '必须为布尔值'})

    @staticmethod
    def _assignee(version, user_id):
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise ValidationError({'user_id': '请选择项目成员'})
        assignee = User.objects.filter(pk=user_id).first()
        if not assignee or (
            assignee.pk != version.project.owner_id
            and not version.project.members.filter(pk=assignee.pk).exists()
        ):
            raise ValidationError({'user_id': '接收人必须是该项目成员或负责人'})
        return assignee

    @staticmethod
    def _assignees(version, raw_ids, case_count):
        if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > case_count:
            raise ValidationError({'user_ids': '接收成员数应为 1 到所选用例数'})
        if any(type(user_id) is not int or user_id <= 0 for user_id in raw_ids) or len(set(raw_ids)) != len(raw_ids):
            raise ValidationError({'user_ids': '接收成员 ID 必须是互不重复的正整数'})
        users = User.objects.in_bulk(raw_ids)
        allowed_ids = set(version.project.members.values_list('id', flat=True)) | {version.project.owner_id}
        if any(user_id not in users or user_id not in allowed_ids for user_id in raw_ids):
            raise ValidationError({'user_ids': '接收人必须是该项目成员或负责人'})
        return [users[user_id] for user_id in raw_ids]

    @staticmethod
    def _case_ids(raw_ids):
        if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > MAX_SELECTED_CASES:
            raise ValidationError({'case_ids': f'请选择 1 到 {MAX_SELECTED_CASES} 条用例'})
        if any(type(case_id) is not int or case_id <= 0 for case_id in raw_ids):
            raise ValidationError({'case_ids': '用例 ID 必须为正整数'})
        if len(raw_ids) != len(set(raw_ids)):
            raise ValidationError({'case_ids': '用例 ID 不可重复'})
        return sorted(raw_ids)

    @staticmethod
    def _selected_cases(version, case_ids, *, lock=False):
        queryset = TestCase.objects.filter(
            pk__in=case_ids, project_id=version.project_id, version_id=version.pk, is_deleted=False,
        ).select_related('assigned_to').order_by('pk')
        if lock:
            queryset = queryset.select_for_update()
        return list(queryset)

    @action(detail=False, methods=['get'])
    def cases(self, request):
        version = self._scope(request, request.query_params.get('project_id'), request.query_params.get('version_id'))
        include_executed = self._bool(request.query_params.get('include_executed'), 'include_executed')
        queryset = TestCase.objects.filter(
            project_id=version.project_id, version_id=version.pk, is_deleted=False,
        ).select_related('assigned_to').order_by('-id')
        if not include_executed:
            queryset = queryset.filter(status=TestCase.Status.PENDING)
        title = request.query_params.get('title', '').strip()
        if title:
            title_filter = Q(title__icontains=title)
            if title.isdecimal():
                title_filter |= Q(pk=int(title))
            queryset = queryset.filter(title_filter)
        module = request.query_params.get('module')
        if module == '__uncategorized':
            queryset = queryset.filter(module='')
        elif module is not None and module != '':
            queryset = queryset.filter(module=module)
        priority = request.query_params.get('priority')
        if priority:
            if priority not in TestCase.Priority.values:
                raise ValidationError({'priority': '无效的优先级'})
            queryset = queryset.filter(priority=priority)
        assignee = request.query_params.get('assignee')
        if assignee == 'unassigned':
            queryset = queryset.filter(assigned_to__isnull=True)
        elif assignee:
            try:
                queryset = queryset.filter(assigned_to_id=int(assignee))
            except ValueError:
                raise ValidationError({'assignee': '无效的负责人'})
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(queryset, many=True).data)

    @action(detail=False, methods=['post'])
    def preview(self, request):
        version = self._scope(request, request.data.get('project_id'), request.data.get('version_id'))
        case_ids = self._case_ids(request.data.get('case_ids'))
        cases = self._selected_cases(version, case_ids)
        if len(cases) != len(case_ids):
            raise ValidationError({'case_ids': '所选用例必须全部属于当前项目的执行版本'})
        mode = request.data.get('mode', 'single')
        if mode == 'average':
            assignees = self._assignees(version, request.data.get('user_ids'), len(cases))
        elif mode == 'single':
            assignees = [self._assignee(version, request.data.get('user_id'))]
        else:
            raise ValidationError({'mode': '无效的分配方式'})
        include_executed = self._bool(request.data.get('include_executed'), 'include_executed')
        executed_count = sum(case.status != TestCase.Status.PENDING for case in cases)
        if executed_count and not include_executed:
            return Response({'detail': '部分用例已有执行结果，请刷新列表后重新选择'}, status=status.HTTP_409_CONFLICT)
        planned = [(case, assignees[index % len(assignees)]) for index, case in enumerate(cases)]
        snapshot = [
            [case.pk, case.status, case.assigned_to_id, case.updated_at.isoformat()]
            for case in cases
        ]
        token_data = {
            'actor_id': request.user.pk,
            'project_id': version.project_id,
            'version_id': version.pk,
            'cases': snapshot,
        }
        if mode == 'average':
            token_data.update(mode='average', user_ids=[user.pk for user in assignees])
        else:
            token_data['user_id'] = assignees[0].pk
        token = signing.dumps(token_data, salt=PREVIEW_SALT)
        result = {
            'mode': mode,
            'total': len(cases),
            'new_count': sum(case.assigned_to_id is None for case in cases),
            'reassigned_count': sum(case.assigned_to_id not in (None, user.pk) for case, user in planned),
            'same_assignee_count': sum(case.assigned_to_id == user.pk for case, user in planned),
            'executed_count': executed_count,
            'module_count': len({case.module for case in cases}),
            'preview_token': token,
        }
        if mode == 'average':
            result['distribution'] = [
                {
                    'user_id': user.pk,
                    'assignee_name': user.username,
                    'count': sum(target.pk == user.pk for _, target in planned),
                    'case_ids': [case.pk for case, target in planned if target.pk == user.pk],
                }
                for user in assignees
            ]
        else:
            result['assignee_name'] = assignees[0].username
        return Response(result)

    @action(detail=False, methods=['post'])
    def confirm(self, request):
        try:
            snapshot = signing.loads(request.data.get('preview_token', ''), salt=PREVIEW_SALT, max_age=300)
        except (signing.BadSignature, TypeError):
            raise ValidationError({'preview_token': '预览已失效，请重新预览'})
        if snapshot.get('actor_id') != request.user.pk:
            raise PermissionDenied('预览不属于当前用户')
        version = self._scope(request, snapshot.get('project_id'), snapshot.get('version_id'))
        raw_cases = snapshot.get('cases')
        if not isinstance(raw_cases, list):
            raise ValidationError({'preview_token': '无效的预览'})
        case_ids = self._case_ids([item[0] for item in raw_cases if isinstance(item, list) and len(item) == 4])
        mode = snapshot.get('mode', 'single')
        if mode == 'average':
            assignees = self._assignees(version, snapshot.get('user_ids'), len(case_ids))
        elif mode == 'single':
            assignees = [self._assignee(version, snapshot.get('user_id'))]
        else:
            raise ValidationError({'preview_token': '无效的分配方式'})
        reset_executed = self._bool(request.data.get('reset_executed'), 'reset_executed')

        try:
            with transaction.atomic():
                cases = self._selected_cases(version, case_ids, lock=True)
                current_snapshot = [
                    [case.pk, case.status, case.assigned_to_id, case.updated_at.isoformat()]
                    for case in cases
                ]
                if current_snapshot != raw_cases:
                    return Response({'detail': '用例状态或负责人已变化，请重新预览'}, status=status.HTTP_409_CONFLICT)
                if any(case.status != TestCase.Status.PENDING for case in cases) and not reset_executed:
                    raise ValidationError({'reset_executed': '包含已有执行结果的用例，需确认重置'})
                planned = [(case, assignees[index % len(assignees)]) for index, case in enumerate(cases)]
                changed = [
                    (case, user) for case, user in planned
                    if case.assigned_to_id != user.pk or case.status != TestCase.Status.PENDING
                ]
                changed_ids = [case.pk for case, _ in changed]
                changed_by_user = {
                    user.pk: [case for case, target in changed if target.pk == user.pk]
                    for user in assignees
                }
                if changed_ids:
                    now = timezone.now()
                    for user in assignees:
                        user_cases = changed_by_user[user.pk]
                        if not user_cases:
                            continue
                        TestCase.objects.filter(pk__in=[case.pk for case in user_cases]).update(
                            assigned_to=user,
                            status=TestCase.Status.PENDING,
                            updated_by=request.user,
                            updated_at=now,
                        )
                    logs = TestCaseLog.objects.bulk_create([
                        TestCaseLog(
                            test_case_id=case.pk,
                            operator=request.user,
                            action='Update',
                            content=(
                                f'Assigned to {user.username}'
                                + (f'; reset status from {case.status} to pending' if case.status != TestCase.Status.PENDING else '')
                            ),
                        ) for case, user in changed
                    ])
                    publish_bulk_cases(changed_ids)
                    publish_bulk_logs([log.pk for log in logs])
                    for user in assignees:
                        count = len(changed_by_user[user.pk])
                        if count:
                            Notification.objects.create(
                                recipient=user,
                                title='新任务分配',
                                message=f'{request.user.username} 为您分配了 {count} 条测试用例',
                                link=f'/projects/{version.project_id}/testcases?version={version.pk}&assigned_to={user.pk}',
                            )
        except OperationalError as exc:
            if connection.vendor != 'sqlite' or 'database is locked' not in str(exc).lower():
                raise
            return Response({'detail': '用例正在被其他请求处理，请重新预览'}, status=status.HTTP_409_CONFLICT)

        if changed_ids:
            base_url = getattr(settings, 'FRONTEND_URL', '')
            for user in assignees:
                count = len(changed_by_user[user.pk])
                if count:
                    try:
                        name = user.first_name or user.username
                        link = f'/projects/{version.project_id}/testcases?version={version.pk}&assigned_to={user.pk}'
                        send_configured_notifications(
                            request.user, f'给 {name} 分配了 {count} 条测试用例', f'{base_url}{link}',
                        )
                    except Exception:
                        pass
        return Response({
            'message': (
                f'成功平均分配 {len(changed_ids)} 条用例给 {len(assignees)} 位成员'
                if mode == 'average' else f'成功分配 {len(changed_ids)} 条用例给 {assignees[0].username}'
            ),
            'assigned_count': len(changed_ids),
            'unchanged_count': len(cases) - len(changed_ids),
        })
