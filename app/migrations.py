"""Numbered schema migrations (F08B), run once per process by store.connect().

Table `schema_version` lists the migrations already applied. Each migration runs in
its own BEGIN IMMEDIATE transaction, so two processes starting together apply it once.
Migrations are written to also bring an OLDER database (made before F08B, when every
module created its own tables) up to date: CREATE ... IF NOT EXISTS + missing columns.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from typing import Callable

log = logging.getLogger("cheeti")

VERSION_TABLE = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);
"""


def ensure_column(conn: sqlite3.Connection, table: str, column: str, sql: str) -> bool:
    """Add `column` to `table` if missing (only used inside migrations). True if added."""
    names = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column in names:
        return False
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql}")
    return True


def _run(conn: sqlite3.Connection, sql: str) -> None:
    """Run several statements without executescript (which would COMMIT our transaction)."""
    for statement in sql.split(";"):
        if statement.strip():
            conn.execute(statement)


def m001_core(conn: sqlite3.Connection) -> None:
    """Listings + clients (Round 2), each row owned by a broker; client phones encrypted."""
    _run(conn, """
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
    )""")
    for table in ("listings", "clients"):
        ensure_column(conn, table, "broker_id", "TEXT NOT NULL DEFAULT 'B01'")
    ensure_column(conn, "clients", "phone_enc", "TEXT")
    ensure_column(conn, "clients", "phone_hash", "TEXT")


def m002_accounts(conn: sqlite3.Connection) -> None:
    """Brokers (phone + PIN) and their sessions."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS brokers (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        phone_enc TEXT,
        phone_hash TEXT UNIQUE,
        pin_hash TEXT NOT NULL,
        pin_salt TEXT NOT NULL,
        city TEXT NOT NULL DEFAULT 'Hyderabad',
        language TEXT NOT NULL DEFAULT 'te-en',
        is_demo INTEGER NOT NULL DEFAULT 0,
        demo_pin TEXT,
        failed_pins INTEGER NOT NULL DEFAULT 0,
        locked_until REAL NOT NULL DEFAULT 0,
        created_at REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        broker_id TEXT NOT NULL,
        created_at REAL NOT NULL,
        last_seen REAL NOT NULL
    )""")


def m003_features(conn: sqlite3.Connection) -> None:
    """Group-inbox counts, privacy log, voice settings, learned areas (F05-F07)."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS inbox_seen (
        listing_id TEXT PRIMARY KEY,
        seen_count INTEGER NOT NULL,
        broker_count INTEGER NOT NULL,
        updated_on TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS privacy_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        broker_id TEXT NOT NULL,
        action TEXT NOT NULL,
        target TEXT NOT NULL DEFAULT '',
        at REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS voice_settings (
        broker_id TEXT PRIMARY KEY,
        settings TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS areas (
        broker_id TEXT NOT NULL,
        name TEXT NOT NULL,
        near TEXT NOT NULL DEFAULT '[]',
        added_on TEXT NOT NULL,
        PRIMARY KEY (broker_id, name)
    )""")


def m004_deals(conn: sqlite3.Connection) -> None:
    """Deals + commission (F08)."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS deals (
        id TEXT PRIMARY KEY,
        broker_id TEXT NOT NULL,
        listing_id TEXT NOT NULL,
        client_id TEXT,
        stage TEXT NOT NULL DEFAULT 'new',
        commission_expected INTEGER,
        commission_earned INTEGER,
        split_pct INTEGER NOT NULL DEFAULT 100,
        partner_broker_id TEXT,
        next_action_at TEXT,
        next_action_note TEXT,
        history TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""")


def m005_indexes(conn: sqlite3.Connection) -> None:
    """Every per-broker lookup uses an index (intros get theirs with their table in F09)."""
    _run(conn, """
    CREATE INDEX IF NOT EXISTS idx_listings_broker ON listings (broker_id, listed_on);
    CREATE INDEX IF NOT EXISTS idx_listings_source ON listings (broker_id, source_key);
    CREATE INDEX IF NOT EXISTS idx_clients_broker ON clients (broker_id, seq);
    CREATE INDEX IF NOT EXISTS idx_deals_broker ON deals (broker_id, stage);
    CREATE INDEX IF NOT EXISTS idx_sessions_broker ON sessions (broker_id);
    CREATE INDEX IF NOT EXISTS idx_privacy_log_broker ON privacy_log (broker_id, at)""")


