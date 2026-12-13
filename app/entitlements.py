"""Who may do what on which plan (F09B): plan_of, check, record.

Limits come from app/plans.py. Usage is counted per broker, kind and month in table
`usage`; active listings are counted live. A plan whose period (or trial) ended falls back
to free when it is read: no background job, and nothing is ever deleted (over-limit items
stay; only NEW ones are blocked). A request without a session acts as demo B01 = Pro.
"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timedelta, timezone

from app import plans, store

IST = timezone(timedelta(hours=5, minutes=30))
STAMP = "%Y-%m-%dT%H:%M:%S"
VOICE_SOURCES = {"voice", "speech", "notes", "talk", "whatsapp"}
SAY = {
    "voice_note": {
        "en": "This month's free voice notes are used up ({used}/{limit}). Pro has unlimited.",
        "te": "Ee nela free voice notes ayipoyayi ({used}/{limit}). Pro tho unlimited.",
        "hi": "Is mahine ke free voice notes khatam ho gaye ({used}/{limit}). Pro mein unlimited.",
        "kn": "Ee tingala free voice notes mugidive ({used}/{limit}). Pro alli unlimited.",
    },
    "active_listing": {
        "en": "The free plan holds {limit} active listings ({used}/{limit}). Close one, or go Pro for unlimited.",
        "te": "Free lo {limit} active listings varake ({used}/{limit}). Okati close cheyandi, leda Pro tho unlimited.",
        "hi": "Free plan mein {limit} active listings tak ({used}/{limit}). Ek close kijiye, ya Pro mein unlimited.",
        "kn": "Free plan alli {limit} active listings varege ({used}/{limit}). Ondu close maadi, athava Pro alli unlimited.",
    },
    "network_request": {
        "en": "This month's free intro request is used ({used}/{limit}). Pro has unlimited intros.",
        "te": "Ee nela free intro request ayipoyindi ({used}/{limit}). Pro tho unlimited intros.",
        "hi": "Is mahine ki free intro request ho gayi ({used}/{limit}). Pro mein unlimited intros.",
        "kn": "Ee tingala free intro request mugidide ({used}/{limit}). Pro alli unlimited intros.",
    },
    "team": {
        "en": "Teams come with the Team plan (up to 5 brokers).",
        "te": "Team kosam Team plan kavali (5 mandi brokers varaku).",
        "hi": "Team ke liye Team plan chahiye (5 brokers tak).",
        "kn": "Team ge Team plan beku (5 brokers varege).",
    },
}


class PlanLimit(Exception):
    """A plan limit was hit: the route answers HTTP 402 with payload()."""

    def __init__(self, kind: str, used: int, limit: int, upgrade_to: str = "pro") -> None:
        super().__init__(f"plan limit: {kind}")
        self.kind, self.used, self.limit, self.upgrade_to = kind, used, limit, upgrade_to

    def payload(self) -> dict:
        """The 402 body: error, kind, used, limit, upgrade_to and what to say (en/te/hi)."""
        texts = SAY.get(self.kind, SAY["voice_note"])
        say = {lang: text.format(used=self.used, limit=self.limit) for lang, text in texts.items()}
        return {"error": "plan limit", "kind": self.kind, "used": self.used, "limit": self.limit,
                "upgrade_to": self.upgrade_to, "say": say}


def now() -> datetime:
    """Current time in India, naive, to the second (tests monkeypatch this)."""
    return datetime.now(IST).replace(tzinfo=None, microsecond=0)


def stamp(moment: datetime) -> str:
    return moment.strftime(STAMP)


def _parse(value: str | None) -> datetime | None:
    try:
        return datetime.strptime(value, STAMP) if value else None
    except (TypeError, ValueError):
        return None


def month_key(moment: datetime | None = None) -> str:
    """'2026-12'."""
    return (moment or now()).strftime("%Y-%m")


# ---------------------------------------------------------------- the plan of a broker


def _row(conn: sqlite3.Connection, broker_id: str) -> sqlite3.Row | None:
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row  # this cursor only: the caller's rows stay as they are
    return cur.execute("SELECT id, plan, plan_period, plan_until, trial_ends_at, coupon, "
                        "team_id, plan_cancelled_at FROM brokers WHERE id = ?",
                        (broker_id,)).fetchone()


def _own(row: sqlite3.Row | None, moment: datetime) -> tuple[str, bool]:
    """(plan key the broker paid for / is trialling, expired?)."""
    if row is None or (row["plan"] or plans.FREE) == plans.FREE:
        return plans.FREE, False
    until = _parse(row["plan_until"]) or _parse(row["trial_ends_at"])
    if until is None or until <= moment:
        return plans.FREE, True
    return row["plan"], False


def _view(key: str, row: sqlite3.Row | None, moment: datetime, member_of: str | None = None,
          demo: bool = False) -> dict:
    p = plans.plan(key)
    paid = key != plans.FREE and row is not None and member_of is None
    trial = paid and row["plan_period"] == "trial"
    ends = _parse(row["trial_ends_at"]) if trial else None
    days_left = max(0, math.ceil((ends - moment).total_seconds() / 86400)) if ends else None
    label = p["label"] + (" trial" if trial else "") + (" (demo)" if demo else "")
    return {
        "plan": key, "label": label, "period": row["plan_period"] if paid else None,
        "until": row["plan_until"] if paid else None, "trial": trial,
        "trial_days_left": days_left, "limits": dict(p["limits"]), "fee_pct": p["fee_pct"],
        "coupon": row["coupon"] if row is not None else None,
        "cancelled": bool(paid and row["plan_cancelled_at"]),
        "team_id": row["team_id"] if row is not None else None, "member_of": member_of,
        "whatsapp_bot": p["whatsapp_bot"], "export": p["export"], "team": p["team"],
    }


def plan_in(conn: sqlite3.Connection, broker_id: str, moment: datetime | None = None) -> dict:
    """plan_of() on an open connection (reads only; an expired plan reads as free)."""
    moment = moment or now()
    row = _row(conn, broker_id)
    key, _ = _own(row, moment)
    if key != "team" and row is not None and row["team_id"]:
        team = conn.execute("SELECT owner_broker_id FROM teams WHERE id = ?",
                            (row["team_id"],)).fetchone()
        if team and team[0] != broker_id and _own(_row(conn, team[0]), moment)[0] == "team":
            return _view("team", row, moment, member_of=row["team_id"])
    return _view(key, row, moment)


def _expire(broker_id: str) -> None:
    """The paid period or trial ended: back to free (the coupon stays: it is for life)."""
    with store.connect() as conn:
        conn.execute("UPDATE brokers SET plan = 'free', plan_period = NULL, plan_until = NULL, "
                     "trial_ends_at = NULL, plan_cancelled_at = NULL WHERE id = ?", (broker_id,))


def plan_of(broker_id: str, via_default: bool = False) -> dict:
    """{plan, label, period, until, trial_days_left, limits, fee_pct, ...}.

    via_default (no session: "/", CI, judges) = demo B01 = always Pro.
    """
    moment = now()
    with store.connect(write=False) as conn:
        row = _row(conn, broker_id)
        expired = _own(row, moment)[1]
        view = plan_in(conn, broker_id, moment)
    if expired:
        _expire(broker_id)
    if via_default and view["plan"] == plans.FREE:
        view = _view("pro", None, moment, demo=True)
    return view


def plan_for(broker: dict) -> dict:
    """plan_of for a broker dict from auth.current_broker."""
    return plan_of(broker["id"], bool(broker.get("via_default")))


# ---------------------------------------------------------------- usage


def used_in(conn: sqlite3.Connection, broker_id: str, kind: str,
            moment: datetime | None = None) -> int:
    """This month's count of `kind` (active listings: counted live)."""
    if kind == "active_listing":
        return conn.execute("SELECT COUNT(*) FROM listings WHERE broker_id = ? AND "
                            "status = 'active'", (broker_id,)).fetchone()[0]
    row = conn.execute("SELECT count FROM usage WHERE broker_id = ? AND kind = ? AND month = ?",
                       (broker_id, kind, month_key(moment))).fetchone()
    return row[0] if row else 0


