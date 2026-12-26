"""
JSON API — admin.

Users, roles, SLA thresholds, and departments. Rooms are read-only here
because they live in config.yaml, not the database — the Jinja page said so and
that has not changed. Departments used to be the same, but are now stored in
the `departments` table so they can be managed from this screen.
"""

import logging
from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from psycopg2.errors import UndefinedTable
from pydantic import BaseModel, Field

from modules import outbound_webhook
from modules.config import config
from modules.database import (
    CategoryFormDB, DepartmentDB, RoomDB, SlaDB, TeamCategoryDB, TeamDB,
    TeamProjectDB, UserDB, WebhookOutboundDB, get_db,
)
from modules.log_setup import log_event
from utils.teams import DEFAULT_TEAM, all_teams, categories_for, team_ids
from utils.auth import require_admin, require_it

log = logging.getLogger(__name__)

FIELD_TYPES = ("text", "textarea", "select", "multiselect", "checkbox")


def _all_category_names() -> list:
    """Every category name known anywhere — the flat list, config's per-team
    lists, the DB per-team map, and any category that has a custom form — so the
    form builder and the team-category picker can offer all of them."""
    names = set()
    try:
        names.update(config.ticket_categories or [])
    except Exception:
        pass
    tc = getattr(config, "team_categories", None) or {}
    for lst in tc.values():
        names.update(lst or [])
    try:
        for lst in TeamCategoryDB.all().values():
            names.update(lst or [])
    except Exception:
        pass
    try:
        names.update(CategoryFormDB.all().keys())
    except Exception:
        pass
    return sorted(names)


def _effective_team_categories() -> dict:
    """The categories each team currently offers (DB-first, else config/flat) —
    what the Admin team-category picker shows as the starting state."""
    return {tm["id"]: categories_for(tm["id"]) for tm in all_teams()}


def _clean_field_defs(fields) -> list:
    """Validate and normalise the field definitions coming from the builder.

    Keeps the stored shape identical to the config.yaml forms so the ticket
    form and server-side answer validation treat DB- and config-defined forms
    the same. Raises HTTP 400 on anything malformed."""
    if not isinstance(fields, list):
        raise HTTPException(status_code=400, detail="fields must be a list")

    seen_ids = set()
    cleaned = []
    for i, f in enumerate(fields):
        if not isinstance(f, dict):
            raise HTTPException(status_code=400, detail=f"field #{i + 1} is not an object")

        fid = (f.get("id") or "").strip()
        if not fid:
            raise HTTPException(status_code=400, detail=f"field #{i + 1} is missing an id")
        if fid in seen_ids:
            raise HTTPException(status_code=400, detail=f"duplicate field id: {fid}")
        seen_ids.add(fid)

        ftype = (f.get("type") or "text").strip()
        if ftype not in FIELD_TYPES:
            raise HTTPException(status_code=400, detail=f"{fid}: unknown type '{ftype}'")

        label_en = (f.get("label_en") or "").strip()
        label_he = (f.get("label_he") or "").strip()
        if not label_en and not label_he:
            raise HTTPException(status_code=400, detail=f"{fid}: needs a label")

        out = {
            "id": fid,
            "type": ftype,
            "label_en": label_en or label_he,
            "label_he": label_he or label_en,
        }
        # checkbox has no required flag (an unchecked box is a complete answer)
        if ftype != "checkbox" and f.get("required"):
            out["required"] = True

        if ftype in ("select", "multiselect"):
            options_from = (f.get("options_from") or "").strip()
            options = [str(o).strip() for o in (f.get("options") or []) if str(o).strip()]
            if options:
                out["options"] = options
            elif options_from:
                out["options_from"] = options_from
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"{fid}: a {ftype} field needs options (or options_from)",
                )

        show_if = f.get("show_if")
        if isinstance(show_if, dict) and (show_if.get("field") or "").strip():
            cond = {"field": show_if["field"].strip()}
            if "equals" in show_if:
                cond["equals"] = show_if["equals"]
            elif "contains" in show_if:
                cond["contains"] = show_if["contains"]
            else:
                cond["equals"] = True
            out["show_if"] = cond

        cleaned.append(out)
    return cleaned

router = APIRouter(prefix="/api/v1", tags=["api-admin"])

