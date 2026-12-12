"""Proof numbers (F10): every pipeline run's timings, and the Stats page summary.

A metrics row holds only source, language, kind and timings: no text, no broker, no phone.
Every number on the Stats page is computed from real rows; a missing value is None ("—").
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app import store

log = logging.getLogger("cheeti.metrics")

RESULTS = Path(__file__).resolve().parent.parent / "eval" / "results.json"
COST_PAISE_PER_NOTE = 25  # ≈ ₹0.25 per 30-second note (Sarvam STT): an estimate, labelled so
COST_NOTE = "≈ ₹0.25 per 30-second note (estimate)"
VOICE_SOURCES = ("voice",)
SPLITS = (("heldout", "Held-out"), ("dev", "Dev"), ("dev-real", "Dev-real"))


def record(result: dict, source: str | None = None) -> None:
    """Store one run's timings from a pipeline RESULT. Never breaks the run it measures."""
    timings = result.get("timings_ms") or {}
    try:
        with store.connect() as conn:
            conn.execute(
                "INSERT INTO metrics (source, language, kind, stt_ms, parse_ms, match_ms, total_ms, at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (source or result.get("source") or "text", result.get("language") or "en",
                 result.get("kind") or "listing",
                 int(timings.get("stt", 0)) + int(timings.get("convert", 0)),
                 int(timings.get("parse", 0)), int(timings.get("match", 0)),
                 int(timings.get("total", 0)),
                 datetime.now(timezone.utc).isoformat(timespec="seconds")))
    except (sqlite3.Error, TypeError, ValueError):
        log.warning("Could not record pipeline metrics")


def percentile(values: list[int], pct: int) -> int | None:
    """Nearest-rank percentile (50 = median); None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def runs(conn: sqlite3.Connection) -> dict:
    """Voice notes processed, median / p90 voice-to-card, runs by language and source, cost."""
    marks = ",".join("?" * len(VOICE_SOURCES))
    voice = [row[0] for row in conn.execute(
        f"SELECT total_ms FROM metrics WHERE source IN ({marks})", VOICE_SOURCES)]
    by_language = {row[0]: row[1] for row in conn.execute(
        "SELECT language, COUNT(*) FROM metrics GROUP BY language ORDER BY COUNT(*) DESC")}
    by_source = {row[0]: row[1] for row in conn.execute(
        "SELECT source, COUNT(*) FROM metrics GROUP BY source ORDER BY COUNT(*) DESC")}
    return {"total": sum(by_source.values()), "voice_notes": len(voice),
            "median_ms": percentile(voice, 50), "p90_ms": percentile(voice, 90),
            "by_language": by_language, "by_source": by_source,
            "speech_cost_paise": len(voice) * COST_PAISE_PER_NOTE if voice else None,
            "cost_note": COST_NOTE}


def accuracy(path: Path = RESULTS) -> dict:
    """Field accuracy per split from eval/results.json (None where a split has no rows)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"run_on": None, "splits": [{"key": k, "label": label, "pct": None, "rows": None}
                                           for k, label in SPLITS]}
    summary = data.get("summary") or {}
    out = []
    for key, label in SPLITS:
        part = summary.get(key) or {}
        fields, ok = part.get("fields"), part.get("field_ok")
        pct = round(100 * ok / fields, 1) if fields and ok is not None else None
        out.append({"key": key, "label": label, "pct": pct, "rows": part.get("rows")})
    return {"run_on": data.get("run_on"), "splits": out}


def plans(conn: sqlite3.Connection) -> dict:
    """Brokers per plan, and paid plan checkouts by provider (sandbox counted apart)."""
    per_plan = {row[0]: row[1] for row in conn.execute(
        "SELECT plan, COUNT(*) FROM brokers GROUP BY plan ORDER BY plan")}
    revenue = {row[0]: row[1] for row in conn.execute(
        "SELECT provider, SUM(total_paise) FROM checkouts WHERE status = 'paid' GROUP BY provider")}
    return {"brokers": per_plan, "revenue_paise": {"sandbox": revenue.get("sandbox", 0),
                                                   "razorpay": revenue.get("razorpay", 0)}}


def safesplit(conn: sqlite3.Connection) -> dict:
    """Money held / released / settled in cash, and whether every trust-ledger chain verifies."""
    from app import trust  # late import: trust imports store

    sums = {row[0]: row[1] for row in conn.execute(
        "SELECT status, SUM(amount_total_paise) FROM settlements "
        "WHERE status IN ('held', 'released', 'settled_direct') GROUP BY status")}
    chains = [row[0] for row in conn.execute("SELECT DISTINCT intro_id FROM trust_ledger")]
    broken = [intro_id for intro_id in chains if not trust._verify(conn, intro_id)["ok"]]
    rows = conn.execute("SELECT COUNT(*) FROM trust_ledger").fetchone()[0]
    return {"held_paise": sums.get("held", 0), "released_paise": sums.get("released", 0),
            "cash_paise": sums.get("settled_direct", 0),
            "ledger": {"chains": len(chains), "rows": rows, "verified": not broken,
                       "broken": broken}}


def summary() -> dict:
    """GET /api/stats: everything the Stats page shows, all from real rows on this server."""
    with store.connect(write=False) as conn:
        conn.row_factory = sqlite3.Row
        return {"runs": runs(conn), "accuracy": accuracy(), "plans": plans(conn),
                "safesplit": safesplit(conn)}
