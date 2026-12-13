"""SQLite storage for listings and clients (built-in sqlite3), and THE connection helper.

The DB path comes from env CHEETI_DB (default /data/cheeti.db: a Docker volume, so data
survives restarts and rebuilds). Every module opens the database ONLY through
connect(): WAL journal, busy_timeout 5 s, foreign keys on, synchronous NORMAL, and every
block runs in one transaction (BEGIN IMMEDIATE for writes, so read-then-write steps such
as "next id" never race). The first connect() of a process runs the numbered migrations
(app/migrations.py); seeds load only into a brand-new database or on Demo -> Reset.
Every row belongs to a broker_id; every function takes one (default B01, the demo broker).
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

from app import migrations
from app.util import ids

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_DB = "/data/cheeti.db"
DEFAULT_BROKER = "B01"
SEED_FILES = {
    "B01": ("seed_listings.json", "seed_clients.json"),
    "B02": ("seed_listings_b02.json", "seed_clients_b02.json"),
    "B03": ("seed_bengaluru.json#listings", "seed_bengaluru.json#clients"),  # F12
}
FIRST_CLIENT_NUMBER = 12  # new clients: C013, C014 ... (after the seeds C01-C12)
BUSY_MS = 5000
LISTING_KEYS = [
    "deal",
    "property_type",
    "bhk",
    "locality",
    "area_sqft",
    "floor",
    "rent",
    "price",
    "deposit",
    "maintenance",
    "furnishing",
    "facing",
    "parking",
    "tenant",
    "available_from",
    "owner_name",
    "phone_masked",
    "notes",
    "listed_on",
    "status",
]
_ready: set[str] = set()
_ready_lock = threading.Lock()


def db_path() -> str:
    """Path of the SQLite file."""
    return (os.environ.get("CHEETI_DB") or "").strip() or DEFAULT_DB


def open_db(path: str | None = None) -> sqlite3.Connection:
    """A raw connection with the standard PRAGMAs, in autocommit mode (we BEGIN ourselves)."""
    conn = sqlite3.connect(
        path or db_path(),
        timeout=BUSY_MS / 1000,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.execute(f"PRAGMA busy_timeout = {BUSY_MS}")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


ensure_column = migrations.ensure_column  # kept for older callers


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _count(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def is_brand_new(conn: sqlite3.Connection) -> bool:
    """No migration ever ran here and there are no listings or clients: safe to seed."""
    tables = _tables(conn)
    if "schema_version" in tables and _count(conn, "schema_version"):
        return False
    return all(t not in tables or not _count(conn, t) for t in ("listings", "clients"))


def _seed_new(conn: sqlite3.Connection, fresh: bool) -> None:
    """Sample data for B01 (+ demo deals) only into a brand-new DB.

    The demo broker accounts (and B02's samples) come with the first auth use, and only
    when there are no brokers at all (auth.insert_demo_brokers).
    """
    from app import deals  # late import: deals imports store

    # Look at B01's rows only: another process starting at the same moment may already
    # have added B02's demo seeds, so a plain table count would wrongly skip B01's seeds.
    has_b01 = any(
        conn.execute(
            f"SELECT 1 FROM {t} WHERE broker_id = ? LIMIT 1", (DEFAULT_BROKER,)
        ).fetchone()
        for t in ("listings", "clients")
    )
    if fresh and not has_b01:
        seed_broker(conn, DEFAULT_BROKER)
        deals.seed_demo(conn)


def _wal_on(conn: sqlite3.Connection, tries: int = 50) -> None:
    """Switch the file to WAL. That needs an exclusive lock that SQLite's busy timeout doesn't always
    wait for, so two processes starting on a new DB together could fail with "database is locked" (F15).
    """
    for attempt in range(tries):
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or attempt == tries - 1:
                raise
            time.sleep(0.1)


def init_db(force: bool = False) -> None:
    """Once per process and DB file: WAL on, migrations, first seeds. Safe to call often."""
    path = db_path()
    if path in _ready and not force and os.path.exists(path):
        return
    with _ready_lock:
        if path in _ready and not force and os.path.exists(path):
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = open_db(path)
        try:
            _wal_on(conn)
            fresh = is_brand_new(conn)
            migrations.migrate(conn)
            conn.execute("BEGIN IMMEDIATE")
            try:
                _seed_new(conn, fresh)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        _ready.add(path)


@contextmanager
def connect(write: bool = True) -> Iterator[sqlite3.Connection]:
    """THE way to use the DB: one transaction, committed on success, rolled back on error.

    write=True takes the write lock first (BEGIN IMMEDIATE); write=False is a read snapshot.
    Never open a second connect() inside one: use the `conn` you have.
    """
    init_db()
    conn = open_db()
    try:
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        if conn.in_transaction:
            conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _load_seed(name: str) -> list[dict]:
    """A seed list: 'file.json' (a list) or 'file.json#key' (one list inside the file)."""
    file, _, key = name.partition("#")
    data = json.loads((DATA_DIR / file).read_text(encoding="utf-8"))
    return data[key] if key else data


def _seed_clients(conn: sqlite3.Connection, name: str, broker_id: str) -> None:
    start = conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM clients").fetchone()[0]
    for seq, client in enumerate(_load_seed(name), start):
        client = {k: v for k, v in client.items() if k != "broker_id"}
        conn.execute(
            "INSERT OR IGNORE INTO clients (id, seq, data, broker_id) VALUES (?, ?, ?, ?)",
            (client["id"], seq, json.dumps(client), broker_id),
        )


def _seed_listings(conn: sqlite3.Connection, name: str, broker_id: str) -> None:
    start = conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM listings").fetchone()[
        0
    ]
    for seq, listing in enumerate(_load_seed(name), start):
        if not conn.execute(
            "SELECT 1 FROM listings WHERE id = ?", (listing["id"],)
        ).fetchone():
            _insert(
                conn,
                normalise_listing(listing),
                seq,
                {"source": "seed"},
                None,
                broker_id,
            )


def seed_broker(conn: sqlite3.Connection, broker_id: str) -> None:
    """Load one demo broker's seed listings + clients (rows already there are kept)."""
    files = SEED_FILES.get(broker_id)
    if files:
        _seed_listings(conn, files[0], broker_id)
        _seed_clients(conn, files[1], broker_id)


def normalise_listing(listing: dict) -> dict:
    """All listing keys present; defaults for listed_on and status."""
    out = {key: listing.get(key) for key in LISTING_KEYS}
    out["id"] = listing.get("id")
    out["listed_on"] = out["listed_on"] or date.today().isoformat()
    out["status"] = out["status"] or "active"
    return out


def _insert(
    conn: sqlite3.Connection,
    listing: dict,
    seq: int,
    meta: dict,
    source_key: str | None,
    broker_id: str = DEFAULT_BROKER,
) -> None:
    conn.execute(
        "INSERT INTO listings (id, seq, listed_on, status, source_key, data, meta, broker_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            listing["id"],
            seq,
            listing["listed_on"],
            listing["status"],
            source_key,
            json.dumps(listing),
            json.dumps(meta),
            broker_id,
        ),
    )


