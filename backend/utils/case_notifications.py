"""Test-case activity notifications and their delivery preferences."""

import json
import logging
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from uuid import uuid4

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from notifications.models import Notification
from system_settings.models import SystemSetting
from utils.notification_webhooks import (
    WEBHOOK_SETTINGS, validate_webhook_url, webhook_payload, webhook_result_code,
)

logger = logging.getLogger(__name__)
_webhook_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix='case-webhooks')

EVENT_LABELS = {
    'status': '执行状态',
    'edit': '用例编辑',
    'import': '批量导入',
    'delete': '用例删除',
    'assign': '用例分配',
    'comment': '成员备注',
    'export': '用例导出',
}
ALWAYS_ENABLED_EVENTS = {'create': '用例创建'}
DEVICE_EVENTS = {**EVENT_LABELS, **ALWAYS_ENABLED_EVENTS}
NOTIFICATION_DEVICES = (*WEBHOOK_SETTINGS, 'platform')
PREFERENCES_KEY = 'notification_event_preferences'
NOTIFICATION_ROUTES_KEY = 'notification_channel_routes'
DEVICE_LABELS = {'wecom': '企业微信', 'dingtalk': '钉钉', 'feishu': '飞书', 'platform': '平台'}
STATUS_LABELS = {
    'pending': 'PEND-待执行',
    'pass': 'PASS-通过',
    'fail': 'FAIL-失败',
    'na': 'N/A-待确定',
}


def notification_preferences():
    """Missing/new event keys remain enabled for existing installations."""
    defaults = {key: True for key in EVENT_LABELS}
    raw = SystemSetting.objects.filter(key=PREFERENCES_KEY).values_list('value', flat=True).first()
    if not raw:
        return defaults
    try:
        saved = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning('Invalid notification preferences; using defaults')
        return defaults
    if not isinstance(saved, dict):
        return defaults
    return {key: saved.get(key) if isinstance(saved.get(key), bool) else True for key in EVENT_LABELS}


def save_notification_preferences(values):
    if not isinstance(values, dict) or set(values) != set(EVENT_LABELS):
        raise ValueError('必须提交全部七类通知开关')
    if any(not isinstance(value, bool) for value in values.values()):
        raise ValueError('通知开关必须为布尔值')
    SystemSetting.objects.update_or_create(
        key=PREFERENCES_KEY,
        defaults={'value': json.dumps(values, ensure_ascii=False)},
    )
    return values


def _device_events_key(device):
    return f'notification_events_{device}'


def _device_config(device, value):
    default = list(DEVICE_EVENTS) if device in ('wecom', 'feishu') else []
    try:
        saved = json.loads(value) if value is not None else default
    except (TypeError, ValueError):
        saved = default
    # Older installations stored just the event list.
    if not isinstance(saved, dict):
        saved = {'events': saved}
    events = saved.get('events')
    events = [event for event in DEVICE_EVENTS if event in events] if isinstance(events, list) else default
    names = saved.get('names')
    return {
        'events': events,
        'names': {
            event: names[event]
            for event in events
            if isinstance(names, dict) and isinstance(names.get(event), str) and names[event].strip()
        },
    }


def notification_devices():
    keys = [*WEBHOOK_SETTINGS.values(), *(_device_events_key(device) for device in NOTIFICATION_DEVICES)]
    saved = dict(SystemSetting.objects.filter(key__in=keys).values_list('key', 'value'))
    return {
        device: {
            **_device_config(device, saved.get(_device_events_key(device))),
            'webhook': saved.get(WEBHOOK_SETTINGS.get(device), '').strip(),
        }
        for device in NOTIFICATION_DEVICES
    }


def notification_device_status(devices=None):
    if devices is None:
        devices = notification_devices()
    return {
        device: {
            'events': config['events'],
            'names': config['names'],
            'configured': device == 'platform' or bool(config['webhook']),
        }
        for device, config in devices.items()
    }


