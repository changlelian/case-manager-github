import base64
import hashlib
import json
import re
import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPasswordChangeDone
from ai_assistant.vision import VisionError, current_vision_model, midscene_defaults, public_model, vision_completion
from projects.models import ProjectTestDevice

from . import runtime_cache, script_assets
from .performance import measure, sqlite_writer
from .automation_files import read_file, remove_after_commit, stage_file
from .automation_plans import approved_cases
from .automation_reports import case_report, report_index, report_list
from .automation_scope import (
    EXECUTION_LIBRARY, MAX_CASES, AutomationScopeInput, BatchDeleteInput, CanRunAutomation, TaskConflict,
    accessible_projects, automation_cases, creator_scope,
)
from .execution_nodes import ONLINE_WINDOW, ExecutionNodeAuthentication, accessible_node_filter
from .midscene_yaml import NATIVE_FORMAT, build_yaml, freeze_yaml, supports_yaml
from .models import AutomationCaseReport, AutomationEvent, AutomationTask, ExecutionNode, FailureStrategy
from .rule_issues import RuleIssueInput, legacy_issues, resolve_issues
from .skill_rules import apply_preparation, platform_preparation, prepare_case, published_skills, requirement_issue


TASK_LEASE = timedelta(seconds=120)
RENEW_INTERVAL = timedelta(seconds=15)
ACTIVE = [AutomationTask.Status.RUNNING, AutomationTask.Status.CANCELLING]
FINISHED = {AutomationTask.Status.COMPLETED, AutomationTask.Status.INTERRUPTED, AutomationTask.Status.CANCELLED}
MAX_SCREENSHOT_BYTES = 500_000


def runner_model(snapshot, node):
    version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(?:desktop|android)', node.agent_version)
    if snapshot and 'error' not in snapshot and version and tuple(map(int, version.groups())) >= (1, 26):
        return midscene_defaults(snapshot)
    # Runners before 1.7 enforce their own fixed deadline. Do not report a setting they ignored.
    if snapshot and re.match(r'^automation-runner/1\.[0-6](?:\.\d+)?/', node.agent_version):
        return {k: v for k, v in snapshot.items() if k != 'step_timeout_seconds'}
    return snapshot


def requires_midscene(cases):
    return any(case.get('policy', {}).get('verification') in ('step', 'final') for case in cases)


def preparation_version(cases):
    # A retry uses the protocol of its original snapshot, including 1.16 allowlists.
    configs = [case.get('policy', {}).get('preparation') for case in cases]
    if any(spec and 'skill_scope' in spec for spec in configs):
        return 43
    if any(spec and (spec.get('sensor') or {}).get('scope') == 'preconditions' for spec in configs):
        return 42
    if any(spec and spec.get('mode') == 'goal' for spec in configs):
        return 37
    if any(spec and spec.get('planner') == 'midscene' for spec in configs):
        return 21
    if any(spec and spec.get('list_mode') for spec in configs):
        return 20
    if any(spec and spec.get('mode') == 'case' for spec in configs):
        return 18
    return 16 if any(configs) else 0


def needs_sensor_preparation(cases):
    return any((c.get('policy', {}).get('preparation') or {}).get('sensor') for c in cases)


def supports_page_recovery(node):
    match = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(?:desktop|android)', node.agent_version)
    return bool(match and tuple(map(int, match.groups())) >= (1, 36))


def page_recovery_limits(settings):
    if settings and settings['enabled']:
        # A separate budget also covers cases without any written preconditions.
        return {'max_actions': min(3, settings['max_actions']), 'timeout_seconds': min(90, settings['timeout_seconds'])}


def needs_ai(case):
    return not case.get('script') or case['script'].get('ai_fallback') is True


def needs_takeover(cases):
    return any(c.get('script') and needs_ai(c) for c in cases)


def supports_takeover(node):
    match = re.fullmatch(r'automation-runner/(\d+)\.(\d+)\.\d+/midscene-desktop', node.agent_version)
    return match and tuple(map(int, match.groups())) >= (1, 47)


def freeze_for_node(cases, node, recovery):
    if not supports_yaml(node, native=True):
        return cases
    if recovery and supports_page_recovery(node):
        cases = [case if not needs_ai(case) else dict(case, policy=dict(case['policy'], page_recovery=recovery)) for case in cases]
    return [case if not needs_ai(case) else freeze_yaml(case, native=True) for case in cases]


def needs_skill_connection(cases):
    return any(((c.get('policy', {}).get('preparation') or {}).get('sensor') or {}).get('mode') == 'skill'
               for c in cases)


def has_platform_skill(cases):
    return any(s.get('kind') == 'platform' for case in cases for s in case.get('skills', ()))


def skill_runner_issue(node, cases):
    if minor := preparation_version(cases):
        version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(?:desktop|android)', node.agent_version)
        if not version or tuple(map(int, version.groups())) < (1, minor):
            return f'「{node.name}」自动准备前置条件需要 Midscene 执行器 1.{minor} 或更高版本，请重启执行器并刷新节点。'
    if any(c.get('policy', {}).get('page_recovery') for c in cases) and not supports_page_recovery(node):
        return f'「{node.name}」用例开始前的页面恢复需要 Midscene 执行器 1.36 或更高版本。'
    if has_platform_skill(cases) and node.agent_version.endswith(('/midscene-desktop', '/midscene-android')):
        version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(?:desktop|android)', node.agent_version)
        if not version or tuple(map(int, version.groups())) < (1, 28):
            return f'「{node.name}」平台执行规则 Skill 需要 Midscene 执行器 1.28 或更高版本，请重启执行器并刷新节点。'
    if needs_sensor_preparation(cases):
        version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-desktop', node.agent_version)
        if needs_skill_connection(cases) and (not version or tuple(map(int, version.groups())) < (1, 33)):
            return f'「{node.name}」按 Skill 准备传感器连接需要 Windows 执行器 1.33 或更高版本。'
        if not version or tuple(map(int, version.groups())) < (1, 27):
            return f'「{node.name}」自动连接指定传感器需要 Windows 执行器 1.27 或更高版本，请重启执行器并刷新节点。'
    if any(c.get('policy', {}).get('failure_recovery') for c in cases):
        version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(?:desktop|android)', node.agent_version)
        if not version or tuple(map(int, version.groups())) < (1, 22):
            return f'「{node.name}」失败恢复规则需要 Midscene 执行器 1.22 或更高版本，请重启执行器并刷新节点。'
    if not any(c.get('policy', {}).get('sensor_setup') for c in cases):
        return
    version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-desktop', node.agent_version)
    if not version or tuple(map(int, version.groups())) < (1, 10):
        return f'「{node.name}」复用传感器连接需要 Windows 桌面执行器 1.10 或更高版本，请重启新版执行器并刷新节点。'


