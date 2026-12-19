"""Local .env is optional. Explicit process settings take precedence."""

import subprocess
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured


def database_config(base, values):
    engine = (values.get('DB_ENGINE', 'sqlite') or '').lower()
    if engine in ('sqlite', 'sqlite3'):
        return {'ENGINE': 'django.db.backends.sqlite3', 'NAME': base / 'db.sqlite3'}
    if engine not in ('postgresql', 'postgres'):
        raise ImproperlyConfigured('DB_ENGINE must be sqlite or postgresql')
    for key in ('DB_NAME', 'DB_USER', 'DB_PASSWORD'):
        if not values.get(key):
            raise ImproperlyConfigured(f'{key} is required for PostgreSQL')
    return {
        'ENGINE': 'django.db.backends.postgresql',
        'HOST': values.get('DB_HOST') or '127.0.0.1',
        'PORT': values.get('DB_PORT') or '5432',
        'NAME': values['DB_NAME'],
        'USER': values['DB_USER'],
        'PASSWORD': values['DB_PASSWORD'],
        'OPTIONS': {'connect_timeout': 5},
        'CONN_MAX_AGE': 60,
        'CONN_HEALTH_CHECKS': True,
    }


def ensure_local_postgres(settings):
    """Opt-in for local runserver deployments without a PostgreSQL service."""
    db = settings.DATABASES['default']
    if not settings.PG_LOCAL_DATA_DIR or not db['ENGINE'].endswith('postgresql'):
        return
    if db['HOST'] not in ('127.0.0.1', 'localhost', '::1'):
        raise ImproperlyConfigured('PG_LOCAL_DATA_DIR requires a local DB_HOST')
    data = Path(settings.PG_LOCAL_DATA_DIR).resolve(strict=True)
    def tool(name):
        return str(Path(settings.PG_BIN_DIR) / name) if settings.PG_BIN_DIR else name

    status = subprocess.run([tool('pg_isready'), '-q', '-h', db['HOST'], '-p', str(db['PORT']),
                             '-U', db['USER'], '-d', db['NAME']])
    if status.returncode == 2:
        subprocess.run([tool('pg_ctl'), '-D', str(data), '-l', str(data.parent / 'postgres.log'),
                        '-w', 'start'], check=True)
    elif status.returncode != 1:  # A starting server must not be launched twice.
        status.check_returncode()
