"""
database.py — Postgres version.

Schema comes from migrate_to_postgres.py, run once against your existing
SQLite data, NOT from this file — there is no CREATE TABLE IF NOT EXISTS
here. That's a deliberate difference from the SQLite version: introspecting
the real SQLite schema and generating matching Postgres DDL from it (what
the migration script does) is safer than a second, hand-maintained copy of
the schema that could drift from the first.

get_db() comes from modules.pg_db — a drop-in-compatible shim so every
class below keeps the exact same `with get_db() as c: c.execute(...)`
calling convention the SQLite version used. _rows()/_one() need no changes
at all: they wrap results in dict(row), which is a harmless no-op on the
dict-like rows pg_db's RealDictCursor already returns.

Every class below was converted and tested independently before being
assembled here — see postgres-migration-in-progress/ for that history,
including six real, confirmed bugs this conversion surfaced:
  1. Placeholder syntax (? -> %s) — mechanical, but ~117 sites.
  2. cursor.lastrowid doesn't exist in Postgres — RETURNING id instead.
  3. julianday() has no Postgres equivalent — EXTRACT(EPOCH FROM ...).
  4. Positional row indexing (.fetchone()[0]) — SQLite's Row supports it,
     Postgres's RealDictCursor does not. Found nine times across
     TicketDB and TaskDB alone.
  5. ROUND(double precision, int) doesn't exist in Postgres — needs an
     explicit ::numeric cast; SQLite's ROUND doesn't care about type.
  6. INSERT OR IGNORE -> ON CONFLICT needs the ACTUAL unique constraint
     verified against the real schema, not assumed — ticket_collaborators'
     constraint turned out to be separate from its own primary key.
"""
import json
from datetime import datetime

from psycopg2.errors import UndefinedTable

from modules.config import config
from modules.pg_db import get_db


def _one(conn, sql, params=()):
    """Execute query and return one result as dict"""
    cursor = conn.execute(sql, params)
    row = cursor.fetchone()
    return dict(row) if row else None


def _rows(conn, sql, params=()):
    """Execute query and return all results as list of dicts"""
    cursor = conn.execute(sql, params)
    return [dict(row) for row in cursor.fetchall()]


TICKET_PREFIX = lambda: __import__("os").environ.get("TICKET_PREFIX", "TKT")


def init_database():
    """
    Schema is created by migrate_to_postgres.py, once, before this app ever
    runs in Postgres mode — not here. This just confirms the connection
    actually works at startup, so a misconfigured postgres: block in
    config.yaml fails loudly and immediately, not on the first request.
    """
    with get_db() as conn:
        conn.execute("SELECT 1")
    print(f"{config.app_name} version {config.version} connected to Postgres.")




# ─── UserDB ────────────────────────────────────────────
class UserDB:
    @staticmethod
    def get(uid):
        with get_db() as c: return _one(c,"SELECT * FROM users WHERE id=%s",(uid,))
    @staticmethod
    def by_username(uname):
        # Case-insensitive lookup. sAMAccountName is case-insensitive in AD, so
        # "u1234" and "U1234" are the same account; matching on lower() means a
        # login succeeds whatever case the row was stored in, and new rows are
        # written lowercase by upsert() below. Run the normalize migration to
        # collapse any pre-existing case-duplicate rows.
        uname = (uname or "").strip().lower()
        with get_db() as c: return _one(c,"SELECT * FROM users WHERE lower(username)=%s",(uname,))
    @staticmethod
    def all_users():
        with get_db() as c: return _rows(c,"SELECT * FROM users WHERE is_active=1 ORDER BY display_name")
    @staticmethod
    def assignable():
        """V4 rule: only it_staff and system_admin can be assigned"""
        with get_db() as c:
            return _rows(c,"SELECT * FROM users WHERE role IN ('it_staff','system_admin') AND is_active=1 ORDER BY display_name")
    @staticmethod
    def upsert(username, email, display_name, role):
        username = (username or "").strip().lower()
        with get_db() as c:
            # ON CONFLICT ... DO UPDATE SET col=excluded.col is valid Postgres
            # syntax as-is — no change needed there, only the placeholders
            # and datetime('now') -> NOW().
            c.execute("""INSERT INTO users(username,email,display_name,role,last_sync)
                VALUES(%s,%s,%s,%s,NOW())
                ON CONFLICT(username) DO UPDATE SET
                  email=excluded.email, display_name=excluded.display_name,
                  role=excluded.role, last_sync=excluded.last_sync""",
                (username,email,display_name,role))
            c.commit()
    @staticmethod
    def set_role(uid, role):
        with get_db() as c:
            c.execute("UPDATE users SET role=%s WHERE id=%s",(role,uid)); c.commit()
    @staticmethod
    def count_active_privileged():
        """Active it_staff + system_admin users — the licensed seat pool."""
        with get_db() as c:
            r = c.execute(
                "SELECT COUNT(*) n FROM users "
                "WHERE role IN ('it_staff','system_admin') AND is_active = 1"
            ).fetchone()
        return (r or {}).get("n", 0) or 0
    @staticmethod
    def set_password(uid, pw_hash):
        with get_db() as c:
            c.execute("INSERT INTO user_passwords(user_id,pw_hash) VALUES(%s,%s) ON CONFLICT(user_id) DO UPDATE SET pw_hash=excluded.pw_hash",(uid,pw_hash)); c.commit()
    @staticmethod
    def get_password_hash(uid):
        with get_db() as c:
            r = c.execute("SELECT pw_hash FROM user_passwords WHERE user_id=%s",(uid,)).fetchone()
            return r["pw_hash"] if r else None
    @staticmethod
    def ids_with_local_password():
        """User ids that have a local fallback password set — i.e. break-glass
        / local accounts that may legitimately not exist in AD."""
        with get_db() as c:
            return {row["user_id"] for row in _rows(c, "SELECT user_id FROM user_passwords")}


    @staticmethod
    def get_user(uid):
        """Alias for get() - backward compatibility"""
        return UserDB.get(uid)
    
    @staticmethod
    def get_user_by_username(uname):
        """Alias for by_username() - backward compatibility"""
        return UserDB.by_username(uname)
    
    @staticmethod
    def get_assignable_users():
        """Alias for assignable() - backward compatibility"""
        return UserDB.assignable()
    
    @staticmethod
    def get_all_users(active_only=True):
        """Alias for all_users() - backward compatibility"""
        if active_only:
            return UserDB.all_users()
        with get_db() as c:
            return _rows(c,"SELECT * FROM users ORDER BY display_name")
    
    @staticmethod
    def upsert_user(username, email, display_name, is_admin, role):
        """Alias for upsert() - backward compatibility (ignores is_admin param)"""
        return UserDB.upsert(username, email, display_name, role)
    
    @staticmethod
    def update_role(uid, role, updated_by=None):
        """Alias for set_role() - backward compatibility"""
        return UserDB.set_role(uid, role)
    
    @staticmethod
    def authenticate(username, password):
        """Authenticate user with username and password"""
        # Import here to avoid circular dependency
        from modules.simple_auth import authenticate as simple_auth
        
        # First try simple auth (for test users)
        auth_result = simple_auth(username, password)
        if not auth_result:
            return None
        
        # Get or create user in database
        db_user = UserDB.by_username(username)
        if not db_user:
            # Create user from auth result
            UserDB.upsert(
                username=auth_result['username'],
                email=auth_result['email'],
                display_name=auth_result['display_name'],
                role=auth_result['role']
            )
            db_user = UserDB.by_username(username)
        
        return db_user
        
    @staticmethod
    def get_users_by_role(roles):
        """Get users by role(s)"""
        if isinstance(roles, str):
            roles = [roles]
        
        with get_db() as conn:
            # NOTE: this was ','.join('?' * len(roles)) — that idiom relies on
            # '?' * n being a string of n single characters, which join()
            # then iterates one character at a time. '%s' is two characters,
            # so the same idiom on '%s' silently produces '%,s,%,s' instead of
            # '%s,%s' — broken SQL that would only fail at request time on
            # this exact code path. Building the list explicitly avoids that
            # trap entirely rather than relying on a single-character
            # coincidence that doesn't hold for the new placeholder.
            placeholders = ','.join(['%s'] * len(roles))
            return _rows(conn, f"""
                SELECT * FROM users 
                WHERE role IN ({placeholders}) 
                AND is_active = 1
            """, tuple(roles))
            
    @staticmethod
    def get_all_active_users():
        """Get all actie users"""
        with get_db() as conn:
            return _rows(conn, """SELECT id, username, email, display_name, role FROM users WHERE is_active = 1 ORDER BY display_name""")


