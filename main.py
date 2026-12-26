"""
ParkMaster V4 - FastAPI Version
Main Application Entry Point

Modular architecture with separated route modules
"""
# force UTF-8 enciding
import sys
import io

# Set UTF-8 as default encoding 
if sys.platform == 'win32':
        # reconfigure stdout and stderr to use UTF-8
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
        
        # Set environment variable for subprocess
        import os
        os.environ ['PYTHONENCODING'] = 'utf-8'
        
from fastapi import FastAPI, Request, Depends, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware
from utils.auth import require_admin
from utils.helpers import get_context, templates, flash
import os
import logging
from routes import language
from routes import api_v1, api_tickets, api_tasks, api_analysis, api_admin, api_sso, api_webhook
from modules.log_setup import configure_logging

configure_logging()   # writes logs/app.jsonl by default




#configure logging to use UTF-8
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

# Import configuration and database
from modules.database import init_database
from modules.config import config
from modules.signing_keys import jwt_signing_key, session_signing_key

# Refuse to start without strong signing keys (raises RuntimeError).
jwt_signing_key()
session_signing_key()

# Import route modules
# auth_router / tickets_router / tasks_router / admin_router / analysis_router
# are the pre-React Jinja routers. None of them are registered below (every
# app.include_router() call for them was already commented out) — the React
# frontend + the api_* routers above are what actually serve those pages now.
# requests_router (the deprecated request feature) is gone the same way
# RequestDB is gone from database.py — removed here rather than left as an
# import nothing still uses.
from routes import api_router

# ============================================================================
# APPLICATION SETUP
# ============================================================================

app = FastAPI(title=config.app_name, version=config.version)

app.include_router(language.router)
app.include_router(api_v1.router)
app.include_router(api_tickets.router)
app.include_router(api_tasks.router)
app.include_router(api_analysis.router)
app.include_router(api_admin.router)
app.include_router(api_sso.router, tags=["SSO"])
app.include_router(api_webhook.router)

# Session middleware — still needed: the surviving Jinja page below
# (/admin/test-email) uses flash(), which is session-backed. The rest of the
# app's own auth is the separate JWT-in-cookie system in utils.auth, not this.
app.add_middleware(
    SessionMiddleware,
    secret_key=session_signing_key()
)

# Static files
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# ============================================================================
# REGISTER ROUTE MODULES
# ============================================================================

# API routes (/api/*)
app.include_router(api_router, tags=["API"])

# ============================================================================
# Test email section
# ============================================================================
@app.get("/admin/test-email", response_class=HTMLResponse)
async def test_email_form(request: Request, user: dict = Depends(require_admin)):
    """Test email configuration"""
    ctx = get_context(request)
    return templates.TemplateResponse(request, "test_email.html", ctx)


@app.post("/admin/test-email")
async def send_test_email(
    request: Request,
    to_email: str = Form(...),
    user: dict = Depends(require_admin)
):
    """Send test email"""
    from modules.exchange_client import exchange_client
    
    success = exchange_client.send_email(
        to_addresses=[to_email],
        subject="ParkMaster Email Test",
        body=f"""
        <h2>Email Test Successful!</h2>
        <p>This is a test email from ParkMaster IT Helpdesk.</p>
        <p>If you're reading this, your Exchange integration is working correctly.</p>
        <p>Sent by: {user['display_name']} ({user['email']})</p>
        """,
        is_html=True
    )
    
    if success:
        flash(request, f"Test email sent successfully to {to_email}", "success")
    else:
        flash(request, "Failed to send test email. Check logs for details.", "danger")
    
    return RedirectResponse(url="/admin/test-email", status_code=302)


# ============================================================================
# STARTUP EVENT
# ============================================================================

@app.on_event("startup")
async def startup_event():
    """Initialize database on startup"""
    # Only touches Postgres if config.yaml's postgres: block actually looks
    # filled in (a real name, not a placeholder) — so this is safe to leave
    # in place whether modules/database.py is the SQLite or Postgres
    # version. If it's the Postgres version and this block isn't
    # configured, init_database() below will still fail — that's expected;
    # filling in real credentials is a separate, deliberate step.
    pg_cfg = getattr(config, "postgres", None) or {}
    if pg_cfg.get("name"):
        from modules.pg_db import init_pool
        init_pool()
    init_database()
    print(f"✓ {config.app_name} version {config.version} started successfully")
    print(f"✓ App name: {config.app_name}")
    print("✓ Database initialized")


# ── Serve React's static assets ──
app.mount("/assets", StaticFiles(directory="dist/assets"), name="react-assets")

# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

import os as _os
_INDEX_CACHE = {"mtime": None, "html": None}


def _read_index_html():
    """Read dist/index.html once and re-read only when it changes on disk."""
    try:
        mt = _os.path.getmtime("dist/index.html")
    except OSError:
        return None
    if _INDEX_CACHE["mtime"] != mt:
        with open("dist/index.html", encoding="utf-8") as f:
            _INDEX_CACHE["html"] = f.read()
        _INDEX_CACHE["mtime"] = mt
    return _INDEX_CACHE["html"]


@app.get("/{full_path:path}")
async def serve_react(full_path: str):
    """Anything not claimed by an API route or a remaining Jinja route falls
    through to React, which resolves the path client-side.

    Branding (product name + favicon) is injected from config.yaml into the
    served index.html, so renaming the product or swapping the favicon is a
    config change + restart, not a rebuild. The React app reads the product
    name from window.__BRANDING__ (see src/branding.js)."""
    import html as _html
    import json as _json
    import re as _re

    doc = _read_index_html()
    if doc is None:
        return FileResponse("dist/index.html")

    brand = (getattr(config, "_config", {}) or {}).get("branding", {}) or {}
    app_name = brand.get("app_name") or "TicketMaster"
    favicon = brand.get("favicon") or "favicon.svg"

    # Tab title from config
    doc = _re.sub(r"<title>.*?</title>",
                  f"<title>{_html.escape(app_name)}</title>",
                  doc, count=1, flags=_re.S)
    # Favicon filename from config (served from /static)
    doc = _re.sub(r'(<link\b[^>]*rel="icon"[^>]*href=")[^"]*(")',
                  rf"\g<1>/static/{favicon}\g<2>",
                  doc, count=1)
    # Expose branding to the SPA before its bundle runs
    inject = ("<script>window.__BRANDING__="
              + _json.dumps({"app_name": app_name, "favicon": favicon})
              + ";</script>")
    doc = doc.replace("</head>", inject + "\n</head>", 1)

    return HTMLResponse(doc)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8040,
        reload=True
    )
