"""
database.py
Complete schema: users, rooms, tickets, requests, comments,
comment_recipients, attachments, activity_log, sla_settings, system_audit_log
"""
import sqlite3, os, json
from datetime import datetime
from contextlib import contextmanager
from modules.config import config
from modules.config_loader import config


DB_PATH = config.database_path
@contextmanager
def get_db():
    """Context manager for database connections"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()  # Auto-commit on success
    except Exception:
        conn.rollback()  # Auto-rollback on error
        raise
    finally:
        conn.close()


def _col_exists(conn, table, col):
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == col for r in rows)

def add_col(conn, table, col_def):
    col_name = col_def.split()[0]
    if not _col_exists(conn, table, col_name):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")

def init_database():
    with get_db() as conn:
        c = conn.cursor()
        # ── users ───────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now')),
            last_sync TEXT)""")
        for cd in ["role TEXT NOT NULL DEFAULT 'user'",
                   "is_active INTEGER NOT NULL DEFAULT 1",
                   "last_sync TEXT"]:
            add_col(conn, "users", cd)

        # ── user_passwords (dev only, skipped in prod) ──────
        c.execute("""CREATE TABLE IF NOT EXISTS user_passwords(
            user_id INTEGER PRIMARY KEY,
            pw_hash TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id))""")

        # ── rooms ────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS rooms(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            floor TEXT,
            created_at TEXT DEFAULT (datetime('now')))""")

        # ── tickets ──────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS tickets(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_number TEXT UNIQUE NOT NULL,
            subject TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            priority TEXT NOT NULL DEFAULT 'medium',
            category TEXT,
            room_id INTEGER,
            room_name TEXT,
            reporter_id INTEGER NOT NULL,
            assigned_to_id INTEGER,
            sub_assigned_to_id INTEGER,
            asset_id TEXT,
            first_response_at TEXT,
            ack_at TEXT,
            resolved_at TEXT,
            closed_at TEXT,
            category_data TEXT,
            updated_at TEXT DEFAULT (datetime('now')),
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY(reporter_id) REFERENCES users(id),
            FOREIGN KEY(assigned_to_id) REFERENCES users(id),
            FOREIGN KEY(sub_assigned_to_id) REFERENCES users(id))""")
        for cd in ["room_id INTEGER","room_name TEXT",
                   "sub_assigned_to_id INTEGER","asset_id TEXT","first_response_at TEXT",
                   "ack_at TEXT",  
                   "resolved_at TEXT","closed_at TEXT",
                   "category_data TEXT NOT NULL DEFAULT '{}'"
                   ]:
            add_col(conn, "tickets", cd)

        # ── comments ─────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS comments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_type TEXT NOT NULL DEFAULT 'ticket',
            item_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            body TEXT NOT NULL,
            is_internal INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY(user_id) REFERENCES users(id))""")
        add_col(conn, "comments", "item_type TEXT NOT NULL DEFAULT 'ticket'")

        # ── comment_recipients (multi-email approvals) ───────
        c.execute("""CREATE TABLE IF NOT EXISTS comment_recipients(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            comment_id INTEGER NOT NULL,
            email TEXT NOT NULL,
            sent_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY(comment_id) REFERENCES comments(id))""")

        # ── ticket collaborators ─────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS ticket_collaborators(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            added_by INTEGER,
            added_at TEXT DEFAULT (datetime('now')),
            UNIQUE(ticket_id, user_id),
            FOREIGN KEY(ticket_id) REFERENCES tickets(id),
            FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)   



        # ── attachments ──────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS attachments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_type TEXT NOT NULL DEFAULT 'ticket',
            item_id INTEGER NOT NULL,
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            file_size INTEGER NOT NULL DEFAULT 0,
            uploaded_by INTEGER NOT NULL,
            uploaded_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY(uploaded_by) REFERENCES users(id))""")
        add_col(conn, "attachments", "file_size INTEGER NOT NULL DEFAULT 0")
        add_col(conn, "attachments", "item_type TEXT NOT NULL DEFAULT 'ticket'")

        # ── activity_log ─────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS activity_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_type TEXT NOT NULL DEFAULT 'ticket',
            item_id INTEGER NOT NULL,
            user_id INTEGER,
            action TEXT NOT NULL,
            detail TEXT,
            created_at TEXT DEFAULT (datetime('now')))""")
        add_col(conn, "activity_log", "item_type TEXT NOT NULL DEFAULT 'ticket'")

        # ── sla_settings (RENAMED to sla_config for consistency) ─────
        c.execute("""CREATE TABLE IF NOT EXISTS sla_config(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            priority TEXT UNIQUE NOT NULL,
            first_response_minutes INTEGER NOT NULL,
            resolution_minutes INTEGER NOT NULL,
            updated_by INTEGER,
            updated_at TEXT DEFAULT (datetime('now')))""")
        
        # Insert default SLA values
        for priority, fr_min, res_min in [("high", 30, 240), ("medium", 120, 480), ("low", 240, 1440)]:
            conn.execute("""
                INSERT OR IGNORE INTO sla_config(priority, first_response_minutes, resolution_minutes) 
                VALUES(?, ?, ?)
            """, (priority, fr_min, res_min))
        
        # Also maintain old sla_settings table for backward compatibility
        c.execute("""CREATE TABLE IF NOT EXISTS sla_settings(
            priority TEXT PRIMARY KEY,
            first_response_min INTEGER NOT NULL,
            resolution_min INTEGER NOT NULL,
            ack_at TEXT,
            closed_at TEXT,
            updated_by INTEGER,
            updated_at TEXT DEFAULT (datetime('now')))""")
        for row in [("high",30,240),("medium",120,480),("low",240,1440)]:
            conn.execute("INSERT OR IGNORE INTO sla_settings(priority,first_response_min,resolution_min) VALUES(?,?,?)", row)
            
        # ── system_audit_log ─────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS system_audit_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT NOT NULL,
            entity_type TEXT,
            entity_id INTEGER,
            old_value TEXT,
            new_value TEXT,
            ip TEXT,
            created_at TEXT DEFAULT (datetime('now')))""")

        # ── tasks ─────────────────────────────────────────────
        c.execute("""CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_number TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            priority TEXT NOT NULL DEFAULT 'medium',
            related_ticket_id INTEGER,
            related_request_id INTEGER,
            created_by INTEGER NOT NULL,
            assigned_to INTEGER NOT NULL,
            due_date TEXT,
            completed_at TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY(created_by) REFERENCES users(id),
            FOREIGN KEY(assigned_to) REFERENCES users(id),
            FOREIGN KEY(related_ticket_id) REFERENCES tickets(id))""")

        # ── indexes ──────────────────────────────────────────
        for sql in [
            "CREATE INDEX IF NOT EXISTS ix_tkt_status  ON tickets(status)",
            "CREATE INDEX IF NOT EXISTS ix_tkt_reporter ON tickets(reporter_id)",
            "CREATE INDEX IF NOT EXISTS ix_tkt_assigned ON tickets(assigned_to_id)",
            "CREATE INDEX IF NOT EXISTS ix_tkt_room    ON tickets(room_id)",
            "CREATE INDEX IF NOT EXISTS ix_tkt_created ON tickets(created_at)",
            "CREATE INDEX IF NOT EXISTS ix_cmt_item    ON comments(item_type, item_id)",
            "CREATE INDEX IF NOT EXISTS ix_usr_role    ON users(role)",
            "CREATE INDEX IF NOT EXISTS ix_task_assigned ON tasks(assigned_to)",
            "CREATE INDEX IF NOT EXISTS ix_task_created ON tasks(created_by)",
            "CREATE INDEX IF NOT EXISTS ix_task_status ON tasks(status)",
        ]:
            conn.execute(sql)
        conn.commit()
        
        # Create test users if none exist
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            import hashlib
            test_users = [
                ('admin', '', 'Administrator', 'system_admin', 'admin123')
            ]
            cur = conn.cursor()
            for username, email, display_name, role, password in test_users:
                cur.execute("""INSERT INTO users(username, email, display_name, role, is_active, last_sync)
                    VALUES(?,?,?,?,1,datetime('now'))""", (username, email, display_name, role))
                user_id = cur.lastrowid
                pw_hash = hashlib.sha256(password.encode()).hexdigest()
                cur.execute("INSERT INTO user_passwords(user_id, pw_hash) VALUES(?,?)", (user_id, pw_hash))
            conn.commit()
            print(f"  {len(test_users)} test accounts created")
        
        # Rooms are managed in config.yaml (not stored in database)
        print("  Rooms are managed in config.yaml (not stored in database)")
    print(f"{config.app_name} version {config.version} database ready.")
