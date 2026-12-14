"""Shared by the original data migrations; do not open a connection outside the migration alias."""
from psycopg import sql


def refresh_collation(apps, schema_editor):
    connection = schema_editor.connection
    # Database collation versions and the corresponding function appeared in PostgreSQL 15.
    if connection.vendor != 'postgresql' or connection.pg_version < 150000:
        return
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT datname, datcollversion IS DISTINCT FROM pg_database_collation_actual_version(oid)
            FROM pg_database
            WHERE datname = current_database()
            """
        )
        row = cursor.fetchone()
        if not row or not row[1]:
            return
        # REINDEX DATABASE must run outside a transaction, and only on the connected database.
        if not connection.get_autocommit():
            raise RuntimeError('Database collation repair requires an autocommit migration connection.')
        db_name = sql.Identifier(row[0])
        cursor.execute(sql.SQL("REINDEX DATABASE {}").format(db_name))
        cursor.execute(sql.SQL("ALTER DATABASE {} REFRESH COLLATION VERSION").format(db_name))
