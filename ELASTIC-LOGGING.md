# Structured logging → Elasticsearch

## What this is, and isn't

This is a separate, operational log — auth attempts, ticket lifecycle
events, errors — meant for searching and correlating across the whole app
in Kibana. It is **not** a replacement for the ticket activity trail already
visible in the UI (`TicketDB.log_activity`, stored in SQLite) — that's the
business record of what happened to a ticket, shown to users. This is for
you: "did this person's login work," "how many tickets did Tech open this
week," "what happened right before this error." The two overlap in content
sometimes (a ticket being created shows up in both) — that's intentional,
not duplication to clean up.

The app never talks to Elasticsearch directly. It writes JSON lines to a
file; Filebeat, a separate process, tails that file and ships it. If
Elasticsearch is slow or down, Filebeat handles its own retry and backlog —
it never becomes a problem for a request in this app. Piping logs straight
to Elasticsearch over HTTP from inside a request would repeat the exact
mistake this project already made once with synchronous email.

## What's now logged, with structured fields

- **AD authentication** (`ad_auth.py`) — every attempt, success, and
  failure. Previously these were `print()` statements, invisible to any log
  file or pipeline; now they're real log events with `user` and `result`.
- **SSO login** (`api_sso.py`, `oidc_auth.py`) — every stage: state
  mismatch, ADFS errors, token exchange failure, display-name and
  role/team resolution, final success — each with `user`, `action`,
  `result`, and (on success) `role`/`team`.
- **Ticket created** — `ticket_id`, `ticket_number`, `user`, `team`,
  `category`, `priority`, and whether it was filed on someone's behalf.
  This event didn't exist before at all.
- **Ticket updated / status changed** — `ticket_id`, `user`, `team`, the
  list of what changed, and old/new status when it's a status change.

Every one of these carries `action` as a consistent field name, so a Kibana
query like `action:"sso_login" AND result:"failure"` or
`action:"ticket_created" AND team:"tech"` works immediately.

## Setup

**1. Nothing to install for the JSON logging itself** — `modules/log_setup.py`
uses only the standard library. Call it once at startup, in `main.py`,
before the app starts serving:

```python
from modules.log_setup import configure_logging
configure_logging()   # writes logs/app.jsonl by default
```

Put this near the top of `main.py`, after your other imports, before
`app = FastAPI(...)`. It's additive — console output keeps working exactly
as it does now; this just also writes a rotating JSON file
(`logs/app.jsonl`, 10MB × 5 backups by default).

**2. Install Filebeat** on the server — a single binary, nowhere near the
Node.js toolchain trouble from earlier in this project. Download the
Windows zip from Elastic (or transfer it if this box has no internet
access at all), extract it, and install it as a Windows service per
Elastic's standard instructions for your Filebeat version.

**3. Use `filebeat.yml`** (alongside this doc) — edit the `paths:` entry
to match your actual install location, and set `output.elasticsearch.hosts`
to your real cluster. Add credentials if your cluster requires them.

**4. Start the Filebeat service**, then create/generate a few log events
(sign in, open a ticket) and check Kibana's Discover view for the
`parkmaster-logs-*` index — you should see documents with real fields
(`action`, `user`, `ticket_id`), not one long message string.

## Extending this to more events later

Use `log_event()` the same way the existing call sites do:

```python
from modules.log_setup import log_event
import logging

log_event(log, logging.INFO, "Something happened",
    action="my_new_action", user=user["username"], ticket_id=ticket_id)
```

Keep field names consistent with what's already used (`user`, `ticket_id`,
`action`, `team`, `result`) — that consistency is what makes cross-cutting
Kibana queries work, rather than every event type needing its own search
syntax.

## One gap worth knowing about

`delete_user.py` (and the other one-off scripts) print to the console when
run manually — that output isn't captured by this pipeline at all, since
they're not part of the running app process. If you want script runs
audited in Elastic too, that's a separate small change (point them at the
same `configure_logging()` setup) — say so if it matters and I'll add it.
