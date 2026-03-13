from django.core.management.base import BaseCommand
from django.conf import settings
from django.utils import timezone
import os
import shutil
from pathlib import Path

class Command(BaseCommand):
    help = 'Backs up the SQLite database'

    def handle(self, *args, **options):
        # 1. Get database path
        db_path = settings.DATABASES['default']['NAME']
        
        # Ensure it's a Path object
        if not isinstance(db_path, Path):
            db_path = Path(db_path)
            
        if not db_path.exists():
            self.stdout.write(self.style.ERROR(f'Database file not found at {db_path}'))
            return

        # 2. Define backup directory
        backup_dir = settings.BASE_DIR / 'backups'
        backup_dir.mkdir(exist_ok=True)
        
        # 3. Create backup filename
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        backup_filename = f'db_backup_{timestamp}.sqlite3'
        backup_path = backup_dir / backup_filename
        
        try:
            # 4. Copy file
            shutil.copy2(db_path, backup_path)
            self.stdout.write(self.style.SUCCESS(f'Successfully backed up database to {backup_path}'))
            
            # 5. Cleanup old backups (Keep last 30 backups)
            backups = sorted(backup_dir.glob('db_backup_*.sqlite3'), key=os.path.getmtime, reverse=True)
            if len(backups) > 30:
                for old_backup in backups[30:]:
                    os.remove(old_backup)
                    self.stdout.write(self.style.WARNING(f'Removed old backup: {old_backup.name}'))
                    
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Backup failed: {str(e)}'))
