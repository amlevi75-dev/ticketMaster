"""
JSON API — tasks.

Tasks are IT-only, same as the Jinja routes: every endpoint here depends on
require_it, not require_auth.

The two status rules from the Jinja route are enforced server-side, because a
rule that only lives in the UI is not a rule:
  - completing or cancelling requires at least one comment
  - a completed or cancelled task cannot be reopened
"""

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel

from modules.database import TaskDB, TicketDB, UserDB
from utils.teams import DEFAULT_TEAM, user_team, visible_team_filter
from utils.auth import can_manage, require_it

import logging

try:
    from modules.email_helper import (
        send_task_comment_notification,
        send_task_created_notification,
    )
    EMAIL_ENABLED = True
except ImportError:
    EMAIL_ENABLED = False
    logging.warning("Email helper not available for tasks")

router = APIRouter(prefix="/api/v1", tags=["api-tasks"])

CLOSED_STATES = ("completed", "cancelled")


# ── Schemas ──────────────────────────────────────────────────────────────

class TaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    assigned_to: int
    priority: str = "medium"
    due_date: Optional[str] = None
    related_ticket_id: Optional[int] = None
    related_request_id: Optional[int] = None


class StatusUpdate(BaseModel):
    status: str


class CommentCreate(BaseModel):
    body: str
    is_internal: bool = False


# ── Access ───────────────────────────────────────────────────────────────

def _can_manage_task(task: dict, user: dict) -> bool:
    """Staff powers over a task belong to its team's staff (and admins)."""
    if user["role"] == "system_admin":
        return True
    if not can_manage(user):
        return False
    return (task.get("team") or DEFAULT_TEAM) == user_team(user)


def _load_or_404(task_id: int, user: dict) -> dict:
    """Visible to its assignee, its creator, or its team's staff."""
    task = TaskDB.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if (
        task["assigned_to"] != user["id"]
        and task["created_by"] != user["id"]
        and not _can_manage_task(task, user)
    ):
        raise HTTPException(status_code=403, detail="You don't have access to this task")

    return task


# ── List ─────────────────────────────────────────────────────────────────

@router.get("/tasks")
async def list_tasks(request: Request, user: dict = Depends(require_it)):
    """
    Task list.

    `view` picks the source list — assigned to me, created by me, or all.
    Status is passed to the database method; priority, assignment, and the time
    window are applied afterwards, since the list methods only take status.
    """
    q = request.query_params

    view = q.get("view", "assigned")
    status = q.get("status", "")
    priority = q.get("priority", "")
    assignment = q.get("assignment", "")
    days = q.get("days", "")

    db_status = status if status and status != "all" else None

    if view == "created":
        tasks = TaskDB.list_created_by_me(user["id"], db_status)
    elif view == "all":
        tasks = TaskDB.list_all(db_status)
        # "All tasks" means all of *your team's* tasks. Admins see every team
        # and can narrow with ?team=.
        team_scope = visible_team_filter(user, q.get("team", ""))
        if team_scope:
            tasks = [t for t in tasks
                     if (t.get("team") or DEFAULT_TEAM) == team_scope]
    else:  # assigned
        tasks = TaskDB.list_my_tasks(user["id"], db_status)

    if priority:
        tasks = [t for t in tasks if t.get("priority") == priority]

    if assignment == "assigned":
        tasks = [t for t in tasks if t.get("assigned_to")]
    elif assignment == "unassigned":
        tasks = [t for t in tasks if not t.get("assigned_to")]

    if days:
        from datetime import datetime, timedelta
        try:
            cutoff = (datetime.now() - timedelta(days=int(days))).strftime("%Y-%m-%d")
            tasks = [t for t in tasks
                     if (t.get("created_at") or "")[:10] >= cutoff]
        except ValueError:
            pass  # a bad `days` value should not empty the list

    return {"tasks": tasks, "can_manage": can_manage(user)}


# ── Form options ─────────────────────────────────────────────────────────

@router.get("/tasks/options")
async def task_options(
    ticket_id: Optional[int] = None,
    request_id: Optional[int] = None,
    user: dict = Depends(require_it),
):
    """
    What the new-task form needs.

    If the task is being opened from a ticket or a request, that record comes
    back too, so the form can show what it is being attached to.
    """
    return {
        "assignable": UserDB.get_assignable_users(),
        "ticket": TicketDB.get(ticket_id) if ticket_id else None,
        # The request feature is gone entirely; request_id/linked_request
        # are kept in the signature and response shape only so nothing that
        # still passes/expects them breaks, but there's nothing left to look up.
        "linked_request": None,
    }


