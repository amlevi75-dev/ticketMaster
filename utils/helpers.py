"""
Shared helpers: Jinja templates, request context, flash messages, uploads.

RECONSTRUCTED — see utils/auth.py's module docstring for what that means.
templates/get_context/flash/save_attachment are used by the few surviving
Jinja routes (main.py's /admin/test-email); every React-served page doesn't
touch this file at all.
"""
import logging
import os
import uuid
from typing import Optional

from fastapi import Request
from fastapi.templating import Jinja2Templates

from modules.config import config

log = logging.getLogger(__name__)

# FileSystemLoader doesn't require the directory to exist at construction —
# only when a specific template is actually rendered. So this is safe even
# if templates/ is missing entirely, as long as nothing tries to render.
templates = Jinja2Templates(directory="templates")


def get_context(request: Request) -> dict:
    """Base context every Jinja page gets: current session user, branding,
    and any flashed messages waiting to be shown once."""
    return {
        "request": request,
        "user": request.session.get("user"),
        "app_name": getattr(config, "app_name", ""),
        "company_name": getattr(config, "company_name", ""),
        "version": getattr(config, "version", ""),
        "messages": _pop_flashes(request),
    }


def flash(request: Request, message: str, category: str = "info") -> None:
    """Queue a one-time message, shown on the next page render then cleared."""
    request.session.setdefault("_flashes", []).append(
        {"message": message, "category": category}
    )


def _pop_flashes(request: Request) -> list:
    return request.session.pop("_flashes", [])


def save_attachment(file, upload_dir: Optional[str] = None) -> dict:
    """
    Write an uploaded file to disk under a randomised name (so two people
    uploading "screenshot.png" don't collide), and return what the caller
    needs to record it: TicketDB.add_attachment(ticket_id, original_name,
    stored_name, file_size, uploaded_by) takes exactly this shape.
    """
    upload_dir = upload_dir or getattr(config, "upload_path", "uploads")
    os.makedirs(upload_dir, exist_ok=True)

    original_name = file.filename
    ext = os.path.splitext(original_name)[1]
    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest_path = os.path.join(upload_dir, stored_name)

    content = file.file.read()
    with open(dest_path, "wb") as f:
        f.write(content)

    return {
        "original_name": original_name,
        "stored_name": stored_name,
        "file_size": len(content),
    }
