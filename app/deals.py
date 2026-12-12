"""Deals + money (F08): every client <-> listing deal and the commission it should bring.

Table `deals` lives in the same SQLite file. Commission estimate: rent -> one month's
rent (one side), sale -> 1% of the price, times split_pct / 100. Times are Indian
local time as "YYYY-MM-DDTHH:MM" strings. Demo broker B01 gets 3 sample deals in a
brand-new database and after every demo reset (store.init_db / store.reset_broker).
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Iterator

from app import commands, pipeline, store
from app.util import ids
from app.util.names import plain
from app.match import amount
from app.parse import normalise, tokenize
from app.share import first_name, inr
from app.util.errors import CheetiError

IST = timezone(timedelta(hours=5, minutes=30))
STAGES = ("new", "sent", "visit", "negotiating", "closed", "lost")
OPEN_STAGES = ("new", "sent", "visit", "negotiating")
SALE_RATE = 0.01
REPLY_AFTER = timedelta(hours=24)
NOTE_MAX = 120
MAX_AMOUNT = 100_000_000
class DealError(CheetiError, ValueError):
    """Bad deal input; `status` is the HTTP status, the message is safe to show.

    `extra` goes into the JSON error body (F09C: what to do first, e.g. sign the agreement)."""


def now() -> datetime:
    """Indian local time, no tzinfo, to the minute (tests monkeypatch this)."""
    return datetime.now(IST).replace(tzinfo=None, second=0, microsecond=0)


def stamp(moment: datetime) -> str:
    """datetime -> '2026-12-10T17:00'."""
    return moment.strftime("%Y-%m-%dT%H:%M")


def parse_time(value: str | None) -> datetime | None:
    """'2026-12-10T17:00' or '2026-12-10' -> datetime (date only = midnight), else None."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).strip()[:16])
    except ValueError:
        return None


# ---------------------------------------------------------------- storage


@contextmanager
def connect(write: bool = True) -> Iterator[sqlite3.Connection]:
    """store.connect() with rows as sqlite3.Row (table `deals` comes from app/migrations.py)."""
    with store.connect(write) as conn:
        conn.row_factory = sqlite3.Row
        yield conn


def _next_id(conn: sqlite3.Connection) -> str:
    return ids.next_id(conn, "deals", "D")


def estimate(listing: dict, split_pct: int = 100) -> int | None:
    """Commission estimate: one month's rent, or 1% of the sale price, times the split."""
    price = amount(listing)
    if not price:
        return None
    base = price * SALE_RATE if listing.get("deal") == "sale" else price
    return int(round(base * split_pct / 100))


def _insert(conn: sqlite3.Connection, broker_id: str, listing_id: str, client_id: str | None,
            stage: str, expected: int | None, at: datetime, **extra) -> str:
    """Insert one deal (history starts at 'new'); returns its id."""
    history = [{"at": stamp(at), "from": None, "to": "new"}]
    if stage != "new":
        history.append({"at": stamp(at), "from": "new", "to": stage})
    return ids.insert_new(conn, lambda: _next_id(conn), lambda deal_id: conn.execute(
        "INSERT INTO deals (id, broker_id, listing_id, client_id, stage, commission_expected, "
        "commission_earned, split_pct, partner_broker_id, next_action_at, next_action_note, "
        "history, created_at, updated_at, intro_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (deal_id, broker_id, listing_id, client_id, stage, expected,
         extra.get("earned"), extra.get("split_pct", 100), extra.get("partner_broker_id"),
         extra.get("next_action_at"), extra.get("next_action_note"), json.dumps(history),
         stamp(at), stamp(at), extra.get("intro_id"))))


def _owns(conn: sqlite3.Connection, table: str, row_id: str, broker_id: str) -> bool:
    return bool(conn.execute(f"SELECT 1 FROM {table} WHERE id = ? AND broker_id = ?",
                             (row_id, broker_id)).fetchone())


