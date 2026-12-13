"""F18 Trust card: ONE deterministic score from provable events, shown blind before an intro.

Facts come only from things Cheeti can prove: the hash-chained SafeSplit ledger (settlements
released or confirmed by the partner's PIN, overdue payments, disputes and who lost them), the
intros table (did the broker answer intro requests?) and the account's age. `trust_card()` is
the one function that turns them into a score, a level and 3-4 reasons; the old SafeSplit
fields (score, band, settled_count ...) come out of the same function, so there is no second score.

Rules (one sentence each, also sent to the app as `factors`):
- start 70; +5 per settled co-deal (max +25), at most 2 per partner count, team-mates count 0;
- +5 clean record: 2+ settled with 2+ different partners and no dispute raised against them;
- -15 per late (overdue) payment, -20 per dispute lost; paying late doesn't erase the overdue;
- +5 / -5 for answering >= 80% / < 50% of intro requests (only after 3+ requests);
- +5 for 6+ months on Cheeti (only with a track record: age alone earns nothing);
- decay: full weight for 6 months, half up to a year, a quarter after that.
No settled, late or disputed co-deal yet = "New on Cheeti" (no number), never a low score.
"""

from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime, timedelta

from app import deals

START = 70
SETTLE_POINTS, SETTLE_MAX, REPEAT_CAP = 5, 25, 2
CLEAN_POINTS, LATE_POINTS, LOST_POINTS = 5, 15, 20
REPLY_POINTS, REPLY_MIN, REPLY_GOOD, REPLY_BAD = 5, 3, 0.8, 0.5
AGE_POINTS, AGE_DAYS = 5, 180
REPLY_HOURS = 72
BANDS = ((80, "Trusted"), (50, "New"), (0, "Low"))  # the F09C SafeSplit band (kept for old cards)
LEVELS = ((85, "Trusted"), (70, "Good"), (55, "Mixed"), (0, "Careful"))
NEW_LEVEL = "New on Cheeti"
FILTER_OPTIONS = (None, 55, 70, 85)  # off, Mixed+, Good+, Trusted only
NEGATIVE = ("overdue", "lost", "disputed", "ignored")  # what follows a re-created account
LEDGER_EVENTS = ("released", "settled_direct", "overdue", "dispute_resolved", "dispute_opened")


def weight(at: datetime | None, today: datetime) -> float:
    """Decay: 1 for the last 180 days, 0.5 up to a year, 0.25 after that."""
    if at is None:
        return 1.0
    days = (today - at).days
    return 1.0 if days <= 180 else 0.5 if days <= 365 else 0.25


def _since(joined: datetime | None, today: datetime) -> str:
    """A bucket, never the exact join date."""
    days = max(0, (today - joined).days) if joined else 0
    if days >= 365:
        return "On Cheeti 1+ year"
    if days >= 180:
        return "On Cheeti 6+ months"
    if days >= 30:
        return "On Cheeti 1+ month"
    return "Joined this month"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _level(score: int, is_new: bool) -> str:
    if is_new:
        return NEW_LEVEL
    return next(name for floor, name in LEVELS if score >= floor)


def _count_settled(settled: list[dict], today: datetime) -> tuple[list[dict], int, int, int]:
    """(counted, partners, repeats skipped, team deals skipped): newest first, 2 per partner."""
    counted, per_partner, repeats, own_team = [], {}, 0, 0
    for fact in sorted(settled, key=lambda f: f.get("at") or today, reverse=True):
        if fact.get("self"):
            own_team += 1
            continue
        key = fact.get("partner") or f"?{fact.get('sid')}"
        if per_partner.get(key, 0) >= REPEAT_CAP:
            repeats += 1
            continue
        per_partner[key] = per_partner.get(key, 0) + 1
        counted.append(fact)
    return counted, len(per_partner), repeats, own_team


