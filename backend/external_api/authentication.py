from dataclasses import dataclass

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import ExternalAPIKey


@dataclass(frozen=True)
class ExternalPrincipal:
    is_authenticated: bool = True


class ExternalKeyAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = request.headers.get('Authorization', '')
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            raise AuthenticationFailed('需要外部 API Key。')
        key = ExternalAPIKey.objects.filter(key_hash=ExternalAPIKey.hash_token(parts[1])).first()
        if not key or not key.is_active or (key.expires_at and key.expires_at <= timezone.now()):
            raise AuthenticationFailed('API Key 无效或已过期。')
        ExternalAPIKey.objects.filter(pk=key.pk).update(last_used_at=timezone.now())
        return ExternalPrincipal(), key

    def authenticate_header(self, request):
        return 'Bearer'
