# Alignment build — 2026-12-11

Built on the `frontend-src` + backend tree you uploaded (your new UI, kept as-is).
`dist/` is freshly built from this source (`npm run build`), so the package is
ready to deploy without rebuilding.

## Applied in this package

Backend:
- **Tasks "Unassigned" fix** — `modules/database.py` `TaskDB.list_my_tasks` now
  joins the assignee and selects `assigned_name` (the "assigned to me" list was
  showing every row as Unassigned).
- **Analysis → by department** — `modules/team_stats.py` adds `a_by_department`;
  `routes/api_analysis.py` registers the `department` view (uncapped), dispatches
  it, and labels it. Reads the `department` column on tickets.
- **Username case-insensitivity** — `modules/database.py` `UserDB.by_username`
  matches on `lower(username)` and `UserDB.upsert` stores lowercase;
  `modules/ad_auth.py` lowercases the username in both `authenticate()` and
  `sync_user_to_db()`. Login now works regardless of stored case; no duplicate
  rows created going forward.

Frontend (rebuilt into `dist/`):
- **Departments admin panel** — `src/pages/Admin.jsx` gains an editable
  Departments card (add box + per-row remove; read-only for non-admins).
- `src/api/client.js` — `addDepartment` / `deleteDepartment`.
- `src/i18n/strings.js` — `admin.departments*`, `common.add/remove`,
  `analysis.view.department` in English and Hebrew.

Database migrations (run against the database `config.postgres.name` points to):
- `migrations/004_departments.sql` — creates + seeds the `departments` table
  (required for the Departments admin panel and the by-department analysis to
  show live data; until it runs, `departments()` falls back to the config list).
- `migrations/005_normalize_usernames.sql` — optional hygiene; lowercases stored
  usernames and adds a case-insensitive unique index. The code already works
  without it. Read the header before running if you might have case-duplicate
  accounts.

## NOT applied (needs your decision)

- **SSO-only login** — deliberately left off. Forcing it would remove the local
  admin login you just restored. Say the word (and ideally send your current
  `Login.jsx`) if you want SSO-only reinstated.
