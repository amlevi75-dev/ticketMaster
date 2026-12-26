"""
JSON API — tickets.

Mirrors routes/tickets.py: same filters, same sort, same access rules
(reporter, assignee, collaborator, or IT staff).
"""

import logging
import os
import re
import uuid
from typing import Any, Dict, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Request,
    UploadFile,
)
from pydantic import BaseModel, Field

from modules import outbound_webhook
from modules.config import config
from modules.database import TaskDB, TicketDB, UserDB
from modules.log_setup import log_event
from utils.teams import (
    DEFAULT_TEAM,
    all_teams,
    categories_for,
    departments,
    problem_types_for,
    shows_asset_field,
    team_ids,
    user_team,
    visible_team_filter,
)
from utils.auth import can_manage, require_auth

router = APIRouter(prefix="/api/v1", tags=["api-tickets"])
log = logging.getLogger(__name__)

PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
NOT_CLOSED = ("open", "in_progress", "on_hold", "pending")

UPLOAD_DIR = "uploads"
MAX_UPLOAD_MB = 10


# ── Schemas ──────────────────────────────────────────────────────────────

class TicketCreate(BaseModel):
    subject: str
    description: str
    priority: str = "low"
    team: str = DEFAULT_TEAM
    department: Optional[str] = None
    category: str
    room_name: str
    asset_id: Optional[str] = None
    on_behalf_user_id: Optional[int] = None
    problem_type: Optional[str] = None
    platform: Optional[str] = None
    source: Optional[str] = None
    account: Optional[str] = None
    new_account_description: Optional[str] = None

    # Generic answers for any category with a config-defined question form
    # (category_forms in config.yaml). New questions for those categories
    # never need a new field here — only a config edit.
    category_answers: Optional[Dict[str, Any]] = None
    affected_users: Optional[str] = None
    vlan: Optional[str] = None
    hw_type: Optional[str] = None
    production_impact: Optional[str] = None


class TicketUpdate(BaseModel):
    status: Optional[str] = None
    priority: Optional[str] = None
    team: Optional[str] = None
    category: Optional[str] = None
    assigned_to_id: Optional[int] = None
    subject: Optional[str] = None


class CommentCreate(BaseModel):
    body: str
    is_internal: bool = False
    extra_emails: list[str] = []


class TicketSend(BaseModel):
    project_name: str = Field(max_length=200)


# ── Access ───────────────────────────────────────────────────────────────

def _can_manage_ticket(ticket: dict, user: dict) -> bool:
    """
    Staff powers are scoped to the ticket's team.

    A tech staffer looking at an IT ticket is just a user there: they can see
    it if they reported it or collaborate on it, but they get no update panel,
    no internal notes, and no ability to change it. Without this, "staff"
    silently means "staff everywhere", and the teams are only separated
    cosmetically.
    """
    if user["role"] == "system_admin":
        return True
    if not can_manage(user):
        return False
    return (ticket.get("team") or DEFAULT_TEAM) == user_team(user)


def _can_see(ticket: dict, ticket_id: int, user: dict) -> bool:
    # The reporter and collaborators always see their own ticket, whichever
    # team is handling it — they should not need the org chart to find it.
    if ticket["reporter_id"] == user["id"]:
        return True
    if TicketDB.is_collaborator(ticket_id, user["id"]):
        return True

    if not can_manage(user):
        return False

    # Staff see their team's tickets. Admins see all of them.
    if user["role"] == "system_admin":
        return True
    return (ticket.get("team") or DEFAULT_TEAM) == user_team(user)


