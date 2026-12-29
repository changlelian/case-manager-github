from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import subprocess

from cryptography.fernet import Fernet
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from projects.models import Project
from .models import GitRepository, GitSync, ScriptRelease, ScriptSource
from .script_assets import source
from .management.commands import sync_git_repositories as worker


@override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class GitTests(TestCase):
    endpoint = "/api/automation/git-repositories/"

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings_override = override_settings(BASE_DIR=self.root / "backend")
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.user = get_user_model().objects.create(username="owner", role="admin", must_change_password=False)
        self.user.must_change_password = False
        self.user.save(update_fields=["must_change_password"])
        self.p = Project.objects.create(owner=self.user, name="P")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.fields = dict(
            project=self.p.pk, name="Demo", url="https://example.org/team/repo.git", branch="main"
        )

    def post(self, action, **kw):
        return self.client.post(self.endpoint, dict(self.fields, action=action, **kw), format="json")

    def rows(self):
        return self.client.get(self.endpoint, dict(project=self.p.pk)).json()["rows"]

    def test_roles(self):
        self.user.role = "manager"
        self.assertEqual(self.post("save").status_code, 403)
        self.assertEqual(self.client.get(self.endpoint, dict(project=self.p.pk)).status_code, 403)

    def test_batch_delete_validates_all_rows_and_preserves_history(self):
        first = GitRepository.objects.create(project=self.p, name="A", url="https://example.org/a")
        second = GitRepository.objects.create(project=self.p, name="B", url="https://example.org/b")
        ScriptSource.objects.create(project=self.p, alias=first.alias)
        job = GitSync.objects.create(project=self.p, repo=first, alias=first.alias, name="A", action="pull")
        items = [dict(id=r["id"], updated=r["updated"]) for r in self.rows()]
        def remove(rows):
            return self.post("batch_delete", items=rows, confirm_active=first.alias)
        self.assertEqual(remove(items).status_code, 400)
        GitSync.objects.filter(pk=job.pk).update(status="success")
        other = Project.objects.create(owner=self.user, name="Other")
        foreign = GitRepository.objects.create(project=other, name="C", url="https://example.org/c")
        for invalid in [[], [items[0]] * 2, [items[0], dict(items[1], updated="old")],
                        [items[0], dict(id=foreign.pk, updated=foreign.updated.isoformat())]]:
            self.assertEqual(remove(invalid).status_code, 400)
        self.assertEqual(self.post("batch_delete", items=items).status_code, 400)
        self.user.role = "tester"
        self.assertEqual(remove(items).status_code, 403)
        self.user.role = "admin"
        self.assertEqual(GitRepository.objects.filter(project=self.p).count(), 2)
        self.assertEqual(remove(items).data["deleted"], 2)
        self.assertEqual(self.rows(), [])
        self.assertTrue(GitRepository.objects.filter(pk=foreign.pk).exists())
        job.refresh_from_db()
        self.assertIsNone(job.repo_id)
        self.assertEqual(ScriptSource.objects.get(project=self.p).alias, "")

    def test_remove_restore_local_and_delete_active_remote_without_fallback(self):
        import json
        config = self.root / ".runtime/scripts.json"
        config.parent.mkdir()
        config.write_text(json.dumps({str(self.p.pk): str(self.root)}))
        with patch("system_settings.git_repositories.repository_info", return_value={"alias": "default"}):
            local = self.rows()[0]
            self.assertTrue(local["active"])
            args = dict(alias="default", updated=local["updated"])
            self.assertEqual(self.post("delete", **args, confirm_active="default").status_code, 200)
            self.assertIsNone(source(self.p))
            self.assertEqual(self.rows(), [])
            self.assertTrue(config.exists())
            self.assertEqual(self.post("restore", **args).status_code, 200)
            self.assertFalse(self.rows()[0]["active"])
            repo = GitRepository.objects.create(project=self.p, name="A", url="https://example.org/a")
            ScriptSource.objects.filter(project=self.p).update(alias=repo.alias)
            self.assertEqual(self.post("delete", id=repo.pk, updated=repo.updated.isoformat(),
                                       confirm_active=repo.alias).status_code, 200)
            self.assertIsNone(source(self.p))
            self.assertFalse(self.rows()[0]["active"])

    def test_same_remote_can_be_registered_independently_per_project(self):
        other = Project.objects.create(owner=self.user, name="Other")
        self.assertEqual(self.post("save", username="admin", token="private").status_code, 202)
        first = GitRepository.objects.get(project=self.p)
        self.assertEqual(self.client.post(self.endpoint, {
            **self.fields, "action": "save", "project": other.pk,
        }, format="json").status_code, 202)
        second = GitRepository.objects.get(project=other)
        self.assertEqual(first.url, second.url)
        self.assertFalse(second.secret)
        self.assertEqual([r["id"] for r in self.rows()], [first.pk])
        self.assertEqual(GitSync.objects.get(project=other).repo_id, second.pk)
        GitSync.objects.update(status="success")
        self.assertEqual(self.post("save", id=second.pk, updated=second.updated.isoformat()).status_code, 404)

    def test_bad_inputs(self):
        for url in (
            "file:///tmp/x",
            "https://x:y@example.org/a",
            "https://host/a?key=abc",
            "http://127.0.0.1/r",
        ):
            self.assertEqual(self.post("probe", url=url).status_code, 400)
        self.assertEqual(self.post("save", branch="--help").status_code, 400)
        self.assertFalse(GitRepository.objects.exists())

    def test_secret_and_edit(self):
        self.assertEqual(self.post("save", username="admin", token="test-token").status_code, 202)
        repo = GitRepository.objects.get()
        self.assertNotIn("test-token", repo.secret)
        row = self.rows()[0]
        self.assertTrue(row["has_token"])
        self.assertNotIn("test-token", str(row))
        self.assertEqual(self.post("save").status_code, 400)
        GitSync.objects.update(status="failed")
        args = dict(id=repo.pk, updated=row["updated"], username="admin")
        self.assertEqual(self.post("save", url="https://other.org/test", **args).status_code, 400)
        self.assertEqual(self.post("save", branch="release/1", **args).status_code, 202)
        self.assertEqual(GitRepository.objects.get().secret, repo.secret)
        GitSync.objects.update(status="failed")
        self.assertEqual(self.post("delete", **args).status_code, 400)
        self.assertEqual(self.post("delete", id=repo.pk, updated=self.rows()[0]["updated"]).status_code, 200)

    def test_publish_and_rollback(self):
        self.assertEqual(self.post("save", auto=True).status_code, 202)
        repo = GitRepository.objects.get()
        root = self.root / "repo"
        cases = root / "automation/cases/test"
        cases.mkdir(parents=True)
        (cases / "one.yaml").write_text(
            "cases: [{name: Open, tags: [case-open], steps: [{job.open: {}}]}]", encoding="utf8"
        )

        def git(*args):
            return subprocess.check_output(["git", "-C", str(root), *args]).decode().strip()

        git("init", "-q")
        git("add", "automation")
        git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "test")
        sha = git("rev-parse", "HEAD")
        dest = self.root / ".runtime/git-cache" / str(repo.pk) / sha
        dest.parent.mkdir(parents=True)
        root.rename(dest)
        with (
            patch.object(worker, "fetch", return_value=(dest, sha)),
            patch.object(worker, "build_package") as build,
        ):
            worker.tick()
            build.assert_called_once()
        self.assertEqual(GitSync.objects.get().status, "success")
        self.assertEqual(source(self.p), str(dest))
        self.assertEqual(ScriptRelease.objects.get().catalog[0]["key"], "case-open")
        self.assertTrue(self.rows()[0]["active"])
        self.assertEqual(self.post("delete", id=repo.pk, updated=self.rows()[0]["updated"]).status_code, 400)
        self.assertFalse(worker.tick())
        self.assertEqual(self.post("save", name="Other", branch="other").status_code, 202)
        with patch.object(worker, "fetch", return_value=(dest, sha)):
            worker.tick()
        other = GitRepository.objects.get(name="Other")
        self.assertEqual(
            self.post("activate", id=other.pk, updated=other.updated.isoformat()).status_code, 202
        )
        with (
            patch.object(worker, "fetch", return_value=(dest, sha)),
            patch.object(worker, "build_package", side_effect=ValueError("脚本包节点加载失败，未发布。EPERM private-path")),
        ):
            worker.tick()
        self.assertEqual(GitSync.objects.last().status, "failed")
        self.assertIn("EPERM", GitSync.objects.last().message)
        self.assertNotIn("private-path", GitSync.objects.last().message)
        self.assertEqual(ScriptSource.objects.get().alias, repo.alias)
        self.assertEqual(ScriptRelease.objects.count(), 1)
