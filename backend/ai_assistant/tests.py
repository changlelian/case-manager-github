import json
import sqlite3
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, OperationalError, transaction
from django.test import TestCase, override_settings
from rest_framework import serializers, status
from rest_framework.test import APIClient

from accounts.models import User
from accounts.models import UserActivityLog
from notifications.models import Notification
from orgs.models import Department
from projects.models import Project, Version
from system_settings.models import SystemSetting
from testcases.models import TestCase as TestCaseModel, TestCaseLog
from . import services
from .assistant_access import (
    ACTIVITY_LOG_SAFE_FIELDS,
    AI_MODEL_SAFE_FIELDS,
    NOTIFICATION_CONFIG_SAFE_FIELDS,
    NOTIFICATION_SAFE_FIELDS,
    PROJECT_SAFE_FIELDS,
    SYSTEM_SETTING_SAFE_FIELDS,
    TEST_CASE_LOG_SAFE_FIELDS,
    TEST_CASE_SAFE_FIELDS,
    USER_SAFE_FIELDS,
    VERSION_SAFE_FIELDS,
    accessible_activity_logs,
    accessible_ai_models,
    accessible_notifications,
    accessible_projects,
    accessible_system_settings,
    accessible_test_case_logs,
    accessible_test_cases_for_agent,
    accessible_users,
    accessible_versions,
    has_ai_read_access,
)
from .assistant_contracts import (
    AiAssistantPlanError,
    AiAssistantFocusSerializer,
    AiAssistantQueryRequestSerializer,
    AiAssistantQueryResponseSerializer,
    AiAssistantSourceSerializer,
    AiAssistantToolCallSerializer,
    AiAssistantToolPlanSerializer,
)
from .assistant_service import (
    AiAssistantClarificationError,
    AiAssistantReadAccessDeniedError,
    AssistantFocusNotFoundError,
    answer_assistant_question,
)
from .assistant_tools import execute_tool
from .models import AiModelConfig
from .serializers import AiChatRequestSerializer, AiModelConfigSerializer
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


class AiAssistantContractTests(TestCase):
    def test_tool_plan_normalizes_valid_bounded_arguments_for_each_tool(self):
        cases = (
            (
                'search_test_cases',
                {
                    'query': '登录',
                    'project_id': 1,
                    'version_id': 2,
                    'status': 'pass',
                },
                {
                    'query': '登录',
                    'project_id': 1,
                    'version_id': 2,
                    'status': 'pass',
                    'limit': 20,
                },
            ),
            (
                'execution_summary',
                {
                    'project_id': 1,
                    'version_id': 2,
                    'assignee_id': 3,
                    'status': 'fail',
                    'group_by': 'assignee',
                },
                {
                    'project_id': 1,
                    'version_id': 2,
                    'assignee_id': 3,
                    'status': 'fail',
                    'group_by': 'assignee',
                },
            ),
            (
                'version_case_counts',
                {
                    'project_id': 1,
                    'version_id': 2,
                    'category': 'dev_library',
                },
                {
                    'project_id': 1,
                    'version_id': 2,
                    'category': 'dev_library',
                },
            ),
            (
                'operation_log_search',
                {
                    'query': '执行',
                    'project_id': 1,
                    'test_case_id': 2,
                    'action': 'updated',
                    'since': '2026-01-01',
                    'until': '2026-01-31',
                },
                {
                    'query': '执行',
                    'project_id': 1,
                    'test_case_id': 2,
                    'action': 'updated',
                    'since': date(2026, 1, 1),
                    'until': date(2026, 1, 31),
                    'limit': 20,
                },
            ),
            (
                'people_summary',
                {
                    'role': 'tester',
                    'department_id': 1,
                    'is_active': True,
                },
                {
                    'role': 'tester',
                    'department_id': 1,
                    'is_active': True,
                    'limit': 20,
                },
            ),
            (
                'project_summary',
                {'project_id': 1, 'status': 'active'},
                {'project_id': 1, 'status': 'active', 'limit': 20},
            ),
            (
                'notification_summary',
                {},
                {'include_user_notifications': False},
            ),
            (
                'ai_model_summary',
                {'enabled': True, 'current_only': False},
                {'enabled': True, 'current_only': False},
            ),
        )

        for tool, arguments, expected_arguments in cases:
            with self.subTest(tool=tool):
                serializer = AiAssistantToolPlanSerializer(data={'calls': [{
                    'tool': tool,
                    'arguments': arguments,
                }]})

                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertEqual(
                    serializer.validated_data['calls'][0]['arguments'],
                    expected_arguments,
                )

    def test_tool_plan_rejects_malformed_arguments_for_each_tool(self):
        cases = (
            ('search_test_cases', {'limit': 21}),
            ('execution_summary', {'status': 'unknown'}),
            ('version_case_counts', {'project_id': 0}),
            ('operation_log_search', {
                'since': '2026-02-01',
                'until': '2026-01-01',
            }),
            ('people_summary', {'role': 'owner'}),
            ('project_summary', {'status': 'deleted'}),
            ('notification_summary', {'include_user_notifications': None}),
            ('ai_model_summary', {'enabled': 'not-a-boolean'}),
        )

        for tool, arguments in cases:
            with self.subTest(tool=tool):
                serializer = AiAssistantToolPlanSerializer(data={'calls': [{
                    'tool': tool,
                    'arguments': arguments,
                }]})

                self.assertFalse(serializer.is_valid())
                self.assertIsInstance(serializer.errors, dict)

    def test_search_test_cases_rejects_unbounded_or_arbitrary_filters(self):
        for arguments in (
            {'page_size': 1000000000},
            {'arbitrary_filter': 'all'},
        ):
            with self.subTest(arguments=arguments):
                serializer = AiAssistantToolPlanSerializer(data={'calls': [{
                    'tool': 'search_test_cases',
                    'arguments': arguments,
                }]})

                self.assertFalse(serializer.is_valid())
                self.assertIsInstance(serializer.errors, dict)

    def test_unknown_fields_return_readable_serializer_errors(self):
        cases = (
            (
                AiAssistantQueryRequestSerializer,
                {'question': '查询', 'page_text': '不得传递的页面正文'},
            ),
            (
                AiAssistantFocusSerializer,
                {
                    'kind': 'test_case',
                    'id': 1,
                    'page_text': '不得传递的页面正文',
                },
            ),
            (
                AiAssistantToolCallSerializer,
                {
                    'tool': 'search_test_cases',
                    'arguments': {},
                    'page_text': '不得传递的页面正文',
                },
            ),
            (
                AiAssistantSourceSerializer,
                {
                    'kind': 'test_case',
                    'id': 1,
                    'label': '登录测试',
                    'page_text': '不得传递的页面正文',
                },
            ),
            (
                AiAssistantQueryResponseSerializer,
                {
                    'answer': '回答',
                    'basis': '依据',
                    'sources': [],
                    'page_text': '不得传递的页面正文',
                },
            ),
        )

        for serializer_class, payload in cases:
            with self.subTest(serializer_class=serializer_class.__name__):
                serializer = serializer_class(data=payload)

                self.assertFalse(serializer.is_valid())
                self.assertIsInstance(serializer.errors, dict)
                self.assertIn('non_field_errors', serializer.errors)
                with self.assertRaises(serializers.ValidationError):
                    serializer_class(data=payload).is_valid(raise_exception=True)

    def test_assistant_request_rejects_page_body_and_accepts_optional_test_case_focus(self):
        serializer = AiAssistantQueryRequestSerializer(data={
            'question': 'V2 有多少失败执行？',
            'focus': {'kind': 'test_case', 'id': 42},
        })

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data['focus'],
            {'kind': 'test_case', 'id': 42},
        )

        rejected = AiAssistantQueryRequestSerializer(data={
            'question': '查询',
            'page_text': '不得传递的页面正文',
        })
        self.assertFalse(rejected.is_valid())

    def test_assistant_request_rejects_blank_question_and_invalid_focus(self):
        for payload in (
            {'question': '   '},
            {'question': '查询', 'focus': {'kind': 'project', 'id': 1}},
            {'question': '查询', 'focus': {'kind': 'test_case', 'id': 0}},
            {
                'question': '查询',
                'focus': {
                    'kind': 'test_case',
                    'id': 1,
                    'page_text': '不得传递的页面正文',
                },
            },
        ):
            with self.subTest(payload=payload):
                self.assertFalse(AiAssistantQueryRequestSerializer(data=payload).is_valid())

    def test_tool_plan_rejects_unknown_tool_and_fourth_call(self):
        serializer = AiAssistantToolPlanSerializer(data={'calls': [
            {'tool': 'search_test_cases', 'arguments': {}},
            {'tool': 'execution_summary', 'arguments': {}},
            {'tool': 'version_case_counts', 'arguments': {}},
            {'tool': 'people_summary', 'arguments': {}},
        ]})

        self.assertFalse(serializer.is_valid())
        self.assertFalse(AiAssistantToolPlanSerializer(data={
            'calls': [{'tool': 'unknown_tool', 'arguments': {}}],
        }).is_valid())

    def test_tool_plan_accepts_one_to_three_calls_and_rejects_unknown_call_fields(self):
        for calls in (
            [{'tool': 'search_test_cases', 'arguments': {}}],
            [
                {'tool': 'execution_summary', 'arguments': {}},
                {'tool': 'version_case_counts'},
            ],
            [
                {'tool': 'operation_log_search', 'arguments': {}},
                {'tool': 'people_summary', 'arguments': {}},
                {'tool': 'project_summary', 'arguments': {}},
            ],
        ):
            with self.subTest(calls=calls):
                serializer = AiAssistantToolPlanSerializer(data={'calls': calls})
                self.assertTrue(serializer.is_valid(), serializer.errors)

        self.assertFalse(AiAssistantToolPlanSerializer(data={
            'calls': [{
                'tool': 'search_test_cases',
                'arguments': {},
                'page_text': '不得传递的页面正文',
            }],
        }).is_valid())

    def test_focus_and_source_reject_invalid_or_untrusted_input(self):
        for payload in (
            {'kind': 'unknown', 'id': 1},
            {'kind': 'test_case', 'id': 0},
            {'kind': 'test_case', 'id': 1, 'page_text': '不得传递的页面正文'},
        ):
            with self.subTest(focus=payload):
                self.assertFalse(AiAssistantFocusSerializer(data=payload).is_valid())

        for payload in (
            {'kind': 'unknown', 'id': 1, 'label': 'Unknown'},
            {'kind': 'test_case', 'id': 0, 'label': 'Invalid ID'},
            {
                'kind': 'test_case',
                'id': 1,
                'label': 'Case 1',
                'page_text': '不得传递的页面正文',
            },
        ):
            with self.subTest(source=payload):
                self.assertFalse(AiAssistantSourceSerializer(data=payload).is_valid())

        execution_source = AiAssistantSourceSerializer(data={
            'kind': 'execution',
            'id': 1,
            'label': '登录测试执行',
        })
        self.assertTrue(execution_source.is_valid(), execution_source.errors)

    def test_response_validates_answer_basis_and_sources(self):
        serializer = AiAssistantQueryResponseSerializer(data={
            'answer': 'V2 有 2 个失败执行。',
            'basis': '执行记录汇总。',
            'sources': [{'kind': 'test_case', 'id': 42, 'label': '登录测试'}],
        })

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['answer'], 'V2 有 2 个失败执行。')
        self.assertEqual(serializer.validated_data['basis'], '执行记录汇总。')
        self.assertEqual(
            serializer.validated_data['sources'],
            [{'kind': 'test_case', 'id': 42, 'label': '登录测试'}],
        )
        self.assertFalse(AiAssistantQueryResponseSerializer(data={
            'answer': '回答',
            'basis': '依据',
            'sources': [],
            'page_text': '不得传递的页面正文',
        }).is_valid())


class AiAssistantAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='agent-admin',
            password='Password123',
            role=User.Roles.ADMIN,
        )
        self.owner = User.objects.create_user(
            username='agent-owner',
            password='Password123',
            role=User.Roles.MANAGER,
        )
        self.member = User.objects.create_user(
            username='agent-member',
            password='Password123',
            role=User.Roles.MEMBER,
        )
        self.outsider = User.objects.create_user(
            username='agent-outsider',
            password='Password123',
            role=User.Roles.MEMBER,
        )
        User.objects.filter(pk__in=[
            self.admin.pk,
            self.owner.pk,
            self.member.pk,
            self.outsider.pk,
        ]).update(must_change_password=False)
        self.admin.refresh_from_db()
        self.owner.refresh_from_db()
        self.member.refresh_from_db()
        self.outsider.refresh_from_db()
        self.visible_project = Project.objects.create(
            name='Visible project',
            owner=self.owner,
        )
        self.visible_project.members.add(self.member)
        self.hidden_project = Project.objects.create(
            name='Hidden project',
            owner=self.outsider,
        )
        self.visible_version = Version.objects.create(
            project=self.visible_project,
            name='Visible version',
        )
        self.hidden_version = Version.objects.create(
            project=self.hidden_project,
            name='Hidden version',
        )
        self.visible_case = TestCaseModel.objects.create(
            project=self.visible_project,
            version=self.visible_version,
            title='Visible case',
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.deleted_case = TestCaseModel.objects.create(
            project=self.visible_project,
            version=self.visible_version,
            title='Deleted case',
            created_by=self.owner,
            updated_by=self.owner,
            is_deleted=True,
        )
        self.hidden_case = TestCaseModel.objects.create(
            project=self.hidden_project,
            version=self.hidden_version,
            title='Hidden case',
            created_by=self.outsider,
            updated_by=self.outsider,
        )
        self.visible_log = TestCaseLog.objects.create(
            test_case=self.visible_case,
            operator=self.owner,
            action='update',
            content='Visible log content must stay private',
        )
        self.deleted_log = TestCaseLog.objects.create(
            test_case=self.deleted_case,
            operator=self.owner,
            action='delete',
            content='Deleted log content must stay private',
        )
        self.hidden_log = TestCaseLog.objects.create(
            test_case=self.hidden_case,
            operator=self.outsider,
            action='update',
            content='Hidden log content must stay private',
        )
        self.member_activity = UserActivityLog.objects.create(
            user=self.member,
            action='Member viewed dashboard',
            details='Member activity details must stay private',
            ip_address='192.0.2.11',
        )
        self.outsider_activity = UserActivityLog.objects.create(
            user=self.outsider,
            action='Outsider viewed dashboard',
            details='Outsider activity details must stay private',
            ip_address='192.0.2.12',
        )
        self.member_notification = Notification.objects.create(
            recipient=self.member,
            title='Member notification title',
            message='Member notification body',
            link='/private/member',
        )
        self.outsider_notification = Notification.objects.create(
            recipient=self.outsider,
            title='Outsider notification title',
            message='Outsider notification body',
            link='/private/outsider',
        )
        self.setting = SystemSetting.objects.create(
            key='feishu_webhook',
            value='https://webhook.example.test/secret',
            description='Feishu notification webhook',
        )
        self.ai_model = AiModelConfig.objects.create(
            name='Private AI model',
            endpoint='https://provider.example.test/v1',
            model_name='private-model',
            api_key_encrypted='encrypted-api-key',
        )

    def test_member_cannot_access_other_project_or_soft_deleted_case_and_log(self):
        self.assertEqual(
            set(accessible_projects(self.member).values_list('id', flat=True)),
            {self.visible_project.id},
        )
        self.assertEqual(
            set(accessible_versions(self.member).values_list('id', flat=True)),
            {self.visible_version.id},
        )
        self.assertEqual(
            set(accessible_test_cases_for_agent(self.member).values_list('id', flat=True)),
            {self.visible_case.id},
        )
        self.assertEqual(
            set(accessible_test_case_logs(self.member).values_list('id', flat=True)),
            {self.visible_log.id},
        )

    def test_member_sees_only_own_activity_and_notifications_without_management_data(self):
        self.assertEqual(
            set(accessible_activity_logs(self.member).values_list('id', flat=True)),
            {self.member_activity.id},
        )
        self.assertEqual(
            set(accessible_notifications(self.member).values_list('id', flat=True)),
            {self.member_notification.id},
        )
        self.assertFalse(accessible_users(self.member).exists())
        self.assertFalse(accessible_system_settings(self.member).exists())
        self.assertFalse(accessible_ai_models(self.member).exists())

    def test_admin_receives_management_querysets(self):
        self.assertEqual(
            set(accessible_projects(self.admin).values_list('id', flat=True)),
            {self.visible_project.id, self.hidden_project.id},
        )
        self.assertEqual(
            set(accessible_versions(self.admin).values_list('id', flat=True)),
            {self.visible_version.id, self.hidden_version.id},
        )
        self.assertEqual(
            set(accessible_test_cases_for_agent(self.admin).values_list('id', flat=True)),
            {self.visible_case.id, self.hidden_case.id},
        )
        self.assertEqual(
            set(accessible_test_case_logs(self.admin).values_list('id', flat=True)),
            {self.visible_log.id, self.hidden_log.id},
        )
        self.assertEqual(
            set(accessible_activity_logs(self.admin).values_list('id', flat=True)),
            {self.member_activity.id, self.outsider_activity.id},
        )
        self.assertEqual(
            set(accessible_users(self.admin).values_list('id', flat=True)),
            {self.admin.id, self.owner.id, self.member.id, self.outsider.id},
        )
        self.assertEqual(
            set(accessible_system_settings(self.admin).values_list('id', flat=True)),
            {self.setting.id},
        )
        self.assertEqual(
            set(accessible_ai_models(self.admin).values_list('id', flat=True)),
            {self.ai_model.id},
        )

    def test_password_change_gate_blocks_every_ai_read_queryset(self):
        self.assertTrue(has_ai_read_access(self.admin))
        self.admin.must_change_password = True
        self.admin.save(update_fields=['must_change_password'])

        querysets = (
            accessible_projects(self.admin),
            accessible_versions(self.admin),
            accessible_test_cases_for_agent(self.admin),
            accessible_test_case_logs(self.admin),
            accessible_activity_logs(self.admin),
            accessible_notifications(self.admin),
            accessible_users(self.admin),
            accessible_system_settings(self.admin),
            accessible_ai_models(self.admin),
        )

        self.assertFalse(has_ai_read_access(self.admin))
        for queryset in querysets:
            with self.subTest(model=queryset.model.__name__):
                self.assertFalse(queryset.exists())

    def test_ai_read_access_requires_an_explicit_completed_password_change(self):
        for user in (
            SimpleNamespace(is_authenticated=True),
            SimpleNamespace(is_authenticated=True, must_change_password=True),
            SimpleNamespace(is_authenticated=False, must_change_password=False),
        ):
            with self.subTest(user=user):
                self.assertFalse(has_ai_read_access(user))

    def test_field_allowlists_are_immutable_and_exclude_sensitive_content(self):
        allowlists = (
            TEST_CASE_SAFE_FIELDS,
            VERSION_SAFE_FIELDS,
            PROJECT_SAFE_FIELDS,
            TEST_CASE_LOG_SAFE_FIELDS,
            ACTIVITY_LOG_SAFE_FIELDS,
            USER_SAFE_FIELDS,
            SYSTEM_SETTING_SAFE_FIELDS,
            NOTIFICATION_CONFIG_SAFE_FIELDS,
            NOTIFICATION_SAFE_FIELDS,
            AI_MODEL_SAFE_FIELDS,
        )
        forbidden_fields = {
            'preconditions', 'steps', 'test_data', 'expected',
            'email', 'password', 'jwt_version', 'must_change_password',
            'details', 'content', 'ip_address', 'value',
            'endpoint', 'api_key_encrypted', 'message', 'link',
        }

        for allowlist in allowlists:
            with self.subTest(allowlist=allowlist):
                self.assertIsInstance(allowlist, tuple)
                self.assertFalse(forbidden_fields.intersection(allowlist))

        self.assertEqual(NOTIFICATION_SAFE_FIELDS, ('is_read',))
        self.assertNotIn('title', NOTIFICATION_SAFE_FIELDS)
        self.assertIn('title', TEST_CASE_SAFE_FIELDS)
        self.assertIn('model_name', AI_MODEL_SAFE_FIELDS)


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

    def test_reusing_the_same_base_url_does_not_require_an_api_key(self):
        config = self.create_model('Existing model')

        response = self.admin_client.patch(
            self.detail_url(config),
            {'base_url': 'https://api.example.com/v1'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['api_key_configured'])

    def test_changing_base_url_requires_a_non_empty_api_key(self):
        for index, payload in enumerate((
            {'base_url': 'https://new-api.example.com/v1'},
            {'base_url': 'https://new-api.example.com/v1', 'api_key': ''},
        )):
            with self.subTest(payload=payload):
                config = self.create_model(f'Existing model {index}')
                response = self.admin_client.patch(
                    self.detail_url(config),
                    payload,
                    format='json',
                )

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('api_key', response.data)
                config.refresh_from_db()
                self.assertEqual(config.endpoint, 'https://api.example.com/v1')
                self.assertEqual(
                    decrypt_api_key(config.api_key_encrypted),
                    'secret-token',
                )

    def test_changing_base_url_with_a_new_api_key_replaces_the_encrypted_key(self):
        config = self.create_model('Existing model')

        response = self.admin_client.patch(
            self.detail_url(config),
            {
                'base_url': 'https://new-api.example.com/v1',
                'api_key': 'new-secret-token',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['base_url'], 'https://new-api.example.com/v1')
        self.assertTrue(response.data['api_key_configured'])
        self.assertNotIn('api_key', response.data)
        self.assertNotIn('api_key_encrypted', response.data)
        config.refresh_from_db()
        self.assertEqual(
            decrypt_api_key(config.api_key_encrypted),
            'new-secret-token',
        )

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


@override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class AiChatApiTests(TestCase):
    chat_url = '/api/ai/chat/'

    def setUp(self):
        self.owner = User.objects.create_user(
            username='case-owner',
            password='Password123',
            role=User.Roles.MANAGER,
        )
        self.member = User.objects.create_user(
            username='case-member',
            password='Password123',
            role=User.Roles.MEMBER,
        )
        self.outsider = User.objects.create_user(
            username='case-outsider',
            password='Password123',
            role=User.Roles.MEMBER,
        )
        self.admin = User.objects.create_user(
            username='case-admin',
            password='Password123',
            role=User.Roles.ADMIN,
        )
        User.objects.filter(
            pk__in=[
                self.owner.pk,
                self.member.pk,
                self.outsider.pk,
                self.admin.pk,
            ]
        ).update(must_change_password=False)
        self.owner.refresh_from_db()
        self.member.refresh_from_db()
        self.outsider.refresh_from_db()
        self.admin.refresh_from_db()

        self.project = Project.objects.create(name='Private project', owner=self.owner)
        self.project.members.add(self.member)
        self.case = TestCaseModel.objects.create(
            project=self.project,
            title='TITLE_MUST_NOT_REACH_PROVIDER',
            preconditions='PRECONDITIONS_MUST_NOT_REACH_PROVIDER',
            steps='SELECTED_STEPS_REACH_PROVIDER',
            test_data='TEST_DATA_MUST_NOT_REACH_PROVIDER',
            expected='EXPECTED_MUST_NOT_REACH_PROVIDER',
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.member_client = APIClient()
        self.member_client.force_authenticate(user=self.member)
        self.outsider_client = APIClient()
        self.outsider_client.force_authenticate(user=self.outsider)
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(user=self.admin)

    def create_current_model(self):
        return AiModelConfig.objects.create(
            name='Current chat model',
            endpoint='https://provider.example.com/v1/',
            model_name='configured-model',
            api_key_encrypted=encrypt_api_key('provider-secret'),
            timeout_seconds=37,
            is_enabled=True,
            is_current=True,
        )

    def provider_response(self, content='Provider answer'):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            'choices': [{'message': {'content': content}}],
        }
        return response

    def post_question(self, client, **overrides):
        payload = {
            'test_case_id': self.case.pk,
            'question': '  How should I verify this?  ',
            'context_fields': ['steps'],
        }
        payload.update(overrides)
        return client.post(self.chat_url, payload, format='json')

    def test_chat_uses_only_selected_database_context_with_configured_provider(self):
        self.create_current_model()
        provider_response = self.provider_response('Read-only answer')

        with patch(
            'ai_assistant.services.requests.post',
            return_value=provider_response,
        ) as post:
            response = self.post_question(self.member_client)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {
            'answer': 'Read-only answer',
            'context_fields': ['steps'],
        })
        post.assert_called_once()
        self.assertEqual(
            post.call_args.args[0],
            'https://provider.example.com/v1/chat/completions',
        )
        self.assertEqual(
            post.call_args.kwargs['headers']['Authorization'],
            'Bearer provider-secret',
        )
        self.assertEqual(post.call_args.kwargs['timeout'], 37)
        request_body = post.call_args.kwargs['json']
        self.assertEqual(request_body['model'], 'configured-model')
        prompt = '\n'.join(message['content'] for message in request_body['messages'])
        self.assertIn('SELECTED_STEPS_REACH_PROVIDER', prompt)
        self.assertNotIn('TITLE_MUST_NOT_REACH_PROVIDER', prompt)
        self.assertNotIn('PRECONDITIONS_MUST_NOT_REACH_PROVIDER', prompt)
        self.assertNotIn('TEST_DATA_MUST_NOT_REACH_PROVIDER', prompt)
        self.assertNotIn('EXPECTED_MUST_NOT_REACH_PROVIDER', prompt)
        self.assertEqual(self.case.steps, 'SELECTED_STEPS_REACH_PROVIDER')

    def test_chat_rejects_case_text_supplied_outside_the_request_contract(self):
        response = self.post_question(
            self.member_client,
            preconditions='ATTACKER_CONTROLLED_CASE_TEXT',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn('ATTACKER_CONTROLLED_CASE_TEXT', str(response.data))

    def test_context_fields_silently_drop_unknown_values_and_keep_first_order(self):
        serializer = AiChatRequestSerializer(data={
            'test_case_id': self.case.pk,
            'question': '  question  ',
            'context_fields': ['steps', 'unknown', 'steps', 'expected', 'title'],
        })

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['question'], 'question')
        self.assertEqual(serializer.validated_data['context_fields'], ['steps', 'expected'])

    def test_chat_returns_404_for_unavailable_or_deleted_cases(self):
        self.create_current_model()

        response = self.post_question(self.outsider_client)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        self.case.is_deleted = True
        self.case.save(update_fields=['is_deleted'])
        response = self.post_question(self.member_client)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_chat_returns_safe_unconfigured_response(self):
        response = self.post_question(self.member_client)

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data, {
            'code': 'ai_model_not_configured',
            'detail': 'AI 服务尚未配置。',
        })

    def test_chat_returns_safe_timeout_response(self):
        self.create_current_model()

        with patch(
            'ai_assistant.services.requests.post',
            side_effect=services.requests.Timeout,
        ):
            response = self.post_question(self.member_client)

        self.assertEqual(response.status_code, status.HTTP_504_GATEWAY_TIMEOUT)
        self.assertEqual(response.data, {
            'code': 'ai_provider_timeout',
            'detail': 'AI 服务响应超时，请稍后重试。',
        })

    def test_chat_returns_safe_provider_error_for_http_and_invalid_responses(self):
        self.create_current_model()
        http_error_response = Mock()
        http_error_response.raise_for_status.side_effect = services.requests.HTTPError()
        invalid_response = self.provider_response()
        invalid_response.json.return_value = {'choices': []}

        for provider_response in (http_error_response, invalid_response):
            with self.subTest(provider_response=provider_response):
                with patch(
                    'ai_assistant.services.requests.post',
                    return_value=provider_response,
                ):
                    response = self.post_question(self.member_client)

                self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
                self.assertEqual(response.data, {
                    'code': 'ai_provider_error',
                    'detail': 'AI 服务暂时不可用，请稍后重试。',
                })

    def test_chat_requires_authenticated_user_and_completed_password_change(self):
        unauthenticated = APIClient().post(
            self.chat_url,
            {
                'test_case_id': self.case.pk,
                'question': 'question',
                'context_fields': [],
            },
            format='json',
        )
        self.assertEqual(unauthenticated.status_code, status.HTTP_401_UNAUTHORIZED)

        self.member.must_change_password = True
        self.member.save(update_fields=['must_change_password'])
        response = self.post_question(self.member_client)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_chat_about_any_non_deleted_case(self):
        self.create_current_model()

        with patch(
            'ai_assistant.services.requests.post',
            return_value=self.provider_response(),
        ):
            response = self.post_question(self.admin_client)

        self.assertEqual(response.status_code, status.HTTP_200_OK)


class AiAssistantToolTests(TestCase):
    """Query tools must remain permission-bound, small, and safe for prompting."""

    def setUp(self):
        self.department = Department.objects.create(name='QA')
        self.admin = User.objects.create_user(
            username='tool-admin',
            password='Password123',
            email='admin-private@example.test',
            role=User.Roles.ADMIN,
            department=self.department,
        )
        self.owner = User.objects.create_user(
            username='tool-owner',
            password='Password123',
            email='owner-private@example.test',
            role=User.Roles.MANAGER,
            department=self.department,
        )
        self.member = User.objects.create_user(
            username='tool-member',
            password='Password123',
            email='member-private@example.test',
            role=User.Roles.TESTER,
            department=self.department,
        )
        self.outsider = User.objects.create_user(
            username='tool-outsider',
            password='Password123',
            email='outsider-private@example.test',
            role=User.Roles.MEMBER,
        )
        User.objects.filter(pk__in=[
            self.admin.pk,
            self.owner.pk,
            self.member.pk,
            self.outsider.pk,
        ]).update(must_change_password=False)
        for user in (self.admin, self.owner, self.member, self.outsider):
            user.refresh_from_db()

        self.visible_project = Project.objects.create(
            name='Visible project',
            code='VISIBLE',
            owner=self.owner,
            department=self.department,
        )
        self.visible_project.members.add(self.member)
        self.hidden_project = Project.objects.create(
            name='Hidden project',
            code='HIDDEN',
            owner=self.outsider,
        )
        self.dev_version = Version.objects.create(
            project=self.visible_project,
            name='Visible execution V1',
            category=Version.Category.DEV_LIBRARY,
            status=Version.Status.ACTIVE,
        )
        self.case_version = Version.objects.create(
            project=self.visible_project,
            name='Visible baseline V1',
            category=Version.Category.TEST_LIBRARY,
        )
        self.hidden_version = Version.objects.create(
            project=self.hidden_project,
            name='Hidden execution V1',
            category=Version.Category.DEV_LIBRARY,
        )
        self.visible_pass = TestCaseModel.objects.create(
            project=self.visible_project,
            version=self.dev_version,
            title='Visible login pass',
            module='Authentication',
            test_item='Login',
            priority='P1',
            status=TestCaseModel.Status.PASS,
            assigned_to=self.member,
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.visible_fail = TestCaseModel.objects.create(
            project=self.visible_project,
            version=self.dev_version,
            title='Visible login fail',
            module='Authentication',
            test_item='Login',
            priority='P2',
            status=TestCaseModel.Status.FAIL,
            assigned_to=self.owner,
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.visible_baseline = TestCaseModel.objects.create(
            project=self.visible_project,
            version=self.case_version,
            title='Visible baseline case',
            status=TestCaseModel.Status.PENDING,
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.hidden_case = TestCaseModel.objects.create(
            project=self.hidden_project,
            version=self.hidden_version,
            title='Hidden login case',
            status=TestCaseModel.Status.FAIL,
            created_by=self.outsider,
            updated_by=self.outsider,
        )
        self.deleted_case = TestCaseModel.objects.create(
            project=self.visible_project,
            version=self.dev_version,
            title='Deleted login case',
            status=TestCaseModel.Status.FAIL,
            is_deleted=True,
            created_by=self.owner,
            updated_by=self.owner,
        )
        TestCaseLog.objects.create(
            test_case=self.visible_fail,
            operator=self.member,
            action='updated',
            content='case secret content',
        )
        TestCaseLog.objects.create(
            test_case=self.hidden_case,
            operator=self.outsider,
            action='updated',
            content='hidden case secret content',
        )
        UserActivityLog.objects.create(
            user=self.member,
            action='login',
            details='activity private detail',
            ip_address='10.1.2.3',
        )
        UserActivityLog.objects.create(
            user=self.outsider,
            action='login',
            details='outsider private detail',
            ip_address='10.1.2.4',
        )
        Notification.objects.create(
            recipient=self.member,
            title='private notification title',
            message='notification body',
            link='/private/notification',
            is_read=False,
        )
        SystemSetting.objects.create(
            key='wecom_webhook',
            value='webhook secret',
            description='Webhook configuration secret',
        )
        SystemSetting.objects.create(
            key='feishu_webhook',
            value='feishu webhook secret',
            description='Feishu configuration secret',
        )
        self.ai_model = AiModelConfig.objects.create(
            name='Configured model',
            endpoint='https://endpoint.example.test/v1/',
            model_name='safe-model-name',
            api_key_encrypted='api key',
            timeout_seconds=45,
            is_enabled=True,
            is_current=True,
        )

    def test_all_tools_return_expected_readonly_summaries(self):
        results = {
            'search_test_cases': execute_tool(
                self.admin,
                'search_test_cases',
                {'query': 'login'},
            ),
            'execution_summary': execute_tool(
                self.admin,
                'execution_summary',
                {'group_by': 'status'},
            ),
            'version_case_counts': execute_tool(
                self.admin,
                'version_case_counts',
                {
                    'version_id': self.dev_version.pk,
                    'category': Version.Category.DEV_LIBRARY,
                },
            ),
            'operation_log_search': execute_tool(
                self.admin,
                'operation_log_search',
                {'action': 'updated'},
            ),
            'people_summary': execute_tool(
                self.admin,
                'people_summary',
                {'role': User.Roles.TESTER},
            ),
            'project_summary': execute_tool(
                self.admin,
                'project_summary',
                {'status': Project.Status.ACTIVE},
            ),
            'notification_summary': execute_tool(
                self.admin,
                'notification_summary',
                {'include_user_notifications': True},
            ),
            'ai_model_summary': execute_tool(
                self.admin,
                'ai_model_summary',
                {'current_only': True},
            ),
        }

        self.assertEqual(set(results), {
            'search_test_cases', 'execution_summary', 'version_case_counts',
            'operation_log_search', 'people_summary', 'project_summary',
            'notification_summary', 'ai_model_summary',
        })
        for tool, result in results.items():
            with self.subTest(tool=tool):
                self.assertEqual(set(result), {
                    'tool', 'basis', 'records', 'metrics', 'sources',
                })
                self.assertEqual(result['tool'], tool)
                self.assertLessEqual(len(result['records']), 20)
                self.assertLessEqual(len(result['sources']), 20)
                self.assertTrue(all(source['id'] > 0 for source in result['sources']))

        self.assertEqual(
            {record['id'] for record in results['search_test_cases']['records']},
            {self.visible_pass.pk, self.visible_fail.pk, self.hidden_case.pk},
        )
        self.assertEqual(results['execution_summary']['metrics']['total'], 3)
        self.assertEqual(results['execution_summary']['metrics']['status_counts'], {
            'pass': 1, 'fail': 2, 'na': 0, 'pending': 0,
        })
        member_execution = execute_tool(
            self.admin,
            'execution_summary',
            {'assignee_id': self.member.pk},
        )
        owner_execution = execute_tool(
            self.admin,
            'execution_summary',
            {'assignee_id': self.owner.pk},
        )
        self.assertEqual(member_execution['metrics']['total'], 1)
        self.assertEqual(member_execution['metrics']['status_counts']['pass'], 1)
        self.assertEqual(owner_execution['metrics']['total'], 1)
        self.assertEqual(owner_execution['metrics']['status_counts']['fail'], 1)
        version_counts = {
            record['id']: record['case_count']
            for record in results['version_case_counts']['records']
        }
        self.assertEqual(version_counts[self.dev_version.pk], 2)
        self.assertEqual(len(results['operation_log_search']['records']), 2)
        self.assertEqual(results['people_summary']['metrics']['total'], 1)
        self.assertEqual(results['project_summary']['metrics']['total'], 2)
        self.assertEqual(
            results['notification_summary']['metrics']['notification_count'], 0,
        )
        self.assertEqual(
            results['notification_summary']['records'],
            [
                {'channel': 'feishu', 'configured': True},
                {'channel': 'wecom', 'configured': True},
            ],
        )
        self.assertEqual(results['ai_model_summary']['records'][0]['id'], self.ai_model.pk)

    def test_member_permissions_restrict_cross_project_and_admin_data(self):
        cases = execute_tool(self.member, 'search_test_cases', {'query': 'login'})
        self.assertEqual(
            {record['id'] for record in cases['records']},
            {self.visible_pass.pk, self.visible_fail.pk},
        )
        execution = execute_tool(self.member, 'execution_summary', {})
        self.assertEqual(execution['metrics']['total'], 2)
        self.assertNotIn(
            self.hidden_case.pk,
            {source['id'] for source in execution['sources']},
        )
        self.assertEqual(
            execute_tool(self.member, 'people_summary', {})['records'],
            [],
        )
        notifications = execute_tool(
            self.member,
            'notification_summary',
            {'include_user_notifications': True},
        )
        self.assertGreaterEqual(notifications['metrics']['notification_count'], 1)
        self.assertEqual(notifications['records'], [])
        self.assertEqual(
            execute_tool(self.member, 'ai_model_summary', {})['records'],
            [],
        )

        self.admin.must_change_password = True
        self.admin.save(update_fields=['must_change_password'])
        blocked_admin = execute_tool(
            self.admin,
            'notification_summary',
            {'include_user_notifications': True},
        )
        self.assertEqual(blocked_admin['records'], [])
        self.assertEqual(blocked_admin['sources'], [])

    def test_notification_summary_only_reads_personal_statistics_when_enabled(self):
        with patch('ai_assistant.assistant_tools.accessible_notifications') as scoped:
            admin_default = execute_tool(
                self.admin,
                'notification_summary',
                {},
            )
        scoped.assert_not_called()
        self.assertEqual(
            admin_default['metrics'],
            {'include_user_notifications': False},
        )
        self.assertNotIn('notification_count', admin_default['metrics'])
        self.assertNotIn('unread_count', admin_default['metrics'])
        self.assertEqual(
            admin_default['records'],
            [
                {'channel': 'feishu', 'configured': True},
                {'channel': 'wecom', 'configured': True},
            ],
        )

        admin_enabled = execute_tool(
            self.admin,
            'notification_summary',
            {'include_user_notifications': True},
        )
        self.assertIn('notification_count', admin_enabled['metrics'])
        self.assertIn('unread_count', admin_enabled['metrics'])

        member_default = execute_tool(self.member, 'notification_summary', {})
        self.assertEqual(
            member_default['metrics'],
            {'include_user_notifications': False},
        )
        self.assertEqual(member_default['records'], [])
        self.assertNotIn('notification_count', member_default['metrics'])
        self.assertNotIn('unread_count', member_default['metrics'])

        member_enabled = execute_tool(
            self.member,
            'notification_summary',
            {'include_user_notifications': True},
        )
        self.assertIn('notification_count', member_enabled['metrics'])
        self.assertIn('unread_count', member_enabled['metrics'])
        self.assertGreaterEqual(member_enabled['metrics']['notification_count'], 1)

    def test_execute_tool_revalidates_unknown_or_unbounded_arguments(self):
        invalid_calls = (
            ('unknown_tool', {}),
            ('search_test_cases', {'page_size': 999999}),
            ('search_test_cases', {'limit': 21}),
            ('execution_summary', {'status': 'invalid'}),
            ('operation_log_search', {'since': '2026-02-01', 'until': '2026-01-01'}),
        )
        for tool, arguments in invalid_calls:
            with self.subTest(tool=tool, arguments=arguments):
                with self.assertRaises(AiAssistantPlanError):
                    execute_tool(self.admin, tool, arguments)

    def test_tool_payloads_exclude_sensitive_values_and_use_safe_record_keys(self):
        all_results = [
            execute_tool(self.admin, 'search_test_cases', {}),
            execute_tool(self.admin, 'execution_summary', {}),
            execute_tool(self.admin, 'version_case_counts', {}),
            execute_tool(self.admin, 'operation_log_search', {}),
            execute_tool(self.admin, 'people_summary', {}),
            execute_tool(self.admin, 'project_summary', {}),
            execute_tool(self.admin, 'notification_summary', {
                'include_user_notifications': True,
            }),
            execute_tool(self.admin, 'ai_model_summary', {}),
        ]
        serialized = json.dumps(all_results, default=str)
        for forbidden in (
            'case secret content', 'password', 'member-private@example.test',
            'activity private detail', '10.1.2.3', 'webhook secret',
            'https://endpoint.example.test/v1/', 'api key',
            'notification body', 'private notification title',
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, serialized)

        allowed_record_keys = {
            'search_test_cases': {
                'id', 'title', 'project', 'version', 'module', 'test_item',
                'priority', 'type', 'status', 'assignee',
            },
            'execution_summary': {'group', 'case_count'},
            'version_case_counts': {
                'id', 'name', 'category', 'project', 'case_count', 'status_counts',
            },
            'operation_log_search': {
                'kind', 'id', 'created_at', 'action', 'operator', 'object_label',
            },
            'people_summary': {
                'id', 'username', 'first_name', 'last_name', 'role', 'department',
                'is_active',
            },
            'project_summary': {
                'id', 'name', 'code', 'department', 'owner', 'status', 'member_count',
                'version_count',
            },
            'notification_summary': {'channel', 'configured'},
            'ai_model_summary': {
                'id', 'name', 'model_name', 'enabled', 'current', 'timeout_seconds',
            },
        }
        for result in all_results:
            with self.subTest(tool=result['tool']):
                for record in result['records']:
                    self.assertEqual(set(record), allowed_record_keys[result['tool']])
                for source in result['sources']:
                    self.assertEqual(set(source), {'kind', 'id', 'label'})
                    self.assertNotIn('secret', source['label'].lower())

    def test_tools_have_no_runtime_writes(self):
        count_models = (
            User, Project, Version, TestCaseModel, TestCaseLog, UserActivityLog,
            Notification, SystemSetting, AiModelConfig,
        )
        before_counts = {model: model.objects.count() for model in count_models}
        before_statuses = dict(TestCaseModel.objects.values_list('id', 'status'))

        for tool, arguments in (
            ('search_test_cases', {}),
            ('execution_summary', {}),
            ('version_case_counts', {}),
            ('operation_log_search', {}),
            ('people_summary', {}),
            ('project_summary', {}),
            ('notification_summary', {'include_user_notifications': True}),
            ('ai_model_summary', {}),
        ):
            execute_tool(self.admin, tool, arguments)

        self.assertEqual(
            {model: model.objects.count() for model in count_models},
            before_counts,
        )
        self.assertEqual(
            dict(TestCaseModel.objects.values_list('id', 'status')),
            before_statuses,
        )


@override_settings(AI_MODEL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class AiAssistantServiceTests(TestCase):
    """The global assistant never sends unbounded business data to a provider."""

    def setUp(self):
        self.owner = User.objects.create_user(
            username='assistant-owner',
            password='Password123',
            role=User.Roles.MANAGER,
        )
        self.member = User.objects.create_user(
            username='assistant-member',
            password='Password123',
            role=User.Roles.TESTER,
        )
        self.outsider = User.objects.create_user(
            username='assistant-outsider',
            password='Password123',
            role=User.Roles.MEMBER,
        )
        User.objects.filter(pk__in=[
            self.owner.pk, self.member.pk, self.outsider.pk,
        ]).update(must_change_password=False)
        for user in (self.owner, self.member, self.outsider):
            user.refresh_from_db()

        self.project = Project.objects.create(
            name='Assistant private project',
            code='ASSISTANT',
            owner=self.owner,
        )
        self.project.members.add(self.member)
        self.version = Version.objects.create(
            project=self.project,
            name='Assistant V1',
            category=Version.Category.DEV_LIBRARY,
        )
        self.case = TestCaseModel.objects.create(
            project=self.project,
            version=self.version,
            title='CASE_TITLE_MUST_NOT_REACH_PLANNER',
            steps='CASE_BODY_SECRET_MUST_NOT_REACH_PROVIDER',
            status=TestCaseModel.Status.FAIL,
            created_by=self.owner,
            updated_by=self.owner,
        )

    def create_current_model(self):
        return AiModelConfig.objects.create(
            name='Assistant model',
            endpoint='https://assistant-endpoint.example.test/v1/',
            model_name='assistant-model',
            api_key_encrypted=encrypt_api_key('assistant-provider-secret'),
            timeout_seconds=19,
            is_enabled=True,
            is_current=True,
        )

    def provider_response(self, content):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            'choices': [{'message': {'content': content}}],
        }
        return response

    def valid_version_plan(self):
        return json.dumps({
            'calls': [{
                'tool': 'version_case_counts',
                'arguments': {'version_id': self.version.pk},
            }],
        })

    def test_two_phase_orchestration_sends_only_safe_planner_and_result_payloads(self):
        self.create_current_model()
        planner = self.provider_response(self.valid_version_plan())
        answer = self.provider_response('当前版本共有 1 条失败用例。')

        with patch(
            'ai_assistant.assistant_service.requests.post',
            side_effect=[planner, answer],
        ) as post:
            result = answer_assistant_question(
                self.member,
                '请统计当前版本的用例数量。',
            )

        self.assertEqual(result['answer'], '当前版本共有 1 条失败用例。')
        self.assertIn('基于当前权限范围内版本', result['basis'])
        self.assertEqual(result['sources'], [{
            'kind': 'version',
            'id': self.version.pk,
            'label': f'版本 #{self.version.pk}',
        }])
        self.assertEqual(post.call_count, 2)

        planner_body = post.call_args_list[0].kwargs['json']
        answer_body = post.call_args_list[1].kwargs['json']
        planner_text = '\n'.join(
            message['content'] for message in planner_body['messages']
        )
        answer_text = '\n'.join(
            message['content'] for message in answer_body['messages']
        )
        self.assertNotIn('CASE_TITLE_MUST_NOT_REACH_PLANNER', planner_text)
        self.assertNotIn('CASE_BODY_SECRET_MUST_NOT_REACH_PROVIDER', planner_text)
        self.assertNotIn('Assistant private project', planner_text)
        self.assertNotIn('assistant-provider-secret', planner_text)
        self.assertNotIn('assistant-endpoint.example.test', planner_text)
        self.assertNotIn('CASE_TITLE_MUST_NOT_REACH_PLANNER', answer_text)
        self.assertNotIn('CASE_BODY_SECRET_MUST_NOT_REACH_PROVIDER', answer_text)
        self.assertNotIn('assistant-provider-secret', answer_text)
        self.assertNotIn('assistant-endpoint.example.test', answer_text)
        self.assertNotIn('sources', answer_body['messages'][1]['content'])
        self.assertEqual(
            post.call_args.args[0],
            'https://assistant-endpoint.example.test/v1/chat/completions',
        )
        self.assertEqual(post.call_args.kwargs['timeout'], 19)

    def test_invalid_or_unknown_plan_returns_clarification_without_running_tools_or_answering(self):
        self.create_current_model()
        invalid_plans = (
            'not json',
            json.dumps({'calls': [{'tool': 'unknown_tool', 'arguments': {}}]}),
            json.dumps({'calls': [{
                'tool': 'version_case_counts',
                'arguments': {'unbounded_filter': 'no'},
            }]}),
        )

        for plan in invalid_plans:
            with self.subTest(plan=plan):
                with patch(
                    'ai_assistant.assistant_service.requests.post',
                    return_value=self.provider_response(plan),
                ) as post, patch(
                    'ai_assistant.assistant_service.execute_tool',
                ) as execute:
                    with self.assertRaises(AiAssistantClarificationError) as raised:
                        answer_assistant_question(self.member, '请统计版本用例数量')

                self.assertEqual(
                    raised.exception.code,
                    'ai_query_needs_clarification',
                )
                self.assertEqual(
                    raised.exception.detail,
                    '请换一种更具体的问法，或缩小查询范围。',
                )
                self.assertIsInstance(
                    raised.exception,
                    services.AiChatServiceError,
                )
                post.assert_called_once()
                execute.assert_not_called()

    def test_tool_validation_or_plan_error_stops_before_answer_provider_call(self):
        self.create_current_model()
        planner = self.provider_response(self.valid_version_plan())

        for tool_error in (
            AiAssistantPlanError('bad tool call'),
            serializers.ValidationError({'arguments': ['invalid']}),
            RuntimeError('unexpected tool failure'),
        ):
            with self.subTest(tool_error=tool_error):
                with patch(
                    'ai_assistant.assistant_service.requests.post',
                    return_value=planner,
                ) as post, patch(
                    'ai_assistant.assistant_service.execute_tool',
                    side_effect=tool_error,
                ) as execute:
                    with self.assertRaises(AiAssistantClarificationError):
                        answer_assistant_question(self.member, '请统计版本用例数量')

                post.assert_called_once()
                execute.assert_called_once()

    def test_inaccessible_focus_fails_before_model_is_resolved_or_called(self):
        with patch('ai_assistant.assistant_service.requests.post') as post:
            with self.assertRaises(AssistantFocusNotFoundError):
                answer_assistant_question(
                    self.outsider,
                    '请统计关联信息。',
                    focus={'kind': 'test_case', 'id': self.case.pk},
                )

        post.assert_not_called()

    def test_accessible_focus_only_sends_its_safe_kind_and_id_to_the_planner(self):
        self.create_current_model()
        planner = self.provider_response(self.valid_version_plan())
        answer = self.provider_response('已按当前焦点执行统计。')

        with patch(
            'ai_assistant.assistant_service.requests.post',
            side_effect=[planner, answer],
        ) as post:
            answer_assistant_question(
                self.member,
                '请统计关联信息。',
                focus={'kind': 'test_case', 'id': self.case.pk},
            )

        planner_payload = json.loads(post.call_args_list[0].kwargs['json']['messages'][1]['content'])
        self.assertEqual(planner_payload['focus'], {
            'kind': 'test_case',
            'id': self.case.pk,
        })
        self.assertNotIn('title', planner_payload['focus'])
        self.assertNotIn('steps', planner_payload['focus'])

    def test_model_errors_are_safe_and_do_not_leak_provider_configuration(self):
        with self.assertRaises(services.AiModelNotConfiguredError) as missing:
            answer_assistant_question(self.member, '请统计版本用例数量')
        self.assertEqual(missing.exception.status_code, 503)

        self.create_current_model()
        failure_cases = (
            (
                services.requests.Timeout(),
                services.AiProviderTimeoutError,
                504,
            ),
            (
                self.provider_response(self.valid_version_plan()),
                services.AiChatServiceError,
                502,
            ),
            (
                self.provider_response(''),
                services.AiChatServiceError,
                502,
            ),
        )
        failure_cases[1][0].json.return_value = {'choices': []}

        for provider_response, expected_error, expected_status in failure_cases:
            with self.subTest(expected_error=expected_error):
                with patch(
                    'ai_assistant.assistant_service.requests.post',
                    side_effect=provider_response,
                ):
                    with self.assertRaises(expected_error) as raised:
                        answer_assistant_question(self.member, '请统计版本用例数量')

                self.assertEqual(raised.exception.status_code, expected_status)
                self.assertNotIn('assistant-provider-secret', raised.exception.detail)
                self.assertNotIn('assistant-endpoint.example.test', raised.exception.detail)

    def test_sources_are_deduplicated_and_capped_without_using_model_sources(self):
        self.create_current_model()
        planner = self.provider_response(json.dumps({
            'calls': [{
                'tool': 'version_case_counts',
                'arguments': {},
            }],
        }))
        answer = self.provider_response('已完成统计。')
        tool_result = {
            'tool': 'version_case_counts',
            'basis': '固定统计口径。',
            'records': [],
            'metrics': {'case_count': 0},
            'sources': [
                {'kind': 'version', 'id': index, 'label': f'版本 #{index}'}
                for index in list(range(1, 26)) + [1, 2]
            ],
        }

        with patch(
            'ai_assistant.assistant_service.requests.post',
            side_effect=[planner, answer],
        ), patch(
            'ai_assistant.assistant_service.execute_tool',
            return_value=tool_result,
        ):
            result = answer_assistant_question(self.member, '请统计版本用例数量')

        self.assertEqual(len(result['sources']), 20)
        self.assertEqual(
            [source['id'] for source in result['sources']],
            list(range(1, 21)),
        )
        self.assertEqual(result['basis'], '固定统计口径。')

    def test_answer_urls_are_rejected_without_leaking_the_model_content(self):
        self.create_current_model()
        planner = self.provider_response(self.valid_version_plan())
        url_answers = (
            '查看 https://example.invalid 获取详情。',
            '[查看详情](https://example.invalid)',
            '查看 //example.invalid/path 获取详情。',
            '请拨打 tel:+8613800000000。',
            'javascript:alert(1)',
            'data:text/plain,unsafe',
            'file:///private/secret',
            'ftp://example.invalid/archive',
            '访问 www.example.invalid。',
            '<https://example.invalid>',
        )

        for model_answer in url_answers:
            with self.subTest(model_answer=model_answer):
                with patch(
                    'ai_assistant.assistant_service.requests.post',
                    side_effect=[planner, self.provider_response(model_answer)],
                ) as post:
                    with self.assertRaises(services.AiChatServiceError) as raised:
                        answer_assistant_question(
                            self.member,
                            '请统计当前版本的用例数量。',
                        )

                self.assertEqual(raised.exception.status_code, 502)
                self.assertNotIn('example.invalid', raised.exception.detail)
                self.assertEqual(post.call_count, 2)
                answer_request = post.call_args_list[1].kwargs['json']
                self.assertNotIn('sources', answer_request['messages'][1]['content'])

    def test_normal_status_text_is_not_rejected_as_a_link(self):
        self.create_current_model()
        planner = self.provider_response(self.valid_version_plan())
        answer = self.provider_response('status: pass')

        with patch(
            'ai_assistant.assistant_service.requests.post',
            side_effect=[planner, answer],
        ):
            result = answer_assistant_question(
                self.member,
                '请统计当前版本的用例数量。',
            )

        self.assertEqual(result['answer'], 'status: pass')

    def test_direct_call_requires_completed_password_change_before_provider_or_tools(self):
        self.member.must_change_password = True
        self.member.save(update_fields=['must_change_password'])

        with patch(
            'ai_assistant.assistant_service.requests.post',
        ) as post, patch(
            'ai_assistant.assistant_service.execute_tool',
        ) as execute:
            with self.assertRaises(AiAssistantReadAccessDeniedError) as raised:
                answer_assistant_question(self.member, '请统计版本用例数量')

        self.assertEqual(raised.exception.code, 'password_change_required')
        self.assertEqual(raised.exception.status_code, 403)
        self.assertEqual(
            raised.exception.detail,
            'You must change your password before proceeding.',
        )
        post.assert_not_called()
        execute.assert_not_called()

    def test_direct_call_rejects_unauthenticated_user_before_provider_or_tools(self):
        unauthenticated_user = SimpleNamespace(
            is_authenticated=False,
            must_change_password=False,
        )

        with patch(
            'ai_assistant.assistant_service.requests.post',
        ) as post, patch(
            'ai_assistant.assistant_service.execute_tool',
        ) as execute:
            with self.assertRaises(AiAssistantReadAccessDeniedError) as raised:
                answer_assistant_question(
                    unauthenticated_user,
                    '请统计版本用例数量',
                )

        self.assertEqual(raised.exception.status_code, 403)
        post.assert_not_called()
        execute.assert_not_called()