def trust_card(facts: list[dict], broker_id: str, today: datetime) -> dict:
    """THE trust score: facts (see load_facts) -> score, level, reasons, factors, spoken lines."""
    mine = [f for f in facts if f["broker"] == broker_id]
    kinds = {k: [f for f in mine if f["kind"] == k] for k in
             ("settled", "overdue", "lost", "disputed", "answered", "ignored", "joined")}
    settled, overdue, lost = kinds["settled"], kinds["overdue"], kinds["lost"]
    w = lambda items: sum(weight(f.get("at"), today) for f in items)  # noqa: E731
    counted, partners, repeats, own_team = _count_settled(settled, today)
    settle_w = w(counted)
    answered, asked = len(kinds["answered"]), len(kinds["answered"]) + len(kinds["ignored"])
    rate = answered / asked if asked else None
    joined = min((f["at"] for f in kinds["joined"] if f.get("at")), default=None)
    is_new = not (settled or overdue or lost)
    points = {
        "settled": min(SETTLE_MAX, SETTLE_POINTS * settle_w),
        "clean": CLEAN_POINTS if settle_w >= 2 and partners >= 2 and not kinds["disputed"] else 0,
        "late": -LATE_POINTS * w(overdue),
        "lost": -LOST_POINTS * w(lost),
        "replies": 0 if asked < REPLY_MIN else REPLY_POINTS if rate >= REPLY_GOOD
        else -REPLY_POINTS if rate < REPLY_BAD else 0,
        "age": AGE_POINTS if not is_new and joined and (today - joined).days >= AGE_DAYS else 0,
    }
    score = max(0, min(100, math.floor(START + sum(points.values()) + 0.5)))
    paid_sids = {f.get("sid") for f in settled}
    late_sids = {f.get("sid") for f in overdue}
    on_time = sum(1 for f in settled if f.get("sid") not in late_sids)
    unpaid = len(late_sids - paid_sids)
    stats = {"settled": len(settled), "on_time_pct": round(100 * on_time / len(settled)) if settled else None,
             "unpaid": unpaid, "lost": len(lost), "answered": answered, "asked": asked}
    level = _level(score, is_new)
    return {
        "score": score, "band": next(name for floor, name in BANDS if score >= floor),
        "settled_count": len(settled), "overdue_count": len(overdue), "disputes_lost": len(lost),
        "disputes_against": len(kinds["disputed"]),
        "level": level, "is_new": is_new, "since": _since(joined, today),
        "reasons": _reasons(stats, is_new, _since(joined, today)),
        "factors": _factors(points, len(counted), repeats, own_team, stats),
        "say": _say(level, score, stats, is_new),
        "demo": any(f.get("demo") for f in mine), "carried": any(f.get("carried") for f in mine),
    }


def _reasons(stats: dict, is_new: bool, since: str) -> list[str]:
    """3-4 short lines: '5 co-deals settled', '100% paid on time', '0 disputes lost' ..."""
    out = []
    if is_new:
        out.append("No settled co-deals yet")
    else:
        out.append(f"{_plural(stats['settled'], 'co-deal')} settled")
        if stats["on_time_pct"] is not None:
            out.append(f"{stats['on_time_pct']}% paid on time")
        if stats["unpaid"]:
            out.append(f"{_plural(stats['unpaid'], 'payment')} overdue now")
        out.append(f"{_plural(stats['lost'], 'dispute')} lost")
    if stats["asked"] >= REPLY_MIN:
        out.append(f"Answers {stats['answered']} of {stats['asked']} intro requests")
    out.append(since)
    return out[:4]


def _factors(points: dict, counted: int, repeats: int, own_team: int, stats: dict) -> list[dict]:
    """Why the score is what it is: one sentence per factor (only those that apply)."""
    p = {k: math.floor(v + 0.5) if v >= 0 else -math.floor(-v + 0.5) for k, v in points.items()}
    out = [{"key": "start", "points": START, "text": "Every broker starts at 70."}]
    if counted:
        out.append({"key": "settled", "points": p["settled"], "text":
                    f"{_plural(counted, 'settled co-deal')} count, 5 points each (max 25); older ones count less."})
    if repeats:
        out.append({"key": "repeats", "points": 0, "text":
                    f"{_plural(repeats, 'repeat deal')} with the same partner not counted (max 2 per partner)."})
    if own_team:
        out.append({"key": "own_team", "points": 0, "text": "Deals inside the broker's own team don't count."})
    if p["clean"]:
        out.append({"key": "clean", "points": p["clean"], "text":
                    "Settled with 2 or more partners and no dispute was raised against them."})
    if p["late"]:
        out.append({"key": "late", "points": p["late"], "text": "15 points off for each late payment, even after paying."})
    if p["lost"]:
        out.append({"key": "lost", "points": p["lost"], "text": "20 points off for each dispute lost."})
    if p["replies"]:
        out.append({"key": "replies", "points": p["replies"], "text":
                    f"Answered {stats['answered']} of {stats['asked']} intro requests."})
    if p["age"]:
        out.append({"key": "age", "points": p["age"], "text": "On Cheeti 6+ months with a track record."})
    return out