def seed_demo(conn: sqlite3.Connection) -> None:
    """B01 with no deals -> Priya (visit today 5 PM), Rahul (sent 2 days ago), Sneha (closed).

    Uses the caller's connection (inside its transaction)."""
    broker = store.DEFAULT_BROKER
    if conn.execute("SELECT 1 FROM deals WHERE broker_id = ?", (broker,)).fetchone():
        return
    moment = now()
    today = moment.date()
    month_start = datetime(today.year, today.month, 1)
    closed_at = max(moment - timedelta(days=3), month_start)
    plans = [
        ("L01", "C01", "visit", 27000, moment - timedelta(days=1),
         {"next_action_at": stamp(datetime(today.year, today.month, today.day, 17)),
          "next_action_note": "Site visit"}),
        ("L04", "C02", "sent", 29000, moment - timedelta(days=2), {}),
        ("L06", "C05", "closed", 48000, closed_at, {"earned": 48000}),
    ]
    for listing_id, client_id, stage, expected, at, extra in plans:
        if _owns(conn, "listings", listing_id, broker) and _owns(conn, "clients", client_id, broker):
            _insert(conn, broker, listing_id, client_id, stage, expected, at, **extra)


# ---------------------------------------------------------------- views


def _row_dict(row: sqlite3.Row) -> dict:
    deal = dict(row)
    deal["history"] = json.loads(deal["history"] or "[]")
    return deal


def stage_at(deal: dict, stage: str) -> datetime | None:
    """When the deal last moved to `stage` (None if never)."""
    for item in reversed(deal["history"]):
        if item.get("to") == stage:
            return parse_time(item.get("at"))
    return None


def _client_name(client: dict | None) -> str | None:
    return client.get("name") if client else None


def public(deal: dict) -> dict:
    """The deal as the API shows it: client name + listing title, never a phone number."""
    listing = (store.get_listing(deal["listing_id"], deal["broker_id"]) or (None, None))[0]
    client = store.get_client(deal["client_id"], deal["broker_id"]) if deal["client_id"] else None
    out = {key: deal[key] for key in (
        "id", "listing_id", "client_id", "stage", "commission_expected", "commission_earned",
        "split_pct", "partner_broker_id", "next_action_at", "next_action_note", "history",
        "created_at", "updated_at")}
    out["estimate"] = estimate(listing, deal["split_pct"]) if listing else None
    out["listing"] = ({"id": listing["id"], "title": commands.title(listing),
                       "deal": listing.get("deal"), "status": listing.get("status")}
                      if listing else {"id": deal["listing_id"], "title": "Listing removed"})
    out["client"] = {"id": deal["client_id"], "name": _client_name(client) or "No client"}
    if deal.get("intro_id"):
        from app import network  # late import: network imports deals

        network.decorate_deal(deal, out)
    return out


def _load(conn: sqlite3.Connection, deal_id: str, broker_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM deals WHERE id = ? AND broker_id = ?",
                       (deal_id.strip().upper(), broker_id)).fetchone()
    return _row_dict(row) if row else None


def list_deals(broker_id: str, stage: str | None = None, listing_id: str | None = None,
               client_id: str | None = None) -> list[dict]:
    """The broker's deals (newest change first), optionally filtered."""
    if stage and stage not in STAGES:
        raise DealError("Stage must be one of: " + ", ".join(STAGES))
    sql, args = "SELECT * FROM deals WHERE broker_id = ?", [broker_id]
    for column, value in (("stage", stage), ("listing_id", listing_id), ("client_id", client_id)):
        if value:
            sql += f" AND {column} = ?"
            args.append(value.strip().upper() if column != "stage" else value)
    with connect(write=False) as conn:
        rows = [_row_dict(r) for r in conn.execute(sql + " ORDER BY updated_at DESC, id DESC", args)]
    return [public(deal) for deal in rows]