@transaction.atomic
def save_notification_device(data):
    device = data.get('device')
    events = data.get('events')
    mode = data.get('mode', 'replace')
    if device not in NOTIFICATION_DEVICES:
        raise ValueError('请选择有效的通知设备')
    if not isinstance(events, list) or any(not isinstance(event, str) or event not in DEVICE_EVENTS for event in events):
        raise ValueError('请选择有效的通知类型')
    if mode not in ('add', 'replace') or (mode == 'add' and not events):
        raise ValueError('请至少添加一种通知类型')
    names = data.get('names', {})
    if not isinstance(names, dict) or any(
        event not in events
        or not isinstance(name, str)
        or len(name.strip()) > 60
        or len(name.strip().splitlines()) > 1
        for event, name in names.items()
    ):
        raise ValueError('通知名称必须对应所选类型，且不能超过 60 个字符或包含换行')
    webhook = None
    if 'webhook_url' in data:
        if device not in WEBHOOK_SETTINGS:
            raise ValueError('平台通知无需 Webhook 地址')
        webhook = validate_webhook_url(device, data['webhook_url'])

    key = _device_events_key(device)
    setting, _ = SystemSetting.objects.select_for_update().get_or_create(
        key=key, defaults={'value': json.dumps(_device_config(device, None))},
    )
    previous = _device_config(device, setting.value)
    selected = set(events)
    if mode == 'add':
        selected.update(previous['events'])
    saved_names = {event: name for event, name in previous['names'].items() if event in selected}
    for event, name in names.items():
        if mode == 'add' and event in previous['events']:
            continue
        if name.strip():
            saved_names[event] = name.strip()
        else:
            saved_names.pop(event, None)
    setting.value = json.dumps({
        'events': [event for event in DEVICE_EVENTS if event in selected],
        'names': saved_names,
    }, ensure_ascii=False)
    setting.save(update_fields=['value', 'updated_at'])
    if webhook is not None:
        SystemSetting.objects.update_or_create(key=WEBHOOK_SETTINGS[device], defaults={'value': webhook})
    return notification_device_status()


def _legacy_notification_routes():
    routes = {}
    for device, config in notification_devices().items():
        groups = defaultdict(list)
        for event in config['events']:
            groups[config['names'].get(event, '')].append(event)
        routes[f'legacy-{device}'] = {
            'device': device,
            'name': f'{DEVICE_LABELS[device]}通知',
            'events': groups.pop('', []),
            'webhook': config['webhook'],
        }
        for name, events in groups.items():
            routes[f'legacy-{device}-{events[0]}'] = {
                'device': device, 'name': name, 'events': events, 'webhook': config['webhook'],
            }
    return routes


def _read_route_overrides(raw):
    try:
        saved = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _merge_notification_routes(overrides):
    routes = _legacy_notification_routes()
    for route_id, override in overrides.items():
        if isinstance(override, dict) and (route_id in routes or 'device' in override):
            routes[route_id] = {'webhook': '', **routes.get(route_id, {}), **override}
    preferences = notification_preferences()
    for config in routes.values():
        # Preserve the effective selections of configurations saved before per-channel switches.
        if not config.get('events_managed_per_route'):
            config['events'] = [event for event in config['events'] if preferences.get(event, True)]
    return routes


def notification_routes():
    raw = SystemSetting.objects.filter(key=NOTIFICATION_ROUTES_KEY).values_list('value', flat=True).first()
    return _merge_notification_routes(_read_route_overrides(raw))


def notification_route_status(routes=None):
    if routes is None:
        routes = notification_routes()
    return [
        {
            'id': route_id,
            'device': config['device'],
            'name': config['name'],
            'events': config['events'],
            'configured': config['device'] == 'platform' or bool(config['webhook']),
            'enabled': config.get('enabled', True),
        }
        for route_id, config in routes.items()
    ]


@transaction.atomic
def save_notification_route(data):
    route_id = data.get('id')
    device = data.get('device')
    name = data.get('name', '')
    events = data.get('events')
    if route_id is not None and not isinstance(route_id, str):
        raise ValueError('通知配置编号无效')
    if device not in NOTIFICATION_DEVICES:
        raise ValueError('请选择有效的通知设备')
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60 or len(name.strip().splitlines()) != 1:
        raise ValueError('请填写 1 至 60 个字符的通知名称')
    if not isinstance(events, list) or any(not isinstance(event, str) or event not in DEVICE_EVENTS for event in events):
        raise ValueError('请选择有效的通知类型')
    if route_id is None and not events:
        raise ValueError('请至少添加一种通知类型')
    webhook = None
    if 'webhook_url' in data:
        if device not in WEBHOOK_SETTINGS:
            raise ValueError('平台通知无需 Webhook 地址')
        webhook = validate_webhook_url(device, data['webhook_url'])

    setting, _ = SystemSetting.objects.select_for_update().get_or_create(
        key=NOTIFICATION_ROUTES_KEY, defaults={'value': '{}'},
    )
    overrides = _read_route_overrides(setting.value)
    routes = _merge_notification_routes(overrides)
    if route_id is not None and (route_id not in routes or routes[route_id]['device'] != device):
        raise ValueError('通知配置不存在或通知设备已变更')
    name = name.strip()
    if any(
        existing_id != route_id and route['device'] == device and route['name'].casefold() == name.casefold()
        for existing_id, route in routes.items()
    ):
        raise ValueError('同一种通知设备已使用该名称，请换一个名称')
    route_id = route_id or uuid4().hex
    updated = {
        **overrides.get(route_id, {}),
        'device': device,
        'name': name,
        'events': [event for event in DEVICE_EVENTS if event in events],
        'events_managed_per_route': True,
    }
    if webhook is not None:
        updated['webhook'] = webhook
    overrides[route_id] = updated
    setting.value = json.dumps(overrides, ensure_ascii=False)
    setting.save(update_fields=['value', 'updated_at'])
    return notification_route_status(_merge_notification_routes(overrides))


