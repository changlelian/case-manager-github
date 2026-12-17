import json
import logging

from django.db import DatabaseError, transaction
from django.http import StreamingHttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPasswordChangeDone

from .assistant_contracts import (
    AiAssistantQueryRequestSerializer,
    AiAssistantQueryResponseSerializer,
)
from .assistant_service import (
    AiAssistantClarificationError,
    AssistantFocusNotFoundError,
    answer_assistant_question,
    stream_assistant_question,
)
from .models import AiModelConfig, AiSkillAudit
from .serializers import (
    AiModelConfigSerializer,
    AiSkillReadSerializer,
    AiSkillSerializer,
    AiSkillWriteSerializer,
)
from .services import (
    AiChatServiceError,
    AiModelKeyError,
    set_current_model,
)
from .skill_store import (
    AiSkillNotFoundError,
    AiSkillStorageError,
    AiSkillValidationError,
    delete_skill,
    list_skills,
    load_skill,
    restore_skill,
    skill_lock,
    snapshot_skill,
    write_skill,
)


logger = logging.getLogger(__name__)


class IsAiModelAdmin(permissions.BasePermission):
    message = 'Only administrators can manage AI model configurations.'

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.is_superuser or getattr(user, 'role', '') == 'admin')
        )


class AiModelConfigViewSet(viewsets.ModelViewSet):
    queryset = AiModelConfig.objects.all()
    serializer_class = AiModelConfigSerializer
    permission_classes = [
        permissions.IsAuthenticated,
        IsPasswordChangeDone,
        IsAiModelAdmin,
    ]
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def handle_exception(self, exc):
        if isinstance(exc, AiModelKeyError):
            messages = {
                'ai_model_key_missing': '服务器缺少模型加密密钥。请恢复原密钥文件，或配置 AI_MODEL_ENCRYPTION_KEY 后重启后端。',
                'ai_model_key_invalid': '服务器的 AI_MODEL_ENCRYPTION_KEY 或密钥文件格式无效。请使用平台的 Fernet 密钥，模型服务商的 API Key 只填在本页。',
                'ai_model_key_unavailable': '服务器无法读写模型加密密钥文件。请检查 AI_MODEL_ENCRYPTION_KEY_FILE 路径和文件权限。',
            }
            logger.error('AI model configuration %s failed: %s', self.action, exc.code)
            return Response(
                {'code': exc.code, 'detail': messages[exc.code]},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return super().handle_exception(exc)

    def perform_destroy(self, instance):
        with transaction.atomic():
            config = AiModelConfig.objects.select_for_update().get(pk=instance.pk)
            if config.is_current:
                config.is_current = False
                config.save(update_fields=['is_current', 'updated_at'])
            config.delete()

    @action(detail=True, methods=['post'], url_path='set-current')
    def set_current(self, request, pk=None):
        try:
            config = set_current_model(self.get_object())
        except AiModelConfig.DoesNotExist as exc:
            raise NotFound('AI model configuration was not found.') from exc
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(self.get_serializer(config).data)


class AiSkillViewSet(viewsets.GenericViewSet):
    serializer_class = AiSkillSerializer
    permission_classes = [
        permissions.IsAuthenticated,
        IsPasswordChangeDone,
        IsAiModelAdmin,
    ]
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']
    lookup_url_kwarg = 'slug'

    def get_serializer_class(self):
        if self.action in {'create', 'partial_update'}:
            return AiSkillWriteSerializer
        return AiSkillSerializer

    def _storage_error_response(self, error):
        if isinstance(error, AiSkillNotFoundError):
            raise NotFound('AI skill was not found.')
        if isinstance(error, AiSkillValidationError):
            return Response(
                {'detail': 'The stored skill is invalid.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {'detail': 'Skill storage is unavailable.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    @staticmethod
    def _serialized_skill(skill, audit=None):
        return {
            'name': skill.name,
            'slug': skill.slug,
            'enabled': skill.enabled,
            'priority': skill.priority,
            'scope': skill.scope,
            'keywords': list(skill.keywords),
            'semantic_intent': skill.semantic_intent,
            'action': skill.action,
            'body': skill.body,
            'updated_by': audit.updated_by.username if audit and audit.updated_by else None,
            'updated_at': audit.updated_at if audit else None,
        }

    def _response_for_skill(self, skill, audit=None, status_code=status.HTTP_200_OK):
        return Response(
            AiSkillSerializer(self._serialized_skill(skill, audit)).data,
            status=status_code,
        )

    @staticmethod
    def _metadata_error_response():
        return Response(
            {'detail': 'AI skill metadata could not be updated.'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @staticmethod
    def _restore_snapshot(snapshot):
        try:
            restore_skill(snapshot)
        except (AiSkillValidationError, AiSkillStorageError):
            logger.exception(
                'ai_skill_rollback_restore_failed slug=%s',
                snapshot.skill.slug,
            )

    def _load_skill(self, slug):
        try:
            return load_skill(slug)
        except (AiSkillNotFoundError, AiSkillValidationError, AiSkillStorageError) as error:
            return self._storage_error_response(error)

    def list(self, request):
        try:
            skills = list_skills()
        except (AiSkillNotFoundError, AiSkillValidationError, AiSkillStorageError) as error:
            return self._storage_error_response(error)
        audits = {
            audit.slug: audit
            for audit in AiSkillAudit.objects.filter(
                slug__in=[skill.slug for skill in skills],
            ).select_related('updated_by')
        }
        payload = [self._serialized_skill(skill, audits.get(skill.slug)) for skill in skills]
        page = self.paginate_queryset(payload)
        if page is not None:
            return self.get_paginated_response(AiSkillSerializer(page, many=True).data)
        return Response(AiSkillSerializer(payload, many=True).data)

    def retrieve(self, request, slug=None):
        skill = self._load_skill(slug)
        if isinstance(skill, Response):
            return skill
        audit = AiSkillAudit.objects.filter(slug=skill.slug).select_related(
            'updated_by',
        ).first()
        return self._response_for_skill(skill, audit)

    @extend_schema(
        request=AiSkillWriteSerializer,
        responses={status.HTTP_201_CREATED: AiSkillReadSerializer},
    )
    def create(self, request):
        serializer = AiSkillWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with skill_lock(serializer.skill.slug):
                try:
                    snapshot_skill(serializer.skill.slug)
                except AiSkillNotFoundError:
                    pass
                except (AiSkillValidationError, AiSkillStorageError) as error:
                    return self._storage_error_response(error)
                else:
                    return Response(
                        {'detail': 'A skill with this slug already exists.'},
                        status=status.HTTP_409_CONFLICT,
                    )
                try:
                    skill = write_skill(serializer.skill)
                except (AiSkillValidationError, AiSkillStorageError) as error:
                    return self._storage_error_response(error)
                try:
                    with transaction.atomic():
                        audit, _ = AiSkillAudit.objects.update_or_create(
                            slug=skill.slug,
                            defaults={'updated_by': request.user},
                        )
                except DatabaseError:
                    try:
                        delete_skill(skill.slug)
                    except (AiSkillValidationError, AiSkillStorageError):
                        logger.exception(
                            'ai_skill_rollback_delete_failed slug=%s',
                            skill.slug,
                        )
                    return self._metadata_error_response()
                return self._response_for_skill(skill, audit, status.HTTP_201_CREATED)
        except (AiSkillValidationError, AiSkillStorageError) as error:
            return self._storage_error_response(error)

    @extend_schema(
        request=AiSkillWriteSerializer,
        responses={status.HTTP_200_OK: AiSkillReadSerializer},
    )
    def partial_update(self, request, slug=None):
        try:
            with skill_lock(slug):
                try:
                    snapshot = snapshot_skill(slug)
                except (AiSkillNotFoundError, AiSkillValidationError, AiSkillStorageError) as error:
                    return self._storage_error_response(error)
                serializer = AiSkillWriteSerializer(
                    snapshot.skill,
                    data=request.data,
                    partial=True,
                )
                serializer.is_valid(raise_exception=True)
                if serializer.skill.slug != slug:
                    return Response(
                        {'detail': 'A skill slug cannot be changed.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                try:
                    skill = write_skill(serializer.skill)
                except (AiSkillValidationError, AiSkillStorageError) as error:
                    return self._storage_error_response(error)
                try:
                    with transaction.atomic():
                        audit, _ = AiSkillAudit.objects.update_or_create(
                            slug=skill.slug,
                            defaults={'updated_by': request.user},
                        )
                except DatabaseError:
                    self._restore_snapshot(snapshot)
                    return self._metadata_error_response()
                return self._response_for_skill(skill, audit)
        except (AiSkillValidationError, AiSkillStorageError) as error:
            return self._storage_error_response(error)

    def destroy(self, request, slug=None):
        try:
            with skill_lock(slug):
                try:
                    snapshot = snapshot_skill(slug)
                    delete_skill(slug)
                except (AiSkillNotFoundError, AiSkillValidationError, AiSkillStorageError) as error:
                    return self._storage_error_response(error)
                try:
                    with transaction.atomic():
                        AiSkillAudit.objects.filter(slug=slug).delete()
                except DatabaseError:
                    self._restore_snapshot(snapshot)
                    return self._metadata_error_response()
                return Response(status=status.HTTP_204_NO_CONTENT)
        except (AiSkillValidationError, AiSkillStorageError) as error:
            return self._storage_error_response(error)


class AiAssistantQueryView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]

    def post(self, request):
        serializer = AiAssistantQueryRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payload = answer_assistant_question(
                request.user,
                **serializer.validated_data,
            )
        except AssistantFocusNotFoundError as exc:
            raise NotFound() from exc
        except AiAssistantClarificationError as exc:
            return Response(
                {'code': exc.code, 'detail': exc.detail},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except AiChatServiceError as exc:
            return Response(
                {'code': exc.code, 'detail': exc.detail},
                status=exc.status_code,
            )
        return Response(AiAssistantQueryResponseSerializer(payload).data)


def _sse_event(event, payload):
    """Encode the small, already-sanitized streaming event contract."""
    return 'event: {}\ndata: {}\n\n'.format(
        event,
        json.dumps(payload, ensure_ascii=False, separators=(',', ':')),
    ).encode('utf-8')


def _encoded_sse_events(events):
    """Encode events while ensuring response cancellation closes the service."""
    try:
        for event, payload in events:
            yield _sse_event(event, payload)
    finally:
        close = getattr(events, 'close', None)
        if callable(close):
            close()


class AiAssistantStreamView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]

    def post(self, request):
        serializer = AiAssistantQueryRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            events = stream_assistant_question(request.user, **serializer.validated_data)
        except AssistantFocusNotFoundError as exc:
            raise NotFound() from exc
        except AiAssistantClarificationError as exc:
            return Response(
                {'code': exc.code, 'detail': exc.detail},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except AiChatServiceError as exc:
            return Response(
                {'code': exc.code, 'detail': exc.detail},
                status=exc.status_code,
            )
        return StreamingHttpResponse(
            _encoded_sse_events(events),
            content_type='text/event-stream; charset=utf-8',
        )
