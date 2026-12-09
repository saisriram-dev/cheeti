"""SQLite storage for listings and clients (built-in sqlite3).

The DB path comes from env CHEETI_DB (default /tmp/cheeti.db). Every connection
makes sure the tables exist and loads the Round 2 seed files (broker B01) into an
empty database. Each row keeps the record as JSON plus a `meta` JSON (found fields,
transcripts...). Every row belongs to a broker_id; every function takes one
(default B01, the demo broker, so old callers keep working).
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_BROKER = "B01"
SEED_FILES = {
    "B01": ("seed_listings.json", "seed_clients.json"),
    "B02": ("seed_listings_b02.json", "seed_clients_b02.json"),
}
FIRST_CLIENT_NUMBER = 12  # new clients: C013, C014 ... (after the seeds C01-C12)
LISTING_KEYS = [
    "deal", "property_type", "bhk", "locality", "area_sqft", "floor", "rent", "price",
    "deposit", "maintenance", "furnishing", "facing", "parking", "tenant",
    "available_from", "owner_name", "phone_masked", "notes", "listed_on", "status",
]
SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id TEXT PRIMARY KEY,
    seq INTEGER NOT NULL,
    listed_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    source_key TEXT,
    data TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS clients (
    id TEXT PRIMARY KEY,
    seq INTEGER NOT NULL,
    data TEXT NOT NULL
);
"""


def db_path() -> str:
    """Path of the SQLite file."""
    return (os.environ.get("CHEETI_DB") or "").strip() or "/tmp/cheeti.db"


def ensure_column(conn: sqlite3.Connection, table: str, column: str, sql: str) -> bool:
    """Add `column` to `table` (ALTER TABLE ... ADD COLUMN sql) if missing. True if added."""
    names = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column in names:
        return False
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql}")
    return True


def _migrate(conn: sqlite3.Connection) -> None:
    """Bring an older database up to date; old rows belong to the demo broker B01."""
    for table in ("listings", "clients"):
        ensure_column(conn, table, "broker_id", "TEXT NOT NULL DEFAULT 'B01'")
    ensure_column(conn, "clients", "phone_enc", "TEXT")
    ensure_column(conn, "clients", "phone_hash", "TEXT")


def _load_seed(name: str) -> list[dict]:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _seed_clients(conn: sqlite3.Connection, name: str, broker_id: str) -> None:
    start = conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM clients").fetchone()[0]
    for seq, client in enumerate(_load_seed(name), start):
        client = {k: v for k, v in client.items() if k != "broker_id"}
        conn.execute("INSERT OR IGNORE INTO clients (id, seq, data, broker_id) VALUES (?, ?, ?, ?)",
                     (client["id"], seq, json.dumps(client), broker_id))


def _seed_listings(conn: sqlite3.Connection, name: str, broker_id: str) -> None:
    start = conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM listings").fetchone()[0]
    for seq, listing in enumerate(_load_seed(name), start):
        if not conn.execute("SELECT 1 FROM listings WHERE id = ?", (listing["id"],)).fetchone():
            _insert(conn, normalise_listing(listing), seq, {"source": "seed"}, None, broker_id)


def seed_broker(conn: sqlite3.Connection, broker_id: str) -> None:
    """Load one demo broker's seed listings + clients (rows already there are kept)."""
    files = SEED_FILES.get(broker_id)
    if files:
        _seed_listings(conn, files[0], broker_id)
        _seed_clients(conn, files[1], broker_id)


