"""
OIDC / OAuth2 authentication against ADFS.

This module only answers "who is this person?". Everything after that — the
session cookie, the route guards, team scoping — is unchanged: the callback
route hands the resolved user to the same sign_in() that password login uses,
so a user signed in via ADFS is indistinguishable downstream from any other.

Deliberately built on requests + PyJWT rather than a full OIDC library. PyJWT
is already a dependency (it signs your own session tokens) and requests almost
certainly is, so the only possible new wheel is `cryptography` for RS256
verification. On an air-gapped server, every dependency avoided is a wheel you
don't have to hunt down.
"""
import base64
import hashlib
import logging
import secrets
from urllib.parse import urlencode

import jwt
import requests
from jwt import PyJWKClient

from modules.log_setup import log_event

from modules.ad_auth import ad_auth
from modules.config import config

log = logging.getLogger(__name__)


class OIDCError(Exception):
    """Raised when an OIDC exchange fails in a way the user should be told about."""


class OIDCClient:
    def __init__(self):
        self._discovery = None
        self._jwks_client = None

    # ── Configuration ────────────────────────────────────────────────────

    @property
    def _cfg(self) -> dict:
        return getattr(config, "oidc", None) or {}

    @property
    def enabled(self) -> bool:
        return bool(self._cfg.get("enabled"))

    @property
    def _verify(self):
        """
        TLS verification for calls to ADFS.

        An internal ADFS almost always uses a certificate from a private CA,
        so this takes a path to that CA bundle. Setting it to false disables
        verification entirely — which on the token endpoint means anyone who
        can intercept the connection can hand you forged identities. It exists
        for first-day debugging, not for running.
        """
        ca = self._cfg.get("ca_bundle")
        if ca:
            return ca
        return bool(self._cfg.get("verify_ssl", True))

    def _require(self, key):
        value = self._cfg.get(key)
        if not value:
            raise OIDCError(f"oidc.{key} is not set in config.yaml")
        return value

    # ── Discovery + keys ─────────────────────────────────────────────────

    def discovery(self) -> dict:
        """The provider metadata, fetched once and kept."""
        if self._discovery is None:
            url = self._require("discovery_url")
            try:
                r = requests.get(url, verify=self._verify, timeout=10)
                r.raise_for_status()
                self._discovery = r.json()
            except requests.RequestException as e:
                raise OIDCError(f"Could not reach ADFS discovery endpoint: {e}")
        return self._discovery

    def _signing_key(self, token: str):
        """
        Find the public key matching this token's `kid` header.

        PyJWKClient owns the fetch-and-cache lifecycle (cache_keys=True keeps
        the last-fetched set and matches by kid; a kid it hasn't seen triggers
        one refetch internally). That replaces what used to be a hand-rolled
        cache here — same behaviour, less code to get subtly wrong.
        """
        if self._jwks_client is None:
            uri = self.discovery().get("jwks_uri")
            if not uri:
                raise OIDCError("ADFS discovery document has no jwks_uri")
            self._jwks_client = PyJWKClient(uri, cache_keys=True)

        try:
            return self._jwks_client.get_signing_key_from_jwt(token).key
        except Exception as e:
            raise OIDCError(f"Could not resolve ADFS's signing key: {e}")

    # ── Step 1: send the user to ADFS ────────────────────────────────────

    def authorization_url(self) -> tuple:
        """
        Build the URL that starts the login, plus the state and nonce that
        must come back with it.

        state defends the callback against CSRF; nonce ties the returned ID
        token to this specific request so a captured token can't be replayed.
        Both are checked on the way back — generating them and not verifying
        them would be security theatre.
        """
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)

        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode()).digest()
        ).decode().rstrip("=")

        params = {
            "client_id": self._require("client_id"),
            "response_type": "code",
            "redirect_uri": self._require("redirect_uri"),
            "scope": self._cfg.get("scope", "openid profile email"),
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }

        # Some ADFS 2016 deployments require an explicit resource identifier
        # for the Web API rather than inferring it from scope.
        resource = self._cfg.get("resource")
        if resource:
            params["resource"] = resource

        endpoint = self.discovery().get("authorization_endpoint")
        if not endpoint:
            raise OIDCError("ADFS discovery document has no authorization_endpoint")

        return f"{endpoint}?{urlencode(params)}", state, nonce, verifier

    # ── Step 2: turn the code into claims ────────────────────────────────

    def exchange(self, code: str, nonce: str, verifier: str) -> dict:
        """Swap the authorization code for an ID token and validate it."""
        endpoint = self.discovery().get("token_endpoint")
        if not endpoint:
            raise OIDCError("ADFS discovery document has no token_endpoint")

        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._require("redirect_uri"),
            "client_id": self._require("client_id"),
            "code_verifier": verifier,
        }
        secret = self._cfg.get("client_secret")
        if secret:
            data["client_secret"] = secret

        try:
            r = requests.post(endpoint, data=data, verify=self._verify, timeout=15)
        except requests.RequestException as e:
            raise OIDCError(f"Could not reach the ADFS token endpoint: {e}")

        if r.status_code != 200:
            # ADFS puts the useful part in the body, not the status line.
            log.error("ADFS token exchange failed (%s): %s", r.status_code, r.text[:500])
            raise OIDCError("ADFS rejected the login attempt")

        id_token = r.json().get("id_token")
        if not id_token:
            raise OIDCError("ADFS returned no id_token")

        return self._validate(id_token, nonce)

    def _validate(self, id_token: str, nonce: str) -> dict:
        """
        Verify the token's signature and claims.

        Signature verification is the whole security model here: without it
        anyone who can reach the callback could present a self-made token and
        become a system admin. Hence verify_signature and an explicit
        audience/issuer check rather than trusting the decoded payload.
        """
        # Some ADFS 2016 setups issue the audience as the resource identifier
        # rather than the client_id — verify_audience: false is the escape
        # hatch for that, not something to leave off by default.
        verify_aud = bool(self._cfg.get("verify_audience", True))

        try:
            claims = jwt.decode(
                id_token,
                key=self._signing_key(id_token),
                algorithms=["RS256"],
                audience=self._require("client_id") if verify_aud else None,
                issuer=self.discovery().get("issuer"),
                leeway=int(self._cfg.get("clock_skew_seconds", 120)),
                options={"require": ["exp", "iat"], "verify_aud": verify_aud},
            )
        except jwt.InvalidTokenError as e:
            raise OIDCError(f"ADFS token failed validation: {e}")

        if claims.get("nonce") != nonce:
            raise OIDCError("Token nonce did not match this login attempt")

        return claims


