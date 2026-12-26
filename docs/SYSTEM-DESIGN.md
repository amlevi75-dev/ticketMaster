# TicketMaster v4 — System Design Document

**Status:** current as of 2026-12-11
**Audience:** IT / developers / operators
**Scope:** the internal IT helpdesk web application (project `TicketMaster_v4`, app name *TicketMaster* / *ParkMaster*), deployed on an air-gapped Windows Server environment.

---

## 1. Purpose

TicketMaster is an internal helpdesk / ticketing system for an organization running an offline (air-gapped) Windows environment. It lets end users raise tickets, lets IT and Tech staff triage, assign, and resolve them, tracks tasks and SLAs, and gives admins live control over the system's configuration. The UI is bilingual (English / Hebrew with full RTL).

Design goals:

- **Self-contained and offline.** No dependency on internet services at runtime; everything runs on-prem.
- **Directory-integrated.** Authenticates against Active Directory (password bind) and ADFS (OIDC SSO), with a local break-glass fallback.
- **Multi-team.** IT and Tech (extensible) teams with isolation, each with their own categories and problem types.
- **Admin-configurable without redeploys.** Teams, team→category assignment, departments, rooms, SLA targets, and per-category question forms are all editable from the Admin screen (database-backed) rather than by editing `config.yaml` and restarting.

---

## 2. Architecture overview

```
            ┌──────────────────────────────────────────────┐
  Browser → │  React SPA (Vite build, served as static dist)│
            └───────────────┬──────────────────────────────┘
                            │ JSON over HTTPS, cookie auth
            ┌───────────────▼──────────────────────────────┐
            │  FastAPI app (uvicorn), NSSM Windows service  │
            │  port 8030                                    │
            │  routes/  modules/  utils/                    │
            └───────┬───────────────────┬──────────────────┘
                    │                   │
        ┌───────────▼──────┐   ┌────────▼─────────┐
        │  PostgreSQL       │   │  AD / ADFS        │
        │  (psycopg2 pool)  │   │  (LDAP + OIDC)    │
        └───────────────────┘   └───────────────────┘
                    │
            ┌───────▼────────┐
            │ Exchange / SMTP │  (optional email notifications)
            └─────────────────┘
```

- **Frontend:** React 18 + Vite 5 single-page app. Source in `frontend-src/`, built to `dist/` (`vite.config.js` sets `build.outDir: ../dist`). FastAPI serves the built `dist/` as static files, so the SPA and API share one origin (cookie auth works without CORS).
- **Backend:** FastAPI + uvicorn, run as a Windows service via NSSM on port **8030**.
- **Database:** PostgreSQL, accessed through psycopg2 with a connection pool (`modules/pg_db.py`, `RealDictCursor`). The project was migrated from SQLite; see §12.
- **Auth providers:** Active Directory (LDAP password bind), ADFS via OIDC (SSO), and a local password store as fallback.
- **Email:** optional, via Exchange (SMTP or EWS).

---

## 3. Technology stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite 5, React Router, Recharts (analysis charts) |
| i18n | Custom (`i18n/LangContext.jsx` + `strings.js`), `dir` attribute on `<html>` drives RTL |
| Backend | Python, FastAPI, uvicorn, Pydantic |
| DB access | psycopg2 + custom pool (`pg_db.py`), `RealDictCursor` |
| Database | PostgreSQL |
| Auth | ldap3 (AD), OIDC (ADFS), JWT in httpOnly cookie, SHA-256 local passwords |
| Service host | NSSM (Non-Sucking Service Manager) on Windows, port 8030 |
| Email | smtplib / EWS via `exchange_client.py` |

---

## 4. Backend module map

