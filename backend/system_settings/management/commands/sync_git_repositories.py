import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from django.core.management.base import BaseCommand
from django.db import transaction, IntegrityError, close_old_connections
from django.db.models import Q
from django.utils import timezone

from projects.models import Project
from system_settings.git_repositories import ROOT, remote, probe
from system_settings.models import GitSync, GitRepository, ScriptRelease, ScriptSource
from system_settings.script_assets import git, read_catalog, selected_alias, repositories, source_key
from system_settings.script_packages import build_package, manifest


def fetch(repo):
    sha = probe(repo)
    root = ROOT / str(repo.pk) / sha
    if (
        sha == repo.revision
        and (root / "HEAD").exists()
        and git(root, "rev-parse", "HEAD").decode().strip() == sha
    ):
        return root, sha
    root.mkdir(parents=True, exist_ok=True)
    if not (root / "HEAD").exists():
        remote(repo, "init", "--bare", str(root))
    remote(
        repo,
        "-C",
        str(root),
        "fetch",
        "--no-tags",
        "--depth=1",
        repo.url,
        "refs/heads/" + repo.branch,
        timeout=180,
    )
    if git(root, "rev-parse", "FETCH_HEAD").decode().strip() != sha:
        raise ValueError("拉取期间分支已变化，请重试。")
    git(root, "update-ref", "HEAD", sha)
    return root, sha


def process(job):
    project, repo = job.project, job.repo
    active = selected_alias(project)
    publish = job.action == "activate" or active == job.alias
    if repo:
        root, sha = fetch(repo)
    else:
        root = Path(repositories(project)[job.alias])
        sha = git(root, "rev-parse", "HEAD").decode().strip()
    try:
        catalog = read_catalog(git(root, "archive", "--format=zip", sha, "automation/cases"))
        if not any(not row["reason"] for row in catalog):
            raise ValueError
    except Exception:
        raise ValueError("未找到有效脚本，请检查 automation/cases 下的 YAML 和 case- 标签。")
    if publish and not manifest(project.pk, sha):
        try:
            build_package(project, root, SimpleNamespace(commit=sha), False, None, False)
        except Exception:
            raise ValueError(
                "打包失败，请检查 Windows 服务上的 Node.js、pnpm、依赖锁文件和 Midscene 节点配置。"
            )
    with transaction.atomic():
        Project.objects.select_for_update().get(pk=project.pk)
        if (
            not GitSync.objects.filter(pk=job.pk, status="running").exists()
            or selected_alias(project) != active
        ):
            raise ValueError("同步已过期或项目来源已变化，请重试。")
        if repo:
            GitRepository.objects.filter(pk=repo.pk).update(revision=sha, checked=timezone.now())
        if publish:
            ScriptSource.objects.update_or_create(project=project, defaults={"alias": job.alias})
            key = source_key(project, job.alias)
            if not key:
                raise ValueError("仓库已移除，请重新选择来源。")
            latest = ScriptRelease.objects.filter(project=project, source_key=key).last()
            if not latest or latest.commit != sha:
                ScriptRelease.objects.create(
                    project=project, source_key=key, repository=job.name, commit=sha, catalog=catalog
                )
        job.revision = sha
        job.status = "success"
        job.message = f"识别 {len(catalog)} 条脚本，" + ("脚本包已发布" if publish else "已拉取，尚未启用")
        job.save(update_fields=["revision", "status", "message"])


def tick():
    now = timezone.now()
    GitSync.objects.filter(status="running", started__lt=now - timedelta(minutes=30)).update(
        status="failed", message="同步超时或服务中断，请重新拉取。"
    )
    job = GitSync.objects.filter(status="queued").order_by("pk").first()
    if not job:
        due = GitRepository.objects.filter(auto=True).filter(
            Q(checked__lt=now - timedelta(minutes=10)) | Q(checked=None)
        )
        for repo in due:
            try:
                with transaction.atomic():
                    Project.objects.select_for_update().get(pk=repo.project_id)
                    if not GitRepository.objects.filter(pk=repo.pk, auto=True, updated=repo.updated).exists():
                        continue
                    job = GitSync.objects.create(
                        project_id=repo.project_id, repo=repo, alias=repo.alias, name=repo.name, action="auto"
                    )
                break
            except IntegrityError:
                continue
    if not job or not GitSync.objects.filter(pk=job.pk, status="queued").update(
        status="running", started=now
    ):
        return False
    try:
        process(job)
    except Exception as exc:
        message = str(exc) if type(exc) is ValueError else "同步失败，请检查 Git、密钥配置及仓库目录权限。"
        with transaction.atomic():
            if job.repo_id:
                GitRepository.objects.filter(pk=job.repo_id).update(checked=timezone.now())
            GitSync.objects.filter(pk=job.pk, status="running").update(status="failed", message=message[:300])
    return True


class Command(BaseCommand):
    help = "Pull Git sources and publish trusted automation bundles"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **kwargs):
        while True:
            close_old_connections()
            try:
                worked = tick()
            except Exception:
                if kwargs["once"]:
                    raise
                self.stderr.write("Git sync unavailable. Check database connection and migrations.")
                worked = False
            if kwargs["once"]:
                return
            if not worked:
                time.sleep(5)