def usage(broker_id: str, via_default: bool = False) -> dict:
    """{kind: {used, limit}} for this month (limit None = unlimited)."""
    limits = plan_of(broker_id, via_default)["limits"]
    with store.connect(write=False) as conn:
        return {kind: {"used": used_in(conn, broker_id, kind), "limit": limits.get(kind)}
                for kind in plans.KINDS}


def check(broker_id: str, kind: str, via_default: bool = False) -> None:
    """Raise PlanLimit if one more `kind` would break the broker's plan."""
    limit = plan_of(broker_id, via_default)["limits"].get(kind)
    if limit is None:
        return
    with store.connect(write=False) as conn:
        used = used_in(conn, broker_id, kind)
    if used >= limit:
        raise PlanLimit(kind, used, limit)


def record(broker_id: str, kind: str, n: int = 1) -> None:
    """Count `n` more of `kind` this month (voice_note, network_request)."""
    if n <= 0 or kind == "active_listing":
        return
    with store.connect() as conn:
        conn.execute("INSERT INTO usage (broker_id, kind, month, count) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT (broker_id, kind, month) DO UPDATE SET count = count + ?",
                     (broker_id, kind, month_key(), n, n))


def guard(broker: dict, kind: str) -> None:
    """check() for a broker dict from auth.current_broker."""
    check(broker["id"], kind, bool(broker.get("via_default")))


