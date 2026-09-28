from django.contrib.auth import get_user_model
from django.db.models import Q
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver

from testcases.models import TestCase, TestCaseComment, TestCaseLog
from projects.models import Version

from .models import ExternalChangeEvent
from .serializers import case_data, comment_data, log_data

User = get_user_model()


def case_scope(case):
    return {
        'project_id': case.project_id,
        'library': case.version.category if case.version_id else None,
        'version_id': case.version_id,
    }


def publish(entity, entity_id, scope, operation, payload=None):
    return ExternalChangeEvent.objects.create(
        project_id=scope['project_id'], library=scope['library'], version_id=scope['version_id'],
        entity=entity, entity_id=entity_id, operation=operation, payload=payload,
    )


def publish_related(case, scope, operation):
    for comment in case.comments.select_related('author'):
        publish('comment', comment.pk, scope, operation,
                comment_data(comment) if operation == 'upsert' else None)
    for log in case.logs.select_related('operator'):
        publish('log', log.pk, scope, operation,
                log_data(log) if operation == 'upsert' else None)


def publish_case(case, *, old_scope=None, old_deleted=False):
    new_scope = case_scope(case)
    if old_scope and old_scope != new_scope and not old_deleted:
        publish('testcase', case.pk, old_scope, 'delete')
        publish_related(case, old_scope, 'delete')
    if case.is_deleted:
        if not old_scope or old_scope == new_scope:
            publish('testcase', case.pk, new_scope, 'delete')
        return
    publish('testcase', case.pk, new_scope, 'upsert', case_data(case))
    if old_deleted or (old_scope and old_scope != new_scope):
        publish_related(case, new_scope, 'upsert')


def publish_bulk_cases(case_ids):
    for case in TestCase.objects.filter(pk__in=case_ids).select_related(
        'project', 'version', 'created_by', 'updated_by', 'assigned_to'
    ).prefetch_related('project__case_types'):
        publish_case(case)


def publish_bulk_logs(log_ids):
    for log in TestCaseLog.objects.filter(pk__in=log_ids).select_related('operator', 'test_case__version'):
        if not log.test_case.is_deleted:
            publish('log', log.pk, case_scope(log.test_case), 'upsert', log_data(log))


@receiver(pre_save, sender=TestCase)
def remember_case_scope(sender, instance, **kwargs):
    if instance.pk:
        old = TestCase.objects.filter(pk=instance.pk).select_related('version').first()
        if old:
            instance._external_old_scope = case_scope(old)
            instance._external_old_deleted = old.is_deleted


@receiver(post_save, sender=TestCase)
def case_saved(sender, instance, **kwargs):
    persisted = TestCase.objects.select_related(
        'project', 'version', 'created_by', 'updated_by', 'assigned_to'
    ).prefetch_related('project__case_types').get(pk=instance.pk)
    publish_case(
        persisted,
        old_scope=getattr(instance, '_external_old_scope', None),
        old_deleted=getattr(instance, '_external_old_deleted', False),
    )


@receiver(pre_delete, sender=TestCase)
def case_deleted(sender, instance, **kwargs):
    if not instance.is_deleted:
        publish('testcase', instance.pk, case_scope(instance), 'delete')


@receiver(post_save, sender=TestCaseComment)
def comment_saved(sender, instance, **kwargs):
    if not instance.test_case.is_deleted:
        publish('comment', instance.pk, case_scope(instance.test_case), 'upsert', comment_data(instance))


@receiver(pre_delete, sender=TestCaseComment)
def comment_deleted(sender, instance, **kwargs):
    if not instance.test_case.is_deleted:
        publish('comment', instance.pk, case_scope(instance.test_case), 'delete')


@receiver(post_save, sender=TestCaseLog)
def log_saved(sender, instance, **kwargs):
    if not instance.test_case.is_deleted:
        publish('log', instance.pk, case_scope(instance.test_case), 'upsert', log_data(instance))


