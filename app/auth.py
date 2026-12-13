"""Broker accounts: phone + 4-digit PIN, sessions, lockout and the demo brokers.

Tables `brokers` and `sessions` live in the same SQLite file as listings (created by
app/migrations.py). Phones are stored only encrypted (crypto.encrypt) plus a lookup hash; a PIN
only as a salted PBKDF2 hash. A request without a valid session acts as demo broker
B01 ("via_default": true), so "/" and CI keep working without logging in.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from fastapi import Request

from app import crypto, entitlements, store
from app.util.errors import CheetiError
from app.util import ids

COOKIE = "cheeti_session"
SESSION_DAYS = 30
SESSION_SECONDS = SESSION_DAYS * 24 * 3600
MAX_TRIES = 5
LOCK_SECONDS = 5 * 60
SEEN_EVERY = 60  # seconds between last_seen updates
PIN_ROUNDS = 200_000
LANGUAGES = ("te-en", "hi-en", "en", "kn-en")
FIRST_NEW_NUMBER = 100  # new brokers: B101, B102 ...
PIN_RE = re.compile(r"^\d{4}$")
MOBILE_RE = re.compile(r"^[6-9]\d{9}$")
class AuthError(CheetiError):
    """A friendly message and an HTTP status for the API."""


def now() -> float:
    """Current time in seconds (tests monkeypatch this)."""
    return time.time()


# ---------------------------------------------------------------- storage


_brokers_ready: set[str] = set()


def insert_demo_brokers(conn: sqlite3.Connection) -> None:
    """Load seed_brokers.json (and each demo broker's seed data): every demo broker that is not
    there yet (an older DB gets B03 Namma Homes, F12, without touching B01 / B02)."""
    for broker in json.loads((store.DATA_DIR / "seed_brokers.json").read_text(encoding="utf-8")):
        if _row(conn, broker["id"]) is not None:
            continue
        salt, pin_hash = _demo_pin_hash(broker["id"], broker["demo_pin"])
        added = conn.execute(
            "INSERT OR IGNORE INTO brokers (id, name, pin_hash, pin_salt, city, language, is_demo, "
            "demo_pin, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (broker["id"], broker["name"], pin_hash, salt, broker.get("city", "Hyderabad"),
             broker.get("language", "te-en"), int(bool(broker.get("is_demo"))),
             broker["demo_pin"], now())).rowcount
        if not added:
            continue
        entitlements.apply_demo_plan(conn, broker["id"])  # B01 Pro (FOUNDING299), B02 free
        if broker["id"] != store.DEFAULT_BROKER:  # B01's seeds are the Round 2 seeds
            store.seed_broker(conn, broker["id"])


def ensure_demo_brokers() -> None:
    """Once per process and DB: the demo brokers exist (any missing one is added)."""
    path = store.db_path()
    if path in _brokers_ready and os.path.exists(path):
        return
    with store.connect() as conn:
        insert_demo_brokers(conn)
    _brokers_ready.add(path)


@contextmanager
def connect(write: bool = True) -> Iterator[sqlite3.Connection]:
    """store.connect() with rows as sqlite3.Row (and the demo brokers in place)."""
    ensure_demo_brokers()
    with store.connect(write) as conn:
        conn.row_factory = sqlite3.Row
        yield conn


def _row(conn: sqlite3.Connection, broker_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM brokers WHERE id = ?", (broker_id,)).fetchone()


def public(row: sqlite3.Row, via_default: bool = False) -> dict:
    """The broker as the API shows it: masked phone, demo_pin only for demo brokers."""
    phone_masked = None
    if row["phone_enc"]:
        try:
            phone_masked = crypto.mask_phone(crypto.decrypt(row["phone_enc"]))
        except ValueError:
            phone_masked = None
    return {
        "id": row["id"], "name": row["name"], "city": row["city"], "language": row["language"],
        "is_demo": bool(row["is_demo"]),
        "demo_pin": row["demo_pin"] if row["is_demo"] else None,
        "phone_masked": phone_masked, "via_default": via_default,
    }


def get_broker(broker_id: str) -> dict | None:
    """Public view of one broker, or None."""
    with connect(write=False) as conn:
        row = _row(conn, broker_id)
    return public(row) if row else None


def demo_brokers() -> list[dict]:
    """The one-tap demo brokers: id, name, city, demo_pin."""
    with connect(write=False) as conn:
        rows = conn.execute("SELECT id, name, city, demo_pin FROM brokers "
                            "WHERE is_demo = 1 ORDER BY id").fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------- PIN and phone


def _hash_pin(pin: str, salt: str) -> str:
    raw = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), PIN_ROUNDS)
    return raw.hex()


@lru_cache(maxsize=8)
def _demo_pin_hash(broker_id: str, pin: str) -> tuple[str, str]:
    """Demo PINs are public, so their salt is fixed and the hash cached (fast test DBs)."""
    salt = hashlib.sha256(f"cheeti-demo:{broker_id}".encode("utf-8")).hexdigest()[:32]
    return salt, _hash_pin(pin, salt)


def _new_pin_hash(pin: str) -> tuple[str, str]:
    """(salt hex, hash hex) for a new PIN."""
    salt = secrets.token_hex(16)
    return salt, _hash_pin(pin, salt)


def check_pin_format(pin: str) -> str:
    """The PIN if it is exactly 4 digits, else AuthError."""
    pin = (pin or "").strip()
    if not PIN_RE.match(pin):
        raise AuthError("PIN must be exactly 4 digits")
    return pin


def normalise_phone(phone: str) -> str:
    """'+91 98765-43210' -> '9876543210'; AuthError if it isn't an Indian mobile."""
    digits = re.sub(r"[\s\-()]", "", phone or "")
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not MOBILE_RE.match(digits):
        raise AuthError("Enter a 10-digit Indian mobile number")
    return digits


def _minutes_left(locked_until: float) -> int:
    return max(1, math.ceil((locked_until - now()) / 60))


def locked_message(minutes: int) -> str:
    return f"Locked for {minutes} minute{'' if minutes == 1 else 's'}. Try again then."


def _check_pin(conn: sqlite3.Connection, row: sqlite3.Row, pin: str) -> None:
    """Compare the PIN; count failures and lock after 5. Raises AuthError (401/423)."""
    if row["locked_until"] > now():
        raise AuthError(locked_message(_minutes_left(row["locked_until"])), 423)
    good = hmac.compare_digest(_hash_pin(pin, row["pin_salt"]), row["pin_hash"])
    if good:
        conn.execute("UPDATE brokers SET failed_pins = 0, locked_until = 0 WHERE id = ?",
                     (row["id"],))
        return
    failed = row["failed_pins"] + 1
    if failed >= MAX_TRIES:
        until = now() + LOCK_SECONDS
        conn.execute("UPDATE brokers SET failed_pins = 0, locked_until = ? WHERE id = ?",
                     (until, row["id"]))
        conn.commit()
        raise AuthError(locked_message(_minutes_left(until)), 423)
    conn.execute("UPDATE brokers SET failed_pins = ? WHERE id = ?", (failed, row["id"]))
    conn.commit()
    left = MAX_TRIES - failed
    raise AuthError(f"Wrong PIN. {left} tr{'y' if left == 1 else 'ies'} left.", 401)


# ---------------------------------------------------------------- sessions


def _new_session(conn: sqlite3.Connection, broker_id: str) -> str:
    token = secrets.token_urlsafe(32)
    stamp = now()
    conn.execute("INSERT INTO sessions (token, broker_id, created_at, last_seen) "
                 "VALUES (?, ?, ?, ?)", (token, broker_id, stamp, stamp))
    return token


def session_broker(token: str | None) -> dict | None:
    """The broker of a live session, or None (an expired session is deleted).

    Reads only; last_seen is written at most once a minute, so requests don't queue on writes.
    """
    if not token:
        return None
    with connect(write=False) as conn:
        row = conn.execute("SELECT broker_id, created_at, last_seen FROM sessions WHERE token = ?",
                           (token,)).fetchone()
        broker = _row(conn, row["broker_id"]) if row else None
    if not row:
        return None
    expired = now() - row["created_at"] > SESSION_SECONDS
    if expired or now() - row["last_seen"] > SEEN_EVERY:
        with connect() as conn:
            if expired:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            else:
                conn.execute("UPDATE sessions SET last_seen = ? WHERE token = ?", (now(), token))
    if expired:
        return None
    return public(broker) if broker else None


def current_broker(request: Request) -> dict:
    """The logged-in broker, or demo broker B01 with via_default=True."""
    broker = session_broker(request.cookies.get(COOKIE))
    if broker:
        return broker
    with connect(write=False) as conn:
        return public(_row(conn, store.DEFAULT_BROKER), via_default=True)


def end_session(token: str | None) -> None:
    """Log out: forget the session token."""
    if token:
        with connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def end_all_sessions(broker_id: str) -> int:
    """Log out all devices: delete every session of the broker. Returns how many."""
    with connect() as conn:
        return conn.execute("DELETE FROM sessions WHERE broker_id = ?", (broker_id,)).rowcount


# ---------------------------------------------------------------- actions


def _next_broker_id(conn: sqlite3.Connection) -> str:
    """B101, B102 ...; never the id of a deleted broker whose co-deals a partner still keeps (F15)."""
    return ids.next_id(conn, "brokers", "B", width=0, floor=FIRST_NEW_NUMBER,
                       extra_sql="SELECT client_broker_id FROM intros "
                                 "UNION SELECT listing_broker_id FROM intros "
                                 "UNION SELECT old_id FROM trust_carry")  # F18: no deleted id comes back


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())[:60]
    if not name:
        raise AuthError("Please enter your name")
    return name


