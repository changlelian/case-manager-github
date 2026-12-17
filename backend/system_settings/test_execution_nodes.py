from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import ExecutionNode, ExecutionNodeAccess


class ExecutionNodeTests(TestCase):
    list_path = '/api/automation/execution-nodes/'
    heartbeat_path = '/api/automation/heartbeat/'
    connect_path = '/api/automation/worker/connect/'

    def setUp(self):
        user_model = get_user_model()
        admin = user_model.objects.create_user(username='node_admin', role='admin')
        member = user_model.objects.create_user(username='node_member', role='member')
        user_model.objects.filter(pk__in=[admin.pk, member.pk]).update(must_change_password=False)
        admin.refresh_from_db()
        member.refresh_from_db()
        self.admin = APIClient()
        self.admin.force_authenticate(admin)
        self.member = APIClient()
        self.member.force_authenticate(member)
        self.node = APIClient()

    def register_node(self):
        response = self.admin.post(self.list_path, {
            'name': '测试服务器', 'location': 'server', 'platform': 'windows',
            'environments': ['simulator', 'hardware'],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response['Cache-Control'], 'no-store')
        return response.data

    def heartbeat(self, credential, payload=None):
        return self.node.post(self.heartbeat_path, payload or {}, format='json',
                              HTTP_AUTHORIZATION=f'Bearer {credential}')

    def connect(self, ticket):
        return self.node.post(self.connect_path, HTTP_AUTHORIZATION=f'Bearer {ticket}')

    def test_command_connects_once_preserving_the_original_credential(self):
        node = self.register_node()
        path = f"{self.list_path}{node['id']}/start-ticket/"
        self.assertEqual(self.member.post(path).status_code, 403)
        response = self.admin.post(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(response.data['expires_in'], 600)
        ticket = response.data['ticket']
        self.assertEqual(self.heartbeat(ticket).status_code, 401)
        self.assertEqual(self.connect(node['credential']).status_code, 401)
        session = self.connect(ticket)
        self.assertEqual(session.status_code, 200)
        self.assertEqual(session['Cache-Control'], 'no-store')
        token = session.content.decode()
        self.assertNotEqual(token, node['credential'])
        self.assertEqual(self.connect(ticket).status_code, 401)
        self.assertEqual(self.connect(token).status_code, 401)
        self.assertEqual(self.heartbeat(token).data['id'], node['id'])
        self.assertEqual(self.heartbeat(node['credential']).status_code, 200)
        self.assertNotIn(token, self.admin.get(self.list_path).content.decode())
        self.assertNotIn(ticket, self.admin.get(self.list_path).content.decode())
        self.assertEqual(self.node.post('/api/automation/worker/claim/', {
            'project': 1, 'version': 1, 'engine': 'simulator',
        }, format='json', HTTP_AUTHORIZATION=f'Bearer {token}').status_code, 204)

    def test_command_expiry_renewal_and_revocation(self):
        node = self.register_node()
        path = f"{self.list_path}{node['id']}/"
        def issue():
            return self.admin.post(path + 'start-ticket/').data['ticket']
        expired = issue()
        ExecutionNodeAccess.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.connect(expired).status_code, 401)
        token = self.connect(issue()).content.decode()
        ExecutionNodeAccess.objects.update(expires_at=timezone.now() + timedelta(minutes=1))
        self.assertEqual(self.heartbeat(token).status_code, 200)
        self.assertGreater(ExecutionNodeAccess.objects.get().expires_at, timezone.now() + timedelta(minutes=55))
        ExecutionNodeAccess.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.heartbeat(token).status_code, 401)
        for mode in ['rotate', 'disable']:
            token = self.connect(issue()).content.decode()
            pending = issue()
            self.assertEqual(self.heartbeat(token).status_code, 200)
            if mode == 'rotate':
                self.admin.post(path + 'rotate-credential/')
            else:
                self.admin.patch(path, {'is_enabled': False}, format='json')
                self.assertEqual(self.admin.post(path + 'start-ticket/').status_code, 400)
                self.admin.patch(path, {'is_enabled': True}, format='json')
            self.assertEqual(self.heartbeat(token).status_code, 401)
            self.assertEqual(self.connect(pending).status_code, 401)

    def test_local_command_can_locate_runner_without_assuming_a_remote_install_path(self):
        node = self.register_node()
        ExecutionNode.objects.filter(pk=node['id']).update(windows_launch={'path': r'D:\Client.exe'})
        url = f"{self.list_path}{node['id']}/start-ticket/"
        with TemporaryDirectory() as root, self.settings(BASE_DIR=Path(root) / 'backend'):
            runner = Path(root) / 'automation_runner'
            self.assertNotIn('runner_dir', self.admin.post(url).data)
            runner.mkdir()
            for filename in ['package.json', 'run.mjs']:
                (runner / filename).touch()
            self.assertEqual(self.admin.post(url, REMOTE_ADDR='127.0.0.1').data['runner_dir'], str(runner))
            self.assertNotIn('runner_dir', self.admin.post(url, REMOTE_ADDR='192.0.2.1').data)

    def test_node_creation_and_authenticated_heartbeat(self):
        self.assertEqual(self.member.get(self.list_path).status_code, 403)
        self.assertEqual(self.node.post(self.heartbeat_path, {}, format='json').status_code, 401)
        created = self.register_node()
        self.assertEqual(created['status'], 'pending')
        self.assertNotIn(created['credential'], self.admin.get(self.list_path).content.decode())
        self.assertNotIn('credential_hash', self.admin.get(self.list_path).data[0])
        self.assertEqual(self.heartbeat(created['credential'], {'hostname': 'QA-VM-01'}).status_code, 200)
        node = self.admin.get(self.list_path).data[0]
        self.assertEqual((node['status'], node['hostname']), ('online', 'QA-VM-01'))
        ExecutionNode.objects.filter(pk=node['id']).update(last_seen_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.admin.get(self.list_path).data[0]['status'], 'offline')
        node_update = self.admin.patch(f"{self.list_path}{node['id']}/", {'description': '模拟器'}, format='json')
        self.assertEqual(node_update.data['status'], 'offline')

    def test_rotation_and_disable_invalidate_authentication(self):
        created = self.register_node()
        node_path = f"{self.list_path}{created['id']}/"
        self.assertEqual(self.heartbeat(created['credential']).status_code, 200)
        rotated = self.admin.post(node_path + 'rotate-credential/')
        self.assertEqual(rotated.status_code, 200)
        self.assertEqual(rotated.data['status'], 'pending')
        self.assertEqual(self.heartbeat(created['credential']).status_code, 401)
        self.assertEqual(self.heartbeat(rotated.data['credential']).status_code, 200)
        disabled = self.admin.patch(node_path, {'is_enabled': False}, format='json')
        self.assertEqual(disabled.data['status'], 'disabled')
        self.assertEqual(self.heartbeat(rotated.data['credential']).status_code, 401)
        reenabled = self.admin.patch(node_path, {'is_enabled': True}, format='json')
        self.assertEqual(reenabled.data['status'], 'pending')
