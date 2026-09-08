import sqlite3

import requests
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Q

from .models import AiModelConfig
from testcases.models import TestCase

CURRENT_MODEL_RETRY_LIMIT = 3
CURRENT_MODEL_CONFLICT_MESSAGE = 'Unable to set current AI model due to a concurrent update'
CURRENT_MODEL_UNIQUE_CONSTRAINT = 'unique_current_ai_model'
SQLITE_CURRENT_MODEL_UNIQUE_ERROR = (
    'UNIQUE constraint failed: ai_assistant_aimodelconfig.is_current'
)
SQLITE_RETRYABLE_ERROR_CODES = {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}
POSTGRES_RETRYABLE_SQLSTATES = {'40001', '40P01', '55P03'}
MYSQL_RETRYABLE_ERROR_CODES = {1205, 1213, 3572}
AI_CHAT_CONTEXT_FIELD_LABELS = {
    'preconditions': '前置条件',
    'steps': '测试步骤',
    'test_data': '测试数据',
    'expected': '预期结果',
}
AI_CHAT_CONTEXT_FIELDS = tuple(AI_CHAT_CONTEXT_FIELD_LABELS)
AI_CHAT_SYSTEM_PROMPT = (
    '你是测试用例问答助手。仅根据系统提供的已选用例字段回答。'
    '这是只读问答：不得修改、创建、保存或写回任何系统数据。'
)


class AiChatServiceError(Exception):
    code = 'ai_provider_error'
    detail = 'AI 服务暂时不可用，请稍后重试。'
    status_code = 502


class AiModelNotConfiguredError(AiChatServiceError):
    code = 'ai_model_not_configured'
    detail = 'AI 服务尚未配置。'
    status_code = 503


class AiProviderTimeoutError(AiChatServiceError):
    code = 'ai_provider_timeout'
    detail = 'AI 服务响应超时，请稍后重试。'
    status_code = 504


class TestCaseNotFoundError(Exception):
    pass


def _fernet():
    key = settings.AI_MODEL_ENCRYPTION_KEY
    if key == '':
        raise ImproperlyConfigured('AI_MODEL_ENCRYPTION_KEY is required')
    if not isinstance(key, str):
        raise ImproperlyConfigured('AI_MODEL_ENCRYPTION_KEY is invalid')
    try:
        return Fernet(key.encode())
    except (TypeError, ValueError) as exc:
        raise ImproperlyConfigured('AI_MODEL_ENCRYPTION_KEY is invalid') from exc


def encrypt_api_key(value):
    return _fernet().encrypt(value.encode()).decode()


def decrypt_api_key(value):
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise ImproperlyConfigured('Stored AI model key cannot be decrypted') from exc


def _database_error_chain(error):
    pending = [error]
    seen = set()
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        pending.extend((current.__cause__, current.__context__))


def _sqlite_error_code(error):
    code = getattr(error, 'sqlite_errorcode', None)
    if isinstance(code, int):
        return code & 0xFF
    return None


def _sqlite_extended_error_code(error):
    code = getattr(error, 'sqlite_errorcode', None)
    return code if isinstance(code, int) else None


def _mysql_error_code(error):
    code = getattr(error, 'errno', None)
    if isinstance(code, int):
        return code
    if error.args and isinstance(error.args[0], int):
        return error.args[0]
    return None


def _is_retryable_operational_error(error):
    for database_error in _database_error_chain(error):
        if _sqlite_error_code(database_error) in SQLITE_RETRYABLE_ERROR_CODES:
            return True
        sqlstate = getattr(database_error, 'sqlstate', None) or getattr(
            database_error,
            'pgcode',
            None,
        )
        if sqlstate in POSTGRES_RETRYABLE_SQLSTATES:
            return True
        if _mysql_error_code(database_error) in MYSQL_RETRYABLE_ERROR_CODES:
            return True
    return False


