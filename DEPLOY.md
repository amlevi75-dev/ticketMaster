# ParkMaster — complete build

Everything in this project to date, freshly built and verified as one
consistent set — not a stack of patches. Every file below was checked against
the running source right before packaging: backend passes a full lint pass,
the frontend was rebuilt from a clean `node_modules`, and the built bundle
was directly inspected to confirm every feature below is actually in it.

Files are laid out in the folders they deploy into.

```
routes/        → <project>/routes/         six API files (replace all)
modules/       → <project>/modules/        team_stats.py, ad_auth.py, oidc_auth.py
utils/         → <project>/utils/          teams.py
scripts/       → <project>/                run once each, from the project root
dist/          → <project>/dist/           built frontend — no npm needed
frontend-src/  → <project>/frontend/       source, only if you want to rebuild yourself
```

---

## Before you deploy: decide on `ad_auth.py`

This is the one file worth pausing on. It fixes bugs found in your originally
uploaded copy (a constructor calling its own variable name, a typo'd name
used before assignment, a duplicated LDAP search) and later added the
service-account directory lookup and group-membership lookup that made SSO's
display name and role assignment actually work. **If your live file already
has those fixes and you haven't touched it since**, this copy should match —
but diff before overwriting if you're not certain, since it's easy to lose
a manual tweak by copying blind.

## Deploy steps

**1. Stop the app.**

**2. Copy the folders** — `routes/`, `modules/`, `utils/` onto their matching
project folders (replace file-for-file). Copy `dist/` over the existing
`dist/`. Put everything from `scripts/` in the project root.

**3. `config.yaml`** — the full set of blocks this build expects, all
additive to what you already have:

```yaml
branding:
  app_name: ParkMaster

teams:
  - id: it
    name: IT
    name_he: מחלקת IT
  - id: tech
    name: Tech
    name_he: צוות טכני

team_categories:
  it: [Network, Hardware, Software, Access, Other, Social Media]
  tech: [Machinery, Electrical, Facilities, Other]

team_problem_types:
  tech:
    - Machine stoppage
    - Abnormal noise
    - Calibration drift
    - Safety fault

departments:
  - Production
  - Logistics
  - Quality
  - Finance
  - HR

asset_teams: [it]

social_media_platforms:
  - Facebook
  - Instagram
  - LinkedIn
  - X / Twitter
  - TikTok

social_media_sources:
  - Marketing request
  - Customer complaint
  - Internal request

social_media_accounts:
  - Company Facebook Page
  - Company Instagram
  - Company LinkedIn

# Optional — see CATEGORY-FORMS.md for the full field reference, including
# multiselect, before adding your own.
category_forms: {}

active_directory:
  # ... your existing AD settings ...
  bind_dn: "svc-helpdesk@company.local"      # service account for SSO's directory lookup
  bind_password: "..."
  role_mapping:
    "CN=IT-Staff,OU=Groups,DC=company,DC=local": it_staff
    "CN=Tech-Staff,OU=Groups,DC=company,DC=local": it_staff
    "CN=IT-Admins,OU=Groups,DC=company,DC=local": system_admin
    default: user
  team_mapping:
    "CN=Tech-Staff,OU=Groups,DC=company,DC=local": tech
    "CN=IT-Staff,OU=Groups,DC=company,DC=local": it
    default: it

# See SSO-SETUP.md for the ADFS-side registration this depends on.
oidc:
  enabled: true
  discovery_url: "https://adfs.company.local/adfs/.well-known/openid-configuration"
  client_id: "..."
  client_secret: "..."
  redirect_uri: "https://helpdesk.company.local/api/v1/auth/sso/callback"
  ca_bundle: "C:/certs/company-root-ca.pem"
  cookie_secure: false

jwt:
  secret: "..."          # generate: python -c "import secrets; print(secrets.token_urlsafe(48))"
  expire_hours: 8
```

**4. `modules/config_loader.py`** — one `@property` per new top-level key.
Add whichever of these you don't already have:

