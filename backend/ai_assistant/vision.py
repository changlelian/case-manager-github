"""OpenAI-compatible vision calls made by the platform for Midscene tasks."""
import hashlib
import json
import re
import socket

import requests
from django.core.exceptions import ImproperlyConfigured

from .models import AiModelConfig
from .services import AiModelNotConfiguredError, _current_enabled_model, decrypt_api_key


FAMILIES = (
    'qwen3', 'qwen3-vl', 'qwen2.5-vl', 'qwen4', 'doubao-vision', 'doubao-seed',
    'gemini', 'gpt-5', 'gpt-6', 'glm-v', 'kimi', 'kimi3', 'deepseek', 'vlm-ui-tars',
)


def resolve_family(config):
    if config.midscene_family:
        return config.midscene_family
    name = config.model_name.lower().split('/')[-1]
    for pattern, family in (
        (r'qwen3[-_]vl', 'qwen3-vl'), (r'qwen(?:2\.5)?[-_]vl', 'qwen2.5-vl'),
        (r'qwen3\.\d+', 'qwen3'), (r'qwen4', 'qwen4'), (r'doubao-seed', 'doubao-seed'),
        (r'doubao.*vision', 'doubao-vision'), (r'glm-.*v', 'glm-v'),
        (r'kimi-k?3', 'kimi3'), (r'kimi-k2\.5', 'kimi'), (r'ui-tars', 'vlm-ui-tars'),
        (r'deepseek-.*vision', 'deepseek'),
    ):
        if re.match(pattern, name):
            return family
    return next((family for family in ('gemini', 'gpt-5', 'gpt-6') if name.startswith(family)), '')


class VisionError(Exception):
    """Only messages safe for the runner and execution report."""

    def __init__(self, message, *, retryable=False):
        super().__init__(message)
        self.retryable = retryable


def midscene_defaults(snapshot):
    # Keep the HTTP proxy aligned with @midscene/core 1.19.2's request
    # deadline. The SDK owns retries and the workflow's step deadline.
    result = {**snapshot, 'midscene_defaults': True, 'timeout_seconds': 180}
    result.pop('step_timeout_seconds', None)
    return result


def _key(config):
    try:
        key = decrypt_api_key(config.api_key_encrypted)
    except (ImproperlyConfigured, ValueError):
        key = ''
    if not key:
        raise VisionError('平台无法读取模型密钥，请在「AI模型管理」重新保存 API Key。')
    return key


def _snapshot(config):
    # Bind the provider and credentials without putting either in a task or a response.
    signature = hashlib.sha256(json.dumps([config.endpoint, config.api_key_encrypted]).encode()).hexdigest()
    return {'id': config.pk, 'name': config.model_name, 'family': resolve_family(config),
            'timeout_seconds': config.timeout_seconds, 'signature': signature}


def current_vision_model():
    try:
        config = _current_enabled_model()
        snapshot = _snapshot(config)
        if not snapshot['family']:
            return {'error': '请在「AI模型管理」选择支持图像输入的当前模型，并确认 Midscene 模型类型。'}
        _key(config)
        return {**snapshot, 'step_timeout_seconds': config.step_timeout_seconds}
    except AiModelNotConfiguredError:
        return {'error': '请在「AI模型管理」启用视觉模型并将其设为当前模型。'}
    except VisionError as exc:
        return {'error': str(exc)}


def public_model(snapshot):
    if not snapshot:
        return None
    return {k: snapshot[k] for k in ('name', 'family', 'timeout_seconds', 'step_timeout_seconds',
                                     'midscene_defaults', 'error') if k in snapshot}


def _messages(messages):
    if not isinstance(messages, list) or not 1 <= len(messages) <= 128:
        raise VisionError('模型请求的消息列表无效。')
    result = []
    for message in messages:
        if not isinstance(message, dict) or message.get('role') not in ('system', 'user', 'assistant', 'developer'):
            raise VisionError('模型请求的消息角色无效。')
        content = message.get('content')
        if isinstance(content, list):
            parts = []
            for item in content:
                if not isinstance(item, dict):
                    raise VisionError('模型消息内容无效。')
                if item.get('type') == 'text' and isinstance(item.get('text'), str):
                    parts.append({'type': 'text', 'text': item['text']})
                elif item.get('type') == 'image_url' and isinstance(item.get('image_url'), dict):
                    image = item['image_url']
                    url = image.get('url')
                    if not isinstance(url, str) or not url.startswith((
                        'data:image/jpeg;base64,', 'data:image/png;base64,', 'data:image/webp;base64,'
                    )):
                        raise VisionError('仅支持内嵌的测试截图。')
                    part = {'url': url}
                    if image.get('detail') in ('auto', 'high', 'low'):
                        part['detail'] = image['detail']
                    parts.append({'type': 'image_url', 'image_url': part})
                else:
                    raise VisionError('模型只接受文本或测试截图。')
            content = parts
        elif not isinstance(content, str):
            raise VisionError('模型消息内容无效。')
        result.append({'role': message['role'], 'content': content})
    return result


