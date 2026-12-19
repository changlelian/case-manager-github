from django.conf import settings
from django.db import models
from django.db.models import Q


class AiModelConfig(models.Model):
    name = models.CharField(max_length=100, unique=True)
    endpoint = models.URLField(max_length=500)
    model_name = models.CharField(max_length=200)
    midscene_family = models.CharField(max_length=40, blank=True, default='')
    api_key_encrypted = models.TextField()
    timeout_seconds = models.PositiveIntegerField(default=30)
    step_timeout_seconds = models.PositiveIntegerField(default=300)
    gateway_concurrency = models.PositiveSmallIntegerField(default=10, db_default=10)
    gateway_per_node = models.PositiveSmallIntegerField(default=1, db_default=1)
    gateway_queue = models.PositiveSmallIntegerField(default=100, db_default=100)
    is_enabled = models.BooleanField(default=True)
    is_current = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_current', 'name']
        constraints = [
            models.UniqueConstraint(
                condition=Q(is_current=True),
                fields=['is_current'],
                name='unique_current_ai_model',
            ),
            models.CheckConstraint(
                condition=Q(is_current=False) | Q(is_enabled=True),
                name='current_ai_model_must_be_enabled',
            ),
        ]


class AiSkillAudit(models.Model):
    slug = models.CharField(max_length=80, unique=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='updated_ai_skills',
    )
    updated_at = models.DateTimeField(auto_now=True)