# ─── RoomDB ────────────────────────────────────────────
class RoomDB:
    @staticmethod
    def all():
        with get_db() as c: return _rows(c, "SELECT * FROM rooms ORDER BY name")
    @staticmethod
    def get(rid):
        with get_db() as c: return _one(c, "SELECT * FROM rooms WHERE id=%s", (rid,))
    @staticmethod
    def create(name, building=None, floor=None):
        with get_db() as c:
            # building param ignored for backward compatibility.
            #
            # rooms.name has NO unique constraint in the migrated Postgres
            # schema, so "ON CONFLICT (name)" raises InvalidColumnReference
            # rather than acting as a no-op. Check-then-insert instead, so this
            # works regardless of whether the constraint exists; dedupe is
            # case-insensitive to match how room names are compared elsewhere.
            existing = _one(c, "SELECT id FROM rooms WHERE lower(name)=lower(%s)", (name,))
            if existing:
                return
            c.execute("INSERT INTO rooms(name,floor) VALUES(%s,%s)", (name, floor))
            c.commit()
    @staticmethod
    def update(rid, name, floor=None):
        with get_db() as c:
            c.execute("UPDATE rooms SET name=%s, floor=%s WHERE id=%s", (name, floor, rid))
            c.commit()

    @staticmethod
    def delete(rid):
        with get_db() as c:
            # The requests feature and its table are gone entirely — nothing
            # left to clear a room reference out of but tickets.
            c.execute("UPDATE tickets SET room_id=NULL WHERE room_id=%s", (rid,))
            c.execute("DELETE FROM rooms WHERE id=%s", (rid,))
            c.commit()

    @staticmethod
    def get_all():
        """Alias for all() - backward compatibility"""
        return RoomDB.all()


