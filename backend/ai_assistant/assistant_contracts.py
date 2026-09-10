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
    'execution_scope_options',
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


class AiAssistantConversationMessageSerializer(StrictFieldsSerializer):
    role = serializers.ChoiceField(choices=['user', 'assistant'])
    content = serializers.CharField(max_length=1000, trim_whitespace=True)


class AiAssistantConversationContextSerializer(StrictFieldsSerializer):
    summary = serializers.CharField(
        max_length=1200,
        trim_whitespace=True,
        required=False,
        allow_blank=True,
    )
    recent_messages = AiAssistantConversationMessageSerializer(
        many=True,
        required=False,
        max_length=6,
    )


class AiAssistantQueryRequestSerializer(StrictFieldsSerializer):
    unexpected_fields_error_message = (
        'Only question, focus, and conversation_context are allowed.'
    )

    question = serializers.CharField(max_length=4000, trim_whitespace=True)
    focus = AiAssistantFocusSerializer(required=False)
    conversation_context = AiAssistantConversationContextSerializer(required=False)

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


class SearchTestCasesArgumentsSerializer(StrictFieldsSerializer):
    query = serializers.CharField(max_length=100, required=False)
    project_id = serializers.IntegerField(min_value=1, required=False)
    version_id = serializers.IntegerField(min_value=1, required=False)
    test_case_id = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(
        choices=['pass', 'fail', 'na', 'pending'],
        required=False,
    )
    limit = serializers.IntegerField(min_value=1, max_value=20, required=False, default=20)


class ExecutionSummaryArgumentsSerializer(StrictFieldsSerializer):
    project_id = serializers.IntegerField(min_value=1, required=False)
    version_id = serializers.IntegerField(min_value=1, required=False)
    test_case_id = serializers.IntegerField(min_value=1, required=False)
    assignee_id = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(
        choices=['pass', 'fail', 'na', 'pending'],
        required=False,
    )
    group_by = serializers.ChoiceField(
        choices=['project', 'version', 'status', 'assignee'],
        required=False,
    )


class VersionCaseCountsArgumentsSerializer(StrictFieldsSerializer):
    project_id = serializers.IntegerField(min_value=1, required=False)
    version_id = serializers.IntegerField(min_value=1, required=False)
    category = serializers.ChoiceField(
        choices=['dev_library', 'case_library'],
        required=False,
    )


class OperationLogSearchArgumentsSerializer(StrictFieldsSerializer):
    query = serializers.CharField(max_length=100, required=False)
    project_id = serializers.IntegerField(min_value=1, required=False)
    test_case_id = serializers.IntegerField(min_value=1, required=False)
    action = serializers.CharField(max_length=50, required=False)
    since = serializers.DateField(required=False)
    until = serializers.DateField(required=False)
    limit = serializers.IntegerField(min_value=1, max_value=20, required=False, default=20)

    def validate(self, attrs):
        since = attrs.get('since')
        until = attrs.get('until')
        if since and until and since > until:
            raise serializers.ValidationError({
                'non_field_errors': ['since must be on or before until.'],
            })
        return attrs


class PeopleSummaryArgumentsSerializer(StrictFieldsSerializer):
    role = serializers.ChoiceField(
        choices=['admin', 'manager', 'tester', 'member'],
        required=False,
    )
    department_id = serializers.IntegerField(min_value=1, required=False)
    is_active = serializers.BooleanField(required=False)
    limit = serializers.IntegerField(min_value=1, max_value=20, required=False, default=20)


class ProjectSummaryArgumentsSerializer(StrictFieldsSerializer):
    project_id = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(choices=['active', 'archived'], required=False)
    limit = serializers.IntegerField(min_value=1, max_value=20, required=False, default=20)


class NotificationSummaryArgumentsSerializer(StrictFieldsSerializer):
    include_user_notifications = serializers.BooleanField(required=False, default=False)


class AiModelSummaryArgumentsSerializer(StrictFieldsSerializer):
    enabled = serializers.BooleanField(required=False)
    current_only = serializers.BooleanField(required=False)


class ExecutionScopeOptionsArgumentsSerializer(StrictFieldsSerializer):
    pass


TOOL_ARGUMENT_SERIALIZERS = {
    'search_test_cases': SearchTestCasesArgumentsSerializer,
    'execution_summary': ExecutionSummaryArgumentsSerializer,
    'version_case_counts': VersionCaseCountsArgumentsSerializer,
    'operation_log_search': OperationLogSearchArgumentsSerializer,
    'people_summary': PeopleSummaryArgumentsSerializer,
    'project_summary': ProjectSummaryArgumentsSerializer,
    'notification_summary': NotificationSummaryArgumentsSerializer,
    'ai_model_summary': AiModelSummaryArgumentsSerializer,
    'execution_scope_options': ExecutionScopeOptionsArgumentsSerializer,
}


class AiAssistantToolCallSerializer(StrictFieldsSerializer):
    tool = serializers.ChoiceField(choices=sorted(ALLOWED_TOOL_NAMES))
    arguments = serializers.DictField(required=False, default=dict)

    def validate(self, attrs):
        arguments_serializer = TOOL_ARGUMENT_SERIALIZERS[attrs['tool']](
            data=attrs['arguments']
        )
        arguments_serializer.is_valid(raise_exception=True)
        attrs['arguments'] = arguments_serializer.validated_data
        return attrs


class AiAssistantToolPlanSerializer(StrictFieldsSerializer):
    calls = AiAssistantToolCallSerializer(many=True, min_length=1, max_length=3)
    skill_slug = serializers.CharField(
        required=False,
        allow_null=True,
        default=None,
        max_length=100,
    )


class AiAssistantSourceSerializer(StrictFieldsSerializer):
    kind = serializers.ChoiceField(choices=[
        'test_case',
        'project',
        'version',
        'activity_log',
        'execution',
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
