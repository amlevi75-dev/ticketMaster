# Performance & design improvements — 2026-12-19

## Applied in this package
1. **Concurrency: route handlers `async def` → `def`.** 35 DB-bound handlers across
   api_v1/api_tickets/api_tasks/api_analysis/api_admin now run in FastAPI's worker
   threadpool instead of blocking the event loop (confirmed against FastAPI docs).
   `upload_attachment` stays `async` (it awaits the upload); SSO/OIDC left async.
   → Tune: raise `postgres.pool_max` toward real concurrency; run a few uvicorn workers.
2. **Indexes** — `migrations/011_indexes.sql`: status/team/assignee/reporter/created_at/
   priority/department (+ composites) on tickets, plus tasks and collaborators.
3. **Constraint/default repair** — `migrations/012_constraints.sql`: NOW() defaults +
   backfill on tickets/tasks timestamps; de-dup + UNIQUE on ticket_collaborators;
   case-insensitive UNIQUE on rooms/departments (non-fatal NOTICE if dupes exist).
   Fixes the root cause of the ON CONFLICT / NULL-timestamp bug class.
4. **Per-request work removed:** license file is Ed25519-verified once and re-checked
   only when `license.key` changes (mtime); `dist/index.html` is read once, not per request.
5. **Frontend bundle split:** Analysis (Recharts) and Admin are lazy-loaded; React is a
   separate vendor chunk. Initial load drops ~425 kB (~115 kB gzip) for login/tickets.

## Deploy order
Backend files + rebuilt `dist/`, then run migrations **011** and **012** on the app's
database, then restart. (012 is safe on existing data — it backfills/dedupes first.)

## Recommended next (not in this package)
- Centralize ticket statuses in one module + a DB CHECK (reduce string drift).
- bcrypt/argon2 for local passwords (replace SHA-256 in simple_auth + reset together).
- A small pytest smoke suite against a throwaway Postgres (create/update/analysis) to
  catch migration drift before deploy — this is what keeps catching regressions.
- If `tickets.created_at` is TEXT, migrate date columns to real `timestamptz` so the
  new indexes are actually used by the time-window queries.
