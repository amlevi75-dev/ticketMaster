"""
Team-scoped statistics for the dashboard and analysis screens.

These are the DashboardDB / AnalysisDB queries with one addition: an optional
team filter. They live here, in their own module, so database.py — which
half the application imports — never has to be touched or re-merged.

Every function takes team=None, meaning "all teams" (what admins see).
A team id narrows every count, average, and trend to that team's rows.

POSTGRES CONVERSION NOTE: this file was originally missed entirely when
database.py's seven classes were converted — it's a separate module, not
part of database.py, and it's the one actually powering the live dashboard
and analysis API. Converting database.py's own (unused) DashboardDB/
AnalysisDB classes and never touching this one meant the real, live code
path was still 100% SQLite. Caught only by an actual dashboard request
against real Postgres — exactly the kind of gap only real testing surfaces,
not a mock.
"""

from modules.database import get_db, SlaDB


def _team_clause(team, alias=""):
    """SQL fragment + params for an optional team filter."""
    if not team:
        return "", []
    col = f"{alias}.team" if alias else "team"
    return f" AND {col} = %s", [team]


def _rows(c, sql, params=()):
    return [dict(r) for r in c.execute(sql, params).fetchall()]


def _one(c, sql, params=()):
    r = c.execute(sql, params).fetchone()
    return dict(r) if r else None


# ── Dashboard ────────────────────────────────────────────────────────────

def overview(team, days):
    tc, tp = _team_clause(team)
    with get_db() as c:
        # julianday(a)-julianday(b))*24 -> hours has no Postgres equivalent;
        # EXTRACT(EPOCH FROM interval)/3600 is the real thing. ROUND(...,1)
        # then needs an explicit ::numeric cast — Postgres's two-argument
        # ROUND only accepts numeric, not the double precision AVG()
        # produces here (SQLite's ROUND doesn't care about type at all, so
        # this ran fine there and fails outright against real Postgres
        # without the cast). datetime('now','-'||?||' days') -> NOW() -
        # INTERVAL '1 day' * %s: a unit interval multiplied by a plain
        # numeric parameter, properly parameterized rather than built as a
        # string.
        r = _one(c, f"""
            SELECT COUNT(*) total,
                SUM(CASE WHEN status IN ('open','assigned','in_progress','on_hold','pending') THEN 1 ELSE 0 END) open,
                SUM(CASE WHEN status IN ('closed','resolved') THEN 1 ELSE 0 END) closed,
                SUM(CASE WHEN assigned_to_id IS NULL AND status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) unassigned,
                ROUND(AVG(CASE WHEN ack_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (ack_at::timestamp-created_at::timestamp))/3600 END)::numeric, 1) avg_ack_h,
                ROUND(AVG(CASE WHEN closed_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (closed_at::timestamp-created_at::timestamp))/3600 END)::numeric, 1) avg_close_h
            FROM tickets
            WHERE created_at::timestamp >= NOW() - INTERVAL '1 day' * %s{tc}
        """, [int(days), *tp])

    r = r or {}
    return {
        "total": r.get("total") or 0,
        "open": r.get("open") or 0,
        "closed": r.get("closed") or 0,
        "unassigned": r.get("unassigned") or 0,
        "avg_ack_h": float(r.get("avg_ack_h") or 0.0),
        "avg_close_h": float(r.get("avg_close_h") or 0.0),
    }


def by_requester(team, days):
    tc, tp = _team_clause(team, "t")
    with get_db() as c:
        rows = _rows(c, f"""
            SELECT u.display_name name, COUNT(*) total,
                SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c,
                AVG(CASE WHEN t.first_response_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (t.first_response_at::timestamp-t.created_at::timestamp))/60 END) avg_ack,
                AVG(CASE WHEN t.closed_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (t.closed_at::timestamp-t.created_at::timestamp))/60 END) avg_close
            FROM tickets t JOIN users u ON t.reporter_id = u.id
            WHERE t.created_at::timestamp >= NOW() - INTERVAL '1 day' * %s{tc}
            GROUP BY t.reporter_id, u.display_name ORDER BY total DESC LIMIT 10
        """, [int(days), *tp])
    return [{
        "name": r["name"], "total": r["total"], "open": r["open_c"],
        "avg_ack_h": round(float(r["avg_ack"] or 0) / 60, 1),
        "avg_close_h": round(float(r["avg_close"] or 0) / 60, 1),
    } for r in rows]


