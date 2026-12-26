"""
Inbound webhook — lets other systems open tickets.

    POST /api/v1/webhooks/tickets
    Authorization: Bearer <token>
    {"team", "category", "severity", "title", "description"}

Callers are machines, so there is no session cookie here: each source system
has its own token in config.yaml's `webhooks:` block, and tickets it opens are
reported by that source's configured user. With no sources configured the
endpoint refuses everything. See WEBHOOK.md.
"""
import hmac
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from modules.config import config
from modules.database import TicketDB, UserDB
from modules.log_setup import log_event
from routes.api_tickets import (
    _license_expired,
    _notify_ticket_created,
    _set_ticket_team,
)
from utils.teams import all_teams, categories_for

router = APIRouter(prefix="/api/v1/webhooks", tags=["api-webhooks"])
log = logging.getLogger(__name__)

# Rejects the "..." placeholder from the reference config, and anything guessable.
MIN_TOKEN_LENGTH = 32


class WebhookTicket(BaseModel):
    team: str
    category: str
    severity: str
    title: str = Field(max_length=300)
    description: str = Field(max_length=20000)


def _match(value: str, options):
    """The configured spelling of `value`, ignoring case, or None."""
    wanted = value.strip().casefold()
    return next((o for o in options if str(o).casefold() == wanted), None)


def require_webhook_source(request: Request) -> dict:
    """FastAPI dependency: the configured source this token belongs to, or 401."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    supplied = token.strip().encode("utf-8")
    if scheme.lower() == "bearer" and supplied:
        for source in config.webhook_sources:
            expected = str(source.get("token") or "").encode("utf-8")
            if len(expected) >= MIN_TOKEN_LENGTH and hmac.compare_digest(supplied, expected):
                return source

    log_event(log, logging.WARNING, "Webhook rejected: bad or missing token",
              action="webhook_auth_failed",
              client=request.client.host if request.client else None)
    raise HTTPException(
        status_code=401,
        detail="Invalid or missing webhook token",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post("/tickets", status_code=201)
def create_ticket_from_webhook(
    payload: WebhookTicket,
    background: BackgroundTasks,
    source: dict = Depends(require_webhook_source),
):
    source_name = source.get("name") or "webhook"

    if _license_expired():
        raise HTTPException(
            status_code=403,
            detail="The license has expired, so new tickets can't be opened.",
        )

    # One line: the title ends up in an email Subject header.
    title = " ".join(payload.title.split())
    description = payload.description.strip()
    for field, value in (("title", title), ("description", description)):
        if not value:
            raise HTTPException(status_code=400, detail=f"'{field}' must not be empty")

    # Errors list the valid values: whoever is integrating has no form to look at.
    team_ids = [t["id"] for t in all_teams()]
    team = _match(payload.team, team_ids)
    if team is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown team: {payload.team}. Valid: {', '.join(team_ids)}",
        )

    categories = categories_for(team)
    category = _match(payload.category, categories)
    if category is None:
        raise HTTPException(
            status_code=400,
            detail=(f"Unknown category for team {team}: {payload.category}. "
                    f"Valid: {', '.join(categories)}"),
        )

    priorities = config.ticket_priorities
    priority = _match(payload.severity, priorities)
    if priority is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown severity: {payload.severity}. Valid: {', '.join(priorities)}",
        )

    reporter = UserDB.by_username(source.get("reporter"))
    if not reporter:
        log_event(log, logging.ERROR, "Webhook source has no valid reporter user",
                  action="webhook_misconfigured", source=source_name)
        raise HTTPException(
            status_code=503,
            detail="This webhook source's reporter user is not configured correctly",
        )

    # A category's extra questions (category_forms) are not enforced: the
    # webhook contract has no way to answer them.
    created = TicketDB.create(
        subject=title,
        description=description,
        reporter_id=reporter["id"],
        priority=priority,
        category=category,
    )
    _set_ticket_team(created["id"], team)
    ticket = TicketDB.get(created["id"])

    TicketDB.log_activity(
        ticket["id"], reporter["id"], "created via webhook", f"Source: {source_name}"
    )
    log_event(log, logging.INFO, "Ticket created via webhook",
              ticket_id=ticket["id"], ticket_number=ticket.get("ticket_number"),
              user=reporter["username"], reporter_id=reporter["id"],
              action="ticket_created", source=source_name,
              team=team, category=category, priority=priority)

    background.add_task(_notify_ticket_created, dict(ticket), team)

    return {"id": ticket["id"], "ticket_number": ticket["ticket_number"]}
