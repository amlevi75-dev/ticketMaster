"""
Local (non-AD) authentication against the user_passwords table.

RECONSTRUCTED — see utils/auth.py's docstring. This one has a stronger
precedent than most of the reconstructed files: this exact implementation
was already written out earlier in this project (when debugging a local
login failure) and matches the established SHA-256, unsalted hashing
convention used consistently everywhere else — add_local_user_teams.py,
the admin password-reset endpoint, and this all hash the same way. They
have to agree, or a correctly-set password fails to authenticate.
"""
import hashlib

from modules.database import UserDB


def authenticate(username: str, password: str):
    """Check a local username/password. Returns the user dict, or None."""
    user = UserDB.by_username(username)
    if not user or not user.get("is_active", True):
        return None

    stored_hash = UserDB.get_password_hash(user["id"])
    if not stored_hash:
        # No local password set — this is an AD-only account.
        return None

    attempt_hash = hashlib.sha256(password.encode()).hexdigest()
    if attempt_hash != stored_hash:
        return None

    return user