def _connection_failure(exc):
    # Never relay raw exceptions, which may include URLs, credentials or payloads.
    if isinstance(exc, requests.exceptions.SSLError):
        return VisionError('视觉模型 TLS 握手或证书校验失败，请检查证书和服务地址。')
    if isinstance(exc, requests.exceptions.ProxyError):
        return VisionError('视觉模型代理连接失败（ProxyError）。', retryable=True)
    if isinstance(exc, requests.exceptions.ChunkedEncodingError):
        return VisionError('视觉模型响应传输中断（ChunkedEncodingError）。', retryable=True)
    if not isinstance(exc, requests.ConnectionError):
        return VisionError(f'视觉模型请求异常（{type(exc).__name__}），请检查服务地址和请求配置。')
    causes = {socket.gaierror: 'DNS 域名解析失败', ConnectionResetError: '连接被重置',
              ConnectionRefusedError: '服务拒绝连接', ConnectionAbortedError: '连接被中止',
              BrokenPipeError: '发送数据时连接断开'}
    cause = exc
    for _ in range(8):
        for cls, reason in causes.items():
            if isinstance(cause, cls):
                return VisionError(f'视觉模型服务{reason}（{type(cause).__name__}）。', retryable=True)
        nested = cause.__cause__ or cause.__context__ or getattr(cause, 'reason', None)
        if not nested:
            nested = next((v for v in cause.args if isinstance(v, BaseException)), None)
        if not isinstance(nested, BaseException):
            break
        cause = nested
    return VisionError(f'视觉模型服务连接失败（{type(cause).__name__}）。', retryable=True)


def _quota_exhausted(response):
    try:
        body = response.json()
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    error = body.get('error') or body
    if not isinstance(error, dict):
        return False
    text = ' '.join(str(error.get(k, '')) for k in ('code', 'type', 'message')).lower()
    return any(term in text for term in (
        'insufficient_quota', 'insufficient_balance', 'quota_exhausted', 'quota exceeded',
        'exceeded your current quota', 'billing_hard_limit', 'arrearage', 'freequotaonly',
        'invalid_api_key', '余额不足', '额度不足', '额度已耗尽', '欠费',
    ))


def prepare_vision(snapshot, completion):
    if not snapshot or not snapshot.get('id'):
        raise VisionError('当前任务没有可用的视觉模型。')
    config = AiModelConfig.objects.filter(pk=snapshot['id'], is_enabled=True).first()
    # Only the runner consumes the step deadline. Changing it applies to the next claim.
    pinned_model = {k: v for k, v in snapshot.items() if k != 'step_timeout_seconds'}
    current = _snapshot(config) if config else None
    if current and snapshot.get('midscene_defaults'):
        current = midscene_defaults(current)
    if current != pinned_model:
        raise VisionError('任务使用的模型已停用或配置已更改，请核对后重跑。')
    if not isinstance(completion, dict) or completion.get('model') != config.model_name:
        raise VisionError('模型与执行任务不匹配。')
    payload = {'model': config.model_name, 'stream': False, 'messages': _messages(completion.get('messages'))}
    if snapshot.get('midscene_defaults'):
        if isinstance(completion.get('enable_thinking'), bool):
            payload['enable_thinking'] = completion['enable_thinking']
    elif snapshot['family'] in ('qwen3', 'qwen3-vl', 'qwen4'):
        payload['enable_thinking'] = False
    if completion.get('response_format') == {'type': 'json_object'}:
        payload['response_format'] = {'type': 'json_object'}
    for key in ('temperature', 'top_p', 'max_tokens', 'max_completion_tokens'):
        if type(completion.get(key)) in (float, int):
            payload[key] = completion[key]
    return config, payload, _key(config)


def parse_vision(response):
    if response.status_code in (401, 403):
        raise VisionError('视觉模型鉴权失败，请检查平台模型的 API Key 和调用权限。')
    if response.status_code == 429:
        if _quota_exhausted(response):
            raise VisionError('视觉模型额度或账户受限（HTTP 429），请检查账户和 API Key。')
        raise VisionError('视觉模型触发临时限流（HTTP 429）。', retryable=True)
    if response.status_code != 200:
        raise VisionError(
            f'视觉模型调用失败（HTTP {response.status_code}），请检查模型标识、服务地址和图像输入能力。',
            retryable=response.status_code == 408 or response.status_code >= 500,
        )
    content = response.json()['choices'][0]['message']['content']
    if not isinstance(content, str) or not content.strip():
        raise VisionError('视觉模型未返回有效内容。')
    return content


def vision_completion(snapshot, completion):
    config, payload, key = prepare_vision(snapshot, completion)
    pinned_model = snapshot
    try:
        response = requests.post(
            f'{config.endpoint.rstrip("/")}/chat/completions',
            headers={'Authorization': f'Bearer {key}'},
            json=payload, timeout=pinned_model['timeout_seconds'], allow_redirects=False,
        )
        content = parse_vision(response)
    except requests.Timeout as exc:
        phase = '等待服务'
        if isinstance(exc, requests.ConnectTimeout):
            phase = '建立连接'
        elif isinstance(exc, requests.ReadTimeout):
            phase = '读取响应'
        raise VisionError(f'视觉模型单次请求超时（{pinned_model["timeout_seconds"]} 秒），{phase}超时。',
                          retryable=True) from None
    except requests.exceptions.JSONDecodeError:
        raise VisionError('视觉模型响应不是有效的 JSON。') from None
    except requests.RequestException as exc:
        raise _connection_failure(exc) from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise VisionError('模型响应不符合 OpenAI Chat Completions 格式。') from None
    return {'model': config.model_name, 'choices': [{'index': 0, 'finish_reason': 'stop',
            'message': {'role': 'assistant', 'content': content}}]}