# ─── TicketDB ────────────────────────────────────────────
class TicketDB:
    @staticmethod
    def _next_num(conn):
        # .fetchone()[0] is positional row access — sqlite3.Row supports
        # that, but psycopg2's RealDictCursor returns dict-only rows with no
        # positional indexing at all. This would break identically against
        # real Postgres, not just a test double. Naming the column and
        # accessing it by name works under both.
        n = conn.execute("SELECT COUNT(*) AS cnt FROM tickets").fetchone()["cnt"]
        return f"{TICKET_PREFIX()}-{n+1:06d}"

    @staticmethod
    def create(subject, description, reporter_id, priority='medium', category=None, 
               room_id=None, room_name=None, asset_id=None, category_data=None):
        """Create new ticket with optional category-specific data"""
        import json
        from modules.pg_db import returning_id
        
        with get_db() as conn:
            # _next_num counts rows, so concurrent creates (e.g. a burst of
            # webhooks) would get the same number. Held until commit.
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('ticket_number'))")
            ticket_number = TicketDB._next_num(conn)
            category_data_json = json.dumps(category_data) if category_data else '{}'
            
            # cursor.lastrowid is SQLite-only — Postgres has no equivalent on
            # a plain cursor. RETURNING id is the real thing: the new row's
            # actual id, from the statement that created it.
            cursor = conn.execute("""
                INSERT INTO tickets (
                    ticket_number, subject, description, priority, category,
                    reporter_id, room_id, room_name, asset_id, category_data,
                    created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
                RETURNING id
            """, (
                ticket_number, subject, description, priority, category,
                reporter_id, room_id, room_name, asset_id, category_data_json
            ))
            
            ticket_id = returning_id(cursor)
            
            if not ticket_id:
                raise Exception("Failed to create ticket - no ID returned")
            
            # Get the ticket from the SAME connection (before commit)
            ticket = _one(conn, """
                SELECT 
                    t.*,
                    reporter.display_name as reporter_name,
                    reporter.email as reporter_email,
                    assignee.display_name as assigned_name
                FROM tickets t
                LEFT JOIN users reporter ON t.reporter_id = reporter.id
                LEFT JOIN users assignee ON t.assigned_to_id = assignee.id
                WHERE t.id = %s
            """, (ticket_id,))
            
            if not ticket:
                raise Exception(f"Failed to retrieve created ticket ID {ticket_id}")
            
            # Parse category_data
            if ticket.get('category_data'):
                try:
                    ticket['category_data'] = json.loads(ticket['category_data'])
                except (json.JSONDecodeError, TypeError):
                    ticket['category_data'] = {}
            else:
                ticket['category_data'] = {}
            
            return ticket


        
    @staticmethod
    def get(ticket_id):
        """Get ticket by ID with category data"""
        import json
        
        with get_db() as conn:
            ticket = _one(conn, """
                SELECT 
                    t.*,
                    reporter.display_name as reporter_name,
                    reporter.email as reporter_email,
                    assignee.display_name as assigned_name
                FROM tickets t
                LEFT JOIN users reporter ON t.reporter_id = reporter.id
                LEFT JOIN users assignee ON t.assigned_to_id = assignee.id
                WHERE t.id = %s
            """, (ticket_id,))
            
            if ticket:
                if ticket.get('category_data'):
                    try:
                        ticket['category_data'] = json.loads(ticket['category_data'])
                    except (json.JSONDecodeError, TypeError):
                        ticket['category_data'] = {}
                else:
                    ticket['category_data'] = {}
            
            return ticket           
            
    @staticmethod
    def update(tid, **kw):
        allowed = {"subject","description","status","priority","category",
                   "room_id","room_name","assigned_to_id","sub_assigned_to_id",
                   "first_response_at","resolved_at","closed_at","updated_at"}
        fields = {k:v for k,v in kw.items() if k in allowed}
        if not fields: return
        # Python-side timestamp, not SQL — an ISO string inserts identically
        # into a Postgres TIMESTAMP or TEXT column, no engine-specific change.
        fields["updated_at"] = datetime.now().isoformat(timespec="seconds")
        sql = "UPDATE tickets SET "+", ".join(f"{k}=%s" for k in fields)+" WHERE id=%s"
        with get_db() as c:
            c.execute(sql, list(fields.values())+[tid]); c.commit()

    @staticmethod
    def list(reporter_id=None, assigned_id=None, status=None,
             room_name=None, category=None, unassigned_only=False, assigned_only=False, days=None):
        sql = """SELECT t.*, u1.display_name reporter_name,
                    u2.display_name assigned_name, r.name room_label, category
                 FROM tickets t
                 LEFT JOIN users u1 ON reporter_id=u1.id
                 LEFT JOIN users u2 ON assigned_to_id=u2.id
                 LEFT JOIN rooms r  ON room_id=r.id                 
                 WHERE 1=1"""
        p = []
        if reporter_id:      sql+=" AND reporter_id=%s";           p.append(reporter_id)
        if assigned_id:      sql+=" AND assigned_to_id=%s";        p.append(assigned_id)
        if status:           sql+=" AND status=%s";                p.append(status)
        if room_name:          sql+=" AND room_name=%s";               p.append(room_name)
        if category:         sql+=" AND t.category=%s";              p.append(category)
        if unassigned_only:  sql+=" AND assigned_to_id IS NULL AND status NOT IN ('closed','resolved')"
        if assigned_only:    sql += " AND t.assigned_to_id IS NOT NULL"
        # SQLite's datetime('now','-N days') has no Postgres equivalent —
        # NOW() - INTERVAL 'N days' is the real thing. int(days) is cast
        # before going anywhere near the query, same defensive shape as the
        # original (this is string-built, not a bind parameter, on both
        # sides — the int() cast is what keeps that safe).
        if days:             sql+=f" AND t.created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'"
        sql+=" ORDER BY t.created_at DESC"
        with get_db() as c: return _rows(c,sql,p)
        

    @staticmethod
    def add_comment(ticket_id, user_id, body, is_internal=0, extra_emails=None):
        from modules.pg_db import returning_id
        with get_db() as c:
            cur = c.execute("INSERT INTO comments(item_type,item_id,user_id,body,is_internal) VALUES(%s,%s,%s,%s,%s) RETURNING id",
                            ('ticket',ticket_id,user_id,body,is_internal))
            cid = returning_id(cur)
            for em in (extra_emails or []):
                em = em.strip()
                if em: c.execute("INSERT INTO comment_recipients(comment_id,email) VALUES(%s,%s)",(cid,em))
            c.commit()
            return cid

    @staticmethod
    def get_comments(ticket_id):

        with get_db() as c:
            rows = _rows(c,"""SELECT cm.*, u.display_name author_name, u.email author_email
                FROM comments cm LEFT JOIN users u ON cm.user_id=u.id
                WHERE cm.item_type='ticket' AND cm.item_id=%s ORDER BY cm.created_at""",(ticket_id,))

            for row in rows:
                recs = c.execute("SELECT email FROM comment_recipients WHERE comment_id=%s",(row["id"],)).fetchall()
                row["extra_emails"] = [r["email"] for r in recs]
            return rows

    @staticmethod
    def add_attachment(ticket_id, original_name, stored_name, file_size, uploaded_by):
        with get_db() as c:
            c.execute("INSERT INTO attachments(item_type,item_id,original_name,stored_name,file_size,uploaded_by) VALUES(%s,%s,%s,%s,%s,%s)",
                      ('ticket',ticket_id,original_name,stored_name,file_size,uploaded_by)); c.commit()

    @staticmethod
    def get_attachments(ticket_id):
        with get_db() as c:
            return _rows(c,"""SELECT a.*, u.display_name uploader_name
                FROM attachments a LEFT JOIN users u ON a.uploaded_by=u.id
                WHERE a.item_type='ticket' AND a.item_id=%s ORDER BY a.uploaded_at DESC""",(ticket_id,))

    @staticmethod
    def log(ticket_id, user_id, action, detail=None):
        with get_db() as c:
            c.execute("INSERT INTO activity_log(item_type,item_id,user_id,action,detail) VALUES(%s,%s,%s,%s,%s)",
                      ('ticket',ticket_id,user_id,action,detail)); c.commit()

    @staticmethod
    def get_activity(ticket_id):
        with get_db() as c:
            return _rows(c, """
            SELECT a.*, u.display_name as user_name
            FROM activity_log a
            LEFT JOIN users u ON a.user_id = u.id
            WHERE a.item_type='ticket' AND a.item_id=%s
            ORDER BY a.created_at DESC
        """, (ticket_id,))


    @staticmethod
    def get_comment(comment_id):
        """Get a single comment"""

        with get_db() as c:
            return _one(c,"SELECT * FROM comments WHERE id=%s",(comment_id,))

    @staticmethod
    def delete_comment(comment_id):
        """Delete a comment and its recipients (admin only)"""

        with get_db() as c:
            c.execute("DELETE FROM comment_recipients WHERE comment_id=%s",(comment_id,))
            c.execute("DELETE FROM comments WHERE id=%s",(comment_id,))
            c.commit()
 
    @staticmethod
    def update_comment(comment_id, body):
        """Edit a comment (admin only)"""

        with get_db() as c:
            c.execute("UPDATE comments SET body=%s WHERE id=%s",(body,comment_id))
            c.commit()
    
    @staticmethod
    def update_with_timestamps(ticket_id, status=None, priority=None, category=None, assigned_to_id=None, 
                               ack_at=None, resolved_at=None, closed_at=None):
        """Update ticket with status, priority, assignment, and timestamps"""
        with get_db() as c:
            updates = []
            params = []
            
            if status is not None:
                updates.append("status=%s")
                params.append(status)

                # Pending-clock accumulator: SLA/MTTR/handling time pause while a
                # ticket waits on the user. On the way INTO pending, stamp the
                # span start; on the way OUT, add the finished span to
                # pending_seconds and clear the stamp. Read the current status
                # first (same connection) to know which transition this is.
                cur = c.execute(
                    "SELECT status, pending_since FROM tickets WHERE id=%s", (ticket_id,)
                ).fetchone()
                old_status = (cur or {}).get("status")
                if status == 'pending' and old_status != 'pending':
                    updates.append("pending_since=NOW()")
                elif old_status == 'pending' and status != 'pending':
                    updates.append(
                        "pending_seconds = COALESCE(pending_seconds,0) + "
                        "COALESCE(EXTRACT(EPOCH FROM (NOW() - pending_since))::bigint, 0)"
                    )
                    updates.append("pending_since=NULL")

            if priority is not None:
                updates.append("priority=%s")
                params.append(priority)
            
            if category is not None: 
                updates.append("category = %s")
                params.append(category)
            
            if assigned_to_id is not None:
                updates.append("assigned_to_id=%s")
                params.append(assigned_to_id)
            
            # 'CURRENT_TIMESTAMP' is this method's own sentinel (set by the
            # caller) for "stamp it now" — datetime('now') is SQLite-only,
            # NOW() is the Postgres equivalent.
            if ack_at == 'CURRENT_TIMESTAMP':
                updates.append("ack_at=NOW()")
            elif ack_at is not None:
                updates.append("ack_at=%s")
                params.append(ack_at)
            
            if resolved_at == 'CURRENT_TIMESTAMP':
                updates.append("resolved_at=NOW()")
            elif resolved_at is not None:
                updates.append("resolved_at=%s")
                params.append(resolved_at)
            
            if closed_at == 'CURRENT_TIMESTAMP':
                updates.append("closed_at=NOW()")
            elif closed_at is not None:
                updates.append("closed_at=%s")
                params.append(closed_at)
            
            if not updates:
                return
            
            params.append(ticket_id)
            sql = f"UPDATE tickets SET {', '.join(updates)} WHERE id=%s"
            c.execute(sql, params)
            c.commit()

    @staticmethod
    def add_collaborator(ticket_id, user_id, added_by):
            with get_db() as conn:
                # SQLite's INSERT OR IGNORE -> Postgres ON CONFLICT DO NOTHING.
                # Targets (ticket_id, user_id) specifically because that's the
                # real UNIQUE constraint on this table (confirmed against the
                # actual CREATE TABLE, not assumed) — the table's primary key
                # is the separate surrogate `id` column, so targeting that
                # instead would be a Postgres error, not a silent no-op.
                conn.execute("""
                    INSERT INTO ticket_collaborators (ticket_id, user_id, added_by)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (ticket_id, user_id) DO NOTHING
                """, (ticket_id, user_id, added_by))
                conn.commit()
        
    @staticmethod
    def remove_collaborator(ticket_id, user_id):
            with get_db() as conn:
                conn.execute(
                    "DELETE FROM ticket_collaborators WHERE ticket_id = %s AND user_id = %s",
                    (ticket_id, user_id)
                )
                conn.commit()

    @staticmethod
    def get_collaborators(ticket_id):
            with get_db() as conn:
                cursor = conn.execute("""
                    SELECT tc.user_id, u.display_name, u.email
                    FROM ticket_collaborators tc
                    JOIN users u ON tc.user_id = u.id
                    WHERE tc.ticket_id = %s
                    ORDER BY u.display_name
                """, (ticket_id,))
                return [dict(r) for r in cursor.fetchall()]

    @staticmethod
    def is_collaborator(ticket_id, user_id):
            with get_db() as conn:
                row = conn.execute(
                    "SELECT 1 FROM ticket_collaborators WHERE ticket_id = %s AND user_id = %s",
                    (ticket_id, user_id)
                ).fetchone()
                return row is not None

    @staticmethod
    def list_for_user_including_collab(user_id, **filters):
        """Tickets where the user is reporter OR a collaborator"""
        with get_db() as conn:
            cursor = conn.execute("""
                SELECT DISTINCT t.*,
                    u.display_name AS reporter_name,
                    a.display_name AS assigned_name
                    FROM tickets t
                    LEFT JOIN users u ON t.reporter_id = u.id
                    LEFT JOIN users a ON t.assigned_to_id = a.id
                    LEFT JOIN ticket_collaborators tc ON tc.ticket_id = t.id
                    WHERE t.reporter_id = %s OR tc.user_id = %s
                    ORDER BY t.created_at DESC
                """, (user_id, user_id))
            return [dict(r) for r in cursor.fetchall()]

    # Backward compatibility aliases
    @staticmethod
    def create_ticket(*args, **kwargs):
        """Alias for create()"""
        return TicketDB.create(*args, **kwargs)
    
    @staticmethod
    def get_ticket(tid):
        """Alias for get()"""
        return TicketDB.get(tid)
    
    @staticmethod
    def update_ticket(tid, **kwargs):
        """Alias for update()"""
        return TicketDB.update(tid, **kwargs)
    
    @staticmethod
    def get_all_tickets(*args, **kwargs):
        """Alias for list()"""
        return TicketDB.list(*args, **kwargs)
    
    @staticmethod
    def log_activity(ticket_id, user_id, action, detail=None):
        """Alias for log()"""
        return TicketDB.log(ticket_id, user_id, action, detail)