# ── Claims → application user ────────────────────────────────────────────

def _claim(claims: dict, names, default=None):
    for n in names:
        if claims.get(n):
            return claims[n]
    return default


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def _matches(configured: str, group: str) -> bool:
    """
    Compare a configured group against one from the token.

    LDAP hands back full DNs ("CN=Tech-Staff,OU=Groups,..."), which is what the
    existing role_mapping/team_mapping are written with. ADFS claim rules
    frequently emit the bare name ("Tech-Staff") or DOMAIN\\Tech-Staff instead.
    Rather than make you rewrite the mapping to suit whichever your claim rules
    produce, both forms match.
    """
    configured = (configured or "").strip()
    group = (group or "").strip()
    if not configured or not group:
        return False
    if configured.lower() == group.lower():
        return True

    def cn(value):
        if value.upper().startswith("CN="):
            return value.split(",")[0][3:].strip().lower()
        if "\\" in value:
            return value.split("\\")[-1].strip().lower()
        return value.strip().lower()

    return cn(configured) == cn(group)


def _map(mapping: dict, groups: list, fallback: str) -> str:
    for key, value in (mapping or {}).items():
        if key == "default":
            continue
        if any(_matches(key, g) for g in groups):
            return value
    return (mapping or {}).get("default", fallback)


# Claim keys that might carry a display name, tried in order. ADFS emits the
# name under whichever of these its issuance rules were written to use,
# including full WS-* URIs on older configurations.
_DISPLAY_NAME_CLAIM_KEYS = (
    "name",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name",
    "displayname", "display_name",
    "http://schemas.microsoft.com/identity/claims/displayname",
    "commonname", "cn",
)


def _display_name_from_claims(claims: dict, cfg: dict) -> str | None:
    """The token alone, as a fallback source — see user_from_claims for why
    this isn't the first place looked."""
    configured = cfg.get("display_name_claim")
    if configured and claims.get(configured):
        return str(claims[configured]).strip() or None

    for key in _DISPLAY_NAME_CLAIM_KEYS:
        v = claims.get(key)
        if v and str(v).strip():
            return str(v).strip()

    given = (claims.get("given_name") or claims.get("givenname") or "").strip()
    family = (claims.get("family_name") or claims.get("surname") or "").strip()
    full = f"{given} {family}".strip()
    return full or None