### `routes/` (HTTP layer, all under `/api/v1`)
- **`api_v1.py`** — auth (`/auth/login`, `/auth/logout`, `/auth/me`) and the dashboard (`/dashboard`).
- **`api_tickets.py`** — ticket CRUD, options (`/tickets/options`), search, comments, collaborators, mentions, attachments, close/reopen, subject edit, category-answer validation, dynamic category forms, sending a ticket to the outbound webhook.
- **`api_tasks.py`** — tasks (IT-only): list, create, status change, comments. Task detail editing (`PATCH /tasks/{id}`) where present.
- **`api_analysis.py`** — analysis breakdowns and trends, team-scoped.
- **`api_admin.py`** — admin overview and all admin mutations (roles, team assignment, password reset, SLA, teams, team→categories, departments, rooms, category forms).
- **`api_sso.py`** — ADFS OIDC login/callback.
- **`api_webhook.py`** — inbound webhook (`POST /webhooks/tickets`) for other systems to open tickets; per-source bearer token from `config.webhooks`. See `WEBHOOK.md`.

### `modules/` (domain / infrastructure)
- **`database.py`** — all DB access classes: `UserDB`, `TicketDB`, `TaskDB`, `RoomDB`, `DepartmentDB`, `TeamDB`, `TeamCategoryDB`, `CategoryFormDB`, `SlaDB`, plus `get_db`, `_rows`, `_one`, `init_database`.
- **`pg_db.py`** — the Postgres connection pool; `init_pool()` reads `config.postgres`; `get_db()` yields a pooled connection with a `RealDictCursor`-style `execute`.
- **`config.py` / `config_loader.py`** — loads `config.yaml` and exposes typed properties.
- **`ad_auth.py`** — AD password bind (`authenticate`), service-account directory lookup (`lookup_user`), DB sync (`sync_user_to_db`), group→role / group→team mapping.
- **`oidc_auth.py`** — ADFS OIDC discovery, token exchange, claim handling.
- **`simple_auth.py`** — local username/password check against `user_passwords` (SHA-256).
- **`outbound_webhook.py`** — sends a ticket to another system (Kairos) as a task; connection and per-team projects from Admin, connection falling back to `config.webhooks.outbound`. See `WEBHOOK.md`.
- **`email_helper.py` / `exchange_client.py`** — builds and sends notification emails (SMTP/EWS). `exchange_client.py` is the one that imports `smtplib`.
- **`team_stats.py`** — the team-scoped queries powering the dashboard and analysis (the live code path, separate from `database.py`'s legacy Dashboard/Analysis classes).
- **`log_setup.py`** — structured logging (optionally shipped to Elastic/Filebeat).

### `utils/`
- **`auth.py`** — `authenticate_user` (AD-first, local fallback), `sign_in` / `sign_out` (JWT cookie), `require_auth` / `require_it` / `require_admin`, `can_manage`.
- **`teams.py`** — `all_teams`, `team_ids`, `categories_for`, `problem_types_for`, `departments`, `shows_asset_field`, `user_team`, `visible_team_filter`, `DEFAULT_TEAM`.
- **`helpers.py`, `i18n.py`** — misc helpers, server-side i18n bits.

---

## 5. Data model (logical)

Core tables (column lists are the logical/primary fields):

- **`users`** — `id`, `username` (stored lowercase, matched case-insensitively), `email`, `display_name`, `role` (`user` | `it_staff` | `system_admin`), `team`, `is_active`, `last_sync`.
- **`user_passwords`** — `user_id` (PK/unique), `pw_hash` (SHA-256). Local/break-glass passwords, separate from AD. Written by `UserDB.set_password` (upsert on `user_id`).
- **`tickets`** — `id`, `ticket_number`, `subject`, `description`, `category`, `department` (TEXT), `room_id` (FK→rooms) / `room_name` (TEXT), `priority`, `status`, `reporter_id`, `assigned_to_id`, `team`, `category_data` (JSON, dynamic form answers), timestamps (`created_at`, `ack_at`/`first_response_at`, `closed_at`).
- **`ticket_collaborators`** — (`ticket_id`, `user_id`); requires a unique constraint on the pair for upserts.
- **`tasks`** — `id`, `title`, `description`, `status` (`pending`/`in_progress`/`completed`/`cancelled`), `priority`, `assigned_to`, `created_by`, `related_ticket_id`, `due_date`, `created_at`, `updated_at`.
- **`sla_config`** — `priority`, `first_response_minutes`, `resolution_minutes`, `updated_by`.
- **`rooms`** — `id`, `name`, `floor`. (No unique constraint on `name` in the migrated schema — see §12.)
- **`departments`** — `id`, `name` (UNIQUE). *(migration 004)*
- **`teams`** — `id` (PK, slug), `name`, `name_he`. *(migration 007)*
- **`team_category_map`** — `team_id` (PK), `categories` (JSONB ordered list). *(migration 008)*
- **`webhook_outbound`** — single row: `name`, `url`, `token` (plain text). *(migration 013)*
- **`team_project_map`** — `team_id` (PK), `projects` (JSONB ordered list). *(migration 013)*
- **`category_forms`** — `category` (PK), `fields` (JSONB array of field defs). *(migration 006)*

Comments and attachments are stored in their own tables / columns referenced by ticket and task ids.

### Dynamic category form field shape (`category_forms.fields`, also config)
```json
{
  "id": "vendor_name",
  "type": "text|textarea|select|multiselect|checkbox",
  "label_en": "Vendor name",
  "label_he": "שם הספק",
  "required": true,
  "options": ["Low","Medium","High"],
  "options_from": "social_media_platforms",
  "show_if": { "field": "needs_po", "equals": true }
}
```

---

## 6. Authentication & authorization

### Login flow (`utils/auth.authenticate_user`)
1. If `active_directory.enabled` is true, try **AD password bind** (`ad_auth.authenticate`). On success the user is synced to `users` and returned.
2. Otherwise / on AD failure, fall back to **local** (`UserDB.authenticate` → `simple_auth` → `user_passwords`, SHA-256 unsalted).
3. **SSO** is a separate path: `api_sso.py` runs the ADFS OIDC redirect/callback; display name and group membership are resolved from AD via a service account (`ad_auth.lookup_user`).

Sessions are a **JWT stored in an httpOnly cookie** (`ym_token`), set by `sign_in`, read by `require_auth`. Nothing sensitive is returned to the client to store.

### Usernames
`sAMAccountName` is case-insensitive, so usernames are **normalized to lowercase** on write (`UserDB.upsert`, `ad_auth`) and matched with `lower(username)` on read (`UserDB.by_username`). This prevents the duplicate-row / mismatch bug where `u1234` and `U1234` became two accounts. A case-insensitive unique index is recommended (`migrations/005_normalize_usernames.sql`).

### Roles
- **`user`** — can raise and track their own tickets; dashboard shows only their tickets (basic mode).
- **`it_staff`** — can triage, assign, comment, manage tickets and tasks for their team; can view admin read-only data (e.g. SLA).
- **`system_admin`** — full admin: user roles, team moves, password resets, and all configuration (teams, categories, departments, rooms, SLA, category forms).

Role and team can be derived from AD group membership (`role_mapping`, `team_mapping`) on each login.

---

## 7. Teams model

Teams (default `it`, plus `tech`, extensible) provide isolation:

- `all_teams()` resolves teams **DB-first** (`teams` table) then config, then the implicit single `it`.
- Staff see only their own team's tickets; cross-team access is denied (403). Admins see all teams and can narrow with `?team=`.
- `visible_team_filter(user, requested)` enforces this — a non-admin's requested team is ignored, never used to bypass isolation.
- **Categories per team**: `categories_for(team_id)` resolves DB-first (`team_category_map`) → config `team_categories` → flat `tickets.categories`.
- **Problem types per team**: `problem_types_for(team_id)` from config `team_problem_types` (still config-only).
- **Asset field**: `shows_asset_field(team_id)` from config `asset_teams`.

---

## 8. Ticket lifecycle

- **Create** — reporter picks team category, room, department, priority; dynamic category fields (if any) are collected into `category_data` and validated server-side.
- **Triage/assign** — staff assign to themselves or teammates; SLA clocks (first response, resolution) run from `created_at`.
- **Collaborate** — collaborators can be added; both reporter and collaborators can see a ticket across teams (`list_for_user_including_collab`).
- **Comment / mention** — comments support @mentions (highlighted); optional email notifications.
- **Edit subject** — staff/admin can change a ticket's subject.
- **Close** — a reporter can close their own ticket (with a confirmation message); staff/admin close with a comment.
- **Reopen** — admins can reopen a closed ticket (`_clear_closed_at`, guarded).
- **Search** — by ticket id / number.

Times are stored in UTC and rendered in the browser's local time.

---

## 9. Tasks

Tasks are **IT-only** (all endpoints depend on `require_it`). A task has an assignee, creator, optional linked ticket, status and priority. Rules enforced server-side: completing/cancelling requires a comment; a completed/cancelled task cannot be reopened. The "assigned to me" list joins the assignee so the UI shows the assignee name (not "Unassigned"). Where enabled, staff/admin can edit a task's assignee, title and description.

---

## 10. Dynamic category forms

Any category can carry extra questions without code changes. Forms are keyed by **category name** (not team), defined either in `config.yaml` (`category_forms`) or in the `category_forms` DB table. `_category_forms()` **merges DB over config**, so admin-edited forms override config and everything else still falls back to config. The ticket form renders the fields for the selected category; answers are validated server-side (required, valid `select` options, `show_if` conditions) and stored in `category_data`. Hardcoded Network/Hardware/Social Media fields remain in code; shared option lists (`social_media_*`) can be reused via `options_from`.

---

## 11. Admin-configurable entities (DB-backed)

Editable live from the Admin screen, no restart:

| Entity | Table | Endpoints | Notes |
|---|---|---|---|
| User roles / team | `users` | `PATCH /admin/users/{id}/role`, `/team` | can't remove own admin |
| Local passwords | `user_passwords` | `PATCH /admin/users/{id}/password` | SHA-256; adds local fallback for AD accounts |
| SLA targets | `sla_config` | `PUT /admin/sla` | per priority, minutes |
| Teams | `teams` | `POST /admin/teams`, `DELETE /admin/teams/{id}` | id is immutable key; can't delete default or a team with users |
| Team → categories | `team_category_map` | `PUT /admin/team-categories/{id}` | empty = fall back to config/flat |
| Outbound webhook | `webhook_outbound` | `PUT /admin/webhook` | falls back to config until first saved; token never returned |
| Team → projects | `team_project_map` | `PUT /admin/team-projects/{id}` | no fallback: empty = team can't send tickets |
| Departments | `departments` | `POST`/`DELETE /admin/departments` | text on tickets, no FK |
| Rooms | `rooms` | `POST`/`DELETE /admin/rooms` | name match case-insensitive |
| Category fields | `category_forms` | `PUT`/`DELETE /admin/category-forms/{category}` | full field builder |

Except for team → projects, these resolve **DB-first with config fallback**, so the app is safe to deploy before the data is migrated in.

---

## 12. Configuration & the SQLite→Postgres migration

`config.yaml` is loaded by `config_loader.Config`. Required (hard-indexed) blocks: `branding` (incl. `company_name`), `tickets` (`prefix`, `priorities`, `categories`), `network_problems`, `requests`, `uploads`, `sla_defaults`. Optional (`.get`-guarded): `postgres`, `database`, `active_directory`, `oidc`, `jwt`, `teams`, `team_categories`, `team_problem_types`, `departments`, `asset_teams`, `social_media_*`, `category_forms`, `rooms`, `account_types`, `exchange`.

The project migrated from SQLite to PostgreSQL. Recurring migration pitfalls that shaped the code: placeholders `?`→`%s`; `RETURNING id` instead of `lastrowid`; named row access (`RealDictCursor`) not positional; TEXT date columns need `::timestamp`; `NOW()` and real interval math; and **`ON CONFLICT` requires a real unique constraint** — tables created pre-migration (e.g. `rooms`) may lack one, so code that assumed it was fixed to check-then-insert.

### Migrations (apply in order against the DB `config.postgres.name` names)
1. `004_departments.sql` — `departments` table + seed.
2. `005_normalize_usernames.sql` — lowercase usernames + case-insensitive unique index (optional hygiene).
3. `006_category_forms.sql` — `category_forms` table.
4. `007_teams.sql` — `teams` table.
5. `008_team_categories.sql` — `team_category_map` table.
6. `013_outbound_webhook.sql` — `webhook_outbound` and `team_project_map` tables (see `migrations/` for 009–012).

Then `migrate_config_to_db.py` imports existing `teams`, `team_categories`, `category_forms`, and `rooms` from `config.yaml` so they become editable in Admin.

---

## 13. Internationalization

Two languages, English and Hebrew. `LangContext` keeps the current language, exposes `t(key, values)`, and sets `lang` + `dir` on `<html>`; the CSS uses logical properties so the entire layout mirrors for RTL automatically. Strings live in `i18n/strings.js` as nested EN/HE objects. Dynamic category-form labels carry `label_en` / `label_he`.

---

## 14. Email / notifications

Optional. `email_helper.py` builds notifications (ticket created, assigned, commented, team/staff alerts) and dispatches via `exchange_client.py` (SMTP by default, per `config.exchange.method`). Sends are backgrounded so a slow mail server never blocks a request; failures are logged, not fatal.

---

## 15. Analysis & dashboard

`team_stats.py` provides team-scoped counts, averages, SLA compliance, trends and breakdowns. The dashboard (`/dashboard`) shows a team's overview (or a basic per-user view for role `user`). Analysis (`/analysis`) supports breakdowns by status, priority, type, **department**, room, requester, assignee (tickets) and status/priority/assignee/creator (tasks), with time windows and an admin team filter. Charts render with Recharts.

---

## 16. Deployment

1. **Frontend build** (on a machine with Node): `cd frontend-src && npm install && npm run build` → outputs `dist/`. The build is platform-independent; the resulting static `dist/` is copied to the server.
2. **Backend**: Python environment with FastAPI/uvicorn/psycopg2/ldap3 etc.; run as an NSSM Windows service on port 8030.
3. **Database**: PostgreSQL reachable per `config.postgres`; apply migrations (§12) then `migrate_config_to_db.py`.
4. **Config**: a complete `config.yaml` (not the reference stub) with the real `postgres` block.
5. **Restart** the service after backend changes; rebuild `dist/` after frontend changes.

> **Critical operational note:** `config.postgres.name` must point at the database that actually holds the schema and data. A wrong DB name surfaces as login failures (`users` table "not found" or empty results), not an obvious config error.

---

## 17. Security considerations

- JWT in an httpOnly cookie (not readable by JS); `cookie_secure` must be true once served over HTTPS.
- Team isolation enforced server-side, never trusting a client-supplied team filter.
- Local passwords are SHA-256 **unsalted** — adequate for a break-glass/internal context but a candidate for upgrade (salted/bcrypt) if requirements tighten; `simple_auth` and the reset endpoint must change together.
- AD service-account credentials (`bind_dn`/`bind_password`) and `jwt.secret` live in `config.yaml` — protect the file; replace placeholder secrets with real generated values.
- Air-gapped: no outbound internet; all dependencies vendored/installed on-prem.

---

## 18. Operations & troubleshooting

- **Admin password reset**: from Admin → Reset password, or directly set `user_passwords.pw_hash` = SHA-256 of the new password for the user's id.
- **"No data" / login fails after a move**: verify `config.postgres.name` is the populated DB (`SELECT current_database()` vs config).
- **`KeyError` on load**: a required `config.yaml` block is missing (see §12).
- **`InvalidColumnReference ... ON CONFLICT`**: the target table lacks the unique constraint the SQL assumes (e.g. `rooms`); use check-then-insert or add the constraint.
- **Logs**: `log_setup.py`; optional Elastic/Filebeat shipping.

---

## 19. Recent changes (2026)

SSO-only login option; UTC→local time; @mention marking; ticket-id search; user-closes-own-ticket; staff/admin subject edit; admin reopen; task detail editing; cross-team "my tickets"; username case-insensitivity fix; analysis by department; and the admin-editable layer: **departments, rooms, teams, team→category assignment, and the dynamic category-field builder** — each DB-backed with config fallback, plus `migrate_config_to_db.py` to import existing config definitions.
