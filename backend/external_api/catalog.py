from django.db.models import Count, F, Q
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from projects.models import ProjectCaseType, Version
from testcases.models import TestCase

from .pagination import cursor_page
from .schema import (
    COMMON_ERRORS, PAGE_PARAMETERS, VERSION_CATALOG_PARAMETERS, ExternalCaseTypeDetailResponseSerializer,
    ExternalLibraryTotalsResponseSerializer, ExternalModuleStatisticsResponseSerializer,
    ExternalProjectDetailResponseSerializer, ExternalProjectMemberListResponseSerializer,
    ExternalVersionDetailResponseSerializer, ExternalVersionListResponseSerializer,
)
from .serializers import case_type_data, project_detail_data, user_data, version_data
from .views import (
    ExternalAPIView, authorized_project, filter_named_resources, reject_unknown, resolve_scope,
    scoped_cases, versions_with_case_counts,
)


class ProjectDetailView(ExternalAPIView):
    @extend_schema(operation_id='external_project_detail', responses={200: ExternalProjectDetailResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id):
        reject_unknown(request, set())
        return Response({'data': project_detail_data(authorized_project(request, project_id))})


class ProjectMemberListView(ExternalAPIView):
    @extend_schema(parameters=PAGE_PARAMETERS, responses={200: ExternalProjectMemberListResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id):
        reject_unknown(request, {'page_size', 'cursor'})
        project = authorized_project(request, project_id)
        scope = {'project_id': project_id}
        page = cursor_page(request, project.members.all(), user_data, scope=scope, kind='project-member')
        return Response({'scope': scope, **page})


class CaseTypeDetailView(ExternalAPIView):
    @extend_schema(operation_id='external_case_type_detail', responses={200: ExternalCaseTypeDetailResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, case_type_id):
        reject_unknown(request, set())
        project = authorized_project(request, project_id)
        case_type = ProjectCaseType.objects.select_related('project').filter(project=project, pk=case_type_id).first()
        if case_type is None:
            raise NotFound('找不到该项目的用例类型。')
        return Response({'scope': {'project_id': project_id}, 'data': case_type_data(case_type)})


class VersionDetailView(ExternalAPIView):
    @extend_schema(operation_id='external_version_detail', responses={200: ExternalVersionDetailResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library, version_id):
        reject_unknown(request, set())
        project, version, scope = resolve_scope(request, project_id, library, version_id)
        return Response({'scope': scope, 'data': version_data(version, scoped_cases(project, version).count())})


class VersionCatalogView(ExternalAPIView):
    @extend_schema(parameters=VERSION_CATALOG_PARAMETERS, responses={200: ExternalVersionListResponseSerializer, **COMMON_ERRORS})
    def get(self, request):
        versions = versions_with_case_counts(Version.objects.all())
        versions = filter_named_resources(request, versions, Version.Status.values, extra_parameters=('project_id', 'library'))
        project_id = request.query_params.get('project_id')
        if project_id is None:
            versions = versions.filter(project__external_api_keys=request.auth)
        else:
            if not project_id.isascii() or not project_id.isdecimal() or len(project_id) > 19 or int(project_id) < 1:
                raise ValidationError('project_id 无效。')
            project_id = int(project_id)
            versions = versions.filter(project=authorized_project(request, project_id))
        library = request.query_params.get('library')
        if library is not None:
            if library not in Version.Category.values:
                raise ValidationError('不支持的库类型。')
            versions = versions.filter(category=library)
        scope = {'project_id': project_id, 'library': library}
        page = cursor_page(request, versions, lambda version: version_data(version, version.live_count),
                           scope=scope, kind='version-catalog')
        return Response({'scope': scope, **page})


class LibraryTotalsView(ExternalAPIView):
    @extend_schema(responses={200: ExternalLibraryTotalsResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id=None):
        reject_unknown(request, set())
        cases = TestCase.objects.filter(is_deleted=False)
        if project_id is None:
            cases = cases.filter(project__external_api_keys=request.auth)
        else:
            cases = cases.filter(project=authorized_project(request, project_id))
        matching_project = Q(version__project_id=F('project_id'))
        totals = cases.aggregate(
            total=Count('pk'),
            case_library=Count('pk', filter=matching_project & Q(version__category=Version.Category.TEST_LIBRARY)),
            dev_library=Count('pk', filter=matching_project & Q(version__category=Version.Category.DEV_LIBRARY)),
            unversioned=Count('pk', filter=Q(version__isnull=True)),
        )
        return Response({'scope': {'project_id': project_id}, 'data': totals})


class ModuleStatisticsView(ExternalAPIView):
    @extend_schema(responses={200: ExternalModuleStatisticsResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, library=None, version_id=None):
        reject_unknown(request, set())
        project, version, scope = resolve_scope(request, project_id, library, version_id)
        counts = scoped_cases(project, version).values(
            'module', 'status', 'assigned_to_id', 'assigned_to__username',
        ).annotate(count=Count('pk')).order_by('module', 'assigned_to_id', 'status')
        modules = {}
        for row in counts:
            stats = modules.setdefault(row['module'], {
                'module': row['module'], 'total': 0, 'assigned': 0, 'unassigned': 0,
                'pass': 0, 'fail': 0, 'na': 0, 'pending': 0, 'assignees': {},
            })
            stats['total'] += row['count']
            case_status = row['status'].lower()
            stats[case_status if case_status in TestCase.Status.values else 'pending'] += row['count']
            if assignee_id := row['assigned_to_id']:
                stats['assigned'] += row['count']
                stats['assignees'][assignee_id] = {'id': assignee_id, 'display_name': row['assigned_to__username']}
            else:
                stats['unassigned'] += row['count']
        data = [{**stats, 'assignees': list(stats['assignees'].values())} for stats in modules.values()]
        return Response({'scope': scope, 'data': data})