def _load_or_404(ticket_id: int, user: dict) -> dict:
    ticket = TicketDB.get(ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if not _can_see(ticket, ticket_id, user):
        raise HTTPException(status_code=403, detail="You don't have access to this ticket")
    return ticket


# A ticket in one of these states is finished; attaching new work or new
# people to it is almost always a misclick on an old ticket rather than an
# intention. Reopen it first.
FINISHED_STATES = ("closed", "resolved")


def _reject_if_finished(ticket: dict, what: str) -> None:
    status = ticket.get("status")
    if status in FINISHED_STATES:
        raise HTTPException(
            status_code=400,
            detail=f"This ticket is {status}. Reopen it before {what}.",
        )


def _describe_changes(before: dict, payload, target_team: str,
                      moved_tasks: int = 0) -> list:
    """
    Build a human-readable list of what this update actually changes.

    Compares against the stored row so a field resubmitted unchanged (which
    the form does on every save) produces no entry — an audit trail that
    records "priority: medium -> medium" on every save teaches people to
    ignore it.
    """
    changes = []

    def name_of(uid):
        if not uid:
            return "Unassigned"
        u = UserDB.get_user(uid)
        return (u or {}).get("display_name") or f"user #{uid}"

    for field, label in (
        ("status", "Status"),
        ("priority", "Priority"),
        ("category", "Category"),
    ):
        new = getattr(payload, field, None)
        if new is not None and new != before.get(field):
            changes.append(f"{label}: {before.get(field) or '—'} → {new}")

    new_subject = getattr(payload, "subject", None)
    if new_subject is not None:
        new_subject = new_subject.strip()
        if new_subject and new_subject != (before.get("subject") or ""):
            changes.append(
                f'Subject: "{before.get("subject") or "—"}" → "{new_subject}"'
            )

    old_team = before.get("team") or DEFAULT_TEAM
    if target_team != old_team:
        note = f"Team: {old_team} → {target_team}"
        if moved_tasks:
            note += f" (moved {moved_tasks} task(s))"
        changes.append(note)

    if payload.assigned_to_id is not None:
        old_id = before.get("assigned_to_id")
        if payload.assigned_to_id != old_id:
            changes.append(
                f"Assignee: {name_of(old_id)} → {name_of(payload.assigned_to_id)}"
            )

    return changes


def _rooms_for_form():
    """Rooms for the ticket form. DB-first (admin-managed in the rooms table),
    falling back to config.yaml's rooms until they're migrated in — so nothing
    disappears before the migration tool runs."""
    try:
        from modules.database import RoomDB
        rooms = RoomDB.all()
        if rooms:
            return rooms
    except Exception as e:
        log.warning("rooms DB lookup failed, using config rooms: %s", e)
    return getattr(config, "rooms", []) or []


def _category_forms() -> dict:
    """
    The configured question schemas, keyed by category name.

    Deliberately not a silent getattr(..., {}) fallback: a missing
    config_loader.py property for a brand-new config key is exactly the
    mistake this project has hit repeatedly, and a quiet empty dict there
    just reproduces "the field doesn't show up and nothing says why" one
    more time. This logs clearly instead — loud, but still non-fatal, so a
    missing property here doesn't take down ticket creation for every other
    category while it gets fixed.
    """
    try:
        base = config.category_forms or {}
    except AttributeError:
        log.warning(
            "config.category_forms is not defined — add a `category_forms` "
            "property to config_loader.py (returning "
            "self._config.get('category_forms', {})). Dynamic category "
            "question forms will not appear until it's added."
        )
        base = {}

    # Admin-edited forms live in the category_forms table and take precedence
    # over config.yaml, so a category customised in the Admin UI overrides its
    # config entry while everything else keeps falling back to config. The DB
    # being absent (migration not run yet) degrades quietly to config-only.
    try:
        from modules.database import CategoryFormDB
        db_forms = CategoryFormDB.all()
        if db_forms:
            merged = dict(base)
            merged.update(db_forms)
            return merged
    except Exception as e:
        log.warning("category_forms DB lookup failed, using config only: %s", e)

    return base


def _validate_category_answers(category: str, answers: Optional[dict]) -> dict:
    """
    Validate submitted answers against a category's configured question
    schema and return the cleaned dict to merge into category_data.

    Runs after the hardcoded Network/Hardware/Social Media branches below,
    so a category can use either mechanism without conflict — a category
    with no schema entry here contributes nothing, and one with no hardcoded
    branch starts from an empty category_data and is filled entirely by this.
    """
    schema = _category_forms().get(category)
    if not schema:
        return {}

    answers = answers or {}
    cleaned = {}

    for field in schema:
        fid = field["id"]
        ftype = field.get("type", "text")
        value = answers.get(fid)

        # A conditional field that isn't currently shown (its trigger
        # condition isn't met) is neither required nor stored — the backend
        # mirrors exactly what the form would have displayed.
        cond = field.get("show_if")
        if cond:
            trigger = answers.get(cond.get("field"))
            if "contains" in cond:
                # The trigger is a multiselect: "equals" can never match an
                # array (array equality is by reference in Python too, and
                # the trigger's own answer is a fresh list every time), so a
                # multiselect-driven condition needs "does the selection
                # include this value" instead of "is the whole answer this
                # value".
                matched = isinstance(trigger, list) and cond["contains"] in trigger
            else:
                matched = trigger == cond.get("equals")
            if not matched:
                continue

        if ftype == "checkbox":
            value = bool(value)
        elif ftype == "multiselect":
            # A blank/omitted answer normalises to "nothing picked" rather
            # than erroring on the type — the required check below is what
            # decides whether that's acceptable.
            value = [str(v) for v in value] if isinstance(value, list) else []
        elif isinstance(value, str):
            value = value.strip()

        # "Required" doesn't apply to a checkbox the same way it does to
        # text — False is always a complete, deliberate answer, never a
        # missing one, so there's nothing to enforce. An empty list from
        # multiselect falls through the normal "not value" check correctly:
        # not [] is True, same as not "".
        if ftype != "checkbox" and field.get("required") and not value:
            label = field.get("label_en") or fid
            raise HTTPException(status_code=400, detail=f"'{label}' is required")

        if ftype in ("select", "multiselect"):
            options = field.get("options") or []
            if field.get("options_from"):
                options = getattr(config, field["options_from"], None) or options

            if ftype == "select":
                if options and value and value not in options:
                    label = field.get("label_en") or fid
                    raise HTTPException(
                        status_code=400,
                        detail=f"'{value}' is not a valid choice for '{label}'",
                    )
            else:  # multiselect: every chosen value has to be a real option
                bad = [v for v in value if options and v not in options]
                if bad:
                    label = field.get("label_en") or fid
                    raise HTTPException(
                        status_code=400,
                        detail=f"'{bad[0]}' is not a valid choice for '{label}'",
                    )

        if ftype == "checkbox" or ftype == "multiselect" or value not in (None, ""):
            cleaned[fid] = value

    return cleaned


def _assignable_for_team(team: str) -> set:
    """User ids that may be assigned a ticket on this team: that team's staff,
    plus admins everywhere. Mirrors the list /tickets/options hands the form,
    so a value the form could never have offered can't be written directly."""
    staff = UserDB.get_users_by_role(["it_staff", "system_admin"])
    return {u["id"] for u in staff
            if user_team(u) == team or u["role"] == "system_admin"}


def _ensure_ticket_emails(ticket: dict) -> dict:
    """Fill reporter_email / assigned_email on the ticket dict for the mailer.

    The ticket query selects reporter_email but NOT the assignee's email, so
    notifications never reached the assignee. Rather than change the shared
    SQL (and risk a dialect bug), resolve the missing addresses from the
    directory here. Mutates and returns the same dict.
    """
    if not ticket.get("reporter_email") and ticket.get("reporter_id"):
        r = UserDB.get(ticket["reporter_id"])
        if r:
            ticket["reporter_email"] = r.get("email")
    if not ticket.get("assigned_email") and ticket.get("assigned_to_id"):
        a = UserDB.get(ticket["assigned_to_id"])
        if a:
            ticket["assigned_email"] = a.get("email")
    return ticket


def _team_staff_emails(team: str, exclude_ids=()) -> list:
    """Email addresses of the staff on a team — who to tell when a ticket
    lands in their queue. Scoped to this team's own staff; an admin is
    included only when the team they belong to is this one, so admins aren't
    mailed every ticket across every team."""
    exclude = set(exclude_ids or ())
    out = []
    for u in UserDB.get_users_by_role(["it_staff", "system_admin"]):
        if u["id"] in exclude:
            continue
        if user_team(u) == team and u.get("email"):
            out.append(u["email"])
    return list(dict.fromkeys(out))


def _team_on_create_enabled() -> bool:
    """Global toggle (config.notify_team_on_create, default True)."""
    return bool((getattr(config, "_config", {}) or {}).get("notify_team_on_create", True))


def _team_recipients_on_create(team: str, exclude_ids=()) -> list:
    """Who to alert on the team side for a new ticket:
      - toggle off          -> nobody (reporter/assignee still get their mail);
      - a team notify_email  -> that single shared queue mailbox;
      - otherwise            -> every staff member on the team (legacy behaviour).
    """
    if not _team_on_create_enabled():
        return []
    try:
        from modules.database import TeamDB
        tm = TeamDB.get(team) or {}
        box = (tm.get("notify_email") or "").strip()
        if box:
            return [box]
    except Exception:
        pass
    return _team_staff_emails(team, exclude_ids=exclude_ids)


def _notify_ticket_created(ticket: dict, team: str) -> None:
    """New ticket: tell the reporter, the assignee (if any), and the team
    (a shared mailbox if set, else the team's staff, or nobody if disabled).
    Runs after the response; errors are logged, never raised."""
    try:
        from modules.email_helper import send_ticket_created_notification

        _ensure_ticket_emails(ticket)
        staff_emails = _team_recipients_on_create(
            team, exclude_ids=[ticket["reporter_id"]] if ticket.get("reporter_id") else []
        )
        send_ticket_created_notification(ticket, extra_recipients=staff_emails or None)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(
            "Ticket %s created but notification failed: %s", ticket.get("id"), e
        )


def _notify_ticket_assigned(ticket: dict) -> None:
    """Ticket newly assigned: tell the reporter and the new assignee."""
    try:
        from modules.email_helper import send_ticket_assigned_notification

        _ensure_ticket_emails(ticket)
        send_ticket_assigned_notification(ticket)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(
            "Ticket %s assigned but notification failed: %s", ticket.get("id"), e
        )


def _set_ticket_department(ticket_id: int, department: str) -> None:
    """Write the department column, which TicketDB.create() doesn't know
    about. Separate from _set_ticket_team because that one also moves the
    ticket's tasks — department has no such cascade."""
    from modules.database import get_db

    with get_db() as c:
        c.execute(
            "UPDATE tickets SET department=%s WHERE id=%s", (department, ticket_id)
        )
        c.commit()


def _set_ticket_subject(ticket_id: int, subject: str) -> None:
    """Write the subject directly, like department — TicketDB's column
    allowlist doesn't include it, and going through the generic update risks
    a dialect bug for one plain text column. Bumps updated_at so the edit
    shows as recent activity."""
    from modules.database import get_db

    with get_db() as c:
        c.execute(
            "UPDATE tickets SET subject=%s, updated_at=NOW() WHERE id=%s",
            (subject, ticket_id),
        )
        c.commit()


def _reporter_close(ticket_id: int) -> None:
    """Close a ticket directly, touching no other column.

    Used when a reporter closes their OWN ticket — "I don't need this any
    more." The staff close-workflow (an assignee, a resolution comment, no
    open tasks) is about accountability for work the team did; it doesn't
    apply to a requester saying they're done. Written as its own statement
    rather than through update_with_timestamps so a subject/priority/assignee
    of None can't be misread as "clear this column"."""
    from modules.database import get_db

    with get_db() as c:
        c.execute(
            "UPDATE tickets SET status='closed', closed_at=NOW(), updated_at=NOW(), "
            "pending_seconds = COALESCE(pending_seconds,0) + CASE WHEN status='pending' "
            "AND pending_since IS NOT NULL THEN COALESCE(EXTRACT(EPOCH FROM (NOW()-pending_since))::bigint,0) "
            "ELSE 0 END, pending_since = NULL "
            "WHERE id=%s AND status<>'closed'",
            (ticket_id,),
        )
        c.commit()


def _set_ticket_team(ticket_id: int, team: str) -> int:
    """
    Move a ticket to a team, taking its tasks with it.

    The tasks have to move too. A task's team is a copy of its ticket's team
    at creation, so leaving them behind means a ticket moved to Tech keeps
    tasks counted under IT — they vanish from the new team's task list and
    analysis, and linger in the old team's, permanently.

    Returns how many tasks moved, for the audit entry.
    """
    from modules.database import get_db

    with get_db() as c:
        c.execute("UPDATE tickets SET team=%s WHERE id=%s", (team, ticket_id))
        cur = c.execute(
            "UPDATE tasks SET team=%s WHERE related_ticket_id=%s", (team, ticket_id)
        )
        moved = cur.rowcount or 0
        c.commit()

    return moved


# The @ must start a word, so an email address in the body ("bob@company.com")
# is not read as a mention of "company.com". Mirrors the frontend's rule.
MENTION_RE = re.compile(r"(?:^|(?<=\s))@([^\s@]+)", re.UNICODE)


def _parse_mentions(body: str, ticket: dict, ticket_id: int) -> list:
    """
    Resolve @username mentions in a comment to user records.

    Matching is on username, not display name: display names contain spaces
    (and Hebrew), so there is no reliable way to tell where "@Yossi Cohen"
    ends and the sentence resumes. The picker inserts the username for this
    reason.

    A mention only notifies someone who can actually open the ticket. Mailing
    a person about a ticket they'll get a 403 on is worse than not mailing
    them — and on an internal note, a mention must not become a way to leak
    the note's existence to someone outside the handling team.
    """
    text = body or ""
    if "@" not in text:
        return []

    lowered = text.lower()

    # Tokens that look like @username, for mentions typed by hand.
    tokens = {m.lower() for m in MENTION_RE.findall(text)}

    # Fetch the collaborator set once. _can_see() runs an is_collaborator
    # query per user, which turns "resolve two mentions" into one query per
    # person in the directory.
    collaborator_ids = {c["user_id"] for c in TicketDB.get_collaborators(ticket_id)}

    mentioned = []
    for u in UserDB.get_all_active_users():
        username = (u.get("username") or "").lower()
        display = (u.get("display_name") or "").strip().lower()

        # Match on the display name by looking for "@<their actual name>" in
        # the text. Checking against real names rather than guessing where a
        # name ends is what makes "@Yossi Cohen" and Hebrew names work — the
        # directory resolves the ambiguity that parsing cannot.
        hit = (username and username in tokens) or (display and f"@{display}" in lowered)

        if hit and _can_see_cached(ticket, u, collaborator_ids):
            mentioned.append(u)

    return mentioned


def _can_see_cached(ticket: dict, user: dict, collaborator_ids: set) -> bool:
    """_can_see without the per-user database hit — for loops over many users."""
    if ticket["reporter_id"] == user["id"]:
        return True
    if user["id"] in collaborator_ids:
        return True
    if not can_manage(user):
        return False
    if user["role"] == "system_admin":
        return True
    return (ticket.get("team") or DEFAULT_TEAM) == user_team(user)


def _annotate_mentions(comments: list, ticket: dict, ticket_id: int) -> list:
    """Attach, to each comment, the display names actually @-mentioned in its
    body, so the UI can mark them.

    Resolution matches _parse_mentions — directory display names and
    @usernames, limited to people who can see the ticket — but resolves every
    comment against a single directory fetch instead of one scan per comment.
    It is pure string work: no SQL, so no dialect risk.
    """
    if not comments:
        return comments

    users = UserDB.get_all_active_users()
    collaborator_ids = {c["user_id"] for c in TicketDB.get_collaborators(ticket_id)}
    # Everyone who could legitimately be tagged on this ticket, resolved once.
    visible = [
        {
            "display_name": u.get("display_name"),
            "username": (u.get("username") or "").lower(),
            "display_lower": (u.get("display_name") or "").strip().lower(),
        }
        for u in users
        if _can_see_cached(ticket, u, collaborator_ids)
    ]

    for cm in comments:
        text = cm.get("body") or ""
        if "@" not in text:
            cm["mentions"] = []
            continue
        lowered = text.lower()
        tokens = {m.lower() for m in MENTION_RE.findall(text)}
        names = []
        for u in visible:
            hit = (u["username"] and u["username"] in tokens) or (
                u["display_lower"] and f"@{u['display_lower']}" in lowered
            )
            if hit and u["display_name"]:
                names.append(u["display_name"])
        cm["mentions"] = names

    return comments


def _visible_comments(ticket: dict, ticket_id: int, user: dict) -> list:
    """Internal notes are for the handling team's staff. Filter server-side —
    sending them and hiding them in the UI is not hiding them."""
    comments = TicketDB.get_comments(ticket_id)
    if not _can_manage_ticket(ticket, user):
        comments = [c for c in comments if not c.get("is_internal")]
    return _annotate_mentions(comments, ticket, ticket_id)


# ── List ─────────────────────────────────────────────────────────────────

@router.get("/tickets")
def list_tickets(request: Request, user: dict = Depends(require_auth)):
    q = request.query_params

    status = q.get("status", "")
    category = q.get("category", "")
    room = q.get("room", "")
    assignment = q.get("assignment", "")
    assignee_id = q.get("assignee_id", "")
    view = q.get("view", "all")
    sort = q.get("sort", "created_desc")

    filter_kwargs = {
        "status": status if status and status != "not_closed" else None,
        "category": category or None,
        "room_name": room or None,
    }
    if assignment == "assigned":
        filter_kwargs["assigned_only"] = True
    elif assignment == "unassigned":
        filter_kwargs["unassigned_only"] = True

    if can_manage(user):
        if view == "my":
            tickets = [
                t for t in TicketDB.get_all_tickets()
                if str(t.get("assigned_to_id")) == str(user["id"])
                and t.get("status") != "closed"
            ]
        elif view == "reported":
            # Staff file tickets too, and until now had no way to see just
            # their own among the whole team's queue — "assigned to me" is a
            # worklist (closed tickets drop off it), this is closer to
            # personal history, so closed tickets stay unless the status
            # filter below removes them.
            tickets = [
                t for t in TicketDB.get_all_tickets()
                if str(t.get("reporter_id")) == str(user["id"])
            ]
        else:
            tickets = TicketDB.list(**filter_kwargs)
    else:
        tickets = TicketDB.list_for_user_including_collab(
            user_id=user["id"],
            status=status if status != "not_closed" else None,
            category=category or None,
            room_name=room or None,
        )

    # Team scoping. Staff are pinned to their team when browsing the team's
    # queue; admins see all teams and may narrow with ?team=. Two cases are
    # exempt: a non-staff reporter's own view (already scoped by the fetch
    # above), and "reported" — a staff member's own submissions, which by
    # definition already belong to them and should show regardless of which
    # team is handling them. The reporter of a ticket always sees it, the
    # same rule the single-ticket page already applies; this just extends it
    # to the list.
    if can_manage(user) and view != "reported":
        team_scope = visible_team_filter(user, q.get("team", ""))
        if team_scope:
            tickets = [t for t in tickets
                       if (t.get("team") or DEFAULT_TEAM) == team_scope]

    if status == "not_closed":
        tickets = [t for t in tickets if t.get("status") in NOT_CLOSED]

    if assignee_id:
        tickets = [t for t in tickets
                   if str(t.get("assigned_to_id")) == str(assignee_id)]

    if sort == "created_asc":
        tickets = sorted(tickets, key=lambda t: t.get("created_at") or "")
    elif sort == "priority":
        tickets = sorted(tickets,
                         key=lambda t: PRIORITY_ORDER.get(t.get("priority"), 3))
    elif sort == "status":
        tickets = sorted(tickets, key=lambda t: t.get("status") or "")
    else:
        tickets = sorted(tickets, key=lambda t: t.get("created_at") or "",
                         reverse=True)

    return {"tickets": tickets, "can_manage": can_manage(user)}


# ── Form options ─────────────────────────────────────────────────────────

@router.get("/tickets/options")
def ticket_options(user: dict = Depends(require_auth)):
    """
    What the ticket forms need.

    `users` is everyone active. Both IT and reporters need it — IT to open a
    ticket on someone's behalf, and *anyone* who owns a ticket to add a
    collaborator to it. Restricting it to IT is what left the collaborator
    picker empty for reporters.
    """
    # Sorted by display name so the assignee picker reads alphabetically
    # rather than in whatever order the directory returned rows. This single
    # list feeds both the flat `assignable` and every team's `assignable`
    # below, so sorting here sorts them all.
    staff = sorted(
        UserDB.get_users_by_role(["it_staff", "system_admin"]),
        key=lambda u: (u.get("display_name") or u.get("username") or "").lower(),
    )

    return {
        # One entry per team, each carrying its own category list and the
        # staff who can be assigned within it. The form switches both when
        # the reporter picks a team.
        "teams": [
            {
                "id": tm["id"],
                "name": tm.get("name", tm["id"]),
                "name_he": tm.get("name_he", tm.get("name", tm["id"])),
                "categories": categories_for(tm["id"]),
                "problem_types": problem_types_for(tm["id"]),
                "shows_asset": shows_asset_field(tm["id"]),
                "assignable": [
                    u for u in staff
                    if user_team(u) == tm["id"] or u["role"] == "system_admin"
                ],
            }
            for tm in all_teams()
        ],
        # Kept for anything still reading the flat keys.
        "categories": config.ticket_categories,
        "rooms": _rooms_for_form(),
        "departments": departments(),
        "network_problems": getattr(config, "network_problems", []),
        "social_media_platforms": getattr(config, "social_media_platforms", []),
        "social_media_sources": getattr(config, "social_media_sources", []),
        "social_media_accounts": getattr(config, "social_media_accounts", []),
        # Config-driven question forms, keyed by category name. Empty if
        # none are configured, or if config_loader.py doesn't have the
        # property yet — see _category_forms() for why that's logged rather
        # than silent.
        "category_forms": _category_forms(),
        "assignable": staff,
        "users": UserDB.get_all_active_users(),
        "max_upload_mb": MAX_UPLOAD_MB,
        # True when the license has expired — the form disables submission and
        # shows a message. Creation is also blocked server-side in create_ticket.
        "license_expired": _license_expired(),
        # Where staff can send a ticket as a task; null hides the panel.
        "outbound_webhook": _outbound_webhook_for(user),
    }


def _outbound_webhook_for(user: dict) -> dict | None:
    """The outbound target with only the projects this user can send to."""
    target = outbound_webhook.target() if can_manage(user) else None
    if target and user["role"] != "system_admin":
        team = user_team(user)
        target["projects"] = {team: target["projects"].get(team, [])}
    return target


def _license_expired() -> bool:
    try:
        from modules import license as licensing
        return bool(licensing.current().expired)
    except Exception:
        return False


@router.get("/tickets/{ticket_id}/mentionable")
def mentionable_users(
    ticket_id: int,
    q: str = "",
    user: dict = Depends(require_auth),
):
    """
    People who can be @-mentioned on this ticket.

    Scoped to those who can already see it, so the autocomplete never offers
    a name that would produce a notification the recipient can't act on.
    """
    ticket = _load_or_404(ticket_id, user)

    needle = (q or "").strip().lower()
    collaborator_ids = {c["user_id"] for c in TicketDB.get_collaborators(ticket_id)}

    matches = []
    for u in UserDB.get_all_active_users():
        display = (u.get("display_name") or "").lower()
        username = (u.get("username") or "").lower()

        # Filter on the cheap string test first: this endpoint runs on every
        # keystroke after "@", so the access check only runs for the handful
        # of users that actually match what's been typed.
        if needle and needle not in username and needle not in display:
            continue
        if not _can_see_cached(ticket, u, collaborator_ids):
            continue

        # Rank: a name starting with what was typed comes before one merely
        # containing it, and display-name hits beat username coincidences —
        # people type the name they know, and it should be the first row.
        if display.startswith(needle):
            rank = 0
        elif needle in display:
            rank = 1
        elif username.startswith(needle):
            rank = 2
        else:
            rank = 3

        matches.append((rank, display, {
            "id": u["id"],
            "username": u.get("username"),
            "display_name": u.get("display_name"),
        }))

    matches.sort(key=lambda m: (m[0], m[1]))
    return {"users": [m[2] for m in matches[:8]]}


# ── Detail ───────────────────────────────────────────────────────────────

@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: int, user: dict = Depends(require_auth)):
    ticket = _load_or_404(ticket_id, user)

    return {
        "ticket": ticket,
        "comments": _visible_comments(ticket, ticket_id, user),
        "attachments": TicketDB.get_attachments(ticket_id),
        "activity": TicketDB.get_activity(ticket_id),
        "collaborators": TicketDB.get_collaborators(ticket_id),
        # Tasks opened from this ticket. Only IT sees the panel, but sending
        # them costs one small query and keeps the response shape stable.
        "tasks": TaskDB.get_by_ticket(ticket_id),
        # Per-ticket, team-aware: the UI shows staff controls only where this
        # user actually has staff powers.
        "can_manage": _can_manage_ticket(ticket, user),
        "is_reporter": ticket["reporter_id"] == user["id"],
    }