def _seed(conn: sqlite3.Connection) -> None:
    """Load the Round 2 seed clients/listings (broker B01) into empty tables."""
    listings_file, clients_file = SEED_FILES[DEFAULT_BROKER]
    if conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0] == 0:
        _seed_clients(conn, clients_file, DEFAULT_BROKER)
    if conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
        _seed_listings(conn, listings_file, DEFAULT_BROKER)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open the DB (creating and seeding it if needed); commit on success."""
    Path(db_path()).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path())
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        _seed(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def normalise_listing(listing: dict) -> dict:
    """All listing keys present; defaults for listed_on and status."""
    out = {key: listing.get(key) for key in LISTING_KEYS}
    out["id"] = listing.get("id")
    out["listed_on"] = out["listed_on"] or date.today().isoformat()
    out["status"] = out["status"] or "active"
    return out


def _insert(conn: sqlite3.Connection, listing: dict, seq: int, meta: dict,
            source_key: str | None, broker_id: str = DEFAULT_BROKER) -> None:
    conn.execute(
        "INSERT INTO listings (id, seq, listed_on, status, source_key, data, meta, broker_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (listing["id"], seq, listing["listed_on"], listing["status"], source_key,
         json.dumps(listing), json.dumps(meta), broker_id),
    )


def _next_id(conn: sqlite3.Connection) -> str:
    """Next listing id: L009, L010, ... (after the seeds L01-L08)."""
    numbers = [int(row[0][1:]) for row in conn.execute("SELECT id FROM listings")
               if row[0][1:].isdigit()]
    return f"L{max([8, *numbers]) + 1:03d}"


def list_listings(broker_id: str = DEFAULT_BROKER) -> list[dict]:
    """A broker's listings, newest first."""
    with connect() as conn:
        rows = conn.execute("SELECT data FROM listings WHERE broker_id = ? "
                            "ORDER BY listed_on DESC, seq DESC", (broker_id,))
        return [json.loads(row[0]) for row in rows]


def get_listing(listing_id: str, broker_id: str = DEFAULT_BROKER) -> tuple[dict, dict] | None:
    """(listing, meta), or None if missing or another broker's."""
    with connect() as conn:
        row = conn.execute("SELECT data, meta FROM listings WHERE id = ? AND broker_id = ?",
                           (listing_id, broker_id)).fetchone()
    return (json.loads(row[0]), json.loads(row[1])) if row else None


def find_by_source(source_key: str, broker_id: str = DEFAULT_BROKER) -> str | None:
    """Id of the listing this broker saved earlier from this source (e.g. sample s1)."""
    with connect() as conn:
        row = conn.execute("SELECT id FROM listings WHERE source_key = ? AND broker_id = ?",
                           (source_key, broker_id)).fetchone()
    return row[0] if row else None


def save_listing(listing: dict, meta: dict, listing_id: str | None = None,
                 source_key: str | None = None, broker_id: str = DEFAULT_BROKER) -> dict:
    """Insert a new listing (new id) or replace one of this broker's. Returns the saved listing."""
    with connect() as conn:
        existing = None
        if listing_id:
            existing = conn.execute("SELECT seq, listed_on FROM listings WHERE id = ? "
                                    "AND broker_id = ?", (listing_id, broker_id)).fetchone()
        if existing:
            saved = normalise_listing({**listing, "id": listing_id, "listed_on": existing[1]})
            conn.execute(
                "UPDATE listings SET status = ?, data = ?, meta = ? WHERE id = ?",
                (saved["status"], json.dumps(saved), json.dumps(meta), listing_id),
            )
            return saved
        new_id = _next_id(conn)
        seq = conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM listings").fetchone()[0]
        saved = normalise_listing({**listing, "id": new_id})
        _insert(conn, saved, seq, meta, source_key, broker_id)
        return saved


def count_rows(table: str, broker_id: str) -> int:
    """How many rows of `table` (listings / clients) belong to the broker."""
    if table not in ("listings", "clients"):
        raise ValueError("Unknown table")
    with connect() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE broker_id = ?",
                            (broker_id,)).fetchone()[0]


# ---------------------------------------------------------------- clients


def list_clients(broker_id: str = DEFAULT_BROKER) -> list[dict]:
    """A broker's clients in saved order (no phone fields: see client_phone)."""
    with connect() as conn:
        rows = conn.execute("SELECT data FROM clients WHERE broker_id = ? ORDER BY seq",
                            (broker_id,))
        return [json.loads(row[0]) for row in rows]