- **Task detail editing (assignee/title/description)** — the Nov 5 feature
  (`TaskDB.update_details`, `PATCH /tasks/{id}`, the TaskView edit panel) is NOT
  in this tree. I didn't reconstruct it blind, to avoid diverging from your real
  prod version. Send your prod `api_tasks.py` + `TaskView.jsx` (or say "rebuild
  it") and I'll fold it in.

## Removed (not part of the app)
`probe.py`, `reset_pw.py` (diagnostics), the `snippets/` and stray `frontend/`
folders, and the stale `update_v1.0.*.zip` archives.

---

## Update — Category field builder (Admin)

Added a full, dynamic category question-form builder to the Admin page.

- **DB-backed** `category_forms` table (`migrations/006_category_forms.sql`,
  JSONB). Edited from Admin → no config edit, no restart.
- `modules/database.py` — `CategoryFormDB` (all/get/upsert/delete).
- `routes/api_tickets.py` — `_category_forms()` now merges DB over config, so
  existing `config.yaml` forms keep working and DB edits take precedence.
- `routes/api_admin.py` — overview returns `category_forms`, `all_categories`
  (every category across teams), `field_types`; plus validated
  `PUT/DELETE /admin/category-forms/{category}`.
- `frontend-src` — `CategoryFormsBuilder` panel in `Admin.jsx`: pick any
  category, add/edit/reorder/remove fields, choose type (text, long text,
  dropdown, multi-select, checkbox), set required, options (inline or reuse a
  shared list), and a show-if condition. `client.js` + EN/HE strings added.
- Writes the exact same field schema as the config forms, so the ticket form
  (`NewTicket`) and server-side answer validation treat DB- and config-defined
  forms identically — no change needed there.

Run `migrations/006_category_forms.sql` against the app's database; the feature
degrades to config-only until then.

---

## Update — Rooms editable in Admin + config→DB migration tool

- **Rooms are now DB-backed and editable from Admin** (same pattern as
  Departments): add with name + optional floor, per-row remove. Sources:
  `api_admin` overview and `/tickets/options` now read `RoomDB.all()`
  (`/tickets/options` falls back to config.yaml rooms until migrated).
  New endpoints: `POST /admin/rooms`, `DELETE /admin/rooms/{id}`. The read-only
  RoomsPanel became an editable one; client methods + EN/HE strings added.
- **`migrate_config_to_db.py`** — one-shot, idempotent import of config.yaml's
  `category_forms` (into category_forms) and `rooms` (into rooms) so existing
  config definitions become editable in Admin. Run from the project root after
  migrations 004/006:  `python3 migrate_config_to_db.py`

---

## Update — Teams editable in Admin + rooms ON CONFLICT fix

- **RoomDB.create** no longer uses `ON CONFLICT (name)` (the rooms table has no
  unique constraint in the migrated schema → 500 on add). It check-then-inserts
  case-insensitively instead. Backend-only; fixes "add room" 500.
- **Teams are now DB-backed and editable from Admin.** New `teams` table
  (`migrations/007_teams.sql`, id/name/name_he). `all_teams()` reads it DB-first,
  falling back to config.yaml. New `TeamDB`; endpoints `POST /admin/teams`
  (upsert, slug-validated id) and `DELETE /admin/teams/{id}` (refused for the
  default team or while users are still assigned). Admin gains a Teams panel
  (edit name / name_he, add, remove). client.js + EN/HE strings added.
  Note: team_categories / team_problem_types are still keyed by team id in
  config.yaml — a brand-new team gets the flat category fallback until you add
  its lists there.
- **migrate_config_to_db.py** now also imports config.yaml `teams:` into the
  teams table (run it to make your existing teams editable).

Run migrations in order: 004, 006, 007; then `python3 migrate_config_to_db.py`.

---

## Update — Team→category assignment editable in Admin

- Which categories each team offers is now **DB-backed and editable from Admin**.
  New `team_category_map` table (`migrations/008_team_categories.sql`, JSONB
  per team). `categories_for()` reads it DB-first, then config.team_categories,
  then the flat list. New `TeamCategoryDB`; endpoint
  `PUT /admin/team-categories/{team_id}` (empty list clears the override).
- Admin gains a **Team categories** panel: pick a team, check/uncheck the
  categories it offers, and add brand-new category names. The overview now also
  returns `team_categories` (effective per-team map) and an enriched
  `all_categories` (flat + config + DB map + categories that have a form).
- `migrate_config_to_db.py` now also imports `team_categories` from config.yaml.

Migrations in order: 004, 006, 007, 008; then `python3 migrate_config_to_db.py`.

---

## Update — Analysis metrics + pending status (SLA-paused)

- **New `pending` ticket status** ("waiting on user"). Time spent in pending is
  accumulated (`tickets.pending_seconds` / `pending_since`, migration 010) and
  **excluded from SLA / MTTR / handling time**. Hooked in
  `TicketDB.update_with_timestamps` and the reporter-close path.
- **MTTR** breakdowns (pending excluded): by assignee, by reporter ("per user"),
  by department — added as Analysis views.
- **Technician scorecard** table: First Response Time, Tickets Assigned,
  Tickets Resolved, Average Handling Time — per technician.
- **Ops tiles**: Open Backlog, Overdue (past SLA resolution target, pending
  excluded), Pending on User.
- team_stats: `mttr_by_assignee/reporter/department`, `technician_scorecard`,
  `ops_overview`; api_analysis exposes the views + `ops` + `scorecard`.
  Frontend: tiles + scorecard table + MTTR views + `pending` status in the
  ticket editor. EN/HE strings added. Validated against Postgres.

Run `migrations/010_pending_clock.sql` on the app's database.
