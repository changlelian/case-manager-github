import time
import uuid
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .authentication import ExternalKeyAuthentication
from .models import ExternalAPIKey, ExternalRateBucket, ExternalRequestAudit
from .permissions import HasExternalKey
from .pagination import cursor_page
from .serializers import case_data, case_type_data, comment_data, log_data, project_data, version_data
from .schema import (
    ASSIGNEE_PARAMETERS, CASE_EXAMPLES, CASE_PARAMETERS, COMMENT_LOG_PARAMETERS, COMMON_ERRORS,
    PAGE_PARAMETERS, PROJECT_PARAMETERS, STATISTICS_PARAMETERS, SYNC_ERRORS, SYNC_EXAMPLES, SYNC_PARAMETERS,
    VERSION_PARAMETERS,
    ExternalAssigneeResponseSerializer, ExternalCaseDetailResponseSerializer,
    ExternalCaseListResponseSerializer, ExternalCaseTypeListResponseSerializer,
    ExternalCommentListResponseSerializer, ExternalEnvelopeSerializer,
    ExternalLogListResponseSerializer, ExternalProjectListResponseSerializer,
    ExternalStatisticsResponseSerializer, ExternalSyncResponseSerializer,
    ExternalVersionListResponseSerializer,
)

logger = logging.getLogger(__name__)


class UnsupportedLibraryForAssigneeSummary(APIException):
    status_code = 400
    default_detail = '基线库不提供负责人执行汇总。'
    default_code = 'unsupported_library_for_assignee_summary'


class ExternalAPIView(APIView):
    authentication_classes = [ExternalKeyAuthentication]
    permission_classes = [HasExternalKey]
    http_method_names = ['get']

    def initialize_request(self, request, *args, **kwargs):
        request = super().initialize_request(request, *args, **kwargs)
        request.external_request_id = 'req_' + uuid.uuid4().hex
        request.external_start = time.monotonic()
        return request

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        limit = getattr(settings, 'EXTERNAL_API_RATE_LIMIT_PER_MINUTE', 60)
        minute = timezone.now().replace(second=0, microsecond=0)
        try:
            with transaction.atomic():
                bucket, _ = ExternalRateBucket.objects.select_for_update().get_or_create(
                    key=request.auth, minute=minute, defaults={'count': 0},
                )
                if bucket.count >= limit:
                    error = APIException('请求过于频繁。')
                    error.status_code = status.HTTP_429_TOO_MANY_REQUESTS
                    error.default_code = 'rate_limited'
                    raise error
                bucket.count += 1
                bucket.save(update_fields=['count'])
        except IntegrityError:
            if not ExternalAPIKey.objects.filter(pk=request.auth.pk).exists():
                raise AuthenticationFailed('API Key 无效或已过期。') from None
            raise

    def handle_exception(self, exc):
        if isinstance(exc, UnsupportedLibraryForAssigneeSummary):
            code = 'unsupported_library_for_assignee_summary'
        elif isinstance(exc, ValidationError):
            code = 'invalid_parameter'
        elif isinstance(exc, PermissionDenied):
            code = 'project_forbidden'
        elif isinstance(exc, NotFound):
            code = 'resource_not_found'
        elif getattr(exc, 'status_code', None) == 405:
            code = 'method_not_allowed'
        elif getattr(exc, 'status_code', None) == 429:
            code = 'rate_limited'
        elif getattr(exc, 'status_code', None) == 410:
            code = 'sync_cursor_expired'
        elif getattr(exc, 'status_code', None) == 401:
            code = 'authentication_failed'
        else:
            code = 'internal_error'
        status_code = getattr(exc, 'status_code', 500)
        if status_code >= 500:
            logger.exception('External API request failed', exc_info=exc)
        message = str(getattr(exc, 'detail', exc)) if status_code < 500 else '服务暂时不可用。'
        response = Response({'error': {'code': code, 'message': message}, 'request_id': self.request.external_request_id}, status=status_code)
        if status_code == 429:
            response['Retry-After'] = '60'
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'no-store'
        response['X-Request-ID'] = request.external_request_id
        if isinstance(response.data, dict) and 'request_id' not in response.data:
            response.data['request_id'] = request.external_request_id
        key = getattr(request, '_auth', None)
        ExternalRequestAudit.objects.create(
            key_prefix=getattr(key, 'prefix', ''), request_id=request.external_request_id,
            path=request.path[:300], method=request.method[:8],
            project_id=kwargs.get('project_id'), version_id=kwargs.get('version_id'),
            status_code=response.status_code,
            elapsed_ms=max(0, int((time.monotonic() - request.external_start) * 1000)),
        )
        return response


