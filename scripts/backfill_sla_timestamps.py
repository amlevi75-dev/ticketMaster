"""
Backfill SLA timestamps for tickets created before they were being recorded.

Since the React migration, update_ticket() wrote status changes but not
ack_at / resolved_at / closed_at / first_response_at — so every SLA figure and
every "average acknowledge / average close" on the dashboard reads zero for
those tickets.

This reconstructs them from evidence already in the database:

  ack_at             first activity row showing an assignment, else the first
                     comment by someone other than the reporter
  first_response_at  first non-internal comment by someone other than the
                     reporter
  resolved_at        activity row for the move to resolved, else updated_at
  closed_at          activity row for the move to closed, else updated_at

Reconstructed values are approximations, not measurements: an activity row is
only as accurate as when it was logged, and the updated_at fallback is the
last edit of any kind, not the moment of closing. Tickets closed before the
activity log carried enough detail will land on that fallback and slightly
flatter your close times. Numbers from here forward are recorded properly and
need no reconstruction.

Usage:
    python backfill_sla_timestamps.py --dry-run     # show what it would do
    python backfill_sla_timestamps.py               # apply

Safe to re-run: only ever fills columns that are still NULL.
"""
import argparse
import sqlite3
import sys

from modules.config import config


def connect():
    conn = sqlite3.connect(config.database_path)
    conn.row_factory = sqlite3.Row
    return conn


def backfill(conn, dry_run):
    tickets = conn.execute("""
        SELECT id, ticket_number, status, reporter_id, assigned_to_id,
               created_at, updated_at,
               ack_at, first_response_at, resolved_at, closed_at
        FROM tickets
        ORDER BY id
    """).fetchall()

    filled = {"ack_at": 0, "first_response_at": 0, "resolved_at": 0, "closed_at": 0}
    touched = 0

    for t in tickets:
        updates = {}

        # ── ack_at: first assignment, else first reply from someone else ──
        if not t["ack_at"]:
            row = conn.execute("""
                SELECT created_at FROM activity_log
                WHERE item_type = 'ticket' AND item_id = ?
                  AND (action LIKE '%assign%' OR detail LIKE '%Assignee:%')
                ORDER BY created_at LIMIT 1
            """, (t["id"],)).fetchone()

            if not row:
                row = conn.execute("""
                    SELECT created_at FROM comments
                    WHERE item_type = 'ticket' AND item_id = ? AND user_id != ?
                    ORDER BY created_at LIMIT 1
                """, (t["id"], t["reporter_id"])).fetchone()

            # Only if it's actually assigned — an unassigned ticket was never
            # acknowledged, and inventing a time would overstate the numbers.
            if row and t["assigned_to_id"]:
                updates["ack_at"] = row["created_at"]

        # ── first_response_at: first public comment from a non-reporter ──
        if not t["first_response_at"]:
            row = conn.execute("""
                SELECT created_at FROM comments
                WHERE item_type = 'ticket' AND item_id = ?
                  AND user_id != ?
                  AND (is_internal IS NULL OR is_internal = 0)
                ORDER BY created_at LIMIT 1
            """, (t["id"], t["reporter_id"])).fetchone()
            if row:
                updates["first_response_at"] = row["created_at"]

        # ── resolved_at / closed_at from the activity trail ──
        for state, column in (("resolved", "resolved_at"), ("closed", "closed_at")):
            if t[column] or t["status"] != state:
                continue
            row = conn.execute("""
                SELECT created_at FROM activity_log
                WHERE item_type = 'ticket' AND item_id = ?
                  AND (action LIKE ? OR detail LIKE ?)
                ORDER BY created_at DESC LIMIT 1
            """, (t["id"], f"%{state}%", f"%→ {state}%")).fetchone()
            updates[column] = row["created_at"] if row else t["updated_at"]

        if not updates:
            continue

        touched += 1
        for col in updates:
            filled[col] += 1

        if dry_run:
            fields = ", ".join(f"{k}={v}" for k, v in updates.items())
            print(f"  {t['ticket_number']}: {fields}")
        else:
            sets = ", ".join(f"{k}=?" for k in updates)
            conn.execute(
                f"UPDATE tickets SET {sets} WHERE id=?",
                (*updates.values(), t["id"]),
            )

    if not dry_run:
        conn.commit()

    print()
    print(f"Tickets examined : {len(tickets)}")
    print(f"Tickets updated  : {touched}")
    for col, n in filled.items():
        print(f"  {col:<18}: {n}")
    if dry_run:
        print("\nDry run — nothing written. Re-run without --dry-run to apply.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="show what would change without writing")
    args = ap.parse_args()

    conn = connect()
    try:
        backfill(conn, args.dry_run)
    except sqlite3.Error as e:
        conn.rollback()
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
