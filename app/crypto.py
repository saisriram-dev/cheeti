"""Encryption for private data (phone numbers) and phone masking.

The key comes from env CHEETI_SECRET. Without it, a random secret is made once in
`cheeti.secret` next to the DB file and reused, so demo mode needs no setup.
Never log a secret or a plain phone number.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from functools import lru_cache
from pathlib import Path

from app import config, store

SALT = b"cheeti-finale-v1"
ITERATIONS = 200_000
SECRET_FILE = "cheeti.secret"


def secret_path() -> Path:
    """Where the generated secret lives: next to the DB file."""
    return Path(store.db_path()).parent / SECRET_FILE


def _file_secret() -> str:
    """Read the generated secret, creating it once if it is missing."""
    path = secret_path()
    if path.is_file():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    path.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(32)
    path.write_text(value, encoding="utf-8")
    return value


def secret() -> str:
    """The app secret: CHEETI_SECRET, else the generated file secret."""
    return config.cheeti_secret() or _file_secret()


@lru_cache(maxsize=8)
def _derive(secret_value: str) -> bytes:
    """32 raw key bytes from the secret (PBKDF2-HMAC-SHA256, fixed app salt)."""
    return hashlib.pbkdf2_hmac("sha256", secret_value.encode("utf-8"), SALT, ITERATIONS)


def _fernet(secret_value: str | None = None):
    """Fernet for the given (or current) secret."""
    from cryptography.fernet import Fernet  # imported here: parse.py imports this module

    raw = _derive(secret_value or secret())
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt(text: str) -> str:
    """Encrypt text -> URL-safe token string."""
    return _fernet().encrypt(text.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    """Decrypt a token from encrypt(). Raises ValueError if it can't be read."""
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError):
        raise ValueError("Could not decrypt") from None


def digits_only(text: str) -> str:
    """Keep the digits; a number with a country code keeps its last 10."""
    digits = re.sub(r"\D", "", text or "")
    return digits[-10:] if len(digits) > 10 else digits


def mask_phone(digits: str) -> str:
    """'9876543210' -> '98XXXXXX10' (spaces, dashes and +91 are ignored)."""
    clean = digits_only(digits)
    return clean[:2] + "X" * 6 + clean[-2:]


def lookup_hash(text: str) -> str:
    """Stable hex HMAC-SHA256 of a phone (or other id), to find it without storing it."""
    value = digits_only(text) or (text or "").strip().lower()
    key = hashlib.sha256(b"lookup:" + _derive(secret())).digest()
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()
