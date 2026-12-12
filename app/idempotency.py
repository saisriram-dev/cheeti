"""Idempotency-Key (F14): a double tap or a network retry gets the FIRST answer again.

The /app sends a fresh key per user action (api.js). The first request with a key reserves
(key, broker_id, route) in table `idempotency` (migration m013) and stores its JSON answer;
the same key again replays that answer (header Idempotent-Replay: true) and runs nothing.
Two at the same moment: the second waits for the first. Answers are kept 24 h; a 5xx or a
non-JSON answer is not kept (so a retry runs again).
"""

from __future__ import annotations

import time

from app import store

HEADER = "idempotency-key"
TTL_SECONDS = 24 * 60 * 60
MAX_KEY = 100
MAX_BODY = 256 * 1024
SKIP_PREFIXES = ("/api/auth/", "/api/payments/razorpay/webhook", "/pay/", "/api/tts", "/api/demo/")


def now() -> float:
    return time.time()


def applies(method: str, path: str, key: str | None) -> bool:
    """Only POSTs that carry a sane key, and not the routes that set cookies or stream audio."""
    return (method == "POST" and bool(key) and 0 < len(key) <= MAX_KEY and key.isprintable()
            and not path.startswith(SKIP_PREFIXES))


def begin(key: str, broker_id: str, route: str) -> tuple[str, dict | None]:
    """('new', None) = run it; ('replay', saved answer); ('busy', None) = the first still runs."""
    moment = now()
    with store.connect() as conn:
        conn.execute("DELETE FROM idempotency WHERE created_at < ?", (moment - TTL_SECONDS,))
        row = conn.execute("SELECT status, body, content_type FROM idempotency WHERE key = ? "
                           "AND broker_id = ? AND route = ?", (key, broker_id, route)).fetchone()
        if row is None:
            conn.execute("INSERT INTO idempotency (key, broker_id, route, created_at) "
                         "VALUES (?, ?, ?, ?)", (key, broker_id, route, moment))
            return "new", None
    if row[0] is None:
        return "busy", None
    return "replay", {"status": row[0], "body": row[1], "content_type": row[2]}


def finish(key: str, broker_id: str, route: str, status: int, body: bytes,
           content_type: str) -> None:
    """Keep the first answer (JSON, under 5xx, not too big); otherwise free the key."""
    keep = status < 500 and content_type.startswith("application/json") and len(body) <= MAX_BODY
    with store.connect() as conn:
        if keep:
            conn.execute("UPDATE idempotency SET status = ?, body = ?, content_type = ? WHERE "
                         "key = ? AND broker_id = ? AND route = ?",
                         (status, body, content_type, key, broker_id, route))
        else:
            conn.execute("DELETE FROM idempotency WHERE key = ? AND broker_id = ? AND route = ?",
                         (key, broker_id, route))


def drop(key: str, broker_id: str, route: str) -> None:
    """The first request crashed: free the key so a retry runs."""
    with store.connect() as conn:
        conn.execute("DELETE FROM idempotency WHERE key = ? AND broker_id = ? AND route = ?",
                     (key, broker_id, route))


def wait(key: str, broker_id: str, route: str, seconds: float = 20.0,
         step: float = 0.1) -> dict | None:
    """Wait for the first request's answer (None if it never came)."""
    end = now() + seconds
    while now() < end:
        time.sleep(step)
        with store.connect(write=False) as conn:
            row = conn.execute("SELECT status, body, content_type FROM idempotency WHERE key = ? "
                               "AND broker_id = ? AND route = ?", (key, broker_id, route)).fetchone()
        if row is None:
            return None
        if row[0] is not None:
            return {"status": row[0], "body": row[1], "content_type": row[2]}
    return None
