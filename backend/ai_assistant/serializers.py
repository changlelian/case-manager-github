from django.db import transaction
from rest_framework import serializers

from .models import AiModelConfig
from .services import encrypt_api_key


AI_CHAT_CONTEXT_FIELDS = (
    'preconditions',
    'steps',
    'test_data',
    'expected',
)


class AiChatRequestSerializer(serializers.Serializer):
    test_case_id = serializers.IntegerField(min_value=1)
    question = serializers.CharField(max_length=4000, trim_whitespace=True)
    context_fields = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=list,
    )

    def validate_context_fields(self, values):
        allowed_values = []
        seen_values = set()
        for value in values:
            if value in AI_CHAT_CONTEXT_FIELDS and value not in seen_values:
                allowed_values.append(value)
                seen_values.add(value)
        return allowed_values

    def validate(self, attrs):
        unexpected_fields = set(self.initial_data) - set(self.fields)
        if unexpected_fields:
            raise serializers.ValidationError(
                'Only test_case_id, question, and context_fields are allowed.'
            )
        return attrs


class AiModelConfigSerializer(serializers.ModelSerializer):
    base_url = serializers.URLField(source='endpoint')
    model_identifier = serializers.CharField(source='model_name', max_length=200)
    api_key = serializers.CharField(
        write_only=True,
        required=True,
        allow_blank=True,
        trim_whitespace=True,
    )
    api_key_configured = serializers.SerializerMethodField()
    timeout_seconds = serializers.IntegerField(min_value=1, max_value=120)

    class Meta:
        model = AiModelConfig
        fields = [
            'id',
            'name',
            'base_url',
            'model_identifier',
            'api_key',
            'api_key_configured',
            'timeout_seconds',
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
        return bool(instance.api_key_encrypted)

    def validate_api_key(self, value):
        if value:
            return value
        if self.instance is None:
            raise serializers.ValidationError('API key is required.')
        return None

    def validate(self, attrs):
        attrs = super().validate(attrs)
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
