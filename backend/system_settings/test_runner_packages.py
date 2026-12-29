import io
import os
from unittest.mock import patch
import json
import tarfile
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from projects.models import Project
from .models import ExecutionNodeAccess


class ScriptRegistryTests(TestCase):
    @patch('system_settings.script_packages.subprocess.run')
    def test_registry_load_only(self, run):
        from .script_packages import verify_registry
        run.return_value.returncode = 0
        run.return_value.stdout = 'Registered Nodes (175)'
        with TemporaryDirectory() as stage, patch.dict(os.environ, LASER_TRACKING_ENABLE_LIBRARY_CREATE='1'):
            verify_registry(Path(stage) / 'automation')
            for key in ('TEMP', 'TMP', 'TMPDIR'):
                self.assertEqual(run.call_args.kwargs['env'][key], str(Path(stage).resolve()))
        self.assertEqual(run.call_args.args[0][-3:], ['nodes', '--project', 'windows-desktop'])
        self.assertNotIn('LASER_TRACKING_ENABLE_LIBRARY_CREATE', run.call_args.kwargs['env'])

    @patch('system_settings.script_packages.subprocess.run')
    def test_reject_missing_import_and_empty_registry(self, run):
        from .script_packages import verify_registry
        for code, output in [(1, ''), (0, 'Registered Nodes (0)'), (0, '')]:
            run.return_value.returncode = code
            run.return_value.stdout = output
            run.return_value.stderr = 'missing import'
            with self.assertRaisesRegex(ValueError, 'missing import'):
                verify_registry(Path('isolated'))


