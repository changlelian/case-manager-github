"""Administrator-only Git sources. Downloads and builds run in the sync worker."""

import base64
from hashlib import sha256
import ipaddress
import os
import re
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_assistant.services import encrypt_api_key, decrypt_api_key
from projects.models import Project
from .models import GitRepository, GitSync, ScriptSource
from .script_assets import active_releases, local_repositories, repositories, selected_alias, repository_info

ROOT = Path(settings.BASE_DIR).parent / ".runtime" / "git-cache"


class RepoInput(serializers.Serializer):
    name = serializers.CharField(max_length=90)
    url = serializers.CharField(max_length=500)
    branch = serializers.RegexField(
        r"^[a-zA-Z0-9_\u4e00-\u9fff][a-zA-Z0-9_./\u4e00-\u9fff-]*$", max_length=160
    )
    username = serializers.CharField(max_length=120, allow_blank=True, default="")
    token = serializers.CharField(max_length=2048, allow_blank=True, default="", trim_whitespace=False)
    auto = serializers.BooleanField(default=False)

    def validate(self, attrs):
        url = attrs["url"]
        try:
            u = urlsplit(url)
            if (
                u.scheme not in ("http", "https")
                or not u.hostname
                or not u.path.strip("/")
                or u.username is not None
                or u.query
                or u.fragment
                or u.port == 0
                or re.search(r"[\s\\\x00-\x1f]", url)
                or "%" in u.netloc
            ):
                raise ValueError
        except ValueError:
            raise ValidationError("请填写 HTTP(S) 仓库地址，账号和 Token 需单独填写。")
        branch = attrs["branch"]
        if ".." in branch or any(
            not p or p.startswith(".") or p.endswith((".", ".lock")) for p in branch.split("/")
        ):
            raise ValidationError("分支名称无效。")
        if ":" in attrs["username"] or re.search(r"[\r\n\0]", attrs["username"] + attrs["token"]):
            raise ValidationError("账号或 Token 格式错误。")
        return attrs