# ─── helpers ──────────────────────────────────────────────────
def _one(conn, sql, params=()):
    """Execute query and return one result as dict"""
    cursor = conn.execute(sql, params)
    row = cursor.fetchone()
    return dict(row) if row else None
    

def _rows(conn, sql, params=()):
    """Execute query and return all results as list of dicts"""
    cursor = conn.execute(sql, params)
    return [dict(row) for row in cursor.fetchall()]

# ─── UserDB ────────────────────────────────────────────────────
class UserDB:
    @staticmethod
    def get(uid):
        with get_db() as c: return _one(c,"SELECT * FROM users WHERE id=?",(uid,))
    @staticmethod
    def by_username(uname):
        with get_db() as c: return _one(c,"SELECT * FROM users WHERE username=?",(uname,))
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
        with get_db() as c:
            # ON CONFLICT ... DO UPDATE SET col=excluded.col is valid Postgres
            # syntax as-is — no change needed there, only the placeholders
            # and datetime('now') -> NOW().
            c.execute("""INSERT INTO users(username,email,display_name,role,last_sync)
                VALUES(?,?,?,?,datetime('now'))
                ON CONFLICT(username) DO UPDATE SET
                  email=excluded.email, display_name=excluded.display_name,
                  role=excluded.role, last_sync=excluded.last_sync""",
                (username,email,display_name,role))
            c.commit()
    @staticmethod
    def set_role(uid, role):
        with get_db() as c:
            c.execute("UPDATE users SET role=? WHERE id=?",(role,uid)); c.commit()
    @staticmethod
    def set_password(uid, pw_hash):
        with get_db() as c:
            c.execute("INSERT INTO user_passwords(user_id,pw_hash) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET pw_hash=excluded.pw_hash",(uid,pw_hash)); c.commit()
    @staticmethod
    def get_password_hash(uid):
        with get_db() as c:
            r = c.execute("SELECT pw_hash FROM user_passwords WHERE user_id=?",(uid,)).fetchone()
            return r["pw_hash"] if r else None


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
            placeholders = ','.join(['?'] * len(roles))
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
# ─── RoomDB ────────────────────────────────────────────────────
class RoomDB:
    @staticmethod
    def all():
        with get_db() as c: return _rows(c,"SELECT * FROM rooms ORDER BY name")
    @staticmethod
    def get(rid):
        with get_db() as c: return _one(c,"SELECT * FROM rooms WHERE id=?",(rid,))
    @staticmethod
    def create(name, building=None, floor=None):
        with get_db() as c:
            # building param ignored for backward compatibility
            c.execute("INSERT OR IGNORE INTO rooms(name,floor) VALUES(?,?)",(name,floor)); c.commit()
    @staticmethod
    def update(rid, name, floor=None):
        with get_db() as c:
            c.execute("UPDATE rooms SET name=?, floor=? WHERE id=?",(name, floor, rid))
            c.commit()
    
    @staticmethod
    def delete(rid):
        with get_db() as c:
            # The requests feature and its table are gone entirely — nothing
            # left to clear a room reference out of but tickets.
            c.execute("UPDATE tickets SET room_id=NULL WHERE room_id=?",(rid,))
            c.execute("DELETE FROM rooms WHERE id=?",(rid,))
            c.commit()

    @staticmethod
    def get_all():
        """Alias for all() - backward compatibility"""
        return RoomDB.all()