def strategy_issue(node, strategy):
    if strategy == FailureStrategy.CONTINUE:
        return
    if strategy in (FailureStrategy.RESTART, FailureStrategy.RETRY) and not (node.android_target or node.windows_launch):
        return f'「{node.name}」重启软件需要配置 Windows 软件启动路径或 Android 应用。'
    version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(?:desktop|android)', node.agent_version)
    minor = 30 if strategy == FailureStrategy.RETRY else 29
    if not version or tuple(map(int, version.groups())) < (1, minor):
        return f'「{node.name}」用例失败处理策略需要 Midscene 执行器 v1.{minor}.0 或更高版本，请升级并重启执行器。'


def can_run(node):
    if node.platform == ExecutionNode.Platform.ANDROID:
        return bool(node.android_project_id and node.android_serial and node.android_package
                    and node.agent_version.endswith('/midscene-android'))
    if node.platform == ExecutionNode.Platform.WINDOWS and node.windows_launch:
        return bool(node.windows_project_id and node.agent_version.endswith('/midscene-desktop'))
    return (node.platform == ExecutionNode.Platform.WINDOWS
            and ExecutionNode.Environment.SIMULATOR in node.environments)


def is_online(node):
    runtime_cache.refresh_nodes([node])
    return bool(node.last_seen_at and timezone.now() - node.last_seen_at <= ONLINE_WINDOW)


def node_block_reason(node):
    if not node.is_enabled:
        return '已停用'
    if node.platform == ExecutionNode.Platform.ANDROID:
        if not can_run(node):
            return '等待 Android 执行器接入'
    elif node.platform != ExecutionNode.Platform.WINDOWS:
        return '需要 Windows 节点'
    elif node.windows_launch and not can_run(node):
        return '等待桌面执行器接入'
    elif not can_run(node):
        return '未勾选模拟器'
    if not is_online(node):
        return '离线'
    return ''


def expire_leases(queryset):
    now = timezone.now()
    overdue = queryset.filter(status__in=ACTIVE, lease_until__lte=now)
    if not overdue.exists():
        return
    overdue.filter(status=AutomationTask.Status.CANCELLING).update(
        status=AutomationTask.Status.CANCELLED, message='停止期间执行器失去连接', finished_at=now,
        current_case_id=None, stop_case_requested=False,
    )
    overdue.filter(status=AutomationTask.Status.RUNNING).update(
        status=AutomationTask.Status.INTERRUPTED, message='执行器长时间未上报进度', finished_at=now,
        current_case_id=None, stop_case_requested=False,
    )


class ExplorationInput(serializers.Serializer):
    module = serializers.CharField(max_length=128, trim_whitespace=False)
    goal = serializers.CharField(max_length=500)
    targets = serializers.ListField(child=serializers.RegexField(r'^[\w一-鿿 ()（）-]{1,40}$'),
                                    max_length=5, default=list)
    rounds = serializers.IntegerField(min_value=1, max_value=5, default=3)

    def validate_targets(self, targets):
        if len(set(targets)) != len(targets):
            raise ValidationError('展开控件不能重复。')
        for name in targets:
            if re.search(r'删除|保存|提交|确认|确定|重置|清空|导入|导出|新增|新建|修改|启动|运行|停止|退出|'
                         r'激光|机器人|标定|传感器|焊接|设备|连接|断开|开关|电源|升级|重启|密码|授权|'
                         r'delete|save|submit|connect|sensor|power|laser|reset|restart|start|stop|run|password',
                         name, re.I):
                raise ValidationError('只允许填写可展开和收起的只读列表或面板名称。')
        return targets