ROLES = ("user", "it_staff", "system_admin")


class RoleUpdate(BaseModel):
    role: str


class TeamUpdate(BaseModel):
    team: str


class PasswordReset(BaseModel):
    password: str


class SlaRow(BaseModel):
    priority: str
    first_response_minutes: int = Field(gt=0)
    resolution_minutes: int = Field(gt=0)


class SlaUpdate(BaseModel):
    rows: list[SlaRow]


class DepartmentCreate(BaseModel):
    name: str


class RoomCreate(BaseModel):
    name: str
    floor: Optional[str] = None


class TeamSave(BaseModel):
    id: str
    name: str
    name_he: Optional[str] = None
    notify_email: Optional[str] = None


class TeamCategoriesSave(BaseModel):
    categories: list[str]


class WebhookSave(BaseModel):
    name: str = Field(max_length=60)
    url: str = Field(max_length=500)
    token: Optional[str] = Field(default=None, max_length=500)   # empty = keep the current one


class TeamProjectsSave(BaseModel):
    projects: list[str]


# ── Read ─────────────────────────────────────────────────────────────────

@router.get("/admin")
def admin_overview(user: dict = Depends(require_it)):
    """
    Everything the admin screen shows.

    Readable by IT staff; changing anything needs system_admin. That split
    matches the Jinja page, which let IT see the SLA table but only admins
    edit it.
    """
    return {
        "users": UserDB.get_all_users(active_only=False),
        "sla": SlaDB.all(),
        "rooms": RoomDB.all(),
        "departments": DepartmentDB.all(),
        "category_forms": CategoryFormDB.all(),
        "all_categories": _all_category_names(),
        "team_categories": _effective_team_categories(),
        "field_types": list(FIELD_TYPES),
        "roles": list(ROLES),
        "teams": all_teams(),
        "is_admin": user["role"] == "system_admin",
        "current_user_id": user["id"],
        "license": _license_status(),
        # Admins only: the rest of this screen is readable by all IT staff.
        "webhook": _webhook_settings() if user["role"] == "system_admin" else None,
    }


def _webhook_settings() -> dict:
    """Outbound webhook settings for Admin. The token itself is never returned."""
    conf = outbound_webhook.settings()
    return {
        "name": conf["name"],
        "url": conf["url"],
        "has_token": bool(conf["token"]),
        "team_projects": TeamProjectDB.all(),
    }


def _license_status() -> dict:
    """License + seat usage for the Admin screen."""
    from modules import license as licensing
    lic = licensing.current()
    info = lic.as_dict()
    info["seats_used"] = UserDB.count_active_privileged()
    info["seats_limit"] = lic.max_staff_seats
    return info


@router.get("/admin/ad-sync")
def ad_sync_report(user: dict = Depends(require_admin)):
    """
    Report application users that no longer exist in Active Directory.

    Checks every active app user against AD using the service account (one bind,
    chunked queries — no per-user bind). Users with a local fallback password
    are flagged `local_account`, because those can legitimately have no AD entry
    (break-glass accounts), so the admin can tell a stale account apart from an
    intentional local one. Read-only: it reports, it does not deactivate anyone.
    """
    from modules.ad_auth import ad_auth

    users = UserDB.get_all_users(active_only=True)
    report = ad_auth.present_usernames([u["username"] for u in users])

    if not report["configured"]:
        return {"ok": False, "configured": False,
                "error": "Active Directory is not configured (no service account).",
                "checked": 0, "missing": []}
    if not report["ok"]:
        # AD unreachable / bind failed — say so rather than flagging everyone.
        return {"ok": False, "configured": True,
                "error": report.get("error") or "Could not reach Active Directory.",
                "checked": 0, "missing": []}

    present = report["present"]
    local_ids = UserDB.ids_with_local_password()
    missing = [
        {
            "id": u["id"],
            "username": u["username"],
            "display_name": u.get("display_name"),
            "email": u.get("email"),
            "role": u.get("role"),
            "local_account": u["id"] in local_ids,
        }
        for u in users
        if (u["username"] or "").strip().lower() not in present
    ]
    return {
        "ok": True,
        "configured": True,
        "checked": len(users),
        "missing_count": len(missing),
        "missing": missing,
    }


