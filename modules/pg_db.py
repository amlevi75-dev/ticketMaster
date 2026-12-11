"""
Postgres connection layer.

Built to be as close to a drop-in replacement for the existing sqlite3-based
get_db() as the two databases allow — the point is to keep the change to
every individual query file as small as possible: placeholder style
(? -> %s) and any SQLite-only functions, not the entire calling convention.

Config shape matches the same db: block convention used for this same
migration on another internal tool (Kairos) — discrete host/port/name/user/
password/sslmode/pool_min/pool_max, not a single DSN string, so config.yaml
looks the same across every internal app rather than TicketMaster being the
one exception.

Two real differences this shim exists specifically to paper over:

1. sqlite3.Connection has `.execute()` directly on the connection object —
   that's a convenience method SQLite's driver provides. psycopg2 connections
   do not; you need a cursor first. Every existing call site in this codebase
   does `with get_db() as c: c.execute(...)` — the shim below gives the
   connection object that same `.execute()` method, backed by a cursor it
   manages internally, so that calling pattern keeps working unchanged.

2. Row access. The existing code reads results as dicts — row["username"],
   not row[2] — which SQLite gets from `conn.row_factory = sqlite3.Row`.
   psycopg2's equivalent is a RealDictCursor. Set once, here, so every
   existing `row["column"]` access downstream keeps working unchanged too.

ASSUMPTION TO VERIFY against the real database.py once it's available: this
auto-commits on a clean exit from the `with` block, and rolls back on an
exception — matching what a sqlite3-based get_db() context manager almost
always does. If the real one instead expects callers to commit explicitly,
that's harmless here — committing an already-committed transaction is a
no-op — but if the real behavior is different in some other way, this needs
adjusting to match it exactly, not the other way around.

FOUR THINGS A REAL POSTGRES MIGRATION ON ANOTHER INTERNAL TOOL ACTUALLY HIT —
worth testing for deliberately here rather than discovering the hard way,
since none of these show up by reading code, only by running it against a
real server:

  - Week-number grouping disagrees between engines. SQLite's strftime('%W',...)
    and Postgres's ISO week (EXTRACT(WEEK FROM ...) / to_char(..., 'IW')) can
    land a date in a different week number for the same date — a weekly
    trend chart quietly shifts by one week. team_stats.py's tickets_trend/
    tasks_trend group by date(created_at), not by week, so this may not
    apply here — but check anything that does bucket by week before trusting
    it.
  - TIMESTAMP columns come back as native datetime objects from psycopg2,
    not strings. Any code that does something like
    datetime.fromisoformat(row["created_at"]) will break the moment that
    column is a real TIMESTAMP instead of TEXT — worth grepping for
    fromisoformat/strptime against any column this migration converts.
  - Postgres's GROUP BY is stricter than SQLite's: every selected column that
    isn't aggregated must appear in the GROUP BY clause, or Postgres refuses
    the query outright. SQLite tolerates the sloppy version silently.
    team_stats.py has several GROUP BY queries worth checking against this
    once they're actually run against Postgres.
  - NULL comparison: `!=` never matches a NULL in standard SQL (including
    Postgres), the way SQLite's looser NULL handling sometimes lets slide.
    Anywhere this codebase compares a nullable column with != — assignee or
    collaborator checks are the likely spot — needs IS DISTINCT FROM instead.

None of these are guesses; they're what actually broke, for real, running
this exact kind of migration once already.
"""
import contextlib
import logging

import psycopg2
import psycopg2.extras
import psycopg2.pool

from modules.config import config

log = logging.getLogger(__name__)

_pool = None


def init_pool():
    """
    Call once at startup, e.g. from main.py:

        from modules.pg_db import init_pool
        init_pool()

    Reads connection settings from config.postgres (the db: block in
    config.yaml) rather than taking a DSN — matches the discrete-fields
    convention already used for this migration on another internal tool.

    A pool, not a fresh connection per request: opening a new TCP connection
    to Postgres for every single query (which is roughly what the old
    sqlite3.connect()-per-call pattern did, harmlessly, for a local file) is
    real per-request latency against a network database, and would quickly
    exhaust Postgres's own connection limit under concurrent staff use.
    """
    global _pool
    pg = config.postgres
    _pool = psycopg2.pool.ThreadedConnectionPool(
        pg.get("pool_min", 2),
        pg.get("pool_max", 10),
        host=pg.get("host", "localhost"),
        port=pg.get("port", 5432),
        dbname=pg.get("name"),
        user=pg.get("user"),
        password=pg.get("password", ""),
        sslmode=pg.get("sslmode", "prefer"),
    )
    log.info(
        "Postgres connection pool initialised (host=%s, db=%s, pool=%d-%d)",
        pg.get("host", "localhost"), pg.get("name"),
        pg.get("pool_min", 2), pg.get("pool_max", 10),
    )


class _ConnShim:
    """Wraps a psycopg2 connection so it behaves like the sqlite3.Connection
    the rest of the codebase was written against — see module docstring."""

    def __init__(self, conn):
        self._conn = conn
        self._cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    def execute(self, sql, params=None):
        # sqlite3 accepts a bare positional tuple/list or nothing; psycopg2
        # wants None explicitly for "no parameters", not an empty tuple in
        # every case, so this normalises rather than assuming callers changed.
        self._cursor.execute(sql, params if params is not None else None)
        return self._cursor

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def cursor(self, *args, **kwargs):
        return self._conn.cursor(*args, **kwargs)

    def __getattr__(self, name):
        # Anything not explicitly wrapped above (rare) falls through to the
        # real connection, so an unusual call site doesn't silently break.
        return getattr(self._conn, name)


@contextlib.contextmanager
def get_db():
    """
    Drop-in replacement for the existing get_db(): `with get_db() as c:
    c.execute(...)` keeps working exactly as it does today against SQLite.

    Requires init_pool() to have been called at startup.
    """
    if _pool is None:
        raise RuntimeError(
            "Postgres pool not initialised — call pg_db.init_pool(dsn) at startup"
        )

    conn = _pool.getconn()
    try:
        shim = _ConnShim(conn)
        yield shim
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _pool.putconn(conn)


def returning_id(cursor_result) -> int:
    """
    Postgres has no cursor.lastrowid (that's SQLite-only). The equivalent is
    INSERT ... RETURNING id, fetched here.

    Every INSERT that currently reads cursor.lastrowid needs its SQL changed
    to end with "RETURNING id", then:

        cur = c.execute("INSERT INTO tasks (...) VALUES (...) RETURNING id", params)
        task_id = returning_id(cur)

    instead of the old:

        c.execute("INSERT INTO tasks (...) VALUES (...)", params)
        task_id = cur.lastrowid
    """
    row = cursor_result.fetchone()
    return row["id"] if row else None
