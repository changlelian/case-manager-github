import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


class ExternalAPIKey(models.Model):
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=24, unique=True)
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    is_active = models.BooleanField(default=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    projects = models.ManyToManyField('projects.Project', related_name='external_api_keys', blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    @staticmethod
    def hash_token(token):
        return hashlib.sha256(token.encode('utf-8')).hexdigest()

    def rotate(self):
        token = 'tcm_' + secrets.token_urlsafe(32)
        self.prefix = token[:20]
        self.key_hash = self.hash_token(token)
        self.save(update_fields=['prefix', 'key_hash'])
        return token

    @classmethod
    def issue(cls, *, name, projects, created_by, expires_at=None):
        token = 'tcm_' + secrets.token_urlsafe(32)
        key = cls.objects.create(
            name=name, prefix=token[:20], key_hash=cls.hash_token(token),
            created_by=created_by, expires_at=expires_at,
        )
        key.projects.set(projects)
        return key, token


class ExternalRateBucket(models.Model):
    key = models.ForeignKey(ExternalAPIKey, on_delete=models.CASCADE)
    minute = models.DateTimeField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['key', 'minute'], name='unique_external_key_minute')]


class ExternalRequestAudit(models.Model):
    key_prefix = models.CharField(max_length=24, blank=True)
    request_id = models.CharField(max_length=40, unique=True)
    path = models.CharField(max_length=300)
    method = models.CharField(max_length=8)
    project_id = models.BigIntegerField(null=True)
    version_id = models.BigIntegerField(null=True)
    status_code = models.PositiveSmallIntegerField()
    elapsed_ms = models.PositiveIntegerField()
    created_at = models.DateTimeField(default=timezone.now)


class ExternalChangeEvent(models.Model):
    project_id = models.BigIntegerField(db_index=True)
    library = models.CharField(max_length=20, null=True, blank=True)
    version_id = models.BigIntegerField(null=True, blank=True)
    entity = models.CharField(max_length=20)
    entity_id = models.BigIntegerField()
    operation = models.CharField(max_length=10)
    payload = models.JSONField(null=True, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=['project_id', 'library', 'version_id', 'id'], name='external_change_scope_idx')]


class ExternalEventRetention(models.Model):
    floor_event_id = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