# ── Users ────────────────────────────────────────────────────────────────

@router.patch("/admin/users/{user_id}/role")
def set_role(
    user_id: int,
    payload: RoleUpdate,
    user: dict = Depends(require_admin),
):
    """Change a user's role."""
    if payload.role not in ROLES:
        raise HTTPException(status_code=400, detail=f"Unknown role: {payload.role}")

    # Removing your own admin rights locks you out of the screen you would need
    # to undo it. Refuse, rather than let someone find out the hard way.
    if user_id == user["id"] and payload.role != "system_admin":
        raise HTTPException(
            status_code=400,
            detail="You can't remove your own admin access. Ask another admin to do it.",
        )

    target = UserDB.get_user(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    # License: promoting someone into the staff/admin pool consumes a seat.
    # Block it when the licensed seats are full (unless they're already in the
    # pool, which doesn't add a seat).
    from modules import license as licensing
    if payload.role in licensing.PRIVILEGED_ROLES and target.get("role") not in licensing.PRIVILEGED_ROLES:
        lic = licensing.current()
        used = UserDB.count_active_privileged()
        if used >= lic.max_staff_seats:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"License limit reached — {used} of {lic.max_staff_seats} "
                    f"staff/admin seats are in use. Deactivate a staff member, "
                    f"or upgrade the license, to add another."
                ),
            )

    UserDB.set_role(user_id, payload.role)

    return {"users": UserDB.get_all_users(active_only=False)}


@router.patch("/admin/users/{user_id}/team")
def set_team(
    user_id: int,
    payload: TeamUpdate,
    user: dict = Depends(require_admin),
):
    """Move a user to a team."""
    if payload.team not in team_ids():
        raise HTTPException(status_code=400, detail=f"Unknown team: {payload.team}")

    target = UserDB.get_user(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    # users.team predates nothing — the column is new and no UserDB method
    # writes it, so set it directly.
    with get_db() as c:
        c.execute("UPDATE users SET team=%s WHERE id=%s", (payload.team, user_id))
        c.commit()

    return {"users": UserDB.get_all_users(active_only=False)}


@router.patch("/admin/users/{user_id}/password")
def reset_password(
    user_id: int,
    payload: PasswordReset,
    user: dict = Depends(require_admin),
):
    """
    Set a user's local password.

    For local accounts this is a reset. For AD accounts it *adds* a local
    fallback password (AD is tried first at login, local second) — useful for
    a break-glass account, but know that is what it does.

    SHA-256 unsalted, matching simple_auth — the two must agree or logins
    fail, so if the hashing is ever upgraded, both change together.
    """
    if len(payload.password) < 6:
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 6 characters",
        )

    target = UserDB.get_user(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    import hashlib
    pw_hash = hashlib.sha256(payload.password.encode()).hexdigest()
    UserDB.set_password(user_id, pw_hash)

    return {"ok": True}


# ── SLA ──────────────────────────────────────────────────────────────────

@router.put("/admin/sla")
def update_sla(
    payload: SlaUpdate,
    user: dict = Depends(require_admin),
):
    """Update the SLA thresholds."""
    for row in payload.rows:
        if row.priority not in ("high", "medium", "low"):
            raise HTTPException(
                status_code=400,
                detail=f"Unknown priority: {row.priority}",
            )

        # A first response due after the resolution deadline is not a target,
        # it is a contradiction.
        if row.first_response_minutes > row.resolution_minutes:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{row.priority}: first response ({row.first_response_minutes}m) "
                    f"cannot be later than resolution ({row.resolution_minutes}m)"
                ),
            )

    for row in payload.rows:
        SlaDB.update(
            priority=row.priority,
            first_response_minutes=row.first_response_minutes,
            resolution_minutes=row.resolution_minutes,
            updated_by=user["id"],
        )

    return {"sla": SlaDB.all()}


# ── Departments ────────────────────────────────────────────────────────────

@router.post("/admin/departments")
def add_department(
    payload: DepartmentCreate,
    user: dict = Depends(require_admin),
):
    """
    Add a department. Takes effect immediately — the next new-ticket form picks
    it up, with no restart, because departments() reads this table live.
    """
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Department name is required")
    if len(name) > 60:
        raise HTTPException(status_code=400, detail="Department name is too long")

    # DepartmentDB.create dedupes on the UNIQUE(name) constraint, so adding an
    # existing name is a quiet no-op rather than an error.
    DepartmentDB.create(name)
    return {"departments": DepartmentDB.all()}