def by_assignee(team, days):
    tc, tp = _team_clause(team, "t")
    with get_db() as c:
        rows = _rows(c, f"""
            SELECT u.display_name name, COUNT(*) total,
                SUM(CASE WHEN t.status IN ('closed','resolved') THEN 1 ELSE 0 END) resolved,
                AVG(CASE WHEN t.closed_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (t.closed_at::timestamp-t.created_at::timestamp))/60 END) avg_close
            FROM tickets t JOIN users u ON t.assigned_to_id = u.id
            WHERE t.created_at::timestamp >= NOW() - INTERVAL '1 day' * %s{tc}
            GROUP BY t.assigned_to_id, u.display_name ORDER BY total DESC
        """, [int(days), *tp])
    return [{
        "name": r["name"], "total": r["total"], "resolved": r["resolved"],
        "pending": r["total"] - r["resolved"],
        "avg_close_h": round(float(r["avg_close"] or 0) / 60, 1),
    } for r in rows]


def by_room(team, days):
    tc, tp = _team_clause(team, "t")
    with get_db() as c:
        return _rows(c, f"""
            SELECT COALESCE(t.room_name,'Unspecified') room, '' floor, COUNT(*) total,
                SUM(CASE WHEN t.status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c
            FROM tickets t
            WHERE t.created_at::timestamp >= NOW() - INTERVAL '1 day' * %s{tc}
            GROUP BY t.room_name ORDER BY total DESC
        """, [int(days), *tp])


def by_category(team, days):
    tc, tp = _team_clause(team)
    with get_db() as c:
        return _rows(c, f"""
            SELECT category, COUNT(*) total,
                SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_c
            FROM tickets
            WHERE created_at::timestamp >= NOW() - INTERVAL '1 day' * %s{tc}
            GROUP BY category ORDER BY total DESC
        """, [int(days), *tp])


def sla_compliance(team, days):
    """Per-priority SLA compliance. Targets are still global (SlaDB) — only the
    measured population is team-scoped. Per-team targets are a schema change
    for another day."""
    tc, tp = _team_clause(team)
    result = {}
    with get_db() as c:
        for sla in SlaDB.all():
            stats = _one(c, f"""
                SELECT COUNT(*) total,
                    SUM(CASE WHEN ack_at IS NOT NULL
                        AND EXTRACT(EPOCH FROM (ack_at::timestamp-created_at::timestamp))/60 <= %s
                        THEN 1 ELSE 0 END) fr_met,
                    SUM(CASE WHEN closed_at IS NOT NULL
                        AND EXTRACT(EPOCH FROM (closed_at::timestamp-created_at::timestamp))/60 <= %s
                        THEN 1 ELSE 0 END) res_met
                FROM tickets
                WHERE priority = %s
                AND created_at::timestamp >= NOW() - INTERVAL '1 day' * %s{tc}
            """, [sla["first_response_minutes"], sla["resolution_minutes"],
                  sla["priority"], int(days), *tp])

            total = (stats or {}).get("total") or 0
            result[sla["priority"]] = {
                "fr_target": sla["first_response_minutes"],
                "res_target": sla["resolution_minutes"],
                "fr_pct": round(stats["fr_met"] / total * 100) if total else 0,
                "res_pct": round(stats["res_met"] / total * 100) if total else 0,
            }
    return result


def task_stats(team):
    tc, tp = _team_clause(team)
    with get_db() as c:
        r = _one(c, f"""
            SELECT COUNT(*) total,
                SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) pending,
                SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) in_progress,
                SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) completed
            FROM tasks WHERE 1=1{tc}
        """, tp)
    r = r or {}
    return {
        "total": r.get("total") or 0,
        "pending": r.get("pending") or 0,
        "in_progress": r.get("in_progress") or 0,
        "completed": r.get("completed") or 0,
    }


