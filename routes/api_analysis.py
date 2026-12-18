"""
JSON API — analysis.

Same entity / view / days logic as the Jinja route, and the same AnalysisDB
calls. The one difference: chart labels and values are built here rather than
being JSON-dumped into a template, so the client gets structured data instead
of two parallel arrays it has to zip back together.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Request

from modules import team_stats
from utils.auth import require_it
from utils.teams import all_teams, visible_team_filter

router = APIRouter(prefix="/api/v1", tags=["api-analysis"])

# Which views make sense for which entity. The Jinja template hides the
# irrelevant options; the client needs the same information to do that.
VIEWS = {
    "tickets": ["status", "priority", "type", "department", "room", "requester", "assignee",
                "mttr_assignee", "mttr_reporter", "mttr_department"],
    "tasks": ["status", "priority", "assignee", "creator"],
}


def _fetch(entity: str, view: str, days: Optional[int], team: Optional[str]) -> list:
    """Pull the rows for one entity/view pair, scoped to a team."""
    if entity == "tasks":
        return {
            "status": lambda: team_stats.tasks_by_status(team, days),
            "priority": lambda: team_stats.tasks_by_priority(team, days),
            "assignee": lambda: team_stats.tasks_by_assignee(team, days),
            "creator": lambda: team_stats.tasks_by_creator(team, days),
        }.get(view, list)()

    return {
        "type": lambda: team_stats.tickets_by_type(team, days),
        "department": lambda: team_stats.a_by_department(team, days),
        "room": lambda: team_stats.a_by_room(team, days),
        "requester": lambda: team_stats.a_by_requester(team, days),
        "assignee": lambda: team_stats.a_by_assignee(team, days),
        "priority": lambda: team_stats.a_by_priority(team, days),
        "status": lambda: team_stats.a_by_status(team, days),
        "mttr_assignee": lambda: team_stats.mttr_by_assignee(team, days),
        "mttr_reporter": lambda: team_stats.mttr_by_reporter(team, days),
        "mttr_department": lambda: team_stats.mttr_by_department(team, days),
    }.get(view, list)()


def _label(row: dict, view: str) -> str:
    """The display name for a row, whichever column the view keyed on."""
    if view == "status":
        return (row.get("status") or "unknown").replace("_", " ").title()
    if view == "priority":
        return (row.get("priority") or "unknown").title()
    if view == "type":
        return row.get("type") or "Unknown"
    if view == "department":
        return row.get("department") or "No Department"
    if view.startswith("mttr_"):
        return row.get("label") or "—"
    return row.get(view) or "Unassigned"


@router.get("/analysis")
async def analysis(
    request: Request,
    entity: str = "tickets",
    view: str = "status",
    days: str = "30",
    user: dict = Depends(require_it),
):
    """Analysis data, scoped to the viewer's team."""
    days_int = int(days) if days and days != "all" else None
    team = visible_team_filter(user, request.query_params.get("team", ""))

    # Guard against a view that does not apply to the entity — switching from
    # tickets to tasks while "room" is selected would otherwise return nothing
    # with no explanation.
    if view not in VIEWS.get(entity, []):
        view = "status"

    rows = _fetch(entity, view, days_int, team) or []

    # Cap the long-tail views. Ten bars is a chart; sixty is a wall.
    capped = rows[:10] if view in (
        "room", "requester", "assignee", "creator", "mttr_assignee", "mttr_reporter"
    ) else rows

    chart = [
        {"label": _label(r, view), "value": r.get("total", 0)}
        for r in capped
    ]

    try:
        if entity == "tickets":
            trend = team_stats.tickets_trend(team, days_int)
        else:
            trend = team_stats.tasks_trend(team, days_int)
    except Exception as e:
        # A missing trend should not take the whole page down — the breakdown
        # is still worth showing.
        print(f"ERROR fetching trend data: {e}")
        trend = []

    try:
        by_source = team_stats.tasks_by_source_category(team, days_int)
    except Exception as e:
        print(f"ERROR fetching tasks by category: {e}")
        by_source = {"ticket_tasks": [], "request_tasks": []}

    # Ticket operational tiles + technician scorecard (pending time excluded).
    ops, scorecard, heatmap = None, None, None
    if entity == "tickets":
        try:
            ops = team_stats.ops_overview(team)
        except Exception as e:
            print(f"ERROR fetching ops overview: {e}")
        try:
            scorecard = team_stats.technician_scorecard(team, days_int)
        except Exception as e:
            print(f"ERROR fetching technician scorecard: {e}")
        try:
            heatmap = team_stats.tickets_heatmap(team, days_int)
        except Exception as e:
            print(f"ERROR fetching tickets heatmap: {e}")

    return {
        "entity": entity,
        "view": view,
        "days": days,
        "team": team,
        # Everyone gets the team list — it's config, not anyone's data — so a
        # staff view can name the team it is showing. Only admins may switch.
        "teams": all_teams(),
        "can_switch_team": user["role"] == "system_admin",
        "available_views": VIEWS.get(entity, []),
        "rows": rows,
        "chart": chart,
        "trend": trend,
        "tasks_by_source": by_source,
        "ops": ops,
        "scorecard": scorecard,
        "heatmap": heatmap,
    }
