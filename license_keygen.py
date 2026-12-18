"""
VENDOR TOOL — run once to create your signing keypair.

    python3 license_keygen.py

Writes license_private.pem (KEEP SECRET — vendor only, never ship to a
customer) and prints the public key. Paste the printed public key into
modules/license.py (the LICENSE_PUBLIC_KEY_PEM constant), then ship the app.

Anyone holding license_private.pem can mint licenses for your software, so
store it safely (a password manager / secrets vault / offline machine).
"""

import os
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

PRIV_PATH = "license_private.pem"

if os.path.exists(PRIV_PATH):
    print(f"Refusing to overwrite existing {PRIV_PATH}. Move it aside first.")
    raise SystemExit(1)

priv = Ed25519PrivateKey.generate()

priv_pem = priv.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
)
pub_pem = priv.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo,
)

with open(PRIV_PATH, "wb") as f:
    f.write(priv_pem)
os.chmod(PRIV_PATH, 0o600)

print(f"Wrote {PRIV_PATH}  (KEEP SECRET)\n")
print("Paste this into modules/license.py as LICENSE_PUBLIC_KEY_PEM:\n")
print(pub_pem.decode())