class TaskInput(AutomationScopeInput):
    execution_mode = serializers.ChoiceField(choices=['ai', 'script', 'hybrid'], default='ai')
    routing = serializers.CharField(required=False, max_length=64)
    midscene_yaml = serializers.BooleanField(default=False)
    explorations = ExplorationInput(many=True, max_length=50, required=False, default=list)
    name = serializers.CharField(max_length=120)
    node = serializers.IntegerField(min_value=1, required=False)
    nodes = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, required=False)
    device = serializers.IntegerField(min_value=1, allow_null=True, required=False, default=None)
    plan = serializers.IntegerField(min_value=1, required=False)
    plan_revision = serializers.IntegerField(min_value=1, required=False)
    cases = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, required=False,
                                  max_length=MAX_CASES)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        project, version = attrs['project'], attrs['version']
        if ('node' in attrs) == ('nodes' in attrs):
            raise ValidationError({'node': '请指定单个执行节点或一组执行节点。'})
        node_ids = attrs.pop('nodes') if 'nodes' in attrs else [attrs.pop('node')]
        if len(set(node_ids)) != len(node_ids):
            raise ValidationError({'node': '同一执行节点不能重复选择。'})
        user = self.context['request'].user
        by_id = ExecutionNode.objects.filter(accessible_node_filter(user)).in_bulk(node_ids)
        if len(by_id) != len(node_ids):
            raise ValidationError({'node': '执行节点不存在或无权使用，请刷新后重新选择。'})
        nodes = [by_id[key] for key in node_ids]
        require_yaml = attrs.pop('midscene_yaml')
        for node in nodes:
            if node.android_target and node.android_project_id != project.pk:
                raise ValidationError({'node': '请选择当前项目的 Android 节点。'})
            if node.windows_launch and node.windows_project_id != project.pk:
                raise ValidationError({'node': '请选择当前项目的 Windows 节点。'})
            reason = node_block_reason(node)
            if reason:
                raise ValidationError({'node': f'「{node.name}」不可用（{reason}）。'})

        device = None
        if attrs['device'] is not None:
            device = ProjectTestDevice.objects.filter(pk=attrs['device'], project=project, is_enabled=True).first()
            if device is None:
                raise ValidationError({'device': '请选择该项目已启用的测试设备。'})

        if 'plan' in attrs:
            if 'cases' in attrs or 'plan_revision' not in attrs:
                raise ValidationError({'plan': '请使用已审核的计划版本，不能另外指定用例。'})
            plan, prepared = approved_cases(project, version, attrs['plan'], attrs['plan_revision'], user=user)
            attrs.update(plan=plan, plan_name=plan.name, failure_strategy=plan.failure_strategy)
        else:
            if 'cases' not in attrs or 'plan_revision' in attrs:
                raise ValidationError({'cases': '请选择自动化用例或已审核的执行计划。'})
            case_ids = list(dict.fromkeys(attrs['cases']))
            cases = automation_cases(project, version).in_bulk(case_ids)
            if len(cases) != len(case_ids):
                raise ValidationError({'cases': '有用例不属于当前执行版本，或未设置为自动化。'})
            published = published_skills(project, version)
            prepared = [(cases[key], *prepare_case(cases[key], published)) for key in case_ids]
        mode = attrs.pop('execution_mode')
        attrs.pop('routing', None)
        bindings = script_assets.routes(project, version) if mode != 'ai' else {}
        counts = script_assets.Counter(script_assets.fingerprint(c) for c in
                                        automation_cases(project, version).iterator()) if bindings else {}
        snapshots = []
        issues = []
        for node in nodes:
            if issue := strategy_issue(node, attrs.get('failure_strategy', FailureStrategy.CONTINUE)):
                issues.append(issue)
            if (require_yaml or supports_yaml(node)) and node.agent_version.endswith(
                    ('/midscene-desktop', '/midscene-android')) and not supports_yaml(node, native=True):
                issues.append(f'「{node.name}」使用 Midscene Test 需要 1.25 或更高版本，请重启执行器并刷新节点。')
        preparation = platform_preparation() if any(
            node.android_target or node.windows_launch or node.agent_version.endswith('/midscene-desktop')
            for node in nodes
        ) else None
        for case, snapshot, reasons in prepared:
            digest = script_assets.fingerprint(case) if bindings else None
            script = bindings.get(digest)
            if script and counts.get(digest) != 1:
                issues.append(f'#{case.pk} 内容重复或发生变更，无法唯一匹配脚本。')
            if script and mode == 'hybrid':
                snapshot['script'] = dict(script, ai_fallback=True)
            elif script:
                snapshot.update(script=script, skills=[], policy={
                    'require_device': snapshot['policy']['require_device'], 'verification': 'auto'})
                reasons = []
            elif mode == 'script':
                issues.append(f'#{case.pk} 尚未确认脚本关联。')
            if preparation and needs_ai(snapshot):
                apply_preparation(snapshot, preparation, issues=reasons)
                if snapshot['policy'].get('preparation') and len(snapshot['actions']) > 12:
                    if 'Midscene 每条用例最多支持 12 个步骤' not in reasons:
                        reasons.append('Midscene 每条用例最多支持 12 个步骤')
            if snapshot['policy']['require_device'] and not device:
                reasons.append(requirement_issue(snapshot['skills'], 'require_device', '技能要求选择测试设备'))
            if reasons:
                issues.append(f'{case.title}（#{case.pk}）' + '、'.join(reasons))
            snapshots.append(snapshot)
        if any(c.get('script') for c in snapshots):
            if attrs['explorations']:
                issues.append('包含脚本的任务请关闭模块自主探索。')
            for node in nodes:
                match = re.fullmatch(r'automation-runner/(\d+)\.(\d+)\.\d+/midscene-desktop', node.agent_version)
                if not node.windows_launch or not match or tuple(map(int, match.groups())) < (1, 44):
                    issues.append(f'「{node.name}」需要 Windows 执行器 1.44+ 并配置本地脚本仓库。')
                elif needs_takeover(snapshots) and not supports_takeover(node):
                    issues.append(f'「{node.name}」混合执行失败后重启并转 AI 需要 Windows 执行器 v1.47.0 或以上版本。')
                elif node.script_enabled and node.script_error:
                    issues.append(f'「{node.name}」脚本同步失败：{node.script_error}')
                elif any(c.get('script') and c['script']['commit'] != node.script_commit for c in snapshots):
                    reason = '等待节点同步，请刷新后重新预检' if node.script_enabled else '请在执行节点中启用传统自动化并下载新版执行器'
                    issues.append(f'「{node.name}」{reason}。')
            if not any(map(needs_ai, snapshots)):
                preparation = None
        if attrs['explorations']:
            available = {case['module'] for case in snapshots if case['module'].strip()}
            for spec in attrs['explorations']:
                if spec['module'] not in available:
                    raise ValidationError({'explorations': '仅可探索已选用例的模块，每个模块只能设置一次。'})
                available.remove(spec['module'])
            minimum = 15 if any(spec['rounds'] > 1 for spec in attrs['explorations']) else 14
            for node in nodes:
                match = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(desktop|android)', node.agent_version)
                if not match or tuple(map(int, match.groups()[:2])) < (1, minimum):
                    issues.append(f'「{node.name}」自主探索需要 Midscene 执行器 1.{minimum} 或更高版本，请重启执行器。')
        if any(node.android_target for node in nodes) and any(len(case['actions']) > 12 for case in snapshots):
            issues.insert(0, 'Android 每条用例最多支持 12 个步骤，请先在计划中合并步骤。')
        for node in nodes:
            if issue := skill_runner_issue(node, snapshots):
                issues.insert(0, issue)
            elif requires_midscene(snapshots) and not node.android_target and not node.agent_version.endswith('/midscene-desktop'):
                issues.insert(0, f'「{node.name}」技能包含桌面检查，请在所选节点启动新版 Midscene 桌面执行器并刷新节点。')
        return {**attrs, 'nodes': nodes, 'device': device, 'cases': snapshots, 'issues': issues,
                'page_recovery': page_recovery_limits(preparation)}


def case_metadata(case):
    return {**{key: case[key] for key in ('id', 'title', 'module', 'expected')},
            'script': case.get('script'),
            'has_yaml': bool(case.get('midscene_yaml')),
            'has_preconditions': bool((case.get('preconditions') or '').strip()),
            'preparation': case.get('policy', {}).get('preparation'),
            'verification': case.get('policy', {}).get('verification', 'auto'),
            'skills': [{key: skill[key] for key in ('id', 'name', 'number')} for skill in case['skills']]}


