"""Privacy center (F05): phone masking, owner/client number reveal, access log, export, delete.

Phone numbers are kept only encrypted (crypto.encrypt) and shown masked (98XXXXXX10).
A full number leaves the server only after PIN re-entry, or inside the broker's own
data export. Table `privacy_log` (same SQLite file) records who looked at what.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from app import auth, crypto, store
from app.parse import PHONE_RE

ACTIONS = {
    "owner_number_viewed": "You viewed the owner number of {target}",
    "client_number_viewed": "You viewed the number of client {target}",
    "data_exported": "You downloaded all your data",
    "data_deleted": "All your data was deleted",
    "login": "You logged in",
    "logout": "You logged out",
}
LOG_LIMIT = 20
COUNT_TABLES = ("listings", "clients", "deals", "photos")
SKIP_EXPORT = {"sessions", "brokers", "listings", "clients", "schema_version", "rate_hits"}
DELETE_WORD = "DELETE"


class PrivacyError(Exception):
    """A friendly message and an HTTP status for the API."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


# ---------------------------------------------------------------- masking


def find_phone(*texts: str) -> str | None:
    """The first Indian mobile number in the texts, as 10 digits (or None)."""
    for text in texts:
        found = PHONE_RE.search(text or "")
        if found:
            return crypto.digits_only(found.group(1))
    return None


def mask_phones(text: str) -> str:
    """Mask every 10-digit phone number in a text (98XXXXXX10)."""
    def masked(found: re.Match) -> str:
        return " " + crypto.mask_phone(found.group(1)) + " "
    if not text:
        return text or ""
    return re.sub(r"\s{2,}", " ", PHONE_RE.sub(masked, text)).strip()


def owner_phone_meta(meta: dict, *texts: str) -> dict:
    """Put the encrypted owner number from the texts into meta (owner_phone_enc)."""
    digits = find_phone(*texts)
    if digits:
        meta["owner_phone_enc"] = crypto.encrypt(digits)
    return meta


def safe_heard(items: list[dict]) -> list[dict]:
    """Heard items with any phone number masked."""
    return [{**item, "text": mask_phones(item.get("text", ""))} for item in items]


# ---------------------------------------------------------------- access log


@contextmanager
def connect(write: bool = True) -> Iterator[sqlite3.Connection]:
    """store.connect() (table privacy_log comes from app/migrations.py)."""
    with store.connect(write) as conn:
        yield conn


def log_event(broker_id: str, action: str, target: str = "") -> None:
    """Add one line to the broker's access log (never a phone number)."""
    if action not in ACTIONS:
        raise ValueError("Unknown privacy action")
    with connect() as conn:
        conn.execute("INSERT INTO privacy_log (broker_id, action, target, at) VALUES (?, ?, ?, ?)",
                     (broker_id, action, target, auth.now()))


def recent_log(broker_id: str, limit: int = LOG_LIMIT) -> list[dict]:
    """The broker's last `limit` log lines, newest first: {action, target, at, text}."""
    with connect(write=False) as conn:
        rows = conn.execute("SELECT action, target, at FROM privacy_log WHERE broker_id = ? "
                            "ORDER BY at DESC, id DESC LIMIT ?", (broker_id, limit)).fetchall()
    return [{"action": a, "target": t, "at": at, "text": ACTIONS[a].format(target=t)}
            for a, t, at in rows]


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def counts(broker_id: str) -> dict:
    """How many listings, clients, deals and photos the broker has (0 if no table yet)."""
    with connect(write=False) as conn:
        tables = _tables(conn)
        return {name: conn.execute(f"SELECT COUNT(*) FROM {name} WHERE broker_id = ?",
                                   (broker_id,)).fetchone()[0] if name in tables else 0
                for name in COUNT_TABLES}


def overview(broker_id: str) -> dict:
    """GET /api/privacy: {counts, log}."""
    return {"counts": counts(broker_id), "log": recent_log(broker_id)}


# ---------------------------------------------------------------- reveal


