"""Project-scoped Midscene data. No HTML or scripts are accepted from a worker."""
import base64
import gzip
import io
import json
import zlib

from django.db.models import Count, Exists, F, Max, OuterRef, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .automation_files import read_file, stage_file
from .execution_nodes import ExecutionNodeAuthentication
from .performance import sqlite_writer
from .models import AutomationCaseReport, AutomationEvent, AutomationTask


MAX_UPLOAD = 32 * 1024 * 1024
MAX_DUMP = 96 * 1024 * 1024
PRIVATE = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}


def validate_dump(body):
    if len(body) > MAX_UPLOAD:
        raise ValidationError('单条用例报告压缩后不能超过 32 MB。')
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
            raw = stream.read(MAX_DUMP + 1)
        if len(raw) > MAX_DUMP:
            raise ValidationError('单条用例报告解压后不能超过 96 MB。')
        dump = json.loads(raw.decode('utf-8'))
    except (ValueError, RecursionError, OSError, EOFError, zlib.error):
        raise ValidationError('无法读取 Midscene 报告。')
    if not (isinstance(dump, dict) and isinstance(dump.get('sdkVersion'), str)
            and isinstance(dump.get('executions'), list) and dump['executions']
            and all(isinstance(e, dict) and isinstance(e.get('tasks'), list) for e in dump['executions'])):
        raise ValidationError('Midscene 报告缺少执行记录。')


class WorkerReportView(APIView):
    authentication_classes = [ExecutionNodeAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, task_id, case_id):
        lease = request.headers.get('X-Task-Lease')
        if not lease or len(lease) > 48:
            raise ValidationError('缺少任务凭证。')
        tasks = AutomationTask.objects.filter(
            node=request.auth, pk=task_id, lease=lease, status__in=['running', 'cancelling'],
        )
        task = get_object_or_404(tasks.only('id', 'cases'), lease_until__gt=timezone.now())
        # Case 0 is reserved for an interruption before the first case starts.
        if case_id and not any(c['id'] == case_id for c in task.cases):
            raise ValidationError('该用例不属于任务。')
        body = request.stream.read(MAX_UPLOAD + 1) if request.stream else b''
        validate_dump(body)
        with stage_file(task_id, 'reports', body) as upload, sqlite_writer():
            if not tasks.filter(lease_until__gt=timezone.now()).exists():
                raise NotFound('执行任务已结束。')
            _, upload['used'] = AutomationCaseReport.objects.get_or_create(
                task_id=task_id, case_id=case_id, defaults={'dump_gzip': upload['reference']},
            )
        return Response(status=204)


def report_list(tasks):
    # Keep the report and screenshot blobs out of the table query.
    def count(outcome):
        return Count('events', filter=Q(events__is_result=True, events__outcome=outcome))

    return tasks.values(
        'id', 'name', 'project', 'version_name', 'node_name', 'status', 'case_count',
        'plan_name', 'plan_revision', 'started_at', 'finished_at', project_name=F('project__name'),
    ).annotate(
        passed=count('passed'), failed=count('failed'), uncertain=count('uncertain'),
        errors=count('error'), stopped=count('stopped'), blocked=count('blocked'),
        has_native=Exists(AutomationCaseReport.objects.filter(task_id=OuterRef('pk'))),
        has_events=Exists(AutomationEvent.objects.filter(task_id=OuterRef('pk'))),
    ).order_by('-id')


def report_index(task):
    # The index includes unstarted cases. Never fetch HTML dumps or step screenshots here.
    native = set(task.case_reports.values_list('case_id', flat=True))
    recorded = {row['case_id']: row for row in task.events.filter(exploration=None).order_by().values('case_id').annotate(
        event_count=Count('pk'), result=Max('outcome', filter=Q(is_result=True)),
    )}
    live = task.status in ('running', 'cancelling')
    cases = []
    for case in task.cases:
        pk = case['id']
        events = recorded.get(pk, {})
        outcome = events.get('result')
        if not outcome:
            if live and task.current_case_id == pk:
                outcome = 'cancelling' if task.stop_case_requested or task.status == 'cancelling' else 'running'
            elif events or pk in native:
                outcome = 'incomplete'
            else:
                outcome = 'pending' if live else 'unstarted'
        cases.append({'id': pk, 'title': case['title'], 'module': case.get('module', ''),
                      'native': pk in native, 'event_count': events.get('event_count', 0), 'outcome': outcome})
    if 0 in native or (None in recorded and (len(cases) != 1 or not cases[0]['event_count'])):
        cases.append({'id': 0, 'title': '启动与环境检查', 'native': 0 in native,
                      'event_count': recorded.get(None, {}).get('event_count', 0)})
    if task.explorations:
        counts = dict(task.events.exclude(exploration=None).order_by().values('exploration').annotate(
            n=Count('pk')).values_list('exploration', 'n'))
        for index, spec in enumerate(task.explorations, start=1):
            cases.append({'id': f'explore-{index}', 'exploration': index, 'module': spec['module'],
                          'title': '自主探索 · ' + spec['module'], 'goal': spec['goal'], 'native': False,
                          'event_count': counts.get(index, 0)})
    return Response(cases, headers=PRIVATE)


def case_report(task, case_id, exploration=None):
    if exploration is not None and not 1 <= exploration <= len(task.explorations):
        raise NotFound('该任务没有对应的模块探索。')
    body = None if exploration else task.case_reports.filter(case_id=case_id).values_list('dump_gzip', flat=True).first()
    if body:
        return HttpResponse(read_file(body, task.pk, 'reports'), content_type='application/json',
                            headers={**PRIVATE, 'Content-Encoding': 'gzip'})
    # Old nodes recorded platform events only. Preserve the original times and evidence.
    events = Q(case_id=case_id or None)
    if case_id and len(task.cases) == 1 and task.cases[0]['id'] == case_id:
        events |= Q(case_id=None)
    rows = [{
        'sequence': e.sequence, 'step': e.step, 'outcome': e.outcome, 'actual': e.actual,
        'expected': e.expected, 'time': int(e.created_at.timestamp() * 1000),
        'image': base64.b64encode(read_file(e.screenshot, task.pk, 'screenshots')).decode('ascii') if e.has_screenshot else '',
    } for e in task.events.filter(events, exploration=exploration).iterator(chunk_size=10)]
    if not rows:
        raise NotFound('该用例尚无报告。')
    return Response({'events': rows, **({'exploration': exploration} if exploration else {})}, headers=PRIVATE)
