"""
Realign task teams with their linked ticket.

A task's team is a copy of its ticket's team, taken when the task is created.
Two things left copies stale:

  * the teams migration defaulted every existing task to 'it', including
    tasks belonging to tickets that were later moved to another team;
  * moving a ticket between teams updated the ticket but not its tasks
    (fixed now — this script cleans up what that left behind).

The symptom is analysis and task lists showing another team's tasks, or
missing their own.

Standalone tasks (no linked ticket) are left alone: they follow their
creator's team and have no ticket to be compared against.

Usage:
    python realign_task_teams.py --dry-run     # show the mismatches
    python realign_task_teams.py               # fix them

Safe to re-run.
"""
import argparse
import sqlite3
import sys

from modules.config import config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="list mismatches without changing anything")
    args = ap.parse_args()

    conn = sqlite3.connect(config.database_path)
    conn.row_factory = sqlite3.Row

    try:
        mismatched = conn.execute("""
            SELECT tk.id, tk.task_number, tk.title,
                   tk.team AS task_team,
                   t.team  AS ticket_team,
                   t.ticket_number
            FROM tasks tk
            JOIN tickets t ON tk.related_ticket_id = t.id
            WHERE COALESCE(tk.team, 'it') != COALESCE(t.team, 'it')
            ORDER BY tk.id
        """).fetchall()

        if not mismatched:
            print("No mismatches — every linked task already matches its ticket.")
            return

        print(f"{len(mismatched)} task(s) on a different team than their ticket:\n")
        for r in mismatched:
            print(f"  {r['task_number'] or f'#{r['id']}'}  "
                  f"{(r['title'] or '')[:40]:<40}  "
                  f"{r['task_team']} → {r['ticket_team']}  "
                  f"(ticket {r['ticket_number']})")

        if args.dry_run:
            print("\nDry run — nothing written. Re-run without --dry-run to apply.")
            return

        conn.execute("""
            UPDATE tasks
            SET team = (
                SELECT COALESCE(t.team, 'it') FROM tickets t
                WHERE t.id = tasks.related_ticket_id
            )
            WHERE related_ticket_id IS NOT NULL
              AND COALESCE(team, 'it') != (
                  SELECT COALESCE(t.team, 'it') FROM tickets t
                  WHERE t.id = tasks.related_ticket_id
              )
        """)
        conn.commit()
        print(f"\nRealigned {len(mismatched)} task(s).")

    except sqlite3.Error as e:
        conn.rollback()
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
