# ADFS SSO (OIDC)

Local username/password login stays exactly as it is. SSO is an additional
door, not a replacement — which matters, because if ADFS is the only way in,
an ADFS outage locks everyone out of the helpdesk, including whoever would be
fixing it.

---

## 1. Register the application in ADFS

In **AD FS Management → Application Groups**, add a group with a *Server
application* (confidential client, since the app can keep a secret):

| Setting | Value |
|---|---|
| Redirect URI | `https://helpdesk.company.local/api/v1/auth/sso/callback` |
| Client type | Confidential (generate a secret) |

Then add a **Web API** entry with the same identifier as the client ID, and
in its issuance transform rules pass through the claims the app reads:

- **UPN** → `upn`
- **Display name** → `name`
- **E-Mail Address** → `email`
- **Token-Groups** (or Group, per your rules) → `group`

The redirect URI must match `oidc.redirect_uri` in config **exactly** —
scheme, host, port, path. A trailing-slash difference is enough for ADFS to
refuse the request.

## 2. Python packages

The implementation uses `requests` and `PyJWT` (both almost certainly already
installed — PyJWT signs your session tokens) plus `cryptography` for RS256
verification. On the air-gapped server:

```
pip install --no-index --find-links=C:\wheels PyJWT cryptography requests
```

Check first — you may already have all three:

```
python -c "import jwt, requests, cryptography; print('all present')"
```

## 3. config.yaml

```yaml
oidc:
  enabled: true
  discovery_url: "https://adfs.company.local/adfs/.well-known/openid-configuration"
  client_id: "your-client-id-from-adfs"
  client_secret: "the-secret-adfs-generated"
  redirect_uri: "https://helpdesk.company.local/api/v1/auth/sso/callback"
  scope: "openid profile email"

  # Internal ADFS uses a private CA, so point at its bundle. Setting
  # verify_ssl: false instead disables TLS checking entirely — meaning anyone
  # who can intercept the connection can hand you forged identities. Use it to
  # get through a first-day problem, not to run.
  ca_bundle: "C:/certs/company-root-ca.pem"

  # Only set true when the app is actually served over HTTPS. On plain HTTP a
  # secure cookie is silently dropped and login fails with no visible error.
  cookie_secure: false

  button_label: "Sign in with company account"

  # Optional overrides if your claim rules name things differently.
  # username_claim: upn
  # group_claim: group
```

Add the property to `modules/config_loader.py` — every key needs one:

```python
    @property
    def oidc(self):
        return self._config.get('oidc', {})
```

## 4. Register the router in main.py

```python
from routes import api_sso
app.include_router(api_sso.router, tags=["SSO"])
```

Above the catch-all, like the other API routers.

## 5. Roles and teams

SSO reuses the **existing `role_mapping` and `team_mapping`** under
`active_directory:` — the same blocks LDAP login uses. Two sign-in paths
reading one mapping is deliberate: separate configs drift, and drift here
means the same person getting different access depending on how they logged
in.

Your mappings are written with full DNs, because that's what LDAP `memberOf`
returns:

```yaml
"CN=Tech-Staff,OU=Groups,DC=company,DC=local": tech
```

ADFS claim rules often emit the bare name (`Tech-Staff`) or `DOMAIN\Tech-Staff`
instead. All three forms match, so the config works either way and you don't
have to discover which format your claim rules produce.

As with LDAP login, **role and team are re-derived on every sign-in** and
overwrite whatever is in the database — manage them through AD groups for SSO
users; the Admin dropdowns remain for local accounts.

---

## Verifying

1. `/login` shows the SSO button above a divider, with the password form below
2. Clicking it lands on the ADFS sign-in page
3. After authenticating you return to `/dashboard`, already signed in
4. The server log shows `SSO login: <user> (role=..., team=...)` — check the
   role and team are what you expect before letting others use it
5. Local login still works
6. Visiting `/api/v1/auth/sso/callback` directly gives a readable error rather
   than a stack trace

## What's checked on the way back

Worth knowing what the callback rejects, since this is the security boundary:

- **Token signature**, against ADFS's published keys — a self-made token
  claiming `system_admin` is refused. Also blocks the `alg=none` downgrade.
- **Issuer and audience** — a valid token from a different application or a
  different ADFS won't work here
- **Expiry**, with configurable clock-skew tolerance
- **nonce** — a captured token can't be replayed into a new login
- **state** — a forged callback can't sign someone in
- **`next` parameter** — restricted to paths within this app, so the login URL
  can't be turned into an open redirect for phishing

## If something fails

Errors come back to `/login?sso_error=...` and display on the page; the
details go to the server log. The most common causes, in order:

- **Redirect URI mismatch** — ADFS shows its own error page rather than
  returning to the app
- **Missing claims** — "no username claim" means the issuance transform rules
  aren't passing UPN through
- **Certificate errors** reaching discovery or the token endpoint — the
  `ca_bundle` path is wrong or the CA isn't the one that signed ADFS
- **"This login attempt expired"** — the flow cookie was missing. Usually a
  bookmarked callback URL, or `cookie_secure: true` on a plain-HTTP site
