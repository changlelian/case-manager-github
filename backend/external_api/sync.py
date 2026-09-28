from django.conf import settings
from django.core import signing
from django.db.models import Max
from rest_framework.exceptions import APIException, ValidationError

from testcases.models import TestCase, TestCaseComment, TestCaseLog

from .models import ExternalChangeEvent, ExternalEventRetention
from .pagination import page_size_from_request
from .serializers import case_data, comment_data, log_data, utc_time


SYNC_CURSOR_SALT = 'external-sync-v1'


class SyncCursorExpired(APIException):
    status_code = 410
    default_detail = '同步游标已过期，请重新全量同步。'
    default_code = 'sync_cursor_expired'


def _encode(state):
    return signing.dumps(state, salt=SYNC_CURSOR_SALT)


def _decode(raw, binding):
    try:
        state = signing.loads(
            raw, salt=SYNC_CURSOR_SALT,
            max_age=getattr(settings, 'EXTERNAL_SYNC_CURSOR_MAX_AGE_SECONDS', 30 * 24 * 60 * 60),
        )
    except signing.SignatureExpired:
        raise SyncCursorExpired()
    except signing.BadSignature:
        raise ValidationError('同步游标无效。')
    if state.get('binding') != binding:
        raise ValidationError('同步游标与 API Key、项目、版本或分页设置不匹配。')
    return state


def _watermark():
    current = ExternalChangeEvent.objects.aggregate(value=Max('id'))['value'] or 0
    floor = ExternalEventRetention.objects.filter(pk=1).values_list('floor_event_id', flat=True).first() or 0
    return max(current, floor)


def _retention_floor():
    return ExternalEventRetention.objects.filter(pk=1).values_list('floor_event_id', flat=True).first() or 0


def _full_queryset(project, version, entity):
    cases = TestCase.objects.filter(project=project, version=version, is_deleted=False)
    if entity == 'testcase':
        return cases.select_related('project', 'version', 'assigned_to', 'created_by', 'updated_by').prefetch_related('project__case_types')
    if entity == 'comment':
        return TestCaseComment.objects.filter(test_case__in=cases).select_related('author')
    return TestCaseLog.objects.filter(test_case__in=cases).select_related('operator')


def _full_page(project, version, state, size):
    serializers = {'testcase': case_data, 'comment': comment_data, 'log': log_data}
    timestamp_field = {'testcase': 'updated_at', 'comment': 'updated_at', 'log': 'created_at'}
    names = list(serializers)
    entries = []
    for index in range(state['entity_index'], len(names)):
        name = names[index]
        last_id = state['last_id'] if index == state['entity_index'] else 0
        remaining = size + 1 - len(entries)
        if remaining <= 0:
            break
        queryset = _full_queryset(project, version, name).filter(id__gt=last_id).order_by('id')
        for obj in queryset[:remaining]:
            entries.append(({
                'event_id': f'snapshot:{name}:{obj.id}', 'entity': name,
                'operation': 'upsert', 'id': obj.id,
                'occurred_at': utc_time(getattr(obj, timestamp_field[name])),
                'data': serializers[name](obj),
            }, index, obj.id))
    has_more = len(entries) > size
    emitted = entries[:size]
    data = [entry[0] for entry in emitted]
    if has_more:
        _, entity_index, last_id = emitted[-1]
        next_state = {**state, 'entity_index': entity_index, 'last_id': last_id}
        return {'data': data, 'next_cursor': _encode(next_state)}
    return {'data': data, 'sync_cursor': _encode({
        'binding': state['binding'], 'mode': 'checkpoint', 'after_event': state['watermark'],
    })}


def _delta_page(scope, state, size):
    queryset = ExternalChangeEvent.objects.filter(
        project_id=scope['project_id'], library=scope['library'], version_id=scope['version_id'],
        id__gt=state['after_event'], id__lte=state['watermark'],
    ).order_by('id')
    events = list(queryset[:size + 1])
    has_more = len(events) > size
    events = events[:size]
    data = []
    for event in events:
        item = {
            'event_id': event.id, 'entity': event.entity, 'operation': event.operation,
            'id': event.entity_id, 'occurred_at': utc_time(event.occurred_at),
        }
        if event.operation == 'upsert':
            item['data'] = event.payload
        else:
            item['tombstone'] = {
                'id': event.entity_id, 'project_id': event.project_id,
                'library': event.library, 'version_id': event.version_id,
                'deleted_at': utc_time(event.occurred_at),
            }
        data.append(item)
    if has_more:
        return {'data': data, 'next_cursor': _encode({**state, 'after_event': events[-1].id})}
    return {'data': data, 'sync_cursor': _encode({
        'binding': state['binding'], 'mode': 'checkpoint', 'after_event': state['watermark'],
    })}


def sync_response(request, project, version, scope):
    size = page_size_from_request(request)
    scope_identity = {key: value for key, value in scope.items() if key != 'version_name'}
    binding = {'protocol': 1, 'key_id': request.auth.id, 'scope': scope_identity, 'page_size': size}
    raw = request.query_params.get('cursor')
    if not raw:
        state = {
            'binding': binding, 'mode': 'full', 'watermark': _watermark(),
            'entity_index': 0, 'last_id': 0,
        }
    else:
        state = _decode(raw, binding)
        current_watermark = _watermark()
        if (state.get('after_event', state.get('watermark', 0)) < _retention_floor() or
                state.get('after_event', 0) > current_watermark or
                state.get('watermark', 0) > current_watermark):
            raise SyncCursorExpired()
        if state.get('mode') == 'checkpoint':
            after_event = state.get('after_event')
            if not isinstance(after_event, int) or after_event < 0:
                raise ValidationError('同步游标无效。')
            state = {
                'binding': binding, 'mode': 'delta', 'after_event': after_event,
                'watermark': _watermark(),
            }
    if state.get('mode') == 'full':
        if not isinstance(state.get('entity_index'), int) or state['entity_index'] not in range(3) or not isinstance(state.get('last_id'), int):
            raise ValidationError('同步游标无效。')
        result = _full_page(project, version, state, size)
    elif state.get('mode') == 'delta':
        if not isinstance(state.get('after_event'), int) or not isinstance(state.get('watermark'), int):
            raise ValidationError('同步游标无效。')
        result = _delta_page(scope, state, size)
    else:
        raise ValidationError('同步游标无效。')
    return {'scope': scope, **result}
