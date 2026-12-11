"""
One-time migration: add team support.

Adds a `team` column to users, tickets, and tasks, defaulting everything that
exists today to 'it' — so the current workspace keeps working exactly as it
does now, and the new team starts empty.

Run once:  python add_teams_migration.py
Safe to run again (checks for the column before adding it).
"""
import sqlite3

from modules.config import config

DB_PATH = config.database_path

COLUMNS = [
    ("users", "team TEXT NOT NULL DEFAULT 'it'"),
    ("tickets", "team TEXT NOT NULL DEFAULT 'it'"),
    ("tasks", "team TEXT NOT NULL DEFAULT 'it'"),
]


def has_column(conn, table, column):
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    return column in cols


def main():
    conn = sqlite3.connect(DB_PATH)
    try:
        for table, coldef in COLUMNS:
            colname = coldef.split()[0]
            if has_column(conn, table, colname):
                print(f"{table}.{colname}: already there, skipping")
                continue
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {coldef}")
            print(f"{table}.{colname}: added (existing rows default to 'it')")

        conn.commit()
        print("Done.")
    except Exception as e:
        conn.rollback()
        print(f"ERROR: {e}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
