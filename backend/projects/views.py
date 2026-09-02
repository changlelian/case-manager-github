from rest_framework import permissions, viewsets
from django.db import models
import logging

from .models import Project, Version
from .serializers import ProjectSerializer, VersionSerializer
from accounts.models import UserActivityLog
from accounts.permissions import IsPasswordChangeDone

logger = logging.getLogger(__name__)

class ProjectViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]
    filterset_fields = ['department', 'owner', 'status']
    search_fields = ['name', 'code', 'description']
    ordering_fields = ['created_at', 'start_at', 'end_at', 'name']

    def get_queryset(self):
        try:
            user = self.request.user
            queryset = Project.objects.all().order_by('-created_at')
            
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