def _next_id(conn: sqlite3.Connection) -> str:
    """Next listing id: L009, L010, ... (after the seeds L01-L08)."""
    return ids.next_id(conn, "listings", "L", floor=8)


def list_listings(broker_id: str = DEFAULT_BROKER) -> list[dict]:
    """A broker's listings, newest first."""
    with connect(write=False) as conn:
        rows = conn.execute(
            "SELECT data FROM listings WHERE broker_id = ? "
            "ORDER BY listed_on DESC, seq DESC",
            (broker_id,),
        )
        return [json.loads(row[0]) for row in rows]


def get_listing(
    listing_id: str, broker_id: str = DEFAULT_BROKER
) -> tuple[dict, dict] | None:
    """(listing, meta), or None if missing or another broker's."""
    with connect(write=False) as conn:
        row = conn.execute(
            "SELECT data, meta FROM listings WHERE id = ? AND broker_id = ?",
            (listing_id, broker_id),
        ).fetchone()
    return (json.loads(row[0]), json.loads(row[1])) if row else None


def find_by_source(source_key: str, broker_id: str = DEFAULT_BROKER) -> str | None:
    """Id of the listing this broker saved earlier from this source (e.g. sample s1)."""
    with connect(write=False) as conn:
        row = conn.execute(
            "SELECT id FROM listings WHERE source_key = ? AND broker_id = ?",
            (source_key, broker_id),
        ).fetchone()
    return row[0] if row else None


