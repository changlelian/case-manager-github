from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from .models import AiModelConfig


def _fernet():
    key = settings.AI_MODEL_ENCRYPTION_KEY
    if not key:
        raise ImproperlyConfigured('AI_MODEL_ENCRYPTION_KEY is required')
    return Fernet(key.encode())


def encrypt_api_key(value):
    return _fernet().encrypt(value.encode()).decode()


def decrypt_api_key(value):
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise ImproperlyConfigured('Stored AI model key cannot be decrypted') from exc


@transaction.atomic
def set_current_model(config):
    if not config.is_enabled:
        raise ValueError('Only enabled models can be current')

    current_configs = AiModelConfig.objects.select_for_update().filter(is_current=True)
    for current_config in current_configs:
        current_config.is_current = False
        current_config.save(update_fields=['is_current', 'updated_at'])

    config.is_current = True
    config.save(update_fields=['is_current', 'updated_at'])
    return config