@receiver(pre_delete, sender=TestCaseLog)
def log_deleted(sender, instance, **kwargs):
    if not instance.test_case.is_deleted:
        publish('log', instance.pk, case_scope(instance.test_case), 'delete')


@receiver(pre_delete, sender=Version)
def remember_version_cases(sender, instance, **kwargs):
    instance._external_case_ids = list(TestCase.objects.filter(version_id=instance.pk).values_list('pk', flat=True))


@receiver(pre_save, sender=Version)
def remember_version_name(sender, instance, **kwargs):
    if instance.pk:
        instance._external_old_name = Version.objects.filter(pk=instance.pk).values_list('name', flat=True).first()


@receiver(post_save, sender=Version)
def version_name_changed(sender, instance, **kwargs):
    old_name = getattr(instance, '_external_old_name', None)
    name = Version.objects.filter(pk=instance.pk).values_list('name', flat=True).first()
    if old_name is None or old_name == name:
        return
    for case in TestCase.objects.filter(version_id=instance.pk, project_id=instance.project_id, is_deleted=False).select_related(
        'project', 'version', 'assigned_to', 'created_by', 'updated_by'
    ).prefetch_related('project__case_types'):
        publish_case(case)


@receiver(post_delete, sender=Version)
def version_deleted(sender, instance, **kwargs):
    ids = getattr(instance, '_external_case_ids', [])
    for case in TestCase.objects.filter(pk__in=ids, version__isnull=True).select_related(
        'project', 'assigned_to', 'created_by', 'updated_by'
    ).prefetch_related('project__case_types'):
        if not case.is_deleted:
            publish_case(case, old_deleted=True)


@receiver(pre_save, sender=User)
def remember_username(sender, instance, **kwargs):
    if instance.pk:
        instance._external_old_username = User.objects.filter(pk=instance.pk).values_list('username', flat=True).first()


@receiver(post_save, sender=User)
def username_changed(sender, instance, **kwargs):
    old = getattr(instance, '_external_old_username', None)
    if old is None or old == User.objects.filter(pk=instance.pk).values_list('username', flat=True).first():
        return
    for case in TestCase.objects.filter(
        Q(assigned_to_id=instance.pk) | Q(created_by_id=instance.pk) | Q(updated_by_id=instance.pk),
        is_deleted=False,
    ).select_related('project', 'version', 'assigned_to', 'created_by', 'updated_by').prefetch_related('project__case_types'):
        publish_case(case)
    for comment in TestCaseComment.objects.filter(
        author_id=instance.pk, test_case__is_deleted=False,
    ).select_related('author', 'test_case__version'):
        publish('comment', comment.pk, case_scope(comment.test_case), 'upsert', comment_data(comment))
    for log in TestCaseLog.objects.filter(
        operator_id=instance.pk, test_case__is_deleted=False,
    ).select_related('operator', 'test_case__version'):
        publish('log', log.pk, case_scope(log.test_case), 'upsert', log_data(log))


@receiver(pre_delete, sender=User)
def remember_user_dependents(sender, instance, **kwargs):
    instance._external_case_ids = list(TestCase.objects.filter(
        Q(assigned_to_id=instance.pk) | Q(created_by_id=instance.pk) | Q(updated_by_id=instance.pk)
    ).values_list('pk', flat=True))
    instance._external_log_ids = list(TestCaseLog.objects.filter(operator_id=instance.pk).values_list('pk', flat=True))


@receiver(post_delete, sender=User)
def user_deleted(sender, instance, **kwargs):
    for case in TestCase.objects.filter(
        pk__in=getattr(instance, '_external_case_ids', []), is_deleted=False,
    ).select_related('project', 'version', 'assigned_to', 'created_by', 'updated_by').prefetch_related('project__case_types'):
        publish_case(case)
    for log in TestCaseLog.objects.filter(
        pk__in=getattr(instance, '_external_log_ids', []), test_case__is_deleted=False,
    ).select_related('operator', 'test_case__version'):
        publish('log', log.pk, case_scope(log.test_case), 'upsert', log_data(log))
