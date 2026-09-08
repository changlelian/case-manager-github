import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, OperationalError, transaction
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from . import services
from .models import AiModelConfig
from .serializers import AiModelConfigSerializer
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


@override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class AiModelConfigApiTests(TestCase):
    list_url = '/api/ai/models/'

    def setUp(self):
        self.admin = User.objects.create_user(
            username='ai-model-admin',
            password='Password123',
            role=User.Roles.ADMIN,
        )
        self.member = User.objects.create_user(
            username='ai-model-member',
            password='Password123',
            role=User.Roles.MEMBER,
        )
        User.objects.filter(pk__in=[self.admin.pk, self.member.pk]).update(
            must_change_password=False,
        )
        self.admin.refresh_from_db()
        self.member.refresh_from_db()
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(user=self.admin)
        self.member_client = APIClient()
        self.member_client.force_authenticate(user=self.member)

    def create_model(self, name, **kwargs):
        defaults = {
            'endpoint': 'https://api.example.com/v1',
            'model_name': 'example-model',
            'api_key_encrypted': encrypt_api_key('secret-token'),
        }
        defaults.update(kwargs)
        return AiModelConfig.objects.create(name=name, **defaults)

    def create_payload(self, **overrides):
        payload = {
            'name': 'Primary model',
            'base_url': 'https://api.example.com/v1',
            'model_identifier': 'example-model',
            'api_key': 'secret-token',
            'timeout_seconds': 30,
            'is_enabled': True,
        }
        payload.update(overrides)
        return payload

    def detail_url(self, config):
        return f'{self.list_url}{config.pk}/'

    def set_current_url(self, config):
        return f'{self.detail_url(config)}set-current/'

    def test_admin_create_returns_a_redacted_model(self):
        response = self.admin_client.post(
            self.list_url,
            self.create_payload(),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['name'], 'Primary model')
        self.assertEqual(response.data['base_url'], 'https://api.example.com/v1')
        self.assertEqual(response.data['model_identifier'], 'example-model')
        self.assertTrue(response.data['api_key_configured'])
        self.assertNotIn('api_key', response.data)
        self.assertNotIn('api_key_encrypted', response.data)
        self.assertEqual(
            decrypt_api_key(AiModelConfig.objects.get().api_key_encrypted),
            'secret-token',
        )

    def test_non_admin_cannot_list_or_create_models(self):
        list_response = self.member_client.get(self.list_url)
        create_response = self.member_client.post(
            self.list_url,
            self.create_payload(),
            format='json',
        )

        self.assertEqual(list_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_requires_an_api_key(self):
        response = self.admin_client.post(
            self.list_url,
            self.create_payload(api_key=None),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('api_key', response.data)

    def test_blank_api_key_on_update_preserves_the_existing_key(self):
        config = self.create_model('Existing model')

        response = self.admin_client.patch(
            self.detail_url(config),
            {'name': 'Renamed model', 'api_key': ''},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn('api_key', response.data)
        config.refresh_from_db()
        self.assertEqual(config.name, 'Renamed model')
        self.assertEqual(decrypt_api_key(config.api_key_encrypted), 'secret-token')

    def test_setting_current_model_keeps_exactly_one_current_model(self):
        first = self.create_model('First')
        second = self.create_model('Second')

        first_response = self.admin_client.post(self.set_current_url(first), format='json')
        second_response = self.admin_client.post(self.set_current_url(second), format='json')

        self.assertEqual(first_response.status_code, status.HTTP_200_OK)
        self.assertEqual(second_response.status_code, status.HTTP_200_OK)
        self.assertTrue(second_response.data['is_current'])
        self.assertEqual(AiModelConfig.objects.filter(is_current=True).count(), 1)
        self.assertEqual(AiModelConfig.objects.get(is_current=True).pk, second.pk)

    def test_disabling_the_current_model_clears_its_current_flag(self):
        config = self.create_model('Current model')
        set_current_model(config)

        response = self.admin_client.patch(
            self.detail_url(config),
            {'is_enabled': False},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['is_enabled'])
        self.assertFalse(response.data['is_current'])
        config.refresh_from_db()
        self.assertFalse(config.is_current)

    def test_deleting_the_current_model_leaves_no_current_model(self):
        config = self.create_model('Current model')
        set_current_model(config)

        response = self.admin_client.delete(self.detail_url(config))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(AiModelConfig.objects.filter(is_current=True).exists())

    def test_admin_with_pending_password_change_is_blocked(self):
        self.admin.must_change_password = True
        self.admin.save(update_fields=['must_change_password'])

        response = self.admin_client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_stale_serializer_update_keeps_a_concurrently_selected_model_current(self):
        first = self.create_model('First')
        second = self.create_model('Second')
        set_current_model(second)
        stale_first = AiModelConfig.objects.get(pk=first.pk)
        serializer = AiModelConfigSerializer(
            stale_first,
            data={'name': 'Renamed first'},
            partial=True,
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        set_current_model(first)
        serializer.save()

        first.refresh_from_db()
        self.assertEqual(first.name, 'Renamed first')
        self.assertTrue(first.is_current)
        self.assertEqual(AiModelConfig.objects.filter(is_current=True).count(), 1)

    def test_set_current_returns_404_when_the_model_is_deleted_after_lookup(self):
        config = self.create_model('Deleted before current')
        original_set_current_model = set_current_model

        def delete_then_set_current(stale_config):
            AiModelConfig.objects.filter(pk=stale_config.pk).delete()
            return original_set_current_model(stale_config)

        self.admin_client.raise_request_exception = False
        try:
            with patch(
                'ai_assistant.views.set_current_model',
                side_effect=delete_then_set_current,
            ):
                response = self.admin_client.post(
                    self.set_current_url(config),
                    format='json',
                )
        finally:
            self.admin_client.raise_request_exception = True

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