def get_deal(deal_id: str, broker_id: str) -> dict | None:
    """One of the broker's deals (public view), or None."""
    with connect(write=False) as conn:
        deal = _load(conn, deal_id, broker_id)
    return public(deal) if deal else None


# ---------------------------------------------------------------- checking input


def clean_amount(value) -> int | None:
    """None/'' -> None; 28000, '28,000', '28k', '28 thousand' -> 28000."""
    if value in (None, ""):
        return None
    try:
        number = pipeline._to_int(value)
    except ValueError as exc:
        raise DealError(f"Commission: {exc}") from None
    if number > MAX_AMOUNT:
        raise DealError("Commission looks too big")
    return number


def clean_time(value) -> str | None:
    """None/'' -> None (clears it); a date or date-time -> '2026-12-10T17:00' / '2026-12-10'."""
    if value in (None, ""):
        return None
    text = str(value).strip()
    moment = parse_time(text)
    if moment is None:
        raise DealError("Next action time must look like 2026-12-10T17:00")
    return text[:10] if len(text) == 10 else stamp(moment)


def clean_split(value) -> int:
    try:
        split = int(value)
    except (TypeError, ValueError, OverflowError):
        raise DealError("Split must be a percentage like 50") from None
    if not 1 <= split <= 100:
        raise DealError("Split must be between 1 and 100")
    return split


def clean_note(value) -> str | None:
    note = " ".join(str(value or "").split())[:NOTE_MAX]
    return note or None


# ---------------------------------------------------------------- actions


def _check_pair(listing_id: str, client_id: str | None, broker_id: str) -> tuple[dict, str | None]:
    listing_id = str(listing_id or "").strip().upper()
    got = store.get_listing(listing_id, broker_id)
    if not got:
        raise DealError("Listing not found", 404)
    if client_id:
        client_id = str(client_id).strip().upper()
        if not store.get_client(client_id, broker_id):
            raise DealError("Client not found", 404)
    return got[0], client_id or None


def create(body: dict, broker_id: str) -> dict:
    """POST /api/deals body -> the new deal (public view; the existing one for a known pair)."""
    return create_once(body, broker_id)[0]


def create_once(body: dict, broker_id: str) -> tuple[dict, bool]:
    """(deal, created?): one deal per (broker, listing, client); a second ask returns the first."""
    listing, client_id = _check_pair(body.get("listing_id"), body.get("client_id"), broker_id)
    stage = body.get("stage") or "new"
    if stage not in STAGES:
        raise DealError("Stage must be one of: " + ", ".join(STAGES))
    split = clean_split(body.get("split_pct", 100))
    expected = clean_amount(body.get("commission_expected"))
    if expected is None:
        expected = estimate(listing, split)
    extra = {"split_pct": split, "next_action_at": clean_time(body.get("next_action_at")),
             "next_action_note": clean_note(body.get("next_action_note")),
             "earned": clean_amount(body.get("commission_earned"))}
    if stage == "closed" and extra["earned"] is None:
        extra["earned"] = expected
    with connect() as conn:
        row = client_id and conn.execute(
            "SELECT id FROM deals WHERE broker_id = ? AND listing_id = ? AND client_id = ?",
            (broker_id, listing["id"], client_id)).fetchone()
        if row:
            return get_deal(row["id"], broker_id), False
        deal_id = _insert(conn, broker_id, listing["id"], client_id, stage, expected, now(), **extra)
    return get_deal(deal_id, broker_id), True


