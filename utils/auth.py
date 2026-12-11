"""
Authentication: JWT-in-httponly-cookie sessions.

RECONSTRUCTED. The production server this ran on is gone; this file was
never itself uploaded to me at any point in this project — only its
behavior, inferred from every other file across this whole project that
imports and calls it. This fulfills each contract observed:

    require_auth / require_it / require_admin   — FastAPI dependencies
    can_manage(user) / is_admin(user)            — plain boolean checks
    sign_in(response, user, remember) / sign_out(response)
    authenticate_user(username, password)        — AD first, local fallback

It is new code, not a restoration. If the original had any additional
behavior nothing else in this project ever exercised, that behavior is not
reproduced here — I only have what every call site's usage reveals.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Request

from modules.config import config

log = logging.getLogger(__name__)

COOKIE_NAME = "ym_token"
ALGORITHM = "HS256"
STAFF_ROLES = ("it_staff", "system_admin")


def _secret() -> str:
    secret = getattr(config, "jwt_secret", None)
    if not secret:
        log.warning(
            "config.jwt_secret is not set — falling back to an insecure "
            "placeholder. Anyone who can read the source can forge a login. "
            "Set jwt.secret in config.yaml before this is reachable by anyone."
        )
        return "insecure-placeholder-set-jwt-secret-in-config"
    return secret


# ── Session issuance ─────────────────────────────────────────────────────

def sign_in(response, user: dict, remember: bool = False) -> None:
    """
    Issue the session cookie for an authenticated user.

    Role, team, and display name are baked into the token itself —
    require_auth decodes and returns them directly, with no database hit on
    every request. The trade-off: a role or team change (an admin edit, an
    AD group change) only takes effect the next time that person signs in,
    not immediately on an already-open session. This matches the pattern
    already established for AD/SSO sync elsewhere in this project (role and
    team are re-derived once, at login, not continuously).
    """
    hours = getattr(config, "jwt_expire_hours", 8) or 8
    if remember:
        hours = max(hours, 24 * 30)

    now = datetime.now(timezone.utc)
    payload = {
        "id": user["id"],
        "username": user["username"],
        "display_name": user.get("display_name") or user["username"],
        "email": user.get("email"),
        "role": user.get("role", "user"),
        "team": user.get("team") or "it",
        "iat": now,
        "exp": now + timedelta(hours=hours),
    }
    token = jwt.encode(payload, _secret(), algorithm=ALGORITHM)

    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=hours * 3600,
        httponly=True,
        samesite="lax",
        secure=False,  # set True once the app is served over HTTPS
        path="/",
    )


def sign_out(response) -> None:
    """Clear the session cookie."""
    response.delete_cookie(COOKIE_NAME, path="/")


def _decode(token: str) -> dict:
    return jwt.decode(token, _secret(), algorithms=[ALGORITHM])


# ── Route dependencies ───────────────────────────────────────────────────

async def require_auth(request: Request) -> dict:
    """FastAPI dependency: the current authenticated user, or 401."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = _decode(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid session")

    return {
        "id": payload["id"],
        "username": payload["username"],
        "display_name": payload.get("display_name") or payload["username"],
        "email": payload.get("email"),
        "role": payload.get("role", "user"),
        "team": payload.get("team") or "it",
    }


async def require_it(user: dict = Depends(require_auth)) -> dict:
    """FastAPI dependency: must be IT staff (any team) or a system admin."""
    if user["role"] not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="IT staff access required")
    return user


async def require_admin(user: dict = Depends(require_auth)) -> dict:
    """FastAPI dependency: must be a system admin."""
    if user["role"] != "system_admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return user


def can_manage(user: dict) -> bool:
    """Plain check, not a dependency — is this user staff or an admin?"""
    return user.get("role") in STAFF_ROLES


def is_admin(user: dict) -> bool:
    """Plain check — is this user a system admin?"""
    return user.get("role") == "system_admin"


# ── Login dispatcher ─────────────────────────────────────────────────────

def authenticate_user(username: str, password: str) -> Optional[dict]:
    """
    AD first, local second — the order established throughout this project.
    An AD server that recognizes the user wins; a local password in
    user_passwords is the fallback, and the only path at all when
    active_directory.enabled is false.
    """
    if getattr(config, "ad_enabled", False):
        try:
            from modules.ad_auth import ad_auth
            info = ad_auth.authenticate(username, password)
            if info:
                user_id = ad_auth.sync_user_to_db(info)
                from modules.database import UserDB
                return UserDB.get(user_id)
        except Exception as e:
            log.warning(
                "AD authentication attempt failed for %r, falling back to "
                "local: %s", username, e,
            )

    from modules.database import UserDB
    return UserDB.authenticate(username, password)


# ── Legacy session-based helpers ─────────────────────────────────────────
# Backed the pre-JWT Jinja login flow (routes/auth.py). Nothing in the
# running app calls these anymore — that router was deliberately dropped
# from routes/__init__.py's imports because it was dead code — but they're
# kept in case anything still references them at import time.

def get_current_user(request: Request) -> Optional[dict]:
    """Session-based lookup for the old Jinja flow. The JWT-cookie flow
    (require_auth) is what every live route actually uses."""
    return request.session.get("user")


def set_session_user(request: Request, user: dict) -> None:
    raise NotImplementedError(
        "Session-based login was replaced by JWT-in-cookie auth — use sign_in() instead."
    )


def clear_session(request: Request) -> None:
    raise NotImplementedError(
        "Session-based logout was replaced by JWT-in-cookie auth — use sign_out() instead."
    )