class ProjectListView(ExternalAPIView):
    @extend_schema(parameters=PROJECT_PARAMETERS, responses={200: ExternalProjectListResponseSerializer, **COMMON_ERRORS})
    def get(self, request):
        from projects.models import Project
        projects = Project.objects.filter(external_api_keys=request.auth).order_by('id')
        projects = filter_named_resources(request, projects, Project.Status.values)
        return Response(cursor_page(request, projects, project_data, scope='projects', kind='project'))


def reject_unknown(request, allowed):
    unknown = set(request.query_params) - allowed
    if unknown:
        raise ValidationError(f'不支持的参数：{", ".join(sorted(unknown))}')


def filter_named_resources(request, queryset, allowed_statuses, *, extra_parameters=()):
    reject_unknown(request, {'page_size', 'cursor', 'name', 'status', *extra_parameters})
    if name := request.query_params.get('name'):
        queryset = queryset.filter(name__icontains=name)
    resource_status = request.query_params.get('status')
    if resource_status is not None:
        if resource_status not in allowed_statuses:
            raise ValidationError('status 无效。')
        queryset = queryset.filter(status=resource_status)
    return queryset


def authorized_project(request, project_id):
    from projects.models import Project
    project = Project.objects.filter(pk=project_id).first()
    if not project:
        raise NotFound('项目不存在。')
    if not request.auth.projects.filter(pk=project_id).exists():
        raise PermissionDenied('项目不在 API Key 授权范围内。')
    return project


def resolve_scope(request, project_id, library=None, version_id=None):
    from projects.models import Version
    project = authorized_project(request, project_id)
    if version_id is None:
        return project, None, {'project_id': project.id, 'library': None, 'version_id': None, 'version_name': None}
    if library not in {Version.Category.DEV_LIBRARY, Version.Category.TEST_LIBRARY}:
        raise ValidationError('不支持的库类型。')
    version = Version.objects.filter(pk=version_id, project=project, category=library).first()
    if not version:
        raise NotFound('找不到该项目和库下的版本。')
    return project, version, {
        'project_id': project.id, 'library': library,
        'version_id': version.id, 'version_name': version.name,
    }


def scoped_cases(project, version):
    from testcases.models import TestCase
    return TestCase.objects.filter(project=project, version=version, is_deleted=False)


def prepared_cases(queryset):
    return queryset.select_related(
        'project', 'version', 'assigned_to', 'created_by', 'updated_by'
    ).prefetch_related('project__case_types')


def versions_with_case_counts(queryset):
    return queryset.select_related('project').annotate(
        live_count=Count('testcases', filter=Q(testcases__is_deleted=False, testcases__project_id=F('project_id'))),
    )


