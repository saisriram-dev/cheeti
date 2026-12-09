"""SQLite storage for listings and clients (built-in sqlite3).

The DB path comes from env CHEETI_DB (default /tmp/cheeti.db). Every connection
makes sure the tables exist and loads the seed files into an empty database.
Each row keeps the record as JSON plus a `meta` JSON (found fields, transcripts...).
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


def _load_seed(name: str) -> list[dict]:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _seed(conn: sqlite3.Connection) -> None:
    """Load seed clients/listings into empty tables."""
    if conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0] == 0:
        for seq, client in enumerate(_load_seed("seed_clients.json")):
            conn.execute("INSERT INTO clients (id, seq, data) VALUES (?, ?, ?)",
                         (client["id"], seq, json.dumps(client)))
    if conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
        for seq, listing in enumerate(_load_seed("seed_listings.json")):
            _insert(conn, normalise_listing(listing), seq, {"source": "seed"}, None)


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
            source_key: str | None) -> None:
    conn.execute(
        "INSERT INTO listings (id, seq, listed_on, status, source_key, data, meta) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (listing["id"], seq, listing["listed_on"], listing["status"], source_key,
         json.dumps(listing), json.dumps(meta)),
    )


def _next_id(conn: sqlite3.Connection) -> str:
    """Next listing id: L009, L010, ... (after the seeds L01-L08)."""
    numbers = [int(row[0][1:]) for row in conn.execute("SELECT id FROM listings")
               if row[0][1:].isdigit()]
    return f"L{max([8, *numbers]) + 1:03d}"


def list_listings() -> list[dict]:
    """All listings, newest first."""
    with connect() as conn:
        rows = conn.execute("SELECT data FROM listings ORDER BY listed_on DESC, seq DESC")
        return [json.loads(row[0]) for row in rows]


def get_listing(listing_id: str) -> tuple[dict, dict] | None:
    """(listing, meta) or None."""
    with connect() as conn:
        row = conn.execute("SELECT data, meta FROM listings WHERE id = ?", (listing_id,)).fetchone()
    return (json.loads(row[0]), json.loads(row[1])) if row else None


def find_by_source(source_key: str) -> str | None:
    """Id of the listing saved earlier from this source (e.g. sample s1)."""
    with connect() as conn:
        row = conn.execute("SELECT id FROM listings WHERE source_key = ?", (source_key,)).fetchone()
    return row[0] if row else None


def save_listing(listing: dict, meta: dict, listing_id: str | None = None,
                 source_key: str | None = None) -> dict:
    """Insert a new listing (new id) or replace an existing one. Returns the saved listing."""
    with connect() as conn:
        existing = None
        if listing_id:
            existing = conn.execute("SELECT seq, listed_on FROM listings WHERE id = ?",
                                    (listing_id,)).fetchone()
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
        _insert(conn, saved, seq, meta, source_key)
        return saved


def list_clients() -> list[dict]:
    """All saved clients in seed order."""
    with connect() as conn:
        return [json.loads(row[0]) for row in conn.execute("SELECT data FROM clients ORDER BY seq")]
