"""Bounded, read-only data projections for the global AI assistant.

Every handler starts from an access-scoped queryset and hand-projects only the
small fields that may be used in a later model prompt.  Do not expand these
projections with model serialization or unrestricted ``values()`` calls.
"""

from collections.abc import Mapping
import re

from django.db.models import Count, Q

from projects.models import Version

from .assistant_access import (
    accessible_activity_logs,
    accessible_ai_models,
    accessible_notifications,
    accessible_projects,
    accessible_system_settings,
    accessible_test_case_logs,
    accessible_test_cases_for_agent,
    accessible_users,
    accessible_versions,
    has_ai_read_access,
    is_admin,
)
from .assistant_contracts import AiAssistantPlanError, TOOL_ARGUMENT_SERIALIZERS


TOOL_RESULT_LIMIT = 20
SOURCE_LIMIT = 20
EXECUTION_SCOPE_PROJECT_LIMIT = 10
EXECUTION_SCOPE_VERSION_LIMIT = 10

_STATUS_VALUES = ('pass', 'fail', 'na', 'pending')
_NOTIFICATION_SETTING_KEYS = {
    'feishu': 'feishu_webhook',
    'wecom': 'wecom_webhook',
}
_SOURCE_LABELS = {
    'test_case': '测试用例',
    'execution': '测试执行',
    'project': '项目',
    'version': '版本',
    'activity_log': '操作日志',
    'user': '用户',
    'notification_setting': '通知配置',
    'ai_model': 'AI 模型',
}


def _source(kind, object_id):
    """Return a fixed-label source reference without exposing object content."""
    if kind not in _SOURCE_LABELS or not isinstance(object_id, int) or object_id < 1:
        raise AiAssistantPlanError('Invalid tool source.')
    return {
        'kind': kind,
        'id': object_id,
        'label': f'{_SOURCE_LABELS[kind]} #{object_id}',
    }


def _sources(kind_and_ids):
    """Deduplicate and cap source references before any provider call."""
    seen = set()
    sources = []
    for kind, object_id in kind_and_ids:
        marker = (kind, object_id)
        if marker in seen:
            continue
        seen.add(marker)
        sources.append(_source(kind, object_id))
        if len(sources) >= SOURCE_LIMIT:
            break
    return sources


def _result(tool, basis, records, metrics, sources):
    """Keep every handler result bounded and shaped for safe prompt inclusion."""
    return {
        'tool': tool,
        'basis': basis,
        'records': list(records)[:TOOL_RESULT_LIMIT],
        'metrics': metrics,
        'sources': list(sources)[:SOURCE_LIMIT],
    }


def _entity(object_id, name):
    if object_id is None:
        return None
    return {'id': object_id, 'name': name or ''}


def _user(object_id, username):
    if object_id is None:
        return None
    return {'id': object_id, 'username': username or ''}


def _iso(value):
    return value.isoformat() if value is not None else None


def _normalize_arguments(tool_name, arguments):
    serializer_class = TOOL_ARGUMENT_SERIALIZERS.get(tool_name)
    if serializer_class is None:
        raise AiAssistantPlanError('Unsupported AI query tool.')
    if not isinstance(arguments, Mapping):
        raise AiAssistantPlanError('Invalid AI query tool arguments.')
    serializer = serializer_class(data=dict(arguments))
    if not serializer.is_valid():
        # Provider-directed arguments must not influence an error response or
        # logs with arbitrary contents.
        raise AiAssistantPlanError('Invalid AI query tool arguments.')
    return serializer.validated_data


def execute_tool(user, tool_name, arguments):
    """Revalidate and execute one fixed read-only handler.

    This remains defensive even when calls were already validated as part of
    the model plan: no direct caller can introduce an unbounded filter.
    """
    handler = TOOL_HANDLERS.get(tool_name)
    if handler is None:
        raise AiAssistantPlanError('Unsupported AI query tool.')
    return handler(user, _normalize_arguments(tool_name, arguments))


