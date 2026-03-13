from django.core.management.base import BaseCommand
from django.utils import timezone
from testcases.models import TestCaseLog
from accounts.models import UserActivityLog
from datetime import timedelta

class Command(BaseCommand):
    help = 'Cleans up logs older than 1 year (365 days).'

    def handle(self, *args, **options):
        # Calculate the threshold date (1 year ago)
        one_year_ago = timezone.now() - timedelta(days=365)
        
        # 1. Cleanup TestCaseLog
        test_case_logs = TestCaseLog.objects.filter(created_at__lt=one_year_ago)
        tc_count = test_case_logs.count()
        if tc_count > 0:
            test_case_logs.delete()
            self.stdout.write(self.style.SUCCESS(f'Deleted {tc_count} old TestCaseLogs.'))
        else:
            self.stdout.write(f'No old TestCaseLogs to delete.')

        # 2. Cleanup UserActivityLog
        user_activity_logs = UserActivityLog.objects.filter(created_at__lt=one_year_ago)
        ua_count = user_activity_logs.count()
        if ua_count > 0:
            user_activity_logs.delete()
            self.stdout.write(self.style.SUCCESS(f'Deleted {ua_count} old UserActivityLogs.'))
        else:
            self.stdout.write(f'No old UserActivityLogs to delete.')
