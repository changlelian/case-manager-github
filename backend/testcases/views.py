from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
import pandas as pd
import io
from openpyxl.styles import Alignment

from .models import TestCase, TestCaseAttachment, TestCaseLog, TestCaseComment, TestCaseExtraDevice
from .serializers import TestCaseSerializer, TestCaseListSerializer, TestCaseAttachmentSerializer, TestCaseLogSerializer, TestCaseCommentSerializer
from projects.models import Project, ProjectCaseType, ProjectTestDevice, Version
from utils.case_notifications import send_case_notification, send_grouped_case_notification
from notifications.models import Notification
from accounts.permissions import IsPasswordChangeDone
from external_api.change_events import publish_bulk_cases, publish_bulk_logs


class TestCasePermission(permissions.BasePermission):
    """
    Custom permission for TestCase:
    - Admin/Superuser: All access
    - Tester: View, Create, Edit, Delete (within allowed projects)
    - Member: View only (within allowed projects)
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if view.action in (
            'list', 'retrieve', 'logs', 'export_cases', 'module_statistics', 'modules', 'dashboard_stats', 'library_totals',
        ):
            return True
            
        # Allow updates so has_object_permission can check assignment
        if view.action in ['update', 'partial_update']:
            return True

        # Explicitly deny assign_cases for non-admins
        # Update: Allow 'assign_cases' permission check to pass for Testers so they might see the interface,
        # but the actual POST action is restricted in the view method.
        if view.action == 'assign_cases':
             return request.user.is_superuser or getattr(request.user, 'role', '') in ['admin', 'manager']

        # Restrict copy_from_version to Admins/Managers only
        if view.action in ['copy_from_version', 'import_cases']:
            return request.user.is_superuser or getattr(request.user, 'role', '') in ['admin', 'manager']

        # For other write operations (create, destroy, etc.)
        if request.user.is_superuser or getattr(request.user, 'role', '') in ['admin', 'manager']:
            return True
        if getattr(request.user, 'role', '') == 'tester':
            return True
            
        return False

    def has_object_permission(self, request, view, obj):
        # Admin/Superuser has full access
        if request.user.is_superuser or getattr(request.user, 'role', '') == 'admin':
            return True
            
        # Check project membership
        is_member = obj.project.owner == request.user or obj.project.members.filter(id=request.user.id).exists()
        if not is_member:
            return False
            
        # Tester can edit/delete if they are project member
        if getattr(request.user, 'role', '') == 'tester':
            # If the case is assigned to someone else, Tester cannot modify it
            if request.method not in permissions.SAFE_METHODS and view.action != 'logs':
                 if obj.assigned_to and obj.assigned_to != request.user:
                     raise PermissionDenied("无权变更他人需要执行的测试用例")
            return True
            
        # Assigned user can edit
        if obj.assigned_to == request.user:
            return True

        # Member can only view (read-only methods)
        if request.method in permissions.SAFE_METHODS or view.action == 'logs':
            return True
            
        return False


class TestCaseViewSet(viewsets.ModelViewSet):
    serializer_class = TestCaseSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, TestCasePermission]
    filterset_fields = ['project', 'version', 'priority', 'type', 'execution_method', 'status', 'module', 'test_item', 'assigned_to']
    search_fields = ['title', 'preconditions', 'steps', 'expected', 'module', 'test_item']
    ordering_fields = ['id', 'created_at', 'updated_at', 'priority', 'module', 'test_item', 'title', 'test_data', 'expected', 'type', 'execution_method', 'version', 'version__name', 'assigned_to', 'assigned_to__username', 'status']

    def get_serializer_class(self):
        if self.action == 'list':
            return TestCaseListSerializer
        return TestCaseSerializer

    def get_queryset(self):
        user = self.request.user
        # Optimize query with select_related to avoid N+1 problems
        queryset = TestCase.objects.select_related(
            'project', 
            'version', 
            'test_device',
            'assigned_to', 
            'created_by', 
            'updated_by',
            'deleted_by'
        ).prefetch_related('project__case_types', 'extra_device_links__device').order_by('-created_at')
        
        # Filter out soft-deleted items by default
        queryset = queryset.filter(is_deleted=False)

        # Custom filtering for Title (Fuzzy)
        title = self.request.query_params.get('title')
        if title:
            queryset = queryset.filter(title__icontains=title)

        if user.is_superuser or getattr(user, 'role', '') == 'admin':
            return queryset
            
        return queryset.filter(
            models.Q(project__owner=user) | models.Q(project__members=user)
        ).distinct()

    def perform_destroy(self, instance):
        # Soft delete
        instance.is_deleted = True
        instance.deleted_at = timezone.now()
        instance.deleted_by = self.request.user
        instance.save()
        
        TestCaseLog.objects.create(
            test_case=instance,
            operator=self.request.user,
            action='Delete',
            content='Moved to Recycle Bin'
        )

        send_case_notification(self.request.user, 'delete', case=instance, single_delete=True)

    def perform_create(self, serializer):
        # Additional check for project membership during creation
        project = serializer.validated_data.get('project')
        user = self.request.user
        if not (user.is_superuser or user.role == 'admin'):
            if not (project.owner == user or project.members.filter(id=user.id).exists()):
                raise PermissionDenied("You do not have permission to create test cases for this project.")
                
        instance = serializer.save(created_by=self.request.user, updated_by=self.request.user)

        # Log creation
        TestCaseLog.objects.create(
            test_case=instance,
            operator=self.request.user,
            action='Create',
            content='Created test case'
        )

        send_case_notification(self.request.user, 'create', case=instance)

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        validated_data = serializer.validated_data
        old_status = instance.status
        old_assignee_id = instance.assigned_to_id
        changed_fields = {
            field for field, value in validated_data.items()
            if field not in ('updated_by', 'updated_at') and getattr(instance, field) != value
        }

        target_project = validated_data.get('project', instance.project)
        if target_project.pk != instance.project_id and not (
            user.is_superuser or getattr(user, 'role', '') == 'admin'
            or target_project.owner_id == user.id
            or target_project.members.filter(id=user.id).exists()
        ):
            raise PermissionDenied('无权将用例移动到目标项目')

        # Check for status change on unassigned case (Tester only)
        if 'status' in validated_data and validated_data['status'] != instance.status:
            # If unassigned (None)
            if not instance.assigned_to:
                if not (user.is_superuser or getattr(user, 'role', '') in ['admin', 'manager']):
                    raise PermissionDenied("请联系管理员完成测试用例分配后，方可执行")

        # Check permission for assigning tasks
        if 'assigned_to' in validated_data:
            new_assignee = validated_data['assigned_to']
            if new_assignee != instance.assigned_to:
                if not (user.is_superuser or getattr(user, 'role', '') in ['admin', 'manager']):
                    raise PermissionDenied("Only admins/managers can assign test cases.")

        changes = []
        change_details = []

        for field, new_value in validated_data.items():
            if field in ['updated_by', 'updated_at', 'created_by', 'created_at']:
                continue

            old_value = getattr(instance, field)
            if field == 'test_devices':
                old_value = instance.test_device_name
                new_value = '、'.join(device.name for device in new_value)
            
            # Handle ForeignKeys (compare IDs or Objects)
            if isinstance(old_value, models.Model):
                if old_value != new_value:
                    changes.append(f"{field}: {old_value} -> {new_value}")
                    change_details.append(f"{field}变更为{new_value}")
            elif old_value != new_value:
                changes.append(f"{field}: {old_value} -> {new_value}")
                # For long text, truncate?
                # The user example: "添加工艺类型名输入为空" implies a summary of what changed.
                # If many fields changed, it might be long.
                if field == 'status':
                    change_details.append(f"状态变更为{new_value}")
                elif field == 'priority':
                    change_details.append(f"优先级变更为{new_value}")
                elif field == 'assigned_to':
                    change_details.append(f"指派给{new_value}")
                else:
                    change_details.append(f"修改了{field}")

        instance = serializer.save(updated_by=self.request.user)
        
        if changes:
            TestCaseLog.objects.create(
                test_case=instance,
                operator=self.request.user,
                action='Update',
                content='\n'.join(changes)
            )
            
            if 'status' in changed_fields:
                send_case_notification(
                    self.request.user, 'status', case=instance,
                    old_status=old_status, new_status=instance.status,
                )
            if changed_fields - {'status', 'assigned_to'}:
                send_case_notification(self.request.user, 'edit', case=instance)
            if 'assigned_to' in changed_fields and instance.assigned_to_id != old_assignee_id and instance.assigned_to:
                send_case_notification(
                    self.request.user, 'assign', case=instance,
                    cases=[instance], assignees=[instance.assigned_to],
                )

    @action(detail=False, methods=['get'], url_path='library-totals')
    def library_totals(self, request):
        return Response(self.get_queryset().aggregate(
            total=models.Count('pk', distinct=True),
            case_library=models.Count(
                'pk', filter=models.Q(version__category=Version.Category.TEST_LIBRARY), distinct=True,
            ),
            dev_library=models.Count(
                'pk', filter=models.Q(version__category=Version.Category.DEV_LIBRARY), distinct=True,
            ),
        ))

    @action(detail=False, methods=['get'], url_path='dashboard-stats')
    def dashboard_stats(self, request):
        user = request.user
        from django.utils import timezone
        import datetime
        today = timezone.now().date()
        log_range = request.query_params.get('log_range', 'day')
        
        # 1. Get User's Projects
        if user.is_superuser or getattr(user, 'role', '') in ['admin', 'manager']:
            projects = Project.objects.all()
        else:
            projects = Project.objects.filter(
                models.Q(owner=user) | models.Q(members=user)
            ).distinct()

        chart_projects = projects
        selected_project_id = request.query_params.get('project')
        if selected_project_id:
            chart_projects = projects.filter(id=selected_project_id)
        
        project_data = [{
            'id': p.id,
            'name': p.name,
            'role': 'Owner' if p.owner == user else 'Member',
            'status': p.status
        } for p in projects]

        # 2. Version Stats (Test cases count per version)
        # Filter cases by user's accessible projects
        # User request: Only show versions displayed in list (usually non-archived)
        # User reported that "v4.3.0" (5 cases) and "v4.2.0" (2 cases) were visible in list but missing/wrong in chart.
        # This implies strict 'active' filter was too narrow (v4.2.0 might be 'released' or 'planned').
        # Relaxing filter to exclude only 'archived' versions.
        # UPDATE: User wants to see what they see in the list. The list does NOT exclude archived versions.
        # So we should match that behavior and show all non-deleted cases grouped by version.
        cases_queryset = TestCase.objects.filter(
            project__in=chart_projects,
            is_deleted=False
        )
        # .exclude(version__status='archived')  # Removed to match list view visibility
        
        version_stats = cases_queryset.values('project__name', 'version__name').annotate(
            count=Count('id')
        ).order_by('project__name', 'version__name')
        
        cleaned_version_stats = []
        for item in version_stats:
            v_name = item['version__name']
            p_name = item['project__name']
            
            if not v_name:
                continue
                
            # Use combined name if multiple projects exist, or just always for clarity
            # "Project A - v1.0"
            label = f"{p_name} {v_name}"
            cleaned_version_stats.append({'name': label, 'value': item['count']})

        # 3. User Stats (Today's activity)
        # Created: Manual Create OR Excel Import
        # Manual: action='Create'
        # Excel Import: action='Import', content='Imported via file'
        created_count = TestCaseLog.objects.filter(
            operator=user,
            created_at__date=today
        ).filter(
            models.Q(action='Create') | 
            models.Q(action='Import', content='Imported via file')
        ).values('test_case').distinct().count()
        
        # Executed: Log has 'status:' in content, by user, today
        # Requirement: Distinct count of cases (frequent execution counts as 1)
        # Requirement: If status consistent with start, don't count (implied by log creation only on change)
        executed_count = TestCaseLog.objects.filter(
            operator=user, 
            content__contains='status:',
            created_at__date=today
        ).values('test_case').distinct().count()
        
        # Edited (Optimized): Only from edit page (implies structural changes like title, steps, expected, etc.)
        # We look for logs containing changes to structural fields.
        opt_fields = ['title:', 'steps:', 'expected:', 'preconditions:', 'test_data:', 'test_item:', 'module:', 'type:']
        opt_query = models.Q()
        for f in opt_fields:
            opt_query |= models.Q(content__contains=f)

        edited_count = TestCaseLog.objects.filter(
            operator=user, 
            action='Update',
            created_at__date=today
        ).filter(opt_query).values('test_case').distinct().count()

        user_stats = {
            'created': created_count,
            'executed': executed_count,
            'edited': edited_count
        }

        # 4. Recent Logs (Global for the user's projects + User Activity Logs)
        # Determine date range based on filter
        log_start_date = today
        if log_range == 'month':
            log_start_date = today.replace(day=1)
        elif log_range == 'year':
            log_start_date = today.replace(month=1, day=1)
        else: # day
            log_start_date = today

        # Get logs for test cases in projects the user has access to
        recent_logs = TestCaseLog.objects.filter(
            test_case__project__in=projects,
            created_at__date__gte=log_start_date
        ).select_related('operator', 'test_case__version').order_by('-created_at')
        
        # Limit to reasonable amount if range is large, but user asked for "show", maybe pagination? 
        # For dashboard, we usually show a limited list. 
        # But user asked "按月 按年 按天 进行筛选", implying they want to see all logs in that range?
        # Dashboard usually shows top N. If they want all, they should go to a dedicated log page.
        # However, to satisfy "retain 1 year log", we just show recent ones here but filter by date.
        # Let's increase limit if range is larger, or keep it 20 for dashboard performance.
        # Wait, if user selects "Year", showing only 20 might be misleading if there are thousands.
        # But showing thousands on dashboard is bad.
        # I will return top 50 for now.
        recent_logs = recent_logs[:50]
        
        logs_data = [{
            'id': f'tc-{log.id}',
            'operator': log.operator.username if log.operator else 'Unknown',
            'action': log.action,
            'content': log.content,
            'test_case': log.test_case.title,
            'test_case_id': log.test_case.id,
            'project_id': log.test_case.project_id,
            'version_id': log.test_case.version_id,
            'library': log.test_case.version.category if log.test_case.version else None,
            'version_name': log.test_case.version.name if log.test_case.version else None,
            'created_at': log.created_at
        } for log in recent_logs]

        # Get User Activity Logs (Login, etc.)
        from accounts.models import UserActivityLog
        user_activity_logs = UserActivityLog.objects.filter(
             created_at__date__gte=log_start_date
        ).select_related('user').order_by('-created_at')[:50]

        for log in user_activity_logs:
            logs_data.append({
                'id': f'ua-{log.id}',
                'operator': log.user.username,
                'action': log.action,
                'content': log.details,
                'test_case': None,
                'test_case_id': None,
                'created_at': log.created_at
            })
        
        # Sort combined logs by created_at descending
        logs_data.sort(key=lambda x: x['created_at'], reverse=True)
        # Return top 50
        logs_data = logs_data[:50]

        return Response({
            'projects': project_data,
            'version_stats': cleaned_version_stats,
            'user_stats': user_stats,
            'logs': logs_data
        })

    @action(detail=False, methods=['get'], url_path='admin-statistics')
    def admin_statistics(self, request):
        """
        Admin/Manager only: Detailed statistics for all projects/versions/users.
        """
        user = request.user
        if not (user.is_superuser or getattr(user, 'role', '') in ['admin', 'manager']):
            raise PermissionDenied("Only admins and managers can view global statistics.")

        if user.is_superuser or getattr(user, 'role', '') == 'admin':
            projects = Project.objects.all().prefetch_related('versions')
        else:
            # Manager sees only projects they own or are members of
            projects = Project.objects.filter(
                models.Q(owner=user) | 
                models.Q(members=user)
            ).distinct().prefetch_related('versions')
            
        data = []

        for project in projects:
            project_stats = {
                'id': project.id,
                'name': project.name,
                'versions': []
            }
            
            for version in project.versions.all():
                # Get cases for this version
                cases = TestCase.objects.filter(project=project, version=version, is_deleted=False).select_related('assigned_to')
                
                # General Stats
                total = cases.count()
                assigned = cases.filter(assigned_to__isnull=False).count()
                unassigned = total - assigned
                
                # Execution Stats (among assigned)
                # Executed: Pass, Fail
                # Not Executed: Pending, NA (following module_statistics logic where NA is remaining)
                assigned_cases = cases.filter(assigned_to__isnull=False)
                assigned_executed = assigned_cases.filter(status__in=['pass', 'fail']).count()
                assigned_not_executed = assigned - assigned_executed

                # User Stats
                user_stats_map = {}
                
                for case in cases:
                    if not case.assigned_to:
                        continue
                        
                    uid = case.assigned_to.id
                    if uid not in user_stats_map:
                        user_stats_map[uid] = {
                            'username': case.assigned_to.username,
                            'total_assigned': 0,
                            'pass': 0,
                            'fail': 0,
                            'na': 0,
                            'pending': 0,
                            'executed': 0 
                        }
                    
                    stats = user_stats_map[uid]
                    stats['total_assigned'] += 1
                    
                    s = (case.status or 'pending').lower()
                    if s == 'pass':
                        stats['pass'] += 1
                        stats['executed'] += 1
                    elif s == 'fail':
                        stats['fail'] += 1
                        stats['executed'] += 1
                    elif s == 'na':
                        stats['na'] += 1
                    else:
                        stats['pending'] += 1

                version_data = {
                    'id': version.id,
                    'name': version.name,
                    'status': version.status,
                    'stats': {
                        'total': total,
                        'assigned': assigned,
                        'unassigned': unassigned,
                        'assigned_executed': assigned_executed,
                        'assigned_not_executed': assigned_not_executed
                    },
                    'user_stats': sorted(user_stats_map.values(), key=lambda x: x['username'])
                }
                project_stats['versions'].append(version_data)
            
            # Only add project if it has versions or cases? 
            # User wants detailed stats, maybe show all projects even empty ones.
            data.append(project_stats)

        return Response(data)

    @action(detail=False, methods=['get'])
    def modules(self, request):
        """Return unique module names for the selected project, library and version."""
        queryset = self.get_queryset()
        
        # Manually apply project/version filters if present, 
        # as we don't want to rely on the full filter_queryset which might include other fields
        project_id = request.query_params.get('project')
        version_id = request.query_params.get('version')
        category = request.query_params.get('category')
        version_name = request.query_params.get('version_name')
        
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        if version_id:
            queryset = queryset.filter(version_id=version_id)
        if category:
            queryset = queryset.filter(version__category=category)
        if version_name:
            queryset = queryset.filter(version__name=version_name)
            
        modules = queryset.values_list('module', flat=True).distinct().order_by('module')
        # Filter out None if any, though CharField usually is empty string
        modules = [m for m in modules if m is not None]
        
        return Response(modules)

    @action(detail=False, methods=['get'], url_path='module-statistics')
    def module_statistics(self, request):
        version_id = request.query_params.get('version_id')
        project_id = request.query_params.get('project_id')
        
        if not version_id:
             return Response({'error': 'Execution version ID is required'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            execution_version = Version.objects.select_related('project').get(pk=version_id)
        except Version.DoesNotExist:
            return Response({'error': 'Execution version does not exist'}, status=status.HTTP_400_BAD_REQUEST)

        if execution_version.category != Version.Category.DEV_LIBRARY:
            return Response({'error': 'Only execution-library versions support execution statistics'}, status=status.HTTP_400_BAD_REQUEST)

        if project_id and str(execution_version.project_id) != str(project_id):
            return Response({'error': 'Project does not match the execution version'}, status=status.HTTP_400_BAD_REQUEST)

        queryset = self.get_queryset()
        queryset = queryset.filter(version_id=version_id)
        if project_id:
             queryset = queryset.filter(project_id=project_id)
        
        # Optimize query: select necessary fields including related assigned_to user info
        # Clear existing select_related to avoid conflict with only()
        cases = queryset.select_related(None).select_related('assigned_to').only(
            'module', 'status', 'assigned_to__id', 'assigned_to__username'
        )

        modules_map = {}
        users_map = {}
        
        # Initialize users_map with all project members to ensure complete list
        # We need to find the project first
        target_project = None
        if project_id:
             try:
                 target_project = Project.objects.get(pk=project_id)
             except Project.DoesNotExist:
                 pass
        elif version_id:
             try:
                 version = Version.objects.select_related('project').get(pk=version_id)
                 target_project = version.project
             except Version.DoesNotExist:
                 pass
        
        if target_project:
             # Add owner
             if target_project.owner:
                 u = target_project.owner
                 users_map[u.id] = {
                   'id': u.id,
                   'username': u.username,
                   'total_assigned': 0,
                   'executed': 0,
                   'remaining': 0,
                   'pass': 0,
                   'fail': 0,
                   'na': 0,
                   'pending': 0,
                   'priorities': {
                       'P0': {'total': 0, 'pass': 0, 'fail': 0},
                       'P1': {'total': 0, 'pass': 0, 'fail': 0},
                       'P2': {'total': 0, 'pass': 0, 'fail': 0},
                       'P3': {'total': 0, 'pass': 0, 'fail': 0},
                   }
                }
             # Add members
             for u in target_project.members.all():
                 users_map[u.id] = {
                    'id': u.id,
                    'username': u.username,
                    'total_assigned': 0,
                    'executed': 0,
                    'remaining': 0,
                    'pass': 0,
                    'fail': 0,
                    'na': 0,
                    'pending': 0,
                    'priorities': {
                        'P0': {'total': 0, 'pass': 0, 'fail': 0},
                        'P1': {'total': 0, 'pass': 0, 'fail': 0},
                        'P2': {'total': 0, 'pass': 0, 'fail': 0},
                        'P3': {'total': 0, 'pass': 0, 'fail': 0},
                    }
                 }

        overall = {
            'total': 0,
            'assigned': 0,
            'unassigned': 0,
            'executed': 0,
            'remaining': 0,
            'pass': 0,
            'fail': 0,
            'na': 0,
            'pending': 0
        }

        for case in cases:
            # Module Stats
            m_name = case.module or 'Uncategorized'
            if m_name not in modules_map:
                modules_map[m_name] = {
                    'module': m_name,
                    'total': 0,
                    'assigned': 0,
                    'unassigned': 0,
                    'assignees': set()
                }
            
            m_stats = modules_map[m_name]
            m_stats['total'] += 1
            
            # Count status for overall
            status_lower = (case.status or 'pending').lower()
            if status_lower == 'pass':
                overall['pass'] += 1
            elif status_lower == 'fail':
                overall['fail'] += 1
            elif status_lower == 'na':
                overall['na'] += 1
            else: # pending or others
                overall['pending'] += 1
            
            # User Stats
            u_id = case.assigned_to_id
            if u_id:
                m_stats['assigned'] += 1
                m_stats['assignees'].add(case.assigned_to.username)
                
                if u_id not in users_map:
                    users_map[u_id] = {
                        'id': u_id,
                        'username': case.assigned_to.username,
                        'total_assigned': 0,
                        'executed': 0,
                        'remaining': 0,
                        'pass': 0,
                        'fail': 0,
                        'na': 0,
                        'pending': 0,
                        'priorities': {
                            'P0': {'total': 0, 'pass': 0, 'fail': 0},
                            'P1': {'total': 0, 'pass': 0, 'fail': 0},
                            'P2': {'total': 0, 'pass': 0, 'fail': 0},
                            'P3': {'total': 0, 'pass': 0, 'fail': 0},
                        }
                    }
                
                u_stats = users_map[u_id]
                u_stats['total_assigned'] += 1
                
                # Priority Stats
                prio = case.priority
                if prio and prio in u_stats['priorities']:
                    u_stats['priorities'][prio]['total'] += 1
                    if status_lower == 'pass':
                        u_stats['priorities'][prio]['pass'] += 1
                    elif status_lower == 'fail':
                        u_stats['priorities'][prio]['fail'] += 1
                
                # Check status
                if status_lower == 'pass':
                    u_stats['pass'] += 1
                    u_stats['executed'] += 1
                elif status_lower == 'fail':
                    u_stats['fail'] += 1
                    u_stats['executed'] += 1
                elif status_lower == 'na':
                    u_stats['na'] += 1
                    u_stats['executed'] += 1
                else: # pending
                    u_stats['pending'] += 1
                    u_stats['remaining'] += 1
                
                # Update overall executed/remaining logic
                if status_lower in ['pass', 'fail']:
                    overall['executed'] += 1
                else:
                    overall['remaining'] += 1
                    
                overall['assigned'] += 1
            else:
                m_stats['unassigned'] += 1
                overall['unassigned'] += 1
                
                # Unassigned cases are also "remaining" execution wise
                if status_lower not in ['pass', 'fail']:
                    overall['remaining'] += 1
            
            overall['total'] += 1

        # Format output
        modules_list = sorted(modules_map.values(), key=lambda x: x['module'])
        # Convert set to list for JSON serialization
        for m in modules_list:
            m['assignees'] = list(m['assignees'])
            
        users_list = sorted(users_map.values(), key=lambda x: x['username'])
        
        return Response({
            'overall': overall,
            'modules': modules_list,
            'users': users_list
        })

    @action(detail=False, methods=['post'], url_path='assign-cases')
    def assign_cases(self, request):
        user_id = request.data.get('user_id')
        version_id = request.data.get('version_id')
        project_id = request.data.get('project_id')
        modules = request.data.get('modules', []) # List of module names
        case_ids = request.data.get('case_ids', []) # Specific case IDs
        
        # Validation
        if not user_id:
             return Response({'error': 'User ID is required'}, status=status.HTTP_400_BAD_REQUEST)

        if version_id:
            try:
                 execution_version = Version.objects.select_related('project').get(pk=version_id)
            except Version.DoesNotExist:
                 return Response({'error': 'Execution version does not exist'}, status=status.HTTP_400_BAD_REQUEST)

            if execution_version.category != Version.Category.DEV_LIBRARY:
                 return Response({'error': 'Only execution-library versions can be assigned'}, status=status.HTTP_400_BAD_REQUEST)

            if project_id and str(execution_version.project_id) != str(project_id):
                 return Response({'error': 'Project does not match the execution version'}, status=status.HTTP_400_BAD_REQUEST)
        elif not case_ids:
            return Response({'error': 'Execution version ID is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Verify user
        try:
             from accounts.models import User
             assignee = User.objects.get(pk=user_id)
        except User.DoesNotExist:
             return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)

        queryset = self.get_queryset()
        
        if case_ids:
            queryset = queryset.filter(id__in=case_ids)
            if version_id:
                queryset = queryset.filter(version_id=version_id)
            if queryset.exclude(version__category=Version.Category.DEV_LIBRARY).exists():
                return Response({'error': 'Only execution-library versions can be assigned'}, status=status.HTTP_400_BAD_REQUEST)
        elif modules and (version_id or project_id):
            if version_id:
                queryset = queryset.filter(version_id=version_id)
            if project_id:
                queryset = queryset.filter(project_id=project_id)
            
            # Handle 'Uncategorized' mapping to empty string
            if 'Uncategorized' in modules:
                queryset = queryset.filter(models.Q(module__in=modules) | models.Q(module=''))
            else:
                queryset = queryset.filter(module__in=modules)
        else:
             return Response({'error': 'Either case_ids or (modules and version/project) required'}, status=status.HTTP_400_BAD_REQUEST)
             
        # Permission check
        if not (request.user.is_superuser or getattr(request.user, 'role', '') in ['admin', 'manager']):
             return Response({'error': 'Permission denied'}, status=status.HTTP_403_FORBIDDEN)

        # Update assigned_to AND reset status to 'pending' (Not Executed)
        with transaction.atomic():
            updated_ids = list(queryset.values_list('id', flat=True))
            count = queryset.update(assigned_to=assignee, status='pending', updated_by=request.user, updated_at=timezone.now())
            log_entries = [TestCaseLog(
                test_case_id=case_id, operator=request.user, action='Update',
                content=f'Assigned to {assignee.username}',
            ) for case_id in updated_ids]
            TestCaseLog.objects.bulk_create(log_entries)
            publish_bulk_cases(updated_ids)
            publish_bulk_logs([log.pk for log in log_entries])
        
        # Send Notification
        if count > 0:
            # Internal Notification
            project_id = None
            if updated_ids:
                 # Use a lightweight query to get project_id from one of the updated cases
                 first_case = TestCase.objects.filter(id=updated_ids[0]).first()
                 if first_case:
                     project_id = first_case.project_id
            
            link = f'/projects/{project_id}/testcases?assigned_to={assignee.id}' if project_id else '/testcases'

            Notification.objects.create(
                recipient=assignee,
                title='新任务分配',
                message=f'{request.user.username} 为您分配了 {count} 条测试用例',
                link=link
            )

            assigned_cases = list(
                TestCase.objects.filter(pk__in=updated_ids).select_related('project', 'version')
            )
            grouped = {}
            for assigned_case in assigned_cases:
                grouped.setdefault(
                    (assigned_case.project_id, assigned_case.version_id), []
                ).append(assigned_case)
            for scoped_cases in grouped.values():
                send_case_notification(
                    request.user, 'assign', project=scoped_cases[0].project,
                    version=scoped_cases[0].version, cases=scoped_cases, assignees=[assignee],
                )
        
        return Response({'message': f'成功分配 {count} 条用例给 {assignee.username}，状态已重置为 PEND'})

    @action(detail=False, methods=['get'], url_path='version-modules')
    def version_modules(self, request):
        version_id = request.query_params.get('version_id')
        target_version_id = request.query_params.get('target_version_id') # Optional

        if not version_id:
            return Response({'error': 'Version ID is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        # 1. Get modules and priorities from Source Version
        source_cases = TestCase.objects.filter(version_id=version_id, is_deleted=False).values('module', 'priority')
        
        module_stats = {}
        for item in source_cases:
            m = item['module'] or 'Uncategorized'
            p = item['priority']
            if m not in module_stats:
                module_stats[m] = {
                    'name': m,
                    'source_priorities': set(),
                    'target_priorities': set()
                }
            module_stats[m]['source_priorities'].add(p)
            
        # 2. If target version provided, check what exists there
        if target_version_id:
            target_cases = TestCase.objects.filter(
                version_id=target_version_id, 
                is_deleted=False,
                module__in=module_stats.keys() # Only check relevant modules
            ).values('module', 'priority')
            
            for item in target_cases:
                m = item['module'] or 'Uncategorized'
                p = item['priority']
                if m in module_stats:
                    module_stats[m]['target_priorities'].add(p)
        
        # 3. Format result
        results = []
        for m_name in sorted(module_stats.keys()):
            stats = module_stats[m_name]
            results.append({
                'name': m_name,
                'source_priorities': sorted(list(stats['source_priorities'])),
                'target_priorities': sorted(list(stats['target_priorities']))
            })
            
        return Response(results)

    @action(detail=False, methods=['post'], url_path='copy-from-version')
    def copy_from_version(self, request):
        source_version_id = request.data.get('source_version')
        target_version_id = request.data.get('target_version')
        source_library = request.data.get('source_library', Version.Category.TEST_LIBRARY)
        import_types = request.data.get('import_types')
        modules = request.data.get('modules', [])
        priorities = request.data.get('priorities', [])
        case_types = request.data.get('case_types', [])
        allowed_import_types = {'all', 'priority', 'case_type', 'module'}
        allowed_libraries = {Version.Category.DEV_LIBRARY, Version.Category.TEST_LIBRARY}

        if import_types is None:
            import_types = [request.data.get('import_type', 'all')]
        if not isinstance(import_types, list):
            import_types = [import_types] if import_types else []
        if not isinstance(modules, list):
            modules = [modules] if modules else []
        if not isinstance(priorities, list):
            priorities = [priorities] if priorities else []
        if not isinstance(case_types, list):
            case_types = [case_types] if case_types else []
        
        if not source_version_id or not target_version_id:
            return Response({'error': 'Source and target versions are required'}, status=status.HTTP_400_BAD_REQUEST)
            
        if source_version_id == target_version_id:
             return Response({'error': 'Source and target versions cannot be the same'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            source_version = Version.objects.select_related('project').get(pk=source_version_id)
            target_version = Version.objects.select_related('project').get(pk=target_version_id)
        except Version.DoesNotExist:
            return Response({'error': 'Source or target version does not exist'}, status=status.HTTP_400_BAD_REQUEST)

        if not set(import_types).issubset(allowed_import_types):
            return Response({'error': 'Unsupported import type'}, status=status.HTTP_400_BAD_REQUEST)

        if source_library not in allowed_libraries:
            return Response({'error': 'Unsupported source library'}, status=status.HTTP_400_BAD_REQUEST)

        if source_version.category != source_library:
            return Response(
                {'error': 'Selected source version does not match the requested source library'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_admin = request.user.is_superuser or getattr(request.user, 'role', '') == 'admin'
        can_access_source = (
            is_admin
            or source_version.project.owner_id == request.user.id
            or source_version.project.members.filter(id=request.user.id).exists()
        )
        can_access_target = (
            is_admin
            or target_version.project.owner_id == request.user.id
            or target_version.project.members.filter(id=request.user.id).exists()
        )
        if not can_access_source or not can_access_target:
            return Response({'error': 'Permission denied for source or target project'}, status=status.HTTP_403_FORBIDDEN)

        is_import_all = not import_types or 'all' in import_types
        selected_import_types = set(import_types) - {'all'}

        if 'priority' in selected_import_types and not priorities:
            return Response({'error': 'At least one priority is required'}, status=status.HTTP_400_BAD_REQUEST)
        if 'case_type' in selected_import_types and not case_types:
            return Response({'error': 'At least one test case type is required'}, status=status.HTTP_400_BAD_REQUEST)
        if 'module' in selected_import_types and not modules:
            return Response({'error': 'At least one module is required'}, status=status.HTTP_400_BAD_REQUEST)

        source_cases = TestCase.objects.filter(version=source_version, is_deleted=False).prefetch_related('extra_device_links')

        if not is_import_all:
            criteria = Q()
            if 'priority' in selected_import_types:
                criteria |= Q(priority__in=priorities)
            if 'case_type' in selected_import_types:
                criteria |= Q(type__in=case_types)
            if 'module' in selected_import_types:
                selected_modules = [module for module in modules if module != 'Uncategorized']
                module_criteria = Q(module__in=selected_modules)
                if 'Uncategorized' in modules:
                    module_criteria |= Q(module='')
                criteria |= module_criteria
            source_cases = source_cases.filter(criteria).distinct()

        if not source_cases.exists():
             return Response({
                 'message': '没有符合筛选条件的来源用例',
                 'imported_count': 0,
                 'skipped_count': 0,
             }, status=status.HTTP_200_OK)

        existing_case_keys = set(
            TestCase.objects.filter(version=target_version, is_deleted=False).values_list(
                'module', 'test_item', 'title', 'priority', 'type', 'execution_method'
            )
        )
        to_create = []
        extra_devices = []
        skipped_count = 0
        for case in source_cases:
            case_key = (case.module, case.test_item, case.title, case.priority, case.type, case.execution_method)
            if case_key in existing_case_keys:
                skipped_count += 1
                continue
            existing_case_keys.add(case_key)
            extra_devices.append(case.test_device_ids[1:] if case.project_id == target_version.project_id else [])
            to_create.append(TestCase(
                project=target_version.project,
                version=target_version,
                module=case.module,
                test_item=case.test_item,
                title=case.title,
                preconditions=case.preconditions,
                steps=case.steps,
                test_data=case.test_data,
                test_device_id=case.test_device_id if case.project_id == target_version.project_id else None,
                expected=case.expected,
                priority=case.priority,
                type=case.type,
                execution_method=case.execution_method,
                status='pending',
                created_by=request.user,
                updated_by=request.user
            ))

        enabled_codes = set(ProjectCaseType.objects.filter(
            project=target_version.project, is_enabled=True
        ).values_list('code', flat=True))
        unsupported_codes = sorted({case.type for case in to_create} - enabled_codes)
        if unsupported_codes:
            return Response({
                'error': f'目标项目未启用以下用例类型：{", ".join(unsupported_codes)}'
            }, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            created_cases = TestCase.objects.bulk_create(to_create)
            TestCaseExtraDevice.objects.bulk_create([
                TestCaseExtraDevice(test_case=case, device_id=device_id)
                for case, device_ids in zip(created_cases, extra_devices) for device_id in device_ids
            ])
            log_entries = [TestCaseLog(
                test_case=case, operator=request.user, action='Import',
                content=f'Imported from version {source_version_id}',
            ) for case in created_cases]
            TestCaseLog.objects.bulk_create(log_entries)
            publish_bulk_cases([case.pk for case in created_cases])
            publish_bulk_logs([log.pk for log in log_entries])

        if created_cases:
            send_grouped_case_notification(request.user, 'import', created_cases)

        message = f'成功导入 {len(created_cases)} 条测试用例'
        if skipped_count:
            message += f'，自动跳过重复用例 {skipped_count} 条'
        return Response({
            'message': message,
            'imported_count': len(created_cases),
            'skipped_count': skipped_count,
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='import')
    def import_cases(self, request):
        file = request.FILES.get('file')
        project_id = request.data.get('project_id')
        version_id = request.data.get('version_id')

        if not file:
            return Response({'error': 'No file uploaded'}, status=status.HTTP_400_BAD_REQUEST)
        if not project_id:
            return Response({'error': 'Project ID is required'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            if file.name.endswith('.csv'):
                df = pd.read_csv(file, dtype={'测试设备': str})
            elif file.name.endswith('.xlsx'):
                df = pd.read_excel(file, dtype={'测试设备': str})
            else:
                return Response({'error': 'Unsupported file format. Use CSV or Excel.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'error': f'Failed to read file: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)

        # Mapping
        column_mapping = {
            '模块名称': 'module',
            '测试项': 'test_item',
            '用例标题': 'title',
            '优先级': 'priority',
            '前置条件': 'preconditions',
            '测试步骤': 'steps',
            '测试数据': 'test_data',
            '预期结果': 'expected',
            '用例类型': 'type',
            '执行方式': 'execution_method',
            '是否通过': 'status'
        }
        
        # Check columns (partial match allows extra columns, but required ones must exist)
        # Relaxed check: Only '用例标题' is strictly required
        if '用例标题' not in df.columns:
             return Response({'error': 'Missing required column: 用例标题'}, status=status.HTTP_400_BAD_REQUEST)

        # Value Mappings
        priority_map = {'P0': 'P0', 'P1': 'P1', 'P2': 'P2', 'P3': 'P3'}
        status_map = {
            'Pass': 'pass', 'pass': 'pass', '通过': 'pass',
            'Fail': 'fail', 'fail': 'fail', '不通过': 'fail', '失败': 'fail',
            'N/A': 'na', 'na': 'na', 'NA': 'na',
            '': 'na', None: 'na'
        }

        success_count = 0
        imported_cases = []
        errors = []

        try:
            project = Project.objects.get(pk=project_id)
        except Project.DoesNotExist:
            return Response({'error': 'Project not found'}, status=status.HTTP_404_NOT_FOUND)
            
        version = None
        if version_id:
             try:
                version = Version.objects.get(pk=version_id, project=project)
             except Version.DoesNotExist:
                return Response({'error': 'Version not found in project'}, status=status.HTTP_400_BAD_REQUEST)

        # Check permissions
        if not (request.user.is_superuser or getattr(request.user, 'role', '') in ['admin', 'manager']):
             if not (project.owner == request.user):
                 return Response({'error': 'Permission denied'}, status=status.HTTP_403_FORBIDDEN)

        # Validate target modules only after checking access to the project.
        excel_modules = set()
        if '模块名称' in df.columns:
            raw_modules = df['模块名称'].dropna().astype(str).str.strip()
            excel_modules = set(raw_modules[raw_modules != ''].unique())
        if excel_modules:
            query = TestCase.objects.filter(project=project, is_deleted=False)
            query = query.filter(version=version) if version else query.filter(version__isnull=True)
            duplicates = excel_modules.intersection(
                query.filter(module__in=excel_modules).values_list('module', flat=True).distinct()
            )
            if duplicates:
                return Response({
                    'error': f'导入失败：检测到模块名称重复，系统不允许导入已有模块。重复模块：{", ".join(sorted(duplicates))}'
                }, status=status.HTTP_400_BAD_REQUEST)

        enabled_types = list(ProjectCaseType.objects.filter(project=project, is_enabled=True))
        enabled_codes = {item.code for item in enabled_types}
        # A stable code wins if another type's display name happens to match it.
        type_map = {item.name: item.code for item in enabled_types}
        type_map.update({item.code: item.code for item in enabled_types})
        # Accept the old standard labels in existing CSV/Excel files.
        for old_name, code in {
            '功能测试': 'functional', '性能测试': 'performance',
            '兼容性测试': 'compatibility', '易用性测试': 'usability',
        }.items():
            if code in enabled_codes:
                type_map.setdefault(old_name, code)
        default_type = next((item.code for item in enabled_types if item.is_default), None)
        if not default_type:
            return Response({'error': '该项目没有启用的默认用例类型'}, status=status.HTTP_400_BAD_REQUEST)

        resolved_types = {}
        type_errors = []
        for index, row in df.iterrows():
            row = row.fillna('')
            if not row.get('用例标题'):
                continue
            raw_type = str(row.get('用例类型', '')).strip()
            code = default_type if not raw_type else type_map.get(raw_type)
            if not code:
                type_errors.append(f'第 {index + 2} 行：用例类型“{raw_type}”在目标项目中不存在或已停用')
            else:
                resolved_types[index] = code
        if type_errors:
            return Response({
                'error': '导入失败：存在无效用例类型',
                'errors': type_errors,
                'imported': 0,
            }, status=status.HTTP_400_BAD_REQUEST)

        method_map = {'人工': 'manual', '自动化': 'automated', 'manual': 'manual', 'automated': 'automated'}
        resolved_methods = {}
        method_errors = []
        for index, row in df.iterrows():
            row = row.fillna('')
            if not row.get('用例标题'):
                continue
            raw_method = str(row.get('执行方式', '')).strip()
            method = method_map.get(raw_method, 'manual' if not raw_method else None)
            if method is None:
                method_errors.append(f'第 {index + 2} 行：执行方式“{raw_method}”只支持人工或自动化')
            else:
                resolved_methods[index] = method
        if method_errors:
            return Response({
                'error': '导入失败：存在无效执行方式',
                'errors': method_errors,
                'imported': 0,
            }, status=status.HTTP_400_BAD_REQUEST)

        resolved_devices = {}
        if '测试设备' in df.columns:
            enabled_devices = dict(ProjectTestDevice.objects.filter(
                project=project, is_enabled=True,
            ).values_list('name', 'id'))
            device_errors = []
            for index, value in df.loc[list(resolved_types), '测试设备'].fillna('').items():
                text = str(value).strip()
                names = text.splitlines() if '\n' in text else [text] if text in enabled_devices else text.split('、')
                resolved_devices[index] = []
                for name in dict.fromkeys(part.strip() for part in names if part.strip()):
                    if name not in enabled_devices:
                        device_errors.append(f'第 {index + 2} 行：测试设备“{name}”在目标项目中不存在或已停用')
                    else:
                        resolved_devices[index].append(enabled_devices[name])
            if device_errors:
                return Response({
                    'error': '导入失败：存在无效测试设备',
                    'errors': device_errors,
                    'imported': 0,
                }, status=status.HTTP_400_BAD_REQUEST)
                 
        for index, row in df.iterrows():
            try:
                # Handle NaN
                row = row.fillna('')
                
                title = row.get('用例标题')
                if not title:
                    continue # Skip empty rows
                
                # Map values
                prio = priority_map.get(str(row.get('优先级')).strip(), 'P2')
                
                c_type = resolved_types[index]
                
                # Force status to PENDING as per requirement "状态全部变为 PEND"
                c_status = 'pending'
                
                device_ids = resolved_devices.get(index, [])
                instance = TestCase(
                    project=project,
                    version=version,
                    module=row.get('模块名称', ''),
                    test_item=row.get('测试项', ''),
                    title=title,
                    priority=prio,
                    preconditions=row.get('前置条件', ''),
                    steps=row.get('测试步骤', ''),
                    test_data=row.get('测试数据', ''),
                    test_device_id=device_ids[0] if device_ids else None,
                    expected=row.get('预期结果', ''),
                    type=c_type,
                    execution_method=resolved_methods[index],
                    status=c_status,
                    created_by=request.user,
                    updated_by=request.user
                )
                
                with transaction.atomic():
                    instance.save()
                    if len(device_ids) > 1:
                        instance.replace_extra_devices(device_ids[1:])
                    TestCaseLog.objects.create(
                        test_case=instance,
                        operator=request.user,
                        action='Import',
                        content='Imported via file'
                    )
                
                success_count += 1
                imported_cases.append(instance)
            except Exception as e:
                errors.append(f"第 {index+2} 行：{str(e)}")

        if imported_cases:
            send_grouped_case_notification(request.user, 'import', imported_cases)

        return Response({
            'status': 'success', 
            'imported': success_count, 
            'errors': errors
        })

    @action(detail=False, methods=['get'], url_path='export')
    def export_cases(self, request):
        ids = request.query_params.get('ids')
        
        if ids:
            # If IDs are provided, export only selected cases
            id_list = [int(x) for x in ids.split(',') if x.isdigit()]
            queryset = self.get_queryset().filter(id__in=id_list)
        else:
            # Otherwise export all matching current filters
            queryset = self.filter_queryset(self.get_queryset())
        
        # Optimize queryset for export
        queryset = queryset.select_related('version', 'assigned_to')

        # Use 'export_format' to avoid conflict with DRF's 'format' suffix/query param
        export_format = request.query_params.get('export_format', 'xlsx')
        
        data = []
        # Reverse mappings for display
        priority_map_rev = {'P0': 'P0', 'P1': 'P1', 'P2': 'P2', 'P3': 'P3'}
        type_names = {
            (item.project_id, item.code): item.name
            for item in ProjectCaseType.objects.filter(
                project_id__in=queryset.values('project_id').distinct()
            )
        }
        status_map_rev = {'pass': 'Pass', 'fail': 'Fail', 'na': 'N/A', 'pending': 'PEND'}
        
        exported_cases = list(queryset)
        for tc in exported_cases:
            data.append({
                'ID': tc.pk,
                '模块名称': tc.module,
                '测试项': tc.test_item,
                '用例标题': tc.title,
                '优先级': priority_map_rev.get(tc.priority, tc.priority),
                '前置条件': tc.preconditions,
                '测试步骤': tc.steps,
                '测试数据': tc.test_data,
                '测试设备': '\n'.join(device.name for device in tc.test_devices),
                '预期结果': tc.expected,
                '用例类型': type_names.get((tc.project_id, tc.type), tc.type),
                '执行方式': tc.get_execution_method_display(),
                '是否通过': status_map_rev.get(tc.status, tc.status),
                '版本': tc.version.name if tc.version else '',
                '执行人': tc.assigned_to.username if tc.assigned_to else ''
            })
            
        df = pd.DataFrame(data)
        
        if export_format == 'csv':
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = 'attachment; filename="testcases.csv"'
            df.to_csv(path_or_buf=response, index=False, encoding='utf-8-sig') # BOM for Excel
        else:
            response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response['Content-Disposition'] = 'attachment; filename="testcases.xlsx"'
            # Use BytesIO for Excel
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df.to_excel(writer, index=False)
                
                # Access the workbook and sheet to apply styles
                worksheet = writer.sheets['Sheet1']
                wrap_alignment = Alignment(wrap_text=True, vertical='top')
                
                # Apply text wrapping to all data cells
                for row in worksheet.iter_rows(min_row=2): 
                    for cell in row:
                        cell.alignment = wrap_alignment
                
                # Optional: Set reasonable column widths
                for col in worksheet.columns:
                    # openpyxl columns are tuples of cells, need to get letter from first cell
                    # But col[0].column is integer in newer openpyxl, .column_letter is safer
                    from openpyxl.utils import get_column_letter
                    col_idx = col[0].column
                    column_letter = get_column_letter(col_idx)
                    worksheet.column_dimensions[column_letter].width = 30

            response.write(output.getvalue())
            
        if exported_cases:
            send_grouped_case_notification(request.user, 'export', exported_cases)
        return response

    @action(detail=False, methods=['post'], url_path='batch-delete')
    def batch_delete(self, request):
        ids = request.data.get('ids', [])
        if not ids:
            return Response({'error': 'No ids provided'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Filter test cases that user has permission to delete
        queryset = self.get_queryset().filter(id__in=ids)
        if not (request.user.is_superuser or getattr(request.user, 'role', '') == 'admin' or getattr(request.user, 'role', '') == 'tester'):
             return Response({'error': 'Permission denied'}, status=status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            deleted_cases = list(queryset.select_related('project', 'version'))
            updated_ids = list(queryset.values_list('id', flat=True))
            count = len(updated_ids)
            queryset.update(is_deleted=True, deleted_at=timezone.now(), deleted_by=request.user, updated_at=timezone.now())
            log_entries = [TestCaseLog(
                test_case_id=tc_id, operator=request.user, action='Delete',
                content='Batch moved to Recycle Bin',
            ) for tc_id in updated_ids]
            TestCaseLog.objects.bulk_create(log_entries)
            publish_bulk_cases(updated_ids)

        if deleted_cases:
            send_grouped_case_notification(request.user, 'delete', deleted_cases)

        return Response({'status': 'success', 'deleted': count}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='batch-update')
    def batch_update(self, request):
        ids = request.data.get('ids', [])
        data = request.data.get('data', {})
        if not ids or not data:
            return Response({'error': 'No ids or data provided'}, status=status.HTTP_400_BAD_REQUEST)

        # Permission check
        is_admin = request.user.is_superuser or getattr(request.user, 'role', '') in ['admin', 'manager']
        is_tester = getattr(request.user, 'role', '') == 'tester'
        
        if not (is_admin or is_tester):
             return Response({'error': 'Permission denied'}, status=status.HTTP_403_FORBIDDEN)

        # Allow updating only specific fields
        allowed_fields = {'priority', 'type', 'status', 'module', 'execution_method'}
        update_data = {k: v for k, v in data.items() if k in allowed_fields}
        replace_devices = 'test_devices' in data
        if replace_devices:
            try:
                device_ids = TestCaseSerializer().fields['test_devices'].run_validation(data['test_devices'])
            except ValidationError:
                return Response({'error': '请提交有效的测试设备编号列表'}, status=status.HTTP_400_BAD_REQUEST)
            device_ids = list(dict.fromkeys(device_ids))

        if not update_data and not replace_devices:
             return Response({'error': 'No valid fields to update'}, status=status.HTTP_400_BAD_REQUEST)

        if 'execution_method' in update_data and update_data['execution_method'] not in TestCase.ExecutionMethod.values:
            return Response({'error': '无效的执行方式'}, status=status.HTTP_400_BAD_REQUEST)

        update_data['updated_by'] = request.user
        update_data['updated_at'] = timezone.now()
        
        # Device assignments must use visible, non-deleted cases in a single project.
        test_cases = (self.get_queryset() if replace_devices else TestCase.objects.all()).filter(id__in=ids)
        
        # RESTRICTION: Testers can only update their own assigned cases
        if not is_admin:
            test_cases = test_cases.filter(assigned_to=request.user)
            
        # Get the actual IDs that will be updated (for logging)
        cases_before_update = list(test_cases.select_related('project', 'version'))
        target_ids = [case.pk for case in cases_before_update]
        
        if not target_ids:
             return Response({'status': 'success', 'updated': 0, 'message': 'No matching cases found or permission denied.'}, status=status.HTTP_200_OK)

        if 'type' in update_data:
            project_ids = set(test_cases.values_list('project_id', flat=True))
            supported_ids = set(ProjectCaseType.objects.filter(
                project_id__in=project_ids, code=update_data['type'], is_enabled=True
            ).values_list('project_id', flat=True))
            if project_ids - supported_ids:
                return Response({'error': '选中的用例包含未启用此类型的项目'}, status=status.HTTP_400_BAD_REQUEST)

        device_changes = {}
        with transaction.atomic():
            if replace_devices:
                projects = {case.project_id for case in cases_before_update}
                if len(projects) != 1:
                    raise ValidationError({'error': '请在同一项目内批量更新测试设备'})
                project_id = projects.pop()
                devices = ProjectTestDevice.objects.select_for_update().filter(
                    project_id=project_id, is_enabled=True,
                ).in_bulk(device_ids)
                if len(devices) != len(device_ids):
                    raise ValidationError({'error': '测试设备不存在、已停用或不属于当前项目'})
                after = '、'.join(devices[pk].name for pk in device_ids) or '—'
                device_changes = {
                    case.pk: f"test_devices: {case.test_device_name or '—'} -> {after}"
                    for case in cases_before_update if case.test_device_ids != device_ids
                }
                test_cases = test_cases.filter(project_id=project_id)
                update_data['test_device_id'] = device_ids[0] if device_ids else None

            count = test_cases.filter(pk__in=target_ids).update(**update_data)
            if replace_devices and count != len(target_ids):
                raise ValidationError({'error': '用例已变化，请刷新后重试'})
            if device_changes:
                TestCaseExtraDevice.objects.filter(test_case_id__in=device_changes.keys()).delete()
                TestCaseExtraDevice.objects.bulk_create([
                    TestCaseExtraDevice(test_case_id=case_id, device_id=device_id)
                    for case_id in device_changes for device_id in device_ids[1:]
                ], batch_size=500)
            log_entries = [TestCaseLog(
                test_case_id=tc_id, operator=request.user, action='Update',
                content=f'Batch update: {update_data}' + ('\n' + device_changes[tc_id] if tc_id in device_changes else ''),
            ) for tc_id in target_ids]
            TestCaseLog.objects.bulk_create(log_entries)
            publish_bulk_cases(target_ids)
            publish_bulk_logs([log.pk for log in log_entries])

        cases_after_update = {
            case.pk: case for case in TestCase.objects.filter(pk__in=target_ids).select_related('project', 'version')
        }
        for previous_case in cases_before_update:
            changed_case = cases_after_update[previous_case.pk]
            if 'status' in update_data and previous_case.status != update_data['status']:
                send_case_notification(
                    request.user, 'status', case=changed_case,
                    old_status=previous_case.status, new_status=update_data['status'],
                )
            if previous_case.pk in device_changes or any(
                key not in ('status', 'updated_by', 'updated_at')
                and getattr(previous_case, key) != value
                for key, value in update_data.items()
            ):
                send_case_notification(request.user, 'edit', case=changed_case)

        return Response({'status': 'success', 'updated': count}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'])
    def logs(self, request, pk=None):
        test_case = self.get_object()
        try:
            limit = int(request.query_params.get('limit', 20))
        except (TypeError, ValueError):
            limit = 20
        try:
            offset = int(request.query_params.get('offset', 0))
        except (TypeError, ValueError):
            offset = 0

        limit = min(max(limit, 1), 50)
        offset = max(offset, 0)
        logs = test_case.logs.all()
        serializer = TestCaseLogSerializer(logs[offset:offset + limit], many=True)
        return Response({
            'count': logs.count(),
            'results': serializer.data,
        })


class TestCaseCommentViewSet(viewsets.ModelViewSet):
    serializer_class = TestCaseCommentSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        # Filter by test_case_id if provided in query params or parent view
        # We'll assume usage like /api/testcases/comments/?test_case=1
        queryset = TestCaseComment.objects.select_related('author').order_by('created_at')
        test_case_id = self.request.query_params.get('test_case')
        if test_case_id:
            queryset = queryset.filter(test_case_id=test_case_id)
        return queryset

    def perform_create(self, serializer):
        test_case = serializer.validated_data.get('test_case')
        # Check permission to view/comment on the test case
        # Re-use TestCasePermission logic or simplified check: member of project
        project = test_case.project
        user = self.request.user
        if not (user.is_superuser or user.role == 'admin'):
            if not (project.owner == user or project.members.filter(id=user.id).exists()):
                raise PermissionDenied("You do not have permission to comment on this test case.")
        
        comment = serializer.save(author=self.request.user)
        send_case_notification(
            user, 'comment', case=test_case, comment=comment.content,
        )

    def perform_update(self, serializer):
        instance = serializer.instance
        user = self.request.user
        
        # Check if user is author
        if instance.author != user:
            raise PermissionDenied("You can only edit your own comments.")
            
        # Check 5 minute window
        time_diff = timezone.now() - instance.created_at
        if time_diff.total_seconds() > 300:
             raise ValidationError("Comments can only be edited within 5 minutes of creation.")
             
        serializer.save()

    def perform_destroy(self, instance):
        user = self.request.user
        # Allow author or admin to delete
        if instance.author != user and not (user.is_superuser or getattr(user, 'role', '') == 'admin'):
             raise PermissionDenied("You do not have permission to delete this comment.")
        
        # Check 5 minute window
        time_diff = timezone.now() - instance.created_at
        if time_diff.total_seconds() > 300:
             raise ValidationError("Comments can only be deleted within 5 minutes of creation.")

        instance.delete()


class RecycleBinViewSet(viewsets.GenericViewSet, viewsets.mixins.ListModelMixin, viewsets.mixins.RetrieveModelMixin, viewsets.mixins.DestroyModelMixin):
    serializer_class = TestCaseSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if not (user.is_superuser or getattr(user, 'role', '') in ['admin', 'manager']):
            return TestCase.objects.none()
        
        # Only show deleted items, older first or newer first? Usually newer deleted first.
        return TestCase.objects.filter(is_deleted=True).select_related(
            'project', 'version', 'test_device', 'assigned_to', 'created_by', 'updated_by', 'deleted_by'
        ).prefetch_related('project__case_types', 'attachments', 'extra_device_links__device').order_by('-deleted_at')

    @action(detail=True, methods=['post'])
    def restore(self, request, pk=None):
        user = request.user
        if not (user.is_superuser or getattr(user, 'role', '') in ['admin', 'manager']):
             raise PermissionDenied("Only admins can restore test cases.")
             
        instance = self.get_object()
        instance.is_deleted = False
        instance.deleted_at = None
        instance.save()
        
        TestCaseLog.objects.create(
            test_case=instance,
            operator=request.user,
            action='Restore',
            content='Restored from Recycle Bin'
        )
        return Response({'status': 'restored'})

    def destroy(self, request, *args, **kwargs):
        user = request.user
        if not (user.is_superuser or getattr(user, 'role', '') in ['admin', 'manager']):
             raise PermissionDenied("Only admins can permanently delete test cases.")
             
        instance = self.get_object()
        self.perform_destroy(instance)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def perform_destroy(self, instance):
        # Permanent delete
        instance.delete()


class TestCaseAttachmentViewSet(viewsets.ModelViewSet):
    queryset = TestCaseAttachment.objects.all().order_by('-uploaded_at')
    serializer_class = TestCaseAttachmentSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ['test_case']

    def perform_create(self, serializer):
        # Ensure the test case exists and user has permission if needed
        serializer.save()