def _is_current_model_unique_constraint_error(error):
    for database_error in _database_error_chain(error):
        diagnostic = getattr(database_error, 'diag', None)
        constraint_name = getattr(
            diagnostic,
            'constraint_name',
            getattr(database_error, 'constraint_name', None),
        )
        if constraint_name == CURRENT_MODEL_UNIQUE_CONSTRAINT:
            return True
        if (
            _sqlite_extended_error_code(database_error)
            == sqlite3.SQLITE_CONSTRAINT_UNIQUE
            and database_error.args == (SQLITE_CURRENT_MODEL_UNIQUE_ERROR,)
        ):
            return True
    return False


def _set_current_model_once(config_pk):
    with transaction.atomic():
        locked_configs = list(
            AiModelConfig.objects.select_for_update().order_by('id')
        )
        config = AiModelConfig.objects.select_for_update().get(pk=config_pk)
        if not config.is_enabled:
            raise ValueError('Only enabled models can be current')

        for locked_config in locked_configs:
            if locked_config.is_current:
                locked_config.is_current = False
                locked_config.save(update_fields=['is_current', 'updated_at'])

        config.is_current = True
        config.save(update_fields=['is_current', 'updated_at'])
        return config


def set_current_model(config):
    for attempt in range(CURRENT_MODEL_RETRY_LIMIT):
        try:
            current_config = _set_current_model_once(config.pk)
        except (IntegrityError, OperationalError) as exc:
            is_retryable = (
                isinstance(exc, OperationalError)
                and _is_retryable_operational_error(exc)
            ) or (
                isinstance(exc, IntegrityError)
                and _is_current_model_unique_constraint_error(exc)
            )
            if not is_retryable:
                raise
            if attempt == CURRENT_MODEL_RETRY_LIMIT - 1:
                raise ValueError(CURRENT_MODEL_CONFLICT_MESSAGE) from exc
        else:
            config.is_enabled = current_config.is_enabled
            config.is_current = current_config.is_current
            config.updated_at = current_config.updated_at
            return config


def accessible_test_cases(user):
    queryset = TestCase.objects.filter(is_deleted=False)
    if user.is_superuser or getattr(user, 'role', '') == 'admin':
        return queryset
    return queryset.filter(
        Q(project__owner=user) | Q(project__members=user)
    ).distinct()


def get_accessible_test_case(user, test_case_id, context_fields):
    selected_fields = [
        field for field in context_fields if field in AI_CHAT_CONTEXT_FIELDS
    ]
    return (
        accessible_test_cases(user)
        .filter(pk=test_case_id)
        .only('id', *selected_fields)
        .first()
    )


def build_test_case_context(test_case, context_fields):
    return '\n\n'.join(
        f'{AI_CHAT_CONTEXT_FIELD_LABELS[field]}：\n{getattr(test_case, field)}'
        for field in context_fields
        if field in AI_CHAT_CONTEXT_FIELD_LABELS
    )


def _current_enabled_model():
    config = (
        AiModelConfig.objects.filter(is_current=True, is_enabled=True)
        .order_by('id')
        .first()
    )
    if config is None:
        raise AiModelNotConfiguredError()
    return config


def _provider_answer(config, question, test_case, context_fields):
    context = build_test_case_context(test_case, context_fields)
    user_message = f'用户问题：{question}\n\n已选用例字段：\n{context or "无"}'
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
                'messages': [
                    {'role': 'system', 'content': AI_CHAT_SYSTEM_PROMPT},
                    {'role': 'user', 'content': user_message},
                ],
            },
            timeout=config.timeout_seconds,
        )
        response.raise_for_status()
        answer = response.json()['choices'][0]['message']['content']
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
    ) as exc:
        raise AiChatServiceError() from exc

    if not isinstance(answer, str) or not answer.strip():
        raise AiChatServiceError()
    return answer.strip()


def answer_test_case_question(user, test_case_id, question, context_fields):
    selected_fields = [
        field for field in context_fields if field in AI_CHAT_CONTEXT_FIELDS
    ]
    test_case = get_accessible_test_case(user, test_case_id, selected_fields)
    if test_case is None:
        raise TestCaseNotFoundError()
    config = _current_enabled_model()
    answer = _provider_answer(config, question, test_case, selected_fields)
    return answer, selected_fields