# ── Create ───────────────────────────────────────────────────────────────

@router.post("/tickets", status_code=201)
def create_ticket(
    payload: TicketCreate,
    background: BackgroundTasks,
    user: dict = Depends(require_auth),
):
    # License: an expired license freezes new ticket creation. Existing
    # tickets keep working; a missing/free-tier license (never licensed) does
    # NOT block — only an actually expired one.
    from modules import license as licensing
    if licensing.current().expired:
        raise HTTPException(
            status_code=403,
            detail=("The license has expired, so new tickets can't be opened. "
                    "Please contact your administrator to renew it."),
        )

    reporter_id = user["id"]
    if payload.on_behalf_user_id and can_manage(user):
        reporter_id = payload.on_behalf_user_id

    # Keep only the fields belonging to the chosen category.
    # TicketDB.create() serialises this to JSON itself — pass the dict.
    category_data = {}
    if payload.category == "Network":
        category_data = {
            "problem_type": payload.problem_type,
            "affected_users": payload.affected_users,
            "vlan": payload.vlan,
        }
    elif payload.category == "Hardware":
        category_data = {
            "hw_type": payload.hw_type,
            "production_impact": payload.production_impact,
        }
    elif payload.category == "Social Media":
        platforms = getattr(config, "social_media_platforms", [])
        if platforms and payload.platform and payload.platform not in platforms:
            raise HTTPException(
                status_code=400,
                detail=f"'{payload.platform}' is not a configured platform",
            )

        sources = getattr(config, "social_media_sources", [])
        if sources and payload.source and payload.source not in sources:
            raise HTTPException(
                status_code=400,
                detail=f"'{payload.source}' is not a configured source",
            )

        # "__new__" is the sentinel the account dropdown uses for "this is a
        # new account/service, not one of the ones listed" — it never gets
        # validated against the configured account list, because by
        # definition it isn't on it yet.
        accounts = getattr(config, "social_media_accounts", [])
        if payload.account and payload.account != "__new__" \
                and accounts and payload.account not in accounts:
            raise HTTPException(
                status_code=400,
                detail=f"'{payload.account}' is not a configured account",
            )
        if payload.account == "__new__" and not (payload.new_account_description or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Please describe the new account or service",
            )

        category_data = {
            "platform": payload.platform,
            "source": payload.source,
            "account": payload.account,
            "new_account_description": payload.new_account_description,
        }

    # Any category with a config-defined question form contributes its
    # answers here — composes with the hardcoded branches above rather than
    # replacing them, so a brand-new category (no branch above) starts from
    # an empty dict and is filled entirely by this.
    category_data.update(_validate_category_answers(payload.category, payload.category_answers))

    # A team with configured problem types gets the field on every category,
    # not only the two IT-specific ones above. Validated against the list so
    # a stale or hand-crafted value can't be stored.
    team_problems = problem_types_for(payload.team)
    if team_problems and payload.problem_type:
        if payload.problem_type not in team_problems:
            raise HTTPException(
                status_code=400,
                detail=f"'{payload.problem_type}' is not a problem type for this team",
            )
        category_data["problem_type"] = payload.problem_type

    category_data = {k: v for k, v in category_data.items() if v}

    if payload.team not in team_ids():
        raise HTTPException(status_code=400, detail=f"Unknown team: {payload.team}")

    dept_list = departments()
    if payload.department and dept_list and payload.department not in dept_list:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown department: {payload.department}",
        )

    # An asset on a team that doesn't use them is dropped rather than
    # rejected: the field isn't shown there, so a value can only arrive from
    # a stale form, and failing the submission would lose the whole ticket.
    asset_id = payload.asset_id or None
    if asset_id and not shows_asset_field(payload.team):
        asset_id = None

    # create() returns the full record, not an id.
    ticket = TicketDB.create(
        subject=payload.subject,
        description=payload.description,
        reporter_id=reporter_id,
        priority=payload.priority,
        category=payload.category,
        room_name=payload.room_name,
        asset_id=asset_id,
        category_data=category_data or None,
    )

    # TicketDB.create() predates teams, and TicketDB.update() allowlists its
    # columns (team isn't in it — a kwarg it doesn't know is silently
    # dropped, not an error). One direct statement, no signature changes.
    _set_ticket_team(ticket["id"], payload.team)
    if payload.department:
        _set_ticket_department(ticket["id"], payload.department)
    ticket = TicketDB.get(ticket["id"])

    log_event(log, logging.INFO, "Ticket created",
        ticket_id=ticket["id"], ticket_number=ticket.get("ticket_number"),
        user=user["username"], reporter_id=reporter_id,
        on_behalf=(reporter_id != user["id"]),
        action="ticket_created",
        team=payload.team, category=payload.category, priority=payload.priority)

    # Tell the reporter, the assignee (if any) and the team's staff — queued
    # so a slow or unreachable mail server never holds up ticket creation.
    background.add_task(_notify_ticket_created, dict(ticket), payload.team)

    return {"id": ticket["id"], "ticket": ticket}