def get_client(client_id: str, broker_id: str = DEFAULT_BROKER) -> dict | None:
    """One of the broker's clients, or None."""
    with connect() as conn:
        row = conn.execute("SELECT data FROM clients WHERE id = ? AND broker_id = ?",
                           (client_id, broker_id)).fetchone()
    return json.loads(row[0]) if row else None


def client_phone(client_id: str, broker_id: str = DEFAULT_BROKER) -> str | None:
    """The client's encrypted phone token (never the plain number), or None."""
    with connect() as conn:
        row = conn.execute("SELECT phone_enc FROM clients WHERE id = ? AND broker_id = ?",
                           (client_id, broker_id)).fetchone()
    return row[0] if row else None


def _next_client_id(conn: sqlite3.Connection) -> str:
    """Next client id: C013, C014, ... (non-numeric ids like CB01 are ignored)."""
    numbers = [int(row[0][1:]) for row in conn.execute("SELECT id FROM clients")
               if row[0][1:].isdigit()]
    return f"C{max([FIRST_CLIENT_NUMBER, *numbers]) + 1:03d}"


def save_client(client: dict, broker_id: str = DEFAULT_BROKER, client_id: str | None = None,
                phone: tuple[str, str] | None = None) -> dict | None:
    """Insert a new client, or replace one of this broker's (None if it isn't theirs).

    `phone` is (phone_enc, phone_hash); None keeps the saved phone, ("", "") removes it.
    """
    with connect() as conn:
        if client_id:
            if not conn.execute("SELECT 1 FROM clients WHERE id = ? AND broker_id = ?",
                                (client_id, broker_id)).fetchone():
                return None
            saved = {**client, "id": client_id}
            conn.execute("UPDATE clients SET data = ? WHERE id = ?", (json.dumps(saved), client_id))
        else:
            saved = {**client, "id": _next_client_id(conn)}
            seq = conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM clients").fetchone()[0]
            conn.execute("INSERT INTO clients (id, seq, data, broker_id) VALUES (?, ?, ?, ?)",
                         (saved["id"], seq, json.dumps(saved), broker_id))
        if phone is not None:
            conn.execute("UPDATE clients SET phone_enc = ?, phone_hash = ? WHERE id = ?",
                         (phone[0] or None, phone[1] or None, saved["id"]))
        return saved


def delete_client(client_id: str, broker_id: str = DEFAULT_BROKER) -> bool:
    """Delete one of the broker's clients. True if deleted."""
    with connect() as conn:
        cur = conn.execute("DELETE FROM clients WHERE id = ? AND broker_id = ?",
                           (client_id, broker_id))
        return cur.rowcount > 0


# ---------------------------------------------------------------- demo reset


def delete_broker_rows(conn: sqlite3.Connection, broker_id: str,
                       keep: tuple[str, ...] = ("brokers", "sessions")) -> None:
    """Delete the broker's rows in every table with a broker_id column (except `keep`).

    Tables keyed only by listing_id (like inbox_seen) lose the rows of its listings.
    """
    tables = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    columns = {t: {row[1] for row in conn.execute(f"PRAGMA table_info({t})")} for t in tables}
    ids = [row[0] for row in conn.execute("SELECT id FROM listings WHERE broker_id = ?",
                                          (broker_id,))]
    for table in tables:
        if table in keep:
            continue
        if "broker_id" in columns[table]:
            conn.execute(f"DELETE FROM {table} WHERE broker_id = ?", (broker_id,))
        elif "listing_id" in columns[table] and ids:
            marks = ",".join("?" * len(ids))
            conn.execute(f"DELETE FROM {table} WHERE listing_id IN ({marks})", ids)


def reset_broker(broker_id: str) -> None:
    """Delete everything a demo broker has and load their seeds again."""
    with connect() as conn:
        delete_broker_rows(conn, broker_id)
        seed_broker(conn, broker_id)