def owner_phone(listing_id: str, broker_id: str, pin: str) -> dict:
    """PIN check, then {phone} for the listing's owner. Logged. PrivacyError otherwise."""
    got = store.get_listing(listing_id, broker_id)
    if not got:
        raise PrivacyError("Listing not found", 404)
    _check(broker_id, pin)
    token = got[1].get("owner_phone_enc")
    if not token:
        raise PrivacyError("No owner number saved for this listing", 404)
    phone = _decrypt(token)
    log_event(broker_id, "owner_number_viewed", listing_id)
    return {"phone": phone}


def client_phone(client_id: str, broker_id: str, pin: str) -> dict:
    """PIN check, then {phone} for one of the broker's clients. Logged."""
    if store.get_client(client_id, broker_id) is None:
        raise PrivacyError("Client not found", 404)
    _check(broker_id, pin)
    token = store.client_phone(client_id, broker_id)
    if not token:
        raise PrivacyError("No number saved for this client", 404)
    phone = _decrypt(token)
    log_event(broker_id, "client_number_viewed", client_id)
    return {"phone": phone}


def _check(broker_id: str, pin: str) -> None:
    try:
        auth.verify_pin(broker_id, pin)
    except auth.AuthError as exc:
        raise PrivacyError(exc.message, exc.status) from None


def _decrypt(token: str) -> str:
    try:
        return crypto.decrypt(token)
    except ValueError:
        raise PrivacyError("This number can't be read any more", 410) from None


# ---------------------------------------------------------------- export and delete


def _plain(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return crypto.decrypt(token)
    except ValueError:
        return None


def _rows(conn: sqlite3.Connection, table: str, broker_id: str) -> list[dict]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(f"SELECT * FROM {table} WHERE broker_id = ?", (broker_id,)).fetchall()
    return [{k: row[k] for k in row.keys() if not k.endswith(("_enc", "_hash"))} for row in rows]


def export(broker_id: str) -> dict:
    """Everything of this broker, phones decrypted (only here). Logged."""
    log_event(broker_id, "data_exported")
    broker = auth.get_broker(broker_id) or {}
    with connect() as conn:
        me = conn.execute("SELECT phone_enc FROM brokers WHERE id = ?", (broker_id,)).fetchone()
        listings = []
        for data, meta in conn.execute("SELECT data, meta FROM listings WHERE broker_id = ? "
                                       "ORDER BY seq", (broker_id,)):
            meta = json.loads(meta)
            owner = _plain(meta.pop("owner_phone_enc", None))
            listings.append({**json.loads(data), "owner_phone": owner, "meta": meta})
        clients = [{**json.loads(data), "phone": _plain(token)} for data, token in conn.execute(
            "SELECT data, phone_enc FROM clients WHERE broker_id = ? ORDER BY seq", (broker_id,))]
        columns = {t: {r[1] for r in conn.execute(f"PRAGMA table_info({t})")} for t in _tables(conn)}
        other = {t: _rows(conn, t, broker_id) for t in sorted(columns)
                 if "broker_id" in columns[t] and t not in SKIP_EXPORT}
    profile = {k: v for k, v in broker.items() if k not in ("via_default", "phone_masked")}
    return {"broker": {**profile, "phone": _plain(me[0]) if me else None},
            "listings": listings, "clients": clients, **other}


def delete_everything(broker_id: str, confirm: str, pin: str) -> bool:
    """Delete all of the broker's data and the account. Demo brokers: reset instead.

    Returns True if the account itself is gone (the session must end).
    """
    if (confirm or "").strip() != DELETE_WORD:
        raise PrivacyError('Type DELETE to confirm')
    _check(broker_id, pin)
    broker = auth.get_broker(broker_id)
    if broker and broker["is_demo"]:
        auth.reset_demo(broker_id)
        log_event(broker_id, "data_deleted")
        return False
    from app import trust  # late import: trust imports network, network imports us

    with connect() as conn:
        trust.keep_records(conn, broker_id)  # the partner's proof stays, my name becomes "Deleted broker"
        store.delete_broker_rows(conn, broker_id, keep=(), keep_records=True)
        conn.execute("DELETE FROM brokers WHERE id = ?", (broker_id,))
    return True
