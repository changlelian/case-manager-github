import hashlib
import json
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.decorators import action
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import APIView

from accounts.permissions import IsPasswordChangeDone

from . import runtime_cache, script_packages
from .automation_scope import BatchDeleteInput, CanRunAutomation, TaskConflict, accessible_projects, creator_scope
from .models import AutomationTask, ExecutionNode, ExecutionNodeAccess
from .runner_packages import package_path, package_source, package_version, platform_origin, stream_package


HEARTBEAT_INTERVAL = 30
ONLINE_WINDOW = timedelta(seconds=HEARTBEAT_INTERVAL * 3)
TICKET_LIFETIME = timedelta(minutes=10)
SESSION_IDLE_TIMEOUT = timedelta(hours=1)
DESKTOP_IDLE_TIMEOUT = timedelta(days=90)
ENROLLMENT_TIMEOUT = timedelta(minutes=30)
UNFINISHED = (AutomationTask.Status.QUEUED, AutomationTask.Status.RUNNING, AutomationTask.Status.CANCELLING)


def accessible_node_filter(user):
    if user.is_superuser or user.role == 'admin':
        return Q()
    projects = accessible_projects(user)
    return (
        creator_scope(user)
        & (~Q(platform=ExecutionNode.Platform.ANDROID) | Q(android_project__in=projects))
        & (Q(windows_launch__isnull=True) | Q(windows_project__in=projects))
    )


def hash_credential(credential):
    return hashlib.sha256(credential).hexdigest()


def issue_credential(prefix='node_'):
    credential = prefix + secrets.token_urlsafe(32)
    return credential, hash_credential(credential.encode('ascii'))


def download_digest(user, node_id, host, origin, code):
    scope = ['runner-download', user.pk, str(user.jwt_version), str(node_id), host, origin, code]
    return hash_credential(json.dumps(scope, separators=(',', ':')).encode())


class RunnerDownloadAuthentication(BaseAuthentication):
    """A browser form can stream an attachment without exposing a login token in the URL."""
    def authenticate(self, request):
        if request.method != 'POST':
            return None
        code = request.data.get('download_code') if hasattr(request.data, 'get') else None
        if not code:
            return None
        invalid = AuthenticationFailed('下载授权已失效，请重新点击下载。')
        match = re.fullmatch(r'([1-9]\d{0,17})\.[A-Za-z0-9_-]{43}', str(code))
        node_id = request.parser_context['kwargs']['pk']
        host = request.data.get('host')
        if not match or not re.fullmatch(r'[1-9]\d{0,17}', str(node_id)) or host not in ('windows', 'linux'):
            raise invalid
        user = get_user_model().objects.filter(pk=match[1], is_active=True).first()
        if not user:
            raise invalid
        digest = download_digest(user, node_id, host, platform_origin(request), code)
        count, _ = ExecutionNodeAccess.objects.filter(
            node_id=node_id, token_hash=digest, expires_at__gt=timezone.now()
        ).delete()
        if count != 1:
            raise invalid
        return user, None


class WindowsLaunchSerializer(serializers.Serializer):
    path = serializers.CharField(max_length=512)
    arguments = serializers.ListField(child=serializers.CharField(max_length=512), max_length=32, default=list)
    wait_seconds = serializers.IntegerField(min_value=0, max_value=300, default=15)
    close_after = serializers.BooleanField(default=False)

    def validate_path(self, value):
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        value = value.replace('/', '\\')
        parts = value[3:].split('\\')
        if (not re.fullmatch(r'[a-zA-Z]:\\[^<>:"|?*\x00-\x1f]+\.exe', value, re.I)
                or any(not part or part.endswith((' ', '.')) for part in parts)):
            raise serializers.ValidationError('请输入测试主机上的完整 EXE 路径，启动参数请单独填写。')
        return value

    def validate_arguments(self, values):
        if any('\r' in arg or '\n' in arg for arg in values):
            raise serializers.ValidationError('启动参数请每行填写一个。')
        return values

    def validate(self, attrs):
        # DRF skips nested defaults on PATCH, even for a first-time launch configuration.
        if self.root.partial:
            previous = self.root.instance.windows_launch or {}
            return WindowsLaunchSerializer().run_validation({**previous, **attrs})
        return attrs