# ─── TaskDB ────────────────────────────────────────────
class TaskDB:
    @staticmethod
    def _next_num(conn):
        """Generate next task number TSK-000001"""
        # Named column, not positional — RealDictCursor has no row[0].
        n = conn.execute("SELECT COUNT(*) AS cnt FROM tasks").fetchone()["cnt"]
        return f"TSK-{n+1:06d}"
    
    @staticmethod
    def create(title, description, created_by, assigned_to, 
               priority='medium', due_date=None, 
               related_ticket_id=None, related_request_id=None):
        """Create a new task"""
        from modules.pg_db import returning_id
        with get_db() as conn:
            num = TaskDB._next_num(conn)
            # created_at / updated_at are set explicitly with NOW(): the
            # tasks table lost its column default in the SQLite->Postgres
            # migration, so without this they stay NULL (same reason the
            # ticket insert sets them explicitly).
            cur = conn.execute("""INSERT INTO tasks(
                task_number, title, description, status, priority,
                created_by, assigned_to, due_date,
                related_ticket_id, related_request_id, created_at, updated_at)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())
                RETURNING id""",
                (num, title, description, 'pending', priority,
                 created_by, assigned_to, due_date,
                 related_ticket_id, related_request_id))
            conn.commit()
            return returning_id(cur)
    
    @staticmethod
    def get(task_id):
        """Get task by ID with user details"""
        with get_db() as c:
            return _one(c, """SELECT t.*, 
                u1.display_name creator_name, u1.email creator_email,
                u2.display_name assigned_name, u2.email assigned_email,
                tk.ticket_number
                FROM tasks t
                LEFT JOIN users u1 ON t.created_by=u1.id
                LEFT JOIN users u2 ON t.assigned_to=u2.id
                LEFT JOIN tickets tk ON t.related_ticket_id=tk.id
                WHERE t.id=%s""", (task_id,))
    
    @staticmethod
    def get_by_number(task_number):
        """Get task by number"""
        with get_db() as c:
            return _one(c, "SELECT * FROM tasks WHERE task_number=%s", (task_number,))
    
    @staticmethod
    def list_my_tasks(user_id, status=None):
        """Get tasks assigned to user"""
        sql = """SELECT t.*, u.display_name creator_name,
                 a.display_name assigned_name,
                 tk.ticket_number
                 FROM tasks t
                 LEFT JOIN users u ON t.created_by=u.id
                 LEFT JOIN users a ON t.assigned_to=a.id
                 LEFT JOIN tickets tk ON t.related_ticket_id=tk.id
                 WHERE t.assigned_to=%s"""
        params = [user_id]
        if status:
            sql += " AND t.status=%s"
            params.append(status)
        sql += " ORDER BY CASE WHEN t.status='pending' THEN 0 WHEN t.status='in_progress' THEN 1 ELSE 2 END, t.priority DESC, t.created_at DESC"
        
        with get_db() as c:
            return _rows(c, sql, params)
    
    @staticmethod
    def list_created_by_me(user_id, status=None):
        """Get tasks created by user"""
        sql = """SELECT t.*, u.display_name assigned_name
                 FROM tasks t
                 LEFT JOIN users u ON t.assigned_to=u.id
                 WHERE t.created_by=%s"""
        params = [user_id]
        if status:
            sql += " AND t.status=%s"
            params.append(status)
        sql += " ORDER BY t.created_at DESC"
        
        with get_db() as c:
            return _rows(c, sql, params)
    
    @staticmethod
    def list_all(status=None):
        """Get all tasks (for admins)"""
        sql = """SELECT t.*, 
                 u1.display_name creator_name,
                 u2.display_name assigned_name
                 FROM tasks t
                 LEFT JOIN users u1 ON t.created_by=u1.id
                 LEFT JOIN users u2 ON t.assigned_to=u2.id
                 WHERE 1=1"""
        params = []
        if status:
            sql += " AND t.status=%s"
            params.append(status)
        sql += " ORDER BY t.created_at DESC"
        
        with get_db() as c:
            return _rows(c, sql, params)
    
    @staticmethod
    def update_status(task_id, status, user_id):
        """Update task status"""
        with get_db() as c:
            # datetime('now') -> NOW() for the plain assignments, which
            # Postgres accepts directly (assignment context applies an
            # implicit cast into the TEXT column the migration created).
            #
            # The CASE is different, and is what actually failed: it's an
            # EXPRESSION, resolved before assignment, so both branches must
            # share one type. NOW() is timestamptz and completed_at is TEXT,
            # and Postgres won't reconcile those implicitly in expression
            # context ("CASE types text and timestamp with time zone cannot
            # be matched"). SQLite, being dynamically typed, never cared.
            # NOW()::text makes both branches TEXT, matching the column.
            c.execute("""UPDATE tasks SET status=%s, updated_at=NOW(),
                        completed_at=CASE WHEN %s='completed' THEN NOW()::text ELSE completed_at END
                        WHERE id=%s""", (status, status, task_id))
            c.commit()
    
    @staticmethod
    def get_pending_count(user_id):
        """Get count of pending tasks for user"""
        with get_db() as c:
            return c.execute("""SELECT COUNT(*) AS cnt FROM tasks 
                               WHERE assigned_to=%s AND status IN ('pending','in_progress')""",
                            (user_id,)).fetchone()["cnt"]
    
    @staticmethod
    def get_stats():
        """Get task statistics"""
        with get_db() as c:
            total = c.execute("SELECT COUNT(*) AS cnt FROM tasks").fetchone()["cnt"]
            pending = c.execute("SELECT COUNT(*) AS cnt FROM tasks WHERE status='pending'").fetchone()["cnt"]
            in_progress = c.execute("SELECT COUNT(*) AS cnt FROM tasks WHERE status='in_progress'").fetchone()["cnt"]
            completed = c.execute("SELECT COUNT(*) AS cnt FROM tasks WHERE status='completed'").fetchone()["cnt"]
            return {
                "total": total,
                "pending": pending,
                "in_progress": in_progress,
                "completed": completed
            }
    
    @staticmethod
    def get_by_ticket(ticket_id):
        """Get all tasks for a ticket"""
        with get_db() as c:
            return _rows(c, """SELECT t.*, u.display_name assigned_name
                              FROM tasks t
                              LEFT JOIN users u ON t.assigned_to=u.id
                              WHERE t.related_ticket_id=%s
                              ORDER BY t.created_at DESC""", (ticket_id,))
    
    @staticmethod
    def get_by_request(request_id):
        """
        Get all tasks for a request. The requests feature and its table are
        gone entirely, but related_request_id stays a live column on tasks
        (kept, unconstrained, so no historical data is lost) — this query
        only touches that column, never the gone table, so it still runs
        correctly. It will always return an empty list now, since nothing
        creates a request-linked task anymore.
        """
        with get_db() as c:
            return _rows(c, """SELECT t.*, u.display_name assigned_name
                              FROM tasks t
                              LEFT JOIN users u ON t.assigned_to=u.id
                              WHERE t.related_request_id=%s
                              ORDER BY t.created_at DESC""", (request_id,))
    
    @staticmethod
    def has_open_tasks_for_ticket(ticket_id):
        """Check if ticket has any open tasks"""
        with get_db() as c:
            count = c.execute("""SELECT COUNT(*) AS cnt FROM tasks 
                                WHERE related_ticket_id=%s 
                                AND status IN ('pending','in_progress')""", 
                             (ticket_id,)).fetchone()["cnt"]
            return count > 0
    
    @staticmethod
    def has_open_tasks_for_request(request_id):
        """Same reasoning as get_by_request() — the column exists, the
        table doesn't, this only ever queries the column."""
        with get_db() as c:
            count = c.execute("""SELECT COUNT(*) AS cnt FROM tasks 
                                WHERE related_request_id=%s 
                                AND status IN ('pending','in_progress')""", 
                             (request_id,)).fetchone()["cnt"]
            return count > 0
    
    @staticmethod
    def add_comment(task_id, user_id, body, is_internal=0):
        """Add comment to task"""
        with get_db() as c:
            c.execute("""INSERT INTO comments(item_type, item_id, user_id, body, is_internal)
                        VALUES('task', %s, %s, %s, %s)""",
                     (task_id, user_id, body, is_internal))
            c.commit()
    
    @staticmethod
    def get_comments(task_id):
        """Get all comments for a task"""
        with get_db() as c:
            return _rows(c, """SELECT c.*, u.display_name user_name
                               FROM comments c
                               JOIN users u ON c.user_id=u.id
                               WHERE c.item_type='task' AND c.item_id=%s
                               ORDER BY c.created_at""", (task_id,))



    @staticmethod
    def list(limit=10):
        """Get recent tasks (open and in-progress)"""
        with get_db() as c:
            return _rows(c, """
                SELECT t.*, 
                    u1.display_name as created_by_name,
                    u2.display_name as assigned_name
                FROM tasks t
                LEFT JOIN users u1 ON t.created_by = u1.id
                LEFT JOIN users u2 ON t.assigned_to = u2.id
                WHERE t.status IN ('pending', 'in_progress')
                ORDER BY t.created_at DESC
                LIMIT %s
            """, (limit,))


    @staticmethod
    def get_tasks_by_assignee():
        """Get task statistics grouped by assignee"""
        with get_db() as c:
            return _rows(c, """
                SELECT 
                    u.display_name as assignee_name,
                    COUNT(*) as total,
                    SUM(CASE WHEN t.status = 'pending' THEN 1 ELSE 0 END) as pending,
                    SUM(CASE WHEN t.status = 'in_progress' THEN 1 ELSE 0 END) as in_progress,
                    SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END) as completed
                FROM tasks t
                LEFT JOIN users u ON t.assigned_to = u.id
                WHERE u.id IS NOT NULL
                GROUP BY u.id, u.display_name
                ORDER BY total DESC
            """)
    
    @staticmethod
    def get_tasks_by_creator():
        """Get task statistics grouped by creator"""
        with get_db() as c:
            return _rows(c, """
                SELECT 
                    u.display_name as creator_name,
                    COUNT(*) as total,
                    SUM(CASE WHEN t.status = 'pending' THEN 1 ELSE 0 END) as pending,
                    SUM(CASE WHEN t.status = 'in_progress' THEN 1 ELSE 0 END) as in_progress,
                    SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END) as completed
                FROM tasks t
                LEFT JOIN users u ON t.created_by = u.id
                WHERE u.id IS NOT NULL
                GROUP BY u.id, u.display_name
                ORDER BY total DESC
            """)
    
    @staticmethod
    def get_tasks_from_tickets():
        """Get count of tasks related to tickets"""
        with get_db() as c:
            result = _one(c, """
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('pending', 'in_progress') THEN 1 ELSE 0 END) as pending
                FROM tasks
                WHERE related_ticket_id IS NOT NULL
            """)
            return result if result else {'total': 0, 'pending': 0}
    
    @staticmethod
    def get_tasks_from_requests():
        """
        Get count of tasks related to requests. Same reasoning as
        get_by_request() — queries only the still-live related_request_id
        column, never the gone requests table, so this runs fine and always
        reports zero, which is correct: nothing links to a request anymore.
        """
        with get_db() as c:
            result = _one(c, """
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('pending', 'in_progress') THEN 1 ELSE 0 END) as pending
                FROM tasks
                WHERE related_request_id IS NOT NULL
            """)
            return result if result else {'total': 0, 'pending': 0}
            
    @staticmethod
    def tasks_by_source_category():
        """Get task count by ticket/request category"""
        with get_db() as c:
            ticket_tasks = _rows(c, """
                SELECT 
                    COALESCE(tk.category, 'Uncategorized') as category,
                    COUNT(*) as task_count,
                    'ticket' as source_type
                FROM tasks t
                LEFT JOIN tickets tk ON t.related_ticket_id = tk.id
                WHERE t.related_ticket_id IS NOT NULL
                GROUP BY tk.category
            """)
            
            # The requests table is gone entirely — there's nothing left to
            # join to, and nothing has linked a task to a request since the
            # feature was removed. Kept as an always-empty list rather than
            # removed, so callers that read task_source['request_tasks']
            # don't need to change, matching how api_tasks.py's
            # "linked_request" key was kept and hardcoded to None earlier.
            request_tasks = []
            
            return {
                'ticket_tasks': ticket_tasks,
                'request_tasks': request_tasks
            }
    
    @staticmethod
    def tasks_by_day(days=30):
        """Get average tasks created per day"""
        with get_db() as c:
            # datetime('now', '-N days') has no Postgres equivalent —
            # NOW() - INTERVAL 'N days' is the real thing. DATE() itself is
            # valid, unchanged, in both engines.
            return _rows(c, f"""
                SELECT 
                    DATE(created_at::timestamp) as date,
                    COUNT(*) as task_count
                FROM tasks
                WHERE created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
                GROUP BY DATE(created_at::timestamp)
                ORDER BY date ASC
            """)


