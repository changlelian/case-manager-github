"""Stream a per-node enrollment record after the immutable, pre-built desktop bundle."""
import hashlib
import json
import os
import re
import struct
import tarfile
import zipfile
import zlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.http import StreamingHttpResponse
from django.http.request import validate_host
from rest_framework.exceptions import APIException, ValidationError


class PackageUnavailable(APIException):
    status_code = 503
    default_detail = '服务器未安装该系统的执行器安装包，请联系管理员。'


def platform_origin(request):
    # The Vite development proxy changes Host but preserves the page's Origin.
    public = os.environ.get('AUTOMATION_PUBLIC_URL', '').rstrip('/')
    origin = public or request.headers.get('Origin') or request.build_absolute_uri('/').rstrip('/')
    try:
        url = urlsplit(origin)
        port = url.port
    except ValueError as error:
        raise ValidationError('平台地址格式有误。') from error
    if (url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password
            or url.path or url.query or url.fragment
            or (not public and origin != settings.FRONTEND_URL.rstrip('/') and not validate_host(
                url.hostname, settings.ALLOWED_HOSTS))):
        raise ValidationError('请配置服务器 AUTOMATION_PUBLIC_URL 为测试主机可访问的平台地址。')
    host = f'[{url.hostname}]' if ':' in url.hostname else url.hostname
    suffix = '' if port in (None, 443 if url.scheme == 'https' else 80) else f':{port}'
    return f'{url.scheme}://{host}{suffix}'


def package_source(node, host):
    if host not in ('linux', 'windows') or (node.platform != 'android' and host != node.platform):
        raise ValidationError('请选择与当前节点匹配的操作系统。')
    if not node.is_enabled:
        raise ValidationError('节点已停用。')
    if node.platform == 'windows' and not (node.windows_project_id and node.windows_launch):
        raise ValidationError('请先在执行节点中选择项目并填写软件启动路径。')
    if node.platform == 'android' and not (node.android_project_id and node.android_package):
        raise ValidationError('请先设置 Android 项目和应用包名。')
    path = package_path(host)
    if not path.is_file():
        raise PackageUnavailable()
    size = path.stat().st_size
    if not size:
        raise PackageUnavailable()
    if size <= 1024 and path.read_bytes().startswith(b'version https://git-lfs.github.com/spec/v1'):
        raise PackageUnavailable('服务器只有 Git LFS 指针文件，请管理员在项目根目录执行 git lfs pull 下载执行器基础包。')
    return path


def package_path(host):
    root = getattr(settings, 'AUTOMATION_RUNNER_DIST', settings.BASE_DIR.parent / 'automation_runner' / 'dist')
    return Path(root) / f'{host}-x64.bin'


@lru_cache(maxsize=8)
def _embedded_version(path, identity):
    # Deployments may copy only the binary. Read the same package.json used
    # for heartbeats and invalidate the cache whenever the bundle is replaced.
    with zipfile.ZipFile(path) as archive:
        entry = archive.getinfo('runner/package.json')
        if entry.file_size > 64 * 1024:
            return None
        data = json.loads(archive.read(entry))
        version = data.get('version') if isinstance(data, dict) else None
        if isinstance(version, str) and re.fullmatch(r'\d+\.\d+\.\d+', version):
            return version
    return None


def package_version(path):
    try:
        stat = path.stat()
        return _embedded_version(path, (stat.st_ino, stat.st_mtime_ns, stat.st_size))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, zlib.error, RuntimeError):
        # Missing or legacy packages must not fall back to the node's heartbeat.
        return None


def stream_package(source, node, origin, host, ticket):
    from .script_packages import public_key
    launch = node.windows_launch
    target = [launch['path'], *launch['arguments']] if launch else []
    record = json.dumps({
        'origin': origin, 'id': node.pk, 'ticket': ticket, 'platform': node.platform,
        **({'scriptKey': public_key()} if node.platform == 'windows' and public_key() else {}),
        'targetHash': hashlib.sha256(json.dumps(target, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest(),
    }, separators=(',', ':')).encode()
    footer = record + struct.pack('<I', len(record)) + b'CMNODE01'
    size = source.stat().st_size + len(footer)
    header = padding = b''
    filename = f'case-runner-{node.pk}.exe'
    if host == 'linux':
        # tar preserves the executable bit which a browser download normally strips.
        filename = f'case-runner-{node.pk}.tar'
        entry = tarfile.TarInfo(f'case-runner-{node.pk}')
        entry.mode, entry.size = 0o755, size
        header = entry.tobuf()
        padding = bytes(-size % 512 + 1024)

    def chunks():
        if header:
            yield header
        with source.open('rb') as bundle:
            while block := bundle.read(1024 * 256):
                yield block
        yield footer
        if padding:
            yield padding

    return StreamingHttpResponse(chunks(), content_type='application/octet-stream', headers={
        'Content-Disposition': f'attachment; filename="{filename}"',
        'Content-Length': str(len(header) + size + len(padding)),
        'Cache-Control': 'private, no-store',
        'X-Content-Type-Options': 'nosniff',
    })
