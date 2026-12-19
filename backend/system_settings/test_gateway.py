import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import httpx
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError
from rest_framework.test import APIClient

from ai_assistant.models import AiModelConfig
from ai_assistant.services import encrypt_api_key
from ai_assistant.vision import current_vision_model, VisionError
from projects.models import Project
from .execution_nodes import issue_credential
from .models import AutomationTask, ExecutionNode
from . import runtime_cache as cache
from vision_gateway import app, Slots, db


class LimitsTests(SimpleTestCase):
    async def test_fifty_nodes_share_ten_requests(self):
        slots = Slots()
        peak = 0

        async def request(node):
            nonlocal peak
            async with slots.reserve(7, node, (10, 1, 100)):
                peak = max(peak, slots.busy[7])
                await asyncio.sleep(0.01)

        await asyncio.gather(*(request(n) for n in range(50)))
        self.assertEqual(peak, 10)
        self.assertFalse(slots.waiting)
        self.assertFalse(slots.nodes)

    async def test_limit_queue_and_cancel(self):
        slots = Slots()
        async def wait(node):
            async with slots.reserve(1, node, (2, 1, 1)):
                return True
        async with slots.reserve(1, 1, (2, 1, 1)):
            queued = asyncio.create_task(wait(1))
            await asyncio.sleep(0)
            self.assertTrue(await wait(2))
            with self.assertRaises(VisionError):
                await wait(1)
            queued.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await queued
            self.assertEqual(slots.waiting, [])
        self.assertFalse(slots.nodes)

    @override_settings(AUTOMATION_REDIS_URL='redis://localhost:1')
    def test_outage_backoff(self):
        with patch.object(cache, '_retry_at', 0), patch.object(cache, 'client', side_effect=ConnectionError) as call:
            self.assertFalse(cache.available())
            self.assertIsNone(cache.hint(1, 2, 'token'))
            call.assert_called_once()


@override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode(), AUTOMATION_REDIS_URL='')
class GatewayTests(TransactionTestCase):
    def setUp(self):
        owner = get_user_model().objects.create_user(username='gateway_owner')
        project = Project.objects.create(name='gateway_project', owner=owner)
        token, digest = issue_credential()
        node = ExecutionNode.objects.create(credential_hash=digest, name='test', platform='windows')
        AiModelConfig.objects.create(name='test', model_name='qwen4-max', is_current=True,
            api_key_encrypted=encrypt_api_key('fake-key'), endpoint='https://example.invalid/v1')
        self.task = AutomationTask.objects.create(project=project, node=node, cases=[], case_count=1,
            status='running', lease='lease', lease_until=timezone.now()+timedelta(seconds=120),
            vision_model=current_vision_model(), current_case_id=1)
        self.url = f'/api/automation/worker/tasks/{self.task.pk}/vision/'
        self.headers = {'Authorization': 'Bearer ' + token}
        self.data = {'lease': 'lease', 'completion': {'model': 'qwen4-max',
            'messages': [{'role': 'user', 'content': 'hello'}]}}
        self.web = self.enterContext(TestClient(app))
        self.send = self.enterContext(patch.object(app.state.client, 'post', new_callable=AsyncMock))

    def post(self):
        return self.web.post(self.url, json=self.data, headers=self.headers)

    def test_auth_lease_and_provider(self):
        self.assertEqual(self.web.post(self.url, json=self.data).status_code, 401)
        self.data['lease'] = 'invalid'
        self.assertEqual(self.post().status_code, 409)
        self.send.assert_not_called()
        self.data['lease'] = 'lease'
        self.send.return_value = httpx.Response(200, json={'choices':[{'message':{'content':'answer'}}]})
        self.assertEqual(self.post().json()['choices'][0]['message']['content'], 'answer')
        self.send.assert_awaited_once()
        self.assertEqual(self.send.call_args.args[0], 'https://example.invalid/v1/chat/completions')
        self.task.stop_case_requested = True
        self.task.save()
        self.assertEqual(self.post().status_code, 409)
        self.send.assert_awaited_once()

    def test_no_duplicate_model_retry(self):
        for status, retry in [(401, False), (429, True), (503, True)]:
            self.send.return_value = httpx.Response(status, json={})
            result = self.post()
            self.assertEqual(result.status_code, 400)
            self.assertIs(result.json()['retryable'], retry)
        self.assertEqual(self.send.await_count, 3)

    def test_late_answer_discarded(self):
        async def respond(*args, **kwargs):
            await db(lambda: AutomationTask.objects.filter(pk=self.task.pk).update(current_case_id=2))
            return httpx.Response(200, json={'choices':[{'message':{'content':'late'}}]})
        self.send.side_effect = respond
        self.assertEqual(self.post().status_code, 409)

    def test_poll_cache_and_stop(self):
        state = {}
        def call(method, key, value=None, **kw):
            if method == 'get':
                return state.get(key)
            if method == 'set' and (not kw.get('nx') or key not in state):
                state[key] = value
        worker = APIClient()
        worker.credentials(HTTP_AUTHORIZATION=self.headers['Authorization'])
        def poll():
            return worker.post(self.url[:-7], {'lease': 'lease', 'operation': 'poll'}, format='json')
        with patch.object(cache, 'call', call):
            self.assertEqual(poll().status_code, 200)
            with self.assertNumQueries(1):  # credential lookup only
                self.assertEqual(poll().status_code, 200)
            self.task.stop_case_requested = True
            self.task.save()
            cache.invalidate(self.task)
            self.assertEqual(poll().data['stop_case_id'], 1)
