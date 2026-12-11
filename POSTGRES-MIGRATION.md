# Moving from SQLite to Postgres

Status: **infrastructure built and tested where testable; the actual
query-by-query conversion of `database.py` still needs the real, current
file before it can be done safely.** This is not a small change — see the
honest breakdown of why in the conversation this came from. What's here is
the load-bearing groundwork the rest of the conversion sits on.

---

## 1. config.yaml

```yaml
postgres:
  host: localhost
  port: 5432
  name: ticketmaster
  user: ticketmaster_user
  password: "..."
  sslmode: prefer      # tighten to "require" if the DB is reached over an untrusted link
  pool_min: 2
  pool_max: 10
```

Discrete fields, not a single DSN string — matching the same convention
already used for this migration on another internal tool, so config.yaml
looks the same shape across every app rather than this one being the
exception.

And in `config_loader.py`:

```python
@property
def postgres(self):
    return self._config.get('postgres', {})
```

## 2. Install the driver

```
pip install psycopg2-binary --break-system-packages
```

`psycopg2-binary` ships its own copy of `libpq` — no separate native build
toolchain needed, which matters given this is an offline Windows install.

## 3. `modules/pg_db.py` — the connection layer

Built to be as close to a drop-in replacement for the existing SQLite
`get_db()` as the two databases allow, specifically so the amount of code
that has to change in `database.py` itself is placeholder style and any
SQLite-only functions — not the entire calling convention.

Two real differences it exists to paper over:

- **`.execute()` on the connection directly.** SQLite's driver gives you
  this as a convenience; psycopg2 requires a cursor first. The shim's
  connection object exposes `.execute()` anyway, backed by a cursor it
  manages internally, so `with get_db() as c: c.execute(...)` keeps working
  unchanged everywhere it's already used.
- **Dict-style row access.** `row["username"]`, not `row[2]` — SQLite gets
  this from `row_factory = sqlite3.Row`; the Postgres equivalent is a
  `RealDictCursor`, set up once inside the shim.

**One assumption in there that needs checking against the real
`get_db()`**: the shim auto-commits on a clean exit and rolls back on an
exception. That's the near-universal pattern for this kind of context
manager, but it should be confirmed against the actual current
implementation, not assumed.