def search_test_cases(user, arguments):
    queryset = accessible_test_cases_for_agent(user)
    if query := arguments.get('query'):
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(module__icontains=query)
            | Q(test_item__icontains=query)
        )
    for key in ('project_id', 'version_id', 'test_case_id', 'status'):
        if key in arguments:
            lookup = 'id' if key == 'test_case_id' else key
            queryset = queryset.filter(**{lookup: arguments[key]})

    total = queryset.count()
    rows = queryset.values(
        'id', 'title', 'project_id', 'project__name', 'version_id',
        'version__name', 'module', 'test_item', 'priority', 'type', 'status',
        'assigned_to_id', 'assigned_to__username',
    )[:arguments['limit']]
    records = [
        {
            'id': row['id'],
            'title': row['title'],
            'project': _entity(row['project_id'], row['project__name']),
            'version': _entity(row['version_id'], row['version__name']),
            'module': row['module'],
            'test_item': row['test_item'],
            'priority': row['priority'],
            'type': row['type'],
            'status': row['status'],
            'assignee': _user(row['assigned_to_id'], row['assigned_to__username']),
        }
        for row in rows
    ]
    return _result(
        'search_test_cases',
        '基于当前权限范围内的未删除测试用例标题、模块和测试项查询。',
        records,
        {'total': total, 'returned': len(records)},
        _sources(('test_case', record['id']) for record in records),
    )


def execution_summary(user, arguments):
    queryset = accessible_test_cases_for_agent(user)
    for argument_key, lookup in (
        ('project_id', 'project_id'),
        ('version_id', 'version_id'),
        ('test_case_id', 'id'),
        ('assignee_id', 'assigned_to_id'),
        ('status', 'status'),
    ):
        if argument_key in arguments:
            queryset = queryset.filter(**{lookup: arguments[argument_key]})

    aggregates = queryset.aggregate(
        total=Count('id'),
        pass_count=Count('id', filter=Q(status='pass')),
        fail_count=Count('id', filter=Q(status='fail')),
        na_count=Count('id', filter=Q(status='na')),
        pending_count=Count('id', filter=Q(status='pending')),
        assigned=Count('id', filter=Q(assigned_to__isnull=False)),
        unassigned=Count('id', filter=Q(assigned_to__isnull=True)),
    )
    group_by = arguments.get('group_by', 'status')
    group_fields = {
        'project': ('project_id', 'project__name'),
        'version': ('version_id', 'version__name'),
        'status': ('status',),
        'assignee': ('assigned_to_id', 'assigned_to__username'),
    }[group_by]
    grouped_rows = queryset.values(*group_fields).annotate(
        case_count=Count('id'),
    ).order_by(*group_fields)[:TOOL_RESULT_LIMIT]

    records = []
    for row in grouped_rows:
        if group_by == 'project':
            group = {'project': _entity(row['project_id'], row['project__name'])}
        elif group_by == 'version':
            group = {'version': _entity(row['version_id'], row['version__name'])}
        elif group_by == 'assignee':
            group = {'assignee': _user(
                row['assigned_to_id'], row['assigned_to__username'],
            )}
        else:
            group = {'status': row['status']}
        records.append({'group': group, 'case_count': row['case_count']})

    source_ids = queryset.values_list('id', flat=True)[:SOURCE_LIMIT]
    return _result(
        'execution_summary',
        '基于当前权限范围内基线库和执行库测试用例的状态和负责人汇总，不触发执行或写入。',
        records,
        {
            'total': aggregates['total'],
            'status_counts': {
                status: aggregates[f'{status}_count'] for status in _STATUS_VALUES
            },
            'assigned': aggregates['assigned'],
            'unassigned': aggregates['unassigned'],
            'group_by': group_by,
        },
        _sources(('execution', object_id) for object_id in source_ids),
    )


