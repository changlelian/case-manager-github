from collections.abc import Mapping

from rest_framework import serializers


ALLOWED_TOOL_NAMES = {
    'search_test_cases',
    'execution_summary',
    'version_case_counts',
    'operation_log_search',
    'people_summary',
    'project_summary',
    'notification_summary',
    'ai_model_summary',
}


class AiAssistantPlanError(Exception):
    pass


class StrictFieldsSerializer(serializers.Serializer):
    unexpected_fields_error_message = 'Unexpected fields are not allowed.'
    check_unexpected_fields_in_to_internal_value = True

    def to_internal_value(self, data):
        if (
            self.check_unexpected_fields_in_to_internal_value
            and isinstance(data, Mapping)
        ):
            unexpected = set(data) - set(self.fields)
            if unexpected:
                raise serializers.ValidationError(
                    {'non_field_errors': [self.unexpected_fields_error_message]}
                )
        return super().to_internal_value(data)


class AiAssistantFocusSerializer(StrictFieldsSerializer):
    kind = serializers.ChoiceField(choices=['test_case'])
    id = serializers.IntegerField(min_value=1)


class AiAssistantQueryRequestSerializer(StrictFieldsSerializer):
    unexpected_fields_error_message = 'Only question and focus are allowed.'

    question = serializers.CharField(max_length=4000, trim_whitespace=True)
    focus = AiAssistantFocusSerializer(required=False)

    def validate_question(self, value):
        if not value.strip():
            raise serializers.ValidationError('Question cannot be blank.')
        return value.strip()

    def validate(self, attrs):
        unexpected = set(self.initial_data) - set(self.fields)
        if unexpected:
            raise serializers.ValidationError(
                {'non_field_errors': [self.unexpected_fields_error_message]}
            )
        return attrs


class AiAssistantToolCallSerializer(StrictFieldsSerializer):
    tool = serializers.ChoiceField(choices=sorted(ALLOWED_TOOL_NAMES))
    arguments = serializers.DictField(required=False, default=dict)


class AiAssistantToolPlanSerializer(StrictFieldsSerializer):
    calls = AiAssistantToolCallSerializer(many=True, min_length=1, max_length=3)


class AiAssistantSourceSerializer(StrictFieldsSerializer):
    kind = serializers.ChoiceField(choices=[
        'test_case',
        'project',
        'version',
        'activity_log',
        'user',
        'notification_setting',
        'ai_model',
    ])
    id = serializers.IntegerField(min_value=1)
    label = serializers.CharField(max_length=255)


class AiAssistantQueryResponseSerializer(StrictFieldsSerializer):
    answer = serializers.CharField()
    basis = serializers.CharField()
    sources = AiAssistantSourceSerializer(many=True)
