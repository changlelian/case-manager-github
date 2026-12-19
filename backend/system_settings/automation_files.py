"""Private storage. Legacy binary fields hold either JPEG/gzip bytes or a typed relative reference."""
import logging
import re
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from rest_framework.exceptions import NotFound

from .models import AutomationTask

log = logging.getLogger(__name__)
PREFIX = b'file:v1:'
SUFFIX = {'screenshots': '.jpg', 'reports': '.json.gz'}


def directory(task_id, kind):
    return Path(settings.AUTOMATION_MEDIA_ROOT) / f'task_{int(task_id)}' / kind


def read_file(value, task_id, kind):
    value = bytes(value)
    if not value.startswith(PREFIX):
        return value
    name = value[len(PREFIX):].decode('ascii', errors='replace')
    if not re.fullmatch('[a-f0-9]{32}' + re.escape(SUFFIX[kind]), name):
        raise NotFound('执行文件索引无效。')
    try:
        return (directory(task_id, kind) / name).read_bytes()
    except FileNotFoundError:
        raise NotFound('执行文件缺失，请检查服务器的自动化存储目录。') from None


@contextmanager
def stage_file(task_id, kind, body):
    """Write outside SQLite's writer lock. Discard duplicate uploads and rejected updates."""
    folder = directory(task_id, kind)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (uuid4().hex + SUFFIX[kind])
    state = {'reference': PREFIX + path.name.encode('ascii'), 'used': False}
    keep = False
    try:
        with path.open('xb') as stream:
            stream.write(body)
        yield state
        keep = state['used']
    finally:
        if not keep:
            path.unlink(missing_ok=True)


def remove_after_commit(task_id, kind):
    # Never delete evidence before the corresponding database transaction commits.
    folder = directory(task_id, kind)

    def cleanup():
        try:
            for file in folder.glob('*' + SUFFIX[kind]):
                if re.fullmatch('[a-f0-9]{32}' + re.escape(SUFFIX[kind]), file.name):
                    file.unlink(missing_ok=True)
        except OSError:
            log.exception('Automation file cleanup failed for task %s', task_id)
    transaction.on_commit(cleanup)


@receiver(post_delete, sender=AutomationTask)
def remove_task_files(sender, instance, **kwargs):
    for kind in SUFFIX:
        remove_after_commit(instance.pk, kind)
