"""
JSON API — auth and dashboard.

Sign-in sets an httpOnly cookie. Nothing is returned for the client to store,
because there is nothing the client needs to store.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from modules import team_stats
from modules.database import SlaDB, TaskDB, TicketDB
from utils.teams import all_teams, visible_team_filter
from utils.auth import authenticate_user, require_auth, sign_in, sign_out

router = APIRouter(prefix="/api/v1", tags=["api-auth"])


class LoginRequest(BaseModel):
    username: str
    password: str
    remember: bool = False


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    email: str | None = None
    role: str
    team: str = "it"


def _user_out(u: dict) -> UserOut:
    return UserOut(
        id=u["id"],
        username=u["username"],
        display_name=u["display_name"],
        email=u.get("email"),
        role=u["role"],
        team=u.get("team") or "it",
    )


# ── Auth ─────────────────────────────────────────────────────────────────

@router.post("/auth/login")
async def login(payload: LoginRequest, response: Response):
    """Sign in. Sets the auth cookie; both React and Jinja read it."""
    try:
        user = authenticate_user(payload.username, payload.password)
    except Exception:
        # A directory being unreachable is not the user's fault, but from here
        # it is indistinguishable from a bad password — and it must never
        # surface as a 500.
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    if not user:
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="This account is inactive")

    sign_in(response, user, remember=payload.remember)
    return {"user": _user_out(user)}


@router.post("/auth/logout")
async def logout(response: Response):
    """Sign out by clearing the cookie."""
    sign_out(response)
    return {"ok": True}


@router.get("/auth/me", response_model=UserOut)
async def me(user: dict = Depends(require_auth)):
    """Who is signed in. React calls this on load to restore the session."""
    return _user_out(user)


# ── Dashboard ────────────────────────────────────────────────────────────

@router.get("/dashboard")
async def dashboard(
    request: Request,
    days: int = 30,
    entity: str = "tickets",
    user: dict = Depends(require_auth),
):
    """Dashboard data, scoped to the viewer's team."""
    if user["role"] == "user":
        my_tickets = TicketDB.list(reporter_id=user["id"])
        return {
            "basic_mode": True,
            "entity": "tickets",
            "days": 30,
            "overview": {
                "total": len(my_tickets),
                "open": len([t for t in my_tickets
                             if t["status"] not in ("closed", "resolved")]),
                "resolved": len([t for t in my_tickets if t["status"] == "resolved"]),
                "closed": len([t for t in my_tickets if t["status"] == "closed"]),
                "unassigned": 0,
                "avg_ack_h": 0.0,
                "avg_close_h": 0.0,
            },
            "my_tickets": my_tickets,
        }

    # Staff numbers are their team's numbers, full stop — a tech lead's
    # "open tickets" metric must not include IT's backlog. Admins see all
    # teams and can narrow with ?team=.
    team = visible_team_filter(user, request.query_params.get("team", ""))

    return {
        "basic_mode": False,
        "entity": entity,
        "days": days,
        "team": team,
        # Everyone gets the team list — it's config, not anyone's data — so a
        # staff view can name the team it is showing. Only admins may switch.
        "teams": all_teams(),
        "can_switch_team": user["role"] == "system_admin",
        "overview": team_stats.overview(team, days),
        "requesters": team_stats.by_requester(team, days),
        "assignees": team_stats.by_assignee(team, days),
        "rooms": team_stats.by_room(team, days),
        "categories": team_stats.by_category(team, days),
        "sla": team_stats.sla_compliance(team, days),
        "sla_cfg": SlaDB.all(),
        "task_stats": team_stats.task_stats(team),
        "assigned_to_me": TicketDB.list(assigned_id=user["id"], status="open"),
        "pending_tasks": TaskDB.get_pending_count(user["id"]) or 0,
    }