class ExecutionNodeSerializer(serializers.ModelSerializer):
    windows_launch = WindowsLaunchSerializer(required=False, allow_null=True)
    android_serial = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$', allow_null=True, required=False,
                                            error_messages={'invalid': '请填写有效的 ADB 序列号。'})
    android_package = serializers.RegexField(r'^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$',
                                             max_length=255, allow_blank=True, required=False,
                                             error_messages={'invalid': '请填写应用包名，例如 com.example.app。'})
    environments = serializers.ListField(child=serializers.ChoiceField(choices=ExecutionNode.Environment.choices),
                                         allow_empty=False)
    creator_name = serializers.CharField(source='created_by.username', read_only=True, default='')
    script_target = serializers.SerializerMethodField()

    def get_script_target(self, node):
        return script_packages.target(node)

    status = serializers.SerializerMethodField()
    has_unfinished_tasks = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = ExecutionNode
        fields = [
            'id', 'name', 'creator_name', 'location', 'platform', 'environments', 'description', 'is_enabled',
            'windows_project', 'windows_launch', 'script_enabled', 'script_target', 'script_commit', 'script_error',
            'android_project', 'android_serial', 'android_package',
            'status', 'has_unfinished_tasks', 'hostname', 'agent_version', 'last_seen_at', 'created_at', 'updated_at',
        ]
        read_only_fields = ['script_commit', 'script_error', 'id', 'hostname', 'agent_version', 'last_seen_at', 'created_at', 'updated_at']

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            projects = accessible_projects(request.user)
            for key in ('windows_project', 'android_project'):
                fields[key].queryset = projects
        return fields

    def get_status(self, node) -> str:
        if not node.is_enabled:
            return 'disabled'
        if node.last_seen_at is None:
            return 'pending'
        return 'online' if timezone.now() - node.last_seen_at <= ONLINE_WINDOW else 'offline'

    def validate_environments(self, environments):
        return list(dict.fromkeys(environments))

    def validate(self, attrs):
        node = self.instance
        platform = attrs.get('platform', node.platform if node else None)
        if platform == ExecutionNode.Platform.WINDOWS and attrs.get('windows_launch', getattr(node, 'windows_launch', None)):
            if not attrs.get('windows_project', getattr(node, 'windows_project', None)):
                raise serializers.ValidationError({'windows_project': '请为自动启动的软件选择所属项目。'})
        else:
            if attrs.get('script_enabled'):
                raise serializers.ValidationError({'script_enabled': '请先配置 Windows 项目及软件路径。'})
            attrs.update(windows_project=None, windows_launch=None, script_enabled=False)
        if node and attrs.get('script_enabled', node.script_enabled) != node.script_enabled:
            if AutomationTask.objects.filter(node=node, status__in=UNFINISHED).exists():
                raise serializers.ValidationError('节点有未结束的任务，请空闲后修改脚本配置。')
            attrs.update(script_commit='', script_error='')
        if platform == ExecutionNode.Platform.ANDROID:
            for field, label in [('android_project', '所属项目'),
                                 ('android_package', '应用包名')]:
                if not attrs.get(field, getattr(node, field, None)):
                    raise serializers.ValidationError({field: f'请配置{label}。'})
            serial = attrs.get('android_serial', node.android_serial if node else None)
            if serial and ExecutionNode.objects.filter(android_serial=serial).exclude(pk=node.pk if node else None).exists():
                raise serializers.ValidationError({'android_serial': '该 Android 实例已绑定其他节点。'})
        else:
            attrs.update(android_project=None, android_serial=None, android_package='')
        if node and any(key in attrs and attrs[key] != getattr(node, key)
                        for key in ('platform', 'android_project', 'android_serial', 'android_package',
                                    'windows_project', 'windows_launch')):
            if AutomationTask.objects.filter(node=node, status__in=UNFINISHED).exists():
                raise serializers.ValidationError('节点还有未结束的任务，请先完成或取消任务。')
            attrs.update(last_seen_at=None, agent_version='', script_commit='', script_error='')
        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        if validated_data.get('is_enabled', instance.is_enabled) != instance.is_enabled:
            validated_data['last_seen_at'] = None
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if validated_data:
            instance.save(update_fields=[*validated_data, 'updated_at'])
        if not instance.is_enabled:
            instance.command_access.all().delete()
        return instance


class ExecutionNodeViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    queryset = ExecutionNode.objects.annotate(has_unfinished_tasks=Exists(
        AutomationTask.objects.filter(node_id=OuterRef('pk'), status__in=UNFINISHED)
    ))
    serializer_class = ExecutionNodeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, CanRunAutomation]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']
    pagination_class = None

    def list(self, request, *args, **kwargs):
        nodes = runtime_cache.refresh_nodes(self.filter_queryset(self.get_queryset().select_related('created_by')))
        return Response(self.get_serializer(nodes, many=True).data)

    def get_queryset(self):
        return super().get_queryset().filter(accessible_node_filter(self.request.user))

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        credential, credential_hash = issue_credential()
        serializer.save(credential_hash=credential_hash, created_by=request.user)
        return Response({**serializer.data, 'credential': credential}, status=status.HTTP_201_CREATED,
                        headers={'Cache-Control': 'no-store'})

    @action(detail=False, methods=['post'], url_path='batch-delete')
    @transaction.atomic
    def batch_delete(self, request):
        serializer = BatchDeleteInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data['ids']
        nodes = self.get_queryset().filter(pk__in=ids)
        locked = list(nodes.select_for_update().order_by('pk').values_list('pk', flat=True))
        if len(locked) != len(ids):
            raise NotFound('执行节点不存在或无权访问，请刷新列表。')
        if AutomationTask.objects.filter(node_id__in=ids, status__in=UNFINISHED).exists():
            raise TaskConflict('所选节点还有未结束的任务，请先完成或取消任务。')
        nodes.delete()
        return Response({'deleted': len(ids)})

    @action(detail=True, methods=['get'], url_path='runner-versions')
    def runner_versions(self, request, pk=None):
        node = self.get_object()
        hosts = ('windows', 'linux') if node.platform == 'android' else (node.platform,)
        return Response({host: package_version(package_path(host)) for host in hosts},
                        headers={'Cache-Control': 'no-store'})

    @action(detail=True, methods=['post'], url_path='prepare-download')
    def prepare_download(self, request, pk=None):
        node = self.get_object()
        host = request.data.get('host')
        source = package_source(node, host)
        version = package_version(source)
        code = f'{request.user.pk}.{secrets.token_urlsafe(32)}'
        digest = download_digest(request.user, node.pk, host, platform_origin(request), code)
        now = timezone.now()
        ExecutionNodeAccess.objects.filter(expires_at__lte=now).delete()
        node.command_access.create(token_hash=digest, expires_at=now + timedelta(minutes=1))
        return Response({'download_code': code, 'version': version}, headers={'Cache-Control': 'private, no-store'})

    @action(detail=True, methods=['post'], url_path='download',
            authentication_classes=[*api_settings.DEFAULT_AUTHENTICATION_CLASSES, RunnerDownloadAuthentication])
    def download(self, request, pk=None):
        node = self.get_object()
        host = request.data.get('host')
        source = package_source(node, host)
        origin = platform_origin(request)
        now = timezone.now()
        ExecutionNodeAccess.objects.filter(expires_at__lte=now).delete()
        ticket, digest = issue_credential('init_')
        node.command_access.create(token_hash=digest, expires_at=now + ENROLLMENT_TIMEOUT)
        return stream_package(source, node, origin, host, ticket)

    @action(detail=True, methods=['post'], url_path='start-ticket')
    @transaction.atomic
    def start_ticket(self, request, pk=None):
        node = self.get_object()
        if not node.is_enabled:
            raise serializers.ValidationError('请先启用执行节点。')
        now = timezone.now()
        ExecutionNodeAccess.objects.filter(expires_at__lte=now).delete()
        ticket, digest = issue_credential('join_')
        node.command_access.create(token_hash=digest, expires_at=now + TICKET_LIFETIME)
        result = {'ticket': ticket, 'expires_in': int(TICKET_LIFETIME.total_seconds())}
        # Only local commands need a path hint for the runner on this host.
        if (node.windows_launch or node.android_target) and request.META.get('REMOTE_ADDR') in ('127.0.0.1', '::1'):
            runner = settings.BASE_DIR.parent / 'automation_runner'
            if (runner / 'run.mjs').is_file() and (runner / 'package.json').is_file():
                result['runner_dir'] = str(runner)
        return Response(result, headers={'Cache-Control': 'no-store'})

    @action(detail=True, methods=['post'], url_path='rotate-credential')
    @transaction.atomic
    def rotate_credential(self, request, pk=None):
        node = self.get_object()
        credential, node.credential_hash = issue_credential()
        node.last_seen_at = None
        node.save(update_fields=['credential_hash', 'last_seen_at', 'updated_at'])
        node.command_access.all().delete()
        return Response({**self.get_serializer(node).data, 'credential': credential},
                        headers={'Cache-Control': 'no-store'})


