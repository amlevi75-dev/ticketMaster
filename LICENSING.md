# Licensing (commercial, signed seats)

Limits the number of **active staff + admin** users (one shared pool). The limit
is carried in a signed `license.key` the customer cannot forge or edit; without
a valid license the app runs on a small **free tier** (`FREE_TIER_SEATS` in
`modules/license.py`, default 2).

## One-time setup (vendor)
1. `python3 license_keygen.py` → writes `license_private.pem` (**KEEP SECRET,
   never ship**) and prints a public key.
2. Paste that public key into `modules/license.py` → `LICENSE_PUBLIC_KEY_PEM`.
3. Build/ship the app as usual. The private key stays with you.

> Store `license_private.pem` safely and NEVER commit it. Add to `.gitignore`:
> `license_private.pem` and `license.key`.

## Per sale (vendor)
Pick the term with exactly ONE of `--perpetual` / `--expires` / `--days`:
```
# lifetime (never expires)
python3 mint_license.py --licensee "Acme Corp" --seats 25 --perpetual

# fixed expiry date
python3 mint_license.py --licensee "Acme Corp" --seats 10 --expires 2027-12-31

# N days from today (e.g. a 1-year subscription)
python3 mint_license.py --licensee "Acme Corp" --seats 10 --days 365
```
A perpetual license is simply one with no expiry (`expires: null`). The tool
refuses to run if you give none or more than one term, so a lifetime license is
always deliberate. Send the resulting `license.key` to the customer.

## Install (customer)
Drop `license.key` in the application root and restart. Admin shows
“Staff/admin seats: X of N · Licensed to … · expires …”.

## Behaviour
- **Promoting** a user to staff/admin past the limit → blocked with a clear
  message (Admin → user role change).
- **AD login** whose group grants staff/admin when the pool is full → the user
  is signed in as a regular **user** (login never breaks); promoted
  automatically once a seat frees up. A warning is logged.
- **Deactivating** a staff/admin frees their seat.
- **Expired / missing / tampered** license → free tier: existing staff keep
  working, no new seats beyond the free tier.

## Honest limitation
The app ships as Python source, so the public key and the checks are editable on
the customer's server. Signing stops the easy bypass (editing the number) and
keeps honest customers honest, but not someone who edits the source. For
stronger protection ship compiled/obfuscated binaries (PyInstaller / Nuitka /
Cython) — this design works unchanged under that.
