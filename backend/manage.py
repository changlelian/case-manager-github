#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    if sys.argv[1:2] == ['test']:
        # Isolate test IDs and transactional fixtures from any live Redis instance.
        os.environ['AUTOMATION_REDIS_URL'] = ''
    if sys.argv[1:2] == ['runserver'] and os.environ.get('RUN_MAIN') != 'true':
        from django.conf import settings
        from config.database import ensure_local_postgres
        ensure_local_postgres(settings)
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