@router.delete("/admin/departments/{dept_id}")
def delete_department(
    dept_id: int,
    user: dict = Depends(require_admin),
):
    """
    Remove a department from the selectable list.

    Tickets store the department as text, not a foreign key, so existing
    tickets keep whatever department they were filed under — removing it only
    stops it being chosen on new tickets.
    """
    DepartmentDB.delete(dept_id)
    return {"departments": DepartmentDB.all()}


import re as _re


# ── Team → categories ──────────────────────────────────────────────────────

@router.put("/admin/team-categories/{team_id}")
def save_team_categories(
    team_id: str,
    payload: TeamCategoriesSave,
    user: dict = Depends(require_admin),
):
    """Set which categories a team offers. An empty list clears the override so
    the team falls back to config / the flat list. Takes effect on the next new
    ticket — no restart, categories_for() reads this live."""
    team_id = (team_id or "").strip().lower()
    if team_id not in team_ids():
        raise HTTPException(status_code=400, detail=f"Unknown team: {team_id}")

    # De-dupe while preserving order; drop blanks.
    seen, cats = set(), []
    for c in payload.categories:
        name = (c or "").strip()
        if name and name not in seen:
            seen.add(name)
            cats.append(name)

    TeamCategoryDB.set(team_id, cats)
    return {"team_categories": _effective_team_categories(), "all_categories": _all_category_names()}


# ── Teams ────────────────────────────────────────────────────────────────

@router.post("/admin/teams")
def save_team(payload: TeamSave, user: dict = Depends(require_admin)):
    """Create or rename a team (upsert on id). id is the stable key stored on
    users and used to key category/problem-type maps, so it's slug-constrained
    and never changed by a rename — only name / name_he change."""
    team_id = (payload.id or "").strip().lower()
    name = (payload.name or "").strip()
    name_he = (payload.name_he or "").strip() or None

    if not team_id:
        raise HTTPException(status_code=400, detail="Team id is required")
    if not _re.fullmatch(r"[a-z0-9_-]{1,32}", team_id):
        raise HTTPException(
            status_code=400,
            detail="Team id must be 1–32 chars: lowercase letters, numbers, - or _",
        )
    if not name:
        raise HTTPException(status_code=400, detail="Team name is required")

    notify_email = (payload.notify_email or "").strip() or None
    if notify_email and "@" not in notify_email:
        raise HTTPException(status_code=400, detail="Notify email must be a valid address")

    TeamDB.upsert(team_id, name, name_he, notify_email)
    return {"teams": all_teams()}


@router.delete("/admin/teams/{team_id}")
def delete_team(team_id: str, user: dict = Depends(require_admin)):
    """Remove a team. Refused for the default team, or while users are still
    assigned to it — move those users first so none are left with a dangling
    team."""
    team_id = (team_id or "").strip().lower()
    if team_id == DEFAULT_TEAM:
        raise HTTPException(status_code=400, detail=f"The default team '{DEFAULT_TEAM}' can't be removed")

    n = TeamDB.user_count(team_id)
    if n:
        raise HTTPException(
            status_code=400,
            detail=f"{n} user(s) are still on this team — move them to another team first",
        )

    TeamDB.delete(team_id)
    # Otherwise a later team with the same id would inherit its projects.
    if team_id in TeamProjectDB.all():
        TeamProjectDB.set(team_id, [])
    return {"teams": all_teams()}


# ── Outbound webhook ─────────────────────────────────────────────────────

_WEBHOOK_NOT_MIGRATED = "Run migrations/013_outbound_webhook.sql on the database first"


