"""
Server-side encryption for the proprietary core measurement dataset.

Design goals (this is the part that makes confidentiality *real*, unlike the
original browser-only prototype where the decryption key necessarily shipped
inside the HTML and could be read with devtools):

1. The encrypted dataset file (``instance/core_data.enc`` by default) is
   NEVER committed to this git repository -- see ``.gitignore``. It must be
   generated locally (``scripts/encrypt_core_data.py``) or placed by whoever
   deploys the server, from the organisation's own measurement CSV.
2. The decryption key is NEVER embedded in source code. It is read from the
   ``PHYX_SHIELD_KEY`` environment variable (a base64-encoded 32-byte key)
   or, if absent, from a local key file (``instance/secret.key``, created
   with ``0600`` permissions on first run) that is also git-ignored.
3. Decryption happens only inside the backend process, in memory. No API
   route returns the raw rows of the built-in dataset -- only aggregated
   model parameters (fit coefficients, R^2, predictions) are ever sent to
   the browser. See ``server/app.py`` for the route-level guarantee.
4. AES-256-GCM is used (authenticated encryption): tampering with the
   ciphertext is detected, not silently decrypted into garbage.

This module intentionally has zero knowledge of the *meaning* of the bytes
it encrypts/decrypts -- it is a generic encrypt_bytes/decrypt_bytes pair.
"""
from __future__ import annotations

import base64
import json
import os
import stat
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_ENV_VAR = "PHYX_SHIELD_KEY"


def _default_instance_dir() -> Path:
    override = os.environ.get("PHYX_SHIELD_HOME")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "instance"


def _keyfile_path() -> Path:
    return _default_instance_dir() / "secret.key"


def load_or_create_key() -> bytes:
    """Return the 32-byte AES key, from env var or local key file.

    A key file is created with restrictive permissions on first run if
    neither the env var nor an existing key file is present. Anyone
    deploying to a shared/production server should instead set
    ``PHYX_SHIELD_KEY`` explicitly (e.g. from a secrets manager) so the key
    never touches disk on that host.
    """
    env_key = os.environ.get(KEY_ENV_VAR)
    if env_key:
        key = base64.b64decode(env_key)
        if len(key) != 32:
            raise ValueError(f"{KEY_ENV_VAR} must decode to exactly 32 bytes (AES-256)")
        return key

    path = _keyfile_path()
    if path.exists():
        return base64.b64decode(path.read_text().strip())

    path.parent.mkdir(parents=True, exist_ok=True)
    key = AESGCM.generate_key(bit_length=256)
    path.write_text(base64.b64encode(key).decode("ascii"))
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)  # 0600, best-effort (no-op on some Windows FS)
    except Exception:
        pass
    return key


def encrypt_bytes(plaintext: bytes, key: bytes | None = None) -> bytes:
    key = key or load_or_create_key()
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plaintext, associated_data=None)
    return nonce + ct  # 12-byte nonce prefix + ciphertext(+16-byte GCM tag)


def decrypt_bytes(blob: bytes, key: bytes | None = None) -> bytes:
    key = key or load_or_create_key()
    aesgcm = AESGCM(key)
    nonce, ct = blob[:12], blob[12:]
    return aesgcm.decrypt(nonce, ct, associated_data=None)


def encrypt_json(obj, key: bytes | None = None) -> bytes:
    return encrypt_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"), key)


def decrypt_json(blob: bytes, key: bytes | None = None):
    return json.loads(decrypt_bytes(blob, key).decode("utf-8"))