def from_match(listing_id: str, client_id: str, broker_id: str) -> tuple[dict, bool]:
    """'Send on WhatsApp' on a match -> (deal at stage 'sent' or later, created?). Idempotent."""
    if not client_id:
        raise DealError("client_id is needed")
    listing, client_id = _check_pair(listing_id, client_id, broker_id)
    with connect() as conn:
        row = conn.execute("SELECT id, stage FROM deals WHERE broker_id = ? AND listing_id = ? "
                           "AND client_id = ? ORDER BY id DESC", (broker_id, listing["id"],
                                                                  client_id)).fetchone()
        deal_id = row["id"] if row else _insert(conn, broker_id, listing["id"], client_id,
                                                "sent", estimate(listing), now())
    if row is None:
        return get_deal(deal_id, broker_id), True
    if row["stage"] == "new":
        return update(row["id"], {"stage": "sent"}, broker_id), False
    return get_deal(row["id"], broker_id), False


def update(deal_id: str, body: dict, broker_id: str) -> dict:
    """PATCH: change only what is given; a stage change is added to the history.

    Moving to closed sets earned (default = expected); closed/lost clears the next action.
    """
    with connect() as conn:
        deal = _load(conn, deal_id, broker_id)
        if deal is None:
            raise DealError("Deal not found", 404)
        changes: dict = {}
        if "commission_expected" in body:
            changes["commission_expected"] = clean_amount(body["commission_expected"])
        if "commission_earned" in body:
            changes["commission_earned"] = clean_amount(body["commission_earned"])
        if "split_pct" in body:
            changes["split_pct"] = clean_split(body["split_pct"])
        if "next_action_at" in body:
            changes["next_action_at"] = clean_time(body["next_action_at"])
        if "next_action_note" in body:
            changes["next_action_note"] = clean_note(body["next_action_note"])
        stage = body.get("stage")
        closing = False
        if stage is not None:
            if stage not in STAGES:
                raise DealError("Stage must be one of: " + ", ".join(STAGES))
            if stage == "closed" and deal["stage"] != "closed" and deal.get("intro_id"):
                from app import trust  # late import: trust imports deals

                trust.require_signed(conn, deal)  # 409 "Sign the agreement first"
                closing = True
            if stage != deal["stage"]:
                changes["stage"] = stage
                deal["history"].append({"at": stamp(now()), "from": deal["stage"], "to": stage})
                changes["history"] = json.dumps(deal["history"])
                if stage in ("closed", "lost"):
                    changes.setdefault("next_action_at", None)
                    changes.setdefault("next_action_note", None)
            if stage == "closed" and changes.get("commission_earned", deal["commission_earned"]) is None:
                changes["commission_earned"] = changes.get("commission_expected",
                                                           deal["commission_expected"])
        changes["updated_at"] = stamp(now())
        for column, value in changes.items():  # column names come from the fixed keys above
            conn.execute(f"UPDATE deals SET {column} = ? WHERE id = ? AND broker_id = ?",
                         (value, deal["id"], broker_id))
    if closing:  # Deal Lock (F09C): a signed co-deal closed -> one settlement, partner told
        from app import trust

        try:
            trust.on_deal_closed(deal["id"], broker_id, body)
        except trust.TrustError as exc:
            raise DealError(exc.message, exc.status) from None
    return get_deal(deal["id"], broker_id)


def _raw(broker_id: str) -> list[dict]:
    with connect(write=False) as conn:
        return [_row_dict(r) for r in conn.execute("SELECT * FROM deals WHERE broker_id = ?",
                                                   (broker_id,))]


def money_summary(broker_id: str, moment: datetime | None = None) -> dict:
    """{pipeline_expected, earned_this_month, by_stage, needs_reply, today, open}."""
    moment = moment or now()
    deals = _raw(broker_id)
    open_deals = [d for d in deals if d["stage"] in OPEN_STAGES]
    earned = 0
    for deal in deals:
        closed = stage_at(deal, "closed") if deal["stage"] == "closed" else None
        if closed and (closed.year, closed.month) == (moment.year, moment.month):
            earned += deal["commission_earned"] or 0
    needs = [d for d in open_deals if d["stage"] == "sent" and not d["next_action_at"]
             and (stage_at(d, "sent") or moment) <= moment - REPLY_AFTER]
    today = sorted((d for d in open_deals if (d["next_action_at"] or "")[:10] == moment.date().isoformat()),
                   key=lambda d: d["next_action_at"])
    by_stage = {stage: sum(1 for d in deals if d["stage"] == stage) for stage in STAGES}
    return {
        "pipeline_expected": sum(d["commission_expected"] or 0 for d in open_deals),
        "earned_this_month": earned,
        "by_stage": by_stage,
        "open": len(open_deals),
        "needs_reply": [public(d) for d in sorted(needs, key=lambda d: d["updated_at"])],
        "today": [public(d) for d in today],
    }


