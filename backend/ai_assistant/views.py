import json

from django.http import StreamingHttpResponse
from django.db import transaction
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
from .models import AiModelConfig
from .serializers import AiModelConfigSerializer
from .services import (
    AiChatServiceError,
    set_current_model,
)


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
