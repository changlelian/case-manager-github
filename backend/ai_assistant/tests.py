import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, OperationalError, transaction
from django.test import TestCase, override_settings

from . import services
from .models import AiModelConfig
from .services import _fernet, decrypt_api_key, encrypt_api_key, set_current_model


def retryable_lock_error():
    error = OperationalError('database is locked')
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
    return error


def current_model_unique_constraint_error():
    error = IntegrityError('duplicate current model')
    cause = Exception('duplicate current model')
    cause.diag = SimpleNamespace(constraint_name='unique_current_ai_model')
    error.__cause__ = cause
    return error


@override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class AiModelConfigSecurityTests(TestCase):
    def create_model(self, name, **kwargs):
        defaults = {
            'endpoint': 'https://api.example.com/v1',
            'model_name': 'example-model',
            'api_key_encrypted': encrypt_api_key('secret-token'),
        }
        defaults.update(kwargs)
        return AiModelConfig.objects.create(name=name, **defaults)

    def test_api_key_is_encrypted_and_decrypted(self):
        encrypted = encrypt_api_key('secret-token')

        self.assertNotEqual(encrypted, 'secret-token')
        self.assertEqual(decrypt_api_key(encrypted), 'secret-token')

    def test_setting_current_model_replaces_previous_current_model(self):
        first = self.create_model('First')
        second = self.create_model('Second')

        set_current_model(first)
        set_current_model(second)

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_current)
        self.assertTrue(second.is_current)

    def test_disabled_model_cannot_be_current(self):
        disabled = self.create_model('Disabled', is_enabled=False)

        with self.assertRaisesRegex(ValueError, 'enabled'):
            set_current_model(disabled)

    def test_database_rejects_disabled_current_model(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AiModelConfig.objects.create(
                    name='Invalid',
                    endpoint='https://api.example.com/v1',
                    model_name='example-model',
                    api_key_encrypted=encrypt_api_key('secret-token'),
                    is_enabled=False,
                    is_current=True,
                )

    def test_stale_disabled_model_cannot_be_current(self):
        stale_model = self.create_model('Stale')
        AiModelConfig.objects.filter(pk=stale_model.pk).update(is_enabled=False)

        with self.assertRaisesRegex(ValueError, 'enabled'):
            set_current_model(stale_model)

        self.assertFalse(AiModelConfig.objects.filter(is_current=True).exists())

    def test_retries_transient_database_conflict(self):
        model = self.create_model('Retry')
        original_switch = services._set_current_model_once
        attempts = 0

        def fail_once(config_pk):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise retryable_lock_error()
            return original_switch(config_pk)

        with patch('ai_assistant.services._set_current_model_once', side_effect=fail_once):
            result = set_current_model(model)

        self.assertIs(result, model)
        self.assertEqual(attempts, 2)
        self.assertEqual(AiModelConfig.objects.filter(is_current=True).count(), 1)
        self.assertTrue(AiModelConfig.objects.get(pk=model.pk).is_current)

    def test_persistent_database_conflict_raises_controlled_error(self):
        model = self.create_model('Persistent conflict')

        with patch(
            'ai_assistant.services._set_current_model_once',
            side_effect=retryable_lock_error(),
        ):
            with self.assertRaisesRegex(
                ValueError,
                'Unable to set current AI model due to a concurrent update',
            ):
                set_current_model(model)

    def test_retries_current_model_unique_constraint_conflict(self):
        model = self.create_model('Unique conflict')
        original_switch = services._set_current_model_once
        attempts = 0

        def fail_once(config_pk):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise current_model_unique_constraint_error()
            return original_switch(config_pk)

        with patch('ai_assistant.services._set_current_model_once', side_effect=fail_once):
            result = set_current_model(model)

        self.assertIs(result, model)
        self.assertEqual(attempts, 2)
        self.assertTrue(AiModelConfig.objects.get(pk=model.pk).is_current)

    def test_retries_sqlite_current_model_unique_constraint_conflict(self):
        model = self.create_model('SQLite unique conflict')
        original_switch = services._set_current_model_once
        attempts = 0

        def fail_once(config_pk):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                error = IntegrityError(
                    'UNIQUE constraint failed: ai_assistant_aimodelconfig.is_current'
                )
                error.sqlite_errorcode = sqlite3.SQLITE_CONSTRAINT_UNIQUE
                raise error
            return original_switch(config_pk)

        with patch('ai_assistant.services._set_current_model_once', side_effect=fail_once):
            result = set_current_model(model)

        self.assertIs(result, model)
        self.assertEqual(attempts, 2)
        self.assertTrue(AiModelConfig.objects.get(pk=model.pk).is_current)

    def test_unrelated_operational_error_is_not_retried_or_rewritten(self):
        model = self.create_model('Missing table')
        error = OperationalError('no such table: ai_assistant_aimodelconfig')

        with patch(
            'ai_assistant.services._set_current_model_once',
            side_effect=error,
        ) as switch:
            with self.assertRaisesRegex(
                OperationalError,
                'no such table: ai_assistant_aimodelconfig',
            ) as raised:
                set_current_model(model)

        self.assertIs(raised.exception, error)
        self.assertEqual(switch.call_count, 1)

    @override_settings(AI_MODEL_ENCRYPTION_KEY='')
    def test_blank_encryption_key_is_reported_as_missing(self):
        with self.assertRaisesRegex(
            ImproperlyConfigured,
            'AI_MODEL_ENCRYPTION_KEY is required',
        ):
            _fernet()

    def test_malformed_encryption_keys_are_reported_as_invalid(self):
        for encryption_key in (b'not-a-fernet-key', 'not-a-fernet-key', 123):
            with self.subTest(encryption_key=encryption_key):
                with override_settings(AI_MODEL_ENCRYPTION_KEY=encryption_key):
                    with self.assertRaisesRegex(
                        ImproperlyConfigured,
                        'AI_MODEL_ENCRYPTION_KEY is invalid',
                    ):
                        _fernet()