def visits_on(broker_id: str, day: date) -> int:
    """Open deals at stage 'visit' with the next action on this day."""
    return sum(1 for d in _raw(broker_id) if d["stage"] == "visit"
               and (d["next_action_at"] or "")[:10] == day.isoformat())


# ---------------------------------------------------------------- voice (POST /api/command)

CLOSE_RE = re.compile(
    r"\bdeal\b.{0,24}?\b(?:closed?|done|final(?:i[sz]ed)?|fixed|confirmed|a[iy]i?poyindh?i|"
    r"ayyindi|kudirindi|ho\s+gay[ai]|ho\s+gai|pakka)\b|\bclosed\s+(?:the\s+)?deal\b")
LOST_RE = re.compile(
    r"\bnot\s+interested\b|\bva+dd+h?u\b|\bvadhu\b|\bnahi?n?\s+chahiye\b|\bnahi?n?\s+chaahiye\b|"
    r"\binterest\s+ledu\b|\bdeal\s+(?:is\s+)?(?:cancel+ed|cancel|lost|off)\b|\bbacked\s+out\b|"
    r"\b(?:does\s*n[o']?t|do\s*n[o']?t|did\s*n[o']?t)\s+want\b|\bsaid\s+no\b")
VISIT_RE = re.compile(r"\bvisit\b|\bviewing\b|\bdekhne\b|\bchud(?:a|ataniki|adaniki)\b")
COMMISSION_RE = re.compile(r"\b(?:commission|brokerage|fees?)\b")
CLIENT_ID_RE = re.compile(r"\bc0*(\d{1,4})\b", re.IGNORECASE)
DEAL_ID_RE = re.compile(r"\bd0*(\d{1,4})\b", re.IGNORECASE)
LISTING_ID_RE = re.compile(r"\bl0*(\d{1,4})\b", re.IGNORECASE)
TE_WORDS = {"repu", "reppu", "ivvala", "ivala", "ellundi", "ayipoyindi", "aipoyindi",
            "ayipoyindhi", "aipoyindhi", "ayyindi", "kudirindi", "vaddu", "vadhu", "vaddhu",
            "annadu", "annaru", "annadi", "ledu", "ku", "gantalaki", "podduna", "saayantram",
            "sayantram", "madhyanam", "chudataniki", "chudadaniki", "anna"}
HI_WORDS = {"kal", "aaj", "parso", "baje", "ka", "ko", "ho", "gayi", "gaya", "gai", "nahi",
            "nahin", "chahiye", "chaahiye", "sham", "shaam", "subah", "dopahar", "hai", "mil",
            "mila", "dekhne", "bhaiya", "raat",
            "kiraye", "kiraya", "diya", "bik", "khali", "wapas", "vapas", "phir", "wala"}  # F15
DAY_WORDS = {"today": 0, "tonight": 0, "aaj": 0, "ivvala": 0, "ivala": 0, "tomorrow": 1,
             "kal": 1, "repu": 1, "reppu": 1, "parso": 2, "ellundi": 2}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
PM_WORDS = {"pm", "evening", "afternoon", "sham", "shaam", "dopahar", "saayantram",
            "sayantram", "madhyanam", "raat", "night", "tonight"}