def version_case_counts(user, arguments):
    queryset = accessible_versions(user)
    for key in ('project_id', 'version_id', 'category'):
        lookup = 'id' if key == 'version_id' else key
        if key in arguments:
            queryset = queryset.filter(**{lookup: arguments[key]})
    accessible_test_cases = accessible_test_cases_for_agent(user)
    total_case_count = accessible_test_cases.filter(
        version__in=queryset,
    ).count()
    accessible_case_filter = Q(testcases__in=accessible_test_cases)
    rows = queryset.annotate(
        case_count=Count('testcases', filter=accessible_case_filter),
        pass_count=Count(
            'testcases',
            filter=accessible_case_filter & Q(testcases__status='pass'),
        ),
        fail_count=Count(
            'testcases',
            filter=accessible_case_filter & Q(testcases__status='fail'),
        ),
        na_count=Count(
            'testcases',
            filter=accessible_case_filter & Q(testcases__status='na'),
        ),
        pending_count=Count(
            'testcases',
            filter=accessible_case_filter & Q(testcases__status='pending'),
        ),
    ).values(
        'id', 'name', 'category', 'project_id', 'project__name', 'case_count',
        'pass_count', 'fail_count', 'na_count', 'pending_count',
    )[:TOOL_RESULT_LIMIT]
    records = [
        {
            'id': row['id'],
            'name': row['name'],
            'category': row['category'],
            'project': _entity(row['project_id'], row['project__name']),
            'case_count': row['case_count'],
            'status_counts': {
                status: row[f'{status}_count'] for status in _STATUS_VALUES
            },
        }
        for row in rows
    ]
    return _result(
        'version_case_counts',
        '基于当前权限范围内版本及其未删除测试用例的状态计数。',
        records,
        {
            'version_count': queryset.count(),
            'case_count': total_case_count,
        },
        _sources(('version', record['id']) for record in records),
    )


def operation_log_search(user, arguments):
    case_logs = accessible_test_case_logs(user)
    if query := arguments.get('query'):
        case_logs = case_logs.filter(
            Q(action__icontains=query)
            | Q(test_case__title__icontains=query)
            | Q(operator__username__icontains=query)
        )
    if 'project_id' in arguments:
        case_logs = case_logs.filter(test_case__project_id=arguments['project_id'])
    if 'test_case_id' in arguments:
        case_logs = case_logs.filter(test_case_id=arguments['test_case_id'])
    if 'action' in arguments:
        case_logs = case_logs.filter(action=arguments['action'])
    if 'since' in arguments:
        case_logs = case_logs.filter(created_at__date__gte=arguments['since'])
    if 'until' in arguments:
        case_logs = case_logs.filter(created_at__date__lte=arguments['until'])

    activity_logs = accessible_activity_logs(user)
    # A project/case filter has no safe semantic counterpart on account logs.
    if 'project_id' in arguments or 'test_case_id' in arguments:
        activity_logs = activity_logs.none()
    else:
        if query := arguments.get('query'):
            activity_logs = activity_logs.filter(
                Q(action__icontains=query) | Q(user__username__icontains=query)
            )
        if 'action' in arguments:
            activity_logs = activity_logs.filter(action=arguments['action'])
        if 'since' in arguments:
            activity_logs = activity_logs.filter(created_at__date__gte=arguments['since'])
        if 'until' in arguments:
            activity_logs = activity_logs.filter(created_at__date__lte=arguments['until'])

    events = []
    for row in case_logs.values(
        'id', 'test_case_id', 'operator_id', 'operator__username', 'action',
        'created_at',
    )[:TOOL_RESULT_LIMIT]:
        events.append((
            row['created_at'],
            {
                'kind': 'test_case_log',
                'id': row['id'],
                'created_at': _iso(row['created_at']),
                'action': row['action'],
                'operator': _user(row['operator_id'], row['operator__username']),
                'object_label': f"测试用例 #{row['test_case_id']}",
                '_source': ('test_case', row['test_case_id']),
            },
        ))
    for row in activity_logs.values(
        'id', 'user_id', 'user__username', 'action', 'created_at',
    )[:TOOL_RESULT_LIMIT]:
        events.append((
            row['created_at'],
            {
                'kind': 'activity_log',
                'id': row['id'],
                'created_at': _iso(row['created_at']),
                'action': row['action'],
                'operator': _user(row['user_id'], row['user__username']),
                'object_label': f"用户 {row['user__username'] or row['user_id']}",
                '_source': ('activity_log', row['id']),
            },
        ))
    events.sort(key=lambda event: event[0], reverse=True)
    selected_events = events[:arguments['limit']]
    source_values = [event[1].pop('_source') for event in selected_events]
    records = [event[1] for event in selected_events]
    return _result(
        'operation_log_search',
        '基于可访问用例日志和当前用户可见操作日志的时间排序结果；不包含日志正文、详情或 IP。',
        records,
        {
            'returned': len(records),
            'test_case_log_count': sum(
                record['kind'] == 'test_case_log' for record in records
            ),
            'activity_log_count': sum(
                record['kind'] == 'activity_log' for record in records
            ),
        },
        _sources(source_values),
    )