@transaction.atomic
def set_notification_route_enabled(route_id, enabled):
    if not isinstance(route_id, str) or not isinstance(enabled, bool):
        raise ValueError('请选择通知渠道并提交有效的启用状态')
    setting, _ = SystemSetting.objects.select_for_update().get_or_create(
        key=NOTIFICATION_ROUTES_KEY, defaults={'value': '{}'},
    )
    overrides = _read_route_overrides(setting.value)
    route = _merge_notification_routes(overrides).get(route_id)
    if route is None:
        raise ValueError('通知配置不存在')
    if enabled and route['device'] != 'platform' and not route['webhook']:
        raise ValueError('请先配置 Webhook 地址')
    overrides[route_id] = {**overrides.get(route_id, {}), 'enabled': enabled}
    setting.value = json.dumps(overrides, ensure_ascii=False)
    setting.save(update_fields=['value', 'updated_at'])
    return {'id': route_id, 'enabled': enabled}


def _escape(value):
    """Keep user-controlled values from changing robot Markdown or link syntax."""
    text = ' '.join(str(value if value is not None else '').split())
    for char in ('\\', '[', ']', '(', ')', '*', '_', '`'):
        text = text.replace(char, '\\' + char)
    return text


def _bracket(value):
    return f'[{_escape(value)}]'


def _scope(project, version):
    if version:
        return f'{_escape(project.name)} · {_escape(version.get_category_display())} · {_escape(version.name)}'
    return f'{_escape(project.name)} · 未关联版本'


def _case_link(case, *, deleted=False):
    root = settings.FRONTEND_URL.rstrip('/')
    path = '/recycle-bin' if deleted else f'/testcases/{case.pk}'
    return f'[[{case.pk}]({root}{path})]'


def _module_counts(cases):
    counts = Counter(case.module or '未分类' for case in cases)
    return _bracket('、'.join(f'{name}（共 {count} 条）' for name, count in sorted(counts.items())))


def _body(event, *, case=None, cases=None, old_status=None, new_status=None,
          assignees=None, comment=None, single_delete=False):
    if event == 'create':
        return (
            f'创建了 ID 为 {_case_link(case)}、模块名称为 {_bracket(case.module or "未分类")}、'
            f'用例标题为 {_bracket(case.title)} 的测试用例。'
        )
    if event == 'status':
        return (
            f'将 ID 为 {_case_link(case)}、模块名称为 {_bracket(case.module or "未分类")} '
            f'的测试用例执行状态由 {_bracket(STATUS_LABELS.get(old_status, old_status))} '
            f'修改为 {_bracket(STATUS_LABELS.get(new_status, new_status))}。'
        )
    if event == 'edit':
        return f'编辑了 ID 为 {_case_link(case)}、模块名称为 {_bracket(case.module or "未分类")} 的测试用例。'
    if event == 'delete' and single_delete:
        return f'删除了 ID 为 {_case_link(case, deleted=True)}、模块名称为 {_bracket(case.module or "未分类")} 的测试用例。'
    if event in ('import', 'delete', 'export'):
        verb = {'import': '批量导入了', 'delete': '批量删除了', 'export': '批量导出了'}[event]
        return f'{verb}模块名称为 {_module_counts(cases)} 的测试用例。'
    if event == 'assign':
        names = '、'.join(_escape(user.first_name or user.username) for user in assignees)
        return f'将本版本测试用例 {_bracket(f"{len(cases)} 条")} 分配给 [{names}]。'
    if event == 'comment':
        return (
            f'备注了 ID 为 {_case_link(case)}、用例标题为 {_bracket(case.title)} '
            f'的测试用例。备注内容：{_bracket(comment)}'
        )
    raise ValueError(f'Unsupported notification event: {event}')