```python
    @property
    def teams(self):
        return self._config.get('teams', [])

    @property
    def team_categories(self):
        return self._config.get('team_categories', {})

    @property
    def team_problem_types(self):
        return self._config.get('team_problem_types', {})

    @property
    def departments(self):
        return self._config.get('departments', [])

    @property
    def asset_teams(self):
        return self._config.get('asset_teams', ['it'])

    @property
    def social_media_platforms(self):
        return self._config.get('social_media_platforms', [])

    @property
    def social_media_sources(self):
        return self._config.get('social_media_sources', [])

    @property
    def social_media_accounts(self):
        return self._config.get('social_media_accounts', [])

    @property
    def category_forms(self):
        return self._config.get('category_forms', {})

    @property
    def oidc(self):
        return self._config.get('oidc', {})

    @property
    def jwt_secret(self):
        return self._config.get('jwt', {}).get('secret')

    @property
    def jwt_expire_hours(self):
        return self._config.get('jwt', {}).get('expire_hours', 8)
```

Also confirm the file itself opens as UTF-8 — Hebrew in config.yaml crashes
on Windows otherwise:

```python
with open(config_file, 'r', encoding='utf-8') as f:
```

**5. Python packages for SSO** (skip if not using SSO): `requests`, `PyJWT`,
`cryptography`. Check first — you likely already have all three:

```
python -c "import jwt, requests, cryptography; print('ok')"
```

**6. Run the scripts**, from the project root, in this order:

```
python add_teams_migration.py
python add_department_migration.py
python realign_task_teams.py --dry-run
python realign_task_teams.py
python backfill_sla_timestamps.py --dry-run
python backfill_sla_timestamps.py
```

All idempotent — safe to re-run, only fill what's still empty.
`delete_user.py` is a standalone maintenance tool, run only when needed —
see its own `--help`.

**7. `main.py`** — the React app owns the page routes:

- Comment out the Jinja page routers: `auth_router`, `tickets_router`,
  `tasks_router`, `admin_router`, `analysis_router`, and the `/dashboard`
  route
- Keep `requests_router` (never migrated) and `api_router` (asset lookup)
- Keep all six `api_*` routers registered, including `api_sso`:
  ```python
  app.include_router(api_sso.router, tags=["SSO"])
  ```
- The catch-all must be the **last route in the file**, and must not
  swallow the API:
  ```python
  @app.get("/{full_path:path}")
  async def serve_react(full_path: str):
      if full_path.startswith(("api/", "uploads/", "assets/", "docs", "openapi.json")):
          raise HTTPException(status_code=404, detail="Not found")
      return FileResponse("dist/index.html")
  ```

**8. Start the app, then hard-refresh the browser (Ctrl+F5).** A cached
bundle is the most common reason a correct deploy looks unchanged.

---

## Verify

- `/` shows the React login as **ParkMaster**, with an SSO button if
  `oidc.enabled`
- Sign in as Tech staff: dashboard, analysis, and ticket list show Tech only,
  with a "Showing Tech" indicator
- Open an IT ticket's URL directly as that user → **403** (this is the real
  isolation check — the list hiding it is only cosmetic)
- Sidebar shows both **All tickets** and **My tickets** for staff, and only
  the one that's actually active is highlighted
- New ticket as Tech: Tech's categories and problem types, no Asset field;
  as IT: Asset field present
- Social Media category: platform / source / account fields, with the
  new-account description box appearing only when "New account/service" is
  picked
- Comment: type `@` and a display name — spaces and Hebrew both work, and
  the mentioned person is emailed
- Close a ticket with an open task → refused, naming the task
- Dashboard SLA and average ack/close show real numbers, not zeros
- SSO login (if enabled): resolves the real display name and correct
  role/team from AD, not the username or the default role

---

## Known gaps, honestly

- **SLA *targets* are still global** — compliance is measured per team, but
  both teams are held to the same thresholds
- **Backfilled SLA times are approximations** for tickets that existed
  before timestamps were tracked properly; new activity is measured for real
- **AD/SSO overwrite role and team on every login** — manage both through AD
  group membership for those accounts; Admin's dropdowns are effectively for
  local accounts only
- **Local passwords are unsalted SHA-256** — fine for an internal tool, weak
  if the database ever leaves the building
- **Server-side error messages are English-only**
- **`category_data` isn't cleaned up when a ticket moves teams** — old
  category-specific fields stay attached even if the new team's category
  doesn't use them
- **The Hebrew wording throughout is mine**, not reviewed by a native
  speaker in your context — all of it lives in one file,
  `frontend-src/src/i18n/strings.js`

## Rebuilding the frontend yourself later

`frontend-src/` is the complete source. `npm install` has to run **on
Windows** to produce a usable `node_modules` — a tree copied from Linux
gives you `.bin/vite` with no `.cmd` launcher and Linux-only native
binaries. Run it once on any Windows machine with internet, zip
`node_modules` from there, and copy it across; `npm run build` then works
offline indefinitely.