def _say(level: str, score: int, stats: dict, is_new: bool) -> dict:
    """The card spoken in the broker's language (te/hi/kn are Latin-script code-mix)."""
    if is_new:
        return {"en": "New on Cheeti. No settled co-deals yet.",
                "te": "Cheeti lo kotha broker. Inka settle ayina co-deals levu.",
                "hi": "Cheeti par naye broker. Abhi tak koi co-deal settle nahi hua.",
                "kn": "Cheeti ge hosa broker. Innu settle aada co-deal illa."}
    n, pct, lost = stats["settled"], stats["on_time_pct"] or 0, stats["lost"]
    out = {"en": f"Trust {level}, {score} out of 100. {n} co-deals settled, {pct}% paid on time, "
                 f"{lost} disputes lost.",
           "te": f"Trust {level}, 100 lo {score}. {n} co-deals settle ayyayi, {pct}% time ki pay chesaru, "
                 f"{lost} disputes odipoyaru.",
           "hi": f"Trust {level}, 100 mein {score}. {n} co-deals settle hue, {pct}% time par payment, "
                 f"{lost} disputes haare.",
           "kn": f"Trust {level}, 100 ralli {score}. {n} co-deals settle aagive, {pct}% samayakke pay, "
                 f"{lost} disputes sotiddare."}
    if stats["unpaid"]:
        extra = {"en": " A payment is overdue right now.", "te": " Ippudu oka payment overdue.",
                 "hi": " Abhi ek payment overdue hai.", "kn": " Eega ondu payment overdue ide."}
        out = {k: v + extra[k] for k, v in out.items()}
    return out


def public(card: dict) -> dict:
    """What another broker may see: level, score (none when new), reasons, factors. No identity."""
    return {"level": card["level"], "score": None if card["is_new"] else card["score"],
            "is_new": card["is_new"], "reasons": card["reasons"], "factors": card["factors"],
            "say": card["say"], "demo": card["demo"]}


# ---------------------------------------------------------------- facts (only provable ones)


def _time(value) -> datetime | None:
    return deals.parse_time(value) if isinstance(value, str) else None


def _ledger_facts(conn: sqlite3.Connection) -> list[dict]:
    import json

    marks = ",".join("?" * len(LEDGER_EVENTS))
    rows = conn.execute(
        "SELECT l.event, l.data, l.at, i.client_broker_id, i.listing_broker_id FROM trust_ledger l "
        "LEFT JOIN intros i ON i.id = l.intro_id WHERE l.intro_id IN (SELECT intro_id FROM agreements) "
        f"AND l.event IN ({marks}) ORDER BY l.id", LEDGER_EVENTS).fetchall()
    out = []
    for event, data, at, client_b, listing_b in rows:
        try:
            data = json.loads(data or "{}")
        except ValueError:
            data = {}
        other = lambda b: listing_b if b == client_b else client_b if b == listing_b else None  # noqa: E731
        base = {"at": _time(at), "sid": data.get("settlement_id")}
        if event in ("released", "settled_direct", "overdue") and data.get("collector"):
            kind = "overdue" if event == "overdue" else "settled"
            out.append({**base, "kind": kind, "broker": data["collector"], "partner": other(data["collector"])})
        elif event == "dispute_resolved":
            out.extend({**base, "kind": "lost", "broker": b, "partner": other(b)} for b in data.get("against") or [])
        elif event == "dispute_opened" and data.get("against"):
            out.append({**base, "kind": "disputed", "broker": data["against"], "partner": other(data["against"])})
    return out


def _reply_facts(conn: sqlite3.Connection, today: datetime) -> list[dict]:
    """Intro requests the listing broker answered, or left unanswered for 72 h+."""
    import json

    cutoff = deals.stamp(today - timedelta(hours=REPLY_HOURS))
    out = []
    for listing_b, client_b, status, created, offers in conn.execute(
            "SELECT listing_broker_id, client_broker_id, status, created_at, offers FROM intros"):
        try:
            by_listing = any(o.get("by") == "listing" for o in json.loads(offers or "[]"))
        except (ValueError, AttributeError):
            by_listing = False
        if status in ("accepted", "declined", "countered") or by_listing:
            kind = "answered"
        elif status == "requested" and (created or "") < cutoff:
            kind = "ignored"
        else:
            continue
        out.append({"kind": kind, "broker": listing_b, "partner": client_b, "at": _time(created)})
    return out


