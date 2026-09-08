from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, OperationalError, transaction

from .models import AiModelConfig

CURRENT_MODEL_RETRY_LIMIT = 3
CURRENT_MODEL_CONFLICT_MESSAGE = 'Unable to set current AI model due to a concurrent update'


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
            if attempt == CURRENT_MODEL_RETRY_LIMIT - 1:
                raise ValueError(CURRENT_MODEL_CONFLICT_MESSAGE) from exc
        else:
            config.is_enabled = current_config.is_enabled
            config.is_current = current_config.is_current
            config.updated_at = current_config.updated_at
            return config