class TaskSummary(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name')
    result_count = serializers.IntegerField(default=0)
    android_package = serializers.CharField(source='android_target.package', default='')
    windows_app = serializers.CharField(source='windows_launch.path', default='')
    vision_model = serializers.SerializerMethodField()

    def get_vision_model(self, obj):
        return public_model(obj.vision_model)

    class Meta:
        model = AutomationTask
        fields = ['id', 'name', 'project', 'project_name', 'version', 'version_name', 'node', 'node_name',
                  'device', 'device_name', 'status', 'case_count', 'result_count', 'message', 'vision_model',
                  'current_case_id', 'stop_case_requested', 'failure_strategy',
                  'plan', 'plan_name', 'plan_revision', 'android_package', 'windows_app', 'created_at', 'started_at', 'finished_at']


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutomationEvent
        fields = ['id', 'sequence', 'case_id', 'exploration', 'step', 'outcome', 'is_result', 'expected', 'actual',
                  'rule_issues', 'has_screenshot', 'created_at']


class AutomationTaskViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = TaskSummary
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, CanRunAutomation]
    filterset_fields = ['project', 'status', 'node']
    search_fields = ['name', 'node_name', 'plan_name']

    @action(detail=False, methods=['get', 'post'])
    def assets(self, request):
        return script_assets.assets(request)

    @staticmethod
    def routing(cases):
        return hashlib.sha256(json.dumps([(c['id'], c.get('script')) for c in cases], sort_keys=True).encode()).hexdigest()

    def scoped_tasks(self):
        return AutomationTask.objects.filter(creator_scope(self.request.user), project__in=accessible_projects(self.request.user))

    def scoped_reports(self):
        return self.scoped_tasks().filter(report_deleted_at__isnull=True, started_at__isnull=False)

    @action(detail=False, methods=['get'])
    def reports(self, request):
        tasks = self.scoped_reports()
        expire_leases(tasks)
        # Page the task IDs first. Grouping all events before LIMIT makes every
        # refresh scan even the completed runs on other pages.
        ids = self.paginate_queryset(self.filter_queryset(tasks).order_by('-id').values_list('pk', flat=True))
        return self.get_paginated_response(list(report_list(tasks.filter(pk__in=ids))))

    @action(detail=True, methods=['get'], url_path='report')
    def report(self, request, pk=None):
        task = get_object_or_404(self.scoped_reports().only('id', 'cases', 'explorations', 'status', 'current_case_id',
                                                         'stop_case_requested'), pk=pk)
        return report_index(task)

    @action(detail=True, methods=['get'], url_path=r'report/(?P<case_id>(?:explore-)?\d+)')
    def report_case(self, request, pk=None, case_id=None):
        task = get_object_or_404(self.scoped_reports().only('id', 'cases'), pk=pk)
        if case_id.startswith('explore-'):
            return case_report(task, None, exploration=int(case_id[8:]))
        return case_report(task, int(case_id))

    def get_queryset(self):
        queryset = self.scoped_tasks()
        if self.action in ('list', 'retrieve'):
            expire_leases(queryset)
        if self.action == 'list':
            return queryset.select_related('project').defer('cases', 'explorations').order_by('-id')
        # Use the partial task/case result index, without grouping every historical step.
        counts = AutomationEvent.objects.filter(task_id=OuterRef('pk'), is_result=True).order_by().values(
            'task_id').annotate(total=Count('*')).values('total')
        queryset = queryset.select_related('project').annotate(
            result_count=Coalesce(Subquery(counts), 0),
        ).order_by('-id')
        if self.action == 'retrieve' and 'after_id' in self.request.query_params:
            return queryset.defer('cases', 'explorations')
        return queryset

    def list(self, request, *args, **kwargs):
        rows = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        runtime_cache.fill_counts(rows)
        response = self.get_paginated_response(self.get_serializer(rows, many=True).data)
        if 'known' not in request.query_params:
            return response
        # Always paginate and authorize on the server. Hash only public fields.
        known = set(request.query_params['known'].split(','))
        versions, changed = {}, []
        for row in response.data['results']:
            token = hashlib.blake2s(json.dumps(row, sort_keys=True).encode(), digest_size=12).hexdigest()
            versions[row['id']] = token
            if token not in known:
                changed.append(row)
        response.data.update(results=changed, versions=versions, ids=list(versions))
        response['Cache-Control'] = 'private, no-store'
        return response

    def task_input(self):
        serializer = TaskInput(data=self.request.data, context={'request': self.request})
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    @action(detail=False, methods=['get'])
    def nodes(self, request):
        nodes = []
        vision_model = public_model(current_vision_model())
        for node in runtime_cache.refresh_nodes(ExecutionNode.objects.filter(accessible_node_filter(request.user))):
            reason = node_block_reason(node)
            nodes.append({'id': node.pk, 'name': node.name, 'hostname': node.hostname,
                          'online': is_online(node), 'agent_version': node.agent_version,
                          'vision_model': runner_model(vision_model, node) if node.agent_version.endswith(
                              ('/midscene-desktop', '/midscene-android')) else None,
                          'platform': node.platform, 'android_project': node.android_project_id,
                          'windows_project': node.windows_project_id, 'windows_launch': node.windows_launch,
                          'is_enabled': node.is_enabled,
                          'android_package': node.android_package,
                          'selectable': not reason, 'unavailable_reason': reason})
        return Response(nodes)

    @action(detail=False, methods=['get'])
    def modules(self, request):
        scope = AutomationScopeInput(data=request.query_params, context={'request': request})
        scope.is_valid(raise_exception=True)
        grouped = {}
        cases = automation_cases(**scope.validated_data).order_by('module', '-created_at', '-pk')
        for module, case_id in cases.values_list('module', 'pk').iterator():
            grouped.setdefault(module, []).append(case_id)
        return Response([{'module': module, 'case_ids': ids} for module, ids in grouped.items()])

    @action(detail=False, methods=['post'])
    def preview(self, request):
        data = self.task_input()
        targets = {bool(n.android_target) for n in data['nodes'] if n.agent_version.endswith(
            ('/midscene-desktop', '/midscene-android'))}
        rows = []
        for case in data['cases']:
            row = case_metadata(case)
            if needs_ai(case) and targets and case['actions'] and (case['policy']['verification'] != 'step' or
                                                 len(case['actions']) == len(case['assertions'])):
                row['midscene_yaml'] = build_yaml(case)
            rows.append(row)
        recovery = data['page_recovery']
        if recovery:
            recovery = dict(recovery, unsupported=[n.name for n in data['nodes'] if not supports_page_recovery(n)])
        return Response({'cases': rows, 'issues': data['issues'], 'page_recovery': recovery,
                         'routing': self.routing(rows)})

    @transaction.atomic
    def create(self, request):
        data = self.task_input()
        issues = data.pop('issues')
        if issues:
            raise ValidationError({'cases': issues})
        nodes = data.pop('nodes')
        cases = data.pop('cases')
        if request.data.get('execution_mode', 'ai') != 'ai' and request.data.get('routing') != self.routing(cases):
            raise TaskConflict('脚本关联或版本已变化，请重新预检。')
        recovery = data.pop('page_recovery')
        # One immutable set of cases, with independent queues, leases and evidence per node.
        tasks = [AutomationTask.objects.create(
            **data, created_by=request.user, version_name=data['version'].name, node=node, node_name=node.name,
            android_target=node.android_target, windows_launch=node.windows_launch,
            cases=freeze_for_node(cases, node, recovery),
            device_name=data['device'].name if data['device'] else '', case_count=len(cases),
        ) for node in nodes]
        result = self.get_serializer(tasks, many=True).data
        return Response({'tasks': result} if 'nodes' in request.data else result[0], status=status.HTTP_201_CREATED)

    def retrieve(self, request, *args, **kwargs):
        task = self.get_object()
        after = request.query_params.get('after_id')
        rows = task.events.defer('screenshot')
        if after is not None:
            if not re.fullmatch(r'[0-9]{1,19}', after) or int(after) > 2**63 - 1:
                raise ValidationError({'after_id': '无效的日志游标。'})
            rows = rows.filter(pk__gt=int(after))
        events = EventSerializer(rows, many=True).data
        cases = None
        for event in events:
            if not event['rule_issues'] and event['outcome'] in ('error', 'failed') and event['case_id']:
                if cases is None:
                    cases = {case['id']: case for case in task.cases}
                if event['case_id'] in cases:
                    event['rule_issues'] = legacy_issues(cases[event['case_id']], event)
        data = dict(self.get_serializer(task).data, events=events)
        if after is None:
            data.update(cases=[case_metadata(case) for case in task.cases], explorations=task.explorations)
        else:
            data['after_id'] = int(after)
        return Response(data, headers={'Cache-Control': 'private, no-store'})

    def _task_case(self, pk, case_id):
        task = get_object_or_404(self.scoped_tasks().only('cases'), pk=pk)
        return next((c for c in task.cases if c['id'] == int(case_id)), None)

    @action(detail=True, methods=['get'], url_path=r'cases/(?P<case_id>\d+)')
    def case_preview(self, request, pk=None, case_id=None):
        case = self._task_case(pk, case_id)
        if not case:
            raise NotFound('该任务中没有此用例的执行快照。')
        fields = ('id', 'title', 'module', 'test_item', 'preconditions', 'test_data',
                  'steps', 'expected', 'actions', 'assertions')
        return Response({key: case[key] for key in fields if key in case},
                        headers={'Cache-Control': 'private, no-store'})

    @action(detail=True, methods=['get'], url_path=r'yaml/(?P<case_id>\d+)')
    def case_yaml(self, request, pk=None, case_id=None):
        case = self._task_case(pk, case_id)
        if not case or not case.get('midscene_yaml'):
            raise NotFound('该用例没有执行脚本快照。')
        return Response({'yaml': case['midscene_yaml']}, headers={'Cache-Control': 'private, no-store'})

    @transaction.atomic
    def delete_results(self, data, *, reports_only=False):
        serializer = BatchDeleteInput(data=data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data['ids']
        scope = self.scoped_reports() if reports_only else self.scoped_tasks()
        tasks = scope.filter(pk__in=ids).only('pk', 'status')
        # Lock the whole selection in a consistent order before cascading to events and screenshots.
        states = list(tasks.select_for_update().order_by('pk').values_list('status', flat=True))
        if len(states) != len(ids):
            raise NotFound('执行记录不存在或无权访问，请刷新列表。')
        if any(state not in FINISHED for state in states):
            raise TaskConflict('只能删除已结束的执行记录，请先取消或停止进行中的任务。')
        if reports_only:
            tasks.update(report_deleted_at=timezone.now())
            AutomationCaseReport.objects.filter(task_id__in=ids).delete()
            for task_id in ids:
                remove_after_commit(task_id, 'reports')
        else:
            tasks.delete()
        return len(ids)

    def destroy(self, request, pk=None):
        self.delete_results({'ids': [pk]})
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['post'], url_path='batch-delete')
    def batch_delete(self, request):
        return Response({'deleted': self.delete_results(request.data)})

    @action(detail=False, methods=['post'], url_path='reports/batch-delete')
    def batch_delete_reports(self, request):
        return Response({'deleted': self.delete_results(request.data, reports_only=True)})

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        task = self.get_object()
        target = AutomationTask.objects.filter(pk=task.pk)
        if not target.filter(status=AutomationTask.Status.QUEUED).update(
            status=AutomationTask.Status.CANCELLED, finished_at=timezone.now(),
        ):
            target.filter(status=AutomationTask.Status.RUNNING).update(status=AutomationTask.Status.CANCELLING)
        task.refresh_from_db()
        runtime_cache.invalidate(task)
        return Response({'status': task.status})

    @action(detail=True, methods=['post'], url_path='stop-case')
    def stop_case(self, request, pk=None):
        task = self.get_object()
        case_id = serializers.IntegerField(min_value=1).run_validation(
            request.data.get('case_id') if isinstance(request.data, dict) else None
        )
        # A delayed confirmation must never stop the next case or a parallel run.
        changed = AutomationTask.objects.filter(
            pk=task.pk, status=AutomationTask.Status.RUNNING, current_case_id=case_id,
            lease_until__gt=timezone.now(),
        ).update(stop_case_requested=True)
        if not changed:
            raise TaskConflict('该用例已结束或任务已停止，请刷新执行报告。')
        runtime_cache.invalidate(task)
        return Response({'stop_case_id': case_id})

    @action(detail=True, methods=['post'])
    def retry(self, request, pk=None):
        task = self.get_object()
        if task.status not in (AutomationTask.Status.COMPLETED, AutomationTask.Status.INTERRUPTED) and not (
            task.status == AutomationTask.Status.CANCELLED and task.started_at
        ):
            raise TaskConflict('仅可重跑已完成、中断或手动停止的任务。')
        if task.node_id and not ExecutionNode.objects.filter(accessible_node_filter(request.user), pk=task.node_id).exists():
            raise ValidationError({'node': '无权使用原执行节点，请使用自己的节点新建任务。'})
        if not task.node or node_block_reason(task.node):
            raise ValidationError({'node': '请先恢复原执行节点。'})
        if not task.version or task.version.project_id != task.project_id or task.version.category != EXECUTION_LIBRARY:
            raise ValidationError({'version': '原执行库版本已不可用。'})
        passed = set(task.events.filter(is_result=True, outcome=AutomationEvent.Outcome.PASSED).values_list('case_id', flat=True))
        cases = [case for case in task.cases if case['id'] not in passed]
        if not cases:
            raise ValidationError({'cases': '没有需要重跑的用例。'})
        if (task.android_target != task.node.android_target or task.windows_launch != task.node.windows_launch
                or (task.windows_launch and task.node.windows_project_id != task.project_id)):
            raise ValidationError({'node': '执行目标已变更，请重新创建任务。'})
        if issue := strategy_issue(task.node, task.failure_strategy) or skill_runner_issue(task.node, cases):
            raise ValidationError({'node': issue})
        if not task.android_target and requires_midscene(cases) and not task.node.agent_version.endswith('/midscene-desktop'):
            raise ValidationError({'node': '请在原节点启动新版 Midscene 桌面执行器。'})
        if needs_takeover(cases) and not supports_takeover(task.node):
            raise ValidationError({'node': '混合执行失败后转 AI 需要执行器 v1.47.0 或以上版本。'})
        if not script_assets.scripts_available(task.project, cases):
            raise ValidationError({'node': '原脚本仓库已移除或切换，请使用当前仓库新建任务。'})
        if any(c.get('script') and c['script']['commit'] != task.node.script_commit for c in cases):
            raise ValidationError({'node': '节点脚本版本与原任务不符，请恢复原版本或新建任务。'})
        if supports_yaml(task.node, native=True):
            cases = [c if not needs_ai(c) else freeze_yaml(c, native=True) for c in cases]
        elif any(c.get('midscene_yaml') for c in cases) or (request.data.get('midscene_yaml') is True
                and task.node.agent_version.endswith(('/midscene-desktop', '/midscene-android'))):
            raise ValidationError({'node': '重跑 YAML 需要 Midscene Test 执行器 1.25 或更高版本，请重启执行器。'})
        retry = AutomationTask.objects.create(
            android_target=task.android_target, windows_launch=task.windows_launch,
            plan_id=task.plan_id, plan_name=task.plan_name, plan_revision=task.plan_revision,
            failure_strategy=task.failure_strategy,
            name=f'重跑 · {task.name}'[:120], project=task.project, version=task.version, version_name=task.version_name,
            node=task.node, node_name=task.node_name, device_id=task.device_id, device_name=task.device_name,
            created_by=request.user, cases=cases, case_count=len(cases),
        )
        return Response(self.get_serializer(retry).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'], url_path=r'evidence/(?P<event_id>\d+)')
    def evidence(self, request, pk=None, event_id=None):
        task = get_object_or_404(self.scoped_tasks().only('pk'), pk=pk)
        event = get_object_or_404(task.events.only('screenshot'), pk=event_id, has_screenshot=True)
        return HttpResponse(read_file(event.screenshot, task.pk, 'screenshots'), content_type='image/jpeg',
                            headers={'Cache-Control': 'private, no-store'})


class WorkerClaimInput(serializers.Serializer):
    project = serializers.IntegerField(min_value=1)
    version = serializers.IntegerField(min_value=1, required=False)
    engine = serializers.ChoiceField(choices=['midscene-desktop', 'simulator'], required=False)


class WorkerView(APIView):
    authentication_classes = [ExecutionNodeAuthentication]
    permission_classes = [permissions.IsAuthenticated]


def worker_case_payload(cases):
    """Share each published revision within this claim, leaving stored snapshots intact."""
    if any(c.get('script') for c in cases):
        return {'cases': cases}
    catalog, indexes, items = [], {}, []
    for case in cases:
        refs = []
        for skill in case['skills']:
            if not skill.get('id') or not skill.get('number'):
                return {'cases': cases}
            key = (skill['id'], skill['number'])
            if key not in indexes:
                indexes[key] = len(catalog)
                catalog.append(skill)
            elif catalog[indexes[key]] != skill:
                # Never substitute different content in a legacy or inconsistent snapshot.
                return {'cases': cases}
            refs.append(indexes[key])
        item = case.copy()
        del item['skills']
        items.append(dict(item, skill_refs=refs))
    return {'skill_catalog': catalog, 'cases': items}


class WorkerClaimView(WorkerView):
    def post(self, request):
        node = request.auth
        if not can_run(node):
            raise ValidationError({'node': '节点与执行模式不匹配，请检查节点配置。'})
        if node.android_target:
            if (request.data.get('engine') != 'midscene-android' or not is_online(node)
                    or request.data.get('target') != node.android_target):
                raise ValidationError({'node': 'Android 节点信息已变更，请重新连接。'})
            scope = {'project_id': node.android_project_id, 'version__project_id': node.android_project_id}
        else:
            serializer = WorkerClaimInput(data=request.data)
            serializer.is_valid(raise_exception=True)
            target = serializer.validated_data
            if node.windows_launch != request.data.get('windows_launch') or (node.windows_launch and (
                target['project'] != node.windows_project_id or target.get('engine') != 'midscene-desktop'
                or not is_online(node)
            )):
                raise ValidationError({'node': 'Windows 启动配置不匹配或已离线，请检查桌面执行器。'})
            scope = {'project_id': target['project'], 'version__project_id': target['project']}
            # Old desktop configs can carry a stale case version. Only legacy simulators
            # (including untyped runners) need their locally configured demo version.
            if target.get('engine') != 'midscene-desktop' and 'version' in target:
                scope['version_id'] = target['version']
        tasks = AutomationTask.objects.filter(node=node)
        expire_leases(tasks)
        if tasks.filter(status__in=ACTIVE).exists():
            return Response(status=status.HTTP_204_NO_CONTENT)
        task = tasks.filter(status=AutomationTask.Status.QUEUED, version__category=EXECUTION_LIBRARY,
                            **scope).order_by('id').first()
        if not task:
            return Response(status=status.HTTP_204_NO_CONTENT)
        if any(c.get('script') for c in task.cases) and not script_assets.scripts_available(task.project, task.cases):
            raise TaskConflict('排队任务的脚本仓库已移除或切换，请取消原任务并重新创建。')
        if task.android_target != node.android_target or task.windows_launch != node.windows_launch:
            raise TaskConflict('排队任务的执行目标已变更，请取消原任务。')
        if not node.android_target and requires_midscene(task.cases) and target.get('engine') != 'midscene-desktop':
            return Response(status=status.HTTP_204_NO_CONTENT)
        yaml_worker = request.data.get('midscene_yaml') is True and request.data.get('engine') in (
            'midscene-desktop', 'midscene-android')
        if any(c.get('midscene_yaml') for c in task.cases) and not yaml_worker:
            raise TaskConflict('任务使用标准 YAML，请重启 1.24 或更高版本的执行器。')
        # Older runners use their own environment. Never attribute a platform model to those runs.
        platform_model = request.data.get('model_source') == 'platform' and request.data.get('engine') in (
            'midscene-desktop', 'midscene-android',
        )
        if any(c.get('script') for c in task.cases) and (
                request.data.get('script_project') != task.project_id or request.data.get('engine') != 'midscene-desktop'):
            raise TaskConflict('该节点未启用当前项目的脚本仓库，请检查执行器配置。')
        if node.script_enabled and any(c.get('script') and c['script']['commit'] != request.data.get('script_commit')
                                       for c in task.cases):
            raise TaskConflict('任务脚本版本未就绪，请等待节点同步。')
        native = yaml_worker and platform_model and request.data.get('midscene_test') == NATIVE_FORMAT
        if needs_takeover(task.cases) and (not native or request.data.get('script_ai_fallback') is not True):
            raise TaskConflict('混合执行失败后转 AI 需要执行器 v1.47.0 或以上版本。')
        if any(c.get('policy', {}).get('page_recovery') for c in task.cases) and (
                not native or request.data.get('page_recovery') is not True):
            raise TaskConflict('任务要求在用例开始前检查并恢复页面，请升级到 Midscene 执行器 1.36 或更高版本。')
        if task.failure_strategy == FailureStrategy.RETRY and request.data.get('midscene_restart_retry') is not True:
            raise TaskConflict('重启后重试本条需要 Midscene 执行器 v1.30.0 或更高版本。')
        if task.failure_strategy != FailureStrategy.CONTINUE and (
                not native or request.data.get('case_failure_strategy') is not True):
            raise TaskConflict('该任务配置了用例失败处理策略，请使用 v1.29.0 或更高版本的 Midscene 执行器。')
        if (request.data.get('engine') in ('midscene-desktop', 'midscene-android')
                and has_platform_skill(task.cases) and request.data.get('platform_skill') is not True):
            raise TaskConflict('任务包含平台执行规则 Skill，请重启 1.28 或更高版本的 Midscene 执行器。')
        if needs_skill_connection(task.cases) and request.data.get('skill_connection') is not True:
            raise TaskConflict('任务需要按 Skill 准备传感器连接，请升级到 Windows 执行器 1.33 或更高版本。')
        if needs_sensor_preparation(task.cases) and not (
            native and request.data.get('sensor_preparation') is True and request.data.get('engine') == 'midscene-desktop'
        ):
            raise TaskConflict('该任务需要自动连接指定传感器，请重启 Windows 执行器 1.27 或更高版本。')
        if not native and any(c.get('yaml_format') == NATIVE_FORMAT for c in task.cases):
            raise TaskConflict('任务要求官方 Midscene Test 引擎，请重启 1.25 或更高版本的执行器。')
        if not native and any(c.get('policy', {}).get('sensor_setup') for c in task.cases) and request.data.get('sensor_setup') is not True:
            raise TaskConflict('任务要求复用传感器连接，请重启新版 Windows 桌面执行器。')
        if task.explorations and (not platform_model or request.data.get('module_exploration') is not True):
            raise TaskConflict('任务包含模块探索，请重启 1.14 或更高版本的 Midscene 执行器。')
        if not native and any(c.get('policy', {}).get('failure_recovery') for c in task.cases) and (
            not platform_model or request.data.get('step_guard') is not True
        ):
            raise TaskConflict('任务要求执行失败恢复规则，请重启 1.22 或更高版本的 Midscene 执行器。')
        minor = preparation_version(task.cases)
        if minor >= 43 and request.data.get('skill_preparation') is not True:
            raise TaskConflict('按 Skill 自动准备需要 Windows 或 Android 执行器 1.43 或更高版本。')
        if any(((case.get('policy', {}).get('preparation') or {}).get('sensor') or {}).get('scope') == 'preconditions'
               for case in task.cases) and request.data.get('skill_sensor_scope') is not True:
            raise TaskConflict('按前置条件原文判断传感器连接需要 Windows 执行器 1.42 或更高版本。')
        if minor >= 37 and (not native or request.data.get('goal_preparation') is not True):
            raise TaskConflict('该任务按目标准备前置条件，请使用 Midscene 执行器 1.37 或更高版本。')
        if not native and minor and (not platform_model or request.data.get('preparation') is not True or
                      (minor >= 18 and request.data.get('case_preparation') is not True) or
                      (minor >= 20 and request.data.get('list_preparation') is not True) or
                      (minor >= 21 and request.data.get('midscene_preparation') is not True)):
            raise TaskConflict(f'任务要求自动准备前置条件，请重启 1.{minor} 或更高版本的 Midscene 执行器。')
        if any(spec['rounds'] > 1 for spec in task.explorations) and request.data.get('exploration_rounds') is not True:
            raise TaskConflict('任务包含多轮探索，请重启 1.15 或更高版本的 Midscene 执行器。')
        vision_model = runner_model(current_vision_model(), node) if platform_model and any(map(needs_ai, task.cases)) else None
        # Upgrade previously queued cases from their frozen inputs, not from the live test case.
        if yaml_worker:
            task.cases = [c if not needs_ai(c) else freeze_yaml(c, android=bool(node.android_target), native=native) for c in task.cases]
        lease = secrets.token_urlsafe(24)
        now = timezone.now()
        try:
            claimed = tasks.filter(pk=task.pk, status=AutomationTask.Status.QUEUED).update(
                status=AutomationTask.Status.RUNNING, lease=lease, lease_until=now + TASK_LEASE, started_at=now,
                vision_model=vision_model, cases=task.cases,
            )
        except IntegrityError:
            claimed = False
        if not claimed:
            return Response(status=status.HTTP_204_NO_CONTENT)
        payload = (worker_case_payload(task.cases) if request.data.get('skill_catalog') is True
                   else {'cases': task.cases})
        return Response({'id': task.pk, 'lease': lease, 'project': task.project_id,
                         'version': task.version_id, 'version_name': task.version_name,
                         'failure_strategy': task.failure_strategy,
                         'vision_model': public_model(vision_model),
                         'android_target': task.android_target, 'windows_launch': task.windows_launch,
                         'device_name': task.device_name, 'explorations': task.explorations, **payload},
                        headers={'Cache-Control': 'no-store'})


class WorkerVisionView(WorkerView):
    def post(self, request, task_id):
        if int(request.META.get('CONTENT_LENGTH') or 0) > 16 * 1024 * 1024:
            return Response({'detail': '模型请求超过 16 MB，请降低测试屏幕分辨率。'}, status=413)
        lease = request.data.get('lease') if isinstance(request.data, dict) else None
        if not isinstance(lease, str) or not 1 <= len(lease) <= 48:
            raise ValidationError({'detail': '缺少有效的任务执行凭证。'})
        active = AutomationTask.objects.filter(
            pk=task_id, node=request.auth, lease=lease, status=AutomationTask.Status.RUNNING,
        )
        task = get_object_or_404(active.only('vision_model', 'current_case_id', 'stop_case_requested'),
                                 lease_until__gt=timezone.now())
        if task.stop_case_requested:
            raise TaskConflict('当前用例正在停止。')
        active = active.filter(current_case_id=task.current_case_id, stop_case_requested=False)
        try:
            with measure('model'):
                result = vision_completion(task.vision_model, request.data.get('completion'))
        except VisionError as exc:
            return Response({'detail': str(exc), 'retryable': exc.retryable},
                            status=400, headers={'Cache-Control': 'no-store'})
        # Cancellation may have arrived while the model was processing a screenshot.
        if not active.filter(lease_until__gt=timezone.now()).exists():
            raise TaskConflict('当前用例已结束、任务已取消或执行权限已超时。')
        return Response(result, headers={'Cache-Control': 'no-store'})


class WorkerEventInput(serializers.Serializer):
    exploration = serializers.IntegerField(min_value=1, max_value=50, required=False)
    sequence = serializers.IntegerField(min_value=1, max_value=2_147_483_647)
    case_id = serializers.IntegerField(min_value=1, allow_null=True, default=None)
    step = serializers.CharField(max_length=120)
    outcome = serializers.ChoiceField(choices=AutomationEvent.Outcome.choices)
    is_result = serializers.BooleanField(default=False)
    expected = serializers.CharField(max_length=12000, allow_blank=True, default='')
    actual = serializers.CharField(max_length=12000, allow_blank=True, default='')
    rule_issues = RuleIssueInput(many=True, max_length=64, required=False)
    screenshot = serializers.CharField(max_length=(MAX_SCREENSHOT_BYTES + 2) // 3 * 4, allow_blank=True, default='')

    def validate_screenshot(self, value):
        if not value:
            return b''
        try:
            data = base64.b64decode(value, validate=True)
        except ValueError:
            raise ValidationError('截图编码无效。') from None
        if not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9') or len(data) > MAX_SCREENSHOT_BYTES:
            raise ValidationError('截图必须为 JPEG 且小于 500 KB。')
        return data


class WorkerUpdateInput(serializers.Serializer):
    requires_review = serializers.BooleanField(default=False)
    lease = serializers.CharField(max_length=48)
    operation = serializers.ChoiceField(choices=['poll', 'start_case', 'event', 'finish'])
    case_id = serializers.IntegerField(min_value=1, required=False)
    event = WorkerEventInput(required=False)
    message = serializers.CharField(max_length=500, allow_blank=True, default='')


class WorkerUpdateView(WorkerView):
    def post(self, request, task_id):
        serializer = WorkerUpdateInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        tasks = AutomationTask.objects.filter(pk=task_id, node=request.auth, lease=data['lease'])
        if data['operation'] == 'poll':
            if runtime_cache.hint(task_id, request.auth.pk, data['lease']) is not None:
                return Response({'status': 'running', 'stop_case_id': None}, headers={'Cache-Control': 'no-store'})
            now = timezone.now()
            task = get_object_or_404(tasks.only('status', 'lease_until', 'current_case_id', 'stop_case_requested'))
            if task.status not in ACTIVE or not task.lease_until or task.lease_until <= now:
                raise TaskConflict('任务已结束或执行权限已超时。')
            if task.lease_until <= now + TASK_LEASE - RENEW_INTERVAL:
                # Compare-and-set: concurrent polls cannot overwrite a fresher lease.
                with sqlite_writer():
                    now = timezone.now()
                    tasks.filter(status__in=ACTIVE, lease_until=task.lease_until, lease_until__gt=now).update(
                        lease_until=now + TASK_LEASE)
                task = get_object_or_404(tasks.only('status', 'lease_until', 'current_case_id', 'stop_case_requested'))
                if task.status not in ACTIVE or not task.lease_until or task.lease_until <= now:
                    raise TaskConflict('任务已结束或执行权限已超时。')
            runtime_cache.remember(task, request.auth.pk, data['lease'],
                                   task.lease_until - TASK_LEASE + RENEW_INTERVAL)
            return Response({'status': task.status,
                             'stop_case_id': task.current_case_id if task.stop_case_requested else None},
                            headers={'Cache-Control': 'no-store'})
        event = data.get('event')
        if data['operation'] == 'event' and event and event['screenshot']:
            if not tasks.filter(status__in=ACTIVE, lease_until__gt=timezone.now()).exists():
                raise TaskConflict('任务已结束或执行权限已超时。')
            with stage_file(task_id, 'screenshots', event['screenshot']) as upload:
                event['screenshot'] = upload['reference']
                return self.write_update(tasks, data, upload)
        return self.write_update(tasks, data)

    @sqlite_writer()
    @transaction.atomic
    def write_update(self, tasks, data, upload=None):
        now = timezone.now()
        renewed = tasks.filter(status__in=ACTIVE, lease_until__gt=now).update(lease_until=now + TASK_LEASE)
        task = get_object_or_404(tasks)
        operation = data['operation']
        if not renewed:
            # A dropped finish response can be replayed only by the same node and lease.
            if operation == 'finish' and task.status in FINISHED:
                return Response({'status': task.status})
            raise TaskConflict('任务已结束或执行权限已超时。')

        if task.status == AutomationTask.Status.CANCELLING and operation != 'finish':
            return Response({'status': task.status})
        extra = {}
        if operation == 'start_case':
            case_id = data.get('case_id')
            case = next((item for item in task.cases if item['id'] == case_id), None)
            if not case:
                raise ValidationError({'case_id': '该用例不属于任务。'})
            if task.current_case_id not in (None, case_id) or task.events.filter(case_id=case_id, is_result=True).exists():
                raise TaskConflict('上一条用例尚未结束或该用例已有结果。')
            task.current_case_id = case_id
            task.save(update_fields=['current_case_id'])
        elif operation == 'event':
            stored = self.record_event(task, data.get('event'))
            if upload:
                upload['used'] = stored
            if data['event']['is_result'] and (task.explorations or task.failure_strategy != FailureStrategy.CONTINUE):
                extra['case_outcome'] = task.events.get(sequence=data['event']['sequence']).outcome
        elif operation == 'finish':
            if task.status == AutomationTask.Status.CANCELLING:
                task.status = AutomationTask.Status.CANCELLED
                if task.current_case_id:
                    last = task.events.order_by('-sequence').values_list('sequence', flat=True).first() or 0
                    task.events.create(sequence=last + 1, case_id=task.current_case_id, is_result=True,
                                       step='用例结果', outcome=AutomationEvent.Outcome.STOPPED, actual='已手动停止任务')
                task.message = '已手动停止任务'
            elif data['requires_review']:
                task.status = AutomationTask.Status.INTERRUPTED
                task.message = data['message'] or '操作已暂停，请核对现场后重跑。'
            elif task.events.filter(is_result=True).count() == task.case_count:
                stopped = task.events.filter(is_result=True, outcome=AutomationEvent.Outcome.STOPPED).count()
                task.status = AutomationTask.Status.CANCELLED if stopped == task.case_count else AutomationTask.Status.COMPLETED
                task.message = f'已手动停止 {stopped} 条用例' if stopped else data['message']
            else:
                task.status = AutomationTask.Status.INTERRUPTED
                task.message = data['message']
            task.current_case_id = None
            task.stop_case_requested = False
            task.finished_at = now
            task.save(update_fields=['status', 'finished_at', 'message', 'current_case_id', 'stop_case_requested'])
        if operation != 'event' or (data.get('event') or {}).get('is_result'):
            runtime_cache.invalidate(task)
        return Response({'status': task.status, 'stop_case_id': task.current_case_id if task.stop_case_requested else None,
                         **extra}, headers={'Cache-Control': 'no-store'})

    @staticmethod
    def record_event(task, event):
        if event is None:
            raise ValidationError({'event': '缺少步骤数据。'})
        case_id = event['case_id']
        case = next((case for case in task.cases if case['id'] == case_id), None)
        if (event['is_result'] or case_id is not None) and not case:
            raise ValidationError({'case_id': '该用例不属于任务。'})
        if task.events.filter(sequence=event['sequence']).exists():
            return
        if index := event.get('exploration'):
            if (index > len(task.explorations) or case_id or task.current_case_id or event['is_result']
                    or event.get('rule_issues') or event['outcome'] in ('failed', 'stopped', 'blocked')):
                raise ValidationError({'exploration': '探索记录必须与正式用例和用例结果分开。'})
            module = task.explorations[index - 1]['module']
            ids = [c['id'] for c in task.cases if c['module'] == module]
            results = task.events.filter(is_result=True, case_id__in=ids)
            if not ids or results.count() != len(ids):
                raise TaskConflict('该模块用例还未全部结束。')
            if results.exclude(outcome='passed').exists() and event['step'] != '跳过探索':
                raise TaskConflict('该模块有未通过的用例，仅可跳过探索。')
        if case_id and task.current_case_id and case_id != task.current_case_id:
            raise TaskConflict('回传用例与当前执行用例不匹配。')
        if event['is_result'] and task.events.filter(case_id=case_id, is_result=True).exists():
            raise TaskConflict('该用例已回传执行结果。')
        if task.stop_case_requested and case_id:
            if not event['is_result']:
                return
            event.update(outcome=AutomationEvent.Outcome.STOPPED, actual='已手动停止当前用例', screenshot=b'', rule_issues=None)
        elif event['outcome'] == AutomationEvent.Outcome.STOPPED:
            raise TaskConflict('当前用例没有停止请求。')
        elif event['outcome'] == 'blocked' and not (case and (
                case.get('policy', {}).get('preparation') or case.get('yaml_format') == NATIVE_FORMAT)):
            raise ValidationError({'outcome': '阻塞必须关联开启自动准备的用例。'})
        elif event.get('rule_issues'):
            if not case or event['outcome'] not in ('error', 'failed', 'blocked', 'uncertain'):
                raise ValidationError({'rule_issues': '规则问题只能关联未通过的用例步骤。'})
            event['rule_issues'] = resolve_issues(case, event['rule_issues'])
        task.events.create(**event, has_screenshot=bool(event['screenshot']))
        if event['is_result'] and task.current_case_id:
            task.current_case_id = None
            task.stop_case_requested = False
            task.save(update_fields=['current_case_id', 'stop_case_requested'])
        return bool(event['screenshot'])
