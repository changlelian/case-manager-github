from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from external_api.models import ExternalChangeEvent, ExternalEventRetention, ExternalRateBucket, ExternalRequestAudit


class Command(BaseCommand):
    help = 'Remove expired external API events, audit records, and rate-limit buckets.'

    def handle(self, *args, **options):
        cursor_age = getattr(settings, 'EXTERNAL_SYNC_CURSOR_MAX_AGE_SECONDS', 30 * 24 * 60 * 60)
        event_days = getattr(settings, 'EXTERNAL_EVENT_RETENTION_DAYS', 31)
        if event_days * 24 * 60 * 60 <= cursor_age:
            raise CommandError('Event retention must exceed sync cursor lifetime.')
        now = timezone.now()
        event_cutoff = now - timedelta(days=event_days)
        with transaction.atomic():
            old_events = ExternalChangeEvent.objects.filter(occurred_at__lt=event_cutoff)
            highest_deleted_id = old_events.aggregate(value=Max('id'))['value'] or 0
            event_count, _ = old_events.delete()
            if highest_deleted_id:
                retention, _ = ExternalEventRetention.objects.select_for_update().get_or_create(pk=1)
                retention.floor_event_id = max(retention.floor_event_id, highest_deleted_id)
                retention.save(update_fields=['floor_event_id', 'updated_at'])
        audit_cutoff = now - timedelta(days=getattr(settings, 'EXTERNAL_AUDIT_RETENTION_DAYS', 90))
        rate_cutoff = now - timedelta(days=2)
        audit_count, _ = ExternalRequestAudit.objects.filter(created_at__lt=audit_cutoff).delete()
        rate_count, _ = ExternalRateBucket.objects.filter(minute__lt=rate_cutoff).delete()
        self.stdout.write(f'events={event_count} audits={audit_count} rate_buckets={rate_count}')
