"""Single-process, loopback-only Midscene gateway. No model credentials cross the worker boundary."""
import asyncio
import json
import logging
import os
import ssl
from collections import Counter
from contextlib import asynccontextmanager
from time import monotonic
from types import SimpleNamespace

import django
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.db import close_old_connections, connections, DatabaseError
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from ai_assistant.vision import prepare_vision, parse_vision, VisionError
from system_settings.execution_nodes import ExecutionNodeAuthentication
from system_settings.models import AutomationTask
from system_settings import runtime_cache

log = logging.getLogger('uvicorn.error')
MAX_BODY = 16 * 1024 * 1024
MAX_BUFFER = 256 * 1024 * 1024


class Stopped(Exception):
    pass


class Slots:
    """One event loop owns all counters. Skip saturated nodes without starving other nodes."""
    def __init__(self):
        self.busy = Counter()
        self.nodes = Counter()
        self.waiting = []
        self.buffered = 0

    @asynccontextmanager
    async def reserve(self, model, node, limits):
        maximum, per_node, backlog = limits
        key = (model, node)
        entry = (model, node, object())
        self.waiting.append(entry)
        acquired = False
        try:
            while True:
                first = next((x for x in self.waiting if x[0] == model
                              and self.nodes[x[:2]] < per_node), None)
                if first == entry and self.busy[model] < maximum:
                    self.waiting.remove(entry)
                    self.busy[model] += 1
                    self.nodes[key] += 1
                    acquired = True
                    break
                if sum(x[0] == model for x in self.waiting) > backlog:
                    raise VisionError('模型请求队列已满，请稍后重试。', retryable=True)
                await asyncio.sleep(0.05)
            yield
        finally:
            if not acquired:
                self.waiting.remove(entry)
            else:
                self.busy[model] -= 1
                self.nodes[key] -= 1
                if not self.nodes[key]:
                    del self.nodes[key]


@asynccontextmanager
async def lifespan(app):
    app.state.slots = Slots()
    async with httpx.AsyncClient(follow_redirects=False, timeout=None,
                                 limits=httpx.Limits(max_connections=100, max_keepalive_connections=20)) as client:
        app.state.client = client
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def db_call(func, *args):
    close_old_connections()
    try:
        return func(*args)
    finally:
        # This service has no Django request_finished signal.
        connections.close_all()


async def db(func, *args):
    return await asyncio.to_thread(db_call, func, *args)


def authenticate(header):
    req = SimpleNamespace(META={'HTTP_AUTHORIZATION': header})
    return ExecutionNodeAuthentication().authenticate(req)[1].pk


def running(task_id, node, lease):
    return AutomationTask.objects.filter(pk=task_id, node_id=node, lease=lease,
        lease_until__gt=timezone.now(), status='running', stop_case_requested=False)


def lookup(task_id, node, lease):
    from ai_assistant.models import AiModelConfig
    task = running(task_id, node, lease).values('current_case_id', 'vision_model').first()
    if not task:
        raise Stopped
    snapshot = task['vision_model'] or {}
    limits = AiModelConfig.objects.filter(pk=snapshot.get('id'), is_enabled=True).values_list(
        'gateway_concurrency', 'gateway_per_node', 'gateway_queue').first()
    if not limits:
        raise VisionError('任务未配置可用视觉模型。')
    return task['current_case_id'], snapshot, limits


def validate(header, task_id, node, lease, case):
    if authenticate(header) != node or not running(task_id, node, lease).filter(current_case_id=case).exists():
        raise Stopped


async def watch(request, identity):
    while True:
        await asyncio.sleep(0.5)
        if await request.is_disconnected():
            raise Stopped
        _, task_id, node, lease, case = identity
        if not await asyncio.to_thread(runtime_cache.running_hint, task_id, node, lease, case):
            await db(validate, *identity)


