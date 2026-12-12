import argparse
import os
import sqlite3
from pathlib import Path

import psycopg


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SQLITE_PATH = PROJECT_ROOT / "parktown.db"
TABLE_ORDER = (
    "agents",
    "clients",
    "client_wishlists",
    "project_sheets",
    "plot_inventory",
)


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


def read_sqlite_rows():
    if not SQLITE_PATH.exists():
        raise FileNotFoundError(f"SQLite database not found: {SQLITE_PATH}")

    connection = sqlite3.connect(SQLITE_PATH)
    connection.row_factory = sqlite3.Row
    rows = {}
    try:
        for table in TABLE_ORDER:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            rows[table] = [dict(row) for row in connection.execute(
                f'SELECT * FROM "{table}"'
            ).fetchall()] if exists else []
    finally:
        connection.close()
    return rows


def table_columns(connection, table):
    return {row[0] for row in connection.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s",
        (table,),
    ).fetchall()}


def insert_rows(connection, table, rows):
    if not rows:
        return

    columns = list(rows[0].keys())
    remote_columns = table_columns(connection, table)
    columns = [column for column in columns if column in remote_columns]
    if not columns:
        raise RuntimeError(f"No matching columns found for {table}")

    quoted = ", ".join(f'"{column}"' for column in columns)
    placeholders = ", ".join("%s" for _ in columns)
    column_names = ", ".join(f'"{column}"' for column in columns)

    sql = f"INSERT INTO {table} ({quoted}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
    connection.executemany(sql, [tuple(row[column] for column in columns) for row in rows])


def remote_counts(connection):
    counts = {}
    for table in TABLE_ORDER:
        counts[table] = connection.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
    return counts


def clear_local_database():
    for suffix in ("", "-shm", "-wal"):
        path = Path(str(SQLITE_PATH) + suffix)
        if path.exists():
            path.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Transfer data to Supabase")
    parser.add_argument("--clear-local", action="store_true", help="Delete SQLite db files after verified transfer")
    args = parser.parse_args()

    local = read_sqlite_rows()
    print("Local row counts:")
    for table, rows in local.items():
        print(f"  {table}: {len(rows)}")

    if not args.apply:
        print("Dry run only. Re-run with --apply after setting DATABASE_URL.")
        return

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL to the Supabase PostgreSQL connection string")

    with psycopg.connect(normalize_database_url(database_url)) as connection:
        print("Remote row counts before:")
        print("  " + str(remote_counts(connection)))

        if args.apply:
            with connection.transaction():
                for table in reversed(TABLE_ORDER):
                    connection.execute(f'DELETE FROM "{table}"')
                for table in TABLE_ORDER:
                    insert_rows(connection, table, local[table])

            counts = remote_counts(connection)
            print("Remote row counts after:")
            print("  " + str(counts))

            for table, rows in local.items():
                if counts[table] < len(rows):
                    raise RuntimeError(
                        f"Transfer verification failed for {table}: expected at least {len(rows)}, found {counts[table]}"
                    )

            if args.clear_local:
                clear_local_database()
                print("Local SQLite database files cleared.")


if __name__ == "__main__":
    main()