def _clean_language(language: str | None) -> str:
    language = (language or "te-en").strip()
    if language not in LANGUAGES:
        raise AuthError("Language must be one of: " + ", ".join(LANGUAGES))
    return language


def signup(name: str, phone: str, pin: str, city: str = "", language: str = "") -> tuple[dict, str]:
    """New broker -> (broker, session token). AuthError 409 if the phone is taken."""
    name = _clean_name(name)
    digits = normalise_phone(phone)
    pin = check_pin_format(pin)
    language = _clean_language(language)
    city = " ".join((city or "").split())[:40] or "Hyderabad"
    phone_hash = crypto.lookup_hash(digits)
    with connect() as conn:
        if conn.execute("SELECT 1 FROM brokers WHERE phone_hash = ?", (phone_hash,)).fetchone():
            raise AuthError("This phone number already has an account. Please log in.", 409)
        broker_id = _next_broker_id(conn)
        salt, pin_hash = _new_pin_hash(pin)
        trial = entitlements.trial_values()  # every new broker: a 14-day Pro trial
        conn.execute(
            "INSERT INTO brokers (id, name, phone_enc, phone_hash, pin_hash, pin_salt, city, "
            "language, is_demo, created_at, plan, plan_period, plan_until, trial_ends_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
            (broker_id, name, crypto.encrypt(digits), phone_hash, pin_hash, salt, city,
             language, now(), trial["plan"], trial["plan_period"], trial["plan_until"],
             trial["trial_ends_at"]))
        token = _new_session(conn, broker_id)
        return public(_row(conn, broker_id)), token


