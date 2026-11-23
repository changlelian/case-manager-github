"""External test-case activity notifications and their system-wide preferences."""

import json
import logging
from collections import Counter, defaultdict

import requests
from django.conf import settings

from system_settings.models import SystemSetting

logger = logging.getLogger(__name__)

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
PREFERENCES_KEY = 'notification_event_preferences'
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


def _send_case_notification(user, event, *, case=None, cases=None, project=None, version=None,
                            old_status=None, new_status=None, assignees=None, comment=None,
                            single_delete=False):
    if event not in EVENT_LABELS and event not in ALWAYS_ENABLED_EVENTS:
        raise ValueError(f'Unsupported notification event: {event}')
    if event in EVENT_LABELS and not notification_preferences()[event]:
        return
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
    urls = dict(SystemSetting.objects.filter(
        key__in=('wecom_webhook', 'feishu_webhook')
    ).values_list('key', 'value'))
    for channel, key in (('wecom', 'wecom_webhook'), ('feishu', 'feishu_webhook')):
        url = urls.get(key, '').strip()
        if not url:
            continue
        if channel == 'wecom':
            payload = {'msgtype': 'markdown', 'markdown': {'content': f'**测试用例平台通知 · {event_label}**\n{content}'}}
        else:
            payload = {
                'msg_type': 'interactive',
                'card': {
                    'header': {'template': 'blue', 'title': {
                        'tag': 'plain_text', 'content': f'测试用例平台通知｜{event_label}',
                    }},
                    'elements': [{'tag': 'div', 'text': {'tag': 'lark_md', 'content': content}}],
                },
            }
        try:
            response = requests.post(url, json=payload, timeout=2)
            response.raise_for_status()
            result = response.json()
            code = result.get('code') if channel == 'feishu' else result.get('errcode')
            if code != 0:
                logger.warning('%s notification rejected: %s', channel, result)
        except (requests.RequestException, ValueError) as error:
            logger.warning('Failed to send %s notification: %s', channel, error)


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