class ExecutionNodePrincipal:
    is_authenticated = True

    def __init__(self, access_id=None):
        self.access_id = access_id


def bearer_token(request):
    parts = get_authorization_header(request).split()
    if len(parts) == 2 and parts[0].lower() == b'bearer' and len(parts[1]) == 48:
        return parts[1]
    return b''


class ExecutionNodeConnectView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ticket = bearer_token(request)
        now = timezone.now()
        desktop = ticket.startswith(b'init_')
        session, digest = issue_credential('desk_' if desktop else 'exec_')
        timeout = DESKTOP_IDLE_TIMEOUT if desktop else SESSION_IDLE_TIMEOUT
        # One conditional update consumes the ticket. Concurrent attempts cannot both succeed.
        if not ticket.startswith((b'join_', b'init_')) or not ExecutionNodeAccess.objects.filter(
            token_hash=hash_credential(ticket), expires_at__gt=now, node__is_enabled=True,
        ).update(token_hash=digest, expires_at=now + timeout):
            return Response({'detail': '接入码无效、已使用或已过期，请重新复制启动命令。'},
                            status=status.HTTP_401_UNAUTHORIZED)
        return HttpResponse(session, content_type='text/plain', headers={'Cache-Control': 'no-store'})


class ExecutionNodeAuthentication(BaseAuthentication):
    def authenticate(self, request):
        token = bearer_token(request)
        if token.startswith((b'exec_', b'desk_')):
            access = ExecutionNodeAccess.objects.select_related('node').filter(
                token_hash=hash_credential(token), expires_at__gt=timezone.now(), node__is_enabled=True,
            ).first()
            if not access:
                raise AuthenticationFailed('执行器接入已失效，请重新复制启动命令。')
            return ExecutionNodePrincipal(access.pk), access.node
        if not token.startswith(b'node_'):
            raise AuthenticationFailed('需要执行节点凭证。')
        node = ExecutionNode.objects.filter(credential_hash=hash_credential(token), is_enabled=True).first()
        if node is None:
            raise AuthenticationFailed('执行节点凭证无效或节点已停用。')
        return ExecutionNodePrincipal(), node

    def authenticate_header(self, request):
        return 'Bearer'


class HeartbeatSerializer(serializers.Serializer):
    script_error = serializers.CharField(max_length=240, allow_blank=True, default='')
    script_commit = serializers.RegexField(r'^[a-f0-9]{40}$', allow_blank=True, default='')
    hostname = serializers.CharField(max_length=128, required=False, allow_blank=True)
    agent_version = serializers.CharField(max_length=50, required=False, allow_blank=True)


class DeviceBindingInput(serializers.Serializer):
    serial = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._:-]*$', max_length=128)


