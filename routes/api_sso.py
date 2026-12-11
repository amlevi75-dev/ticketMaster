"""
SSO routes — ADFS via OIDC.

Two endpoints do the work: /login sends the user to ADFS, /callback receives
them back and turns the result into the same session cookie password login
issues. Nothing downstream knows or cares which path a user came in through.

Local login is deliberately left in place. If ADFS is the only way in, an ADFS
outage locks every user out of the helpdesk — including the people who would
be fixing it.
"""
import base64
import hashlib
import hmac
import json
import logging
import time

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from modules.config import config
from modules.log_setup import log_event
from modules.oidc_auth import OIDCError, oidc_client, sync_user, user_from_claims
from utils.auth import sign_in

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

# Holds state, nonce and PKCE verifier between the redirect out and the
# redirect back. Short-lived by design: it is only valid for the seconds the
# user spends on the ADFS page.
#
# Signed, not just httponly: an httponly cookie can't be read by page script,
# but it can still be *set* by anything that can write a cookie for this
# origin — a plain delimited string would trust whatever showed up under this
# name. Signing it means a forged value is rejected outright rather than
# merely being hard for an attacker to construct.
FLOW_COOKIE = "sso_flow"
FLOW_MAX_AGE = 600


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _flow_secret() -> str:
    # Reuses the session-signing secret rather than adding a second one to
    # configure and rotate — this cookie lives for ten minutes and never
    # leaves the server's own round trip, so sharing the key carries none of
    # the risk that reusing a long-lived secret would.
    return config.jwt_secret or "insecure-placeholder-set-jwt-secret-in-config"


def _sign_flow(data: dict) -> str:
    body = _b64u(json.dumps(data, separators=(",", ":")).encode())
    sig = hmac.new(_flow_secret().encode(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{_b64u(sig)}"


def _unsign_flow(token: str) -> dict | None:
    try:
        body, sig = token.split(".", 1)
    except ValueError:
        return None
    expect = _b64u(hmac.new(_flow_secret().encode(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expect):
        return None
    pad = "=" * (-len(body) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(body + pad))
    except Exception:
        return None
    if data.get("exp", 0) < time.time():
        return None
    return data


def _oidc_cfg() -> dict:
    return getattr(config, "oidc", None) or {}


def _cookie_secure() -> bool:
    """Secure cookies require HTTPS; forcing them on a plain-HTTP deployment
    means the browser silently drops them and login fails with no error."""
    return bool(_oidc_cfg().get("cookie_secure", False))


def _safe_next(value: str) -> str:
    """
    Only allow redirects back into this application.

    Without this check, /auth/sso/login?next=https://evil.example is an open
    redirect wearing your domain name — handy for phishing, since the link
    genuinely starts at your helpdesk.
    """
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/dashboard"
    return value


def _fail(message: str) -> RedirectResponse:
    """Send the user back to the login page with something readable."""
    from urllib.parse import quote
    resp = RedirectResponse(f"/login?sso_error={quote(message)}", status_code=303)
    resp.delete_cookie(FLOW_COOKIE, path="/")
    return resp


@router.get("/auth/sso/status")
async def sso_status():
    """Tells the login page whether to offer an SSO button."""
    return {
        "enabled": oidc_client.enabled,
        "label": _oidc_cfg().get("button_label", "Sign in with SSO"),
    }


@router.get("/auth/sso/login")
async def sso_login(request: Request, next: str = "/dashboard"):
    """Start the login: redirect to ADFS."""
    if not oidc_client.enabled:
        return _fail("SSO is not enabled")

    try:
        url, state, nonce, verifier = oidc_client.authorization_url()
    except OIDCError as e:
        log_event(log, logging.ERROR, "Could not build ADFS authorization URL",
                  action="sso_login", result="error", error=str(e))
        return _fail(str(e))

    resp = RedirectResponse(url, status_code=303)
    resp.set_cookie(
        FLOW_COOKIE,
        _sign_flow({
            "state": state, "nonce": nonce, "verifier": verifier,
            "next": _safe_next(next), "exp": time.time() + FLOW_MAX_AGE,
        }),
        max_age=FLOW_MAX_AGE,
        httponly=True,
        secure=_cookie_secure(),
        # Lax, not Strict: the user arrives back here by a cross-site
        # redirect from ADFS, and Strict would withhold the cookie on exactly
        # that navigation — the flow would fail every time.
        samesite="lax",
        path="/",
    )
    return resp


@router.get("/auth/sso/callback")
async def sso_callback(
    request: Request,
    code: str = None,
    state: str = None,
    error: str = None,
    error_description: str = None,
):
    """Receive the user back from ADFS and sign them in."""
    if error:
        log_event(log, logging.WARNING, "ADFS returned an error",
                  action="sso_login", result="failure", adfs_error=error, detail=error_description)
        return _fail(error_description or error)

    if not code or not state:
        return _fail("Incomplete response from ADFS")

    raw = request.cookies.get(FLOW_COOKIE)
    flow = _unsign_flow(raw) if raw else None
    if not flow:
        # Usually a stale bookmark of the callback URL, a login left open
        # past the cookie's lifetime, or (rarely) a tampered cookie value —
        # the signature check folds all three into one honest message.
        return _fail("This login attempt expired — please try again")

    nonce, verifier, next_url = flow["nonce"], flow["verifier"], flow["next"]

    # Constant-time comparison isn't needed against the state itself (the
    # attacker supplies one side and can't read the other), but the check is
    # essential: it is what stops a forged callback from logging someone in.
    if state != flow["state"]:
        log_event(log, logging.WARNING, "SSO state mismatch — possible CSRF attempt",
                  action="sso_login", result="failure")
        return _fail("Login verification failed — please try again")

    try:
        claims = oidc_client.exchange(code, nonce, verifier)
        info = user_from_claims(claims)
        user = sync_user(info)
    except OIDCError as e:
        log_event(log, logging.ERROR, "SSO login failed",
                  action="sso_login", result="failure", error=str(e))
        return _fail(str(e))
    except Exception:
        # Deliberately vague to the user, fully detailed in the log: an
        # unexpected failure here can carry internals the login page has no
        # business displaying.
        log_event(log, logging.ERROR, "Unexpected SSO failure",
                  action="sso_login", result="error", exc_info=True)
        return _fail("Sign-in failed — check the server log")

    if not user.get("is_active", 1):
        return _fail("This account is disabled")

    log_event(log, logging.INFO, "SSO login succeeded",
        user=user["username"], action="sso_login", result="success",
        role=user.get("role"), team=user.get("team"))

    resp = RedirectResponse(next_url or "/dashboard", status_code=303)
    resp.delete_cookie(FLOW_COOKIE, path="/")
    sign_in(resp, user, True)
    return resp