# ─── SlaDB ────────────────────────────────────────────
class SlaDB:
    @staticmethod
    def all():
        """Get all SLA configurations"""
        with get_db() as conn:
            # CASE WHEN ... END is standard ANSI SQL, identical in both
            # engines — no change needed here at all.
            slas = _rows(conn, """
                SELECT priority, first_response_minutes, resolution_minutes
                FROM sla_config
                ORDER BY 
                    CASE priority
                        WHEN 'high' THEN 1
                        WHEN 'medium' THEN 2
                        WHEN 'low' THEN 3
                    END
            """)
            
            if not slas:
                return [
                    {'priority': 'high', 'first_response_minutes': 30, 'resolution_minutes': 240},
                    {'priority': 'medium', 'first_response_minutes': 120, 'resolution_minutes': 480},
                    {'priority': 'low', 'first_response_minutes': 240, 'resolution_minutes': 1440}
                ]
            
            return slas
    
    @staticmethod
    def update(priority, first_response_minutes, resolution_minutes, updated_by=None):
        """Update SLA configuration"""
        with get_db() as conn:
            cur = conn.execute("""
                UPDATE sla_config
                SET first_response_minutes = %s,
                    resolution_minutes = %s,
                    updated_by = %s,
                    updated_at = NOW()
                WHERE priority = %s
            """, (first_response_minutes, resolution_minutes, updated_by, priority))
            
            # conn.total_changes was SQLite-only — a connection-wide,
            # cumulative row-change counter with no Postgres equivalent at
            # all. It only ever gave the right answer here because this is
            # the sole statement run on this connection; it was never really
            # "this update's row count", just something that happened to
            # equal it under this codebase's one-statement-per-connection
            # pattern. cursor.rowcount is the real thing: exactly how many
            # rows THIS statement touched, standard on both drivers.
            return cur.rowcount > 0
    
    @staticmethod
    def get(priority):
        """Get SLA configuration for a specific priority"""
        with get_db() as conn:
            return _one(conn, """
                SELECT priority, first_response_minutes, resolution_minutes
                FROM sla_config
                WHERE priority = %s
            """, (priority,))           
            
    # Backward compatibility alias
    @staticmethod
    def get_all():
        """Alias for all()"""
        return SlaDB.all()