def people_summary(user, arguments):
    queryset = accessible_users(user)
    for key in ('role', 'department_id', 'is_active'):
        if key in arguments:
            queryset = queryset.filter(**{key: arguments[key]})
    total = queryset.count()
    rows = queryset.values(
        'id', 'username', 'first_name', 'last_name', 'role', 'department_id',
        'department__name', 'is_active',
    )[:arguments['limit']]
    records = [
        {
            'id': row['id'],
            'username': row['username'],
            'first_name': row['first_name'],
            'last_name': row['last_name'],
            'role': row['role'],
            'department': _entity(row['department_id'], row['department__name']),
            'is_active': row['is_active'],
        }
        for row in rows
    ]
    return _result(
        'people_summary',
        '仅管理员可查询的用户基础资料汇总，不包含邮箱、密码或认证字段。',
        records,
        {'total': total, 'returned': len(records)},
        _sources(('user', record['id']) for record in records),
    )


def project_summary(user, arguments):
    queryset = accessible_projects(user)
    for key in ('project_id', 'status'):
        lookup = 'id' if key == 'project_id' else key
        if key in arguments:
            queryset = queryset.filter(**{lookup: arguments[key]})
    total = queryset.count()
    rows = queryset.annotate(
        member_count=Count('members', distinct=True),
        version_count=Count('versions', distinct=True),
    ).values(
        'id', 'name', 'code', 'department_id', 'department__name', 'owner_id',
        'owner__username', 'status', 'member_count', 'version_count',
    )[:arguments['limit']]
    records = [
        {
            'id': row['id'],
            'name': row['name'],
            'code': row['code'],
            'department': _entity(row['department_id'], row['department__name']),
            'owner': _user(row['owner_id'], row['owner__username']),
            'status': row['status'],
            'member_count': row['member_count'],
            'version_count': row['version_count'],
        }
        for row in rows
    ]
    return _result(
        'project_summary',
        '基于当前权限范围内项目的基础属性、成员数和版本数汇总。',
        records,
        {'total': total, 'returned': len(records)},
        _sources(('project', record['id']) for record in records),
    )


def notification_summary(user, arguments):
    records = []
    sources = []
    metrics = {
        'include_user_notifications': arguments['include_user_notifications'],
    }
    if arguments['include_user_notifications']:
        notifications = accessible_notifications(user)
        metrics.update({
            'notification_count': notifications.count(),
            'unread_count': notifications.filter(is_read=False).count(),
        })
    if has_ai_read_access(user) and is_admin(user):
        settings = accessible_system_settings(user).filter(
            key__in=_NOTIFICATION_SETTING_KEYS.values(),
        ).values('id', 'key')
        settings_by_key = {row['key']: row['id'] for row in settings}
        for channel, key in sorted(_NOTIFICATION_SETTING_KEYS.items()):
            # This is intentionally an existence condition in the database,
            # not a projection of SystemSetting.value into Python or output.
            configured = accessible_system_settings(user).filter(
                key=key,
            ).exclude(value='').exists()
            records.append({'channel': channel, 'configured': configured})
            if setting_id := settings_by_key.get(key):
                sources.append(('notification_setting', setting_id))
    return _result(
        'notification_summary',
        '汇总当前用户自己的通知数量；管理员可查看通知渠道是否已配置，不读取配置值。',
        records,
        metrics,
        _sources(sources),
    )


def ai_model_summary(user, arguments):
    queryset = accessible_ai_models(user)
    for key, field in (('enabled', 'is_enabled'), ('current_only', 'is_current')):
        if key in arguments:
            queryset = queryset.filter(**{field: arguments[key]})
    total = queryset.count()
    rows = queryset.order_by('-is_current', 'name').values(
        'id', 'name', 'model_name', 'timeout_seconds', 'is_enabled', 'is_current',
    )[:TOOL_RESULT_LIMIT]
    records = [
        {
            'id': row['id'],
            'name': row['name'],
            'model_name': row['model_name'],
            'enabled': row['is_enabled'],
            'current': row['is_current'],
            'timeout_seconds': row['timeout_seconds'],
        }
        for row in rows
    ]
    return _result(
        'ai_model_summary',
        '仅管理员可查看 AI 模型启用状态和超时配置摘要，不包含地址或密钥。',
        records,
        {'total': total, 'returned': len(records)},
        _sources(('ai_model', record['id']) for record in records),
    )


