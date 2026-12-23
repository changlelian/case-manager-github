"""Read a server-approved Git tree. Never run checkout code in the web process."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

import yaml
from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .automation_scope import AutomationScopeInput, automation_cases
from .models import GitRepository, ScriptBinding, ScriptRelease, ScriptSource


def local_repositories(project):
    path = Path(settings.BASE_DIR).parent / '.runtime/scripts.json'
    value = json.loads(path.read_text(encoding='utf-8-sig')).get(str(project.pk)) if path.exists() else None
    if isinstance(value, str):
        value = {'default': value}
    result = {k: v for k, v in value.items() if isinstance(v, str) and v and 0 < len(k) <= 100} if isinstance(value, dict) else {}
    folder = path.parent / 'script-repos' / str(project.pk)
    if folder.is_dir():
        for repo in sorted(folder.iterdir()):
            if (repo / '.git').exists() and len(repo.name) <= 94 and repo.resolve().parent == folder.resolve():
                result.setdefault('local:' + repo.name, str(repo))
    return {key: value for key, value in result.items() if not key.startswith('git:')}


def repositories(project):
    hidden = ScriptSource.objects.filter(project=project).values_list('hidden_local', flat=True).first() or []
    result = {key: value for key, value in local_repositories(project).items() if key not in hidden}
    path = Path(settings.BASE_DIR).parent / '.runtime/scripts.json'
    for repo in GitRepository.objects.filter(project=project).exclude(revision=''):
        result[repo.alias] = str(path.parent / 'git-cache' / str(repo.pk) / repo.revision)
    return result


def selected_alias(project):
    alias = ScriptSource.objects.filter(project=project).values_list('alias', flat=True).first()
    # An explicitly cleared selection must not implicitly activate a local workspace.
    return 'default' if alias is None else alias


def source(project):
    return repositories(project).get(selected_alias(project))


def source_key(project, alias=None):
    # A branch or local path change under the same alias is a different source.
    alias = selected_alias(project) if alias is None else alias
    if not alias:
        return ''
    if alias.startswith('git:'):
        repo = GitRepository.objects.filter(project=project, pk=alias[4:]).first() if alias[4:].isdigit() else None
        if not repo or not repo.revision:
            return ''
        identity = [alias, repo.url, repo.branch]
    else:
        path = repositories(project).get(alias)
        if not path:
            return ''
        identity = [alias, str(Path(path).resolve())]
    return sha256(json.dumps(identity).encode()).hexdigest()


def active_releases(project):
    key = source_key(project)
    if not key:
        return ScriptRelease.objects.none()
    return ScriptRelease.objects.filter(project=project, source_key=key)


def scripts_available(project, cases):
    scripts = [c['script'] for c in cases if c.get('script')]
    if not scripts:
        return True
    releases = dict(active_releases(project).filter(
        pk__in={s.get('release') for s in scripts}).values_list('pk', 'commit'))
    return all(s.get('release') in releases and releases[s['release']] == s['commit'] for s in scripts)


def repository_info(alias, root):
    from urllib.parse import urlsplit
    info = dict(alias=alias, name=Path(root).name, available=False, url='', branch='', commit='')
    try:
        head = git(root, 'rev-parse', 'HEAD').decode().strip()
        branch = git(root, 'rev-parse', '--abbrev-ref', 'HEAD').decode().strip()
        git(root, 'cat-file', '-e', 'HEAD:automation/cases')
        info.update(available=True, commit=head, branch=branch)
        remote = git(root, 'remote', 'get-url', 'origin').decode().strip()
        url = urlsplit(remote)
        if url.scheme in ('http', 'https', 'ssh') and url.hostname:
            info['url'] = f'{url.scheme}://{url.hostname}' + (f':{url.port}' if url.port else '') + url.path
        elif re.fullmatch(r'git@[\w.-]+:[\w./-]+', remote):
            info['url'] = remote
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return info


def git(root, *args):
    return subprocess.run(['git', '-C', root, *args], check=True, timeout=30, capture_output=True).stdout


def read_catalog(data):
    rows = []
    with ZipFile(BytesIO(data)) as archive:
        for name in sorted(archive.namelist()):
            if not name.endswith(('.yaml', '.yml')):
                continue
            doc = yaml.load(archive.read(name), Loader=getattr(yaml, 'CBaseLoader', yaml.BaseLoader)) or {}
            for item in doc.get('cases', []):
                tags = item.get('tags') or []
                keys = [t for t in tags if re.fullmatch(r'case-[A-Za-z0-9_-]{1,120}', t)]
                key = keys[0] if len(keys) == 1 else ''
                rows.append(dict(key=key, name=item['name'], file=name[11:], module=name.split('/')[2],
                                 tags=tags, steps=[next(iter(step)) for step in item.get('steps', [])],
                                 reason='缺少唯一标签' if not key else '草稿' if 'draft' in tags else ''))
    counts = Counter(r['key'] for r in rows)
    for row in rows:
        if not row['reason'] and counts[row['key']] > 1:
            row['reason'] = '标签重复'
    if not rows:
        raise ValueError('empty catalog')
    return rows


def sync(project):
    root = source(project)
    if not root:
        raise ValidationError('请先在服务器 .runtime/scripts.json 登记项目仓库。')
    try:
        commit = git(root, 'rev-parse', 'HEAD').decode().strip()
        current = active_releases(project).last()
        if current and current.commit == commit:
            return current
        rows = read_catalog(git(root, 'archive', '--format=zip', commit, 'automation/cases'))
    except (OSError, subprocess.SubprocessError, yaml.YAMLError, ValueError, KeyError, TypeError, AttributeError):
        raise ValidationError('读取 Git 提交或解析用例失败，请检查仓库、访问权限和 YAML 格式。')
    return ScriptRelease.objects.create(project=project, source_key=source_key(project), repository=Path(root).name, commit=commit, catalog=rows)


def fingerprint(case):
    fields = ('module', 'test_item', 'title', 'preconditions', 'steps', 'test_data', 'expected')
    values = [getattr(case, f).replace('\r\n', '\n') for f in fields]
    return sha256(json.dumps(values).encode()).hexdigest()


def routes(project, version):
    release = active_releases(project).last()
    if not release:
        return {}
    keys = {r['key']: r for r in release.catalog if not r['reason']}
    bindings = ScriptBinding.objects.filter(version=version, release=release)
    return {b.fingerprint: dict(key=b.key, file=keys[b.key]['file'], name=keys[b.key]['name'],
                                commit=release.commit, release=release.pk)
            for b in bindings if b.key in keys}


def assets(request):
    data = request.data if request.method == 'POST' else request.query_params
    scope = AutomationScopeInput(data=data, context={'request': request})
    scope.is_valid(raise_exception=True)
    project, version = scope.validated_data['project'], scope.validated_data['version']
    user = request.user
    manage = user.is_superuser or user.role in ('admin', 'manager')
    admin = user.is_superuser or user.role == 'admin'
    if request.method == 'POST':
        if not manage:
            raise PermissionDenied()
        with transaction.atomic():
            type(project).objects.select_for_update().get(pk=project.pk)
            if data.get('operation') in ('repositories', 'configure'):
                if not admin:
                    raise PermissionDenied()
                choices = repositories(project)
                if data['operation'] == 'repositories':
                    return Response(dict(selected=selected_alias(project),
                                         repositories=[repository_info(k, v) for k, v in choices.items()]))
                alias = data.get('alias')
                if not isinstance(alias, str) or alias not in choices:
                    raise ValidationError('请选择服务器已登记的项目仓库。')
                if alias.startswith('git:'):
                    raise ValidationError('请在 Git 仓库管理中启用远程仓库。')
                info = repository_info(alias, choices[alias])
                if not info['available'] or data.get('commit') != info['commit']:
                    raise ValidationError('仓库不可用或提交已变化，请重新打开配置。')
                ScriptSource.objects.update_or_create(project=project, defaults={'alias': alias})
            elif data.get('operation') == 'sync':
                if selected_alias(project).startswith('git:'):
                    raise ValidationError('请在系统设置的 Git 仓库管理中拉取并发布。')
                sync(project)
            else:
                bind(project, version, data, user)
        return Response({'ok': True})
    releases = ScriptRelease.objects.filter(project=project).order_by('-pk')
    release = active_releases(project).last()
    cases = [dict(id=c.pk, title=c.title, module=c.module, item=c.test_item, fingerprint=fingerprint(c),
                  preconditions=c.preconditions, steps=c.steps, test_data=c.test_data, expected=c.expected)
             for c in automation_cases(project, version).order_by('pk')]
    bindings = list(ScriptBinding.objects.filter(release=release, version=version).values(
        'key', 'fingerprint', 'title', 'reviewer', 'confirmed_at')) if release else []
    root = source(project)
    alias = selected_alias(project)
    remote_repo = GitRepository.objects.filter(project=project, pk=alias[4:]).first() if re.fullmatch(r'git:[0-9]+',alias) else None
    return Response(dict(remote=bool(remote_repo), manage=manage, configure=admin, configured=bool(root),
                         source_name=remote_repo.name if remote_repo else (Path(root).name if root else ''), cases=cases, bindings=bindings,
                         history=list(releases.values('id', 'commit', 'created_at', 'repository')[:20]),
                         release=dict(id=release.pk, commit=release.commit, created_at=release.created_at,
                                      repository=release.repository) if release else None,
                         rows=release.catalog if release else []))


def bind(project, version, data, user):
    release = active_releases(project).last()
    key = data.get('key')
    if not release or release.pk != data.get('release') or not any(
            row['key'] == key and not row['reason'] for row in release.catalog):
        raise ValidationError('脚本不可用或版本已更新，请刷新。')
    existing = ScriptBinding.objects.filter(release=release, version=version)
    previous = existing.filter(key=key).first()
    if (previous.fingerprint if previous else None) != data.get('previous'):
        raise ValidationError('关联已变更，请刷新。')
    if data.get('operation') == 'unbind' and previous:
        previous.delete()
        return
    if data.get('operation') != 'bind' or not isinstance(data.get('case'), int):
        raise ValidationError('请选择用例。')
    cases = automation_cases(project, version)
    case = cases.filter(pk=data['case']).first()
    if not case or fingerprint(case) != data.get('fingerprint'):
        raise ValidationError('用例已变更，请刷新。')
    digest = fingerprint(case)
    if sum(fingerprint(c) == digest for c in cases.filter(title=case.title)) != 1:
        raise ValidationError('存在内容完全相同的用例，请先消除重复。')
    if existing.exclude(key=key).filter(fingerprint=digest).exists():
        raise ValidationError('用例已经关联其他脚本，请先解除原关联。')
    ScriptBinding.objects.update_or_create(release=release, version=version, key=key,
        defaults=dict(title=case.title, fingerprint=digest, reviewer=user.get_username()))