async def forward(request, identity, snapshot, limits, completion, times):
    slots = request.app.state.slots
    async with slots.reserve(snapshot['id'], identity[2], limits):
        times['admitted'] = monotonic()
        await db(validate, *identity)
        config, payload, key = await db(prepare_vision, snapshot, completion)
        response = await request.app.state.client.post(
            config.endpoint.rstrip('/') + '/chat/completions', json=payload,
            headers={'Authorization': 'Bearer ' + key})
        times['received'] = monotonic()
        await db(validate, *identity)
        try:
            content = parse_vision(response)
        except (KeyError, TypeError, ValueError, IndexError):
            raise VisionError('视觉模型响应不符合 OpenAI 格式。') from None
        return {'model': config.model_name, 'choices': [{'index': 0, 'finish_reason': 'stop',
                'message': {'role': 'assistant', 'content': content}}]}


async def dispatch(request, task_id, size, times):
    header = request.headers.get('authorization', '')
    node = await db(authenticate, header)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > size:
            raise VisionError('请求长度无效。')
        raw.extend(chunk)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise VisionError('模型请求 JSON 无效。') from None
    lease = data.get('lease') if isinstance(data, dict) else None
    if not isinstance(lease, str) or not 1 <= len(lease) <= 48:
        raise VisionError('缺少有效的任务执行凭证。')
    case, snapshot, limits = await db(lookup, task_id, node, lease)
    identity = header, task_id, node, lease, case
    times['queued'] = monotonic()
    async with asyncio.timeout(snapshot['timeout_seconds']):
        jobs = [asyncio.create_task(watch(request, identity)),
                asyncio.create_task(forward(request, identity, snapshot, limits, data.get('completion'), times))]
        try:
            done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            return next(job for job in jobs if job in done).result()
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)


def error(detail, status=400, retryable=False):
    return JSONResponse({'detail': detail, 'retryable': retryable}, status_code=status,
                        headers={'Cache-Control': 'no-store'})


@app.post('/api/automation/worker/tasks/{task_id:int}/vision/')
async def vision(task_id: int, request: Request):
    slots = request.app.state.slots
    size = request.headers.get('content-length', '')
    if not size.isdecimal() or len(size) > 9 or int(size) > MAX_BODY:
        return error('请提供有效的请求长度，模型请求不得超过 16 MB。', 413)
    size = int(size)
    if slots.buffered + size > MAX_BUFFER:
        return error('模型代理繁忙，请稍后重试。', retryable=True)
    slots.buffered += size
    times = {}
    start = monotonic()
    outcome = 'error'
    try:
        async with asyncio.timeout(600):
            result = await dispatch(request, task_id, size, times)
        outcome = 'ok'
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})
    except AuthenticationFailed:
        return error('执行节点凭证已失效。', 401)
    except Stopped:
        outcome = 'cancelled'
        return error('用例已停止或任务执行权限已过期。', 409)
    except VisionError as exc:
        return error(str(exc), retryable=exc.retryable)
    except (TimeoutError, httpx.TimeoutException):
        return error('模型请求超时（含排队）。', retryable=True)
    except (httpx.InvalidURL, httpx.UnsupportedProtocol):
        return error('模型服务地址无效。')
    except httpx.HTTPError as exc:
        cause = exc
        for _ in range(6):
            if isinstance(cause, ssl.SSLError):
                return error('模型服务 TLS 证书校验或握手失败。')
            if not cause.__cause__:
                break
            cause = cause.__cause__
        return error(f'视觉模型网络异常（{type(exc).__name__}/{type(cause).__name__}）。', retryable=True)
    except DatabaseError:
        return error('任务状态暂不可用，未返回模型结果。', retryable=True)
    finally:
        slots.buffered -= size
        now = monotonic()
        admitted = times.get('admitted', now)
        log.info('vision task=%s outcome=%s queue_ms=%d model_ms=%d total_ms=%d', task_id, outcome,
                 (admitted-times.get('queued', admitted))*1000, (times.get('received', now)-admitted)*1000,
                 (now-start)*1000)


@app.get('/health')
async def health(request: Request):
    slots = request.app.state.slots
    return {'service': 'vision-gateway', 'active': sum(slots.busy.values()), 'queued': len(slots.waiting),
            'redis': await asyncio.to_thread(runtime_cache.available)}
