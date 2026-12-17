import base64

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from testcases.models import TestCaseAttachment

from .pagination import cursor_page
from .schema import (
    ATTACHMENT_CHUNK_PARAMETERS, COMMON_ERRORS, PAGE_PARAMETERS,
    ExternalAttachmentChunkResponseSerializer, ExternalAttachmentListResponseSerializer,
)
from .serializers import utc_time
from .views import ExternalAPIView, reject_unknown, resolve_scope, scoped_cases


def _attachments(request, project_id, case_id, library, version_id):
    project, version, scope = resolve_scope(request, project_id, library, version_id)
    cases = scoped_cases(project, version).filter(pk=case_id)
    if not cases.exists():
        raise NotFound('找不到该范围的用例。')
    return {**scope, 'testcase_id': case_id}, TestCaseAttachment.objects.filter(test_case__in=cases)


def _attachment_data(attachment):
    return {
        'id': attachment.id, 'testcase_id': attachment.test_case_id,
        'name': attachment.name, 'size': attachment.size,
        'uploaded_at': utc_time(attachment.uploaded_at),
    }


def _integer_parameter(request, name, default, minimum, maximum):
    raw = request.query_params.get(name, str(default))
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 19 or not minimum <= int(raw) <= maximum:
        raise ValidationError(f'{name} 超出有效范围。')
    return int(raw)


class AttachmentListView(ExternalAPIView):
    @extend_schema(parameters=PAGE_PARAMETERS, responses={200: ExternalAttachmentListResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, case_id, library=None, version_id=None):
        reject_unknown(request, {'page_size', 'cursor'})
        scope, attachments = _attachments(request, project_id, case_id, library, version_id)
        page = cursor_page(request, attachments, _attachment_data, scope=scope, kind='attachment')
        return Response({'scope': scope, **page})


class AttachmentChunkView(ExternalAPIView):
    @extend_schema(parameters=ATTACHMENT_CHUNK_PARAMETERS, responses={200: ExternalAttachmentChunkResponseSerializer, **COMMON_ERRORS})
    def get(self, request, project_id, case_id, attachment_id, library=None, version_id=None):
        reject_unknown(request, {'offset', 'limit'})
        scope, attachments = _attachments(request, project_id, case_id, library, version_id)
        attachment = attachments.filter(pk=attachment_id).first()
        if not attachment or not attachment.file:
            raise NotFound('找不到该用例的附件。')
        limit = _integer_parameter(request, 'limit', 16384, 1, 32768)
        try:
            size = attachment.file.size
            offset = _integer_parameter(request, 'offset', 0, 0, size)
            with attachment.file.open('rb') as file:
                file.seek(offset)
                content = file.read(limit)
        except FileNotFoundError:
            raise NotFound('附件文件不存在。') from None
        next_offset = offset + len(content)
        return Response({'scope': scope, 'data': {
            **_attachment_data(attachment), 'size': size, 'offset': offset,
            'next_offset': next_offset if content and next_offset < size else None,
            'content_base64': base64.b64encode(content).decode('ascii'),
        }})
