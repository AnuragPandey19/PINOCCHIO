"""Encrypting secrets kept in the database (people's GitHub tokens), with PINOCCHIO_SECRET_KEY.

    token_enc = seal("gho_abc...")     # what is stored: unreadable without the key
    open_sealed(token_enc)             # -> "gho_abc..."

Uses Fernet from the `cryptography` package (AES in CBC mode with an HMAC, so a changed or
foreign value is refused rather than decrypted into garbage). The key lives only in .env:
a copied database alone reveals no token. Make a key with:

    python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"

Losing the key only means people sign in to GitHub again; nothing else depends on it.
"""

from __future__ import annotations

import os

KEY_ENV = "PINOCCHIO_SECRET_KEY"


class VaultError(RuntimeError):
    """No usable key, or a stored value that this key cannot open."""


def _fernet():  # noqa: ANN202 - Fernet
    from cryptography.fernet import Fernet

    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise VaultError(f"{KEY_ENV} is not set, so secrets cannot be stored. Add it to .env (see .env.example).")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise VaultError(f"{KEY_ENV} is not a valid key (it must be 32 random bytes, url-safe base64).") from exc


def key_ready() -> tuple[bool, str]:
    """(usable, message) for the setup check. Never returns the key."""
    try:
        _fernet()
    except VaultError as exc:
        return False, str(exc)
    except ImportError:
        return False, "The cryptography package is missing; run the setup script again."
    return True, "Secret key set."


def seal(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def open_sealed(sealed: str) -> str:
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(sealed.encode()).decode()
    except InvalidToken as exc:
        raise VaultError("A stored secret cannot be opened with the current key (was the key changed?).") from exc