def save_listing(
    listing: dict,
    meta: dict,
    listing_id: str | None = None,
    source_key: str | None = None,
    broker_id: str = DEFAULT_BROKER,
) -> dict:
    """Insert a new listing (new id) or replace one of this broker's. Returns the saved listing."""
    with connect() as conn:
        existing = None
        if (
            not listing_id and source_key
        ):  # same post / sample again: same row, even when
            found = conn.execute(
                "SELECT id FROM listings WHERE source_key = ? AND "  # 2 race
                "broker_id = ?",
                (source_key, broker_id),
            ).fetchone()
            listing_id = found[0] if found else None
        if listing_id:
            existing = conn.execute(
                "SELECT seq, listed_on FROM listings WHERE id = ? " "AND broker_id = ?",
                (listing_id, broker_id),
            ).fetchone()
        if existing:
            saved = normalise_listing(
                {**listing, "id": listing_id, "listed_on": existing[1]}
            )
            conn.execute(
                "UPDATE listings SET status = ?, data = ?, meta = ? WHERE id = ? AND broker_id = ?",
                (
                    saved["status"],
                    json.dumps(saved),
                    json.dumps(meta),
                    listing_id,
                    broker_id,
                ),
            )
            return saved
        seq = conn.execute(
            "SELECT COALESCE(MAX(seq), -1) + 1 FROM listings"
        ).fetchone()[0]
        out: dict = {}

        def insert(new_id: str) -> None:
            out["saved"] = normalise_listing({**listing, "id": new_id})
            _insert(conn, out["saved"], seq, meta, source_key, broker_id)

        ids.insert_new(conn, lambda: _next_id(conn), insert)
        return out["saved"]


def count_rows(table: str, broker_id: str) -> int:
    """How many rows of `table` (listings / clients) belong to the broker."""
    if table not in ("listings", "clients"):
        raise ValueError("Unknown table")
    with connect(write=False) as conn:
        return conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE broker_id = ?", (broker_id,)
        ).fetchone()[0]


# ---------------------------------------------------------------- clients


def list_clients(broker_id: str = DEFAULT_BROKER) -> list[dict]:
    """A broker's clients in saved order (no phone fields: see client_phone)."""
    with connect(write=False) as conn:
        rows = conn.execute(
            "SELECT data FROM clients WHERE broker_id = ? ORDER BY seq", (broker_id,)
        )
        return [json.loads(row[0]) for row in rows]


def get_client(client_id: str, broker_id: str = DEFAULT_BROKER) -> dict | None:
    """One of the broker's clients, or None."""
    with connect(write=False) as conn:
        row = conn.execute(
            "SELECT data FROM clients WHERE id = ? AND broker_id = ?",
            (client_id, broker_id),
        ).fetchone()
    return json.loads(row[0]) if row else None


def client_phone(client_id: str, broker_id: str = DEFAULT_BROKER) -> str | None:
    """The client's encrypted phone token (never the plain number), or None."""
    with connect(write=False) as conn:
        row = conn.execute(
            "SELECT phone_enc FROM clients WHERE id = ? AND broker_id = ?",
            (client_id, broker_id),
        ).fetchone()
    return row[0] if row else None


def _next_client_id(conn: sqlite3.Connection) -> str:
    """Next client id: C013, C014, ... (non-numeric ids like CB01 are ignored).

    Never an id a network intro still names: a deleted client's co-deal must not point at
    a new client (F15)."""
    return ids.next_id(
        conn,
        "clients",
        "C",
        floor=FIRST_CLIENT_NUMBER,
        extra_sql="SELECT client_id FROM intros",
    )


