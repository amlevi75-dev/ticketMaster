"""
Offline, signed seat licensing.

A license is a short token (stored in the file named by LICENSE_PATH) of the
form  base64url(payload).base64url(signature)  where payload is JSON:

    {"licensee": "...", "max_staff_seats": 10, "expires": "2027-12-31", "issued": "..."}

The signature is Ed25519, made with the VENDOR's private key. This app ships
only the matching PUBLIC key (below) and verifies the signature offline — no
internet, which suits the air-gapped deployment. Because the private key never
ships, a customer cannot change the seat count or forge a license: any edit
makes the signature fail to verify, and the app falls back to the free tier.

Seats are a single shared pool of privileged users (it_staff + system_admin)
that are active. See modules/database.py and routes/api_admin.py for the counts
and enforcement.

SECURITY NOTE (honest scope): the app is distributed as Python source, so the
public key and the enforcement code are editable on the customer's server. The
signature stops the easy bypass — editing the number — and keeps honest
customers honest. It does NOT stop someone who edits the source itself. For
stronger protection, ship compiled/obfuscated binaries (PyInstaller / Nuitka /
Cython); the signing design here works unchanged under that.
"""

import base64
import datetime
import json
import logging
import os

log = logging.getLogger(__name__)

# ── Paste your public key here (output of license_keygen.py) ────────────────
# Keep the matching PRIVATE key off every customer machine — vendor-only.
LICENSE_PUBLIC_KEY_PEM = b"""-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEArYyLgwrXxVZ+judpn09L8JZeSn5EsZzp5g4rfW5bEgg=
-----END PUBLIC KEY-----
"""

LICENSE_PATH = os.environ.get("LICENSE_PATH", "license.key")

# What an unlicensed / tampered / expired install is allowed. Pick the number
# that makes the free tier useful-but-limited for your sales model.
FREE_TIER_SEATS = 300

PRIVILEGED_ROLES = ("it_staff", "system_admin")


class License:
    def __init__(self, licensee, max_staff_seats, expires, valid, reason, expired=False):
        self.licensee = licensee
        self.max_staff_seats = max_staff_seats
        self.expires = expires            # "YYYY-MM-DD" or None
        self.valid = valid                # signature verified and not expired
        self.reason = reason              # why free tier, if applicable
        self.expired = expired
        self.is_free_tier = not valid

    def as_dict(self):
        return {
            "licensee": self.licensee,
            "max_staff_seats": self.max_staff_seats,
            "expires": self.expires,
            "valid": self.valid,
            "expired": self.expired,
            "is_free_tier": self.is_free_tier,
            "reason": self.reason,
        }


def _free_tier(reason):
    return License(
        licensee=None,
        max_staff_seats=FREE_TIER_SEATS,
        expires=None,
        valid=False,
        reason=reason,
        expired=(reason == "expired"),
    )


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _verify_token(token: str) -> dict:
    """Return the payload dict if the signature is valid, else raise."""
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from cryptography.exceptions import InvalidSignature

    payload_b64, sig_b64 = token.strip().split(".", 1)
    payload_bytes = _b64url_decode(payload_b64)
    signature = _b64url_decode(sig_b64)

    pub = load_pem_public_key(LICENSE_PUBLIC_KEY_PEM)
    pub.verify(signature, payload_bytes)  # raises InvalidSignature on mismatch
    return json.loads(payload_bytes.decode("utf-8"))


def load_license(path: str = None) -> License:
    """Read, verify and interpret the license file. Never raises — on any
    problem it returns the free tier with a reason."""
    path = path or LICENSE_PATH
    try:
        if not os.path.exists(path):
            return _free_tier("missing")
        with open(path, "r", encoding="utf-8") as f:
            token = f.read().strip()
        if not token:
            return _free_tier("missing")

        payload = _verify_token(token)

        seats = int(payload.get("max_staff_seats", 0))
        if seats <= 0:
            return _free_tier("invalid")

        expires = payload.get("expires")
        if expires:
            try:
                exp = datetime.date.fromisoformat(expires)
                if exp < datetime.date.today():
                    # Expired: keep existing users working (we never demote),
                    # but allow no new privileged seats beyond the free tier.
                    lic = _free_tier("expired")
                    lic.licensee = payload.get("licensee")
                    lic.expires = expires
                    return lic
            except ValueError:
                return _free_tier("invalid")

        return License(
            licensee=payload.get("licensee"),
            max_staff_seats=seats,
            expires=expires,
            valid=True,
            reason=None,
        )
    except Exception as e:
        # Bad signature, malformed token, missing crypto lib, etc.
        log.warning("License check failed (%s) — falling back to free tier", e)
        return _free_tier("invalid")


# Cached per-process and re-verified only when license.key changes on disk
# (by mtime), so the Ed25519 verification isn't repeated on every request.
_cache = None
_cache_mtime = None


def current(refresh: bool = False) -> License:
    global _cache, _cache_mtime
    try:
        mt = os.path.getmtime(LICENSE_PATH) if os.path.exists(LICENSE_PATH) else 0.0
    except OSError:
        mt = 0.0
    if refresh or _cache is None or mt != _cache_mtime:
        _cache = load_license()
        _cache_mtime = mt
    return _cache