AM_WORDS = {"am", "morning", "subah", "podduna"}
HOUR_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
              "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "ek": 1, "do": 2,
              "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "chhe": 6, "saat": 7, "aath": 8,
              "nau": 9, "das": 10, "gyarah": 11, "barah": 12}
TIME_RE = re.compile(
    r"\b(\d{1,2}|" + "|".join(HOUR_WORDS) + r")(?:[:.](\d{2}))?\s*"
    r"(a\.?m\.?|p\.?m\.?|baje|ki|ku|gantalaki|o'?\s?clock)?(?![\w,])", re.IGNORECASE)
LATE_HOUR = 8  # a bare 1-7 means afternoon/evening (visits are in daytime)


def language_of(text: str) -> str:
    """'te-en' / 'hi-en' / 'en' from deal words ('ki' counts for neither), else the parser's."""
    words = set(re.findall(r"[a-z]+", text.lower()))
    te, hi = len(words & TE_WORDS), len(words & HI_WORDS)
    if te > hi:
        return "te-en"
    if hi > te:
        return "hi-en"
    return pipeline.detect_language(text)


def deal_intent(text: str) -> str | None:
    """'closed' / 'lost' / 'visit' for a deal update, else None."""
    low = text.lower()
    if CLOSE_RE.search(low):
        return "closed"
    if LOST_RE.search(low):
        return "lost"
    if VISIT_RE.search(low):
        return "visit"
    return None


def _first(name: str | None) -> str:
    return (first_name(plain(name)) or "").lower()


def _said_id(pattern: re.Pattern, prefix: str, text: str, width: int) -> str | None:
    found = pattern.search(text)
    return f"{prefix}{int(found.group(1)):0{width}d}" if found else None


def find_clients(text: str, broker_id: str) -> list[dict]:
    """Clients meant: one said by id (C01), else those whose first name is said first."""
    clients = store.list_clients(broker_id)
    found = CLIENT_ID_RE.search(text)
    if found:
        number = int(found.group(1))
        return [c for c in clients if c["id"][1:].isdigit() and int(c["id"][1:]) == number]
    words = re.findall(r"[a-z]+", text.lower())
    for word in words:
        fits = [c for c in clients if _first(c.get("name")) == word]
        if fits:
            return fits
    return []


def _when(text: str, moment: datetime) -> tuple[str | None, str]:
    """('2026-12-11T11:00', 'tomorrow 11 AM') from 'repu 11 ki' / 'kal 11 baje' / 'tomorrow 11 am'."""
    low = text.lower()
    words = re.findall(r"[a-z]+", low)
    offset = None
    if "day after tomorrow" in low:
        offset = 2
    for word in words:
        if offset is None and word in DAY_WORDS:
            offset = DAY_WORDS[word]
        elif offset is None and word in WEEKDAYS:
            offset = (WEEKDAYS.index(word) - moment.weekday()) % 7 or 7
    hour, minute = None, 0
    for found in TIME_RE.finditer(low):
        head = found.group(1)
        value = int(head) if head.isdigit() else HOUR_WORDS[head]
        if not found.group(3) and not head.isdigit():
            continue  # a bare 'do' / 'ten' is not a time
        if 1 <= value <= 12 or (head.isdigit() and value <= 23):
            hour, minute = value, int(found.group(2) or 0)
            mark = (found.group(3) or "").replace(".", "")
            if value <= 12:
                if mark == "pm" or (mark != "am" and set(words) & PM_WORDS):
                    hour = value % 12 + 12
                elif mark == "am" or set(words) & AM_WORDS:
                    hour = value % 12
                elif value < LATE_HOUR or value == 12:
                    hour = value % 12 + 12
            break
    if offset is None and hour is not None:
        offset = 0 if (hour, minute) > (moment.hour, moment.minute) else 1
    if offset is None:
        return None, ""
    day = moment.date() + timedelta(days=offset)
    day_word = {0: "today", 1: "tomorrow"}.get(offset, day.strftime("%a %d %b"))
    if hour is None:
        return day.isoformat(), day_word
    clock = datetime(day.year, day.month, day.day, hour, minute)
    shown = clock.strftime("%I:%M %p").lstrip("0").replace(":00", "")
    return stamp(clock), f"{day_word} {shown}"