def is_voice(source: str | None) -> bool:
    """Audio or browser speech (typed text and samples never count)."""
    return (source or "").strip().lower() in VOICE_SOURCES


# ---------------------------------------------------------------- changing plans


def trial_values(moment: datetime | None = None) -> dict:
    """Columns for a new signup: a 14-day Pro trial."""
    ends = stamp((moment or now()) + timedelta(days=plans.TRIAL_DAYS))
    return {"plan": plans.TRIAL_PLAN, "plan_period": "trial", "plan_until": ends,
            "trial_ends_at": ends}


def apply_demo_plan(conn: sqlite3.Connection, broker_id: str,
                    moment: datetime | None = None) -> None:
    """B01 = Pro with FOUNDING299 for 30 days; B02 = free (on seed and on demo reset)."""
    seed = plans.DEMO_PLANS.get(broker_id)
    if not seed:
        return
    owned = [row[0] for row in conn.execute("SELECT id FROM teams WHERE owner_broker_id = ?",
                                            (broker_id,))]
    for team_id in owned:  # a demo team made during the demo goes away on reset
        conn.execute("UPDATE brokers SET team_id = NULL WHERE team_id = ?", (team_id,))
        conn.execute("DELETE FROM team_invites WHERE team_id = ?", (team_id,))
        conn.execute("DELETE FROM teams WHERE id = ?", (team_id,))
    paid = seed["plan"] != plans.FREE
    until = stamp((moment or now()) + timedelta(days=seed.get("days", 0))) if paid else None
    conn.execute("UPDATE brokers SET plan = ?, plan_period = ?, plan_until = ?, "
                 "trial_ends_at = NULL, coupon = ?, plan_cancelled_at = NULL, team_id = NULL "
                 "WHERE id = ?",
                 (seed["plan"], seed.get("period") if paid else None, until,
                  seed.get("coupon"), broker_id))


def activate(conn: sqlite3.Connection, broker_id: str, key: str, period: str,
             coupon: str | None, moment: datetime | None = None) -> str:
    """A paid checkout: the plan runs for its period (added on to a running same plan)."""
    moment = moment or now()
    row = _row(conn, broker_id)
    start = moment
    if row is not None and row["plan"] == key and row["plan_period"] in plans.PERIODS:
        start = max(moment, _parse(row["plan_until"]) or moment)
    until = stamp(start + timedelta(days=plans.PERIOD_DAYS[period]))
    keep = coupon or (row["coupon"] if row is not None else None)
    conn.execute("UPDATE brokers SET plan = ?, plan_period = ?, plan_until = ?, "
                 "trial_ends_at = NULL, coupon = ?, plan_cancelled_at = NULL WHERE id = ?",
                 (key, period, until, keep, broker_id))
    return until


def cancel(broker_id: str) -> dict:
    """Stop renewing: the plan stays until plan_until, then free."""
    with store.connect() as conn:
        conn.execute("UPDATE brokers SET plan_cancelled_at = ? WHERE id = ? AND plan != 'free'",
                     (stamp(now()), broker_id))
    return plan_of(broker_id)
