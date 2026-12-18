"""
VENDOR TOOL — mint a signed license file for one customer.

Pick the term with exactly ONE of --perpetual / --expires / --days:

    # lifetime (never expires)
    python3 mint_license.py --licensee "Acme Corp" --seats 25 --perpetual

    # time-limited to a fixed date
    python3 mint_license.py --licensee "Acme Corp" --seats 10 --expires 2027-12-31

    # time-limited for N days from today (e.g. a 1-year subscription)
    python3 mint_license.py --licensee "Acme Corp" --seats 10 --days 365

Reads license_private.pem (from license_keygen.py) and writes license.key —
the single-line token you send to the customer. They drop license.key in the
application root; the app verifies it offline against the embedded public key.
A perpetual license is simply one with no expiry date (expires: null).
"""

import argparse
import base64
import datetime
import json

from cryptography.hazmat.primitives.serialization import load_pem_private_key

PRIV_PATH = "license_private.pem"
OUT_PATH = "license.key"


def b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--licensee", required=True, help="customer name")
    ap.add_argument("--seats", type=int, required=True, help="max staff+admin seats")
    ap.add_argument("--perpetual", action="store_true", help="lifetime — never expires")
    ap.add_argument("--expires", default=None, help="fixed expiry date YYYY-MM-DD")
    ap.add_argument("--days", type=int, default=None, help="valid for N days from today")
    ap.add_argument("--out", default=OUT_PATH)
    args = ap.parse_args()

    if args.seats <= 0:
        raise SystemExit("--seats must be positive")

    # Exactly one term must be chosen, so a lifetime license is always a
    # deliberate choice and never the result of a forgotten flag.
    chosen = [args.perpetual, args.expires is not None, args.days is not None]
    if sum(bool(x) for x in chosen) != 1:
        raise SystemExit("choose exactly one of --perpetual / --expires / --days")

    if args.perpetual:
        expires = None
    elif args.days is not None:
        if args.days <= 0:
            raise SystemExit("--days must be positive")
        expires = (datetime.date.today() + datetime.timedelta(days=args.days)).isoformat()
    else:
        datetime.date.fromisoformat(args.expires)  # validate format
        expires = args.expires

    with open(PRIV_PATH, "rb") as f:
        priv = load_pem_private_key(f.read(), password=None)

    payload = {
        "licensee": args.licensee,
        "max_staff_seats": args.seats,
        "expires": expires,
        "issued": datetime.date.today().isoformat(),
    }
    # Sign the exact bytes we encode, with sorted keys so it's reproducible.
    payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    signature = priv.sign(payload_bytes)

    token = b64url(payload_bytes) + "." + b64url(signature)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(token + "\n")

    print(f"Wrote {args.out}")
    print(f"  licensee : {args.licensee}")
    print(f"  seats    : {args.seats}")
    print(f"  term     : {'perpetual (lifetime)' if expires is None else 'expires ' + expires}")


if __name__ == "__main__":
    main()
