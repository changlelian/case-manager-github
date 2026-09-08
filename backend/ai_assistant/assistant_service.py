"""Two-phase, read-only orchestration for the global AI assistant.

The planner sees only a question, an optional object identifier, and static
tool contracts.  It cannot receive page content or database rows.  Database
results are fetched locally by bounded tool handlers, then projected into a
separate answer request.
"""

import json
import re
from collections.abc import Mapping

import requests
from django.core.exceptions import ImproperlyConfigured

from .assistant_access import accessible_test_cases_for_agent, has_ai_read_access
from .assistant_contracts import (
    AiAssistantFocusSerializer,
    AiAssistantPlanError,
    AiAssistantSourceSerializer,
    AiAssistantToolPlanSerializer,
)
from .assistant_tools import SOURCE_LIMIT, TOOL_RESULT_LIMIT, execute_tool
from .services import (
    AiChatServiceError,
    AiModelNotConfiguredError,
    AiProviderTimeoutError,
    _current_enabled_model,
    decrypt_api_key,
)


CLARIFICATION_DETAIL = '请换一种更具体的问法，或缩小查询范围。'
ANSWER_URL_PATTERN = re.compile(
    r'(?:'
    r'\[[^\]\r\n]*\]\s*\([^\)\r\n]*\)'
    r'|//[^\s<>()\[\]{}]+'
    r'|(?:https?|ftp|mailto|tel|javascript|data|file):[^\s<>()\[\]{}]+'
    r'|[A-Za-z][A-Za-z0-9+.-]*://[^\s<>()\[\]{}]+'
    r'|www\.[^\s<>()\[\]{}]+'
    r')',
    re.IGNORECASE,
)


class AiAssistantClarificationError(AiChatServiceError):
    code = 'ai_query_needs_clarification'
    detail = CLARIFICATION_DETAIL
    status_code = 422


class AiAssistantReadAccessDeniedError(AiChatServiceError):
    """Mirror the password-change gate for direct service callers."""

    code = 'password_change_required'
    detail = 'You must change your password before proceeding.'
    status_code = 403


class AssistantFocusNotFoundError(Exception):
    """Use one generic response for a missing and inaccessible focus object."""

    code = 'ai_assistant_focus_not_found'
    detail = '未找到可访问的测试用例。'
    status_code = 404


PLANNER_SYSTEM_PROMPT = (
    '你是只读测试管理数据查询的规划助手。你只能输出严格 JSON，格式必须为 '
    '{"calls":[{"tool":"允许的工具名","arguments":{}}]}。'
    'calls 数量必须为 1 到 3。只能使用下方列出的只读工具和参数；'
    '不得生成 SQL、URL、链接、写操作、密钥、令牌或任何秘密。'
    '如果问题无法用受控工具明确回答，仍只能选择最小范围的相关查询。'
    '当请求提供 focus 且问题明确指“当前/这个用例”时，应为 '
    'search_test_cases 或 execution_summary 传入该焦点 id 作为 test_case_id。'
    '焦点不会限制其他全局问题；问题未明确指当前用例时，不得自动传入 test_case_id。'
)

ANSWER_SYSTEM_PROMPT = (
    '你是只读测试管理问答助手。必须使用中文，只能依据提供的受控统计数据回答；'
    '数据不足时明确说明无法从当前数据得出结论，不得推测。'
    '不得输出链接、URL、密钥、令牌、密码、配置地址或任何秘密，也不得建议写入操作。'
)


# This is deliberately static.  Do not add database values, UI text, current
# routes, model configuration, or user identity to this description.
TOOL_DESCRIPTIONS = (
    {
        'tool': 'search_test_cases',
        'arguments': {
            'query': 'string, optional, max 100 characters',
            'project_id': 'positive integer, optional',
            'version_id': 'positive integer, optional',
            'test_case_id': 'positive integer, optional',
            'status': 'pass|fail|na|pending, optional',
            'limit': 'integer 1..20, optional',
        },
    },
    {
        'tool': 'execution_summary',
        'arguments': {
            'project_id': 'positive integer, optional',
            'version_id': 'positive integer, optional',
            'test_case_id': 'positive integer, optional',
            'assignee_id': 'positive integer, optional',
            'status': 'pass|fail|na|pending, optional',
            'group_by': 'project|version|status|assignee, optional',
        },
    },
    {
        'tool': 'version_case_counts',
        'arguments': {
            'project_id': 'positive integer, optional',
            'version_id': 'positive integer, optional',
            'category': 'dev_library|case_library, optional',
        },
    },
    {
        'tool': 'operation_log_search',
        'arguments': {
            'query': 'string, optional, max 100 characters',
            'project_id': 'positive integer, optional',
            'test_case_id': 'positive integer, optional',
            'action': 'string, optional, max 50 characters',
            'since': 'YYYY-MM-DD, optional',
            'until': 'YYYY-MM-DD, optional',
            'limit': 'integer 1..20, optional',
        },
    },
    {
        'tool': 'people_summary',
        'arguments': {
            'role': 'admin|manager|tester|member, optional',
            'department_id': 'positive integer, optional',
            'is_active': 'boolean, optional',
            'limit': 'integer 1..20, optional',
        },
    },
    {
        'tool': 'project_summary',
        'arguments': {
            'project_id': 'positive integer, optional',
            'status': 'active|archived, optional',
            'limit': 'integer 1..20, optional',
        },
    },
    {
        'tool': 'notification_summary',
        'arguments': {
            'include_user_notifications': 'boolean, optional',
        },
    },
    {
        'tool': 'ai_model_summary',
        'arguments': {
            'enabled': 'boolean, optional',
            'current_only': 'boolean, optional',
        },
    },
)


