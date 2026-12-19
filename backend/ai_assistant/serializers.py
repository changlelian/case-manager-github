from django.db import transaction
from rest_framework import serializers

from .models import AiModelConfig
from .services import api_key_readable, encrypt_api_key
from .vision import FAMILIES, resolve_family
from .skill_store import AiSkill, AiSkillValidationError


class AiModelConfigSerializer(serializers.ModelSerializer):
    base_url = serializers.URLField(source='endpoint')
    model_identifier = serializers.CharField(source='model_name', max_length=200)
    midscene_family = serializers.ChoiceField(choices=FAMILIES, allow_blank=True, required=False)
    resolved_midscene_family = serializers.SerializerMethodField()
    api_key = serializers.CharField(
        write_only=True,
        required=True,
        allow_blank=True,
        trim_whitespace=True,
    )
    api_key_configured = serializers.SerializerMethodField()
    gateway_concurrency = serializers.IntegerField(min_value=1, max_value=100, required=False)
    gateway_per_node = serializers.IntegerField(min_value=1, max_value=100, required=False)
    gateway_queue = serializers.IntegerField(min_value=0, max_value=500, required=False)
    timeout_seconds = serializers.IntegerField(min_value=1, max_value=120)
    step_timeout_seconds = serializers.IntegerField(min_value=1, max_value=3600, required=False)

    class Meta:
        model = AiModelConfig
        fields = [
            'id',
            'name',
            'base_url',
            'model_identifier',
            'midscene_family',
            'resolved_midscene_family',
            'api_key',
            'api_key_configured',
            'timeout_seconds',
            'step_timeout_seconds',
            'gateway_concurrency', 'gateway_per_node', 'gateway_queue',
            'is_enabled',
            'is_current',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'api_key_configured',
            'is_current',
            'created_at',
            'updated_at',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance is not None:
            self.fields['api_key'].required = False

    def get_api_key_configured(self, instance):
        return bool(instance.api_key_encrypted) and api_key_readable(instance.api_key_encrypted)

    def get_resolved_midscene_family(self, instance):
        return resolve_family(instance)

    def validate_api_key(self, value):
        if value:
            return value
        if self.instance is None:
            raise serializers.ValidationError('API key is required.')
        return None

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get('gateway_per_node', getattr(self.instance, 'gateway_per_node', 1)) > attrs.get(
                'gateway_concurrency', getattr(self.instance, 'gateway_concurrency', 10)):
            raise serializers.ValidationError({'gateway_per_node': '单节点并发不能超过模型总并发。'})
        if (
            self.instance is not None
            and 'endpoint' in attrs
            and attrs['endpoint'] != self.instance.endpoint
            and not attrs.get('api_key')
        ):
            raise serializers.ValidationError({
                'api_key': 'A new API key is required when changing the base URL.',
            })
        return attrs

    def create(self, validated_data):
        api_key = validated_data.pop('api_key')
        return AiModelConfig.objects.create(
            **validated_data,
            api_key_encrypted=encrypt_api_key(api_key),
        )

    def update(self, instance, validated_data):
        api_key = validated_data.pop('api_key', None)
        with transaction.atomic():
            instance = AiModelConfig.objects.select_for_update().get(pk=instance.pk)
            if (
                'endpoint' in validated_data
                and validated_data['endpoint'] != instance.endpoint
                and not api_key
            ):
                raise serializers.ValidationError({
                    'api_key': 'A new API key is required when changing the base URL.',
                })
            update_fields = list(validated_data)
            for field, value in validated_data.items():
                setattr(instance, field, value)
            if api_key:
                instance.api_key_encrypted = encrypt_api_key(api_key)
                update_fields.append('api_key_encrypted')
            if 'is_enabled' in validated_data and not instance.is_enabled:
                instance.is_current = False
                update_fields.append('is_current')
            if update_fields:
                update_fields.append('updated_at')
                instance.save(update_fields=update_fields)
        return instance


class AiSkillReadSerializer(serializers.Serializer):
    name = serializers.CharField()
    slug = serializers.CharField()
    enabled = serializers.BooleanField()
    priority = serializers.IntegerField()
    scope = serializers.CharField()
    keywords = serializers.ListField(child=serializers.CharField())
    semantic_intent = serializers.CharField(allow_blank=True)
    action = serializers.CharField()
    body = serializers.CharField()
    updated_by = serializers.CharField(allow_null=True)
    updated_at = serializers.DateTimeField(allow_null=True)


AiSkillSerializer = AiSkillReadSerializer


class AiSkillWriteSerializer(serializers.Serializer):
    name = serializers.CharField()
    slug = serializers.CharField(max_length=80)
    enabled = serializers.BooleanField()
    priority = serializers.IntegerField()
    scope = serializers.CharField()
    keywords = serializers.ListField(
        child=serializers.CharField(max_length=80),
        max_length=20,
    )
    semantic_intent = serializers.CharField(allow_blank=True)
    action = serializers.CharField()
    body = serializers.CharField(max_length=12000)

    @staticmethod
    def _validate_api_limits(skill):
        if len(skill.body) > 12000:
            raise serializers.ValidationError('Skill body is too long.')
        if len(skill.keywords) > 20 or any(
            len(keyword) > 80 for keyword in skill.keywords
        ):
            raise serializers.ValidationError('Skill keywords are invalid.')

    def validate(self, attrs):
        unexpected_fields = set(self.initial_data) - set(self.fields)
        if unexpected_fields:
            raise serializers.ValidationError('Skill request fields are invalid.')

        values = {}
        if self.instance is not None:
            values = {
                'name': self.instance.name,
                'slug': self.instance.slug,
                'enabled': self.instance.enabled,
                'priority': self.instance.priority,
                'scope': self.instance.scope,
                'keywords': list(self.instance.keywords),
                'semantic_intent': self.instance.semantic_intent,
                'action': self.instance.action,
                'body': self.instance.body,
            }
        values.update(attrs)
        try:
            self.skill = AiSkill(**values)
        except AiSkillValidationError as error:
            raise serializers.ValidationError(str(error)) from error
        self._validate_api_limits(self.skill)
        return attrs