# ── Update ───────────────────────────────────────────────────────────────

@router.patch("/tickets/{ticket_id}")
def update_ticket(
    ticket_id: int,
    payload: TicketUpdate,
    background: BackgroundTasks,
    user: dict = Depends(require_auth),
):
    ticket = TicketDB.get(ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    is_manager = _can_manage_ticket(ticket, user)
    is_reporter = ticket["reporter_id"] == user["id"]

    # A reporter may close their OWN ticket, and nothing else — not reassign,
    # not reprioritise, not reopen a closed one, not rename it. The request
    # has to be a pure "close": status=closed with every other field left
    # unset. Anything more only staff can do.
    reporter_self_close = (
        not is_manager
        and is_reporter
        and payload.status == "closed"
        and payload.priority is None
        and payload.team is None
        and payload.category is None
        and payload.assigned_to_id is None
        and payload.subject is None
    )

    if reporter_self_close:
        if ticket.get("status") != "closed":
            _reporter_close(ticket_id)
            TicketDB.log_activity(
                ticket_id, user["id"], "changed status to closed",
                f"Status: {ticket.get('status') or '—'} → closed (closed by reporter)",
            )
            log_event(log, logging.INFO, "Ticket closed by reporter",
                ticket_id=ticket_id, ticket_number=ticket.get("ticket_number"),
                user=user["username"], action="ticket_status_changed",
                team=ticket.get("team") or DEFAULT_TEAM,
                old_status=ticket.get("status"), new_status="closed")
        return {
            "ticket": TicketDB.get(ticket_id),
            "activity": TicketDB.get_activity(ticket_id),
        }

    if not is_manager:
        raise HTTPException(
            status_code=403,
            detail="Only this team's staff can update the ticket",
        )

    # Moving a ticket between teams. Gated by the same manage-check above —
    # a misfiled ticket shouldn't need an admin just to reach the right
    # queue, so this team's staff (or an admin) can reroute it themselves.
    target_team = ticket.get("team") or DEFAULT_TEAM
    if payload.team and payload.team != target_team:
        if payload.team not in team_ids():
            raise HTTPException(status_code=400, detail=f"Unknown team: {payload.team}")
        target_team = payload.team

    # The category and assignee only make sense within one team's setup.
    # Whether or not the team itself is changing this call, both are
    # checked against whichever team the ticket ends up on — so a category
    # left over from the old team, or an assignee who isn't on the new one,
    # can't silently ride along.
    target_category = (
        payload.category if payload.category is not None else ticket.get("category")
    )
    valid_categories = categories_for(target_team)
    if target_category and valid_categories and target_category not in valid_categories:
        raise HTTPException(
            status_code=400,
            detail=f"'{target_category}' is not a category on the {target_team} team",
        )

    if payload.assigned_to_id is not None:
        if payload.assigned_to_id not in _assignable_for_team(target_team):
            raise HTTPException(
                status_code=400,
                detail="That person isn't assignable on this ticket's team",
            )

    # Subject edit — staff/admin only (this whole branch is already past the
    # manage check). Written directly, like department, so it can't null any
    # other column. _describe_changes records the before/after for the trail.
    if payload.subject is not None:
        new_subject = payload.subject.strip()
        if not new_subject:
            raise HTTPException(status_code=400, detail="Subject cannot be empty")
        if new_subject != (ticket.get("subject") or ""):
            _set_ticket_subject(ticket_id, new_subject)

    moved_tasks = 0
    if target_team != (ticket.get("team") or DEFAULT_TEAM):
        moved_tasks = _set_ticket_team(ticket_id, target_team)

    # A closed ticket with no owner is one nobody is accountable for, and a
    # close with no explanation is a dead end for whoever reads it next.
    if payload.status == "closed":
        assignee = payload.assigned_to_id or ticket.get("assigned_to_id")
        if not assignee:
            raise HTTPException(
                status_code=400,
                detail="Assign this ticket to someone before closing it",
            )
        if not TicketDB.get_comments(ticket_id):
            raise HTTPException(
                status_code=400,
                detail="Add a comment explaining the resolution before closing",
            )

        # A closed ticket with live tasks hanging off it is work that just lost
        # its reason to be tracked. Finish or cancel the tasks first.
        open_tasks = [
            tk for tk in TaskDB.get_by_ticket(ticket_id)
            if tk.get("status") not in ("completed", "cancelled")
        ]
        if open_tasks:
            numbers = ", ".join(tk.get("task_number", "?") for tk in open_tasks)
            raise HTTPException(
                status_code=400,
                detail=(
                    f"This ticket has {len(open_tasks)} open task(s): {numbers}. "
                    "Complete or cancel them before closing the ticket."
                ),
            )

    # Work out what changed before writing, while the old values are still
    # the stored ones.
    changes = _describe_changes(ticket, payload, target_team, moved_tasks)

    # SLA timestamps.
    #
    # These are what every average and compliance figure on the dashboard is
    # computed from — plain TicketDB.update() never writes them, so using it
    # here left ack_at/resolved_at/closed_at permanently NULL and every SLA
    # number at zero. update_with_timestamps() is the method that sets them;
    # 'CURRENT_TIMESTAMP' is its sentinel for "stamp it now".
    ack_at = ticket.get("ack_at")
    resolved_at = ticket.get("resolved_at")
    closed_at = ticket.get("closed_at")

    # First assignment is the acknowledgement: someone has picked it up.
    if not ack_at and payload.assigned_to_id and not ticket.get("assigned_to_id"):
        ack_at = "CURRENT_TIMESTAMP"

    # Only stamp on the transition into the state, never on a re-save, or a
    # second save would move the clock and quietly improve the SLA figures.
    if payload.status == "resolved" and ticket.get("status") != "resolved":
        resolved_at = "CURRENT_TIMESTAMP"

    if payload.status == "closed" and ticket.get("status") != "closed":
        closed_at = "CURRENT_TIMESTAMP"

    # Only touch the status/priority/category/assignee columns when at least
    # one of them was actually sent. A subject-only edit (the new staff rename)
    # sends none of them, and passing all-None here would re-run the column
    # update for no reason — skip it so a rename stays a rename.
    core_present = any(
        v is not None
        for v in (payload.status, payload.priority, payload.category, payload.assigned_to_id)
    )
    if core_present:
        TicketDB.update_with_timestamps(
            ticket_id,
            status=payload.status,
            priority=payload.priority,
            category=payload.category,
            assigned_to_id=payload.assigned_to_id,
            ack_at=ack_at,
            resolved_at=resolved_at,
            closed_at=closed_at,
        )

    # One activity row per save, listing every field that moved. A save that
    # changed nothing writes nothing.
    if changes:
        # Status changes are what people scan the trail for, so they get their
        # own verb rather than being buried in a generic "updated".
        status_change = payload.status is not None and payload.status != ticket.get("status")
        action = f"changed status to {payload.status}" if status_change else "updated"
        TicketDB.log_activity(ticket_id, user["id"], action, " · ".join(changes))

        log_event(log, logging.INFO, "Ticket updated",
            ticket_id=ticket_id, ticket_number=ticket.get("ticket_number"),
            user=user["username"], action="ticket_status_changed" if status_change else "ticket_updated",
            team=target_team, changes=changes,
            old_status=ticket.get("status"), new_status=payload.status if status_change else ticket.get("status"))

    updated = TicketDB.get(ticket_id)

    # A new or changed assignee gets told the ticket is theirs. Only on an
    # actual change, so re-saving other fields doesn't re-mail the assignee.
    if payload.assigned_to_id and payload.assigned_to_id != ticket.get("assigned_to_id"):
        background.add_task(_notify_ticket_assigned, dict(updated))

    return {
        "ticket": updated,
        "activity": TicketDB.get_activity(ticket_id),
    }


# ── Comments ─────────────────────────────────────────────────────────────

@router.post("/tickets/{ticket_id}/comments", status_code=201)
def add_comment(
    ticket_id: int,
    payload: CommentCreate,
    background: BackgroundTasks,
    user: dict = Depends(require_auth),
):
    ticket = _load_or_404(ticket_id, user)

    if payload.is_internal and not _can_manage_ticket(ticket, user):
        raise HTTPException(
            status_code=403,
            detail="Only this team's staff can add internal notes",
        )

    # Signature is (ticket_id, user_id, body, is_internal, extra_emails).
    # add_comment iterates extra_emails, so it wants the list — joining it into
    # a string makes it iterate characters and insert one row per letter.
    TicketDB.add_comment(
        ticket_id=ticket_id,
        user_id=user["id"],
        body=payload.body,
        is_internal=int(payload.is_internal),
        extra_emails=payload.extra_emails or None,
    )

    # add_comment does not log anything itself, so the activity trail would show
    # a ticket that nobody ever commented on.
    # Include an excerpt: "commented" alone tells you an event happened but
    # not what it was, which means opening the comment list to understand any
    # entry in the trail.
    excerpt = (payload.body or "").strip().replace("\n", " ")
    if len(excerpt) > 80:
        excerpt = excerpt[:77] + "…"
    TicketDB.log_activity(
        ticket_id,
        user["id"],
        "internal note" if payload.is_internal else "commented",
        excerpt,
    )

    # First response: the first time a staff member replies where the reporter
    # can see it. sla_compliance() measures the first-response target against
    # this column, and nothing else in the app has ever written it — so that
    # half of every SLA figure was reading NULL and scoring zero.
    #
    # An internal note doesn't count: the reporter never sees it, so it isn't
    # a response to them.
    if (
        not ticket.get("first_response_at")
        and not payload.is_internal
        and _can_manage_ticket(ticket, user)
        and ticket.get("reporter_id") != user["id"]
    ):
        from modules.database import get_db
        with get_db() as c:
            c.execute(
                "UPDATE tickets SET first_response_at=NOW() WHERE id=%s",
                (ticket_id,),
            )
            c.commit()

    # @mentions. Parsed server-side from the comment body rather than trusted
    # from a client-supplied list: the body is what everyone will read, so it
    # is the only honest source for who was actually mentioned.
    mentioned = _parse_mentions(payload.body, ticket, ticket_id)
    if mentioned:
        names = ", ".join(u["display_name"] for u in mentioned)
        TicketDB.log_activity(ticket_id, user["id"], "mentioned", names)

    # Queue the mail instead of sending it inline. Talking to Exchange takes
    # seconds when the server is slow and blocks until it times out when it's
    # unreachable — and every waiting request holds a worker, which is what
    # made the whole app feel heavy rather than just this one action. The
    # comment is already saved; the notification is not worth making anyone
    # wait for.
    background.add_task(
        _notify_comment,
        ticket,
        payload.body,
        payload.is_internal,
        [dict(u) for u in mentioned],
        dict(user),
        list(payload.extra_emails or []),
    )

    return {
        "comments": _visible_comments(ticket, ticket_id, user),
        "activity": TicketDB.get_activity(ticket_id),
        "mentioned": [u["display_name"] for u in mentioned],
    }


def _notify_comment(
    ticket: dict,
    body: str,
    is_internal: bool,
    mentioned: list,
    author: dict,
    extra_emails: list,
) -> None:
    """
    Email the comment out: the usual recipients, plus anyone mentioned.

    Runs after the response is sent. Takes plain values rather than the
    request models, because those shouldn't outlive the request that made
    them. Errors are logged, never raised — the comment is already saved,
    and there is no longer a request to fail.
    """
    try:
        from modules.email_helper import send_comment_notification

        extra = list(extra_emails or [])
        extra += [u["email"] for u in mentioned
                  if u.get("email") and u["id"] != author["id"]]

        if is_internal:
            # send_comment_notification always adds the reporter and assignee
            # to its recipient list, so it must NOT be used for an internal
            # note — that would mail the note's text to the very person it is
            # being kept from. Go straight to the mail client with an explicit
            # recipient list instead.
            targets = [u["email"] for u in mentioned
                       if u.get("email") and u["id"] != author["id"]]
            if targets:
                from modules.exchange_client import exchange_client
                exchange_client.send_ticket_notification(
                    ticket=ticket,
                    action="commented",
                    recipients=list(set(targets)),
                    comment_text=body,
                )
            return

        # Fill in reporter/assignee addresses the ticket query doesn't carry,
        # so a public comment reaches the assignee and not only tagged users.
        _ensure_ticket_emails(ticket)
        send_comment_notification(ticket, body, extra_emails=extra or None)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(
            "Comment saved but notification failed for ticket %s: %s",
            ticket.get("id"), e,
        )


# ── Comment edit / delete ────────────────────────────────────────────────

class CommentEdit(BaseModel):
    body: str


def _own_comment_or_403(comment_id: int, ticket_id: int, user: dict) -> dict:
    """
    You may edit or delete your own comment. An admin may touch any of them.

    Not IT staff generally — a comment is someone's words, and being able to
    rewrite a colleague's account of what happened is a different power from
    being able to manage a ticket.
    """
    comment = TicketDB.get_comment(comment_id)
    if not comment or comment["item_id"] != ticket_id:
        raise HTTPException(status_code=404, detail="Comment not found")

    if comment["user_id"] != user["id"] and user["role"] != "system_admin":
        raise HTTPException(
            status_code=403,
            detail="You can only edit your own comments",
        )

    return comment


@router.patch("/tickets/{ticket_id}/comments/{comment_id}")
def edit_comment(
    ticket_id: int,
    comment_id: int,
    payload: CommentEdit,
    user: dict = Depends(require_auth),
):
    """Edit a comment."""
    ticket = _load_or_404(ticket_id, user)
    comment = _own_comment_or_403(comment_id, ticket_id, user)

    if not payload.body.strip():
        raise HTTPException(status_code=400, detail="A comment cannot be empty")

    before = comment.get("body") or ""
    TicketDB.update_comment(comment_id, payload.body)

    def _clip(text):
        text = (text or "").strip().replace("\n", " ")
        return text[:57] + "…" if len(text) > 60 else text

    # Both versions, because the point of auditing an edit is knowing what the
    # text used to say — the new version is already visible in the comment.
    TicketDB.log_activity(
        ticket_id, user["id"], "edited a comment",
        f'"{_clip(before)}" → "{_clip(payload.body)}"',
    )

    return {
        "comments": _visible_comments(ticket, ticket_id, user),
        "activity": TicketDB.get_activity(ticket_id),
    }


@router.delete("/tickets/{ticket_id}/comments/{comment_id}")
def delete_comment(
    ticket_id: int,
    comment_id: int,
    user: dict = Depends(require_auth),
):
    """Delete a comment."""
    ticket = _load_or_404(ticket_id, user)
    comment = _own_comment_or_403(comment_id, ticket_id, user)

    # Record the text before it goes: once deleted, this log line is the only
    # remaining evidence of what was there.
    gone = (comment.get("body") or "").strip().replace("\n", " ")
    if len(gone) > 80:
        gone = gone[:77] + "…"
    author = UserDB.get_user(comment.get("user_id"))
    detail = f'"{gone}"'
    if author and comment.get("user_id") != user["id"]:
        detail += f" (by {author.get('display_name')})"

    TicketDB.delete_comment(comment_id)
    TicketDB.log_activity(ticket_id, user["id"], "deleted a comment", detail)

    return {
        "comments": _visible_comments(ticket, ticket_id, user),
        "activity": TicketDB.get_activity(ticket_id),
    }


# ── Attachments ──────────────────────────────────────────────────────────

@router.post("/tickets/{ticket_id}/attachments", status_code=201)
async def upload_attachment(
    ticket_id: int,
    file: UploadFile = File(...),
    user: dict = Depends(require_auth),
):
    """
    Upload a file to a ticket.

    Multipart, not JSON — a file is bytes, and forcing it through base64 to fit
    a JSON body would inflate it by a third for no benefit.
    """
    _load_or_404(ticket_id, user)

    content = await file.read()

    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"That file is larger than {MAX_UPLOAD_MB}MB",
        )

    if not content:
        raise HTTPException(status_code=400, detail="That file is empty")

    os.makedirs(UPLOAD_DIR, exist_ok=True)

    # Store under a generated name. Two people uploading `screenshot.png` must
    # not overwrite each other, and a filename from a browser is not something
    # to trust as a path.
    ext = os.path.splitext(file.filename or "")[1]
    stored_name = f"{uuid.uuid4()}{ext}"

    with open(os.path.join(UPLOAD_DIR, stored_name), "wb") as f:
        f.write(content)

    TicketDB.add_attachment(
        ticket_id=ticket_id,
        original_name=file.filename,
        stored_name=stored_name,
        file_size=len(content),
        uploaded_by=user["id"],
    )
    size_kb = max(1, len(content) // 1024)
    TicketDB.log_activity(
        ticket_id, user["id"], "uploaded",
        f"{file.filename} ({size_kb} KB)",
    )

    return {"attachments": TicketDB.get_attachments(ticket_id)}


# ── Collaborators ────────────────────────────────────────────────────────

@router.post("/tickets/{ticket_id}/collaborators", status_code=201)
def add_collaborator(
    ticket_id: int,
    user_id: int,
    user: dict = Depends(require_auth),
):
    ticket = TicketDB.get(ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    if not _can_manage_ticket(ticket, user) and ticket["reporter_id"] != user["id"]:
        raise HTTPException(
            status_code=403,
            detail="Only the reporter or this team's staff can add collaborators",
        )

    _reject_if_finished(ticket, "adding collaborators")

    added = UserDB.get_user(user_id)
    TicketDB.add_collaborator(ticket_id, user_id, user["id"])
    TicketDB.log_activity(
        ticket_id, user["id"], "added collaborator",
        (added or {}).get("display_name") or f"user #{user_id}",
    )
    return {
        "collaborators": TicketDB.get_collaborators(ticket_id),
        "activity": TicketDB.get_activity(ticket_id),
    }


@router.delete("/tickets/{ticket_id}/collaborators/{user_id}")
def remove_collaborator(
    ticket_id: int,
    user_id: int,
    user: dict = Depends(require_auth),
):
    ticket = TicketDB.get(ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    if not _can_manage_ticket(ticket, user) and ticket["reporter_id"] != user["id"]:
        raise HTTPException(
            status_code=403,
            detail="Only the reporter or this team's staff can remove collaborators",
        )

    # Removal is deliberately still allowed on a finished ticket: taking
    # access away is never the direction that needs guarding.
    removed = UserDB.get_user(user_id)
    TicketDB.remove_collaborator(ticket_id, user_id)
    TicketDB.log_activity(
        ticket_id, user["id"], "removed collaborator",
        (removed or {}).get("display_name") or f"user #{user_id}",
    )
    return {
        "collaborators": TicketDB.get_collaborators(ticket_id),
        "activity": TicketDB.get_activity(ticket_id),
    }


# ── Send to another system ───────────────────────────────────────────────

@router.post("/tickets/{ticket_id}/send")
def send_ticket(
    ticket_id: int,
    payload: TicketSend,
    user: dict = Depends(require_auth),
):
    """
    Send the ticket to the configured outbound webhook, which opens a task.

    Sent within the request rather than queued: the person clicking needs to
    know whether the other system took it.
    """
    ticket = _load_or_404(ticket_id, user)
    if not _can_manage_ticket(ticket, user):
        raise HTTPException(
            status_code=403, detail="Only this team's staff can send this ticket"
        )

    target = outbound_webhook.target()
    if not target:
        raise HTTPException(status_code=404, detail="No outbound webhook is configured")

    _reject_if_finished(ticket, f"sending it to {target['name']}")

    project = payload.project_name.strip()
    if not project:
        raise HTTPException(status_code=400, detail="Project name is required")
    # The ticket's team decides, for admins too.
    team = ticket.get("team") or DEFAULT_TEAM
    if project not in target["projects"].get(team, []):
        raise HTTPException(
            status_code=403,
            detail=f"The ticket's team can't send to this project: {project}",
        )

    fields = dict(ticket_id=ticket_id, ticket_number=ticket.get("ticket_number"),
                  user=user["username"], target=target["name"], project=project)
    try:
        outbound_webhook.send_ticket(ticket, project)
    except outbound_webhook.WebhookError as e:
        log_event(log, logging.WARNING, "Ticket webhook failed",
                  action="ticket_send_failed", error=str(e), **fields)
        raise HTTPException(status_code=502, detail=str(e))

    log_event(log, logging.INFO, "Ticket sent by webhook", action="ticket_sent", **fields)
    TicketDB.log_activity(
        ticket_id, user["id"], "sent by webhook", f"{target['name']}: {project}"
    )
    return {"activity": TicketDB.get_activity(ticket_id)}