class PortableRunnerTests(TestCase):
    base = '/api/automation/'

    def setUp(self):
        self.enterContext(patch.dict(os.environ, AUTOMATION_PUBLIC_URL=''))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.files = Path(tmp.name)
        self.enterContext(self.settings(AUTOMATION_RUNNER_DIST=self.files))
        for host in ('linux', 'windows'):
            (self.files / f'{host}-x64.bin').write_bytes(b'test-payload')
        user = get_user_model().objects.create_user(username='manager1', role='manager')
        user.must_change_password = False
        user.save(update_fields=['must_change_password'])
        self.admin = APIClient()
        self.admin.force_authenticate(user)
        self.worker = APIClient()
        self.project = Project.objects.create(name='App', owner=user)
        self.data = dict(name='Android USB', location='workstation', platform='android',
                         environments=['hardware'], android_project=self.project.id,
                         android_package='org.demo.app', android_serial=None)

    def register(self, data=None):
        res = self.admin.post(self.base + 'execution-nodes/', data or self.data, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.path = f"{self.base}execution-nodes/{res.data['id']}/"
        return res.data

    def download(self, host='windows', client=None):
        return (client or self.admin).post(self.path + 'download/', {'host': host},
                                           format='json', HTTP_ORIGIN='http://testserver:5173')

    def unpack(self, host='windows'):
        response = self.download(host)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        content = b''.join(response.streaming_content)
        self.assertEqual(int(response['Content-Length']), len(content))
        if host == 'linux':
            with tarfile.open(fileobj=io.BytesIO(content)) as archive:
                entry, = archive.getmembers()
                self.assertEqual(entry.mode, 0o755)
                content = archive.extractfile(entry).read()
        self.assertTrue(content.startswith(b'test-payload'))
        self.assertEqual(content[-8:], b'CMNODE01')
        self.assertEqual(int.from_bytes(content[-12:-8], 'little'), len(content)-24)
        return json.loads(content[12:-12])

    def test_script_sync_is_scoped_to_enabled_desktop_and_published_commit(self):
        from .models import ScriptRelease
        from .script_assets import source_key
        self.enterContext(patch('system_settings.script_assets.repositories', return_value={'default': 'D:/demo'}))
        from . import script_packages
        commit = 'b' * 40
        ScriptRelease.objects.create(project=self.project, source_key=source_key(self.project), repository='demo', commit=commit, catalog=[])
        self.enterContext(patch.object(script_packages, 'STORE', self.files))
        path = script_packages.bundle_path(self.project.pk, commit)
        path.parent.mkdir()
        path.write_bytes(b'archive')
        path.with_suffix('.json').write_text(json.dumps(dict(size=7, sha256='x', signature='y')))
        self.register(dict(name='Desktop', location='workstation', platform='windows',
                           environments=['hardware'], windows_project=self.project.id,
                           windows_launch={'path': r'D:\Demo\App.exe'}, script_enabled=True))
        self.bind()
        url = self.base+'worker/desktop/'
        self.assertEqual(self.worker.get(url).data['script']['commit'], commit)
        self.assertEqual(self.worker.get(url+'scripts/other/').status_code, 404)
        download = url+'scripts/'+commit+'/'
        self.assertEqual(b''.join(self.worker.get(download).streaming_content), b'archive')
        with patch('system_settings.script_assets.repositories', return_value={}):
            self.assertEqual(self.worker.get(download).status_code, 404)
            self.assertNotIn('commit', self.worker.get(url).data['script'])
        self.assertEqual(self.admin.patch(self.path, {'script_enabled': False}, format='json').status_code, 200)
        self.assertEqual(self.worker.get(download).status_code, 404)

    def connect(self, ticket):
        return APIClient().post(self.base+'worker/connect/', HTTP_AUTHORIZATION='Bearer '+ticket)

    def prepare(self, host='windows'):
        res = self.admin.post(self.path+'prepare-download/', {'host': host}, format='json',
                              HTTP_ORIGIN='http://testserver:5173')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn('no-store', res['Cache-Control'])
        return res.data['download_code']

    def form_download(self, code, host='windows', origin='http://testserver:5173'):
        return self.worker.post(self.path+'download/', f'host={host}&download_code={code}',
                                content_type='application/x-www-form-urlencoded', HTTP_ORIGIN=origin)

    def test_browser_download_is_single_use_and_bound_to_host_node_and_origin(self):
        node = self.register()
        first = self.path
        code = self.prepare()
        self.assertNotIn(code, ExecutionNodeAccess.objects.get().token_hash)
        self.assertEqual(self.connect(code).status_code, 401)
        self.assertEqual(self.form_download(code, host='linux').status_code, 401)
        self.assertEqual(self.form_download(code, origin='http://testserver:8080').status_code, 401)
        self.register(dict(self.data, name='second'))
        self.assertEqual(self.form_download(code).status_code, 401)
        self.path = first
        response = self.form_download(code)
        self.assertEqual(response.status_code, 200)
        self.assertIn(f'case-runner-{node["id"]}.exe', response['Content-Disposition'])
        content = b''.join(response.streaming_content)
        self.assertEqual(len(content), int(response['Content-Length']))
        self.assertNotIn(code.encode(), content)
        self.assertEqual(self.form_download(code).status_code, 401)
        self.assertEqual(self.connect(json.loads(content[12:-12])['ticket']).status_code, 200)

    def test_browser_download_rechecks_login_authorization_and_expiry(self):
        self.register()
        self.assertEqual(self.worker.post(self.path+'prepare-download/', {'host': 'windows'}).status_code, 401)
        code = self.prepare()
        ExecutionNodeAccess.objects.update(expires_at=timezone.now())
        self.assertEqual(self.form_download(code).status_code, 401)
        code = self.prepare()
        self.admin.post(self.path+'rotate-credential/')
        self.assertEqual(self.form_download(code).status_code, 401)
        code = self.prepare()
        get_user_model().objects.filter(username='manager1').update(role='member')
        self.assertEqual(self.form_download(code).status_code, 403)
        self.assertFalse(ExecutionNodeAccess.objects.exists())

    def bind(self):
        config = self.unpack()
        token = self.connect(config['ticket']).content.decode()
        self.worker.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        return config

    def test_android_packages_are_private_single_use_and_revocable(self):
        node = self.register()
        for host in ('linux', 'windows'):
            data = self.unpack(host)
            self.assertEqual(data['origin'], 'http://testserver:5173')
            self.assertEqual(data['id'], node['id'])
            self.assertNotIn(node['credential'], str(data))
            res = self.connect(data['ticket'])
            self.assertEqual(res.status_code, 200)
            self.assertEqual(self.connect(data['ticket']).status_code, 401)
            self.worker.credentials(HTTP_AUTHORIZATION='Bearer '+res.content.decode())
            self.assertEqual(self.worker.get(self.base+'worker/desktop/').data['name'], 'Android USB')
        self.admin.post(self.path+'rotate-credential/')
        self.assertEqual(self.worker.get(self.base+'worker/desktop/').status_code, 401)

    def test_pairing_cannot_replace_a_serial_or_use_another_nodes_device(self):
        self.register(dict(self.data, name='other', android_serial='s1'))
        self.register()
        self.bind()
        path = self.base+'worker/desktop/'
        self.assertEqual(self.worker.post(path, {'serial': 's1'}).status_code, 409)
        self.assertEqual(self.worker.post(path, {'serial': 's2'}).status_code, 200)
        self.assertEqual(self.worker.post(path, {'serial': 's3'}).status_code, 409)
        self.assertEqual(self.worker.get(path).data['android_target']['serial'], 's2')
        self.assertEqual(self.worker.post(self.base+'heartbeat/', dict(
            agent_version='automation-runner/1.32.0/midscene-android',
            target=dict(serial='s2', project=self.project.id, package='org.demo.app')), format='json').status_code, 200)

    def test_platform_origin_works_behind_proxy_and_rejects_unknown_hosts(self):
        self.register()
        with self.settings(ALLOWED_HOSTS=['testserver'], FRONTEND_URL='http://example.test:5173'):
            def request(origin):
                return self.admin.post(self.path + 'download/', {'host': 'windows'}, format='json', HTTP_ORIGIN=origin)

            self.assertEqual(request('http://other.test').status_code, 400)
            self.assertEqual(request('https://testserver:invalid').status_code, 400)
            response = request('http://example.test:5173')
            self.assertEqual(json.loads(b''.join(response.streaming_content)[12:-12])['origin'], 'http://example.test:5173')
            with patch.dict(os.environ, AUTOMATION_PUBLIC_URL='https://platform.test:443/'):
                self.assertEqual(self.unpack()['origin'], 'https://platform.test')

    def test_download_versions_follow_bundles_and_do_not_issue_credentials(self):
        self.register()
        url = self.path + 'runner-versions/'
        self.assertEqual(self.worker.get(url).status_code, 401)
        (self.files/'linux-x64.bin').unlink()
        self.assertEqual(self.admin.get(url).data, {'windows': None, 'linux': None})

        def install(host, version):
            staged = self.files/'test.part'
            staged.write_bytes(b'MZ' if host == 'windows' else b'\x7fELF')
            with zipfile.ZipFile(staged, 'a') as archive:
                archive.writestr('runner/package.json', json.dumps({'version': version}))
            staged.replace(self.files/f'{host}-x64.bin')

        install('windows', '1.35.0')
        install('linux', '1.34.1')
        (self.files/'windows-x64.json').write_text('{"version":"1.31.0"}')
        response = self.admin.get(url)
        self.assertEqual(response.data, {'windows': '1.35.0', 'linux': '1.34.1'})
        self.assertIn('no-store', response['Cache-Control'])
        self.assertFalse(ExecutionNodeAccess.objects.exists())
        install('windows', '1.35.1')
        self.assertEqual(self.admin.get(url).data['windows'], '1.35.1')
        result = self.admin.post(self.path+'prepare-download/', {'host': 'windows'}, format='json')
        self.assertEqual(result.data['version'], '1.35.1')

    def test_linux_heartbeat_node_only_downloads_linux(self):
        self.register(dict(name='Linux', location='server', platform='linux', environments=['simulator']))
        self.assertEqual(self.admin.get(self.path+'runner-versions/').data, {'linux': None})
        self.assertEqual(self.download('windows').status_code, 400)
        data = self.unpack('linux')
        self.assertEqual(data['platform'], 'linux')
        token = self.connect(data['ticket']).content.decode()
        self.worker.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(self.worker.post(self.base+'heartbeat/', dict(
            agent_version='automation-runner/1.32.0/heartbeat'), format='json').status_code, 200)

    def test_git_lfs_pointers_are_not_served_as_runners(self):
        self.register()
        for host in ('windows', 'linux'):
            with self.subTest(host=host):
                pointer = 'version https://git-lfs.github.com/spec/v1\noid sha256:' + 'a' * 64 + '\nsize 285881010\n'
                (self.files / f'{host}-x64.bin').write_bytes(pointer.encode())
                prepare = self.admin.post(self.path+'prepare-download/', {'host': host}, format='json')
                for response in (prepare, self.download(host)):
                    self.assertEqual(response.status_code, 503)
                    self.assertIn('git lfs pull', response.data['detail'])
        self.assertFalse(ExecutionNodeAccess.objects.exists())

    def test_rejected_downloads_never_create_access(self):
        self.register()
        self.assertEqual(self.download('other').status_code, 400)
        self.assertEqual(self.download(client=self.worker).status_code, 401)
        member = get_user_model().objects.create_user(username='member1', role='member')
        member.must_change_password = False
        self.worker.force_authenticate(member)
        self.assertEqual(self.download(client=self.worker).status_code, 403)
        (self.files/'linux-x64.bin').unlink()
        self.assertEqual(self.download('linux').status_code, 503)
        self.admin.patch(self.path, {'is_enabled': False}, format='json')
        self.assertEqual(self.download().status_code, 400)
        self.assertFalse(ExecutionNodeAccess.objects.exists())

    def test_windows_package_tracks_node_launch_and_rejects_wrong_host(self):
        node = self.register(dict(name='Desktop', location='workstation', platform='windows',
                                  environments=['hardware'], windows_project=self.project.id,
                                  windows_launch={'path': r'D:\Demo\App.exe'}))
        self.assertEqual(self.download('linux').status_code, 400)
        config = self.bind()
        self.assertEqual(config['platform'], 'windows')
        details = self.worker.get(self.base+'worker/desktop/').data
        self.assertEqual(details['windows_launch'], node['windows_launch'])
        self.assertEqual(details['project'], self.project.id)
        self.admin.patch(self.path, {'is_enabled': False}, format='json')
        self.assertEqual(self.worker.get(self.base+'worker/desktop/').status_code, 401)