def m006_rate_limits(conn: sqlite3.Connection) -> None:
    """Login / PIN attempts, for the 10-a-minute limit (shared by every worker)."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS rate_hits (
        key TEXT NOT NULL,
        at REAL NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_rate_hits ON rate_hits (key, at)""")


def m007_network(conn: sqlite3.Connection) -> None:
    """Cheeti Network (F09): blind shares, intros between brokers, deals made from an intro."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS network_shares (
        listing_id TEXT NOT NULL,
        broker_id TEXT NOT NULL,
        shared_at TEXT NOT NULL,
        PRIMARY KEY (listing_id, broker_id)
    );
    CREATE TABLE IF NOT EXISTS intros (
        id TEXT PRIMARY KEY,
        client_broker_id TEXT NOT NULL,
        client_id TEXT NOT NULL,
        listing_broker_id TEXT NOT NULL,
        listing_id TEXT NOT NULL,
        score INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'requested',
        split_client_pct INTEGER NOT NULL DEFAULT 50,
        created_at TEXT NOT NULL,
        decided_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_shares_broker ON network_shares (broker_id);
    CREATE INDEX IF NOT EXISTS idx_intros_client_side ON intros (client_broker_id, status);
    CREATE INDEX IF NOT EXISTS idx_intros_listing_side ON intros (listing_broker_id, status)""")
    ensure_column(conn, "deals", "intro_id", "TEXT")


def m008_split_offers(conn: sqlite3.Connection) -> None:
    """Network intros keep every split offer, so both brokers must agree before the reveal."""
    ensure_column(conn, "intros", "offers", "TEXT NOT NULL DEFAULT '[]'")


def m009_plans(conn: sqlite3.Connection) -> None:
    """Plans + billing (F09B): plan columns on brokers, usage, checkouts, invoices, teams."""
    for column, sql in (("plan", "TEXT NOT NULL DEFAULT 'free'"), ("plan_period", "TEXT"),
                        ("plan_until", "TEXT"), ("trial_ends_at", "TEXT"), ("coupon", "TEXT"),
                        ("team_id", "TEXT"), ("plan_cancelled_at", "TEXT")):
        ensure_column(conn, "brokers", column, sql)
    _run(conn, """
    CREATE TABLE IF NOT EXISTS usage (
        broker_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        month TEXT NOT NULL,
        count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (broker_id, kind, month)
    );
    CREATE TABLE IF NOT EXISTS checkouts (
        id TEXT PRIMARY KEY,
        broker_id TEXT NOT NULL,
        plan TEXT NOT NULL,
        period TEXT NOT NULL,
        coupon TEXT,
        amount_paise INTEGER NOT NULL,
        gst_paise INTEGER NOT NULL,
        total_paise INTEGER NOT NULL,
        provider TEXT NOT NULL,
        provider_ref TEXT,
        status TEXT NOT NULL DEFAULT 'created',
        created_at TEXT NOT NULL,
        paid_at TEXT
    );
    CREATE TABLE IF NOT EXISTS invoices (
        id TEXT PRIMARY KEY,
        broker_id TEXT NOT NULL,
        checkout_id TEXT NOT NULL,
        lines TEXT NOT NULL DEFAULT '[]',
        subtotal_paise INTEGER NOT NULL,
        gst_paise INTEGER NOT NULL,
        total_paise INTEGER NOT NULL,
        issued_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS teams (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        owner_broker_id TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS team_invites (
        id TEXT PRIMARY KEY,
        team_id TEXT NOT NULL,
        phone_hash TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_checkouts_broker ON checkouts (broker_id, created_at);
    CREATE INDEX IF NOT EXISTS idx_invoices_broker ON invoices (broker_id, issued_at);
    CREATE INDEX IF NOT EXISTS idx_brokers_team ON brokers (team_id);
    CREATE INDEX IF NOT EXISTS idx_invites_team ON team_invites (team_id, status)""")
    from app import entitlements  # late import: entitlements imports store, store imports us

    for broker_id in ("B01", "B02"):  # demo brokers already in an older DB get their plans
        entitlements.apply_demo_plan(conn, broker_id)