def _origin(url: str) -> tuple:
    """(scheme, host, port), or ValueError if it isn't a usable http(s) URL."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not an http(s) URL")
    return parts.scheme, parts.hostname, parts.port


@router.put("/admin/webhook")
def save_webhook(payload: WebhookSave, user: dict = Depends(require_admin)):
    """Save where tickets are sent. Overrides config.yaml from then on, without
    a restart. An empty url turns sending off."""
    name = payload.name.strip()
    url = payload.url.strip()
    token = (payload.token or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="System name is required")
    if not (token.isascii() and token.isprintable()):
        raise HTTPException(status_code=400, detail="The token has invalid characters")

    current = outbound_webhook.settings()
    if url:
        try:
            origin = _origin(url)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="The address must be a full http:// or https:// URL"
            )
        if not token and current["token"]:
            # The token is never shown, so don't let a changed address reveal
            # it to a different server.
            try:
                same_server = _origin(current["url"]) == origin
            except ValueError:
                same_server = False
            if not same_server:
                raise HTTPException(
                    status_code=400,
                    detail="The address points to a different server, so enter its token",
                )
            token = current["token"]

    try:
        WebhookOutboundDB.save(name, url, token)
    except UndefinedTable:
        raise HTTPException(status_code=503, detail=_WEBHOOK_NOT_MIGRATED)

    log_event(log, logging.INFO, "Outbound webhook settings changed",
              action="webhook_settings_changed", user=user["username"],
              target=name, enabled=bool(url))
    return {"webhook": _webhook_settings()}


@router.put("/admin/team-projects/{team_id}")
def save_team_projects(
    team_id: str,
    payload: TeamProjectsSave,
    user: dict = Depends(require_admin),
):
    """Set the projects a team may send tickets to. An empty list means the
    team can't send any."""
    if team_id not in team_ids():
        raise HTTPException(status_code=400, detail=f"Unknown team: {team_id}")

    projects = list(dict.fromkeys(p.strip() for p in payload.projects if p.strip()))
    if any(len(p) > 200 for p in projects):
        raise HTTPException(status_code=400, detail="Project name is too long")

    try:
        TeamProjectDB.set(team_id, projects)
    except UndefinedTable:
        raise HTTPException(status_code=503, detail=_WEBHOOK_NOT_MIGRATED)

    log_event(log, logging.INFO, "Team projects changed",
              action="team_projects_changed", user=user["username"],
              team=team_id, projects=projects)
    return {"webhook": _webhook_settings()}


# ── Rooms ────────────────────────────────────────────────────────────────

@router.post("/admin/rooms")
def add_room(payload: RoomCreate, user: dict = Depends(require_admin)):
    """Add a room. Stored in the rooms table and picked up by the ticket form
    live — no restart."""
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Room name is required")
    floor = (payload.floor or "").strip() or None
    RoomDB.create(name, floor=floor)   # dedupes on rooms.name
    return {"rooms": RoomDB.all()}


@router.delete("/admin/rooms/{room_id}")
def delete_room(room_id: int, user: dict = Depends(require_admin)):
    """Remove a room. Existing tickets have their room reference cleared
    (RoomDB.delete nulls tickets.room_id); the stored room_name text stays."""
    RoomDB.delete(room_id)
    return {"rooms": RoomDB.all()}


# ── Category question forms ─────────────────────────────────────────────────

class CategoryFormSave(BaseModel):
    fields: list[dict]


@router.put("/admin/category-forms/{category}")
def save_category_form(
    category: str,
    payload: CategoryFormSave,
    user: dict = Depends(require_admin),
):
    """
    Create or replace the question form for one category. Validated into the
    same shape config.yaml used, so the ticket form and server-side answer
    validation treat it identically. Takes effect on the next new ticket — no
    restart, because _category_forms() reads this table live.
    """
    category = (category or "").strip()
    if not category:
        raise HTTPException(status_code=400, detail="Category is required")

    cleaned = _clean_field_defs(payload.fields)
    if cleaned:
        CategoryFormDB.upsert(category, cleaned)
    else:
        # Saving an empty form means "no custom fields" — drop the row so the
        # category falls back to its config entry (if any) rather than storing
        # an empty override.
        CategoryFormDB.delete(category)
    return {"category_forms": CategoryFormDB.all()}


@router.delete("/admin/category-forms/{category}")
def delete_category_form(
    category: str,
    user: dict = Depends(require_admin),
):
    """Remove a category's DB-defined form. If the category still has a
    config.yaml entry, that one takes over again."""
    CategoryFormDB.delete((category or "").strip())
    return {"category_forms": CategoryFormDB.all()}
