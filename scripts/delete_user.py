"""
Delete or deactivate a user.

A user is referenced from up to eleven places: tickets (reporter, assignee,
sub-assignee), tasks (creator, assignee), comments, attachments, collaborator
entries (as collaborator and as the one who added someone), requests
(reporter, assignee, asset confirmer), the activity log, the audit log, and
SLA config edits. Two of those — tickets.reporter_id and
tasks.created_by/assigned_to — are NOT NULL: a plain DELETE FROM users either
leaves those rows pointing at nothing (if SQLite isn't enforcing foreign
keys, which is the default) or fails outright (if it is).

There's a second, easy-to-miss consequence: the "by requester" breakdowns in
Analysis use an INNER JOIN against users. A hard-deleted reporter's tickets
don't just lose their reporter's name — they silently disappear from those
reports entirely, while remaining fully visible everywhere else. This is
why the default here is deactivation, not deletion.

Usage:
    python delete_user.py <username>                 # show what references exist
    python delete_user.py <username> --deactivate     # safe, reversible, default recommendation
    python delete_user.py <username> --hard           # delete only if zero references anywhere
    python delete_user.py <username> --hard --force   # delete anyway, orphaning any references
    python delete_user.py <username> --reactivate      # undo a deactivation

--hard without --force refuses if anything references the user and tells you
what. --force additionally requires typing the username back as confirmation
— this is the one irreversible path in the script.
"""
import argparse
import sqlite3
import sys

from modules.config import config

# (label, table, column) for every place a user id can appear.
REFERENCES = [
    ("Tickets reported",       "tickets",             "reporter_id"),
    ("Tickets assigned",       "tickets",             "assigned_to_id"),
    ("Tickets sub-assigned",   "tickets",              "sub_assigned_to_id"),
    ("Tasks created",          "tasks",               "created_by"),
    ("Tasks assigned",         "tasks",               "assigned_to"),
    ("Comments written",       "comments",            "user_id"),
    ("Attachments uploaded",   "attachments",         "uploaded_by"),
    ("Ticket collaborations",  "ticket_collaborators", "user_id"),
    ("Collaborators added by", "ticket_collaborators", "added_by"),
    ("Requests reported",      "requests",            "reporter_id"),
    ("Requests assigned",      "requests",            "assigned_to_id"),
    ("Asset confirmations",    "requests",            "asset_confirmed_by"),
    ("Activity log entries",   "activity_log",        "user_id"),
    ("Audit log entries",      "system_audit_log",    "user_id"),
    ("SLA edits",              "sla_config",          "updated_by"),
]


def connect():
    conn = sqlite3.connect(config.database_path)
    conn.row_factory = sqlite3.Row
    return conn


def table_exists(conn, name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def reference_counts(conn, user_id):
    """{label: count} for every place this user id shows up. Tables that
    don't exist in this database's schema version are skipped rather than
    raising — not every install has every table."""
    counts = {}
    for label, table, column in REFERENCES:
        if not table_exists(conn, table):
            continue
        n = conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE {column}=?", (user_id,)
        ).fetchone()[0]
        if n:
            counts[label] = n
    return counts


def print_report(user, counts):
    print(f"User: {user['username']}  ({user['display_name']})"
          f"  [id={user['id']}, active={'yes' if user['is_active'] else 'no'}]")
    if not counts:
        print("No references anywhere — safe to hard-delete.")
        return
    print("Referenced from:")
    for label, n in counts.items():
        print(f"  {label:<26} {n}")
    print()
    print("Hard-deleting now would leave these rows pointing at a user that")
    print("no longer exists. Ticket/task reporter and creator columns are")
    print("NOT NULL, so this is either silently corrupted data or a failed")
    print("delete, depending on whether this database enforces foreign keys.")
    print("It would also drop this person's tickets out of the 'by requester'")
    print("breakdowns in Analysis, even though the tickets themselves remain.")


def deactivate(conn, user_id):
    conn.execute("UPDATE users SET is_active=0 WHERE id=?", (user_id,))
    conn.commit()


def reactivate(conn, user_id):
    conn.execute("UPDATE users SET is_active=1 WHERE id=?", (user_id,))
    conn.commit()


def hard_delete(conn, user_id):
    """Remove the user row and their password hash. Does not touch any
    referencing rows — those are left as-is (orphaned or blocked by a
    constraint, per the module docstring)."""
    if table_exists(conn, "user_passwords"):
        conn.execute("DELETE FROM user_passwords WHERE user_id=?", (user_id,))
    if table_exists(conn, "ticket_collaborators"):
        conn.execute(
            "DELETE FROM ticket_collaborators WHERE user_id=? OR added_by=?",
            (user_id, user_id),
        )
    conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("username")
    ap.add_argument("--deactivate", action="store_true",
                     help="set is_active=0 (safe, reversible, recommended)")
    ap.add_argument("--reactivate", action="store_true",
                     help="undo a deactivation")
    ap.add_argument("--hard", action="store_true",
                     help="delete the row; refuses if anything references this user")
    ap.add_argument("--force", action="store_true",
                     help="with --hard, delete even if referenced (orphans those rows)")
    args = ap.parse_args()

    conn = connect()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE username=?", (args.username,)
        ).fetchone()
        if not user:
            print(f"No user found with username '{args.username}'.")
            sys.exit(1)

        counts = reference_counts(conn, user["id"])

        if args.reactivate:
            reactivate(conn, user["id"])
            print(f"'{user['username']}' reactivated.")
            return

        if args.deactivate:
            deactivate(conn, user["id"])
            print(f"'{user['username']}' deactivated — cannot log in, no longer "
                  f"assignable or mentionable. Their history is untouched.")
            print()
            print("If this is an AD or SSO account: signing in again will flip")
            print("is_active back to 1 automatically, since AD/SSO sync always")
            print("re-activates on login. Deactivation only sticks for a local")
            print("account, or an AD account that's also blocked from signing in.")
            return

        if args.hard:
            if counts and not args.force:
                print_report(user, counts)
                print()
                print("Refusing to hard-delete a referenced user without --force.")
                print(f"Recommended instead: python delete_user.py {args.username} --deactivate")
                sys.exit(1)

            if counts and args.force:
                print_report(user, counts)
                print()
                confirm = input(
                    f"Type the username '{user['username']}' to confirm "
                    f"PERMANENT deletion with orphaned references: "
                )
                if confirm != user["username"]:
                    print("Confirmation did not match — nothing was deleted.")
                    sys.exit(1)

            try:
                hard_delete(conn, user["id"])
            except sqlite3.IntegrityError as e:
                print(f"Delete blocked by a foreign-key constraint: {e}")
                print("This database is enforcing foreign keys, so the referenced")
                print("rows above have to be reassigned or removed first — or use")
                print("--deactivate instead.")
                sys.exit(1)

            print(f"'{user['username']}' permanently deleted.")
            return

        # No action flag: just report.
        print_report(user, counts)
        print()
        print("No action taken. Add --deactivate, --hard, or --hard --force.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
