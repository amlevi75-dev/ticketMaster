# Files reconstructed after total server loss

The production server was completely gone — no backup found. These files
were never uploaded to me at any point in this project; I only ever saw
them referenced by everything else that calls them. Every one below is
tested, not just written and hoped — see exactly what was tested next to
each file. They are new code fulfilling observed behavioral contracts,
not restorations of your original source.

## Written with real confidence (I have your actual pasted/uploaded content)

- **`config_loader.py`** — your exact pasted file, plus every property
  added across this project, plus one you were missing: `exchange`
  (without it, `exchange_client.py`'s `getattr(config, "exchange", {})`
  would silently return `{}` forever, and email would just never work
  with nothing pointing at why).
- **`config.yaml`** (delivered earlier as `config_reconstructed.yaml`) —
  your exact pasted snapshot. Passwords/secrets filled in after that
  snapshot are genuinely gone.
- **`routes/language.py`** — your real uploaded file, with the missing
  `Request` import fixed (the exact bug identified when you first
  uploaded it).

## Written from inferred contracts, then tested end-to-end

- **`utils/auth.py`** — JWT session auth. Tested: sign-in/decode round
  trip, a *tampered* token correctly rejected (not just a missing one),
  `require_it`/`require_admin` correctly enforce role boundaries,
  `sign_out` clears the cookie.
- **`utils/helpers.py`** — `get_context`, `flash` (verified one-time and
  self-clearing), `save_attachment` (verified it writes a real file with
  correct metadata).
- **`modules/simple_auth.py`** — tested against the real `UserDB`: correct
  password authenticates, wrong password and unknown user both rejected.
- **`modules/exchange_client.py`** — SMTP path tested with a mocked
  server: correct host/port/TLS/login/recipients, signature appended,
  disabled config sends nothing.
- **`modules/email_helper.py`** — tested the recipient-collection logic,
  including confirming *why* internal notes must bypass it (it correctly
  includes both reporter and assignee — exactly the leak an internal note
  can't afford).
- **`routes/api.py`** — the asset lookup API. The weakest reconstruction
  by a real margin: I have almost no concrete evidence of what this
  originally did. It's an honest placeholder that always reports
  "not found" rather than inventing a fake asset system. Verified it
  registers and responds correctly. Replace its body once you have real
  asset-system integration details.
- **`utils/i18n.py`** — the `LANGUAGES` constant backing the (likely
  vestigial) `/language/{code}` session endpoint. The real, current i18n
  system is entirely in the React frontend and doesn't touch this at all.
- **`templates/test_email.html`** — self-contained, not extending a
  `base.html` I never saw. Verified it renders correctly through the real
  `Jinja2Templates` + `get_context` chain.

## Two real bugs caught only by testing the whole app together

Neither would have been caught testing files in isolation — both came
from actually importing and running `main.py`'s complete chain:

1. **`routes/api_tasks.py`** (the live, registered API router — not a
   dead Jinja file) still imported and called `RequestDB` for a
   "linked_request" field on the new-task form's options. Fixed: the
   field is now hardcoded to `None` rather than calling a class that no
   longer exists — kept in the response shape so nothing that reads it
   breaks, since there's nothing left to look up.
2. **`api_sso.router` was never registered in `main.py`.** Lost when
   `main.py` was rebuilt to remove the deprecated request module — SSO
   has been completely unreachable in every version delivered since,
   silently swallowed by the React catch-all instead of erroring. Fixed.

## Verified together, as one running app

- Full `main.py` import chain — every module, no missing pieces
- The startup event runs `init_database()` and creates a working database
- The React SPA serves correctly at `/dashboard`
- An unauthenticated API request correctly returns 401
- **The complete login flow**: POST credentials → cookie issued → cookie
  unlocks a protected endpoint → `/auth/me` reports correct identity →
  wrong password correctly rejected
- SSO status endpoint reaches real JSON, not the React catch-all

## Python packages confirmed required (install before running)

Discovered as genuine missing dependencies while running these tests —
not guesses, actual `ModuleNotFoundError`s from running the real code:

```
pip install python-multipart --break-system-packages   # file uploads
pip install ldap3 --break-system-packages               # AD authentication
pip install PyJWT --break-system-packages                # session tokens (utils/auth.py)
pip install psycopg2-binary --break-system-packages       # only if/when Postgres is wired in
pip install cryptography requests --break-system-packages # only if SSO is enabled
```
