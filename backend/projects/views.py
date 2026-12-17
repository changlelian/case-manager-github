from rest_framework import permissions, viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import APIException, NotFound, ValidationError
from django.db import models, transaction
from django.db.models.deletion import RestrictedError
import logging

from .models import Project, ProjectCaseType, ProjectTestDevice, Version
from .serializers import ProjectSerializer, ProjectCaseTypeSerializer, ProjectTestDeviceSerializer, VersionSerializer
from accounts.models import UserActivityLog
from accounts.permissions import IsPasswordChangeDone

logger = logging.getLogger(__name__)


class CaseTypeInUse(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = '该类型仍被用例使用，请改为停用'


class AdminWriteProjectConfiguration(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.method in permissions.SAFE_METHODS or (
            request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'
        )


class ProjectCaseTypeViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectCaseTypeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, AdminWriteProjectConfiguration]
    pagination_class = None
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        queryset = ProjectCaseType.objects.select_related('project')
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return queryset.none()
        if user.is_superuser or getattr(user, 'role', '') == 'admin':
            return queryset
        return queryset.filter(models.Q(project__owner=user) | models.Q(project__members=user)).distinct()

    def list(self, request, *args, **kwargs):
        project_id = request.query_params.get('project')
        if project_id == 'all':
            queryset = self.get_queryset().order_by('project__name', 'project_id', 'sort_order', 'id')
            return Response(self.get_serializer(queryset, many=True).data)
        if not project_id:
            raise ValidationError({'project': '请选择项目'})
        if not str(project_id).isdigit():
            raise ValidationError({'project': '项目编号无效'})
        project = Project.objects.filter(pk=project_id)
        if not (request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'):
            project = project.filter(models.Q(owner=request.user) | models.Q(members=request.user))
        if not project.exists():
            raise NotFound('项目不存在或无权访问')
        queryset = self.get_queryset().filter(project_id=project_id)
        return Response(self.get_serializer(queryset, many=True).data)

    def perform_destroy(self, instance):
        from testcases.models import TestCase
        if instance.is_default:
            raise ValidationError({'detail': '请先设置其他默认类型'})
        if TestCase.objects.filter(project_id=instance.project_id, type=instance.code).exists():
            raise CaseTypeInUse()
        instance.delete()

    @action(detail=True, methods=['post'], url_path='set-default')
    def set_default(self, request, pk=None):
        with transaction.atomic():
            instance = self.get_object()
            if not instance.is_enabled:
                raise ValidationError({'detail': '停用类型不能设为默认'})
            Project.objects.select_for_update().get(pk=instance.project_id)
            ProjectCaseType.objects.filter(project_id=instance.project_id, is_default=True).update(is_default=False)
            instance.is_default = True
            instance.save(update_fields=['is_default', 'updated_at'])
        return Response(self.get_serializer(instance).data)


class TestDeviceInUse(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = '该设备仍被用例使用，可将设备停用。'


class ProjectTestDeviceViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectTestDeviceSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, AdminWriteProjectConfiguration]
    pagination_class = None
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        queryset = ProjectTestDevice.objects.select_related('project').order_by('project__name', 'project_id', 'name', 'id')
        user = self.request.user
        if not user.is_authenticated:
            return queryset.none()
        if user.is_superuser or getattr(user, 'role', '') == 'admin':
            return queryset
        projects = Project.objects.filter(models.Q(owner=user) | models.Q(members=user))
        return queryset.filter(project__in=projects)

    def list(self, request, *args, **kwargs):
        devices = self.get_queryset()
        project = request.query_params.get('project')
        if project is not None:
            try:
                project_id = int(project)
            except ValueError:
                raise ValidationError({'project': '项目编号无效'}) from None
            if not 0 < project_id < 2 ** 63:
                raise ValidationError({'project': '项目编号无效'})
            devices = devices.filter(project_id=project_id)
        return Response(self.get_serializer(devices, many=True).data)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except RestrictedError:
            raise TestDeviceInUse() from None


class ProjectViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]
    filterset_fields = ['department', 'owner', 'status']
    search_fields = ['name', 'code', 'description']
    ordering_fields = ['created_at', 'start_at', 'end_at', 'name']

    def get_queryset(self):
        try:
            user = self.request.user
            versions = Version.objects.annotate(
                case_count=models.Count(
                    'testcases',
                    filter=models.Q(
                        testcases__is_deleted=False,
                        testcases__project_id=models.F('project_id'),
                    ),
                ),
            )
            queryset = Project.objects.prefetch_related(
                models.Prefetch('versions', queryset=versions),
            ).order_by('-created_at')
            
            if user.is_superuser or getattr(user, 'role', '') == 'admin':
                return queryset
            
            if not user.is_authenticated:
                return queryset.none()
                
            return queryset.filter(
                models.Q(owner=user) | 
                models.Q(members=user)
            ).distinct()
        except Exception as e:
            logger.error(f"Error in ProjectViewSet.get_queryset: {e}", exc_info=True)
            raise

    def perform_create(self, serializer):
        project = serializer.save(owner=self.request.user)
        try:
            UserActivityLog.objects.create(
                user=self.request.user,
                action='Create Project',
                details=f'Created project "{project.name}"'
            )
        except Exception as e:
            logger.error(f"Failed to log project creation: {e}")

    def perform_update(self, serializer):
        project = serializer.save()
        try:
            UserActivityLog.objects.create(
                user=self.request.user,
                action='Update Project',
                details=f'Updated project "{project.name}"'
            )
        except Exception as e:
            logger.error(f"Failed to log project update: {e}")

    def perform_destroy(self, instance):
        name = instance.name
        instance.delete()
        try:
            UserActivityLog.objects.create(
                user=self.request.user,
                action='Delete Project',
                details=f'Deleted project "{name}"'
            )
        except Exception as e:
            logger.error(f"Failed to log project deletion: {e}")


class VersionViewSet(viewsets.ModelViewSet):
    serializer_class = VersionSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]
    filterset_fields = ['project', 'status', 'category']
    search_fields = ['name', 'description']
    ordering_fields = ['created_at', 'start_date', 'release_date', 'name']

    def get_queryset(self):
        try:
            user = self.request.user
            queryset = Version.objects.all().order_by('-created_at')
            
            if user.is_superuser or getattr(user, 'role', '') == 'admin':
                return queryset
            
            if not user.is_authenticated:
                return queryset.none()
                
            # Users can see versions of projects they are members of
            return queryset.filter(
                models.Q(project__owner=user) | 
                models.Q(project__members=user)
            ).distinct()
        except Exception as e:
            logger.error(f"Error in VersionViewSet.get_queryset: {e}", exc_info=True)
            raise

    def perform_create(self, serializer):
        version = serializer.save()
        try:
            UserActivityLog.objects.create(
                user=self.request.user,
                action='Create Version',
                details=f'Created version "{version.name}" for project "{version.project.name}"'
            )
        except Exception as e:
            logger.error(f"Failed to log version creation: {e}")

    def perform_update(self, serializer):
        version = serializer.save()
        try:
            UserActivityLog.objects.create(
                user=self.request.user,
                action='Update Version',
                details=f'Updated version "{version.name}"'
            )
        except Exception as e:
            logger.error(f"Failed to log version update: {e}")

    def perform_destroy(self, instance):
        name = instance.name
        project_name = instance.project.name
        instance.delete()
        try:
            UserActivityLog.objects.create(
                user=self.request.user,
                action='Delete Version',
                details=f'Deleted version "{name}" from project "{project_name}"'
            )
        except Exception as e:
            logger.error(f"Failed to log version deletion: {e}")