def _commission(text: str) -> int | None:
    """The amount said after 'commission' ('commission 28 thousand'), or any big amount."""
    low = text.lower()
    found = COMMISSION_RE.search(low)
    part = low[found.end():] if found else low
    values = [t.value for t in tokenize(normalise(part)) if t.is_num and t.value >= 1000]
    return int(values[0]) if values else None


def _reply(action: str, language: str, say: dict, deal: dict | None = None,
           options: list[dict] | None = None) -> dict:
    """Same shape as commands.run_command, plus kind/deal/language."""
    return {"kind": "deal", "action": action, "deal": deal, "listing": None,
            "options": options or [], "changes": [], "say": say, "language": language}


def _deal_title(deal: dict) -> str:
    return f"{deal['listing']['id']} {deal['listing']['title']}"


def _pick_deal(text: str, client: dict, broker_id: str, intent: str) -> list[dict]:
    """The client's deals this command is about (a listing id said narrows them)."""
    deals = list_deals(broker_id, client_id=client["id"])
    live = [d for d in deals if d["stage"] in OPEN_STAGES] or (
        [d for d in deals if d["stage"] == "closed"] if intent == "closed" else [])
    listing_id = _said_id(LISTING_ID_RE, "L", text, 2)
    if listing_id:
        return [d for d in live if d["listing_id"][1:].isdigit()
                and int(d["listing_id"][1:]) == int(listing_id[1:])]
    return live


def voice(text: str, broker_id: str) -> dict | None:
    """A deal update said by voice ('Priya visit tomorrow 11 am'), or None if it isn't one."""
    intent = deal_intent(text)
    if not intent:
        return None
    deal_id = _said_id(DEAL_ID_RE, "D", text, 3)
    deal = get_deal(deal_id, broker_id) if deal_id else None
    if deal is None:
        clients = find_clients(text, broker_id)
        if not clients:
            return None
        language = language_of(text)
        if len(clients) > 1:
            return _ask_client(clients, language)
        found = _pick_deal(text, clients[0], broker_id, intent)
        if not found:
            found = _new_for(text, clients[0], broker_id, intent)
            if not found:
                return _no_deal(clients[0], language)
        if len(found) > 1:
            return _ask_deal(found, language)
        deal = found[0]
    language = language_of(text)
    if intent == "visit":
        return _visit(deal, text, broker_id, language)
    if intent == "closed":
        return _closed(deal, text, broker_id, language)
    return _lost(deal, broker_id, language)


def _new_for(text: str, client: dict, broker_id: str, intent: str) -> list[dict]:
    """No open deal, but a listing id was said ('Priya visit L01 tomorrow') -> new deal."""
    listing_id = _said_id(LISTING_ID_RE, "L", text, 2)
    if not listing_id or intent == "lost":
        return []
    for listing in store.list_listings(broker_id):
        if listing["id"][1:].isdigit() and int(listing["id"][1:]) == int(listing_id[1:]):
            return [create({"listing_id": listing["id"], "client_id": client["id"]}, broker_id)]
    return []


def _name(deal: dict) -> str:
    return re.sub(r"\s*\((?:sample|demo)\)", "", deal["client"]["name"]).split(" ")[0]


def _ask_client(clients: list[dict], language: str) -> dict:
    options = [{"id": c["id"], "title": c["name"]} for c in clients[:commands.MAX_OPTIONS]]
    names = " or ".join(f"{o['id']} ({o['title']})" for o in options)
    say = {"en": f"Which client? {names}?", "te": f"Ye client Anna? {names}?",
           "hi": f"Kaun sa client? {names}?"}
    return _reply("ask", language, say, options=options)


