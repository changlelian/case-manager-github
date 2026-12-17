from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse
from rest_framework import serializers


class ExternalEnvelopeSerializer(serializers.Serializer):
    scope = serializers.JSONField(required=False)
    data = serializers.JSONField(required=False)
    total = serializers.IntegerField(required=False)
    group_by = serializers.CharField(required=False, allow_null=True)
    next_cursor = serializers.CharField(required=False, allow_null=True)
    sync_cursor = serializers.CharField(required=False)
    request_id = serializers.CharField()


class ExternalScopeSerializer(serializers.Serializer):
    project_id = serializers.IntegerField()
    library = serializers.CharField(allow_null=True)
    version_id = serializers.IntegerField(allow_null=True)
    version_name = serializers.CharField(allow_null=True)


class ExternalUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    display_name = serializers.CharField()


class ExternalProjectSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    name = serializers.CharField()
    status = serializers.CharField()
    updated_at = serializers.DateTimeField()


class ExternalProjectDetailSerializer(ExternalProjectSerializer):
    description = serializers.CharField()
    owner = ExternalUserSerializer()
    department_id = serializers.IntegerField(allow_null=True)
    department_name = serializers.CharField(allow_null=True)
    start_at = serializers.DateField(allow_null=True)
    end_at = serializers.DateField(allow_null=True)
    tags = serializers.JSONField()
    created_at = serializers.DateTimeField()


class ExternalVersionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    project_id = serializers.IntegerField()
    project_name = serializers.CharField()
    name = serializers.CharField()
    category = serializers.CharField()
    description = serializers.CharField()
    status = serializers.CharField()
    start_date = serializers.DateField(allow_null=True)
    release_date = serializers.DateField(allow_null=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()
    testcase_count = serializers.IntegerField()


class ExternalCaseTypeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    project_id = serializers.IntegerField()
    project_name = serializers.CharField()
    code = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField()
    is_enabled = serializers.BooleanField()
    is_default = serializers.BooleanField()
    sort_order = serializers.IntegerField()
    updated_at = serializers.DateTimeField()


class ExternalTestCaseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    project_id = serializers.IntegerField()
    project_name = serializers.CharField()
    library = serializers.CharField(allow_null=True)
    version_id = serializers.IntegerField(allow_null=True)
    version_name = serializers.CharField(allow_null=True)
    module = serializers.CharField()
    test_item = serializers.CharField()
    title = serializers.CharField()
    preconditions = serializers.CharField()
    steps = serializers.CharField()
    test_data = serializers.CharField()
    expected = serializers.CharField()
    priority = serializers.ChoiceField(choices=['P0', 'P1', 'P2', 'P3'])
    type_code = serializers.CharField()
    type_name = serializers.CharField()
    execution_method = serializers.ChoiceField(choices=['manual', 'automated'])
    status = serializers.ChoiceField(choices=['pass', 'fail', 'pending', 'na'])
    assignee = ExternalUserSerializer(allow_null=True)
    created_by = ExternalUserSerializer(allow_null=True)
    updated_by = ExternalUserSerializer(allow_null=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class ExternalCommentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    testcase_id = serializers.IntegerField()
    author = ExternalUserSerializer(allow_null=True)
    content = serializers.CharField()
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class ExternalLogSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    testcase_id = serializers.IntegerField()
    operator = ExternalUserSerializer(allow_null=True)
    action = serializers.CharField()
    content = serializers.CharField()
    created_at = serializers.DateTimeField()


class ExternalAttachmentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    testcase_id = serializers.IntegerField()
    name = serializers.CharField()
    size = serializers.IntegerField()
    uploaded_at = serializers.DateTimeField()


class ExternalAttachmentChunkSerializer(ExternalAttachmentSerializer):
    offset = serializers.IntegerField()
    next_offset = serializers.IntegerField(allow_null=True)
    content_base64 = serializers.CharField(allow_blank=True)


class ExternalAttachmentListResponseSerializer(serializers.Serializer):
    scope = serializers.JSONField()
    data = ExternalAttachmentSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalAttachmentChunkResponseSerializer(serializers.Serializer):
    scope = serializers.JSONField()
    data = ExternalAttachmentChunkSerializer()
    request_id = serializers.CharField()


class ExternalAssigneeRowSerializer(serializers.Serializer):
    assignee = ExternalUserSerializer(allow_null=True)
    total = serializers.IntegerField()
    passed = serializers.IntegerField()
    failed = serializers.IntegerField()
    pending = serializers.IntegerField()
    na = serializers.IntegerField()
    completed = serializers.IntegerField()
    completion_rate = serializers.FloatField(allow_null=True)
    pass_rate = serializers.FloatField(allow_null=True)

    def get_fields(self):
        fields = super().get_fields()
        fields['pass'] = fields.pop('passed')
        fields['fail'] = fields.pop('failed')
        return fields


class ExternalSyncEventSerializer(serializers.Serializer):
    event_id = serializers.JSONField()
    entity = serializers.ChoiceField(choices=['testcase', 'comment', 'log'])
    operation = serializers.ChoiceField(choices=['upsert', 'delete'])
    id = serializers.IntegerField()
    occurred_at = serializers.DateTimeField()
    data = serializers.JSONField(required=False)
    tombstone = serializers.JSONField(required=False)


class ExternalErrorBodySerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()


class ExternalErrorSerializer(serializers.Serializer):
    error = ExternalErrorBodySerializer()
    request_id = serializers.CharField()


class ExternalProjectListResponseSerializer(serializers.Serializer):
    data = ExternalProjectSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalProjectDetailResponseSerializer(serializers.Serializer):
    data = ExternalProjectDetailSerializer()
    request_id = serializers.CharField()


class ExternalProjectMemberListResponseSerializer(serializers.Serializer):
    scope = serializers.JSONField()
    data = ExternalUserSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalVersionListResponseSerializer(serializers.Serializer):
    scope = serializers.JSONField()
    data = ExternalVersionSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalVersionDetailResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalVersionSerializer()
    request_id = serializers.CharField()


class ExternalCaseTypeListResponseSerializer(serializers.Serializer):
    scope = serializers.JSONField()
    data = ExternalCaseTypeSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalCaseTypeDetailResponseSerializer(serializers.Serializer):
    scope = serializers.JSONField()
    data = ExternalCaseTypeSerializer()
    request_id = serializers.CharField()


class ExternalLibraryTotalsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    case_library = serializers.IntegerField()
    dev_library = serializers.IntegerField()
    unversioned = serializers.IntegerField()


class ExternalLibraryTotalsResponseSerializer(serializers.Serializer):
    scope = serializers.JSONField()
    data = ExternalLibraryTotalsSerializer()
    request_id = serializers.CharField()


class ExternalModuleStatisticsRowSerializer(serializers.Serializer):
    module = serializers.CharField()
    total = serializers.IntegerField()
    assigned = serializers.IntegerField()
    unassigned = serializers.IntegerField()
    pending = serializers.IntegerField()
    na = serializers.IntegerField()
    assignees = ExternalUserSerializer(many=True)

    def get_fields(self):
        return {**super().get_fields(), 'pass': serializers.IntegerField(), 'fail': serializers.IntegerField()}


class ExternalModuleStatisticsResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalModuleStatisticsRowSerializer(many=True)
    request_id = serializers.CharField()


class ExternalCaseListResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalTestCaseSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalCaseDetailResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalTestCaseSerializer()
    request_id = serializers.CharField()


class ExternalCommentListResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalCommentSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalLogListResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalLogSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    request_id = serializers.CharField()


class ExternalStatisticsResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    total = serializers.IntegerField()
    group_by = serializers.CharField(allow_null=True)
    data = serializers.JSONField()
    request_id = serializers.CharField()


class ExternalAssigneeResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalAssigneeRowSerializer(many=True)
    request_id = serializers.CharField()


class ExternalSyncResponseSerializer(serializers.Serializer):
    scope = ExternalScopeSerializer()
    data = ExternalSyncEventSerializer(many=True)
    next_cursor = serializers.CharField(required=False)
    sync_cursor = serializers.CharField(required=False)
    request_id = serializers.CharField()


PAGE_PARAMETERS = [
    OpenApiParameter('page_size', int, description='每页 1–100 条，默认 20。'),
    OpenApiParameter('cursor', str, description='前一页的 next_cursor；筛选及 page_size 不得改变。'),
]
NAME_PARAMETER = OpenApiParameter('name', str, description='按名称进行包含匹配。')
PROJECT_PARAMETERS = PAGE_PARAMETERS + [
    NAME_PARAMETER, OpenApiParameter('status', str, enum=['active', 'archived']),
]
VERSION_PARAMETERS = PAGE_PARAMETERS + [
    NAME_PARAMETER, OpenApiParameter('status', str, enum=['planned', 'active', 'released', 'archived']),
]
VERSION_CATALOG_PARAMETERS = VERSION_PARAMETERS + [
    OpenApiParameter('project_id', int),
    OpenApiParameter('library', str, enum=['case_library', 'dev_library']),
]
CASE_PARAMETERS = PAGE_PARAMETERS + [
    OpenApiParameter('title', str, description='按用例标题进行包含匹配。'),
    OpenApiParameter('test_item', str, description='按测试项精确匹配。'),
    OpenApiParameter('status', str, description='pass,fail,pending,na；可用逗号分隔。'),
    OpenApiParameter('assignee_id', int),
    OpenApiParameter('priority', str, enum=['P0', 'P1', 'P2', 'P3']),
    OpenApiParameter('type_code', str),
    OpenApiParameter('execution_method', str, enum=['manual', 'automated']),
    OpenApiParameter('module', str),
    OpenApiParameter('execution_state', str, enum=['pending', 'completed'], description='仅执行库可用。'),
]
COMMENT_LOG_PARAMETERS = PAGE_PARAMETERS + [OpenApiParameter('testcase_id', int)]
ATTACHMENT_CHUNK_PARAMETERS = [
    OpenApiParameter('offset', int, description='字节偏移，默认 0。'),
    OpenApiParameter('limit', int, description='每次读取 1–32768 字节，默认 16384。'),
]
SYNC_PARAMETERS = [
    OpenApiParameter('page_size', int, description='每页 1–100 条，默认 20；同一轮保持不变。'),
    OpenApiParameter('cursor', str, description='next_cursor 或最终 sync_cursor；不传则开始全量。'),
]
STATISTICS_PARAMETERS = [OpenApiParameter('group_by', str, enum=['status', 'priority', 'type', 'module'])]
ASSIGNEE_PARAMETERS = [
    OpenApiParameter('module', str), OpenApiParameter('type_code', str),
    OpenApiParameter('priority', str, enum=['P0', 'P1', 'P2', 'P3']),
]
COMMON_ERRORS = {
    400: OpenApiResponse(ExternalErrorSerializer, description='非法参数或游标范围不匹配'),
    401: OpenApiResponse(ExternalErrorSerializer, description='外部 API Key 缺失、无效或过期'),
    403: OpenApiResponse(ExternalErrorSerializer, description='项目未授权'),
    404: OpenApiResponse(ExternalErrorSerializer, description='范围内资源不存在'),
    405: OpenApiResponse(ExternalErrorSerializer, description='只允许 GET'),
    429: OpenApiResponse(ExternalErrorSerializer, description='超过每 Key 每分钟配额'),
}
SYNC_ERRORS = {**COMMON_ERRORS, 410: OpenApiResponse(ExternalErrorSerializer, description='游标过期或事件缺失，需重新全量同步')}

CASE_EXAMPLES = [
    OpenApiExample('单条用例列表', value={
        'scope': {'project_id': 100, 'library': 'dev_library', 'version_id': 200, 'version_name': 'v2.0.0'},
        'data': [{
            'id': 501, 'project_id': 100, 'project_name': '智能焊接系统', 'library': 'dev_library',
            'version_id': 200, 'version_name': 'v2.0.0', 'module': '焊接', 'test_item': '起弧',
            'title': '起弧正常', 'preconditions': '', 'steps': '启动并执行起弧', 'test_data': '',
            'expected': '起弧成功', 'priority': 'P1', 'type_code': 'functional', 'type_name': '功能',
            'execution_method': 'manual', 'status': 'pass', 'assignee': {'id': 8, 'display_name': '张三'},
            'created_by': {'id': 1, 'display_name': '管理员'}, 'updated_by': {'id': 8, 'display_name': '张三'},
            'created_at': '2026-09-28T00:00:00Z', 'updated_at': '2026-09-28T01:00:00Z',
        }], 'next_cursor': None, 'request_id': 'req_example',
    }, response_only=True, status_codes=['200']),
    OpenApiExample('空列表', value={
        'scope': {'project_id': 100, 'library': 'dev_library', 'version_id': 200, 'version_name': 'v2.0.0'},
        'data': [], 'next_cursor': None, 'request_id': 'req_example',
    }, response_only=True, status_codes=['200']),
    OpenApiExample('无权限', value={
        'error': {'code': 'project_forbidden', 'message': '项目不在 API Key 授权范围内。'},
        'request_id': 'req_example',
    }, response_only=True, status_codes=['403']),
]
SYNC_EXAMPLES = [OpenApiExample('完整同步事件', value={
    'scope': {'project_id': 100, 'library': 'dev_library', 'version_id': 200, 'version_name': 'v2.0.0'},
    'data': [{
        'event_id': 42, 'entity': 'testcase', 'operation': 'upsert', 'id': 501,
        'occurred_at': '2026-09-28T01:00:00Z', 'data': CASE_EXAMPLES[0].value['data'][0],
    }], 'sync_cursor': '<不透明游标>', 'request_id': 'req_example',
}, response_only=True, status_codes=['200'])]


class ExternalKeyScheme(OpenApiAuthenticationExtension):
    target_class = 'external_api.authentication.ExternalKeyAuthentication'
    name = 'ExternalAPIKey'

    def get_security_definition(self, auto_schema):
        return {
            'type': 'http', 'scheme': 'bearer',
            'description': '独立外部 API Key；后台 JWT 不可用于这些接口。',
        }