class ScriptDownloadView(APIView):
    authentication_classes = [ExecutionNodeAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, commit):
        from django.http import FileResponse
        node = request.auth
        if not bearer_token(request).startswith(b'desk_') or not node.script_enabled:
            raise NotFound()
        target = script_packages.target(node)
        if not target or target.get('commit') != commit or 'error' in target:
            raise NotFound()
        path = script_packages.bundle_path(node.windows_project_id, commit)
        return FileResponse(path.open('rb'), content_type='application/zip',
                            headers={'Cache-Control': 'private, no-store'})


class DesktopSettingsView(APIView):
    authentication_classes = [ExecutionNodeAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        node = request.auth
        if not bearer_token(request).startswith(b'desk_'):
            raise AuthenticationFailed('请使用桌面执行器接入。')
        return Response({'id': node.pk, 'name': node.name, 'platform': node.platform,
                         'project': node.windows_project_id or node.android_project_id,
                         'script': script_packages.target(node),
                         'windows_launch': node.windows_launch, 'android_target': node.android_target},
                        headers={'Cache-Control': 'no-store'})

    def post(self, request):
        node = request.auth
        if not bearer_token(request).startswith(b'desk_') or not node.android_target:
            raise AuthenticationFailed('请使用 Android 桌面执行器接入。')
        serializer = DeviceBindingInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        serial = serializer.validated_data['serial']
        try:
            with transaction.atomic():
                changed = ExecutionNode.objects.filter(
                    pk=node.pk, platform='android', android_serial__isnull=True, is_enabled=True,
                    updated_at=node.updated_at, command_access__pk=request.user.access_id,
                ).update(android_serial=serial, updated_at=timezone.now())
        except IntegrityError:
            raise TaskConflict('该设备已绑定其他节点，请在平台检查序列号。')
        if not changed:
            raise TaskConflict('节点已变化，请重新连接。')
        return Response({'serial': serial})


class ExecutionNodeHeartbeatView(APIView):
    authentication_classes = [ExecutionNodeAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        node = request.auth
        if not node.android_target or not node.android_project_id:
            raise serializers.ValidationError('请先将节点配置为 Android 并绑定项目。')
        return Response(node.android_target, headers={'Cache-Control': 'no-store'})

    def post(self, request):
        serializer = HeartbeatSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        node = request.auth
        android = serializer.validated_data.get('agent_version', '').endswith('/midscene-android')
        if node.windows_launch != request.data.get('windows_launch') or (node.windows_launch and (
            not node.windows_project_id or request.data.get('project') != node.windows_project_id
            or not serializer.validated_data.get('agent_version', '').endswith('/midscene-desktop')
        )):
            raise serializers.ValidationError('Windows 软件启动配置已变更，请重新下载配置并启动桌面执行器。')
        if android != bool(node.android_target) or (android and (
            not node.android_project_id or request.data.get('target') != node.android_target
        )):
            raise serializers.ValidationError('执行器与节点配置不一致，请刷新 Android 配置。')
        last_seen_at = timezone.now()
        cached = runtime_cache.heartbeat(node, last_seen_at)
        if (cached and node.last_seen_at and last_seen_at - node.last_seen_at < timedelta(seconds=60)
                and all(getattr(node, k) == v for k, v in serializer.validated_data.items())):
            return Response({'id': node.pk, 'last_seen_at': last_seen_at, 'interval_seconds': HEARTBEAT_INTERVAL})
        updated = ExecutionNode.objects.filter(pk=node.pk, is_enabled=True, credential_hash=node.credential_hash).update(
            last_seen_at=last_seen_at, **serializer.validated_data,
        )
        if not updated:
            raise AuthenticationFailed('执行节点凭证无效或节点已停用。')
        if request.user.access_id:
            timeout = DESKTOP_IDLE_TIMEOUT if bearer_token(request).startswith(b'desk_') else SESSION_IDLE_TIMEOUT
            node.command_access.filter(pk=request.user.access_id).update(expires_at=last_seen_at + timeout)
        return Response({'id': node.pk, 'last_seen_at': last_seen_at, 'interval_seconds': HEARTBEAT_INTERVAL})
