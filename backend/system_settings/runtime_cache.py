"""Ephemeral hints only. DB owns permissions, leases, state transitions and results."""
import hashlib
import logging
import time
from datetime import datetime
from functools import lru_cache

from django.conf import settings
from django.db import transaction
from django.db.models import Count
from redis import Redis
from redis.exceptions import RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

log = logging.getLogger(__name__)
_retry_at = 0


@lru_cache(maxsize=4)
def client(url):
    return Redis.from_url(url, socket_timeout=0.15, socket_connect_timeout=0.15,
                          retry=Retry(NoBackoff(), 0), decode_responses=True)


def call(method, *args, **kwargs):
    global _retry_at
    url = settings.AUTOMATION_REDIS_URL
    if not url or time.monotonic() < _retry_at:
        return None
    try:
        return getattr(client(url), method)(*args, **kwargs)
    except (RedisError, OSError, ValueError, UnicodeError):
        _retry_at = time.monotonic() + 5
        log.warning('Automation cache unavailable. Using database.')
        return None


def available():
    return bool(call('ping'))


def key(kind, *parts):
    db = settings.DATABASES['default']
    digest = hashlib.sha256(repr((db['HOST'], db['PORT'], str(db['NAME']), parts)).encode()).hexdigest()
    return f'{settings.AUTOMATION_CACHE_PREFIX}:v1:{kind}:{digest}'


def seen_key(node):
    return key('seen', node.pk, node.updated_at, node.credential_hash)


def heartbeat(node, now):
    return call('set', seen_key(node), now.isoformat(), ex=90)


def refresh_nodes(nodes):
    rows = list(nodes)
    missing = [node for node in rows if not getattr(node, '_cache_checked', False)]
    if not missing:
        return rows
    values = call('mget', [seen_key(node) for node in missing])
    for node, value in zip(missing, values or [None] * len(missing)):
        node._cache_checked = True
        if value and node.last_seen_at:
            try:
                seen = datetime.fromisoformat(value)
                if node.last_seen_at < seen <= datetime.now(node.last_seen_at.tzinfo):
                    node.last_seen_at = seen
            except (ValueError, TypeError):
                pass
    return rows


def control_key(task_id, node, lease):
    return key('poll', task_id, node, lease)


def hint(task_id, node, lease):
    value = call('get', control_key(task_id, node, lease))
    if value:
        try:
            case, deadline = value.split('|')
            if float(deadline) > time.time():
                return int(case)
        except (ValueError, TypeError):
            pass
    return None


def running_hint(task_id, node, lease, case):
    return hint(task_id, node, lease) == (case or 0)


def remember(task, node, lease, renew_at):
    # A stop/finish invalidates the hint. Never let an older concurrent poll
    # overwrite the invalidation or postpone the database lease renewal.
    deadline = min(renew_at.timestamp(), time.time() + 4)
    if task.status == 'running' and not task.stop_case_requested and deadline > time.time():
        call('set', control_key(task.pk, node, lease), f'{task.current_case_id or 0}|{deadline}', ex=4, nx=True)


def count_key(task):
    return key('results', task.pk, task.lease, task.status)


def invalidate(task):
    control = control_key(task.pk, task.node_id, task.lease)
    count = count_key(task)

    def clear():
        call('set', control, 'changed', ex=4)
        call('delete', count)
    transaction.on_commit(clear)


def fill_counts(rows):
    from .models import AutomationEvent
    if not rows:
        return
    values = call('mget', [count_key(task) for task in rows])
    missing = {}
    for task, value in zip(rows, values or [None] * len(rows)):
        if value and value.isdecimal() and len(value) <= 9:
            task.result_count = int(value)
        else:
            missing[task.pk] = task
    if not missing:
        return
    counts = dict(AutomationEvent.objects.filter(task_id__in=missing, is_result=True)
                  .order_by().values_list('task_id').annotate(total=Count('*')))
    for task in missing.values():
        task.result_count = counts.get(task.pk, 0)
    if values is not None:
        try:
            with client(settings.AUTOMATION_REDIS_URL).pipeline(transaction=False) as pipe:
                for task in missing.values():
                    pipe.set(count_key(task), task.result_count, ex=5 if not task.finished_at else 600)
                pipe.execute()
        except (RedisError, OSError, ValueError):
            pass