def save_client(
    client: dict,
    broker_id: str = DEFAULT_BROKER,
    client_id: str | None = None,
    phone: tuple[str, str] | None = None,
) -> dict | None:
    """Insert a new client, or replace one of this broker's (None if it isn't theirs).

    `phone` is (phone_enc, phone_hash); None keeps the saved phone, ("", "") removes it.
    """
    with connect() as conn:
        if client_id:
            if not conn.execute(
                "SELECT 1 FROM clients WHERE id = ? AND broker_id = ?",
                (client_id, broker_id),
            ).fetchone():
                return None
            saved = {**client, "id": client_id}
            conn.execute(
                "UPDATE clients SET data = ? WHERE id = ? AND broker_id = ?",
                (json.dumps(saved), client_id, broker_id),
            )
        else:
            seq = conn.execute(
                "SELECT COALESCE(MAX(seq), -1) + 1 FROM clients"
            ).fetchone()[0]
            out: dict = {}

            def insert(new_id: str) -> None:
                out["saved"] = {**client, "id": new_id}
                conn.execute(
                    "INSERT INTO clients (id, seq, data, broker_id) VALUES (?, ?, ?, ?)",
                    (new_id, seq, json.dumps(out["saved"]), broker_id),
                )

            ids.insert_new(conn, lambda: _next_client_id(conn), insert)
            saved = out["saved"]
        if phone is not None:
            conn.execute(
                "UPDATE clients SET phone_enc = ?, phone_hash = ? WHERE id = ? "
                "AND broker_id = ?",
                (phone[0] or None, phone[1] or None, saved["id"], broker_id),
            )
        return saved


def delete_client(client_id: str, broker_id: str = DEFAULT_BROKER) -> bool:
    """Delete one of the broker's clients. True if deleted."""
    with connect() as conn:
        cur = conn.execute(
            "DELETE FROM clients WHERE id = ? AND broker_id = ?", (client_id, broker_id)
        )
        return cur.rowcount > 0


# ---------------------------------------------------------------- demo reset


def delete_broker_rows(
    conn: sqlite3.Connection,
    broker_id: str,
    keep: tuple[str, ...] = ("brokers", "sessions"),
    keep_records: bool = False,
) -> None:
    """Delete the broker's rows in every table with a broker_id column (except `keep`).

    Tables keyed only by listing_id (like inbox_seen) lose the rows of its listings.
    keep_records (privacy delete, F09C): co-deals with a SafeSplit agreement stay, because
    the OTHER broker needs that proof; a demo reset drops them (the ledger stays, append-only).
    """
    tables = sorted(_tables(conn) - {"schema_version", "rate_hits"})
    columns = {
        t: {row[1] for row in conn.execute(f"PRAGMA table_info({t})")} for t in tables
    }
    ids = [
        row[0]
        for row in conn.execute(
            "SELECT id FROM listings WHERE broker_id = ?", (broker_id,)
        )
    ]
    if "intros" in tables:  # network intros name the broker on either side (done first:
        intro_ids = [
            row[0]
            for row in conn.execute(  # intros also have a listing_id column)
                "SELECT id FROM intros WHERE client_broker_id = ? OR listing_broker_id = ?",
                (broker_id, broker_id),
            )
        ]
        kept: set[str] = set()
        if "agreements" in tables:
            from app import trust  # late import: trust imports store via network

            if keep_records:
                kept = {
                    row[0] for row in conn.execute("SELECT intro_id FROM agreements")
                }
            else:
                trust.forget_intros(conn, intro_ids)
        for intro_id in intro_ids:
            if intro_id not in kept:
                conn.execute("DELETE FROM intros WHERE id = ?", (intro_id,))
                if (
                    not keep_records
                ):  # demo reset: the partner's half of the co-deal goes too
                    conn.execute("DELETE FROM deals WHERE intro_id = ?", (intro_id,))
    for table in tables:
        if table in keep or (table == "intros" and keep_records):
            continue
        if "broker_id" in columns[table]:
            conn.execute(f"DELETE FROM {table} WHERE broker_id = ?", (broker_id,))
        elif "listing_id" in columns[table] and ids:
            marks = ",".join("?" * len(ids))
            conn.execute(f"DELETE FROM {table} WHERE listing_id IN ({marks})", ids)


def reset_broker(broker_id: str) -> None:
    """Delete everything a demo broker has and load their seeds (demo deals, blind shares) again."""
    from app import deals, network, trust_score  # late import: all import store

    with connect() as conn:
        delete_broker_rows(conn, broker_id)
        seed_broker(conn, broker_id)
        trust_score.seed_demo_history(conn, broker_id, deals.now())  # F18: the Trust card's history
        if broker_id == DEFAULT_BROKER:
            deals.seed_demo(conn)
        network.seed_shares(conn, broker_id)
