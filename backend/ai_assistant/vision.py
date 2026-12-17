"""OpenAI-compatible vision calls made by the platform for Midscene tasks."""
import hashlib
import json
import re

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


def vision_completion(snapshot, completion):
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
    try:
        response = requests.post(
            f'{config.endpoint.rstrip("/")}/chat/completions',
            headers={'Authorization': f'Bearer {_key(config)}'},
            json=payload, timeout=pinned_model['timeout_seconds'], allow_redirects=False,
        )
        if response.status_code in (401, 403):
            raise VisionError('视觉模型鉴权失败，请检查平台模型的 API Key 和调用权限。')
        if response.status_code == 429:
            raise VisionError('视觉模型请求过于频繁或额度不足，请稍后重试。')
        if response.status_code != 200:
            raise VisionError(f'视觉模型调用失败（HTTP {response.status_code}），请检查模型标识、服务地址和图像输入能力。')
        content = response.json()['choices'][0]['message']['content']
        if not isinstance(content, str) or not content.strip():
            raise VisionError('视觉模型未返回有效内容。')
    except requests.Timeout:
        raise VisionError(f'视觉模型单次请求超时（{pinned_model["timeout_seconds"]} 秒）。请检查模型服务。') from None
    except requests.RequestException:
        raise VisionError('无法连接视觉模型服务，请检查平台的模型服务地址。') from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise VisionError('模型响应不符合 OpenAI Chat Completions 格式。') from None
    return {'model': config.model_name, 'choices': [{'index': 0, 'finish_reason': 'stop',
            'message': {'role': 'assistant', 'content': content}}]}