# ─── TicketDB ──────────────────────────────────────────────────
TICKET_PREFIX  = lambda: os.environ.get("TICKET_PREFIX","TKT")
REQUEST_PREFIX = lambda: os.environ.get("REQUEST_PREFIX","REQ")

class TicketDB:
    @staticmethod
    def _next_num(conn):
        n = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        return f"{TICKET_PREFIX()}-{n+1:06d}"

    @staticmethod
    def create(subject, description, reporter_id, priority='medium', category=None, 
               room_id=None, room_name=None, asset_id=None, category_data=None):
        """Create new ticket with optional category-specific data"""
        import json
        
        with get_db() as conn:
            ticket_number = TicketDB._next_num(conn)
            category_data_json = json.dumps(category_data) if category_data else '{}'
            
            cursor = conn.execute("""
                INSERT INTO tickets (
                    ticket_number, subject, description, priority, category,
                    reporter_id, room_id, room_name, asset_id, category_data,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            """, (
                ticket_number, subject, description, priority, category,
                reporter_id, room_id, room_name, asset_id, category_data_json
            ))
            
            ticket_id = cursor.lastrowid
            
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
                WHERE t.id = ?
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
            
            # Connection commits automatically when exiting the 'with' block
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
                WHERE t.id = ?
            """, (ticket_id,))
            
            if ticket:
                # Parse category_data JSON if it exists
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
        fields["updated_at"] = datetime.now().isoformat(timespec="seconds")
        sql = "UPDATE tickets SET "+", ".join(f"{k}=?" for k in fields)+" WHERE id=?"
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
        if reporter_id:      sql+=" AND reporter_id=?";           p.append(reporter_id)
        if assigned_id:      sql+=" AND assigned_to_id=?";        p.append(assigned_id)
        if status:           sql+=" AND status=?";                p.append(status)
        if room_name:          sql+=" AND room_name=?";               p.append(room_name)
        if category:         sql+=" AND t.category=?";              p.append(category)
        if unassigned_only:  sql+=" AND assigned_to_id IS NULL AND status NOT IN ('closed','resolved')"
        if assigned_only:    sql += " AND t.assigned_to_id IS NOT NULL"
        if days:             sql+=f" AND t.created_at>=datetime('now','-{int(days)} days')"
        sql+=" ORDER BY t.created_at DESC"
        with get_db() as c: return _rows(c,sql,p)
        

    @staticmethod
    def add_comment(ticket_id, user_id, body, is_internal=0, extra_emails=None):
        with get_db() as c:
            cur = c.execute("INSERT INTO comments(item_type,item_id,user_id,body,is_internal) VALUES(?,?,?,?,?)",
                            ('ticket',ticket_id,user_id,body,is_internal))
            cid = cur.lastrowid
            for em in (extra_emails or []):
                em = em.strip()
                if em: c.execute("INSERT INTO comment_recipients(comment_id,email) VALUES(?,?)",(cid,em))
            c.commit()
            return cid

    @staticmethod
    def get_comments(ticket_id):

        with get_db() as c:
            rows = _rows(c,"""SELECT cm.*, u.display_name author_name, u.email author_email
                FROM comments cm LEFT JOIN users u ON cm.user_id=u.id
                WHERE cm.item_type='ticket' AND cm.item_id=? ORDER BY cm.created_at""",(ticket_id,))

            for row in rows:
                recs = c.execute("SELECT email FROM comment_recipients WHERE comment_id=?",(row["id"],)).fetchall()
                row["extra_emails"] = [r["email"] for r in recs]
            return rows

    @staticmethod
    def add_attachment(ticket_id, original_name, stored_name, file_size, uploaded_by):
        with get_db() as c:
            c.execute("INSERT INTO attachments(item_type,item_id,original_name,stored_name,file_size,uploaded_by) VALUES(?,?,?,?,?,?)",
                      ('ticket',ticket_id,original_name,stored_name,file_size,uploaded_by)); c.commit()

    @staticmethod
    def get_attachments(ticket_id):
        with get_db() as c:
            return _rows(c,"""SELECT a.*, u.display_name uploader_name
                FROM attachments a LEFT JOIN users u ON a.uploaded_by=u.id
                WHERE a.item_type='ticket' AND a.item_id=? ORDER BY a.uploaded_at DESC""",(ticket_id,))

    @staticmethod
    def log(ticket_id, user_id, action, detail=None):
        with get_db() as c:
            c.execute("INSERT INTO activity_log(item_type,item_id,user_id,action,detail) VALUES(?,?,?,?,?)",
                      ('ticket',ticket_id,user_id,action,detail)); c.commit()

    @staticmethod
    def get_activity(ticket_id):
        with get_db() as c:
            return _rows(c, """
            SELECT a.*, u.display_name as user_name
            FROM activity_log a
            LEFT JOIN users u ON a.user_id = u.id
            WHERE a.item_type='ticket' AND a.item_id=?
            ORDER BY a.created_at DESC
        """, (ticket_id,))


    @staticmethod
    def get_comment(comment_id):
        """Get a single comment"""

        with get_db() as c:
            return _one(c,"SELECT * FROM comments WHERE id=?",(comment_id,))

    @staticmethod
    def delete_comment(comment_id):
        """Delete a comment and its recipients (admin only)"""

        with get_db() as c:
            c.execute("DELETE FROM comment_recipients WHERE comment_id=?",(comment_id,))
            c.execute("DELETE FROM comments WHERE id=?",(comment_id,))
            c.commit()
 
    @staticmethod
    def update_comment(comment_id, body):
        """Edit a comment (admin only)"""

        with get_db() as c:
            c.execute("UPDATE comments SET body=? WHERE id=?",(body,comment_id))
            c.commit()
    
    @staticmethod
    def update_with_timestamps(ticket_id, status=None, priority=None, category=None, assigned_to_id=None, 
                               ack_at=None, resolved_at=None, closed_at=None):
        """Update ticket with status, priority, assignment, and timestamps"""
        with get_db() as c:
            updates = []
            params = []
            
            if status is not None:
                updates.append("status=?")
                params.append(status)
            
            if priority is not None:
                updates.append("priority=?")
                params.append(priority)
            
            if category is not None: 
                updates.append("category = ?")
                params.append(category)
            
            if assigned_to_id is not None:
                updates.append("assigned_to_id=?")
                params.append(assigned_to_id)
            
            # Handle timestamps
            if ack_at == 'CURRENT_TIMESTAMP':
                updates.append("ack_at=datetime('now')")
            elif ack_at is not None:
                updates.append("ack_at=?")
                params.append(ack_at)
            
            if resolved_at == 'CURRENT_TIMESTAMP':
                updates.append("resolved_at=datetime('now')")
            elif resolved_at is not None:
                updates.append("resolved_at=?")
                params.append(resolved_at)
            
            if closed_at == 'CURRENT_TIMESTAMP':
                updates.append("closed_at=datetime('now')")
            elif closed_at is not None:
                updates.append("closed_at=?")
                params.append(closed_at)
            
            if not updates:
                return
            
            params.append(ticket_id)
            sql = f"UPDATE tickets SET {', '.join(updates)} WHERE id=?"
            c.execute(sql, params)
            c.commit()

    @staticmethod
    def add_collaborator(ticket_id, user_id, added_by):
            with get_db() as conn:
                conn.execute("""
                    INSERT OR IGNORE INTO ticket_collaborators (ticket_id, user_id, added_by)
                    VALUES (?, ?, ?)
                """, (ticket_id, user_id, added_by))
        
    @staticmethod
    def remove_collaborator(ticket_id, user_id):
            with get_db() as conn:
                conn.execute(
                    "DELETE FROM ticket_collaborators WHERE ticket_id = ? AND user_id = ?",
                    (ticket_id, user_id)
                )
    @staticmethod
    def get_collaborators(ticket_id):
            with get_db() as conn:
                cursor = conn.execute("""
                    SELECT tc.user_id, u.display_name, u.email
                    FROM ticket_collaborators tc
                    JOIN users u ON tc.user_id = u.id
                    WHERE tc.ticket_id = ?
                    ORDER BY u.display_name
                """, (ticket_id,))
                return [dict(r) for r in cursor.fetchall()]

    @staticmethod
    def is_collaborator(ticket_id, user_id):
            with get_db() as conn:
                row = conn.execute(
                    "SELECT 1 FROM ticket_collaborators WHERE ticket_id = ? AND user_id = ?",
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
                    WHERE t.reporter_id = ? OR tc.user_id = ?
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





        

# ─── TaskDB ────────────────────────────────────────────────────
class TaskDB:
    @staticmethod
    def _next_num(conn):
        """Generate next task number TSK-000001"""
        n = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        return f"TSK-{n+1:06d}"
    
    @staticmethod
    def create(title, description, created_by, assigned_to, 
               priority='medium', due_date=None, 
               related_ticket_id=None, related_request_id=None):
        """Create a new task"""
        with get_db() as conn:
            cur = conn.cursor()
            num = TaskDB._next_num(conn)
            cur.execute("""INSERT INTO tasks(
                task_number, title, description, status, priority,
                created_by, assigned_to, due_date, 
                related_ticket_id, related_request_id)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (num, title, description, 'pending', priority,
                 created_by, assigned_to, due_date,
                 related_ticket_id, related_request_id))
            conn.commit()
            return cur.lastrowid
    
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
                WHERE t.id=?""", (task_id,))
    
    @staticmethod
    def get_by_number(task_number):
        """Get task by number"""
        with get_db() as c:
            return _one(c, "SELECT * FROM tasks WHERE task_number=?", (task_number,))
    
    @staticmethod
    def list_my_tasks(user_id, status=None):
        """Get tasks assigned to user"""
        sql = """SELECT t.*, u.display_name creator_name,
                 tk.ticket_number
                 FROM tasks t
                 LEFT JOIN users u ON t.created_by=u.id
                 LEFT JOIN tickets tk ON t.related_ticket_id=tk.id
                 WHERE t.assigned_to=?"""
        params = [user_id]
        if status:
            sql += " AND t.status=?"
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
                 WHERE t.created_by=?"""
        params = [user_id]
        if status:
            sql += " AND t.status=?"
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
            sql += " AND t.status=?"
            params.append(status)
        sql += " ORDER BY t.created_at DESC"
        
        with get_db() as c:
            return _rows(c, sql, params)
    
    @staticmethod
    def update_status(task_id, status, user_id):
        """Update task status"""
        with get_db() as c:
            c.execute("""UPDATE tasks SET status=?, updated_at=datetime('now'),
                        completed_at=CASE WHEN ?='completed' THEN datetime('now') ELSE completed_at END
                        WHERE id=?""", (status, status, task_id))
            c.commit()
    
    @staticmethod
    def get_pending_count(user_id):
        """Get count of pending tasks for user"""
        with get_db() as c:
            return c.execute("""SELECT COUNT(*) FROM tasks 
                               WHERE assigned_to=? AND status IN ('pending','in_progress')""",
                            (user_id,)).fetchone()[0]
    
    @staticmethod
    def get_stats():
        """Get task statistics"""
        with get_db() as c:
            total = c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            pending = c.execute("SELECT COUNT(*) FROM tasks WHERE status='pending'").fetchone()[0]
            in_progress = c.execute("SELECT COUNT(*) FROM tasks WHERE status='in_progress'").fetchone()[0]
            completed = c.execute("SELECT COUNT(*) FROM tasks WHERE status='completed'").fetchone()[0]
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
                              WHERE t.related_ticket_id=?
                              ORDER BY t.created_at DESC""", (ticket_id,))
    
    @staticmethod
    def get_by_request(request_id):
        """Get all tasks for a request"""
        with get_db() as c:
            return _rows(c, """SELECT t.*, u.display_name assigned_name
                              FROM tasks t
                              LEFT JOIN users u ON t.assigned_to=u.id
                              WHERE t.related_request_id=?
                              ORDER BY t.created_at DESC""", (request_id,))
    
    @staticmethod
    def has_open_tasks_for_ticket(ticket_id):
        """Check if ticket has any open tasks"""
        with get_db() as c:
            count = c.execute("""SELECT COUNT(*) FROM tasks 
                                WHERE related_ticket_id=? 
                                AND status IN ('pending','in_progress')""", 
                             (ticket_id,)).fetchone()[0]
            return count > 0
    
    @staticmethod
    def has_open_tasks_for_request(request_id):
        """Check if request has any open tasks"""
        with get_db() as c:
            count = c.execute("""SELECT COUNT(*) FROM tasks 
                                WHERE related_request_id=? 
                                AND status IN ('pending','in_progress')""", 
                             (request_id,)).fetchone()[0]
            return count > 0
    
    @staticmethod
    def add_comment(task_id, user_id, body, is_internal=0):
        """Add comment to task"""
        with get_db() as c:
            c.execute("""INSERT INTO comments(item_type, item_id, user_id, body, is_internal)
                        VALUES('task', ?, ?, ?, ?)""",
                     (task_id, user_id, body, is_internal))
            c.commit()
    
    @staticmethod
    def get_comments(task_id):
        """Get all comments for a task"""
        with get_db() as c:
            return _rows(c, """SELECT c.*, u.display_name user_name
                               FROM comments c
                               JOIN users u ON c.user_id=u.id
                               WHERE c.item_type='task' AND c.item_id=?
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
                LIMIT ?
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
        """Get count of tasks related to requests"""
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
            # Tasks from tickets by category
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
            
            # Tasks from requests by type
            request_tasks = _rows(c, """
                SELECT 
                    COALESCE(r.request_type, 'Uncategorized') as category,
                    COUNT(*) as task_count,
                    'request' as source_type
                FROM tasks t
                LEFT JOIN requests r ON t.related_request_id = r.id
                WHERE t.related_request_id IS NOT NULL
                GROUP BY r.request_type
            """)
            
            return {
                'ticket_tasks': ticket_tasks,
                'request_tasks': request_tasks
            }
    
    @staticmethod
    def tasks_by_day(days=30):
        """Get average tasks created per day"""
        with get_db() as c:
            return _rows(c, f"""
                SELECT 
                    DATE(created_at) as date,
                    COUNT(*) as task_count
                FROM tasks
                WHERE created_at >= datetime('now', '-{int(days)} days')
                GROUP BY DATE(created_at)
                ORDER BY date ASC
            """)
            
            
            
            
            
            