def send_case_notification(user, event, *, case=None, cases=None, project=None, version=None,
                           old_status=None, new_status=None, assignees=None, comment=None,
                           single_delete=False):
    """Send one scoped event without letting delivery failures break the case operation."""
    try:
        _send_case_notification(
            user, event, case=case, cases=cases, project=project, version=version,
            old_status=old_status, new_status=new_status, assignees=assignees,
            comment=comment, single_delete=single_delete,
        )
    except Exception:
        logger.exception('Failed to prepare or send %s notification', event)


def _send_platform_notification(user, event, label, project, version, case, cases, assignees):
    excluded = {user.pk}
    if event == 'assign':
        excluded.update(assignee.pk for assignee in (assignees or []))
    elif event == 'create' and case and case.assigned_to_id:
        excluded.add(case.assigned_to_id)
    recipients = get_user_model().objects.filter(
        Q(pk=project.owner_id) | Q(joined_projects=project),
        is_active=True,
    ).exclude(pk__in=excluded).distinct().values_list('pk', flat=True)

    scope = f'{project.name} · {version.name}' if version else project.name
    actor = user.first_name or user.username
    summary = f'测试用例 #{case.pk} · {case.title}' if case else f'涉及 {len(cases)} 条测试用例'
    path = f'/projects/{project.pk}/testcases'
    if version:
        path += '?' + urlencode({'version': version.pk, 'library': version.category})
    if case and event != 'delete':
        path = f'/testcases/{case.pk}'
    Notification.objects.bulk_create([
        Notification(
            recipient_id=recipient_id,
            title=f'{label} · {project.name}',
            message=f'[{scope}] {actor} · {summary}',
            link=path,
        )
        for recipient_id in recipients
    ])


def _deliver_webhooks(deliveries):
    for channel, url, payload in deliveries:
        try:
            response = requests.post(url, json=payload, timeout=2, allow_redirects=False)
            response.raise_for_status()
            if webhook_result_code(channel, response.json()) != 0:
                logger.warning('%s notification rejected', channel)
        except (requests.RequestException, ValueError):
            logger.warning('Failed to send %s notification', channel)
        except Exception:
            logger.exception('Unexpected error sending %s notification', channel)


def _send_case_notification(user, event, *, case=None, cases=None, project=None, version=None,
                            old_status=None, new_status=None, assignees=None, comment=None,
                            single_delete=False):
    if event not in EVENT_LABELS and event not in ALWAYS_ENABLED_EVENTS:
        raise ValueError(f'Unsupported notification event: {event}')
    event_label = EVENT_LABELS.get(event, ALWAYS_ENABLED_EVENTS.get(event))
    if case is not None:
        project = project or case.project
        version = version if version is not None else case.version
    if project is None:
        raise ValueError('A project is required')
    body = _body(
        event, case=case, cases=cases, old_status=old_status, new_status=new_status,
        assignees=assignees, comment=comment, single_delete=single_delete,
    )
    actor = _bracket(user.first_name or user.username)
    content = f'**[{_scope(project, version)}]**\n用户 {actor} {body}'
    platform_enabled = False
    destinations = set()
    deliveries = []
    for config in notification_routes().values():
        if not config.get('enabled', True):
            continue
        channel = config['device']
        if channel == 'platform':
            platform_enabled |= event in config['events']
            continue
        if not config['webhook'] or event not in config['events']:
            continue
        try:
            url = validate_webhook_url(channel, config['webhook'])
            destination = (channel, url)
            if destination in destinations:
                continue
            destinations.add(destination)
            payload = webhook_payload(
                channel, f'测试用例平台通知 · {event_label}', content,
                feishu_title=f'测试用例平台通知｜{event_label}',
            )
            deliveries.append((channel, url, payload))
        except ValueError:
            logger.warning('Invalid %s notification configuration', channel)
    if event == 'comment' and deliveries:
        transaction.on_commit(
            lambda: _webhook_executor.submit(_deliver_webhooks, deliveries), robust=True,
        )
    else:
        _deliver_webhooks(deliveries)
    if platform_enabled:
        _send_platform_notification(user, event, event_label, project, version, case, cases, assignees)


def send_grouped_case_notification(user, event, cases):
    """One notification per project/library/version, with module totals inside that scope."""
    groups = defaultdict(list)
    for case in cases:
        groups[(case.project_id, case.version_id)].append(case)
    for group in groups.values():
        first = group[0]
        send_case_notification(
            user, event, project=first.project, version=first.version, cases=group,
        )
