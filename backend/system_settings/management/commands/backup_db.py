import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


def backup_suffix():
    return '.dump' if settings.DATABASES['default']['ENGINE'].endswith('postgresql') else '.sqlite3'


class Command(BaseCommand):
    help = 'Create a consistent SQLite or PostgreSQL backup, retaining 30 per format.'

    def handle(self, *args, **options):
        db = settings.DATABASES['default']
        folder = settings.BASE_DIR / 'backups'
        folder.mkdir(mode=0o700, exist_ok=True)
        suffix = backup_suffix()
        path = folder / (timezone.now().strftime('db_backup_%Y%m%d_%H%M%S_%f') + suffix)
        temp = path.with_suffix('.partial')
        try:
            if suffix == '.dump':
                exe = str(Path(settings.PG_BIN_DIR) / ('pg_dump.exe' if os.name == 'nt' else 'pg_dump')) if settings.PG_BIN_DIR else 'pg_dump'
                subprocess.run(
                    [exe, '--format=custom', '--no-password', '--host', db['HOST'], '--port', str(db['PORT']),
                     '--username', db['USER'], '--dbname', db['NAME'], '--file', str(temp)],
                    env={**os.environ, 'PGPASSWORD': db['PASSWORD']}, check=True,
                )
            else:
                uri = Path(db['NAME']).resolve().as_uri() + '?mode=ro'
                with closing(sqlite3.connect(uri, uri=True)) as source, closing(sqlite3.connect(temp)) as dest:
                    source.backup(dest)
            temp.replace(path)
        except (OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
            raise CommandError(f'Backup failed: {exc}') from exc
        finally:
            temp.unlink(missing_ok=True)
        backups = sorted(folder.glob(f'db_backup_*{suffix}'), key=os.path.getmtime, reverse=True)
        for old in backups[30:]:
            old.unlink(missing_ok=True)
        self.stdout.write(f'Backup created: {path}')