class CaseTypeListView(ExternalAPIView):
    @extend_schema(parameters=PAGE_PARAMETERS, responses={200: ExternalCaseTypeListResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id=None):
        from projects.models import ProjectCaseType
        reject_unknown(request, {'page_size', 'cursor'})
        queryset = ProjectCaseType.objects.select_related('project')
        if project_id is None:
            queryset = queryset.filter(project__external_api_keys=request.auth)
        else:
            queryset = queryset.filter(project=authorized_project(request, project_id))
        scope = {'project_id': project_id}
        cursor_scope = 'case-types' if project_id is None else f'{project_id}/types'
        return Response({'scope': scope, **cursor_page(request, queryset, case_type_data, scope=cursor_scope, kind='type')})


class VersionListView(ExternalAPIView):
    @extend_schema(parameters=VERSION_PARAMETERS, responses={200: ExternalVersionListResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library):
        from projects.models import Version
        project = authorized_project(request, project_id)
        if library not in {Version.Category.DEV_LIBRARY, Version.Category.TEST_LIBRARY}:
            raise ValidationError('不支持的库类型。')
        versions = versions_with_case_counts(Version.objects.filter(project=project, category=library))
        versions = filter_named_resources(request, versions, Version.Status.values)
        result = cursor_page(request, versions, lambda item: version_data(item, item.live_count),
                             scope=f'{project.id}/{library}/versions', kind='version')
        return Response({'scope': {'project_id': project.id, 'library': library}, **result})


def apply_case_filters(request, queryset, library):
    from testcases.models import TestCase
    allowed = {
        'page_size', 'cursor', 'status', 'assignee_id', 'priority', 'type_code',
        'execution_method', 'module', 'execution_state', 'title', 'test_item',
    }
    reject_unknown(request, allowed)
    if title := request.query_params.get('title'):
        queryset = queryset.filter(title__icontains=title)
    if 'test_item' in request.query_params:
        queryset = queryset.filter(test_item=request.query_params['test_item'])
    raw_status = request.query_params.get('status')
    statuses = None
    if raw_status is not None:
        statuses = raw_status.split(',')
        if not statuses or any(value not in TestCase.Status.values for value in statuses) or len(set(statuses)) != len(statuses):
            raise ValidationError('status 无效。')
    execution_state = request.query_params.get('execution_state')
    if execution_state is not None:
        if library != 'dev_library' or execution_state not in {'completed', 'pending'}:
            raise ValidationError('execution_state 仅支持执行库的 completed 或 pending。')
        execution_statuses = {'pass', 'fail', 'na'} if execution_state == 'completed' else {'pending'}
        if statuses and not set(statuses).issubset(execution_statuses):
            raise ValidationError('status 与 execution_state 冲突。')
        queryset = queryset.filter(status__in=execution_statuses)
    if statuses:
        queryset = queryset.filter(status__in=statuses)
    assignee_id = request.query_params.get('assignee_id')
    if assignee_id is not None:
        if not assignee_id.isdecimal() or int(assignee_id) < 1:
            raise ValidationError('assignee_id 无效。')
        queryset = queryset.filter(assigned_to_id=int(assignee_id))
    priority = request.query_params.get('priority')
    if priority is not None:
        if priority not in TestCase.Priority.values:
            raise ValidationError('priority 无效。')
        queryset = queryset.filter(priority=priority)
    type_code = request.query_params.get('type_code')
    if type_code is not None:
        queryset = queryset.filter(type=type_code)
    execution_method = request.query_params.get('execution_method')
    if execution_method is not None:
        if execution_method not in TestCase.ExecutionMethod.values:
            raise ValidationError('execution_method 无效。')
        queryset = queryset.filter(execution_method=execution_method)
    module = request.query_params.get('module')
    if module is not None:
        queryset = queryset.filter(module=module)
    return queryset


class ScopeResourceView(ExternalAPIView):
    @extend_schema(responses=ExternalEnvelopeSerializer)
    def get(self, request, project_id, resource, library=None, version_id=None, case_id=None):
        from testcases.models import TestCaseComment, TestCaseLog
        project, version, scope = resolve_scope(request, project_id, library, version_id)
        cases = scoped_cases(project, version)
        if resource == 'testcases':
            if case_id is not None:
                reject_unknown(request, set())
                case = prepared_cases(cases).filter(pk=case_id).first()
                if not case:
                    raise NotFound('找不到该范围的用例。')
                return Response({'scope': scope, 'data': case_data(case)})
            cases = apply_case_filters(request, cases, library)
            result = cursor_page(request, prepared_cases(cases), case_data, scope=scope, kind='testcase')
            return Response({'scope': scope, **result})
        if resource == 'sync':
            from .sync import sync_response
            reject_unknown(request, {'page_size', 'cursor'})
            return Response(sync_response(request, project, version, scope))
        if resource in {'comments', 'logs'}:
            reject_unknown(request, {'page_size', 'cursor', 'testcase_id'})
            testcase_id = request.query_params.get('testcase_id')
            if testcase_id is not None:
                if not testcase_id.isdecimal() or not cases.filter(pk=int(testcase_id)).exists():
                    raise NotFound('找不到该范围的用例。')
                cases = cases.filter(pk=int(testcase_id))
            if resource == 'comments':
                queryset = TestCaseComment.objects.filter(test_case__in=cases).select_related('author')
                serializer = comment_data
            else:
                queryset = TestCaseLog.objects.filter(test_case__in=cases).select_related('operator')
                serializer = log_data
            result = cursor_page(request, queryset, serializer, scope=scope, kind=resource)
            return Response({'scope': scope, **result})
        if resource == 'statistics':
            reject_unknown(request, {'group_by'})
            group_by = request.query_params.get('group_by')
            mapping = {'status': 'status', 'priority': 'priority', 'type': 'type', 'module': 'module'}
            if group_by is not None and group_by not in mapping:
                raise ValidationError('group_by 无效。')
            total = cases.count()
            data = dict(cases.values_list(mapping[group_by]).annotate(count=Count('id'))) if group_by else {}
            return Response({'scope': scope, 'total': total, 'group_by': group_by, 'data': data})
        if resource == 'assignee-summary' and version is not None:
            if library != 'dev_library':
                raise UnsupportedLibraryForAssigneeSummary()
            from testcases.models import TestCase
            reject_unknown(request, {'module', 'type_code', 'priority'})
            if 'module' in request.query_params:
                cases = cases.filter(module=request.query_params['module'])
            if 'type_code' in request.query_params:
                cases = cases.filter(type=request.query_params['type_code'])
            priority = request.query_params.get('priority')
            if priority is not None:
                if priority not in TestCase.Priority.values:
                    raise ValidationError('priority 无效。')
                cases = cases.filter(priority=priority)
            grouped = cases.values('assigned_to_id', 'assigned_to__username').annotate(
                total=Count('id'), passed=Count('id', filter=Q(status='pass')),
                failed=Count('id', filter=Q(status='fail')),
                pending=Count('id', filter=Q(status='pending')),
                na=Count('id', filter=Q(status='na')),
            ).order_by('assigned_to_id')
            data = []
            for row in grouped:
                completed = row['passed'] + row['failed'] + row['na']
                pass_fail = row['passed'] + row['failed']
                data.append({
                    'assignee': {'id': row['assigned_to_id'], 'display_name': row['assigned_to__username']} if row['assigned_to_id'] else None,
                    'total': row['total'], 'pass': row['passed'], 'fail': row['failed'],
                    'pending': row['pending'], 'na': row['na'], 'completed': completed,
                    'completion_rate': round(completed / row['total'], 4) if row['total'] else None,
                    'pass_rate': round(row['passed'] / pass_fail, 4) if pass_fail else None,
                })
            return Response({'scope': scope, 'data': data})
        raise NotFound('接口不存在。')


class CaseDetailView(ScopeResourceView):
    @extend_schema(operation_id='external_testcase_detail', responses={200: ExternalCaseDetailResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library, version_id, case_id):
        return super().get(request, project_id, 'testcases', library, version_id, case_id)


class UnversionedCaseDetailView(ScopeResourceView):
    @extend_schema(operation_id='external_unversioned_testcase_detail', responses={200: ExternalCaseDetailResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, case_id):
        return super().get(request, project_id, 'testcases', case_id=case_id)


class CaseListView(ScopeResourceView):
    @extend_schema(parameters=CASE_PARAMETERS, responses={200: ExternalCaseListResponseSerializer, **COMMON_ERRORS}, examples=CASE_EXAMPLES)
    def get(self, request, project_id, library=None, version_id=None):
        return super().get(request, project_id, 'testcases', library, version_id)


class CommentListView(ScopeResourceView):
    @extend_schema(parameters=COMMENT_LOG_PARAMETERS, responses={200: ExternalCommentListResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library=None, version_id=None):
        return super().get(request, project_id, 'comments', library, version_id)


class LogListView(ScopeResourceView):
    @extend_schema(parameters=COMMENT_LOG_PARAMETERS, responses={200: ExternalLogListResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library=None, version_id=None):
        return super().get(request, project_id, 'logs', library, version_id)


class StatisticsView(ScopeResourceView):
    @extend_schema(parameters=STATISTICS_PARAMETERS,
                   responses={200: ExternalStatisticsResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library=None, version_id=None):
        return super().get(request, project_id, 'statistics', library, version_id)


class AssigneeSummaryView(ScopeResourceView):
    @extend_schema(parameters=ASSIGNEE_PARAMETERS,
                   responses={200: ExternalAssigneeResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library, version_id):
        return super().get(request, project_id, 'assignee-summary', library, version_id)


class SyncView(ScopeResourceView):
    @extend_schema(parameters=SYNC_PARAMETERS, responses={200: ExternalSyncResponseSerializer, **SYNC_ERRORS}, examples=SYNC_EXAMPLES)
    def get(self, request, project_id, library=None, version_id=None):
        return super().get(request, project_id, 'sync', library, version_id)


class ExternalNotFoundView(ExternalAPIView):
    @extend_schema(exclude=True)
    def get(self, request, remainder):
        raise NotFound('接口不存在。')