def execution_scope_options(user, arguments):
    """Return only bounded baseline and execution-library scope selectors."""
    queryset = accessible_versions(user)
    project_count = queryset.order_by().values('project_id').distinct().count()
    project_rows = queryset.order_by().values(
        'project_id', 'project__name', 'project__code',
    ).distinct().order_by('project_id')[:EXECUTION_SCOPE_PROJECT_LIMIT]

    records = []
    source_values = []
    for project_row in project_rows:
        project_id = project_row['project_id']
        versions = list(queryset.filter(project_id=project_id).order_by('id').values(
            'id', 'name', 'category',
        )[:EXECUTION_SCOPE_VERSION_LIMIT])
        records.append({
            'project': {
                'id': project_id,
                'name': project_row['project__name'],
                'code': project_row['project__code'],
            },
            'versions': [{
                'id': version['id'],
                'name': version['name'],
                'library_type': Version.Category(version['category']).label,
            } for version in versions],
        })
        source_values.append(('project', project_id))
        source_values.extend(('version', version['id']) for version in versions)

    return _result(
        'execution_scope_options',
        '基于当前权限范围内基线库和执行库项目及版本的受限列表，不包含用例正文或执行明细。',
        records,
        {
            'project_count': project_count,
            'returned_project_count': len(records),
            'truncated': project_count > len(records),
            'version_limit_per_project': EXECUTION_SCOPE_VERSION_LIMIT,
        },
        _sources(source_values),
    )


def _normalize_execution_scope_name(value):
    """Normalize names for a narrow, whitespace-insensitive scope match."""
    return re.sub(r'\s+', '', str(value or '')).casefold()


def semantic_execution_scope_candidates(user, question):
    """Return bounded accessible scope metadata that the planner may choose from."""
    normalized_question = _normalize_execution_scope_name(question)
    if not normalized_question:
        return []

    queryset = accessible_versions(user)
    project_rows = queryset.order_by().values(
        'project_id', 'project__name',
    ).distinct().order_by('project_id')[:EXECUTION_SCOPE_PROJECT_LIMIT]
    candidates = []
    for project_row in project_rows:
        project_name = project_row['project__name']
        normalized_project_name = _normalize_execution_scope_name(project_name)
        versions = queryset.filter(project_id=project_row['project_id']).order_by(
            'id',
        ).values('id', 'name', 'category')[:EXECUTION_SCOPE_VERSION_LIMIT]
        for version in versions:
            normalized_version_name = _normalize_execution_scope_name(version['name'])
            if not (
                normalized_project_name
                and normalized_version_name
                and normalized_project_name in normalized_question
                and normalized_version_name in normalized_question
            ):
                continue
            candidates.append({
                'project_id': project_row['project_id'],
                'project_name': project_name,
                'version_id': version['id'],
                'version_name': version['name'],
                'library_type': Version.Category(version['category']).label,
            })
    return candidates


def resolve_named_execution_scope(user, question):
    """Return IDs only when one accessible project/version pair matches."""
    normalized_question = _normalize_execution_scope_name(question)
    if not normalized_question:
        return None

    matches = []
    rows = accessible_versions(user).values(
        'project_id', 'project__name', 'id', 'name',
    )
    for row in rows:
        project_name = _normalize_execution_scope_name(row['project__name'])
        version_name = _normalize_execution_scope_name(row['name'])
        if (
            project_name
            and version_name
            and project_name in normalized_question
            and version_name in normalized_question
        ):
            matches.append({
                'project_id': row['project_id'],
                'version_id': row['id'],
            })
            if len(matches) > 1:
                return None
    return matches[0] if matches else None


TOOL_HANDLERS = {
    'search_test_cases': search_test_cases,
    'execution_summary': execution_summary,
    'version_case_counts': version_case_counts,
    'operation_log_search': operation_log_search,
    'people_summary': people_summary,
    'project_summary': project_summary,
    'notification_summary': notification_summary,
    'ai_model_summary': ai_model_summary,
    'execution_scope_options': execution_scope_options,
}