def remote(repo, *args, timeout=15):
    u = urlsplit(repo.url)
    try:
        addresses = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except OSError:
        raise ValueError("无法解析 Git 服务器地址。")
    for entry in addresses:
        addr = ipaddress.ip_address(entry[4][0])
        addr = getattr(addr, "ipv4_mapped", None) or addr
        if (
            addr.is_loopback
            or addr.is_link_local
            or addr.is_unspecified
            or addr.is_multicast
            or addr.is_reserved
        ):
            raise ValueError("请使用可达的内网或公网 Git 服务器地址。")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "USERPROFILE", "WINDIR", "HOME", "APPDATA", "LOCALAPPDATA")
    }
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_ALLOW_PROTOCOL="http:https",
        GCM_INTERACTIVE="Never",
    )
    if repo.secret:
        token = decrypt_api_key(repo.secret)
        header = base64.b64encode(f"{repo.username}:{token}".encode()).decode()
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.extraHeader",
            GIT_CONFIG_VALUE_0="Authorization: Basic " + header,
        )
    try:
        result = subprocess.run(
            ["git", "-c", "http.followRedirects=false", "-c", "credential.helper=", *args],
            env=env,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("Git 请求超时，请检查服务器网络。")
    except OSError:
        raise ValueError("无法启动 Git，请检查服务账号的 Git 安装及 PATH。")
    if result.returncode:
        if (
            b"could not read Username" in result.stderr
            or b"Authentication failed" in result.stderr
            or b"401" in result.stderr
        ):
            raise ValueError("仓库需要认证或凭据无效，请填写 Git 用户名和可读取此仓库的 Token。")
        if result.returncode == 2:
            raise ValueError("找不到指定分支，请先推送首个提交并确认分支名。")
        raise ValueError("访问仓库失败，请检查地址、分支、读取权限、证书和网络。")
    return result.stdout.decode("utf8").strip()


def probe(repo):
    ref = "refs/heads/" + repo.branch
    response = remote(repo, "ls-remote", "--exit-code", "--heads", repo.url, ref)
    sha, _, match = response.partition("\t")
    if match != ref or not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("未找到可用的 Git 提交。")
    return sha


def local_version(path):
    return sha256(path.encode()).hexdigest()


def serialize(project):
    selected = selected_alias(project)
    rows = []
    hidden = ScriptSource.objects.filter(project=project).values_list("hidden_local", flat=True).first() or []
    removed = []
    for alias, path in local_repositories(project).items():
        if alias in hidden:
            removed.append(dict(alias=alias, name=Path(path).name, updated=local_version(path)))
        else:
            rows.append(dict(repository_info(alias, path), active=selected == alias,
                             managed=False, updated=local_version(path)))
    for repo in GitRepository.objects.filter(project=project).order_by("name"):
        rows.append(
            dict(
                id=repo.pk,
                alias=repo.alias,
                name=repo.name,
                url=repo.url,
                branch=repo.branch,
                auto=repo.auto,
                username=repo.username,
                has_token=bool(repo.secret),
                active=selected == repo.alias,
                managed=True,
                commit=repo.revision,
                available=bool(repo.revision),
                checked=repo.checked,
                updated=repo.updated.isoformat(),
            )
        )
    history = (
        GitSync.objects.filter(project=project)
        .order_by("-pk")
        .values("id", "name", "action", "created", "status", "message", "revision", "alias")[:50]
    )
    release = active_releases(project).only("commit").last()
    from .script_packages import manifest

    published = release.commit if release and manifest(project.pk, release.commit) else ""
    return dict(rows=rows, history=list(history), published=published, removed=removed)


def configure(repo, data):
    form = RepoInput(data=data)
    form.is_valid(raise_exception=True)
    values = form.validated_data
    token = values.pop("token")
    if not values["username"]:
        if token:
            raise ValueError("使用 Token 时请填写 Git 用户名。")
        repo.secret = ""
    elif token:
        repo.secret = encrypt_api_key(token)
    elif not repo.secret or repo.url != values["url"] or repo.username != values["username"]:
        raise ValueError("新增或更改地址、用户名时，请重新输入 Token。")
    for key, value in values.items():
        setattr(repo, key, value)


class GitRepositories(APIView):
    def project(self, request, data):
        if not isinstance(data, dict):
            raise ValidationError("请求格式错误。")
        if not (request.user.is_superuser or request.user.role == "admin"):
            raise PermissionDenied()
        return get_object_or_404(
            Project, pk=serializers.IntegerField(min_value=1).run_validation(data.get("project"))
        )

    def get(self, request):
        return Response(serialize(self.project(request, request.query_params)))

    def post(self, request):
        data = request.data
        project = self.project(request, data)
        action = data.get("action")
        try:
            if action == "probe":
                repo = self.find(project, data)
                configure(repo, data)
                return Response({"commit": probe(repo)})
            with transaction.atomic():
                Project.objects.select_for_update().get(pk=project.pk)
                if GitSync.objects.filter(project=project, status__in=["running", "queued"]).exists():
                    raise ValueError("项目同步中，请稍后再试。")
                if action in ("delete", "batch_delete", "restore"):
                    return self.remove_or_restore(project, data, action)
                repo = self.find(project, data)
                alias = repo.alias if repo.pk else data.get("alias")
                active = selected_alias(project)
                if action == "save":
                    old_target = repo.url, repo.branch
                    configure(repo, data)
                    if (repo.url, repo.branch) != old_target and active != alias:
                        repo.revision = ""
                    repo.save()
                    alias = repo.alias
                    if not repositories(project).get(active):
                        action = "activate"
                elif action == "activate" and not repo.pk:
                    if (
                        not isinstance(alias, str)
                        or alias.startswith("git:")
                        or alias not in repositories(project)
                    ):
                        raise ValueError("找不到已登记的工作区。")
                    repo = None
                elif not repo.pk or action not in ("pull", "activate"):
                    raise ValueError("不支持此操作。")
                job = GitSync.objects.create(
                    project=project,
                    repo=repo,
                    alias=alias,
                    action=action,
                    name=repo.name if repo else Path(repositories(project)[alias]).name,
                )
                return Response({"job": job.pk}, status=202)
        except IntegrityError:
            raise ValidationError("仓库名称或地址与分支已存在，或项目正在同步。")
        except ImproperlyConfigured:
            raise ValidationError("无法使用加密密钥，请检查服务端密钥配置。")
        except ValueError as exc:
            raise ValidationError(str(exc))

    def remove_or_restore(self, project, data, action):
        items = data.get("items") if action == "batch_delete" else [data]
        if not isinstance(items, list) or not items or not all(isinstance(item, dict) for item in items):
            raise ValidationError("请选择要操作的仓库。")
        active = selected_alias(project)
        local = local_repositories(project)
        source = ScriptSource.objects.filter(project=project).first()
        hidden = set(source.hidden_local if source else [])
        id_field = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
        requested_ids = [id_field.run_validation(item["id"]) for item in items if "id" in item]
        repos = GitRepository.objects.filter(project=project).in_bulk(requested_ids)
        ids, aliases = set(), set()
        for item in items:
            if "id" in item:
                if action == "restore":
                    raise ValidationError("只能恢复本地仓库。")
                repo = repos.get(id_field.run_validation(item["id"]))
                if not repo or item.get("updated") != repo.updated.isoformat():
                    raise ValidationError("仓库不存在或配置已变化，请刷新后重试。")
                ids.add(repo.pk)
                alias = repo.alias
            else:
                alias = item.get("alias")
                if (not isinstance(alias, str) or alias not in local
                        or item.get("updated") != local_version(local[alias])
                        or (alias in hidden) != (action == "restore")):
                    raise ValidationError("本地仓库配置已变化，请刷新后重试。")
            if alias in aliases:
                raise ValidationError("仓库重复，请刷新后重试。")
            aliases.add(alias)

        if active in aliases and data.get("confirm_active") != active:
            raise ValidationError("包含当前启用的仓库，请刷新并确认停止同步。")
        if action == "restore":
            hidden.difference_update(aliases)
        else:
            hidden.update(aliases.intersection(local))
        if active in aliases or len(ids) != len(items):
            ScriptSource.objects.update_or_create(project=project, defaults={
                "alias": "" if active in aliases else active, "hidden_local": sorted(hidden),
            })
        if ids:
            GitRepository.objects.filter(project=project, pk__in=ids).delete()
        if action == "restore":
            return Response({"restored": True})
        return Response({"removed": True, "deleted": len(aliases)})

    def find(self, project, data):
        if not data.get("id"):
            return GitRepository(project=project)
        repo = get_object_or_404(
            GitRepository,
            project=project,
            pk=serializers.IntegerField(min_value=1).run_validation(data["id"]),
        )
        if data.get("updated") != repo.updated.isoformat():
            raise ValidationError("仓库配置已变化，请刷新后重试。")
        return repo
