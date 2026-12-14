"""Exercise migration routing without a database, including the PostgreSQL version gate."""
from importlib import import_module
from unittest import TestCase
from unittest.mock import MagicMock

from psycopg import sql


class CollationMigrationTests(TestCase):
    def setUp(self):
        names = ('0002_refresh_collation_reindex', '0006_refresh_collation_after_postgres_upgrade')
        self.migrations = [import_module(f'system_manage.migrations.{name}').Migration for name in names]
        self.editor = MagicMock()
        self.connection = self.editor.connection
        self.connection.vendor = 'postgresql'
        self.connection.pg_version = 150000
        self.connection.get_autocommit.return_value = True
        self.cursor = self.connection.cursor.return_value.__enter__.return_value

    def test_no_other_connection_and_non_atomic(self):
        for migration in self.migrations:
            with self.subTest(migration=migration.__module__):
                self.assertFalse(migration.atomic)
                self.cursor.reset_mock()
                self.cursor.fetchone.return_value = ('isolated_test', True)
                migration.operations[0].code(None, self.editor)
                statements = [call.args[0] for call in self.cursor.execute.call_args_list]
                self.assertIn('current_database()', statements[0])
                name = sql.Identifier('isolated_test')
                self.assertEqual(statements[1:], [
                    sql.SQL('REINDEX DATABASE {}').format(name),
                    sql.SQL('ALTER DATABASE {} REFRESH COLLATION VERSION').format(name),
                ])

    def test_no_maintenance_when_unchanged_or_unknown(self):
        for row in (('isolated_test', False), None):
            self.cursor.reset_mock()
            self.cursor.fetchone.return_value = row
            self.migrations[0].operations[0].code(None, self.editor)
            self.cursor.execute.assert_called_once()

    def test_unsupported_databases_are_skipped(self):
        for vendor, version in (('sqlite', None), ('postgresql', 140011)):
            self.connection.vendor = vendor
            self.connection.pg_version = version
            self.migrations[1].operations[0].code(None, self.editor)
        self.connection.cursor.assert_not_called()

    def test_refuse_reindex_in_transaction(self):
        self.connection.get_autocommit.return_value = False
        self.cursor.fetchone.return_value = ('isolated_test', True)
        with self.assertRaises(RuntimeError):
            self.migrations[1].operations[0].code(None, self.editor)
        self.cursor.execute.assert_called_once()

    def test_reindex_failure_never_marks_collation_current(self):
        self.cursor.fetchone.return_value = ('isolated_test', True)
        self.cursor.execute.side_effect = [None, RuntimeError('failed')]
        with self.assertRaises(RuntimeError):
            self.migrations[1].operations[0].code(None, self.editor)
        self.assertEqual(self.cursor.execute.call_count, 2)
