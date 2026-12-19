"""Copy an offline, up-to-date SQLite database to an empty PostgreSQL database."""
import sqlite3
from contextlib import closing
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    help = 'Import a stopped SQLite installation into an empty PostgreSQL database.'

    def add_arguments(self, parser):
        parser.add_argument('source', type=Path)

    def handle(self, source, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('Set DB_ENGINE=postgresql and choose a new empty database.')
        uri = source.resolve(strict=True).as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as src, transaction.atomic():
            src.execute('BEGIN')
            if src.execute('PRAGMA quick_check').fetchone() != ('ok',) or src.execute('PRAGMA foreign_key_check').fetchone():
                raise CommandError('SQLite integrity check failed.')
            if connection.introspection.table_names():
                raise CommandError('Target database is not empty. No changes made.')
            if src.execute("SELECT 1 FROM system_settings_automationtask WHERE status IN ('queued','running','cancelling')").fetchone():
                raise CommandError('Stop or finish active tasks before import.')
            call_command('migrate', interactive=False, verbosity=0)
            with connection.cursor() as cur:
                cur.execute('SELECT app, name FROM django_migrations')
                if set(cur.fetchall()) != set(src.execute('SELECT app, name FROM django_migrations')):
                    raise CommandError('Migration histories differ. Update the source database first.')
                tables = set(connection.introspection.table_names())
                source_tables = {name for name, in src.execute("SELECT name FROM sqlite_master WHERE type='table'")
                                 if not name.startswith('sqlite_')}
                if tables != source_tables:
                    raise CommandError(f'Table mismatch: {tables ^ source_tables}')
                tables.remove('django_migrations')
                quote = connection.ops.quote_name
                # Only the seed data in this newly created schema can exist here.
                cur.execute('SET CONSTRAINTS ALL IMMEDIATE')
                cur.execute('TRUNCATE ' + ', '.join(map(quote, sorted(tables))))
                cur.execute('SET CONSTRAINTS ALL DEFERRED')
                total = sum(self.copy_table(src, cur, table) for table in sorted(tables))
                cur.execute('SET CONSTRAINTS ALL IMMEDIATE')
        self.stdout.write(f'Verified {len(tables)} tables, {total} rows. Import committed.')

    def copy_table(self, src, cur, table):
        quote = connection.ops.quote_name
        name = quote(table)
        cur.execute("""SELECT column_name, data_type, pg_get_serial_sequence(%s, column_name)
                       FROM information_schema.columns
                       WHERE table_schema = current_schema() AND table_name = %s
                       ORDER BY ordinal_position""", [name, table])
        columns = cur.fetchall()
        if {col for col, *_ in columns} != {r[1] for r in src.execute(f'PRAGMA table_info({name})')}:
            raise CommandError(f'Column mismatch in {table}')
        fields = ', '.join(quote(col) for col, *_ in columns)
        count = 0
        # Stream plain SQLite values without calling model save(), hooks or encryption.
        with cur.cursor.copy(f'COPY {name} ({fields}) FROM STDIN') as stream:
            for row in src.execute(f'SELECT {fields} FROM {name}'):
                stream.write_row(row)
                count += 1
        cur.execute(f'SELECT COUNT(*) FROM {name}')
        if cur.fetchone()[0] != count:
            raise CommandError(f'Row count mismatch in {table}')
        for col, _, sequence in columns:
            if sequence:
                cur.execute(f'SELECT MAX({quote(col)}) FROM {name}')
                maximum = cur.fetchone()[0] or 0
                old = src.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (table,)).fetchone()
                last = max(maximum, old[0] if old else 0)
                if last:
                    cur.execute('SELECT setval(%s, %s, true)', [sequence, last])
        return count