def _clarification_error():
    return AiAssistantClarificationError()


def _json_message(payload):
    try:
        return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    except (TypeError, ValueError) as exc:
        raise _clarification_error() from exc


def _normalize_question(question):
    if not isinstance(question, str) or not question.strip():
        raise _clarification_error()
    return question.strip()


def _validate_focus(user, focus):
    if focus is None:
        return None
    try:
        serializer = AiAssistantFocusSerializer(data=focus)
        serializer.is_valid(raise_exception=True)
        normalized_focus = {
            'kind': serializer.validated_data['kind'],
            'id': serializer.validated_data['id'],
        }
    except Exception as exc:
        raise _clarification_error() from exc

    # ``exists`` intentionally evaluates no test-case body fields.  A missing
    # and inaccessible object produce the same response and no provider call.
    if not accessible_test_cases_for_agent(user).filter(
        pk=normalized_focus['id'],
    ).exists():
        raise AssistantFocusNotFoundError()
    return normalized_focus


def _post_model_messages(config, messages):
    """Call the configured OpenAI-compatible endpoint without exposing errors."""
    try:
        api_key = decrypt_api_key(config.api_key_encrypted)
        response = requests.post(
            f'{config.endpoint.rstrip("/")}/chat/completions',
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            json={
                'model': config.model_name,
                'messages': messages,
            },
            timeout=config.timeout_seconds,
        )
        response.raise_for_status()
        content = response.json()['choices'][0]['message']['content']
    except requests.Timeout as exc:
        raise AiProviderTimeoutError() from exc
    except (
        ImproperlyConfigured,
        UnicodeError,
        requests.RequestException,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        AttributeError,
    ) as exc:
        raise AiChatServiceError() from exc

    if not isinstance(content, str) or not content.strip():
        raise AiChatServiceError()
    return content.strip()


def _validate_answer_content(answer):
    """Reject model-generated links instead of returning or rewriting them."""
    if ANSWER_URL_PATTERN.search(answer):
        raise AiChatServiceError()
    return answer


def parse_plan(content):
    """Parse the planner response into its strict, bounded server contract."""
    try:
        payload = json.loads(content)
        serializer = AiAssistantToolPlanSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data
    except Exception as exc:
        raise _clarification_error() from exc


def _execute_plan(user, plan):
    results = []
    try:
        for call in plan['calls']:
            results.append((
                call['tool'],
                execute_tool(user, call['tool'], call['arguments']),
            ))
    except Exception as exc:
        raise _clarification_error() from exc
    return results


def _project_tool_results(results):
    projected = []
    try:
        for tool_name, result in results:
            if not isinstance(result, Mapping):
                raise AiAssistantPlanError('Invalid tool result.')
            basis = result['basis']
            records = result['records']
            metrics = result['metrics']
            if (
                not isinstance(basis, str)
                or not isinstance(records, list)
                or not isinstance(metrics, Mapping)
            ):
                raise AiAssistantPlanError('Invalid tool result.')
            projected.append({
                'tool': tool_name,
                'basis': basis,
                'records': records[:TOOL_RESULT_LIMIT],
                'metrics': dict(metrics),
            })
    except Exception as exc:
        raise _clarification_error() from exc
    return projected


def _collect_metadata(results):
    basis_parts = []
    seen_basis = set()
    seen_sources = set()
    sources = []
    try:
        for _, result in results:
            if not isinstance(result, Mapping):
                raise AiAssistantPlanError('Invalid tool result.')
            basis = result['basis']
            raw_sources = result['sources']
            if not isinstance(basis, str) or not isinstance(raw_sources, list):
                raise AiAssistantPlanError('Invalid tool result.')
            if basis and basis not in seen_basis:
                seen_basis.add(basis)
                basis_parts.append(basis)
            if len(sources) < SOURCE_LIMIT:
                for source in raw_sources:
                    serializer = AiAssistantSourceSerializer(data=source)
                    serializer.is_valid(raise_exception=True)
                    normalized = serializer.validated_data
                    marker = (normalized['kind'], normalized['id'])
                    if marker in seen_sources:
                        continue
                    seen_sources.add(marker)
                    sources.append({
                        'kind': normalized['kind'],
                        'id': normalized['id'],
                        'label': normalized['label'],
                    })
                    if len(sources) >= SOURCE_LIMIT:
                        break
    except Exception as exc:
        raise _clarification_error() from exc
    return '；'.join(basis_parts), sources


def answer_assistant_question(user, question, focus=None):
    """Answer a global read-only question through planned, bounded local tools."""
    if not has_ai_read_access(user):
        raise AiAssistantReadAccessDeniedError()
    normalized_question = _normalize_question(question)
    normalized_focus = _validate_focus(user, focus)
    config = _current_enabled_model()

    planner_payload = {
        'question': normalized_question,
        'focus': normalized_focus,
        'tools': TOOL_DESCRIPTIONS,
    }
    planner_content = _post_model_messages(config, [
        {'role': 'system', 'content': PLANNER_SYSTEM_PROMPT},
        {'role': 'user', 'content': _json_message(planner_payload)},
    ])
    plan = parse_plan(planner_content)
    results = _execute_plan(user, plan)
    projected_results = _project_tool_results(results)
    basis, sources = _collect_metadata(results)

    answer_payload = {
        'question': normalized_question,
        'tool_results': projected_results,
    }
    answer = _validate_answer_content(_post_model_messages(config, [
        {'role': 'system', 'content': ANSWER_SYSTEM_PROMPT},
        {'role': 'user', 'content': _json_message(answer_payload)},
    ]))
    return {'answer': answer, 'basis': basis, 'sources': sources}
