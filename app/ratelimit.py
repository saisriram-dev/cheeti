"""Rate limit for login and PIN checks (F08B): 10 tries a minute per IP and per phone/broker.

Tries are kept in table `rate_hits` (same SQLite file), so every worker shares them and a
restart doesn't reset them. Old rows are deleted as we go.
"""

from __future__ import annotations

import time

from fastapi import Request

from app import crypto, store

LIMIT = 10
WINDOW = 60.0
MESSAGE = "Too many tries. Please wait a minute and try again."


def now() -> float:
    """Current time in seconds (tests monkeypatch this)."""
    return time.time()


def client_ip(request: Request) -> str:
    """The caller's IP: the first X-Forwarded-For hop (Render/proxies), else the socket peer."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    return request.client.host if request.client else "unknown"


def phone_key(digits: str) -> str:
    """A rate-limit key for a phone number that never stores the number itself."""
    return "phone:" + crypto.lookup_hash(digits)


def allow(keys: list[str], limit: int = LIMIT, window: float = WINDOW) -> bool:
    """Count one try for every key; False (and nothing counted) if any key is at the limit."""
    moment = now()
    with store.connect() as conn:
        conn.execute("DELETE FROM rate_hits WHERE at < ?", (moment - window,))
        for key in keys:
            used = conn.execute("SELECT COUNT(*) FROM rate_hits WHERE key = ? AND at >= ?",
                                (key, moment - window)).fetchone()[0]
            if used >= limit:
                return False
        conn.executemany("INSERT INTO rate_hits (key, at) VALUES (?, ?)",
                         [(key, moment) for key in keys])
    return True


def pin_keys(request: Request, broker_id: str) -> list[str]:
    """Keys for a PIN check by a logged-in (or default) broker: their IP and their account."""
    return [f"pin-ip:{client_ip(request)}", f"pin-broker:{broker_id}"]


def login_keys(request: Request, phone: str) -> list[str]:
    """Keys for a login: the IP, and the phone (only if it looks like a mobile number)."""
    keys = [f"login-ip:{client_ip(request)}"]
    digits = crypto.digits_only(phone or "")[-10:]
    if len(digits) == 10:
        keys.append(phone_key(digits))
    return keys