def login(phone: str, pin: str) -> tuple[dict, str]:
    """Phone + PIN -> (broker, session token). AuthError 401 / 423."""
    digits = normalise_phone(phone)
    pin = check_pin_format(pin)
    with connect() as conn:
        row = conn.execute("SELECT * FROM brokers WHERE phone_hash = ?",
                           (crypto.lookup_hash(digits),)).fetchone()
        if not row:
            raise AuthError("No account with this number yet. Please sign up.", 401)
        _check_pin(conn, row, pin)
        return public(row), _new_session(conn, row["id"])


def demo_login(broker_id: str) -> tuple[dict, str]:
    """One-tap login for a demo broker -> (broker, session token)."""
    with connect() as conn:
        row = _row(conn, broker_id or "")
        if not row or not row["is_demo"]:
            raise AuthError("That demo broker doesn't exist", 404)
        return public(row), _new_session(conn, broker_id)


def verify_pin(broker_id: str, pin: str) -> bool:
    """True if the PIN is right (same lockout as login), else AuthError."""
    pin = check_pin_format(pin)
    with connect() as conn:
        row = _row(conn, broker_id)
        if not row:
            raise AuthError("Not found", 404)
        _check_pin(conn, row, pin)
    return True


def update_profile(broker_id: str, name: str | None = None, city: str | None = None,
                   language: str | None = None) -> dict:
    """Change name / city / language (only the ones given)."""
    changes: dict[str, str] = {}
    if name is not None:
        changes["name"] = _clean_name(name)
    if city is not None:
        changes["city"] = " ".join(city.split())[:40] or "Hyderabad"
    if language is not None:
        changes["language"] = _clean_language(language)
    with connect() as conn:
        for column, value in changes.items():  # column names come from the fixed keys above
            conn.execute(f"UPDATE brokers SET {column} = ? WHERE id = ?", (value, broker_id))
        return public(_row(conn, broker_id))


def reset_demo(broker_id: str) -> None:
    """Delete a demo broker's rows everywhere (not the account) and reload their seeds."""
    with connect() as conn:
        row = _row(conn, broker_id)
        if not row or not row["is_demo"]:
            raise AuthError("Only demo brokers can be reset", 403)
        conn.execute("UPDATE brokers SET failed_pins = 0, locked_until = 0 WHERE id = ?",
                     (broker_id,))
        entitlements.apply_demo_plan(conn, broker_id)  # the demo plan comes back too
    store.reset_broker(broker_id)
