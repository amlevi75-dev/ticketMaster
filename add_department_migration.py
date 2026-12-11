"""
One-time migration: add the department column to tickets.

Department is stored as a real column rather than inside category_data so it
can be filtered, grouped, and reported on later — the same reason team is a
column. Existing tickets get NULL, which displays as "—".

Run once:  python add_department_migration.py
Safe to run again (checks for the column first).
"""
import sqlite3

from modules.config import config


def main():
    conn = sqlite3.connect(config.database_path)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(tickets)")]
        if "department" in cols:
            print("tickets.department: already there, nothing to do")
            return

        conn.execute("ALTER TABLE tickets ADD COLUMN department TEXT")
        conn.commit()
        print("tickets.department: added (existing rows are NULL)")
    except Exception as e:
        conn.rollback()
        print(f"ERROR: {e}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
