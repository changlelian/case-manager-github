"""Publish trusted, committed Windows test projects. Workers never install packages."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, PrivateFormat, NoEncryption
from django.conf import settings

from .script_assets import active_releases, git, source

STORE = Path(settings.BASE_DIR).parent / '.runtime' / 'script-packages'
KEY = STORE / 'signing.key'


def public_key():
    if not KEY.exists():
        return ''
    key = Ed25519PrivateKey.from_private_bytes(KEY.read_bytes())
    return base64.b64encode(key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).decode()


def bundle_path(project, commit):
    return STORE / str(project) / (commit + '.zip')


def manifest(project, commit):
    path = bundle_path(project, commit)
    try:
        info = json.loads(path.with_suffix('.json').read_text('utf8'))
        if info['size'] == path.stat().st_size:
            return info
    except (OSError, ValueError, KeyError):
        pass
    return None


def target(node):
    if not node.script_enabled or not node.windows_project_id:
        return None
    # Preserve the oldest queued snapshot until it is claimed, including on a restart.
    from .models import AutomationTask
    queued = AutomationTask.objects.filter(node=node, status='queued').order_by('pk').values_list('cases', flat=True).first()
    script = next((c['script'] for c in queued or [] if c.get('script')), None)
    release = active_releases(node.windows_project)
    if script:
        release = release.filter(pk=script.get('release'), commit=script['commit'])
    release = release.only('commit', 'repository').last()
    if not release:
        return {'error': '请先在自动化资产同步 Git 提交'}
    info = manifest(node.windows_project_id, release.commit)
    return {'repository': release.repository, 'commit': release.commit,
            **(info or {'error': '此提交尚未发布 Windows 脚本包'})}


def verify_registry(checkout):
    # Load the Windows node registry only. Never invoke a case during publication.
    env = {k: v for k, v in os.environ.items()
           if k.upper() in ('SYSTEMROOT', 'TEMP', 'TMP', 'PATH', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA')}
    try:
        result = subprocess.run(
            [shutil.which('node.exe') or 'node.exe', 'node_modules/@midscene/test/bin/midscene-test',
             'nodes', '--project', 'windows-desktop'],
            cwd=checkout, env=env, capture_output=True, text=True, encoding='utf8', errors='replace', timeout=90)
    except subprocess.TimeoutExpired as exc:
        raise ValueError('脚本包节点加载超时，未发布。') from exc
    if result.returncode or 'Registered Nodes (' not in result.stdout or 'Registered Nodes (0)' in result.stdout:
        detail = (result.stderr or result.stdout).strip()[:800]
        raise ValueError(f'脚本包节点加载失败，未发布。{detail}')


def publish(project, offline=False, dependencies=None, rebuild=False):
    release = active_releases(project).last()
    root = source(project)
    if not release or not root or git(root, 'rev-parse', 'HEAD').decode().strip() != release.commit:
        raise ValueError('请先在自动化资产中同步当前 Git 提交。')
    if os.name != 'nt':
        raise ValueError('请在 Windows x64 发布脚本包。')
    return build_package(project, root, release, offline, dependencies, rebuild)


def build_package(project, root, release, offline=False, dependencies=None, rebuild=False):
    dest = bundle_path(project.pk, release.commit)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not KEY.exists():
        with KEY.open('xb') as f:
            f.write(Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))
    key = Ed25519PrivateKey.from_private_bytes(KEY.read_bytes())
    if not rebuild and manifest(project.pk, release.commit):
        return dest
    with tempfile.TemporaryDirectory(dir=STORE) as tmp:
        stage = Path(tmp)
        checkout = stage / 'automation'
        archive = stage / 'source.zip'
        required = ('cases', 'midscene.config.ts', 'package.json', 'pnpm-lock.yaml')
        optional = ('runtime', 'nodes', 'v501-screen', 'tsconfig.json', 'testcase-catalog',
                    'robot-memory/fanuc-continuous-points.json', 'tools/memory-monitor/python.mjs')
        present = set(git(root, 'ls-tree', '--name-only', release.commit,
                          *['automation/' + name for name in optional]).decode().splitlines())
        paths = ['automation/' + name for name in required] + sorted(present)
        archive.write_bytes(git(root, 'archive', '--format=zip', release.commit, *paths))
        with ZipFile(archive) as repo:
            for entry in repo.infolist():
                if not entry.is_dir() and (entry.external_attr >> 16) & 0o170000 in (0, 0o100000):
                    if Path(entry.filename).suffix in ('.ts', '.mts', '.mjs', '.cjs', '.py', '.json',
                                                        '.yaml', '.yml', '.txt', '.ps1', '.sh'):
                        repo.extract(entry, stage)
        cmd = [shutil.which('pnpm.cmd') or 'pnpm.cmd', 'install', '--frozen-lockfile', '--ignore-scripts',
               '--node-linker=hoisted', '--config.package-import-method=copy']
        if dependencies:
            cache = Path(dependencies).resolve()
            for name in ('package.json', 'pnpm-lock.yaml'):
                if (cache / name).read_bytes().replace(b'\r\n', b'\n') != (checkout / name).read_bytes().replace(b'\r\n', b'\n'):
                    raise ValueError('离线依赖与当前提交的锁文件不一致。')
            shutil.copytree(cache / 'node_modules', checkout / 'node_modules',
                            ignore=shutil.ignore_patterns('.pnpm', '.bin', '.modules.yaml'))
        else:
            subprocess.run(cmd + (['--offline'] if offline else ['--store-dir=.store']), cwd=checkout,
                           check=True, timeout=480)
        if not (checkout / 'node_modules/@midscene/test/bin/midscene-test').is_file():
            raise ValueError('缺少脚本运行依赖。')
        package = stage / 'package.zip'
        with ZipFile(package, 'w', ZIP_DEFLATED, compresslevel=2) as out:
            for path in sorted(checkout.rglob('*')):
                rel = path.relative_to(stage)
                if path.is_symlink() or not path.is_file() or any(
                        part.startswith('.') for part in rel.parts[:3]):
                    continue
                out.write(path, rel.as_posix())
        with ZipFile(package) as packed:
            packed.extractall(stage / 'verified')
        verify_registry(stage / 'verified' / 'automation')
        with package.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest()
        size = package.stat().st_size
        signature = key.sign(f'{project.pk}:{release.commit}:{size}:{digest}'.encode())
        info = dict(size=size, sha256=digest, signature=base64.b64encode(signature).decode())
        package.replace(dest)
        meta = stage / 'manifest.json'
        meta.write_text(json.dumps(info), 'utf8')
        meta.replace(dest.with_suffix('.json'))
    return dest
