"""
Ticket/task notification emails — builds the message, exchange_client sends it.

RECONSTRUCTED — see utils/auth.py's module docstring. Function names and
signatures match every call site across this project:
    send_ticket_created_notification(ticket)
    send_ticket_assigned_notification(ticket)
    send_comment_notification(ticket, comment_text, extra_emails=None)
    send_task_created_notification(task)
    send_task_assigned_notification(task)
    send_task_completed_notification(task)
    send_task_comment_notification(task, comment_text)

Each respects the send_on_*/notify_reporter/notify_assignee flags under
exchange.settings in config.yaml, and is a no-op — not an error — when
exchange.enabled is false or a specific flag is off, so a disabled mail
config never blocks the action that triggered the notification.
"""
import logging
from html import escape

from modules.config import config
from modules.exchange_client import exchange_client

log = logging.getLogger(__name__)


def _settings() -> dict:
    return getattr(config, "exchange", {}).get("settings", {})


def _recipients(ticket_or_task: dict, reporter_key="reporter_email", assignee_key="assigned_email") -> list:
    """Collect whichever of reporter/assignee email the settings say to notify."""
    settings = _settings()
    out = []
    if settings.get("notify_reporter", True) and ticket_or_task.get(reporter_key):
        out.append(ticket_or_task[reporter_key])
    if settings.get("notify_assignee", True) and ticket_or_task.get(assignee_key):
        out.append(ticket_or_task[assignee_key])
    return list(dict.fromkeys(out))  # de-duplicate, keep order


# ── Tickets ──────────────────────────────────────────────────────────────

def send_ticket_created_notification(ticket: dict, extra_recipients=None) -> bool:
    if not _settings().get("send_on_ticket_create", True):
        return False
    recipients = _recipients(ticket)
    if extra_recipients:
        # Team staff who should learn a ticket landed in their queue, added
        # to the reporter/assignee the settings already select.
        recipients = list(dict.fromkeys(recipients + list(extra_recipients)))
    if not recipients:
        return False
    subject = f"[{ticket.get('ticket_number', '?')}] New ticket: {ticket.get('subject', '')}"
    body = f"""
        <h3>New ticket opened</h3>
        <p><b>{ticket.get('ticket_number', '?')}</b>: {escape(ticket.get('subject') or '')}</p>
        <p>{escape(ticket.get('description') or '')}</p>
        <p>Priority: {ticket.get('priority', '')} · Category: {ticket.get('category', '')}</p>
    """
    return exchange_client.send_email(recipients, subject, body, is_html=True)


def send_ticket_assigned_notification(ticket: dict) -> bool:
    if not _settings().get("send_on_assignment", True):
        return False
    recipients = _recipients(ticket)
    if not recipients:
        return False
    subject = f"[{ticket.get('ticket_number', '?')}] Ticket assigned: {ticket.get('subject', '')}"
    body = f"""
        <h3>Ticket assigned</h3>
        <p><b>{ticket.get('ticket_number', '?')}</b>: {ticket.get('subject', '')}</p>
        <p>Assigned to: {ticket.get('assigned_name', 'Unassigned')}</p>
    """
    return exchange_client.send_email(recipients, subject, body, is_html=True)


def send_comment_notification(ticket: dict, comment_text: str, extra_emails=None) -> bool:
    """
    The standard comment path — always includes the ticket's normal
    recipients (reporter/assignee), which is why api_tickets.py's internal
    (staff-only) notes go through exchange_client.send_ticket_notification
    directly instead: routing an internal note through this function would
    mail its contents to the very person it's meant to be hidden from.
    """
    if not _settings().get("send_on_comment_add", True):
        return False
    recipients = _recipients(ticket)
    if extra_emails:
        recipients = list(dict.fromkeys(recipients + list(extra_emails)))
    if not recipients:
        return False
    subject = f"[{ticket.get('ticket_number', '?')}] New comment: {ticket.get('subject', '')}"
    body = f"""
        <h3>New comment on {ticket.get('ticket_number', '?')}</h3>
        <blockquote>{comment_text}</blockquote>
    """
    return exchange_client.send_email(recipients, subject, body, is_html=True)


# ── Tasks ────────────────────────────────────────────────────────────────

def send_task_created_notification(task: dict) -> bool:
    if not _settings().get("send_on_task_create", True):
        return False
    recipients = _recipients(task, reporter_key="creator_email", assignee_key="assigned_email")
    if not recipients:
        return False
    subject = f"[{task.get('task_number', '?')}] New task: {task.get('title', '')}"
    body = f"""
        <h3>New task assigned to you</h3>
        <p><b>{task.get('task_number', '?')}</b>: {task.get('title', '')}</p>
        <p>{task.get('description', '')}</p>
    """
    return exchange_client.send_email(recipients, subject, body, is_html=True)


def send_task_assigned_notification(task: dict) -> bool:
    if not _settings().get("send_on_task_assign", True):
        return False
    recipients = _recipients(task, reporter_key="creator_email", assignee_key="assigned_email")
    if not recipients:
        return False
    subject = f"[{task.get('task_number', '?')}] Task assigned: {task.get('title', '')}"
    body = f"<h3>Task assigned</h3><p>{task.get('title', '')}</p>"
    return exchange_client.send_email(recipients, subject, body, is_html=True)


def send_task_completed_notification(task: dict) -> bool:
    if not _settings().get("send_on_task_complete", True):
        return False
    recipients = _recipients(task, reporter_key="creator_email", assignee_key="assigned_email")
    if not recipients:
        return False
    subject = f"[{task.get('task_number', '?')}] Task completed: {task.get('title', '')}"
    body = f"<h3>Task completed</h3><p>{task.get('title', '')}</p>"
    return exchange_client.send_email(recipients, subject, body, is_html=True)


def send_task_comment_notification(task: dict, comment_text: str) -> bool:
    if not _settings().get("send_on_task_comment", True):
        return False
    recipients = _recipients(task, reporter_key="creator_email", assignee_key="assigned_email")
    if not recipients:
        return False
    subject = f"[{task.get('task_number', '?')}] New comment: {task.get('title', '')}"
    body = f"<h3>New comment</h3><blockquote>{comment_text}</blockquote>"
    return exchange_client.send_email(recipients, subject, body, is_html=True)
