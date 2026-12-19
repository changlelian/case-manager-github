from django.core.management.base import BaseCommand
from django.conf import settings
from django.core.management import call_command
from .backup_db import backup_suffix
import time
import os
from pathlib import Path
from datetime import datetime, timedelta

class Command(BaseCommand):
    help = 'Runs the backup scheduler (checks every hour)'

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS('Starting backup scheduler...'))
        
        backup_dir = settings.BASE_DIR / 'backups'
        backup_dir.mkdir(exist_ok=True)
        
        while True:
            try:
                # 1. Check last backup
                last_backup_time = None
                backups = sorted(backup_dir.glob(f'db_backup_*{backup_suffix()}'), key=os.path.getmtime, reverse=True)
                
                if backups:
                    last_backup_time = datetime.fromtimestamp(os.path.getmtime(backups[0]))
                
                # 2. If no backup or backup is older than 2 days (48 hours)
                should_backup = False
                if not last_backup_time:
                    should_backup = True
                    self.stdout.write(self.style.WARNING('No backups found. Starting backup...'))
                else:
                    time_diff = datetime.now() - last_backup_time
                    if time_diff.total_seconds() > 48 * 3600:
                        should_backup = True
                        self.stdout.write(self.style.WARNING(f'Last backup was {time_diff} ago. Starting backup...'))
                    else:
                        self.stdout.write(self.style.SUCCESS(f'Last backup was {last_backup_time}. Next check in 1 hour.'))
                
                if should_backup:
                    self.stdout.write(self.style.SUCCESS('Running backup...'))
                    call_command('backup_db')
                    self.stdout.write(self.style.SUCCESS('Backup completed.'))
                
                # Sleep for 1 hour before checking again
                time.sleep(3600)
                
            except KeyboardInterrupt:
                self.stdout.write(self.style.WARNING('Stopping scheduler...'))
                break
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'Scheduler error: {str(e)}'))
                time.sleep(60) # Retry in 1 minute on error