# ─── DashboardDB ────────────────────────────────────────────
class DashboardDB:
    """
    entity parameters throughout this class are kept for backward
    compatibility but always resolve to 'tickets' now — the requests
    feature and its table are gone entirely. The original ternaries were
    actually backwards-fragile already (anything that wasn't literally the
    string 'tickets' fell through to 'requests'); now there is only one
    valid table, so the branching is removed rather than preserved
    pointing at a table that doesn't exist.
    """

    @staticmethod
    def overview(entity, days):
        """Get overview metrics"""
        with get_db() as c:
            # julianday(a)-julianday(b))*24 -> hours has no Postgres
            # equivalent at all. EXTRACT(EPOCH FROM interval) gives total
            # seconds; /3600 for hours, /60 for minutes (used elsewhere in
            # this class). ROUND(value, 1) then needs an explicit ::numeric
            # cast — Postgres's two-argument ROUND only accepts numeric,
            # not the double precision AVG() produces here; SQLite's ROUND
            # doesn't care about type at all, so this runs fine there and
            # fails outright ("function round(double precision, integer)
            # does not exist") against real Postgres without the cast.
            result = _one(c, f"""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('open', 'assigned', 'in_progress') THEN 1 ELSE 0 END) as open,
                    SUM(CASE WHEN status IN ('closed', 'resolved') THEN 1 ELSE 0 END) as closed,
                    SUM(CASE WHEN assigned_to_id IS NULL AND status NOT IN ('closed', 'resolved') THEN 1 ELSE 0 END) as unassigned,
                    ROUND(AVG(
                        CASE 
                            WHEN ack_at IS NOT NULL 
                            THEN EXTRACT(EPOCH FROM (ack_at::timestamp - created_at::timestamp)) / 3600
                            ELSE NULL 
                        END
                    )::numeric, 1) as avg_ack_h,
                    ROUND(AVG(
                        CASE 
                            WHEN closed_at IS NOT NULL 
                            THEN EXTRACT(EPOCH FROM (closed_at::timestamp - created_at::timestamp)) / 3600
                            ELSE NULL 
                        END
                    )::numeric, 1) as avg_close_h
                FROM tickets
                WHERE created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
            """)
            
            if result:
                return {
                    'total': result['total'] or 0,
                    'open': result['open'] or 0,
                    'closed': result['closed'] or 0,
                    'unassigned': result['unassigned'] or 0,
                    'avg_ack_h': float(result['avg_ack_h'] or 0.0),
                    'avg_close_h': float(result['avg_close_h'] or 0.0)
                }
            
            return {
                'total': 0, 'open': 0, 'closed': 0, 'unassigned': 0,
                'avg_ack_h': 0.0, 'avg_close_h': 0.0
            }

    @staticmethod
    def by_requester(entity="tickets", days=30):
        with get_db() as c:
            rows = c.execute(f"""SELECT u.display_name name, COUNT(*) total,
                SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c,
                AVG(CASE WHEN t.first_response_at IS NOT NULL THEN EXTRACT(EPOCH FROM (t.first_response_at::timestamp - t.created_at::timestamp)) / 60 END) avg_ack,
                AVG(CASE WHEN t.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM (t.closed_at::timestamp - t.created_at::timestamp)) / 60 END) avg_close
                FROM tickets t JOIN users u ON t.reporter_id=u.id
                WHERE t.created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
                GROUP BY t.reporter_id, u.display_name ORDER BY total DESC LIMIT 10""").fetchall()
            # These round()s are Python's builtin, not SQL — unaffected by
            # engine, no ::numeric concern here.
            return [{"name":r["name"],"total":r["total"],"open":r["open_c"],
                     "avg_ack_h":round(float(r["avg_ack"] or 0)/60,1),
                     "avg_close_h":round(float(r["avg_close"] or 0)/60,1)} for r in rows]
                     

    @staticmethod
    def by_assignee(entity="tickets", days=30):
        with get_db() as c:
            rows = c.execute(f"""SELECT u.display_name name, COUNT(*) total,
                SUM(CASE WHEN t.status IN ('closed','resolved') THEN 1 ELSE 0 END) resolved,
                AVG(CASE WHEN t.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM (t.closed_at::timestamp - t.created_at::timestamp)) / 60 END) avg_close
                FROM tickets t JOIN users u ON t.assigned_to_id=u.id
                WHERE t.created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
                GROUP BY t.assigned_to_id, u.display_name ORDER BY total DESC""").fetchall()
            return [{"name":r["name"],"total":r["total"],"resolved":r["resolved"],
                     "pending":r["total"]-r["resolved"],
                     "avg_close_h":round(float(r["avg_close"] or 0)/60,1)} for r in rows]

    @staticmethod
    def by_room(entity="tickets", days=30):
        with get_db() as c:
            rows = c.execute(f"""SELECT COALESCE(t.room_name,'Unspecified') room,
                '' floor, COUNT(*) total,
                SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c
                FROM tickets t
                WHERE t.created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
                GROUP BY t.room_name ORDER BY total DESC""").fetchall()
            return [dict(r) for r in rows]

    @staticmethod
    def by_category(entity="tickets", days=30):
        """Get counts by category"""
        with get_db() as c:
            rows = c.execute(f"""
                SELECT 
                    category,
                    COUNT(*) total,
                    SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c
                FROM tickets 
                WHERE created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
                GROUP BY category 
                ORDER BY total DESC
            """).fetchall()
            return [dict(r) for r in rows]

    @staticmethod
    def sla_compliance(entity, days):
        """Calculate SLA compliance by priority"""
        with get_db() as c:
            sla_targets = SlaDB.all()
            
            result = {}
            for sla in sla_targets:
                priority = sla['priority']
                fr_target_min = sla['first_response_minutes']
                res_target_min = sla['resolution_minutes']
                
                stats = _one(c, f"""
                    SELECT 
                        COUNT(*) as total,
                        SUM(CASE 
                            WHEN ack_at IS NOT NULL 
                            AND EXTRACT(EPOCH FROM (ack_at::timestamp - created_at::timestamp)) / 60 <= %s 
                            THEN 1 ELSE 0 
                        END) as fr_met,
                        SUM(CASE 
                            WHEN closed_at IS NOT NULL 
                            AND EXTRACT(EPOCH FROM (closed_at::timestamp - created_at::timestamp)) / 60 <= %s 
                            THEN 1 ELSE 0 
                        END) as res_met
                    FROM tickets
                    WHERE priority = %s
                    AND created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
                """, (fr_target_min, res_target_min, priority))
                
                if stats and stats['total'] > 0:
                    fr_pct = round((stats['fr_met'] / stats['total']) * 100)
                    res_pct = round((stats['res_met'] / stats['total']) * 100)
                else:
                    fr_pct = 0
                    res_pct = 0
                
                result[priority] = {
                    'fr_target': fr_target_min,
                    'res_target': res_target_min,
                    'fr_pct': fr_pct,
                    'res_pct': res_pct
                }
            
            return result

    # Backward compatibility aliases
    @staticmethod
    def get_overview(entity="tickets", days=30):
        """Alias for overview()"""
        return DashboardDB.overview(entity, days)