def _demo_facts(conn: sqlite3.Connection) -> list[dict]:
    return [{"kind": kind, "broker": broker, "partner": partner, "sid": sid, "at": _time(at), "demo": True}
            for broker, partner, kind, sid, at in conn.execute(
                "SELECT broker_id, partner, kind, sid, at FROM trust_demo_history ORDER BY id")]


def load_facts(conn: sqlite3.Connection, today: datetime) -> list[dict]:
    """Every provable fact, for every broker (one read; cards for many brokers share it)."""
    facts = _ledger_facts(conn) + _reply_facts(conn, today) + _demo_facts(conn)
    teams = {}
    for broker_id, created, team in conn.execute("SELECT id, created_at, team_id FROM brokers"):
        teams[broker_id] = team
        try:
            joined = datetime.fromtimestamp(float(created)) if created else None
        except (TypeError, ValueError, OverflowError, OSError):
            joined = None
        facts.append({"kind": "joined", "broker": broker_id, "partner": None, "at": joined})
    for fact in facts:  # self-dealing: a co-deal inside one team proves nothing
        team = teams.get(fact["broker"])
        fact["self"] = bool(team) and teams.get(fact.get("partner")) == team
    carried = conn.execute("SELECT c.old_id, b.id FROM trust_carry c JOIN brokers b "
                           "ON b.phone_hash = c.phone_hash").fetchall()
    for old_id, new_id in carried:  # a re-created account keeps its old bad record, not the good
        facts.extend({**f, "broker": new_id, "carried": True} for f in list(facts)
                     if f["broker"] == old_id and f["kind"] in NEGATIVE)
    return facts


def card_in(conn: sqlite3.Connection, broker_id: str, today: datetime) -> dict:
    return trust_card(load_facts(conn, today), broker_id, today)


def cards_in(conn: sqlite3.Connection, brokers, today: datetime) -> dict[str, dict]:
    facts = load_facts(conn, today)
    return {b: trust_card(facts, b, today) for b in brokers}


def remember_deleted(conn: sqlite3.Connection, broker_id: str, today: datetime) -> None:
    """Privacy delete: keep the old id -> phone lookup hash, so a bad record can't be reset."""
    row = conn.execute("SELECT phone_hash FROM brokers WHERE id = ?", (broker_id,)).fetchone()
    if row and row[0]:
        conn.execute("INSERT OR REPLACE INTO trust_carry (old_id, phone_hash, deleted_at) VALUES (?, ?, ?)",
                     (broker_id, row[0], deals.stamp(today)))


# ---------------------------------------------------------------- the trust filter


def min_trust(conn: sqlite3.Connection, broker_id: str) -> int | None:
    row = conn.execute("SELECT min_trust FROM brokers WHERE id = ?", (broker_id,)).fetchone()
    return row[0] if row and row[0] in FILTER_OPTIONS else None


def passes(card: dict, floor: int | None) -> bool:
    """Shown under 'only trust >= X'? New brokers always pass (cold start isn't a low score)."""
    return floor is None or card.get("score") is None or card["score"] >= floor


# ---------------------------------------------------------------- demo histories (labelled demo)

# (partner, kind, days ago, settlement ref). Partners are sample brokers, not accounts.
DEMO_HISTORY: dict[str, dict] = {
    "B01": {"joined": 420, "rows": [
        ("sample-1", "settled", 20, "1"), ("sample-2", "settled", 75, "2"), ("sample-1", "settled", 140, "3"),
        ("sample-3", "overdue", 275, "4"), ("sample-3", "settled", 260, "4"),
        *[("sample-4", "answered", 10 + 30 * i, None) for i in range(7)],
        *[("sample-5", "ignored", 40 + 60 * i, None) for i in range(3)]]},
    "B02": {"joined": 150, "rows": [
        ("sample-6", "settled", 10, "1"), ("sample-6", "settled", 30, "2"), ("sample-6", "settled", 50, "3"),
        ("sample-2", "settled", 90, "4"), ("sample-2", "disputed", 95, "4"),
        ("sample-7", "overdue", 125, "5"), ("sample-7", "settled", 120, "5"),
        *[("sample-8", "answered", 5 + 20 * i, None) for i in range(6)], ("sample-9", "ignored", 60, None)]},
    "B03": {"joined": 120, "rows": [
        ("sample-10", "settled", 40, "1"), ("sample-11", "overdue", 110, "2"), ("sample-11", "settled", 100, "2"),
        ("sample-12", "disputed", 205, "3"), ("sample-12", "lost", 200, "3"),
        *[("sample-13", "answered", 15 + 30 * i, None) for i in range(2)],
        *[("sample-14", "ignored", 20 + 25 * i, None) for i in range(3)]]},
}


