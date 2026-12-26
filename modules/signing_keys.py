"""
Signing keys for the login cookie (jwt.secret) and the session cookie
(SECRET_KEY).

There is deliberately no fallback value: anyone who knows or can guess these
keys can forge cookies, so a missing or weak one is an error, not a warning.
main.py calls both functions at startup so the app refuses to run.
"""
import os

from modules.config import config

MIN_KEY_LENGTH = 32

# Former hard-coded fallbacks. They are in the public git history, so they are
# rejected even though they are long enough.
_PUBLIC_KEYS = {
    "insecure-placeholder-set-jwt-secret-in-config",
    "your-secret-key-change-in-production",
}


def _require_strong(value, name: str) -> str:
    if not value:
        problem = "is not set"
    elif not isinstance(value, str):
        problem = "must be a quoted string"
    elif value in _PUBLIC_KEYS:
        problem = "is a publicly known placeholder"
    elif len(value.strip()) < MIN_KEY_LENGTH:
        problem = f"is too short (minimum {MIN_KEY_LENGTH} characters)"
    else:
        return value
    raise RuntimeError(
        f"{name} {problem}. Generate one with: "
        'python -c "import secrets; print(secrets.token_urlsafe(48))"'
    )


def jwt_signing_key() -> str:
    return _require_strong(config.jwt_secret, "jwt.secret in config.yaml")


def session_signing_key() -> str:
    return _require_strong(
        os.environ.get("SECRET_KEY"), "The SECRET_KEY environment variable"
    )
