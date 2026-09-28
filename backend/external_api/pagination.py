from django.core import signing
from rest_framework.exceptions import ValidationError


LIST_CURSOR_SALT = 'external-list-v1'
CURSOR_MAX_AGE = 30 * 24 * 60 * 60


def page_size_from_request(request):
    raw = request.query_params.get('page_size', '20')
    if not raw.isdecimal() or not 1 <= int(raw) <= 100:
        raise ValidationError('page_size 必须为 1 至 100。')
    return int(raw)


def cursor_page(request, queryset, serializer, *, scope, kind):
    size = page_size_from_request(request)
    filters = sorted((key, request.query_params.getlist(key)) for key in request.query_params if key not in {'cursor', 'page_size'})
    scope_identity = {key: value for key, value in scope.items() if key != 'version_name'} if isinstance(scope, dict) else scope
    binding = {'key_id': request.auth.id, 'scope': scope_identity, 'kind': kind, 'filters': filters, 'page_size': size}
    last_id = 0
    raw = request.query_params.get('cursor')
    if raw:
        try:
            cursor = signing.loads(raw, salt=LIST_CURSOR_SALT, max_age=CURSOR_MAX_AGE)
        except (signing.BadSignature, signing.SignatureExpired):
            raise ValidationError('分页游标无效或已过期。')
        if cursor.get('binding') != binding or not isinstance(cursor.get('last_id'), int):
            raise ValidationError('分页游标与请求范围不匹配。')
        last_id = cursor['last_id']
    items = list(queryset.filter(id__gt=last_id).order_by('id')[:size + 1])
    next_cursor = None
    if len(items) > size:
        items = items[:size]
        next_cursor = signing.dumps({'binding': binding, 'last_id': items[-1].id}, salt=LIST_CURSOR_SALT)
    return {'data': [serializer(item) for item in items], 'next_cursor': next_cursor}