def seed_demo_history(conn: sqlite3.Connection, broker_id: str, today: datetime) -> int:
    """Load a demo broker's sample history (after a demo reset / Judge mode). Rows added."""
    plan = DEMO_HISTORY.get(broker_id)
    if not plan or conn.execute("SELECT 1 FROM trust_demo_history WHERE broker_id = ? LIMIT 1",
                                (broker_id,)).fetchone():
        return 0
    rows = [("sample-0", "joined", plan["joined"], None), *plan["rows"]]
    for partner, kind, days, ref in rows:
        sid = f"DEMO-{broker_id}-{ref}" if ref else None
        conn.execute("INSERT INTO trust_demo_history (broker_id, partner, kind, sid, at) VALUES (?, ?, ?, ?, ?)",
                     (broker_id, partner, kind, sid, deals.stamp(today - timedelta(days=days))))
    return len(rows)


# ---------------------------------------------------------------- voice: "trust enta?"

TRUST_RE = re.compile(r"\b(?:trust|bharosa|bharosaa|bhrosa|nammakam|nammakama|nambike)\b")
LANG_WORDS = {
    "te-en": {"enta", "entha", "enti", "ela", "unda", "undi", "vadi", "vaadi", "atanidi"},
    "hi-en": {"kitna", "kitni", "kya", "hai", "kaisa", "kaisi", "uska", "uski"},
    "kn-en": {"eshtu", "estu", "yeshtu", "hege", "avana", "avra", "ide"},
    "en": {"what", "whats", "what's", "how", "his", "her", "their", "is", "the", "score"},
}
MAX_WORDS = 8


def is_question(text: str) -> bool:
    """'trust enta?', 'trust kitna hai?', "what's his trust?" (short, says trust)."""
    low = (text or "").lower()
    return bool(TRUST_RE.search(low)) and len(re.findall(r"[a-z']+", low)) <= MAX_WORDS


def language_of(text: str) -> str:
    words = set(re.findall(r"[a-z']+", (text or "").lower()))
    for lang in ("te-en", "hi-en", "kn-en", "en"):
        if words & LANG_WORDS[lang]:
            return lang
    return deals.language_of(text or "")


NO_INTRO = {"en": "No open intro right now. Open one from Network first.",
            "te": "Ippudu open intro ledu. Mundu Network lo okati open cheyandi.",
            "hi": "Abhi koi open intro nahi hai. Pehle Network se ek kholiye.",
            "kn": "Eega open intro illa. Modalu Network nalli ondu open maadi."}


def open_intro_partner(conn: sqlite3.Connection, broker_id: str) -> tuple[str, str] | None:
    """(intro id, the OTHER broker) of my newest intro still being decided, else None."""
    row = conn.execute("SELECT id, client_broker_id, listing_broker_id FROM intros WHERE "
                       "(client_broker_id = ? OR listing_broker_id = ?) AND status IN ('requested', 'countered') "
                       "ORDER BY created_at DESC, id DESC LIMIT 1", (broker_id, broker_id)).fetchone()
    if row is None:
        return None
    return row[0], row[2] if row[1] == broker_id else row[1]


def answer(text: str, broker_id: str, conn: sqlite3.Connection, today: datetime) -> dict | None:
    """The spoken Trust card of the other broker on my open intro (None if not a trust question)."""
    if not is_question(text):
        return None
    found = open_intro_partner(conn, broker_id)
    language = language_of(text)
    if found is None:
        return {"action": "trust_card", "trust": None, "say": dict(NO_INTRO), "language": language}
    intro_id, other = found
    card = public(card_in(conn, other, today))
    return {"action": "trust_card", "trust": card, "intro_id": intro_id, "say": card["say"],
            "language": language}