# ── Detail ───────────────────────────────────────────────────────────────

@router.get("/tasks/{task_id}")
async def get_task(task_id: int, user: dict = Depends(require_it)):
    """One task, with its comments."""
    task = _load_or_404(task_id, user)

    return {
        "task": task,
        "comments": TaskDB.get_comments(task_id),
        "can_manage": _can_manage_task(task, user),
        "is_assignee": task["assigned_to"] == user["id"],
    }


# ── Create ───────────────────────────────────────────────────────────────

@router.post("/tasks", status_code=201)
async def create_task(
    payload: TaskCreate,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_it),
):
    """Create a task and notify the assignee."""
    # A finished ticket shouldn't grow new work. The close rule already
    # refuses to close a ticket with open tasks, so allowing this would let
    # someone attach a task to a closed ticket and produce a state the close
    # rule was written to prevent.
    if payload.related_ticket_id:
        parent_ticket = TicketDB.get(payload.related_ticket_id)
        if not parent_ticket:
            raise HTTPException(status_code=404, detail="Linked ticket not found")
        if parent_ticket.get("status") in ("closed", "resolved"):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Ticket {parent_ticket.get('ticket_number')} is "
                    f"{parent_ticket['status']}. Reopen it before adding tasks."
                ),
            )

    task_id = TaskDB.create(
        title=payload.title,
        # The Jinja form falls back to the title when no description is given,
        # and the column is NOT NULL. Keep that.
        description=payload.description or payload.title,
        created_by=user["id"],
        assigned_to=payload.assigned_to,
        priority=payload.priority,
        due_date=payload.due_date or None,
        related_ticket_id=payload.related_ticket_id or None,
        related_request_id=payload.related_request_id or None,
    )

    # The task belongs to whichever team owns the linked ticket; a standalone
    # task belongs to its creator's team. TaskDB.create() predates teams, so
    # the column is set directly.
    if payload.related_ticket_id:
        parent = TicketDB.get(payload.related_ticket_id)
        team = (parent or {}).get("team") or user_team(user)
    else:
        team = user_team(user)

    from modules.database import get_db
    with get_db() as c:
        c.execute("UPDATE tasks SET team=%s WHERE id=%s", (team, task_id))
        c.commit()

    task = TaskDB.get(task_id)

    if EMAIL_ENABLED:
        try:
            background_tasks.add_task(send_task_created_notification, task)
        except Exception as e:
            logging.error(f"Failed to send task creation email: {e}")

    return {"id": task_id, "task": task}


# ── Status ───────────────────────────────────────────────────────────────

@router.patch("/tasks/{task_id}/status")
async def update_status(
    task_id: int,
    payload: StatusUpdate,
    user: dict = Depends(require_it),
):
    """
    Change a task's status.

    Two rules, both enforced here rather than in the UI:
      - closing a task requires an explanation, so at least one comment
      - a closed task stays closed
    """
    task = TaskDB.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task["assigned_to"] != user["id"] and not _can_manage_task(task, user):
        raise HTTPException(
            status_code=403,
            detail="Only the assigned person can change this task's status",
        )

    status = payload.status

    if status in CLOSED_STATES and task["status"] not in CLOSED_STATES:
        if not TaskDB.get_comments(task_id):
            raise HTTPException(
                status_code=400,
                detail=f"Add a comment explaining why before marking this {status}",
            )

    if task["status"] in CLOSED_STATES and status not in CLOSED_STATES:
        raise HTTPException(
            status_code=400,
            detail="A completed or cancelled task cannot be reopened",
        )

    TaskDB.update_status(task_id, status, user["id"])
    return {"task": TaskDB.get(task_id)}


# ── Comments ─────────────────────────────────────────────────────────────

@router.post("/tasks/{task_id}/comments", status_code=201)
async def add_comment(
    task_id: int,
    payload: CommentCreate,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_it),
):
    """Add a comment to a task."""
    task = _load_or_404(task_id, user)

    TaskDB.add_comment(task_id, user["id"], payload.body, int(payload.is_internal))

    if EMAIL_ENABLED:
        # Backgrounded, unlike the Jinja route, so a slow mail server does not
        # hold up the response.
        try:
            background_tasks.add_task(
                send_task_comment_notification, task, payload.body
            )
        except Exception as e:
            logging.error(f"Failed to send task comment email: {e}")

    return {"comments": TaskDB.get_comments(task_id)}