# ─── AnalysisDB ────────────────────────────────────────────
class AnalysisDB:
    @staticmethod
    def tickets_by_type(category=None, days=None):
        """Get tickets grouped by category/type"""
        with get_db() as c:
            sql = """SELECT 
                        COALESCE(category, 'Uncategorized') as type,
                        COUNT(*) as total,
                        SUM(CASE WHEN status='open' THEN 1 ELSE 0 END) as open,
                        SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) as in_progress,
                        SUM(CASE WHEN status='resolved' THEN 1 ELSE 0 END) as resolved,
                        SUM(CASE WHEN status='closed' THEN 1 ELSE 0 END) as closed
                     FROM tickets WHERE 1=1"""
            params = []
            if days:
                # The original passed the '-N days' string itself as a bind
                # parameter to datetime('now', ?) — SQLite-specific, and
                # there's no direct Postgres equivalent for binding an
                # arbitrary offset string into INTERVAL. NOW() - INTERVAL
                # '1 day' * %s (a unit interval multiplied by a plain
                # numeric parameter) is the portable, properly-parameterized
                # replacement — cleaner than string-building INTERVAL too.
                sql += " AND created_at::timestamp >= NOW() - INTERVAL '1 day' * %s"
                params.append(int(days))
            if category:
                sql += " AND category=%s"
                params.append(category)
            sql += " GROUP BY category ORDER BY total DESC"
            return _rows(c, sql, params)
    
    @staticmethod
    def requests_by_type(req_type=None, days=None):
        """
        The requests table is gone entirely — unlike the task-linkage
        methods elsewhere, which still had a real column to query safely,
        there is nothing at all left for this method to query. Confirmed
        nothing in the live app calls it (team_stats.py replaced this
        functionality for the current React frontend). Returns empty
        immediately, without executing any SQL, rather than leave a query
        that can only ever raise "relation requests does not exist".
        """
        return []
    
    @staticmethod
    def by_room(entity='tickets', days=None):
        """Get tickets by room. entity kept for backward compatibility,
        always resolves to tickets now."""
        with get_db() as c:
            sql = """SELECT 
                        COALESCE(room_name, 'No Room') as room,
                        COUNT(*) as total,
                        SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM tickets WHERE 1=1"""
            params = []
            if days:
                sql += " AND created_at::timestamp >= NOW() - INTERVAL '1 day' * %s"
                params.append(int(days))
            sql += " GROUP BY room_name ORDER BY total DESC"
            return _rows(c, sql, params)
    
    @staticmethod
    def by_requester(entity='tickets', days=None):
        """Get tickets by requester"""
        with get_db() as c:
            sql = """SELECT 
                        u.display_name as requester,
                        COUNT(*) as total,
                        SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM tickets t
                     JOIN users u ON t.reporter_id = u.id
                     WHERE 1=1"""
            params = []
            if days:
                sql += " AND t.created_at::timestamp >= NOW() - INTERVAL '1 day' * %s"
                params.append(int(days))
            sql += " GROUP BY t.reporter_id, u.display_name ORDER BY total DESC LIMIT 20"
            return _rows(c, sql, params)
    
    @staticmethod
    def by_assignee(entity='tickets', days=None):
        """Get tickets by assignee"""
        with get_db() as c:
            sql = """SELECT 
                        COALESCE(u.display_name, 'Unassigned') as assignee,
                        COUNT(*) as total,
                        SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM tickets t
                     LEFT JOIN users u ON t.assigned_to_id = u.id
                     WHERE 1=1"""
            params = []
            if days:
                sql += " AND t.created_at::timestamp >= NOW() - INTERVAL '1 day' * %s"
                params.append(int(days))
            sql += " GROUP BY t.assigned_to_id, u.display_name ORDER BY total DESC"
            return _rows(c, sql, params)
    
    @staticmethod
    def by_priority(entity='tickets', days=None):
        """Get tickets by priority"""
        with get_db() as c:
            sql = """SELECT 
                        priority,
                        COUNT(*) as total,
                        SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM tickets WHERE 1=1"""
            params = []
            if days:
                sql += " AND created_at::timestamp >= NOW() - INTERVAL '1 day' * %s"
                params.append(int(days))
            sql += " GROUP BY priority ORDER BY CASE priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"
            return _rows(c, sql, params)

    @staticmethod
    def by_status(entity='tickets', days=None):
        """Get tickets by status"""
        with get_db() as c:
            sql = """SELECT 
                        status,
                        COUNT(*) as total
                     FROM tickets WHERE 1=1"""
            params = []
            if days:
                sql += " AND created_at::timestamp >= NOW() - INTERVAL '1 day' * %s"
                params.append(int(days))
            sql += " GROUP BY status ORDER BY CASE status WHEN 'open' THEN 1 WHEN 'in_progress' THEN 2 WHEN 'resolved' THEN 3 ELSE 4 END"
            return _rows(c, sql, params)

    @staticmethod
    def tickets_trend(days=30):
        """Get daily ticket count trend"""
        with get_db() as c:
            return _rows(c, f"""
                SELECT 
                    DATE(created_at::timestamp) as date,
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('open', 'assigned', 'in_progress') THEN 1 ELSE 0 END) as open_count,
                    SUM(CASE WHEN status IN ('closed', 'resolved') THEN 1 ELSE 0 END) as closed_count
                FROM tickets
                WHERE created_at::timestamp >= NOW() - INTERVAL '{int(days)} days'
                GROUP BY DATE(created_at::timestamp)
                ORDER BY date ASC
            """)
    
    @staticmethod
    def requests_trend(days=30):
        """Same reasoning as requests_by_type() — the table is gone
        entirely, nothing left to query, confirmed unused by the live app."""
        return []

    @staticmethod
    def tasks_by_status(days=None):
        """Get task count by status"""
        with get_db() as c:
            if days:
                return _rows(c, """
                    SELECT status, COUNT(*) as total
                    FROM tasks
                    WHERE created_at::timestamp >= NOW() - INTERVAL '1 day' * %s
                    GROUP BY status
                    ORDER BY total DESC
                """, (int(days),))
            else:
                return _rows(c, """
                    SELECT status, COUNT(*) as total
                    FROM tasks
                    GROUP BY status
                    ORDER BY total DESC
                """)
    
    @staticmethod
    def tasks_by_priority(days=None):
        """Get task count by priority"""
        with get_db() as c:
            if days:
                return _rows(c, """
                    SELECT priority, COUNT(*) as total
                    FROM tasks
                    WHERE created_at::timestamp >= NOW() - INTERVAL '1 day' * %s
                    GROUP BY priority
                    ORDER BY total DESC
                """, (int(days),))
            else:
                return _rows(c, """
                    SELECT priority, COUNT(*) as total
                    FROM tasks
                    GROUP BY priority
                    ORDER BY total DESC
                """)
    
    @staticmethod
    def tasks_by_assignee(days=None):
        """Get task count by assignee"""
        with get_db() as c:
            if days:
                return _rows(c, """
                    SELECT u.display_name as assignee, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.assigned_to = u.id
                    WHERE t.created_at::timestamp >= NOW() - INTERVAL '1 day' * %s
                    GROUP BY t.assigned_to, u.display_name
                    ORDER BY total DESC
                """, (int(days),))
            else:
                return _rows(c, """
                    SELECT u.display_name as assignee, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.assigned_to = u.id
                    GROUP BY t.assigned_to, u.display_name
                    ORDER BY total DESC
                """)
    
    @staticmethod
    def tasks_by_creator(days=None):
        """Get task count by creator"""
        with get_db() as c:
            if days:
                return _rows(c, """
                    SELECT u.display_name as creator, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.created_by = u.id
                    WHERE t.created_at::timestamp >= NOW() - INTERVAL '1 day' * %s
                    GROUP BY t.created_by, u.display_name
                    ORDER BY total DESC
                """, (int(days),))
            else:
                return _rows(c, """
                    SELECT u.display_name as creator, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.created_by = u.id
                    GROUP BY t.created_by, u.display_name
                    ORDER BY total DESC
                """)