Tested against a mocked connection (verified: `.execute()` passthrough,
parameter passing, dict-row access, commit/rollback delegation, the
`returning_id()` helper for replacing `cursor.lastrowid`, and that the
discrete config fields map correctly onto the connection pool's kwargs).
**Not** tested against a live Postgres server — none was available while
building this. Smoke-test it against a real connection before trusting it.

## 4. Four things a real migration on this exact pattern already hit

A different internal tool went through this same SQLite-to-Postgres move
against an actual Postgres instance, and four bugs surfaced that are only
catchable by running the real thing — worth testing for deliberately here
rather than rediscovering the same way twice:

- **Week-number grouping disagrees between engines.** SQLite's
  `strftime('%W', ...)` and Postgres's ISO week can place the same date in
  different week numbers — a weekly trend chart quietly shifts by a week.
  `team_stats.py`'s trend queries group by `date(created_at)`, not by week,
  so this may not bite here — but check anything that does bucket by week.
- **`TIMESTAMP` columns come back as native `datetime` objects**, not
  strings, from psycopg2. Any code doing
  `datetime.fromisoformat(row["created_at"])` breaks the moment that column
  becomes a real `TIMESTAMP` instead of `TEXT` — worth grepping for
  `fromisoformat`/`strptime` against anything this migration converts.
- **Postgres's `GROUP BY` is stricter.** Every selected column that isn't
  aggregated must appear in the `GROUP BY` clause, or Postgres refuses the
  query outright — SQLite tolerates the sloppy version silently.
  `team_stats.py` has several `GROUP BY` queries worth re-checking once
  they're actually run against Postgres.
- **`!=` never matches `NULL`** in standard SQL, the way SQLite's looser
  handling sometimes lets slide. Anywhere this codebase compares a nullable
  column with `!=` — assignee or collaborator checks are the likely spot —
  needs `IS DISTINCT FROM` instead.

None of these are hypothetical; they're what actually broke running this
exact kind of migration once already.

## 5. `scripts/migrate_to_postgres.py` — moving the data

Reads the SQLite file's own schema metadata rather than a hand-written
table list, and generates matching Postgres `CREATE TABLE` statements plus
copies every row. Tested against a fixture covering every real shape this
codebase uses: a single auto-incrementing integer key, a composite key
(`ticket_collaborators`), a text primary key (`sla_config.priority`), and
every column type in use — all four produced correct DDL.

```
python migrate_to_postgres.py --dry-run     # see the plan, write nothing
python migrate_to_postgres.py               # create tables, copy data
```

Deliberately conservative in two ways:

- **No constraints carried over** (NOT NULL, foreign keys, uniqueness).
  SQLite doesn't strictly enforce what a column declares, so blindly
  porting constraints risks the migration rejecting real historical data
  that technically violates them. Land everything first; tighten
  constraints afterward as a deliberate, separate step once you can see
  the data actually sitting in Postgres.
- **Dates stay as TEXT**, not converted to a real `TIMESTAMP` column.
  Converting format on the fly during a bulk copy risks silently
  mis-parsing whatever inconsistent formats accumulated over time. Land
  them as text; convert the column type later once you've verified the
  stored formats are consistent enough to convert safely.

**This has not been run against a live Postgres server either** — same
caveat as the connection shim. Run it against a throwaway/scratch database
first, inspect the result, and only then consider the real one.

---

## What's still needed — and why it needs your file, not a guess

The actual conversion of every query in `database.py` (and `team_stats.py`,
and the direct `get_db()` calls scattered through several route files) is
the remaining, larger piece:

- **Placeholder style**: `?` → `%s`, in every `execute()` call.
- **`cursor.lastrowid` → `RETURNING id`**: every INSERT that currently
  reads `.lastrowid` needs its SQL to end with `RETURNING id`, then read it
  back with the `returning_id()` helper above.
- **Date/time math**: `team_stats.py`'s SLA and average-time calculations
  use SQLite's `julianday()` extensively — Postgres has no equivalent
  function at all. This needs re-deriving with `EXTRACT(EPOCH FROM ...)`
  and `INTERVAL`, not a mechanical find-and-replace, and needs real testing
  against known time differences before trusting the numbers it produces —
  a silently wrong SLA average is far easier to miss than a crashed page.
- **Migration scripts' own introspection**: `add_teams_migration.py` and
  its siblings check `PRAGMA table_info(...)` to decide if a column already
  exists — Postgres's equivalent is querying `information_schema.columns`.

None of this can be done responsibly without the actual current
`database.py` in hand — it's too large and too central to guess at, and
this project has already hit real bugs from trusting memory over checking
the real source. Once it's available, the query-by-query conversion is the
next piece.

## Worth considering for that conversion: a safer path than raw find-and-replace

Given `team_stats.py` alone builds several WHERE clauses dynamically via
f-strings (`_team_clause`, `_window`), a plain find-and-replace of `?` → `%s`
across the whole codebase risks silently missing an occurrence buried inside
one of those multi-line dynamic strings — exactly the kind of change where
one missed placeholder produces a wrong-parameter-count bug that only shows
up on a specific request path, in production.

A more disciplined alternative that was used for this same kind of migration
on another internal tool: introduce SQLAlchemy Core's `text()` construct
with named parameters (`:param`) as a thin layer over the raw SQL — not the
ORM, just the parameter-binding — which works identically against SQLite and
Postgres. That lets the placeholder rewrite happen in two independently
verifiable stages: first swap the connection layer while staying on SQLite
(verify nothing broke, using the app itself as the test), then point the
same code at Postgres by changing only the connection. Turns "did the
placeholder rewrite work" and "did the Postgres migration work" into two
separate questions instead of one entangled one. Worth deciding on
deliberately once the real `database.py` is in hand, rather than defaulting
to the plainer approach by not thinking about it.