def m010_safesplit(conn: sqlite3.Connection) -> None:
    """Cheeti SafeSplit (F09C): signed agreements, settlements, disputes, the hash-chained
    trust ledger, notifications, and the open "who took it?" voice question."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS agreements (
        id TEXT PRIMARY KEY,
        intro_id TEXT NOT NULL UNIQUE,
        terms TEXT NOT NULL,
        terms_hash TEXT NOT NULL,
        client_signed_at TEXT,
        listing_signed_at TEXT,
        status TEXT NOT NULL DEFAULT 'draft',
        lock_until TEXT,
        closure TEXT,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS settlements (
        id TEXT PRIMARY KEY,
        intro_id TEXT NOT NULL,
        trigger TEXT NOT NULL,
        amount_total_paise INTEGER NOT NULL,
        collected_by_broker_id TEXT NOT NULL,
        method TEXT NOT NULL DEFAULT 'none',
        status TEXT NOT NULL DEFAULT 'due',
        due_at TEXT NOT NULL,
        paid_at TEXT,
        release_after TEXT,
        released_at TEXT,
        provider TEXT,
        provider_ref TEXT,
        breakdown TEXT NOT NULL DEFAULT '{}',
        confirmations TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    );
    CREATE UNIQUE INDEX IF NOT EXISTS idx_settlements_one_open ON settlements (intro_id)
        WHERE status != 'cancelled';
    CREATE INDEX IF NOT EXISTS idx_settlements_collector ON settlements (collected_by_broker_id, status);
    CREATE TABLE IF NOT EXISTS disputes (
        id TEXT PRIMARY KEY,
        settlement_id TEXT NOT NULL,
        opened_by TEXT NOT NULL,
        reason TEXT NOT NULL,
        note TEXT,
        status TEXT NOT NULL DEFAULT 'open',
        resolution TEXT NOT NULL DEFAULT '{}',
        opened_at TEXT NOT NULL,
        resolved_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_disputes_settlement ON disputes (settlement_id, status);
    CREATE TABLE IF NOT EXISTS trust_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        intro_id TEXT NOT NULL,
        at TEXT NOT NULL,
        actor TEXT NOT NULL,
        event TEXT NOT NULL,
        data TEXT NOT NULL DEFAULT '{}',
        prev_hash TEXT NOT NULL,
        hash TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_ledger_intro ON trust_ledger (intro_id, id);
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        broker_id TEXT NOT NULL,
        at TEXT NOT NULL,
        kind TEXT NOT NULL,
        text TEXT NOT NULL,
        link TEXT,
        read INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_notifications_broker ON notifications (broker_id, read, id);
    CREATE TABLE IF NOT EXISTS trust_pending (
        broker_id TEXT PRIMARY KEY,
        listing_id TEXT NOT NULL,
        language TEXT NOT NULL DEFAULT 'en',
        asked_at TEXT NOT NULL
    )""")
    from app import trust  # late import: trust imports store, store imports us

    trust.backfill_agreements(conn)  # co-deals accepted before F09C get a draft to sign


def m011_razorpay(conn: sqlite3.Connection) -> None:
    """Real payments (F09D): one row per payment event (webhook id or checkout confirm) so a
    repeat never counts twice; only ids, amount, status and method type, never card/UPI/payload.
    Brokers can save a Razorpay Route linked account id (acc_...) for automatic payouts."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS payment_events (
        event_id TEXT PRIMARY KEY,
        provider TEXT NOT NULL,
        source TEXT NOT NULL,
        event TEXT NOT NULL,
        order_id TEXT,
        payment_id TEXT,
        amount_paise INTEGER,
        status TEXT,
        method TEXT,
        purpose TEXT,
        ref TEXT,
        at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_payment_events_order ON payment_events(order_id)""")
    ensure_column(conn, "brokers", "payout_account", "TEXT")


def m012_metrics(conn: sqlite3.Connection) -> None:
    """Proof (F10): one row per pipeline run, timings only (no text, no broker: not personal)."""
    _run(conn, """
    CREATE TABLE IF NOT EXISTS metrics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,
        language TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'listing',
        stt_ms INTEGER NOT NULL DEFAULT 0,
        parse_ms INTEGER NOT NULL DEFAULT 0,
        match_ms INTEGER NOT NULL DEFAULT 0,
        total_ms INTEGER NOT NULL DEFAULT 0,
        at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_metrics_source ON metrics (source)""")


