"""Bounded diagnostics for automation traffic. No SQL text, query strings or payloads."""
import logging
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from time import perf_counter

from django.conf import settings
from django.db import connection

metrics = ContextVar('automation_metrics', default=None)
writer = Lock()
logger = logging.getLogger('automation.performance')


@contextmanager
def measure(field):
    start = perf_counter()
    try:
        yield
    finally:
        current = metrics.get()
        if current is not None:
            current[field] += (perf_counter() - start) * 1000


@contextmanager
def sqlite_writer():
    # SQLite already accepts only one writer. Queue short worker writes before
    # entering the transaction, not while uploading files or calling the model.
    if connection.vendor != 'sqlite' or connection.in_atomic_block:
        yield
        return
    with measure('queue'):
        writer.acquire()
    try:
        yield
    finally:
        writer.release()


class AutomationTimingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith('/api/automation/'):
            return self.get_response(request)
        stats = dict(sql=0, queries=0, slowest=0, slow_count=0, busy=0, queue=0, model=0)
        token = metrics.set(stats)

        def observe(execute, sql, params, many, context):
            started = perf_counter()
            try:
                return execute(sql, params, many, context)
            except Exception as exc:
                code = getattr(exc.__cause__, 'sqlite_errorcode', 0) or 0
                if (code & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    stats['busy'] += 1
                raise
            finally:
                ms = (perf_counter() - started) * 1000
                stats['sql'] += ms
                stats['queries'] += 1
                stats['slowest'] = max(stats['slowest'], ms)
                if ms >= settings.AUTOMATION_SLOW_SQL_MS:
                    stats['slow_count'] += 1
                    verb = sql.lstrip().partition(' ')[0].upper()
                    stats['statement'] = verb if verb in ('SELECT', 'UPDATE', 'INSERT', 'DELETE', 'BEGIN') else 'OTHER'

        started = perf_counter()
        try:
            with connection.execute_wrapper(observe):
                response = self.get_response(request)
        finally:
            metrics.reset(token)
        stats['total'] = (perf_counter() - started) * 1000
        response['Server-Timing'] = ', '.join(
            f'{key};dur={stats[key]:.1f}' for key in ('total', 'sql', 'queue', 'model'))
        if (stats['total'] >= settings.AUTOMATION_SLOW_REQUEST_MS or stats['slow_count']
                or stats['busy'] or stats['queue'] >= settings.AUTOMATION_SLOW_SQL_MS
                or response.status_code >= 500):
            logger.warning(
                '%s %s status=%d total_ms=%.1f sql_ms=%.1f queries=%d slow_sql=%d max_sql_ms=%.1f '
                'operation=%s sqlite_queue_ms=%.1f busy_errors=%d model_ms=%.1f',
                request.method, getattr(request.resolver_match, 'view_name', None), response.status_code,
                stats['total'], stats['sql'], stats['queries'], stats['slow_count'], stats['slowest'],
                stats.get('statement', '-'), stats['queue'], stats['busy'], stats['model'])
        return response