# ── Analysis breakdowns ──────────────────────────────────────────────────

def _window(days):
    """Optional time-window fragment; days=None means all time."""
    if days is None:
        return "", []
    return " AND created_at::timestamp >= NOW() - INTERVAL '1 day' * %s", [int(days)]


def tickets_by_type(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        return _rows(c, f"""
            SELECT COALESCE(category,'Uncategorized') type, COUNT(*) total
            FROM tickets WHERE 1=1{wc}{tc}
            GROUP BY category ORDER BY total DESC
        """, [*wp, *tp])


def a_by_room(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        return _rows(c, f"""
            SELECT COALESCE(room_name,'No Room') room, COUNT(*) total
            FROM tickets WHERE 1=1{wc}{tc}
            GROUP BY room_name ORDER BY total DESC
        """, [*wp, *tp])


def a_by_requester(team, days):
    tc, tp = _team_clause(team, "t")
    wc, wp = _window(days)
    wc = wc.replace("created_at", "t.created_at")
    with get_db() as c:
        return _rows(c, f"""
            SELECT u.display_name requester, COUNT(*) total
            FROM tickets t JOIN users u ON t.reporter_id = u.id
            WHERE 1=1{wc}{tc}
            GROUP BY t.reporter_id, u.display_name ORDER BY total DESC LIMIT 20
        """, [*wp, *tp])


def a_by_assignee(team, days):
    tc, tp = _team_clause(team, "t")
    wc, wp = _window(days)
    wc = wc.replace("created_at", "t.created_at")
    with get_db() as c:
        return _rows(c, f"""
            SELECT COALESCE(u.display_name,'Unassigned') assignee, COUNT(*) total
            FROM tickets t LEFT JOIN users u ON t.assigned_to_id = u.id
            WHERE 1=1{wc}{tc}
            GROUP BY t.assigned_to_id, u.display_name ORDER BY total DESC
        """, [*wp, *tp])


# ── Performance metrics (pending time excluded) ─────────────────────────────
#
# "Resolution" is COALESCE(resolved_at, closed_at). Durations are in minutes and
# subtract the ticket's accumulated pending time so time spent waiting on the
# user never counts against SLA / MTTR / handling time.

def _resolution_adj_min(alias="t"):
    a = alias
    return (
        f"AVG(CASE WHEN COALESCE({a}.resolved_at,{a}.closed_at) IS NOT NULL THEN "
        f"GREATEST(EXTRACT(EPOCH FROM (COALESCE({a}.resolved_at,{a}.closed_at)::timestamp "
        f"- {a}.created_at::timestamp))/60.0 - COALESCE({a}.pending_seconds,0)/60.0, 0) END)"
    )


def _mttr(team, days, group_sql, label_col, join_sql, alias="t", cap_join_null=False):
    tc, tp = _team_clause(team, alias)
    wc, wp = _window(days)
    wc = wc.replace("created_at", f"{alias}.created_at")
    with get_db() as c:
        return _rows(c, f"""
            SELECT {label_col} label,
                   ROUND({_resolution_adj_min(alias)}::numeric, 1) total,
                   COUNT(*) tickets
            FROM tickets {alias} {join_sql}
            WHERE COALESCE({alias}.resolved_at,{alias}.closed_at) IS NOT NULL{wc}{tc}
            GROUP BY {group_sql}
            ORDER BY total DESC NULLS LAST
        """, [*wp, *tp])


def mttr_by_reporter(team, days):
    return _mttr(team, days,
                 group_sql="t.reporter_id, u.display_name",
                 label_col="COALESCE(u.display_name,'Unknown')",
                 join_sql="JOIN users u ON t.reporter_id = u.id")


def mttr_by_assignee(team, days):
    return _mttr(team, days,
                 group_sql="t.assigned_to_id, u.display_name",
                 label_col="COALESCE(u.display_name,'Unassigned')",
                 join_sql="LEFT JOIN users u ON t.assigned_to_id = u.id")


def mttr_by_department(team, days):
    return _mttr(team, days,
                 group_sql="t.department",
                 label_col="COALESCE(t.department,'No Department')",
                 join_sql="")


def technician_scorecard(team, days):
    """Per-technician: first response time, tickets assigned, tickets resolved,
    average handling time (first touch -> resolution, minus pending). Minutes."""
    tc, tp = _team_clause(team, "t")
    wc, wp = _window(days)
    wc = wc.replace("created_at", "t.created_at")
    with get_db() as c:
        rows = _rows(c, f"""
            SELECT u.display_name name,
                COUNT(*) assigned,
                SUM(CASE WHEN t.status IN ('resolved','closed') THEN 1 ELSE 0 END) resolved,
                AVG(CASE WHEN COALESCE(t.first_response_at,t.ack_at) IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (COALESCE(t.first_response_at,t.ack_at)::timestamp
                         - t.created_at::timestamp))/60.0 END) frt_min,
                AVG(CASE WHEN COALESCE(t.resolved_at,t.closed_at) IS NOT NULL
                    THEN GREATEST(EXTRACT(EPOCH FROM (COALESCE(t.resolved_at,t.closed_at)::timestamp
                         - COALESCE(t.first_response_at,t.ack_at,t.created_at)::timestamp))/60.0
                         - COALESCE(t.pending_seconds,0)/60.0, 0) END) aht_min
            FROM tickets t JOIN users u ON t.assigned_to_id = u.id
            WHERE 1=1{wc}{tc}
            GROUP BY t.assigned_to_id, u.display_name
            ORDER BY resolved DESC, assigned DESC
        """, [*wp, *tp])
    return [{
        "name": r["name"],
        "assigned": r["assigned"],
        "resolved": r["resolved"],
        "frt_min": round(float(r["frt_min"] or 0), 1),
        "aht_min": round(float(r["aht_min"] or 0), 1),
    } for r in rows]


def tickets_heatmap(team, days):
    """Ticket volume by day-of-week (0=Sun..6=Sat) and hour-of-day, from
    created_at — for the Analysis heatmap."""
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        # "hour" is quoted — a bare `hour` alias is a syntax error in Postgres.
        return _rows(c, f"""
            SELECT EXTRACT(DOW  FROM created_at::timestamp)::int dow,
                   EXTRACT(HOUR FROM created_at::timestamp)::int "hour",
                   COUNT(*) n
            FROM tickets WHERE 1=1{wc}{tc}
            GROUP BY 1, 2
        """, [*wp, *tp])


def ops_overview(team):
    """Current-state operational tiles: open backlog, overdue (past SLA
    resolution target with pending time excluded), and pending-on-user."""
    tc, tp = _team_clause(team)
    with get_db() as c:
        row = _one(c, f"""
            SELECT
              SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) backlog,
              SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) pending_user
            FROM tickets WHERE 1=1{tc}
        """, tp)

        overdue = 0
        for sla in SlaDB.all():
            r = _one(c, f"""
                SELECT COUNT(*) n FROM tickets
                WHERE status NOT IN ('closed','resolved') AND priority = %s
                AND (EXTRACT(EPOCH FROM (NOW() - created_at::timestamp))
                     - (COALESCE(pending_seconds,0)
                        + CASE WHEN status='pending' AND pending_since IS NOT NULL
                               THEN EXTRACT(EPOCH FROM (NOW() - pending_since::timestamp)) ELSE 0 END)
                    ) > %s{tc}
            """, [sla["priority"], sla["resolution_minutes"] * 60, *tp])
            overdue += (r or {}).get("n", 0) or 0

    r = row or {}
    return {
        "open_backlog": r.get("backlog") or 0,
        "overdue": overdue,
        "pending_on_user": r.get("pending_user") or 0,
    }


def a_by_department(team, days):
    # department is a plain TEXT column on tickets (a controlled vocabulary,
    # validated against the departments table on create), so this is the same
    # single-table GROUP BY as tickets_by_type / a_by_room. NULL departments
    # (older tickets) group under one "No Department" bucket.
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        return _rows(c, f"""
            SELECT COALESCE(department,'No Department') department, COUNT(*) total
            FROM tickets WHERE 1=1{wc}{tc}
            GROUP BY department ORDER BY total DESC
        """, [*wp, *tp])


def a_by_priority(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        return _rows(c, f"""
            SELECT priority, COUNT(*) total
            FROM tickets WHERE 1=1{wc}{tc}
            GROUP BY priority
            ORDER BY CASE priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END
        """, [*wp, *tp])


def a_by_status(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        return _rows(c, f"""
            SELECT status, COUNT(*) total
            FROM tickets WHERE 1=1{wc}{tc}
            GROUP BY status ORDER BY total DESC
        """, [*wp, *tp])


# Task breakdowns for entity=tasks

def tasks_by_status(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        return _rows(c, f"""
            SELECT status, COUNT(*) total FROM tasks WHERE 1=1{wc}{tc}
            GROUP BY status ORDER BY total DESC
        """, [*wp, *tp])


def tasks_by_priority(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days)
    with get_db() as c:
        return _rows(c, f"""
            SELECT priority, COUNT(*) total FROM tasks WHERE 1=1{wc}{tc}
            GROUP BY priority
            ORDER BY CASE priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END
        """, [*wp, *tp])


def tasks_by_assignee(team, days):
    tc, tp = _team_clause(team, "t")
    wc, wp = _window(days)
    wc = wc.replace("created_at", "t.created_at")
    with get_db() as c:
        return _rows(c, f"""
            SELECT COALESCE(u.display_name,'Unassigned') assignee, COUNT(*) total
            FROM tasks t LEFT JOIN users u ON t.assigned_to = u.id
            WHERE 1=1{wc}{tc}
            GROUP BY t.assigned_to, u.display_name ORDER BY total DESC
        """, [*wp, *tp])


def tasks_by_creator(team, days):
    tc, tp = _team_clause(team, "t")
    wc, wp = _window(days)
    wc = wc.replace("created_at", "t.created_at")
    with get_db() as c:
        return _rows(c, f"""
            SELECT u.display_name creator, COUNT(*) total
            FROM tasks t JOIN users u ON t.created_by = u.id
            WHERE 1=1{wc}{tc}
            GROUP BY t.created_by, u.display_name ORDER BY total DESC
        """, [*wp, *tp])


def tasks_by_source_category(team, days=None):
    """
    Task counts grouped by the category of the ticket they came from.

    The DashboardDB version takes no team argument, so on the analysis page it
    was the one panel still counting every team's tasks regardless of who was
    looking. Requests are deprecated, so only the ticket side is returned.
    """
    tc, tp = _team_clause(team, "t")
    wc, wp = _window(days)
    wc = wc.replace("created_at", "t.created_at")

    with get_db() as c:
        ticket_tasks = _rows(c, f"""
            SELECT COALESCE(tk.category, 'Uncategorized') category,
                   COUNT(*) task_count,
                   'ticket' source_type
            FROM tasks t
            LEFT JOIN tickets tk ON t.related_ticket_id = tk.id
            WHERE t.related_ticket_id IS NOT NULL{wc}{tc}
            GROUP BY tk.category
            ORDER BY task_count DESC
        """, [*wp, *tp])

    return {"ticket_tasks": ticket_tasks, "request_tasks": []}


# ── Trends ───────────────────────────────────────────────────────────────

def tickets_trend(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days if days is not None else 365)
    with get_db() as c:
        return _rows(c, f"""
            SELECT date(created_at::timestamp) date, COUNT(*) total,
                SUM(CASE WHEN status NOT IN ('closed','resolved') THEN 1 ELSE 0 END) open_count
            FROM tickets WHERE 1=1{wc}{tc}
            GROUP BY date(created_at::timestamp) ORDER BY date
        """, [*wp, *tp])


def tasks_trend(team, days):
    tc, tp = _team_clause(team)
    wc, wp = _window(days if days is not None else 365)
    with get_db() as c:
        return _rows(c, f"""
            SELECT date(created_at::timestamp) date, COUNT(*) task_count
            FROM tasks WHERE 1=1{wc}{tc}
            GROUP BY date(created_at::timestamp) ORDER BY date
        """, [*wp, *tp])