class DepartmentDB:
    @staticmethod
    def all():
        with get_db() as c:
            return _rows(c, "SELECT * FROM departments ORDER BY name")

    @staticmethod
    def all_names():
        """Just the names, in display order — what the ticket form needs."""
        return [r["name"] for r in DepartmentDB.all()]

    @staticmethod
    def get(dept_id):
        with get_db() as c:
            return _one(c, "SELECT * FROM departments WHERE id=%s", (dept_id,))

    @staticmethod
    def create(name):
        with get_db() as c:
            c.execute(
                "INSERT INTO departments(name) VALUES(%s) "
                "ON CONFLICT (name) DO NOTHING",
                (name,)
            )
            c.commit()

    @staticmethod
    def delete(dept_id):
        with get_db() as c:
            c.execute("DELETE FROM departments WHERE id=%s", (dept_id,))
            c.commit()


class TeamDB:
    """
    Teams, editable from the Admin screen. id is the stable key stored on
    users.team and used to key team_categories / team_problem_types in config;
    name / name_he are display labels. all_teams() in utils/teams reads this
    DB-first, falling back to config.yaml.
    """

    @staticmethod
    def all():
        with get_db() as c:
            return _rows(c, "SELECT id, name, name_he, notify_email FROM teams ORDER BY name")

    @staticmethod
    def get(team_id):
        with get_db() as c:
            return _one(c, "SELECT id, name, name_he, notify_email FROM teams WHERE id=%s", (team_id,))

    @staticmethod
    def upsert(team_id, name, name_he=None, notify_email=None):
        # notify_email: the team's shared queue mailbox for new-ticket alerts
        # (empty/None = none set). It is always written, so Admin can clear it.
        with get_db() as c:
            c.execute(
                "INSERT INTO teams(id, name, name_he, notify_email) VALUES(%s, %s, %s, %s) "
                "ON CONFLICT (id) DO UPDATE SET name = excluded.name, "
                "name_he = excluded.name_he, notify_email = excluded.notify_email",
                (team_id, name, name_he, (notify_email or None))
            )
            c.commit()

    @staticmethod
    def delete(team_id):
        with get_db() as c:
            c.execute("DELETE FROM teams WHERE id=%s", (team_id,))
            c.commit()

    @staticmethod
    def user_count(team_id):
        with get_db() as c:
            r = _one(c, "SELECT COUNT(*) n FROM users WHERE team=%s", (team_id,))
        return (r or {}).get("n", 0) or 0


class TeamCategoryDB:
    """
    Which categories each team offers, editable from Admin. One row per team;
    `categories` is a JSONB ordered list of category names. categories_for()
    in utils/teams reads this DB-first, falling back to config.team_categories
    then the flat list. An empty list means "no override" — the row is dropped
    so a team never ends up with zero selectable categories.
    """

    @staticmethod
    def all():
        with get_db() as c:
            rows = _rows(c, "SELECT team_id, categories FROM team_category_map")
        out = {}
        for r in rows:
            cats = r["categories"]
            if isinstance(cats, str):
                try:
                    cats = json.loads(cats or "[]")
                except Exception:
                    cats = []
            out[r["team_id"]] = cats or []
        return out

    @staticmethod
    def get(team_id):
        with get_db() as c:
            r = _one(c, "SELECT categories FROM team_category_map WHERE team_id=%s", (team_id,))
        if not r:
            return None
        cats = r["categories"]
        if isinstance(cats, str):
            try:
                cats = json.loads(cats or "[]")
            except Exception:
                cats = []
        return cats or []

    @staticmethod
    def set(team_id, categories):
        categories = [c for c in (categories or []) if c]
        with get_db() as c:
            if not categories:
                # Empty = no override; drop the row so the team falls back to
                # config / the flat list rather than having no categories.
                c.execute("DELETE FROM team_category_map WHERE team_id=%s", (team_id,))
            else:
                c.execute(
                    "INSERT INTO team_category_map(team_id, categories) VALUES(%s, %s::jsonb) "
                    "ON CONFLICT (team_id) DO UPDATE SET categories = excluded.categories",
                    (team_id, json.dumps(categories))
                )
            c.commit()


class TeamProjectDB:
    """
    Which projects each team may send tickets to (outbound webhook), editable
    from Admin. One row per team. No fallback: a team without a row has none.
    Reads before migration 013 has run return nothing.
    """

    @staticmethod
    def all():
        """{team_id: [project, ...]} for every team that has projects."""
        try:
            with get_db() as c:
                rows = _rows(c, "SELECT team_id, projects FROM team_project_map")
        except UndefinedTable:
            return {}
        return {r["team_id"]: r["projects"] for r in rows}

    @staticmethod
    def set(team_id, projects):
        with get_db() as c:
            if projects:
                c.execute(
                    "INSERT INTO team_project_map(team_id, projects) VALUES(%s, %s::jsonb) "
                    "ON CONFLICT (team_id) DO UPDATE SET projects = excluded.projects",
                    (team_id, json.dumps(projects))
                )
            else:
                c.execute("DELETE FROM team_project_map WHERE team_id=%s", (team_id,))


class WebhookOutboundDB:
    """The outbound webhook's connection, once saved from Admin (one row)."""

    @staticmethod
    def get():
        """The saved row, or None if never saved or migration 013 hasn't run."""
        try:
            with get_db() as c:
                return _one(c, "SELECT name, url, token FROM webhook_outbound")
        except UndefinedTable:
            return None

    @staticmethod
    def save(name, url, token):
        with get_db() as c:
            c.execute(
                "INSERT INTO webhook_outbound(id, name, url, token) VALUES(1, %s, %s, %s) "
                "ON CONFLICT (id) DO UPDATE SET name = excluded.name, "
                "url = excluded.url, token = excluded.token",
                (name, url, token)
            )


class CategoryFormDB:
    """
    Per-category dynamic question forms, editable from the Admin screen.

    One row per category; `fields` is a JSONB array of field definitions in
    exactly the shape config.yaml's category_forms used (id, type, label_en,
    label_he, required, options, options_from, show_if). _category_forms() in
    api_tickets merges these over the config ones, so a category edited here
    overrides its config entry and everything else keeps working.
    """

    @staticmethod
    def _decode(value):
        # psycopg2 returns JSONB already decoded; tolerate a TEXT fallback too.
        if isinstance(value, str):
            try:
                return json.loads(value or "[]")
            except Exception:
                return []
        return value or []

    @staticmethod
    def all():
        """{category: [field, ...]} for every category defined in the DB."""
        with get_db() as c:
            rows = _rows(c, "SELECT category, fields FROM category_forms ORDER BY category")
        return {r["category"]: CategoryFormDB._decode(r["fields"]) for r in rows}

    @staticmethod
    def get(category):
        with get_db() as c:
            r = _one(c, "SELECT fields FROM category_forms WHERE category=%s", (category,))
        return CategoryFormDB._decode(r["fields"]) if r else None

    @staticmethod
    def upsert(category, fields):
        payload = json.dumps(fields or [])
        with get_db() as c:
            c.execute(
                "INSERT INTO category_forms(category, fields) VALUES(%s, %s::jsonb) "
                "ON CONFLICT (category) DO UPDATE SET fields = excluded.fields",
                (category, payload)
            )
            c.commit()

    @staticmethod
    def delete(category):
        with get_db() as c:
            c.execute("DELETE FROM category_forms WHERE category=%s", (category,))
            c.commit()