#----------SlaDB Class ----------------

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
                SET first_response_minutes = ?,
                    resolution_minutes = ?,
                    updated_by = ?,
                    updated_at = datetime('now')
                WHERE priority = ?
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
                WHERE priority = ?
            """, (priority,))           
            
    # Backward compatibility alias
    @staticmethod
    def get_all():
        """Alias for all()"""
        return SlaDB.all()        
# ─── DashboardDB ───────────────────────────────────────────────

    # Backward compatibility alias
    @staticmethod
    def get_all():
        """Alias for all()"""
        return SlaDB.all()
class DashboardDB:

    @staticmethod
    def overview(entity, days):
        """Get overview metrics"""
        table = 'tickets' if entity == 'tickets' else 'requests'
        
        with get_db() as c:
            result = _one(c, f"""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('open', 'assigned', 'in_progress') THEN 1 ELSE 0 END) as open,
                    SUM(CASE WHEN status IN ('closed', 'resolved') THEN 1 ELSE 0 END) as closed,
                    SUM(CASE WHEN assigned_to_id IS NULL AND status NOT IN ('closed', 'resolved') THEN 1 ELSE 0 END) as unassigned,
                    ROUND(AVG(
                        CASE 
                            WHEN ack_at IS NOT NULL 
                            THEN (julianday(ack_at) - julianday(created_at)) * 24 
                            ELSE NULL 
                        END
                    ), 1) as avg_ack_h,
                    ROUND(AVG(
                        CASE 
                            WHEN closed_at IS NOT NULL 
                            THEN (julianday(closed_at) - julianday(created_at)) * 24 
                            ELSE NULL 
                        END
                    ), 1) as avg_close_h
                FROM {table}
                WHERE created_at >= datetime('now', '-{int(days)} days')
            """)
            
            # Handle NULL values
            if result:
                return {
                    'total': result['total'] or 0,
                    'open': result['open'] or 0,
                    'closed': result['closed'] or 0,
                    'unassigned': result['unassigned'] or 0,
                    'avg_ack_h': result['avg_ack_h'] or 0.0,
                    'avg_close_h': result['avg_close_h'] or 0.0
                }
            
            return {
                'total': 0,
                'open': 0,
                'closed': 0,
                'unassigned': 0,
                'avg_ack_h': 0.0,
                'avg_close_h': 0.0
            }


    
    @staticmethod
    def by_requester(entity="tickets", days=30):
        with get_db() as c:
            table = "requests" if entity=="requests" else "tickets"
            d  = f"datetime('now','-{int(days)} days')"
            rows = c.execute(f"""SELECT u.display_name name, COUNT(*) total,
                SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c,
                AVG(CASE WHEN t.first_response_at IS NOT NULL THEN (julianday(t.first_response_at)-julianday(t.created_at))*1440 END) avg_ack,
                AVG(CASE WHEN t.closed_at IS NOT NULL THEN (julianday(t.closed_at)-julianday(t.created_at))*1440 END) avg_close
                FROM {table} t JOIN users u ON t.reporter_id=u.id
                WHERE t.created_at>={d}
                GROUP BY t.reporter_id ORDER BY total DESC LIMIT 10""").fetchall()
            return [{"name":r["name"],"total":r["total"],"open":r["open_c"],
                     "avg_ack_h":round((r["avg_ack"] if r["avg_ack"] else 0)/60,1),
                     "avg_close_h":round((r["avg_close"] if r["avg_close"] else 0)/60,1)} for r in rows]
                     

    @staticmethod
    def by_assignee(entity="tickets", days=30):
        with get_db() as c:
            table = "requests" if entity=="requests" else "tickets"
            d  = f"datetime('now','-{int(days)} days')"
            rows = c.execute(f"""SELECT u.display_name name, COUNT(*) total,
                SUM(CASE WHEN t.status IN ('closed','resolved') THEN 1 ELSE 0 END) resolved,
                AVG(CASE WHEN t.closed_at IS NOT NULL THEN (julianday(t.closed_at)-julianday(t.created_at))*1440 END) avg_close
                FROM {table} t JOIN users u ON t.assigned_to_id=u.id
                WHERE t.created_at>={d}
                GROUP BY t.assigned_to_id ORDER BY total DESC""").fetchall()
            return [{"name":r["name"],"total":r["total"],"resolved":r["resolved"],
                     "pending":r["total"]-r["resolved"],
                     "avg_close_h":round((r["avg_close"] if r["avg_close"] else 0)/60,1)} for r in rows]

    @staticmethod
    def by_room(entity="tickets", days=30):
        with get_db() as c:
            table = "requests" if entity=="requests" else "tickets"
            d  = f"datetime('now','-{int(days)} days')"
            rows = c.execute(f"""SELECT COALESCE(t.room_name,'Unspecified') room,
                '' floor, COUNT(*) total,
                SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c
                FROM {table} t
                WHERE t.created_at>={d}
                GROUP BY t.room_name ORDER BY total DESC""").fetchall()
            return [dict(r) for r in rows]

    @staticmethod
    def by_category(entity="tickets", days=30):
        """Get counts by category"""
        with get_db() as c:
            d = f"datetime('now','-{int(days)} days')"
            
            if entity == "requests":
                rows = c.execute(f"""
                    SELECT 
                        request_type as category, 
                        COUNT(*) total,
                        SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c
                    FROM requests
                    WHERE created_at >= {d} 
                    GROUP BY request_type 
                    ORDER BY total DESC
                """).fetchall()
            else:
                
                rows = c.execute(f"""
                    SELECT 
                        category,
                        COUNT(*) total,
                        SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c
                    FROM tickets 
                    WHERE created_at >= {d}
                    GROUP BY category 
                    ORDER BY total DESC
                """).fetchall()
            
            return [dict(r) for r in rows]

    @staticmethod
    def sla_compliance(entity, days):
        """Calculate SLA compliance by priority"""
        table = 'tickets' if entity == 'tickets' else 'requests'
        
        with get_db() as c:
            # Get SLA targets from config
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
                            AND (julianday(ack_at) - julianday(created_at)) * 1440 <= ? 
                            THEN 1 ELSE 0 
                        END) as fr_met,
                        SUM(CASE 
                            WHEN closed_at IS NOT NULL 
                            AND (julianday(closed_at) - julianday(created_at)) * 1440 <= ? 
                            THEN 1 ELSE 0 
                        END) as res_met
                    FROM {table}
                    WHERE priority = ?
                    AND created_at >= datetime('now', '-{int(days)} days')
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

# ─── AnalysisDB ────────────────────────────────────────────────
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
                sql += " AND created_at >= datetime('now', ?)"
                params.append(f'-{int(days)} days')
            if category:
                sql += " AND category=?"
                params.append(category)
            sql += " GROUP BY category ORDER BY total DESC"
            return _rows(c, sql, params)
    
    @staticmethod
    def requests_by_type(req_type=None, days=None):
        """Get requests grouped by request type"""
        with get_db() as c:
            sql = """SELECT 
                        request_type as type,
                        COUNT(*) as total,
                        SUM(CASE WHEN status='open' THEN 1 ELSE 0 END) as open,
                        SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) as in_progress,
                        SUM(CASE WHEN status='resolved' THEN 1 ELSE 0 END) as resolved,
                        SUM(CASE WHEN status='closed' THEN 1 ELSE 0 END) as closed
                     FROM requests WHERE 1=1"""
            params = []
            if days:
                sql += " AND created_at >= datetime('now', ?)"
                params.append(f'-{int(days)} days')
            if req_type:
                sql += " AND request_type=?"
                params.append(req_type)
            sql += " GROUP BY request_type ORDER BY total DESC"
            return _rows(c, sql, params)
    
    @staticmethod
    def by_room(entity='tickets', days=None):
        """Get tickets/requests by room"""
        with get_db() as c:
            table = 'requests' if entity == 'requests' else 'tickets'
            sql = f"""SELECT 
                        COALESCE(room_name, 'No Room') as room,
                        COUNT(*) as total,
                        SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM {table} WHERE 1=1"""
            params = []
            if days:
                sql += " AND created_at >= datetime('now', ?)"
                params.append(f'-{int(days)} days')
            sql += " GROUP BY room_name ORDER BY total DESC"
            return _rows(c, sql, params)
    
    @staticmethod
    def by_requester(entity='tickets', days=None):
        """Get tickets/requests by requester"""
        with get_db() as c:
            table = 'requests' if entity == 'requests' else 'tickets'
            sql = f"""SELECT 
                        u.display_name as requester,
                        COUNT(*) as total,
                        SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM {table} t
                     JOIN users u ON t.reporter_id = u.id
                     WHERE 1=1"""
            params = []
            if days:
                sql += " AND t.created_at >= datetime('now', ?)"
                params.append(f'-{int(days)} days')
            sql += " GROUP BY t.reporter_id ORDER BY total DESC LIMIT 20"
            return _rows(c, sql, params)
    
    @staticmethod
    def by_assignee(entity='tickets', days=None):
        """Get tickets/requests by assignee"""
        with get_db() as c:
            table = 'requests' if entity == 'requests' else 'tickets'
            sql = f"""SELECT 
                        COALESCE(u.display_name, 'Unassigned') as assignee,
                        COUNT(*) as total,
                        SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM {table} t
                     LEFT JOIN users u ON t.assigned_to_id = u.id
                     WHERE 1=1"""
            params = []
            if days:
                sql += " AND t.created_at >= datetime('now', ?)"
                params.append(f'-{int(days)} days')
            sql += " GROUP BY t.assigned_to_id ORDER BY total DESC"
            return _rows(c, sql, params)
    
    @staticmethod
    def by_priority(entity='tickets', days=None):
        """Get tickets/requests by priority"""
        with get_db() as c:
            table = 'requests' if entity == 'requests' else 'tickets'
            sql = f"""SELECT 
                        priority,
                        COUNT(*) as total,
                        SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) as open
                     FROM {table} WHERE 1=1"""
            params = []
            if days:
                sql += " AND created_at >= datetime('now', ?)"
                params.append(f'-{int(days)} days')
            sql += " GROUP BY priority ORDER BY CASE priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"
            return _rows(c, sql, params)

    @staticmethod
    def by_status(entity='tickets', days=None):
        """Get tickets/requests by status"""
        with get_db() as c:
            table = 'requests' if entity == 'requests' else 'tickets'
            sql = f"""SELECT 
                        status,
                        COUNT(*) as total
                     FROM {table} WHERE 1=1"""
            params = []
            if days:
                sql += " AND created_at >= datetime('now', ?)"
                params.append(f'-{int(days)} days')
            sql += " GROUP BY status ORDER BY CASE status WHEN 'open' THEN 1 WHEN 'in_progress' THEN 2 WHEN 'resolved' THEN 3 ELSE 4 END"
            return _rows(c, sql, params)
    @staticmethod
    def tickets_trend(days=30):
        """Get daily ticket count trend"""
        with get_db() as c:
            return _rows(c, f"""
                SELECT 
                    DATE(created_at) as date,
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('open', 'assigned', 'in_progress') THEN 1 ELSE 0 END) as open_count,
                    SUM(CASE WHEN status IN ('closed', 'resolved') THEN 1 ELSE 0 END) as closed_count
                FROM tickets
                WHERE created_at >= datetime('now', '-{int(days)} days')
                GROUP BY DATE(created_at)
                ORDER BY date ASC
            """)
    
    @staticmethod
    def requests_trend(days=30):
        """Get daily request count trend"""
        with get_db() as c:
            return _rows(c, f"""
                SELECT 
                    DATE(created_at) as date,
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('open', 'assigned', 'in_progress') THEN 1 ELSE 0 END) as open_count,
                    SUM(CASE WHEN status IN ('closed', 'resolved') THEN 1 ELSE 0 END) as closed_count
                FROM requests
                WHERE created_at >= datetime('now', '-{int(days)} days')
                GROUP BY DATE(created_at)
                ORDER BY date ASC
            """)

    @staticmethod
    def tasks_by_status(days=None):
        """Get task count by status"""
        with get_db() as c:
            if days:
                return _rows(c, f"""
                    SELECT status, COUNT(*) as total
                    FROM tasks
                    WHERE created_at >= datetime('now', '-{int(days)} days')
                    GROUP BY status
                    ORDER BY total DESC
                """)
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
                return _rows(c, f"""
                    SELECT priority, COUNT(*) as total
                    FROM tasks
                    WHERE created_at >= datetime('now', '-{int(days)} days')
                    GROUP BY priority
                    ORDER BY total DESC
                """)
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
                return _rows(c, f"""
                    SELECT u.display_name as assignee, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.assigned_to = u.id
                    WHERE t.created_at >= datetime('now', '-{int(days)} days')
                    GROUP BY t.assigned_to
                    ORDER BY total DESC
                """)
            else:
                return _rows(c, """
                    SELECT u.display_name as assignee, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.assigned_to = u.id
                    GROUP BY t.assigned_to
                    ORDER BY total DESC
                """)
    
    @staticmethod
    def tasks_by_creator(days=None):
        """Get task count by creator"""
        with get_db() as c:
            if days:
                return _rows(c, f"""
                    SELECT u.display_name as creator, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.created_by = u.id
                    WHERE t.created_at >= datetime('now', '-{int(days)} days')
                    GROUP BY t.created_by
                    ORDER BY total DESC
                """)
            else:
                return _rows(c, """
                    SELECT u.display_name as creator, COUNT(*) as total
                    FROM tasks t
                    LEFT JOIN users u ON t.created_by = u.id
                    GROUP BY t.created_by
                    ORDER BY total DESC
                """)
