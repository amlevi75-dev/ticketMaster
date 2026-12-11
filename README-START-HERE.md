# ParkMaster — complete package

Read this first. Everything below is real and tested, but two different
things are bundled here at two different stages of readiness, and
conflating them is the one way this package could actually hurt you.

## Ready to deploy today — runs on SQLite, exactly as your app does now

Everything except the database engine itself: teams, @mentions, config-driven
category forms (including multiselect), SSO via ADFS, structured logging to
Elasticsearch, the "My tickets" fixes, the request-feature removal — all of
it. This is a complete, working app. Deploy it the normal way (see below)
and nothing about how it talks to its database has changed.

## NOT ready — the Postgres migration, 3 of 7 classes done

`postgres-migration-in-progress/` holds real, tested infrastructure — but
only `RoomDB`, `UserDB`, and `SlaDB` are actually converted.
`TicketDB`, `TaskDB`, `DashboardDB`, and `AnalysisDB` — the classes behind
ticket creation, every ticket list, and every dashboard — are still
SQLite-only. **Do not point the running app at Postgres yet.** Splicing the
three converted classes into `modules/database.py` today would leave that
one file half in `%s` placeholders and half in `?`, which breaks regardless
of which database it's pointed at. `modules/database.py` in this package is
deliberately still the SQLite version — just with the deprecated request
feature's schema removed (see below) — not the Postgres one.

---

## Deploying the app (the ready part)

```
routes/     → <project>/routes/       (replace all — includes __init__.py)
modules/    → <project>/modules/      (replace all — includes database.py)
utils/      → <project>/utils/
scripts/    → <project>/              (one-time scripts, run from project root)
dist/       → <project>/dist/         (built frontend, no npm needed)
main.py     → <project>/main.py
```

`frontend-src/` is source only, for rebuilding yourself later — not needed
to deploy.

### One thing that changed in `modules/database.py` this round

The deprecated request feature is now **fully** gone from the schema, not
just the `RequestDB` class:

- `CREATE TABLE IF NOT EXISTS requests(...)` and its column-migration loop — removed
- The two indexes on that table — removed
- **`tasks`' own `FOREIGN KEY(related_request_id) REFERENCES requests(id)`** —
  removed. This was the one that actually mattered: left in place, it would
  have made the entire `tasks` table fail to create the moment this runs
  against a database that enforces foreign keys, not just leave a dangling
  reference. The `related_request_id` column itself stays — just unconstrained
  now — so no historical data is lost, only the broken pointer to a table
  that no longer exists.

If you're upgrading an existing SQLite database rather than starting fresh,
this file uses `CREATE TABLE IF NOT EXISTS`, so it won't touch your existing
`requests` table if one still exists — it just won't create a new one. Drop
it by hand if you want it gone from an existing database too.

### Config and setup

Everything from CATEGORY-FORMS.md, SSO-SETUP.md, and ELASTIC-LOGGING.md still
applies exactly as written — teams, SSO, and Elastic logging setup are
unaffected by any of this round's changes. Read those for the full config.yaml
blocks and `config_loader.py` properties needed.

---

## The Postgres work — what's actually done, what isn't

**Done and tested:**
- `pg_db.py` — the connection shim, drop-in-compatible with the existing
  `get_db()` calling convention. Tested against a mocked connection; not yet
  against a live Postgres server.
- `migrate_to_postgres.py` — schema-introspecting data migration, tested
  against a fixture covering every primary-key shape in your real schema.
  One real bug already found and fixed: a sequence-reset step that
  mistakenly ran against a text primary key.
- `converted-classes/RoomDB.py`, `UserDB.py`, `SlaDB.py` — fully converted,
  each tested end-to-end against the real shim. `RoomDB.py` had a stray
  reference to the now-gone `requests` table, found and fixed in this round.

**Not done:** `TicketDB`, `TaskDB`, `DashboardDB`, `AnalysisDB`. Beyond the
usual placeholder/date-math conversion, all four also still contain dead code
tied to the removed request feature — two stray `LEFT JOIN requests` in
`TicketDB`, a whole method (`get_tasks_from_requests`) in `TaskDB`, several
methods in `DashboardDB` built around a generic `entity == 'tickets' or
'requests'` branch that needs simplifying, and two more whole methods in
`AnalysisDB`. These get cleaned up as each class is converted, not patched
separately beforehand.

Full detail, including four real bugs a completed migration on another
internal tool already hit (week-number grouping, `TIMESTAMP` columns
returning as `datetime` objects, stricter `GROUP BY`, `NULL` comparison with
`!=`) is in `postgres-migration-in-progress/README.md`.

**The path from here:** convert `TicketDB` next (it's the biggest, and
everything else depends on tickets existing), then `TaskDB`,
`DashboardDB`/`AnalysisDB` last. Once all seven classes are done and
`modules/database.py`'s `get_db()` is swapped for `pg_db.py`'s, run the
migration script, and only then point the running app at Postgres.

---

## Verify after deploying

- App starts without the `ModuleNotFoundError` / `ImportError` chain from
  the deleted request module — that's specifically what `routes/__init__.py`
  and `main.py` in this package fix
- Everything from the DEPLOY checklist in earlier rounds still applies:
  team isolation, SSO login, mentions, category forms, the sidebar "My
  tickets" fix
- The app is still reading and writing `ticketmaster.db` (SQLite) — nothing
  about this deploy should touch Postgres
