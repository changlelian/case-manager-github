from cryptography.fernet import Fernet
from django.test import TestCase, override_settings

from .models import AiModelConfig
from .services import decrypt_api_key, encrypt_api_key, set_current_model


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