def user_from_claims(claims: dict) -> dict:
    """
    Turn ADFS claims into the user record the rest of the app expects.

    Display name and email, best source first:
      1. AD itself, via a service-account lookup — authoritative, correct for
         non-Latin names, and independent of whatever ADFS's issuance rules
         happen to emit. ADFS very often does not send a usable name claim at
         all, which is not something this app can fix from its side.
      2. Whatever name-shaped claim the token does carry.
      3. The username, so a directory outage still lets people sign in.

    Role and team come from group claims using the same config blocks LDAP
    login already uses, so the two sign-in paths can't drift into granting
    different access for the same person.
    """
    cfg = getattr(config, "oidc", None) or {}
    ad = getattr(config, "ad_config", None) or {}

    upn = _claim(claims, [cfg.get("username_claim") or "", "upn", "unique_name", "sub"])
    if not upn:
        raise OIDCError("ADFS token contained no username claim")

    # user@domain and DOMAIN\user both reduce to the sAMAccountName the users
    # table is keyed on.
    username = str(upn)
    if "@" in username:
        username = username.split("@")[0]
    if "\\" in username:
        username = username.split("\\")[-1]
    username = username.strip().lower()

    claim_groups = _as_list(_claim(claims, [cfg.get("group_claim") or "", "groups", "group", "roles", "role"], []))

    directory = None
    if cfg.get("lookup_ad_display_name", True):
        try:
            directory = ad_auth.lookup_user(username)
        except Exception as e:
            # A directory hiccup should not block sign-in — fall through to
            # the claim-based values instead of failing the login over it.
            log.warning("AD lookup failed for %r, falling back to claims: %s", username, e)

    claim_name = _display_name_from_claims(claims, cfg)
    display_name = (directory or {}).get("display_name") or claim_name or username
    email = (
        (directory or {}).get("email")
        or _claim(claims, ["email", "upn", "unique_name"])
        or f"{username}@local"
    )

    # Group membership, same precedence as the name: AD itself first, the
    # token's claims only if the lookup found nothing. ADFS only puts groups
    # in the token when a group-claim issuance rule was explicitly added —
    # without one this list is silently empty, and every SSO user falls
    # through role_mapping/team_mapping to the "default" entry, which reads
    # as "the mapping doesn't work" when the real gap is upstream in ADFS.
    directory_groups = (directory or {}).get("groups") or []
    groups = directory_groups or claim_groups
    group_source = "AD lookup" if directory_groups else ("token claims" if claim_groups else "none")

    if display_name == username:
        log_event(log, logging.WARNING,
            "No usable display name from AD lookup or ADFS claims; showing the username instead",
            user=username, action="sso_login", claim_keys=sorted(claims.keys()))
    else:
        log_event(log, logging.INFO, "SSO display name resolved",
            user=username, action="sso_login", display_name=display_name,
            source="AD lookup" if (directory or {}).get("display_name") else "claims")

    role = _map(ad.get("role_mapping", {}), groups, "user")
    team = _map(ad.get("team_mapping", {}), groups, "it")

    if not groups:
        # This is the one that silently produces "everyone is a plain user":
        # no groups from AD or ADFS means role_mapping has nothing to match,
        # so it always lands on default. Loud on purpose.
        log_event(log, logging.WARNING,
            "No group membership found — role/team fell through to default. "
            "Check active_directory.bind_dn/bind_password if AD lookup should "
            "be finding this.",
            user=username, action="sso_login", role=role, team=team, group_source="none")
    else:
        log_event(log, logging.INFO, "SSO role/team resolved",
            user=username, action="sso_login", role=role, team=team,
            group_source=group_source, groups=groups)

    return {
        "username": username,
        "email": email,
        "display_name": display_name,
        "groups": groups,
        "role": role,
        "team": team,
    }


def sync_user(user_info: dict) -> dict:
    """
    Create or update the local user record, then return it.

    Mirrors ad_auth.sync_user_to_db: role and team are re-derived from group
    membership on every login, so moving someone between AD groups takes
    effect at their next sign-in without anyone touching Admin.
    """
    from modules.database import UserDB, get_db

    UserDB.upsert(
        user_info["username"],
        user_info["email"],
        user_info["display_name"],
        user_info["role"],
    )
    user = UserDB.by_username(user_info["username"])
    if not user:
        raise OIDCError(f"Could not create local user for {user_info['username']}")

    # No UserDB method writes the team column.
    with get_db() as c:
        c.execute(
            "UPDATE users SET team=%s, is_active=1 WHERE id=%s",
            (user_info["team"], user["id"]),
        )
        c.commit()

    return UserDB.by_username(user_info["username"])


oidc_client = OIDCClient()