UNIQUE_RULES = {  # F14: one business object where only one is allowed
    "idx_invoices_one_per_checkout": "invoices (checkout_id)",
    "idx_listings_one_per_source": "listings (broker_id, source_key) WHERE source_key IS NOT NULL",
    "idx_intros_one_open": "intros (client_broker_id, client_id, listing_broker_id, listing_id) "
                           "WHERE status IN ('requested', 'countered')",
    "idx_deals_one_per_pair": "deals (broker_id, listing_id, client_id) WHERE client_id IS NOT NULL",
}


def m013_no_doubles(conn: sqlite3.Connection) -> None:
    """Idempotency-Key answers (24 h) + UNIQUE indexes for the one-only rules.

    A database that already holds doubles keeps working: that index is skipped (the app
    still checks under the write lock) and a warning is logged."""
    conn.execute("""
    CREATE TABLE IF NOT EXISTS idempotency (
        key TEXT NOT NULL,
        broker_id TEXT NOT NULL,
        route TEXT NOT NULL,
        status INTEGER,
        body BLOB,
        content_type TEXT,
        created_at REAL NOT NULL,
        PRIMARY KEY (key, broker_id, route)
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_idempotency_at ON idempotency (created_at)")
    for name, target in UNIQUE_RULES.items():
        try:
            conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON {target}")
        except sqlite3.IntegrityError:
            log.warning("m013: existing doubles, %s not created", name)


def m014_trust_card(conn: sqlite3.Connection) -> None:
    """F18 Trust card: the broker's trust filter, demo histories (dropped by a demo reset,
    since the table has broker_id), and the old-id -> phone-hash carry list (no broker_id
    column on purpose: a deleted account's bad record follows the same phone)."""
    ensure_column(conn, "brokers", "min_trust", "INTEGER")
    _run(conn, """
    CREATE TABLE IF NOT EXISTS trust_demo_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        broker_id TEXT NOT NULL,
        partner TEXT NOT NULL,
        kind TEXT NOT NULL,
        sid TEXT,
        at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_trust_demo_broker ON trust_demo_history (broker_id);
    CREATE TABLE IF NOT EXISTS trust_carry (
        old_id TEXT PRIMARY KEY,
        phone_hash TEXT NOT NULL,
        deleted_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_trust_carry_phone ON trust_carry (phone_hash)""")


MIGRATIONS: list[tuple[int, str, Callable[[sqlite3.Connection], None]]] = [
    (1, "core listings + clients", m001_core),
    (2, "accounts + sessions", m002_accounts),
    (3, "inbox, privacy log, voice, areas", m003_features),
    (4, "deals", m004_deals),
    (5, "broker_id indexes", m005_indexes),
    (6, "rate limits", m006_rate_limits),
    (7, "cheeti network", m007_network),
    (8, "network split offers", m008_split_offers),
    (9, "plans + billing", m009_plans),
    (10, "safesplit + trust", m010_safesplit),
    (11, "razorpay payment events + payout accounts", m011_razorpay),
    (12, "pipeline metrics", m012_metrics),
    (13, "no doubles: idempotency keys + unique rules", m013_no_doubles),
    (14, "trust card: filter, demo histories, carry", m014_trust_card),
]
LATEST = MIGRATIONS[-1][0]


def applied(conn: sqlite3.Connection) -> set[int]:
    """Versions already in schema_version."""
    conn.execute(VERSION_TABLE)
    return {row[0] for row in conn.execute("SELECT version FROM schema_version")}


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Apply the missing migrations in order (each in BEGIN IMMEDIATE). Returns those applied.

    `conn` must be in autocommit mode (isolation_level=None), as store connections are.
    """
    done: list[int] = []
    for version, name, step in MIGRATIONS:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if version in applied(conn):  # checked under the write lock: another process may have run it
                conn.execute("COMMIT")
                continue
            step(conn)
            conn.execute("INSERT INTO schema_version (version, name, applied_at) VALUES (?, ?, ?)",
                         (version, name, datetime.now(timezone.utc).isoformat(timespec="seconds")))
            conn.execute("COMMIT")
            done.append(version)
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return done