def _ask_deal(deals: list[dict], language: str) -> dict:
    options = [{"id": d["id"], "title": _deal_title(d)} for d in deals[:commands.MAX_OPTIONS]]
    names = " or ".join(f"{o['id']} ({o['title']})" for o in options)
    say = {"en": f"Which deal? {names}?", "te": f"Ye deal Anna? {names}?",
           "hi": f"Kaun si deal? {names}?"}
    return _reply("ask", language, say, options=options)


def _no_deal(client: dict, language: str) -> dict:
    name = _first(client.get("name")).capitalize()
    say = {"en": f"{name} has no open deal yet. Send {name} a flat on WhatsApp first, "
                 f"or say the listing: {name} visit L01 tomorrow 11 am.",
           "te": f"{name} ki inka deal ledu Anna. Mundu WhatsApp lo flat pampandi, "
                 f"leda listing cheppandi: {name} visit L01 repu 11 ki.",
           "hi": f"{name} ki abhi koi deal nahi hai. Pehle WhatsApp pe flat bhejiye, "
                 f"ya listing boliye: {name} visit L01 kal 11 baje."}
    return _reply("not_found", language, say)


def _visit(deal: dict, text: str, broker_id: str, language: str) -> dict:
    at, shown = _when(text, now())
    body: dict = {"stage": "visit", "next_action_note": "Site visit"}
    if at:
        body["next_action_at"] = at
    saved = update(deal["id"], body, broker_id)
    name, title = _name(saved), _deal_title(saved)
    bare = re.sub(r" [AP]M$", "", shown)
    when_te = bare.replace("tomorrow", "repu").replace("today", "ivvala")
    when_hi = bare.replace("tomorrow", "kal").replace("today", "aaj") + (" baje" if bare != shown else "")
    say = {"en": f"Done. {name}'s visit for {title} is set" + (f" for {shown}." if shown else "."),
           "te": f"Sare Anna, {name} visit {when_te} ki pettanu — {title}." if shown
           else f"Sare Anna, {name} visit ani mark chesanu — {title}.",
           "hi": f"Theek hai, {name} ki visit {when_hi} rakh di — {title}." if shown
           else f"Theek hai, {name} ki visit mark kar di — {title}."}
    return _reply("deal_visit", language, say, saved)


def _closed(deal: dict, text: str, broker_id: str, language: str) -> dict:
    said = _commission(text)
    body: dict = {"stage": "closed"}
    if said is not None:
        body["commission_earned"] = said
    try:
        saved = update(deal["id"], body, broker_id)
    except DealError as exc:
        if exc.status != 409 or not exc.extra.get("say"):
            raise
        return {**_reply("sign_first", language, exc.extra["say"], deal),
                "link": exc.extra.get("link")}
    name, earned = _name(saved), saved["commission_earned"]
    cash = f"₹{inr(earned)}" if earned else "₹0"
    say = {"en": f"Congratulations! {name}'s deal for {saved['listing_id']} is closed. "
                 f"{cash} commission earned.",
           "te": f"Congratulations Anna! {name} deal ayipoyindi — {cash} commission vachindi.",
           "hi": f"Badhai ho! {name} ki deal ho gayi — {cash} commission mila."}
    return _reply("deal_closed", language, say, saved)


def _lost(deal: dict, broker_id: str, language: str) -> dict:
    saved = update(deal["id"], {"stage": "lost"}, broker_id)
    name, listing_id = _name(saved), saved["listing_id"]
    say = {"en": f"Okay, marked {name}'s deal for {listing_id} as lost.",
           "te": f"Sare Anna, {name} deal ({listing_id}) lost ani mark chesanu.",
           "hi": f"Theek hai, {name} ki deal ({listing_id}) lost mark kar di."}
    return _reply("deal_lost", language, say, saved)
