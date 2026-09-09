import sqlite3
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, OperationalError, transaction

from .models import AiModelConfig

CURRENT_MODEL_RETRY_LIMIT = 3
CURRENT_MODEL_CONFLICT_MESSAGE = 'Unable to set current AI model due to a concurrent update'
CURRENT_MODEL_UNIQUE_CONSTRAINT = 'unique_current_ai_model'
SQLITE_CURRENT_MODEL_UNIQUE_ERROR = (
    'UNIQUE constraint failed: ai_assistant_aimodelconfig.is_current'
)
SQLITE_RETRYABLE_ERROR_CODES = {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}
POSTGRES_RETRYABLE_SQLSTATES = {'40001', '40P01', '55P03'}
MYSQL_RETRYABLE_ERROR_CODES = {1205, 1213, 3572}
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


def _fernet():
    key = settings.AI_MODEL_ENCRYPTION_KEY
    if key == '':
        if not settings.AI_MODEL_ENCRYPTION_KEY_AUTO_CREATE:
            raise ImproperlyConfigured('AI_MODEL_ENCRYPTION_KEY is required')
        key = _load_or_create_local_encryption_key()
    if not isinstance(key, str):
        raise ImproperlyConfigured('AI_MODEL_ENCRYPTION_KEY is invalid')
    try:
        return Fernet(key.encode())
    except (TypeError, ValueError) as exc:
        raise ImproperlyConfigured('AI_MODEL_ENCRYPTION_KEY is invalid') from exc


def _load_or_create_local_encryption_key():
    key_file = Path(settings.AI_MODEL_ENCRYPTION_KEY_FILE)
    try:
        return key_file.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        generated_key = Fernet.generate_key().decode()
        try:
            key_file.parent.mkdir(parents=True, exist_ok=True)
            with key_file.open('x', encoding='ascii') as file_handle:
                file_handle.write(generated_key)
            key_file.chmod(0o600)
            return generated_key
        except FileExistsError:
            return key_file.read_text(encoding='ascii').strip()
        except OSError as exc:
            raise ImproperlyConfigured(
                'AI_MODEL_ENCRYPTION_KEY could not be created locally',
            ) from exc
    except OSError as exc:
        raise ImproperlyConfigured(
            'AI_MODEL_ENCRYPTION_KEY could not be read locally',
        ) from exc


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


def _current_enabled_model():
    config = (
        AiModelConfig.objects.filter(is_current=True, is_enabled=True)
        .order_by('id')
        .first()
    )
    if config is None:
        raise AiModelNotConfiguredError()
    return config
