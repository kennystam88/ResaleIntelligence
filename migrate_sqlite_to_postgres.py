"""One-time copy of a local SQLite database into an empty Neon PostgreSQL database.

Set DATABASE_URL to the Neon connection string before running:
    python migrate_sqlite_to_postgres.py
The target database must already have its schema initialised by the app, or the
script will initialise it first. The target must be empty to avoid mixed data.
"""
import os
import sqlite3
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from database import DATABASE_PATH, _initialise_postgres, _initialise_sqlite


TABLES = [
    "products",
    "listings",
    "price_benchmarks",
    "completed_sales",
    "profit_calculations",
    "analysis_results",
    "ebay_notifications",
]


def migrate(source_path=None, database_url=None):
    source = Path(source_path or DATABASE_PATH).expanduser()
    target_url = database_url or os.getenv("DATABASE_URL", "").strip()
    if not target_url:
        raise RuntimeError("Set DATABASE_URL to your Neon PostgreSQL connection string.")
    if not source.is_file():
        raise FileNotFoundError(f"SQLite database not found: {source}")

    sqlite_connection = sqlite3.connect(source)
    sqlite_connection.row_factory = sqlite3.Row
    postgres = psycopg.connect(target_url, row_factory=dict_row, prepare_threshold=None)

    try:
        _initialise_sqlite(sqlite_connection)
        sqlite_connection.commit()
        _initialise_postgres(postgres)
        existing = {}
        for table in TABLES:
            existing[table] = postgres.execute(
                sql.SQL("SELECT COUNT(*) AS count FROM {}").format(sql.Identifier(table))
            ).fetchone()["count"]
        if any(existing.values()):
            raise RuntimeError(
                "Migration stopped: target database is not empty. "
                "Use a new empty Neon database/branch; this script will not merge or overwrite data."
            )

        totals = {}
        for table in TABLES:
            rows = sqlite_connection.execute(
                f"SELECT * FROM {table} ORDER BY id"
            ).fetchall()
            if not rows:
                totals[table] = 0
                continue

            columns = rows[0].keys()
            insert = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(table),
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(sql.Placeholder() for _ in columns),
            )
            with postgres.cursor() as cursor:
                cursor.executemany(
                    insert,
                    [tuple(row[column] for column in columns) for row in rows],
                )
            totals[table] = len(rows)

        for table in TABLES:
            postgres.execute(
                sql.SQL(
                    "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                    "GREATEST(COALESCE(MAX(id), 1), 1), COUNT(*) > 0) FROM {}"
                ).format(sql.Identifier(table)),
                (table,),
            )

        postgres.commit()
        return totals
    except Exception:
        postgres.rollback()
        raise
    finally:
        sqlite_connection.close()
        postgres.close()


if __name__ == "__main__":
    copied = migrate()
    print("SQLite to PostgreSQL migration completed:")
    for table, count in copied.items():
        print(f"  {table}: {count} rows")
