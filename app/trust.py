"""Cheeti SafeSplit (F09C): a co-broking split both brokers can TRUST.

The 6 locks:
1. Signed agreement: an accepted intro gets a co-broking agreement (a frozen terms
   snapshot + SHA-256 hash); BOTH brokers sign it with their PIN.
2. Deal Lock: for 90 days after signing, the listing broker can't close a listing quietly:
   he says WHO took it. The partner's client -> a settlement is due; his own client or
   someone else -> the partner is told at once and may challenge within 7 days.
3. SafeSplit escrow: the commission is paid through app/payments.py (a licensed payment
   company; sandbox without keys), split exactly as signed minus each side's plan fee,
   released when both confirm or 72 h after payment with no dispute. Cheeti holds nothing.
4. Cash path: "I paid my partner ₹X" -> the partner confirms with his PIN (or disputes).
5. Disputes + evidence: either side freezes the money before release; the evidence pack
   is the signed agreement + hash, every split offer, the close event, payments, ledger.
6. Trust score + network pause: computed from the append-only, hash-chained trust_ledger;
   an overdue settlement pauses that broker's network access until he pays.

Money is integer paise. Times are IST "YYYY-MM-DDTHH:MM" (deals.now(), monkeypatched in
tests). Tables come from app/migrations.py (m010). The ledger is only ever INSERTed into.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import sqlite3
from datetime import datetime, timedelta

from app import auth, crypto, deals, entitlements, network, payments, plans, trust_score
from app.util.errors import CheetiError
from app.util import ids
from app.util.names import plain as _plain

PROTECT_DAYS = 90
SETTLE_DAYS = 7
CHALLENGE_DAYS = 7
RELEASE_HOURS = 72
PENDING_MINUTES = 15
_SYNC: list[str] = []  # settlements just released: lift their Razorpay Route holds after commit
ANSWER_MAX_WORDS = 5  # "Priya ki", "naa client ki", "someone else": longer text is a new command
GENESIS = "0" * 64
DELETED = "Deleted broker"
REVIEW_NOTE = "Cheeti team review within 48 h (pilot: done by hand)"
CLOSED_TO = ("partner_client", "own_client", "other")
REASONS = ("wrong_amount", "not_paid", "deal_not_closed", "other")
PAYABLE = ("due", "overdue", "awaiting_payment")
BEFORE_RELEASE = ("due", "overdue", "awaiting_payment", "held")
SETTLED = ("released", "settled_direct")
NOTE_MAX = 300
MAX_AMOUNT_RUPEES = 100_000_000
SETTLEMENT_RULE = ("Whoever collects the commission pays the partner's share within 7 days, "
                   "through SafeSplit or directly, and records it in Cheeti.")
DISPUTE_RULE = ("Either broker can freeze the money before release and open a dispute; "
                "this signed agreement, every split offer, the close event and every payment "
                "are the evidence.")
STATUS_LABEL = {
    "due": "Settlement due", "awaiting_payment": "Waiting for payment", "held": "Money in SafeSplit",
    "released": "Released", "disputed": "Disputed · money frozen", "settled_direct": "Settled directly",
    "overdue": "Overdue", "cancelled": "Cancelled",
}


class TrustError(CheetiError, ValueError):
    """Bad SafeSplit request; `status` is the HTTP status, the message is safe to show.

    `extra` goes into the JSON error body (a question to answer, what to do next)."""


# ---------------------------------------------------------------- small helpers


def now() -> datetime:
    """Same clock as deals (IST, to the minute; tests monkeypatch deals.now)."""
    return deals.now()


def _stamp(moment: datetime) -> str:
    return deals.stamp(moment)


def _time(value: str | None) -> datetime | None:
    return deals.parse_time(value)


def _day(value: str | datetime | None) -> str:
    """'2026-12-18T09:30' -> '18 Dec'."""
    moment = _time(value) if isinstance(value, str) else value
    return moment.strftime("%d %b").lstrip("0") if moment else ""


def _canon(obj) -> str:
    """Canonical JSON: sorted keys, no spaces (what every hash is taken over)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def terms_hash(terms: dict) -> str:
    """SHA-256 of the canonical terms (the 'redacted' note, added after deletion, excluded)."""
    return sha256(_canon({k: v for k, v in terms.items() if k != "redacted"}))


def _load(text: str | None, default):
    try:
        return json.loads(text) if text else default
    except (TypeError, ValueError):
        return default


def _rupees_to_paise(value, what: str = "Amount") -> int:
    """'13500' / 13500 / '13,500' / '13.5k' -> 1350000 paise. TrustError if not sensible."""
    try:
        rupees = deals.clean_amount(value)
    except deals.DealError:
        raise TrustError(f"{what} must be in rupees, like 13500") from None
    if rupees is None or rupees <= 0:
        raise TrustError(f"{what} must be more than ₹0")
    if rupees > MAX_AMOUNT_RUPEES:
        raise TrustError(f"{what} looks too big")
    return int(rupees) * 100


def _connect(write: bool = True):
    return network.connect(write)


def _next_id(conn: sqlite3.Connection, table: str, prefix: str, width: int = 3) -> str:
    return ids.next_id(conn, table, prefix, width)


# ---------------------------------------------------------------- the trust ledger (append-only)


def append(conn: sqlite3.Connection, intro_id: str, actor: str, event: str, data: dict,
           moment: datetime) -> str:
    """Add one ledger row: hash = SHA-256(prev_hash + canonical JSON of the row without hash).

    One chain per co-deal (intro). Rows are never updated or deleted."""
    last = conn.execute("SELECT hash FROM trust_ledger WHERE intro_id = ? ORDER BY id DESC LIMIT 1",
                        (intro_id,)).fetchone()
    prev = last[0] if last else GENESIS
    row = {"intro_id": intro_id, "at": _stamp(moment), "actor": actor, "event": event,
           "data": data, "prev_hash": prev}
    digest = sha256(prev + _canon(row))
    conn.execute("INSERT INTO trust_ledger (intro_id, at, actor, event, data, prev_hash, hash) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (intro_id, row["at"], actor, event, _canon(data), prev, digest))
    return digest


def _ledger_rows(conn: sqlite3.Connection, intro_id: str) -> list[dict]:
    rows = conn.execute("SELECT id, intro_id, at, actor, event, data, prev_hash, hash FROM "
                        "trust_ledger WHERE intro_id = ? ORDER BY id", (intro_id,)).fetchall()
    return [{"id": r[0], "intro_id": r[1], "at": r[2], "actor": r[3], "event": r[4],
             "data": _load(r[5], {}), "prev_hash": r[6], "hash": r[7]} for r in rows]


def _verify(conn: sqlite3.Connection, intro_id: str) -> dict:
    prev = GENESIS
    rows = _ledger_rows(conn, intro_id)
    for row in rows:
        body = {k: row[k] for k in ("intro_id", "at", "actor", "event", "data", "prev_hash")}
        if row["prev_hash"] != prev or sha256(prev + _canon(body)) != row["hash"]:
            return {"ok": False, "broken_at": row["id"], "rows": len(rows)}
        prev = row["hash"]
    return {"ok": True, "broken_at": None, "rows": len(rows)}


def verify_chain(intro_id: str) -> dict:
    """{ok, broken_at, rows}: every row's hash recomputed from the one before it."""
    with _connect(write=False) as conn:
        return _verify(conn, intro_id)


# ---------------------------------------------------------------- notifications


def notify(conn: sqlite3.Connection, broker_id: str, kind: str, text: dict, link: str,
           moment: datetime) -> None:
    """A notification {en, te, hi} for one broker (the bell); none for a deleted account (F15)."""
    if not conn.execute("SELECT 1 FROM brokers WHERE id = ?", (broker_id,)).fetchone():
        return
    conn.execute("INSERT INTO notifications (broker_id, at, kind, text, link, read) "
                 "VALUES (?, ?, ?, ?, ?, 0)", (broker_id, _stamp(moment), kind, _canon(text), link))


def notifications(broker_id: str, limit: int = 20) -> list[dict]:
    with _connect(write=False) as conn:
        rows = conn.execute("SELECT id, at, kind, text, link, read FROM notifications WHERE "
                            "broker_id = ? ORDER BY id DESC LIMIT ?", (broker_id, limit)).fetchall()
    return [{"id": r["id"], "at": r["at"], "kind": r["kind"], "text": _load(r["text"], {}),
             "link": r["link"], "read": bool(r["read"])} for r in rows]


def mark_read(broker_id: str) -> int:
    with _connect() as conn:
        return conn.execute("UPDATE notifications SET read = 1 WHERE broker_id = ? AND read = 0",
                            (broker_id,)).rowcount


# ---------------------------------------------------------------- agreements


def _party(conn: sqlite3.Connection, broker_id: str) -> dict:
    row = conn.execute("SELECT id, name, city FROM brokers WHERE id = ?", (broker_id,)).fetchone()
    if row is None:
        return {"id": broker_id, "name": DELETED, "city": ""}
    return {"id": row[0], "name": row[1], "city": row[2] or ""}


def _listing_summary(listing: dict) -> dict:
    """BHK, deal, area, rent or price: never the owner, phone, address, floor or notes."""
    out = {"bhk": listing.get("bhk"), "deal": listing.get("deal"),
           "property_type": listing.get("property_type"), "locality": listing.get("locality")}
    if listing.get("deal") == "sale":
        out["price"] = listing.get("price")
    else:
        out["rent"] = listing.get("rent")
    return out


def flat_title(summary: dict) -> str:
    """'Kondapur 2BHK'."""
    bhk = f" {summary['bhk']}BHK" if summary.get("bhk") else ""
    return f"{summary.get('locality') or 'Flat'}{bhk}"


def _lines(terms: dict) -> dict:
    """The 5 plain-language lines, in en / te-en / hi-en / kn-en (F12)."""
    cb = _plain(terms["parties"]["client_broker"]["name"])
    lb = _plain(terms["parties"]["listing_broker"]["name"])
    client = _plain(terms["client_first_name"])
    flat = flat_title(terms["listing"])
    sc, sl = terms["split"]["client_broker_pct"], terms["split"]["listing_broker_pct"]
    fc, fl = terms["fees"]["client_broker_pct"], terms["fees"]["listing_broker_pct"]
    days = terms["protection_days"]
    return {
        "en": [f"{cb} brings the client {client} for {lb}'s {flat}.",
               f"Commission split: {cb} {sc}%, {lb} {sl}%.",
               f"For {days} days, if {client} takes this or any other flat of {lb}, this split applies.",
               f"Whoever collects the commission pays the partner's share within {SETTLE_DAYS} days, "
               "through SafeSplit or directly, and records it in Cheeti.",
               f"A disagreement becomes a Cheeti dispute with this record as proof. "
               f"Cheeti fee: {fc}% of {cb}'s share, {fl}% of {lb}'s share."],
        "te": [f"{cb} client {client} ni {lb} gari {flat} ki teesukuvastunnaru.",
               f"Commission split: {cb} {sc}%, {lb} {sl}%.",
               f"{days} rojulu, {client} ee flat leda {lb} gari inko flat teesukunna ee split ne.",
               f"Commission evaru teesukunte vaallu {SETTLE_DAYS} rojullo partner share "
               "SafeSplit lo leda direct ga ivvali, Cheeti lo record cheyyali.",
               f"Godava aithe ee record proof ga Cheeti dispute. "
               f"Cheeti fee: {cb} share lo {fc}%, {lb} share lo {fl}%."],
        "hi": [f"{cb} apne client {client} ko {lb} ke {flat} ke liye laa rahe hain.",
               f"Commission split: {cb} {sc}%, {lb} {sl}%.",
               f"{days} din tak, {client} yeh ya {lb} ka koi bhi flat le, yahi split lagega.",
               f"Jo commission le, woh {SETTLE_DAYS} din mein partner ka share SafeSplit se ya "
               "seedha de, aur Cheeti mein record kare.",
               f"Jhagda ho to yeh record saboot ke saath Cheeti dispute. "
               f"Cheeti fee: {cb} ke share ka {fc}%, {lb} ke share ka {fl}%."],
        "kn": [f"{cb} tamma client {client} annu {lb} avara {flat} ge karkondu bartaare.",
               f"Commission split: {cb} {sc}%, {lb} {sl}%.",
               f"{days} dina, {client} ee flat athava {lb} avara bere yaava flat tagondru ee split ne.",
               f"Commission yaaru tagotaaro avaru {SETTLE_DAYS} dinadalli partner share "
               "SafeSplit alli athava direct aagi kodbeku, Cheeti alli record maadbeku.",
               f"Jagala aadre ee record proof aagi Cheeti dispute. "
               f"Cheeti fee: {cb} share alli {fc}%, {lb} share alli {fl}%."],
    }


def build_terms(conn: sqlite3.Connection, row: sqlite3.Row, listing: dict, client: dict,
                agreement_id: str, moment: datetime) -> dict:
    """The frozen snapshot both brokers sign (split + fees + lock can never change later)."""
    split = int(row["split_client_pct"])
    cb, lb = row["client_broker_id"], row["listing_broker_id"]
    terms = {
        "agreement_id": agreement_id, "intro_id": row["id"], "made_at": _stamp(moment),
        "parties": {"client_broker": _party(conn, cb), "listing_broker": _party(conn, lb)},
        "listing": _listing_summary(listing),
        "client_first_name": network._first(client.get("name")),
        "split": {"client_broker_pct": split, "listing_broker_pct": 100 - split},
        "fees": {"client_broker_pct": entitlements.plan_in(conn, cb)["fee_pct"],
                 "listing_broker_pct": entitlements.plan_in(conn, lb)["fee_pct"]},
        "commission_estimate_rupees": deals.estimate(listing, 100),
        "protection_days": PROTECT_DAYS,
        "settlement_rule": SETTLEMENT_RULE, "dispute_rule": DISPUTE_RULE,
    }
    terms["text"] = _lines(terms)
    return terms


def create_agreement(conn: sqlite3.Connection, row: sqlite3.Row, listing: dict, client: dict,
                     moment: datetime) -> str:
    """Inside network._finalize's transaction: ONE draft agreement for the accepted intro."""
    found = conn.execute("SELECT id FROM agreements WHERE intro_id = ?", (row["id"],)).fetchone()
    if found:
        return found[0]
    agreement_id = _next_id(conn, "agreements", "A")
    terms = build_terms(conn, row, listing, client, agreement_id, moment)
    digest = terms_hash(terms)
    conn.execute("INSERT INTO agreements (id, intro_id, terms, terms_hash, status, created_at) "
                 "VALUES (?, ?, ?, ?, 'draft', ?)",
                 (agreement_id, row["id"], _canon(terms), digest, _stamp(moment)))
    append(conn, row["id"], "system", "agreement_created",
           {"agreement_id": agreement_id, "terms_hash": digest}, moment)
    flat = flat_title(terms["listing"])
    for broker in (row["client_broker_id"], row["listing_broker_id"]):
        notify(conn, broker, "sign", {
            "en": f"Sign the co-broking agreement for the {flat} with your PIN.",
            "te": f"{flat} co-broking agreement ni mee PIN tho sign cheyandi.",
            "hi": f"{flat} ka co-broking agreement apne PIN se sign kijiye.",
            "kn": f"{flat} co-broking agreement annu nimma PIN inda sign maadi."},
            f"#/network/deal/{row['id']}", moment)
    return agreement_id


def backfill_agreements(conn: sqlite3.Connection) -> None:
    """Migration 10: co-deals accepted before SafeSplit get a draft agreement to sign."""
    before = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM intros WHERE status = 'accepted' AND id NOT IN "
                            "(SELECT intro_id FROM agreements)").fetchall()
        for row in rows:
            listing = network._listing(conn, row["listing_id"], row["listing_broker_id"])
            client = network._client(conn, row["client_id"], row["client_broker_id"])
            if listing and client:
                create_agreement(conn, row, listing, client, now())
    finally:
        conn.row_factory = before


def _agreement_row(conn: sqlite3.Connection, agreement_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT a.*, i.client_broker_id, i.listing_broker_id, i.listing_id, "
                        "i.client_id FROM agreements a JOIN intros i ON i.id = a.intro_id "
                        "WHERE a.id = ?", ((agreement_id or "").strip().upper(),)).fetchone()


def _agreement_for_intro(conn: sqlite3.Connection, intro_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT a.*, i.client_broker_id, i.listing_broker_id, i.listing_id, "
                        "i.client_id FROM agreements a JOIN intros i ON i.id = a.intro_id "
                        "WHERE a.intro_id = ?", ((intro_id or "").strip().upper(),)).fetchone()


def _side(row, viewer: str) -> str | None:
    if row["client_broker_id"] == viewer:
        return "client"
    if row["listing_broker_id"] == viewer:
        return "listing"
    return None


def _say_key(language: str | None) -> str:
    language = language or "te-en"
    if language.startswith("kn"):
        return "kn"
    return "hi" if language.startswith("hi") else ("en" if language == "en" else "te")


def agreement_view(row, viewer: str, language: str | None = None) -> dict:
    """The agreement as one party sees it (others never get here)."""
    terms = _load(row["terms"], {})
    side = _side(row, viewer)
    mine, theirs = ("client_signed_at", "listing_signed_at") if side == "client" else \
        ("listing_signed_at", "client_signed_at")
    other = "listing_broker" if side == "client" else "client_broker"
    key = "client_broker_pct" if side == "client" else "listing_broker_pct"
    return {
        "id": row["id"], "intro_id": row["intro_id"], "status": row["status"],
        "terms": terms, "terms_hash": row["terms_hash"], "hash_short": row["terms_hash"][:12],
        "hash_ok": terms_hash(terms) == row["terms_hash"], "redacted": bool(terms.get("redacted")),
        "client_signed_at": row["client_signed_at"], "listing_signed_at": row["listing_signed_at"],
        "lock_until": row["lock_until"], "side": side,
        "i_signed": bool(row[mine]), "they_signed": bool(row[theirs]),
        "partner_name": terms.get("parties", {}).get(other, {}).get("name", DELETED),
        "my_split_pct": terms.get("split", {}).get(key), "my_fee_pct": terms.get("fees", {}).get(key),
        "lines": terms.get("text", {}).get(_say_key(language), terms.get("text", {}).get("en", [])),
        "print_url": f"/trust/agreement/{row['id']}",
    }


def get_agreement(viewer: str, agreement_id: str, language: str | None = None) -> dict:
    with _connect(write=False) as conn:
        row = _agreement_row(conn, agreement_id)
        if row is None or _side(row, viewer) is None:
            raise TrustError("Agreement not found", 404)
        return agreement_view(row, viewer, language)


def _check_pin(viewer: str, pin) -> None:
    """auth.verify_pin with the login lockout; a wrong PIN is 403 here."""
    try:
        auth.verify_pin(viewer, str(pin or ""))
    except auth.AuthError as exc:
        status = 403 if exc.status in (400, 401) else exc.status
        raise TrustError(exc.message, status) from None


def sign(viewer: str, agreement_id: str, pin) -> dict:
    """POST /api/trust/agreements/{id}/sign {pin}: both signed -> signed + 90-day lock."""
    with _connect(write=False) as conn:
        row = _agreement_row(conn, agreement_id)
        if row is None or _side(row, viewer) is None:
            raise TrustError("Agreement not found", 404)
    _check_pin(viewer, pin)
    moment = now()
    with _connect() as conn:
        row = _agreement_row(conn, agreement_id)
        side = _side(row, viewer)
        column = "client_signed_at" if side == "client" else "listing_signed_at"
        if row["status"] == "void":
            raise TrustError("This agreement was cancelled", 409)
        if row[column]:
            raise TrustError("You already signed this agreement", 409)
        conn.execute(f"UPDATE agreements SET {column} = ? WHERE id = ?", (_stamp(moment), row["id"]))
        append(conn, row["intro_id"], viewer, "signed",
               {"agreement_id": row["id"], "side": side, "terms_hash": row["terms_hash"]}, moment)
        terms = _load(row["terms"], {})
        flat = flat_title(terms.get("listing", {}))
        partner = row["listing_broker_id"] if side == "client" else row["client_broker_id"]
        me = _plain(_party(conn, viewer)["name"])
        other_column = "listing_signed_at" if side == "client" else "client_signed_at"
        if row[other_column]:
            lock = moment + timedelta(days=PROTECT_DAYS)
            conn.execute("UPDATE agreements SET status = 'signed', lock_until = ? WHERE id = ?",
                         (_stamp(lock), row["id"]))
            append(conn, row["intro_id"], "system", "agreement_signed",
                   {"agreement_id": row["id"], "lock_until": _stamp(lock)}, moment)
            text = {"en": f"Both signed the {flat} agreement. Deal Lock on till {_day(lock)}.",
                    "te": f"{flat} agreement iddaru sign chesaru. Deal Lock {_day(lock)} varaku.",
                    "hi": f"{flat} agreement dono ne sign kiya. Deal Lock {_day(lock)} tak.",
                    "kn": f"{flat} agreement ibbaru sign maadidru. Deal Lock {_day(lock)} varege."}
        else:
            text = {"en": f"{me} signed the {flat} agreement. Your turn: sign with your PIN.",
                    "te": f"{me} {flat} agreement sign chesaru. Ippudu meeru PIN tho sign cheyandi.",
                    "hi": f"{me} ne {flat} agreement sign kiya. Ab aap PIN se sign kijiye.",
                    "kn": f"{me} {flat} agreement sign maadidru. Eega neevu PIN inda sign maadi."}
        notify(conn, partner, "signed", text, f"#/network/deal/{row['intro_id']}", moment)
        return agreement_view(_agreement_row(conn, row["id"]), viewer)


def agreement_html(viewer: str, agreement_id: str) -> str:
    """GET /trust/agreement/{id}: a printable agreement (only the two parties; others 404)."""
    import html

    view = get_agreement(viewer, agreement_id)
    terms, e = view["terms"], html.escape
    parties = terms.get("parties", {})
    cb, lb = parties.get("client_broker", {}), parties.get("listing_broker", {})
    flat = terms.get("listing", {})
    money_line = (f"Rent ₹{flat['rent']:,}" if flat.get("rent") else
                  (f"Price ₹{flat['price']:,}" if flat.get("price") else ""))
    blocks = "".join(f"<h2>{label}</h2><ol>{''.join(f'<li>{e(line)}</li>' for line in terms.get('text', {}).get(key, []))}</ol>"
                     for key, label in (("en", "English"), ("te", "Telugu-English"), ("hi", "Hindi-English"),
                                        ("kn", "Kannada-English")))
    redacted = ("<p class='note'>A party deleted their Cheeti account: their name was removed. "
                "The hash is of the original signed terms.</p>") if view["redacted"] else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Co-broking agreement {e(view['id'])} · Cheeti</title>
<link rel="stylesheet" href="/static/styles.css">
<style>
body {{ background: var(--bone); color: var(--ink); font-family: var(--f-sans); margin: 0; padding: 24px; }}
.doc {{ max-width: 680px; margin: 0 auto; background: var(--paper); border: 1px solid var(--line); border-radius: 16px; padding: 28px; }}
h1 {{ font-family: var(--f-display); font-size: 28px; margin: 0 0 4px; }}
h2 {{ font-size: 15px; margin: 20px 0 6px; }}
ol {{ margin: 0; padding-left: 20px; line-height: 1.5; }}
dl {{ display: grid; grid-template-columns: max-content 1fr; gap: 6px 16px; margin: 16px 0 0; }}
dt {{ color: var(--dust); }} dd {{ margin: 0; font-weight: 600; }}
.hash {{ font-family: ui-monospace, monospace; font-size: 12px; word-break: break-all; }}
.muted {{ color: var(--dust); font-size: 14px; }}
.note {{ background: var(--turmeric-tint); color: var(--turmeric-ink); padding: 10px 12px; border-radius: 10px; font-weight: 700; }}
.print {{ margin-top: 20px; min-height: 44px; padding: 0 18px; border-radius: 9999px; border: 0;
  background: var(--ink); color: var(--paper); font-weight: 700; cursor: pointer; }}
.print:focus-visible {{ outline: 3px solid var(--saffron); outline-offset: 2px; }}
@media print {{ .print {{ display: none; }} body {{ background: var(--paper); }} }}
</style></head>
<body><main class="doc">
<h1>Co-broking agreement</h1>
<p class="muted">{e(view['id'])} · co-deal {e(view['intro_id'])} · made {e(terms.get('made_at', ''))}</p>
{redacted}
<dl>
<dt>Client's broker</dt><dd>{e(cb.get('name', ''))}{', ' + e(cb['city']) if cb.get('city') else ''}</dd>
<dt>Listing's broker</dt><dd>{e(lb.get('name', ''))}{', ' + e(lb['city']) if lb.get('city') else ''}</dd>
<dt>Flat</dt><dd>{e(flat_title(flat))}{' · ' + e(money_line) if money_line else ''}</dd>
<dt>Client</dt><dd>{e(terms.get('client_first_name', ''))}</dd>
<dt>Split</dt><dd>{e(str(terms['split']['client_broker_pct']))}% / {e(str(terms['split']['listing_broker_pct']))}%</dd>
<dt>Cheeti fee</dt><dd>{e(str(terms['fees']['client_broker_pct']))}% / {e(str(terms['fees']['listing_broker_pct']))}% of each share</dd>
<dt>Deal Lock</dt><dd>{e(str(terms.get('protection_days')))} days from signing{' · till ' + e(view['lock_until']) if view['lock_until'] else ''}</dd>
<dt>Signed (client's broker)</dt><dd>{e(view['client_signed_at'] or 'not yet')}</dd>
<dt>Signed (listing's broker)</dt><dd>{e(view['listing_signed_at'] or 'not yet')}</dd>
</dl>
{blocks}
<h2>Settlement rule</h2><p>{e(terms.get('settlement_rule', ''))}</p>
<h2>Dispute rule</h2><p>{e(terms.get('dispute_rule', ''))}</p>
<h2>Terms hash (SHA-256)</h2><p class="hash">{e(view['terms_hash'])}</p>
<p class="muted">PIN-confirmed by each broker in Cheeti (consent with this hash, not a legal e-signature). Payments go through a licensed payment company; Cheeti's own bank never holds the money.</p>
<button type="button" class="print" onclick="window.print()">Print / Save as PDF</button>
</main></body></html>"""


def require_signed(conn: sqlite3.Connection, deal: dict) -> None:
    """A network deal can't be marked closed until both signed (deals.DealError 409)."""
    row = _agreement_for_intro(conn, deal["intro_id"])
    if row is not None and row["status"] != "signed":
        raise deals.DealError("Sign the agreement first", 409, {
            "need": "sign", "agreement_id": row["id"], "intro_id": row["intro_id"],
            "link": f"#/network/deal/{row['intro_id']}",
            "say": {"en": "Sign the co-broking agreement first: both brokers sign with their PIN.",
                    "te": "Mundu co-broking agreement sign cheyandi: iddaru PIN tho sign cheyali.",
                    "hi": "Pehle co-broking agreement sign kijiye: dono broker PIN se sign karein.",
                    "kn": "Modalu co-broking agreement sign maadi: ibbaru brokers PIN inda sign maadbeku."}})


# ---------------------------------------------------------------- settlements: views


def breakdown(total_paise: int, split_client_pct: int, fees: dict) -> dict:
    """Split exactly as signed, minus each side's plan fee (all paise, rounding half up)."""
    client_share = (total_paise * split_client_pct + 50) // 100
    listing_share = total_paise - client_share
    out = {"total_paise": total_paise, "split_client_pct": split_client_pct}
    total_fee = 0
    for side, share in (("client_broker", client_share), ("listing_broker", listing_share)):
        pct = int(fees.get(f"{side}_pct", 0))
        fee = (share * pct + 50) // 100
        total_fee += fee
        out[side] = {"share_paise": share, "fee_pct": pct, "fee_paise": fee, "net_paise": share - fee}
    out["cheeti_fee_total_paise"] = total_fee
    return out


def _settlement(conn: sqlite3.Connection, settlement_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT s.*, i.client_broker_id, i.listing_broker_id, i.listing_id "
                        "FROM settlements s JOIN intros i ON i.id = s.intro_id WHERE s.id = ?",
                        ((settlement_id or "").strip().upper(),)).fetchone()


def _mine(conn: sqlite3.Connection, viewer: str, settlement_id: str) -> sqlite3.Row:
    row = _settlement(conn, settlement_id)
    if row is None or _side(row, viewer) is None:
        raise TrustError("Settlement not found", 404)
    return row


def _partner_of(row, broker_id: str) -> str:
    return row["listing_broker_id"] if row["client_broker_id"] == broker_id else row["client_broker_id"]


def _terms_of(conn: sqlite3.Connection, intro_id: str) -> dict:
    found = conn.execute("SELECT terms FROM agreements WHERE intro_id = ?", (intro_id,)).fetchone()
    return _load(found[0], {}) if found else {}


def pay_token(settlement_id: str, intro_id: str) -> str:
    """Opaque token for the public pay link (no id, no name can be read back)."""
    key = crypto.secret().encode("utf-8")
    digest = hmac.new(key, f"pay|{settlement_id}|{intro_id}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"pt_{digest[:28]}"


def _open_dispute(conn: sqlite3.Connection, settlement_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM disputes WHERE settlement_id = ? AND status = 'open' "
                        "ORDER BY id DESC LIMIT 1", (settlement_id,)).fetchone()


def _dispute_view(row, viewer: str) -> dict:
    resolution = _load(row["resolution"], {})
    proposals = resolution.get("proposals", [])
    last = proposals[-1] if proposals else None
    return {"id": row["id"], "status": row["status"], "reason": row["reason"], "note": row["note"],
            "opened_by": "you" if row["opened_by"] == viewer else "partner",
            "opened_at": row["opened_at"], "resolved_at": row["resolved_at"],
            "proposals": [{**p, "by": "you" if p["by"] == viewer else "partner"} for p in proposals],
            "can_agree": bool(last and last["by"] != viewer and row["status"] == "open"),
            "final": resolution.get("final"), "review_note": REVIEW_NOTE}


def _next_for(row, viewer: str, dispute) -> dict | None:
    """The ONE next button for me on this settlement."""
    status, collector = row["status"], row["collected_by_broker_id"] == viewer
    confirms = _load(row["confirmations"], {})
    if status == "disputed":
        if dispute is not None and _dispute_view(dispute, viewer)["can_agree"]:
            return {"action": "agree", "label": "Agree (PIN)",
                    "also": {"action": "propose", "label": "Propose another"}}
        return {"action": "propose", "label": "Propose a fix"}
    if status in ("due", "overdue"):
        return {"action": "pay", "label": "Pay into SafeSplit"} if collector else None
    if status == "awaiting_payment":
        if row["method"] == "direct":
            return None if collector else {"action": "confirm_direct", "label": "Confirm I got it"}
        return {"action": "pay", "label": "Pay into SafeSplit"} if collector else None
    if status == "held" and not confirms.get(viewer):
        return {"action": "release", "label": "Confirm & release"}
    return None


def _proposal_split(conn: sqlite3.Connection, settlement, proposal: dict) -> tuple[int, int]:
    """(total_paise, split_client_pct) a proposal means: a missing number keeps today's."""
    old = _load(settlement["breakdown"], {})
    split_pct = proposal.get("split_client_pct")
    if split_pct is None:
        split_pct = old.get("split_client_pct", _terms_of(conn, settlement["intro_id"])["split"]["client_broker_pct"])
    return proposal.get("amount_paise", settlement["amount_total_paise"]), split_pct


def _proposal_view(conn: sqlite3.Connection, row, viewer: str, dispute) -> dict | None:
    """The latest proposal on an open dispute in full numbers: total + each side's share."""
    if dispute is None:
        return None
    proposals = _load(dispute["resolution"], {}).get("proposals", [])
    if not proposals:
        return None
    last = proposals[-1]
    total, split_pct = _proposal_split(conn, row, last)
    client_share = (total * split_pct + 50) // 100
    mine_is_client = _side(row, viewer) == "client"
    mine, theirs = (client_share, total - client_share) if mine_is_client else (total - client_share, client_share)
    return {"by": "you" if last["by"] == viewer else "partner", "total_paise": total, "total": plans.inr(total),
            "split_client_pct": split_pct, "my_pct": split_pct if mine_is_client else 100 - split_pct,
            "my_share_paise": mine, "my_share": plans.inr(mine),
            "partner_share_paise": theirs, "partner_share": plans.inr(theirs)}


def settlement_view(conn: sqlite3.Connection, row, viewer: str) -> dict:
    """A settlement as one party sees it: my net in big numbers + my next button."""
    terms = _terms_of(conn, row["intro_id"])
    split = _load(row["breakdown"], {})
    side = _side(row, viewer)
    key = "client_broker" if side == "client" else "listing_broker"
    other = "listing_broker" if side == "client" else "client_broker"
    parties = terms.get("parties", {})
    dispute = _open_dispute(conn, row["id"])
    last_dispute = dispute or conn.execute("SELECT * FROM disputes WHERE settlement_id = ? "
                                           "ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
    mine = split.get(key, {})
    partner = split.get(other, {})
    return {
        "id": row["id"], "intro_id": row["intro_id"], "status": row["status"],
        "status_label": STATUS_LABEL.get(row["status"], row["status"]), "trigger": row["trigger"],
        "method": row["method"], "title": flat_title(terms.get("listing", {})),
        "client_first_name": terms.get("client_first_name"),
        "partner_name": parties.get(other, {}).get("name", DELETED),
        "i_collect": row["collected_by_broker_id"] == viewer, "side": side,
        "amount_total_paise": row["amount_total_paise"], "amount_total": plans.inr(row["amount_total_paise"]),
        "due_at": row["due_at"], "paid_at": row["paid_at"], "release_after": row["release_after"],
        "released_at": row["released_at"], "provider": row["provider"],
        "sandbox": (row["provider"] or payments.provider()) == payments.SANDBOX,
        "sandbox_note": payments.SANDBOX_NOTE, "breakdown": split,
        "badge": payments.badge(row["provider"] or payments.provider()),
        "razorpay": _open_order(row),
        "payout_note": _payout_note(row, split),
        "my": {**mine, "net": plans.inr(mine.get("net_paise", 0))},
        "partner_share_paise": partner.get("share_paise", 0),
        "partner_share": plans.inr(partner.get("share_paise", 0)),
        "i_confirmed": bool(_load(row["confirmations"], {}).get(viewer)),
        "they_confirmed": bool(_load(row["confirmations"], {}).get(_partner_of(row, viewer))),
        "cancel_requested": bool(split.get("cancel_requested")),
        "dispute": _dispute_view(last_dispute, viewer) if last_dispute else None,
        "proposal": _proposal_view(conn, row, viewer, dispute),
        "next": _next_for(row, viewer, dispute),
        "pay_url": f"#/pay/{row['id']}", "share_path": f"/pay/{pay_token(row['id'], row['intro_id'])}",
    }


def get_settlement(viewer: str, settlement_id: str) -> dict:
    tick()
    with _connect(write=False) as conn:
        return settlement_view(conn, _mine(conn, viewer, settlement_id), viewer)


# ---------------------------------------------------------------- Deal Lock: closing


def _locked(conn: sqlite3.Connection, listing_broker: str, moment: datetime) -> list[sqlite3.Row]:
    """Signed, locked, still-open co-deals where this broker is the listing's broker."""
    return conn.execute(
        "SELECT i.*, a.id AS agreement_id, a.terms, a.lock_until FROM intros i "
        "JOIN agreements a ON a.intro_id = i.id WHERE i.listing_broker_id = ? AND "
        "i.status = 'accepted' AND a.status = 'signed' AND a.lock_until > ? AND a.closure IS NULL "
        "ORDER BY i.id", (listing_broker, _stamp(moment))).fetchall()


def _client_label(row) -> tuple[str, str]:
    """('Priya', 'Ravi Realty') from the signed terms."""
    terms = _load(row["terms"], {})
    return (_plain(terms.get("client_first_name")) or "Client",
            _plain(terms.get("parties", {}).get("client_broker", {}).get("name")) or "partner")


def _question(rows: list[sqlite3.Row], listing: dict, listing_id: str, language: str) -> dict:
    """'Who rented it?' with one button per partner client, then own client / someone else."""
    sale = listing.get("deal") == "sale"
    here = [r for r in rows if r["listing_id"] == listing_id]
    ordered = here + [r for r in rows if r["listing_id"] != listing_id]
    options, seen = [], set()
    for row in ordered:
        name, broker = _client_label(row)
        if (name, broker) in seen:
            continue
        seen.add((name, broker))
        options.append({"closed_to": "partner_client", "intro_id": row["id"],
                        "label": f"{name} · {broker}'s client", "name": name, "broker": broker})
    options += [{"closed_to": "own_client", "intro_id": None, "label": "My own client"},
                {"closed_to": "other", "intro_id": None, "label": "Someone else"}]
    names = [f"{o['name']} ({o['broker']} client)" for o in options if o.get("name")]
    who_en = " / ".join(f"{o['name']} ({o['broker']}'s client)" for o in options if o.get("name"))
    verb = "bought" if sale else "rented"
    say = {"en": f"Who {verb} it — {who_en}, your own client, or someone else?",
           "te": f"Evariki icchāru — {' / '.join(names)} aa, mee client aa, leka vere evarikaina aa?",
           "hi": f"Kisko diya — {' / '.join(names)} ko, aapke client ko, ya kisi aur ko?",
           "kn": f"Yaarige kottri — {' / '.join(names)} ge, nimma client ge, athava bere yaarigadru?"}
    return {"action": "ask_closed_to", "listing_id": listing_id, "options": options, "say": say,
            "language": language, "listing": None, "changes": [],
            "error": "Who took it? Say partner's client, your own client or someone else."}


def ask_who(broker_id: str, listing_id: str, language: str = "en", closed_to: str | None = None,
            intro_id: str | None = None) -> dict | None:
    """Before closing: the question to ask (dict), or None to go ahead. TrustError if the
    answer given is not valid. Asking also remembers the question for a voice answer."""
    moment = now()
    with _connect(write=False) as conn:
        rows = _locked(conn, broker_id, moment)
        listing = network._listing(conn, listing_id, broker_id) or {}
    if not rows:
        return None
    if closed_to is None:
        with _connect() as conn:
            conn.execute("INSERT OR REPLACE INTO trust_pending (broker_id, listing_id, language, "
                         "asked_at) VALUES (?, ?, ?, ?)", (broker_id, listing_id, language, _stamp(moment)))
        return _question(rows, listing, listing_id, language)
    if closed_to not in CLOSED_TO:
        raise TrustError("closed_to must be partner_client, own_client or other")
    if closed_to == "partner_client":
        ids = {r["id"] for r in rows}
        if intro_id:
            if intro_id.strip().upper() not in ids:
                raise TrustError("That co-deal is not open on your listings", 409)
        elif len(ids) > 1:
            return _question(rows, listing, listing_id, language)
    return None


def _deal_rows(conn: sqlite3.Connection, intro_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM deals WHERE intro_id = ?", (intro_id,)).fetchall()


def _move_deal(conn: sqlite3.Connection, deal, stage: str, moment: datetime,
               earned: int | None = None, reason: str | None = None) -> None:
    """Move one network deal (direct SQL: never re-enters the Deal Lock hooks)."""
    history = _load(deal["history"], [])
    if deal["stage"] != stage:
        item = {"at": _stamp(moment), "from": deal["stage"], "to": stage}
        if reason:
            item["reason"] = reason
        history.append(item)
    values = {"stage": stage, "history": json.dumps(history), "updated_at": _stamp(moment)}
    if earned is not None:
        values["commission_earned"] = earned
    if stage in ("closed", "lost"):
        values.update(next_action_at=None, next_action_note=None)
    for column, value in values.items():  # fixed column names above
        conn.execute(f"UPDATE deals SET {column} = ? WHERE id = ?", (value, deal["id"]))


def _estimate_paise(terms: dict) -> int:
    return int(terms.get("commission_estimate_rupees") or 0) * 100


def _new_settlement(conn: sqlite3.Connection, intro, terms: dict, trigger: str, collector: str,
                    total_paise: int, moment: datetime, status: str = "due") -> tuple[str, bool]:
    """(settlement id, created?). At most one open (not cancelled) settlement per co-deal."""
    found = conn.execute("SELECT id FROM settlements WHERE intro_id = ? AND status != 'cancelled'",
                         (intro["id"],)).fetchone()
    if found:
        return found[0], False
    sid = _next_id(conn, "settlements", "S")
    split = breakdown(total_paise, terms["split"]["client_broker_pct"], terms["fees"])
    try:
        conn.execute(
            "INSERT INTO settlements (id, intro_id, trigger, amount_total_paise, collected_by_broker_id, "
            "method, status, due_at, breakdown, confirmations, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'none', ?, ?, ?, '{}', ?)",
            (sid, intro["id"], trigger, total_paise, collector, status,
             _stamp(moment + timedelta(days=SETTLE_DAYS)), _canon(split), _stamp(moment)))
    except sqlite3.IntegrityError:  # the partial unique index: someone else got there first
        found = conn.execute("SELECT id FROM settlements WHERE intro_id = ? AND status != 'cancelled'",
                             (intro["id"],)).fetchone()
        return found[0], False
    append(conn, intro["id"], collector, "settlement_due" if status == "due" else "settlement_disputed",
           {"settlement_id": sid, "trigger": trigger, "amount_paise": total_paise,
            "collector": collector, "due_at": _stamp(moment + timedelta(days=SETTLE_DAYS))}, moment)
    return sid, True


def _close_deals(conn: sqlite3.Connection, intro, terms: dict, total_paise: int, moment: datetime) -> None:
    split = breakdown(total_paise, terms["split"]["client_broker_pct"], terms["fees"])
    for deal in _deal_rows(conn, intro["id"]):
        side = "client_broker" if deal["broker_id"] == intro["client_broker_id"] else "listing_broker"
        _move_deal(conn, deal, "closed", moment, earned=split[side]["share_paise"] // 100)


def _settle_with(conn: sqlite3.Connection, intro, closer: str, trigger: str, total_paise: int,
                 listing_id: str, closed_to: str, moment: datetime) -> dict:
    """The partner's client took it: settlement due + deals closed + partner told."""
    terms = _load(intro["terms"], {}) if "terms" in intro.keys() else _terms_of(conn, intro["id"])
    sid, created = _new_settlement(conn, intro, terms, trigger, closer, total_paise, moment)
    if not created:
        return {"settlement_id": sid, "created": False, "intro_id": intro["id"]}
    conn.execute("UPDATE agreements SET closure = ? WHERE intro_id = ?", (_canon({
        "state": "settled", "settlement_id": sid, "at": _stamp(moment), "by": closer,
        "listing_id": listing_id, "closed_to": closed_to, "trigger": trigger}), intro["id"]))
    append(conn, intro["id"], closer, "closed",
           {"trigger": trigger, "listing_id": listing_id, "closed_to": closed_to, "settlement_id": sid}, moment)
    _close_deals(conn, intro, terms, total_paise, moment)
    partner = _partner_of(intro, closer)
    split = breakdown(total_paise, terms["split"]["client_broker_pct"], terms["fees"])
    share = split["client_broker" if partner == intro["client_broker_id"] else "listing_broker"]["share_paise"]
    me = _plain(_party(conn, closer)["name"])
    flat, client = flat_title(terms.get("listing", {})), _plain(terms.get("client_first_name"))
    due = _day(moment + timedelta(days=SETTLE_DAYS))
    money = plans.inr(share)
    notify(conn, partner, "settlement_due", {
        "en": f"{me} closed the {flat} with {client}. Your share {money} is due by {due}.",
        "te": f"{me} {flat} ni {client} ki close chesaru. Mee share {money} {due} lopu raavali.",
        "hi": f"{me} ne {flat} {client} ke saath close kiya. Aapka share {money} {due} tak milega.",
        "kn": f"{me} {flat} annu {client} ge close maadidru. Nimma share {money} {due} olage barbeku."},
        f"#/network/deal/{intro['id']}", moment)
    return {"settlement_id": sid, "created": True, "partner_share_paise": share, "intro_id": intro["id"],
            "partner_name": _plain(_party(conn, partner)["name"]), "client_first_name": client,
            "due_at": _stamp(moment + timedelta(days=SETTLE_DAYS))}


def _closed_elsewhere(conn: sqlite3.Connection, intro, closer: str, listing_id: str, closed_to: str,
                      moment: datetime, end_now: bool) -> None:
    """Not the partner's client: no settlement; the partner may challenge within 7 days."""
    until = moment + timedelta(days=CHALLENGE_DAYS)
    conn.execute("UPDATE agreements SET closure = ? WHERE intro_id = ?", (_canon({
        "state": "elsewhere", "at": _stamp(moment), "by": closer, "listing_id": listing_id,
        "closed_to": closed_to, "challenge_until": _stamp(until)}), intro["id"]))
    append(conn, intro["id"], closer, "closed_elsewhere",
           {"listing_id": listing_id, "closed_to": closed_to, "challenge_until": _stamp(until)}, moment)
    if end_now:
        for deal in _deal_rows(conn, intro["id"]):
            _move_deal(conn, deal, "lost", moment, reason="listing closed elsewhere")
    terms = _load(intro["terms"], {})
    me = _plain(_party(conn, closer)["name"])
    flat = flat_title(terms.get("listing", {}))
    notify(conn, _partner_of(intro, closer), "closed_elsewhere", {
        "en": f"{me} says the {flat} went to another client. Think that's wrong? Challenge by {_day(until)}.",
        "te": f"{me} {flat} vere client ki icchamani chepparu. Tappu anipiste {_day(until)} lopu challenge cheyandi.",
        "hi": f"{me} kehte hain {flat} kisi aur client ko gaya. Galat lage to {_day(until)} tak challenge kijiye.",
        "kn": f"{me} {flat} bere client ge hoytu antaare. Tappu anisidre {_day(until)} olage challenge maadi."},
        f"#/network/deal/{intro['id']}", moment)


def on_listing_closed(broker_id: str, listing_id: str, closed_to: str | None,
                      intro_id: str | None = None, amount=None) -> dict | None:
    """After the listing broker closed a listing (ask_who said go ahead): apply Deal Lock."""
    moment = now()
    total = _rupees_to_paise(amount, "Commission") if amount not in (None, "") else None
    with _connect() as conn:
        rows = _locked(conn, broker_id, moment)
        conn.execute("DELETE FROM trust_pending WHERE broker_id = ?", (broker_id,))
        if not rows or closed_to not in CLOSED_TO:
            return None
        chosen = None
        if closed_to == "partner_client":
            want = (intro_id or "").strip().upper()
            chosen = next((r for r in rows if r["id"] == want), None) if want else (
                rows[0] if len(rows) == 1 else None)
        out: dict = {"settlement": None, "ended": [], "elsewhere": []}
        if chosen is not None:
            terms = _load(chosen["terms"], {})
            if total is None:
                if chosen["listing_id"] == listing_id:
                    total = _estimate_paise(terms)
                else:
                    other = network._listing(conn, listing_id, broker_id) or {}
                    total = (deals.estimate(other, 100) or 0) * 100 or _estimate_paise(terms)
            trigger = "listing_closed" if chosen["listing_id"] == listing_id else "client_closed"
            out["settlement"] = _settle_with(conn, chosen, broker_id, trigger, max(total, 100),
                                             listing_id, closed_to, moment)
        for row in rows:
            if row["listing_id"] != listing_id or (chosen is not None and row["id"] == chosen["id"]):
                continue
            _closed_elsewhere(conn, row, broker_id, listing_id, closed_to, moment,
                              end_now=chosen is not None)
            out["elsewhere"].append(row["id"])
        return out


def on_deal_closed(deal_id: str, broker_id: str, body: dict) -> dict | None:
    """A broker closed his network deal (stage -> closed): the same settlement as a listing close."""
    moment = now()
    with _connect() as conn:
        deal = conn.execute("SELECT * FROM deals WHERE id = ? AND broker_id = ?",
                            (deal_id, broker_id)).fetchone()
        if deal is None or not deal["intro_id"]:
            return None
        intro = conn.execute("SELECT i.*, a.terms, a.lock_until, a.status AS a_status, a.closure "
                             "FROM intros i JOIN agreements a ON a.intro_id = i.id WHERE i.id = ?",
                             (deal["intro_id"],)).fetchone()
        if intro is None or intro["a_status"] != "signed" or intro["closure"] is not None:
            return None  # no SafeSplit, or already closed by the other side (one settlement)
        if intro["lock_until"] and intro["lock_until"] <= _stamp(moment):
            return None  # the 90-day lock ended: nothing is owed through Cheeti
        terms = _load(intro["terms"], {})
        collector = _partner_of(intro, broker_id) if body.get("collected_by") == "partner" else broker_id
        total = None
        if body.get("commission_total") not in (None, ""):
            total = _rupees_to_paise(body["commission_total"], "Commission")
        elif body.get("commission_earned") not in (None, "") and deal["split_pct"]:
            total = _rupees_to_paise(body["commission_earned"], "Commission") * 100 // deal["split_pct"]
        total = total or _estimate_paise(terms) or 100
        return _settle_with(conn, intro, collector, "deal_closed", total, intro["listing_id"],
                            "partner_client", moment)


def on_reopened(broker_id: str, listing_id: str) -> list[dict]:
    """The tenant backed out: open settlements are cancelled; held money needs both PINs."""
    moment = now()
    notes = []
    with _connect() as conn:
        rows = conn.execute(
            "SELECT i.*, a.closure, a.terms FROM intros i JOIN agreements a ON a.intro_id = i.id "
            "WHERE i.listing_broker_id = ? AND a.closure IS NOT NULL", (broker_id,)).fetchall()
        for intro in rows:
            closure = _load(intro["closure"], {})
            if closure.get("listing_id") != listing_id:
                continue
            note = {"intro_id": intro["id"], "result": "reopened"}
            sid = closure.get("settlement_id")
            row = _settlement(conn, sid) if sid else None
            if row is not None and row["status"] in ("held",):
                split = _load(row["breakdown"], {})
                split["cancel_requested"] = True
                conn.execute("UPDATE settlements SET breakdown = ? WHERE id = ?", (_canon(split), row["id"]))
                note["result"] = "held_needs_both_pins"
                _tell_both(conn, intro, "reopened", {
                    "en": "The flat is available again, but the money is in SafeSplit: both of you confirm with your PIN to refund it.",
                    "te": "Flat malli available, kaani dabbu SafeSplit lo undi: refund ki iddaru PIN tho confirm cheyandi.",
                    "hi": "Flat phir available hai, par paisa SafeSplit mein hai: refund ke liye dono PIN se confirm karein.",
                    "kn": "Flat matte available ide, aadre duddu SafeSplit alli ide: refund ge ibbaru PIN inda confirm maadi."}, moment)
                notes.append(note)
                continue
            if row is not None and row["status"] in ("released", "settled_direct", "disputed"):
                note["result"] = "already_settled"
                _tell_both(conn, intro, "reopened", {
                    "en": "The flat is available again, but this co-deal was already settled. Sort it out between you; open a dispute if needed.",
                    "te": "Flat malli available, kaani ee co-deal already settle ayindi. Meeru matladukondi; avasaramaite dispute.",
                    "hi": "Flat phir available hai, par yeh co-deal settle ho chuki hai. Aapas mein suljhaiye; zarurat ho to dispute.",
                    "kn": "Flat matte available ide, aadre ee co-deal aagle settle aagide. Neeve maathaadkolli; beku andre dispute."}, moment)
                notes.append(note)
                continue
            if row is not None and row["status"] in PAYABLE:
                conn.execute("UPDATE settlements SET status = 'cancelled' WHERE id = ?", (row["id"],))
                append(conn, intro["id"], broker_id, "cancelled",
                       {"settlement_id": row["id"], "reason": "listing reopened"}, moment)
                note["result"] = "cancelled"
            conn.execute("UPDATE agreements SET closure = NULL WHERE intro_id = ?", (intro["id"],))
            append(conn, intro["id"], broker_id, "reopened", {"listing_id": listing_id}, moment)
            for deal in _deal_rows(conn, intro["id"]):
                if deal["stage"] in ("closed", "lost"):
                    _move_deal(conn, deal, "negotiating", moment, earned=None, reason="listing reopened")
            terms = _load(intro["terms"], {})
            flat = flat_title(terms.get("listing", {}))
            _tell_both(conn, intro, "reopened", {
                "en": f"The {flat} is available again. Nothing is owed now; the co-deal is open again.",
                "te": f"{flat} malli available. Ippudu emi ivvakkarledu; co-deal malli open.",
                "hi": f"{flat} phir available hai. Abhi kuch dena nahi; co-deal phir khuli hai.",
                "kn": f"{flat} matte available ide. Eega enu kodbekilla; co-deal matte open."}, moment)
            notes.append(note)
    return notes


def _tell_both(conn: sqlite3.Connection, row, kind: str, text: dict, moment: datetime) -> None:
    """Notify both brokers of a co-deal (`row` is an intro or a settlement row)."""
    intro_id = row["intro_id"] if "intro_id" in row.keys() else row["id"]
    for broker in (row["client_broker_id"], row["listing_broker_id"]):
        notify(conn, broker, kind, text, f"#/network/deal/{intro_id}", moment)


def challenge(viewer: str, intro_id: str, note: str = "") -> dict:
    """POST /api/trust/intros/{id}/challenge: 'my client DID take it' within 7 days."""
    moment = now()
    with _connect() as conn:
        intro = conn.execute("SELECT i.*, a.terms, a.closure FROM intros i JOIN agreements a "
                             "ON a.intro_id = i.id WHERE i.id = ?",
                             ((intro_id or "").strip().upper(),)).fetchone()
        if intro is None or _side(intro, viewer) is None:
            raise TrustError("Co-deal not found", 404)
        closure = _load(intro["closure"], {})
        if closure.get("state") != "elsewhere" or closure.get("by") == viewer:
            raise TrustError("There is nothing to challenge on this co-deal", 409)
        if _stamp(moment) > closure.get("challenge_until", ""):
            raise TrustError("The 7 days to challenge are over", 409)
        terms = _load(intro["terms"], {})
        sid, created = _new_settlement(conn, intro, terms, "manual", closure["by"],
                                       _estimate_paise(terms) or 100, moment, status="disputed")
        if not created:
            raise TrustError("A settlement already exists for this co-deal", 409)
        did = _add_dispute(conn, sid, viewer, "other", note or "My client took this flat.", moment)
        conn.execute("UPDATE agreements SET closure = ? WHERE intro_id = ?",
                     (_canon({**closure, "state": "challenged", "settlement_id": sid}), intro["id"]))
        append(conn, intro["id"], viewer, "challenged",
               {"settlement_id": sid, "dispute_id": did, "against": closure["by"]}, moment)
        flat = flat_title(terms.get("listing", {}))
        notify(conn, closure["by"], "challenged", {
            "en": f"Your partner challenged the {flat} close: they say their client took it. Answer in the dispute.",
            "te": f"Mee partner {flat} close ni challenge chesaru: vaalla client teesukunnaru antunnaru. Dispute lo javabu ivvandi.",
            "hi": f"Aapke partner ne {flat} close ko challenge kiya: unka client le gaya kehte hain. Dispute mein jawab dijiye.",
            "kn": f"Nimma partner {flat} close annu challenge maadidaare: avara client tagondru antaare. Dispute alli uttara kodi."},
            f"#/network/deal/{intro['id']}", moment)
        return settlement_view(conn, _settlement(conn, sid), viewer)


# ---------------------------------------------------------------- paying


def set_amount(viewer: str, settlement_id: str, amount_rupees) -> dict:
    """The collector enters the commission he really got (the partner can dispute it)."""
    total = _rupees_to_paise(amount_rupees, "Commission")
    moment = now()
    with _connect() as conn:
        row = _mine(conn, viewer, settlement_id)
        if row["collected_by_broker_id"] != viewer:
            raise TrustError("Only the broker who collected the commission can set it", 403)
        if row["status"] not in ("due", "overdue"):
            raise TrustError("The amount can only change while the settlement is due", 409)
        terms = _terms_of(conn, row["intro_id"])
        split = breakdown(total, _load(row["breakdown"], {}).get("split_client_pct",
                                                                 terms["split"]["client_broker_pct"]), terms["fees"])
        # a new amount needs a new order: the old one (if any) was for the old amount
        conn.execute("UPDATE settlements SET amount_total_paise = ?, breakdown = ?, provider_ref = NULL, "
                     "method = 'none' WHERE id = ?", (total, _canon(split), row["id"]))
        append(conn, row["intro_id"], viewer, "amount_set",
               {"settlement_id": row["id"], "amount_paise": total}, moment)
        flat = flat_title(terms.get("listing", {}))
        notify(conn, _partner_of(row, viewer), "amount", {
            "en": f"Commission for the {flat} entered as {plans.inr(total)}. Not right? Dispute it.",
            "te": f"{flat} commission {plans.inr(total)} ani enter chesaru. Tappaite dispute cheyandi.",
            "hi": f"{flat} ka commission {plans.inr(total)} likha gaya. Galat hai to dispute kijiye.",
            "kn": f"{flat} commission {plans.inr(total)} anta enter aagide. Tappu iddre dispute maadi."},
            f"#/network/deal/{row['intro_id']}", moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


def checkout(viewer: str, settlement_id: str) -> dict:
    """An order through app/payments.py for the whole commission -> pay_url + a share link."""
    with _connect(write=False) as conn:
        row = _mine(conn, viewer, settlement_id)
        if row["status"] not in PAYABLE or (row["status"] == "awaiting_payment" and row["method"] == "direct"):
            raise TrustError("This settlement can't be paid into SafeSplit now", 409)
        total, sid, intro_id = row["amount_total_paise"], row["id"], row["intro_id"]
        if _open_order(row) and payments.provider() == payments.RAZORPAY:  # Retry: same order
            view = settlement_view(conn, row, viewer)
            return {**view, "pay_url": view["pay_url"], "provider": payments.RAZORPAY}
    try:
        order = payments.create_order(total, "safesplit", sid, {"intro": intro_id})
    except payments.PaymentError as exc:
        raise TrustError(exc.message, exc.status) from None
    moment = now()
    with _connect() as conn:
        fresh = _settlement(conn, sid)  # F14: a double tap made two orders -> keep the first
        if fresh["paid_at"]:
            raise TrustError("This commission is already paid", 409)
        if _open_order(fresh) and fresh["provider_ref"] != order["order_ref"]:
            view = settlement_view(conn, fresh, viewer)
            return {**view, "pay_url": view["pay_url"], "provider": payments.RAZORPAY}
        # an overdue settlement stays overdue (network paused) until the money really arrives
        conn.execute("UPDATE settlements SET status = CASE status WHEN 'overdue' THEN 'overdue' "
                     "ELSE 'awaiting_payment' END, method = 'safesplit', provider = ?, provider_ref = ? "
                     "WHERE id = ?", (order["provider"], order["order_ref"], sid))
        append(conn, intro_id, viewer, "checkout",
               {"settlement_id": sid, "provider": order["provider"], "amount_paise": total}, moment)
        view = settlement_view(conn, _settlement(conn, sid), viewer)
    return {**view, "pay_url": order["pay_url"], "provider": order["provider"]}


def _open_order(row) -> dict | None:
    """Razorpay Checkout options while this settlement waits for its Razorpay payment."""
    if (row["provider"] == payments.RAZORPAY and row["provider_ref"] and row["method"] == "safesplit"
            and row["status"] in ("awaiting_payment", "overdue") and not row["paid_at"]):
        return payments.checkout_options(row["provider_ref"], row["amount_total_paise"], "safesplit")
    return None


def _payout_note(row, split: dict) -> str | None:
    """Honest words about where the payout is: never claims a bank payout that didn't happen."""
    if (row["provider"] or payments.SANDBOX) == payments.SANDBOX:
        return "Payouts: sandbox, no real money moves" if row["paid_at"] else None
    route = split.get("route") or {}
    if route.get("transfers"):
        lifted = all(not t.get("on_hold") for t in route["transfers"])
        if row["status"] == "released" and lifted:
            return "Payouts: sent to both brokers' linked accounts by Razorpay Route (test mode)"
        if route.get("problem"):
            return f"Payouts: on hold at Razorpay Route · {route['problem']}"
        return "Payouts: on hold at Razorpay Route until SafeSplit releases"
    return payments.ROUTE_OFF_NOTE if row["paid_at"] else None


def _mark_paid(conn: sqlite3.Connection, row, actor: str, moment: datetime) -> None:
    """Money arrived at the payment company: held for 72 h unless both confirm sooner."""
    terms = _terms_of(conn, row["intro_id"])
    split = breakdown(row["amount_total_paise"], _load(row["breakdown"], {}).get(
        "split_client_pct", terms["split"]["client_broker_pct"]), terms["fees"])
    release = moment + timedelta(hours=RELEASE_HOURS)
    conn.execute("UPDATE settlements SET status = 'held', paid_at = ?, release_after = ?, "
                 "breakdown = ? WHERE id = ?", (_stamp(moment), _stamp(release), _canon(split), row["id"]))
    append(conn, row["intro_id"], actor, "paid", {"settlement_id": row["id"], "provider": row["provider"],
                                                  "amount_paise": row["amount_total_paise"]}, moment)
    flat = flat_title(terms.get("listing", {}))
    money = plans.inr(row["amount_total_paise"])
    _tell_both(conn, row, "held", {
        "en": f"{money} for the {flat} is in SafeSplit. It releases on {_day(release)} unless someone disputes.",
        "te": f"{flat} {money} SafeSplit lo undi. Evaru dispute cheyakapothe {_day(release)} na release.",
        "hi": f"{flat} ke {money} SafeSplit mein hain. Koi dispute na kare to {_day(release)} ko release.",
        "kn": f"{flat} {money} SafeSplit alli ide. Yaaru dispute maadilla andre {_day(release)} ge release."}, moment)


def paid(viewer: str, settlement_id: str) -> dict:
    """Sandbox confirm (Razorpay comes later through its webhook)."""
    moment = now()
    with _connect() as conn:
        row = _mine(conn, viewer, settlement_id)
        _pay_checked(row)
        _mark_paid(conn, row, viewer, moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


def _pay_checked(row) -> None:
    if row["status"] not in ("awaiting_payment", "overdue") or row["method"] != "safesplit":
        raise TrustError("Start the payment first (Pay into SafeSplit)", 409)
    if not payments.verify(row["provider"] or "", row["provider_ref"] or ""):
        raise TrustError("This payment is not confirmed by the payment company yet", 409)


def _by_token(conn: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    for sid, intro_id in conn.execute("SELECT id, intro_id FROM settlements"):
        if hmac.compare_digest(pay_token(sid, intro_id), token or ""):
            return _settlement(conn, sid)
    return None


def public_pay(token: str) -> dict:
    """GET /pay/<token>: only 'Commission for a 2BHK in Kondapur · ₹27,000 · Cheeti SafeSplit'."""
    with _connect(write=False) as conn:
        row = _by_token(conn, token)
        if row is None:
            raise TrustError("This payment link doesn't exist", 404)
        terms = _terms_of(conn, row["intro_id"])
    flat = terms.get("listing", {})
    what = f"{flat['bhk']}BHK" if flat.get("bhk") else "flat"
    where = f" in {flat['locality']}" if flat.get("locality") else ""
    return {"line": f"Commission for a {what}{where} · {plans.inr(row['amount_total_paise'])} · Cheeti SafeSplit",
            "status": row["status"], "payable": row["status"] in PAYABLE and row["method"] != "direct",
            "paid": row["status"] in ("held", "released"),
            "sandbox": payments.provider() == payments.SANDBOX, "sandbox_note": payments.SANDBOX_NOTE,
            "badge": payments.badge(), "provider": payments.provider()}


def public_order(token: str) -> dict:
    """POST /pay/<token>/order: Razorpay Checkout options for the tenant/owner's own phone.
    Only the amount and 'Commission · Cheeti SafeSplit': no names, no ids of people."""
    with _connect(write=False) as conn:
        row = _by_token(conn, token)
        if row is None:
            raise TrustError("This payment link doesn't exist", 404)
        collector, sid, status, method = (row["collected_by_broker_id"], row["id"], row["status"], row["method"])
    if payments.provider() != payments.RAZORPAY:
        raise TrustError("RAZORPAY_KEY_ID not set", 400)
    if status in ("held", "released"):
        raise TrustError("This commission is already paid", 409)
    if status not in PAYABLE or (status == "awaiting_payment" and method == "direct"):
        raise TrustError("This payment link is closed", 409)
    got = checkout(collector, sid)
    return {"razorpay": got["razorpay"], "line": public_pay(token)["line"]}


def public_paid(token: str) -> dict:
    """POST /pay/<token>/paid: the tenant/owner paid through the link (sandbox)."""
    with _connect(write=False) as conn:
        row = _by_token(conn, token)
        if row is None:
            raise TrustError("This payment link doesn't exist", 404)
        collector, sid, status, method = (row["collected_by_broker_id"], row["id"], row["status"], row["method"])
    if payments.provider() != payments.SANDBOX:
        raise TrustError("Pay with Razorpay Checkout on this page", 409)
    if status in ("held", "released"):
        return public_pay(token)
    if status not in PAYABLE or (status == "awaiting_payment" and method == "direct"):
        raise TrustError("This payment link is closed", 409)
    if method != "safesplit":
        checkout(collector, sid)
    moment = now()
    with _connect() as conn:
        row = _settlement(conn, sid)
        _pay_checked(row)
        _mark_paid(conn, row, "payer", moment)
    return public_pay(token)


def _release(conn: sqlite3.Connection, row, moment: datetime, auto: bool) -> None:
    """Split exactly as signed: sandbox records a 'paid out' row for each broker."""
    split = _load(row["breakdown"], {})
    payouts = []
    for side, broker in (("client_broker", row["client_broker_id"]), ("listing_broker", row["listing_broker_id"])):
        net = split.get(side, {}).get("net_paise", 0)
        if (row["provider"] or payments.SANDBOX) == payments.SANDBOX:
            state = "paid out (sandbox)"
        elif (split.get("route") or {}).get("transfers"):
            state = "Razorpay Route: hold being lifted"
        else:
            state = "recorded by Cheeti (bank payout after Razorpay Route activation)"
        payouts.append({"broker_id": broker, "net_paise": net, "status": state})
    split["payouts"] = payouts
    split.pop("cancel_requested", None)
    conn.execute("UPDATE settlements SET status = 'released', released_at = ?, breakdown = ? WHERE id = ?",
                 (_stamp(moment), _canon(split), row["id"]))
    append(conn, row["intro_id"], "system" if auto else "both", "released",
           {"settlement_id": row["id"], "collector": row["collected_by_broker_id"], "auto": auto,
            "payouts": [{"broker_id": p["broker_id"], "net_paise": p["net_paise"]} for p in payouts]}, moment)
    for side, broker in (("client_broker", row["client_broker_id"]), ("listing_broker", row["listing_broker_id"])):
        money = plans.inr(split.get(side, {}).get("net_paise", 0))
        notify(conn, broker, "released", {
            "en": f"Released: you get {money} from SafeSplit.",
            "te": f"Release ayindi: SafeSplit nundi meeku {money}.",
            "hi": f"Release ho gaya: SafeSplit se aapko {money}.",
            "kn": f"Release aaytu: SafeSplit inda nimage {money}."}, f"#/network/deal/{row['intro_id']}", moment)


def _release_confirm(viewer: str, settlement_id: str, pin) -> dict:
    """POST release {pin}: both confirmed -> released at once (else 72 h after payment)."""
    with _connect(write=False) as conn:
        _mine(conn, viewer, settlement_id)
    _check_pin(viewer, pin)
    moment = now()
    with _connect() as conn:
        row = _mine(conn, viewer, settlement_id)
        if row["status"] != "held":
            raise TrustError("Only money held in SafeSplit can be released", 409)
        if _open_dispute(conn, row["id"]):
            raise TrustError("A dispute froze this money", 409)
        confirms = _load(row["confirmations"], {})
        confirms[viewer] = _stamp(moment)
        conn.execute("UPDATE settlements SET confirmations = ? WHERE id = ?", (_canon(confirms), row["id"]))
        append(conn, row["intro_id"], viewer, "release_confirmed", {"settlement_id": row["id"]}, moment)
        if all(confirms.get(b) for b in (row["client_broker_id"], row["listing_broker_id"])):
            _release(conn, _settlement(conn, row["id"]), moment, auto=False)
            _SYNC.append(row["id"])
        else:
            notify(conn, _partner_of(row, viewer), "release", {
                "en": "Your partner confirmed the SafeSplit release. Confirm too, or it releases by itself after 72 h.",
                "te": "Mee partner SafeSplit release confirm chesaru. Meeru kuda confirm cheyandi, leda 72 gantala tarvata release.",
                "hi": "Aapke partner ne SafeSplit release confirm kiya. Aap bhi kijiye, warna 72 ghante baad release.",
                "kn": "Nimma partner SafeSplit release confirm maadidaare. Neevu confirm maadi, illa andre 72 ghante nantara release."},
                f"#/network/deal/{row['intro_id']}", moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


def cancel_held(viewer: str, settlement_id: str, pin) -> dict:
    """Listing reopened while money is held: BOTH PINs -> cancelled + refund (sandbox)."""
    with _connect(write=False) as conn:
        _mine(conn, viewer, settlement_id)
    _check_pin(viewer, pin)
    moment = now()
    with _connect() as conn:
        row = _mine(conn, viewer, settlement_id)
        split = _load(row["breakdown"], {})
        if row["status"] != "held" or not split.get("cancel_requested"):
            raise TrustError("Only held money for a reopened flat can be refunded", 409)
        votes = split.setdefault("cancel_votes", {})
        votes[viewer] = _stamp(moment)
        conn.execute("UPDATE settlements SET breakdown = ? WHERE id = ?", (_canon(split), row["id"]))
        if all(votes.get(b) for b in (row["client_broker_id"], row["listing_broker_id"])):
            try:
                refund = payments.refund(row["provider"] or payments.SANDBOX, row["provider_ref"] or "",
                                         row["amount_total_paise"],
                                         payment_id=payments.payment_of(conn, row["provider_ref"] or ""))
            except payments.PaymentError as exc:
                raise TrustError(exc.message, exc.status) from None
            conn.execute("UPDATE settlements SET status = 'cancelled' WHERE id = ?", (row["id"],))
            conn.execute("UPDATE agreements SET closure = NULL WHERE intro_id = ?", (row["intro_id"],))
            append(conn, row["intro_id"], "both", "refunded",
                   {"settlement_id": row["id"], "amount_paise": row["amount_total_paise"],
                    "provider": refund["provider"]}, moment)
            for deal in _deal_rows(conn, row["intro_id"]):
                _move_deal(conn, deal, "negotiating", moment, reason="listing reopened")
            _tell_both(conn, row, "refunded", {
                "en": "Both confirmed: the SafeSplit money is refunded. The co-deal is open again.",
                "te": "Iddaru confirm chesaru: SafeSplit dabbu refund. Co-deal malli open.",
                "hi": "Dono ne confirm kiya: SafeSplit ka paisa refund. Co-deal phir khuli.",
                "kn": "Ibbaru confirm maadidri: SafeSplit duddu refund. Co-deal matte open."}, moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


# ---------------------------------------------------------------- the cash path


def direct(viewer: str, settlement_id: str, amount_rupees) -> dict:
    """'I paid my partner ₹X' (cash/UPI outside Cheeti): waits for the partner's PIN."""
    amount = _rupees_to_paise(amount_rupees, "Amount")
    moment = now()
    with _connect() as conn:
        row = _mine(conn, viewer, settlement_id)
        if row["collected_by_broker_id"] != viewer:
            raise TrustError("Only the broker who collected the commission records this", 403)
        if row["status"] not in ("due", "overdue") and not (
                row["status"] == "awaiting_payment" and row["method"] == "safesplit"):
            raise TrustError("This settlement can't be paid directly now", 409)
        split = _load(row["breakdown"], {})
        split["direct"] = {"amount_paise": amount, "at": _stamp(moment)}
        conn.execute("UPDATE settlements SET status = 'awaiting_payment', method = 'direct', "
                     "breakdown = ? WHERE id = ?", (_canon(split), row["id"]))
        append(conn, row["intro_id"], viewer, "direct_paid_claimed",
               {"settlement_id": row["id"], "amount_paise": amount}, moment)
        me = _plain(_party(conn, viewer)["name"])
        money = plans.inr(amount)
        notify(conn, _partner_of(row, viewer), "direct", {
            "en": f"{me} says they paid you {money} directly. Confirm with your PIN, or deny it.",
            "te": f"{me} meeku {money} direct ga icchamani chepparu. PIN tho confirm cheyandi, leda deny.",
            "hi": f"{me} kehte hain unhone aapko {money} seedha diye. PIN se confirm kijiye, ya deny.",
            "kn": f"{me} nimage {money} direct aagi kottiddaare antaare. PIN inda confirm maadi, athava deny."},
            f"#/network/deal/{row['intro_id']}", moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


def _direct_open(conn: sqlite3.Connection, viewer: str, settlement_id: str):
    row = _mine(conn, viewer, settlement_id)
    if row["collected_by_broker_id"] == viewer:
        raise TrustError("Your partner confirms this, not you", 403)
    if row["status"] != "awaiting_payment" or row["method"] != "direct":
        raise TrustError("There is no direct payment to confirm", 409)
    return row


def direct_confirm(viewer: str, settlement_id: str, pin) -> dict:
    with _connect(write=False) as conn:
        _direct_open(conn, viewer, settlement_id)
    _check_pin(viewer, pin)
    moment = now()
    with _connect() as conn:
        row = _direct_open(conn, viewer, settlement_id)
        conn.execute("UPDATE settlements SET status = 'settled_direct', released_at = ? WHERE id = ?",
                     (_stamp(moment), row["id"]))
        amount = _load(row["breakdown"], {}).get("direct", {}).get("amount_paise", 0)
        append(conn, row["intro_id"], viewer, "settled_direct",
               {"settlement_id": row["id"], "collector": row["collected_by_broker_id"],
                "amount_paise": amount}, moment)
        notify(conn, row["collected_by_broker_id"], "settled", {
            "en": f"Your partner confirmed they got {plans.inr(amount)}. Settled. Thank you!",
            "te": f"Mee partner {plans.inr(amount)} vachindani confirm chesaru. Settle ayindi!",
            "hi": f"Aapke partner ne {plans.inr(amount)} milne ki pushti ki. Settle ho gaya!",
            "kn": f"Nimma partner {plans.inr(amount)} bantu anta confirm maadidaare. Settle aaytu!"},
            f"#/network/deal/{row['intro_id']}", moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


def direct_deny(viewer: str, settlement_id: str, note: str = "") -> dict:
    moment = now()
    with _connect() as conn:
        row = _direct_open(conn, viewer, settlement_id)
        _freeze(conn, row, viewer, "not_paid", note or "I did not get this money.", moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


# ---------------------------------------------------------------- disputes


def _add_dispute(conn: sqlite3.Connection, settlement_id: str, by: str, reason: str, note: str,
                 moment: datetime) -> str:
    did = _next_id(conn, "disputes", "DS")
    conn.execute("INSERT INTO disputes (id, settlement_id, opened_by, reason, note, status, "
                 "resolution, opened_at) VALUES (?, ?, ?, ?, ?, 'open', ?, ?)",
                 (did, settlement_id, by, reason, (note or "")[:NOTE_MAX] or None,
                  _canon({"proposals": []}), _stamp(moment)))
    row = _settlement(conn, settlement_id)
    append(conn, row["intro_id"], by, "dispute_opened",
           {"settlement_id": settlement_id, "dispute_id": did, "reason": reason,
            "against": _partner_of(row, by)}, moment)
    return did


def _freeze(conn: sqlite3.Connection, row, by: str, reason: str, note: str, moment: datetime) -> str:
    split = _load(row["breakdown"], {})
    split["before_dispute"] = row["status"]
    conn.execute("UPDATE settlements SET status = 'disputed', breakdown = ? WHERE id = ?",
                 (_canon(split), row["id"]))
    did = _add_dispute(conn, row["id"], by, reason, note, moment)
    terms = _terms_of(conn, row["intro_id"])
    flat = flat_title(terms.get("listing", {}))
    notify(conn, _partner_of(row, by), "dispute", {
        "en": f"Your partner opened a dispute on the {flat} settlement. The money is frozen until you agree.",
        "te": f"Mee partner {flat} settlement meeda dispute open chesaru. Meeru agree ayye varaku dabbu frozen.",
        "hi": f"Aapke partner ne {flat} settlement par dispute khola. Sehmati tak paisa frozen.",
        "kn": f"Nimma partner {flat} settlement mele dispute open maadidaare. Neevu agree aagovaregu duddu frozen."},
        f"#/network/deal/{row['intro_id']}", moment)
    return did


def open_dispute(viewer: str, settlement_id: str, reason: str, note: str = "") -> dict:
    """Either party, before release: status disputed, money frozen."""
    if reason not in REASONS:
        raise TrustError("Reason must be wrong_amount, not_paid, deal_not_closed or other")
    moment = now()
    with _connect() as conn:
        row = _mine(conn, viewer, settlement_id)
        if row["status"] not in BEFORE_RELEASE:
            raise TrustError(f"This settlement is {STATUS_LABEL.get(row['status'], row['status']).lower()}: "
                             "it can't be disputed now", 409)
        _freeze(conn, row, viewer, reason, note, moment)
        return settlement_view(conn, _settlement(conn, row["id"]), viewer)


def _dispute(conn: sqlite3.Connection, viewer: str, dispute_id: str):
    row = conn.execute("SELECT * FROM disputes WHERE id = ?", ((dispute_id or "").strip().upper(),)).fetchone()
    if row is None:
        raise TrustError("Dispute not found", 404)
    settlement = _mine(conn, viewer, row["settlement_id"])  # 404 for anyone else
    if row["status"] != "open":
        raise TrustError("This dispute is already resolved", 409)
    return row, settlement


def propose(viewer: str, dispute_id: str, split_client_pct=None, amount_rupees=None) -> dict:
    """A fix on the table: a new split and/or a new total. The other side agrees with a PIN."""
    if split_client_pct in (None, "") and amount_rupees in (None, ""):
        raise TrustError("Propose split_client_pct or amount_rupees")
    proposal: dict = {"by": viewer, "at": _stamp(now())}
    if split_client_pct not in (None, ""):
        try:
            split = int(split_client_pct)
        except (TypeError, ValueError, OverflowError):
            raise TrustError("Split must be a percentage like 50") from None
        if not 0 <= split <= 100:
            raise TrustError("Split must be between 0 and 100")
        proposal["split_client_pct"] = split
    if amount_rupees not in (None, ""):
        proposal["amount_paise"] = _rupees_to_paise(amount_rupees, "Amount")
    moment = now()
    with _connect() as conn:
        row, settlement = _dispute(conn, viewer, dispute_id)
        resolution = _load(row["resolution"], {"proposals": []})
        resolution.setdefault("proposals", []).append(proposal)
        conn.execute("UPDATE disputes SET resolution = ? WHERE id = ?", (_canon(resolution), row["id"]))
        append(conn, settlement["intro_id"], viewer, "dispute_proposal",
               {"dispute_id": row["id"], **{k: v for k, v in proposal.items() if k not in ("by", "at")}}, moment)
        notify(conn, _partner_of(settlement, viewer), "proposal", {
            "en": "Your partner proposed a fix for the dispute. Agree with your PIN, or propose another.",
            "te": "Mee partner dispute ki oka parishkaram cheppaaru. PIN tho agree cheyandi, leda inkoti cheppandi.",
            "hi": "Aapke partner ne dispute ka hal rakha. PIN se agree kijiye, ya doosra rakhiye.",
            "kn": "Nimma partner dispute ge ondu parihaara helidaare. PIN inda agree maadi, athava innondu heli."},
            f"#/network/deal/{settlement['intro_id']}", moment)
        return settlement_view(conn, _settlement(conn, settlement["id"]), viewer)


def _agree(viewer: str, dispute_id: str, pin) -> dict:
    """The other side's proposal, agreed with my PIN -> resolved; paid money is released."""
    with _connect(write=False) as conn:
        _dispute(conn, viewer, dispute_id)
    _check_pin(viewer, pin)
    moment = now()
    with _connect() as conn:
        row, settlement = _dispute(conn, viewer, dispute_id)
        resolution = _load(row["resolution"], {"proposals": []})
        proposals = resolution.get("proposals", [])
        if not proposals or proposals[-1]["by"] == viewer:
            raise TrustError("Wait for your partner's proposal, or propose one yourself", 409)
        final = proposals[-1]
        against = sorted({p["by"] for p in proposals if p["by"] != final["by"]})
        resolution.update(final=final, agreed_by=viewer, against=against)
        conn.execute("UPDATE disputes SET status = 'resolved', resolution = ?, resolved_at = ? WHERE id = ?",
                     (_canon(resolution), _stamp(moment), row["id"]))
        terms = _terms_of(conn, settlement["intro_id"])
        total, split_pct = _proposal_split(conn, settlement, final)
        split = breakdown(total, split_pct, terms["fees"])
        append(conn, settlement["intro_id"], viewer, "dispute_resolved",
               {"dispute_id": row["id"], "settlement_id": settlement["id"], "against": against,
                "split_client_pct": split_pct, "amount_paise": total}, moment)
        if settlement["paid_at"]:
            conn.execute("UPDATE settlements SET amount_total_paise = ?, breakdown = ?, status = 'held' "
                         "WHERE id = ?", (total, _canon(split), settlement["id"]))
            _release(conn, _settlement(conn, settlement["id"]), moment, auto=False)
            _SYNC.append(settlement["id"])
        else:
            conn.execute("UPDATE settlements SET amount_total_paise = ?, breakdown = ?, status = 'due', "
                         "method = 'none', due_at = ? WHERE id = ?",
                         (total, _canon(split), _stamp(moment + timedelta(days=SETTLE_DAYS)), settlement["id"]))
            _tell_both(conn, settlement, "resolved", {
                "en": f"Dispute resolved: {plans.inr(total)} at {split_pct}/{100 - split_pct}. Settle within {SETTLE_DAYS} days.",
                "te": f"Dispute parishkaram: {plans.inr(total)}, {split_pct}/{100 - split_pct}. {SETTLE_DAYS} rojullo settle cheyandi.",
                "hi": f"Dispute suljha: {plans.inr(total)}, {split_pct}/{100 - split_pct}. {SETTLE_DAYS} din mein settle kijiye.",
                "kn": f"Dispute parihaara: {plans.inr(total)}, {split_pct}/{100 - split_pct}. {SETTLE_DAYS} dinadalli settle maadi."},
                moment)
        return settlement_view(conn, _settlement(conn, settlement["id"]), viewer)


def evidence(viewer: str, settlement_id: str) -> dict:
    """The evidence pack: agreement + hash + signatures, offers, the close event, payments, ledger."""
    tick()
    with _connect(write=False) as conn:
        row = _mine(conn, viewer, settlement_id)
        agreement = _agreement_for_intro(conn, row["intro_id"])
        intro = network._load_intro(conn, row["intro_id"])
        ledger = _ledger_rows(conn, row["intro_id"])
        disputes = conn.execute("SELECT * FROM disputes WHERE settlement_id = ? ORDER BY id",
                                (row["id"],)).fetchall()
        view = settlement_view(conn, row, viewer)
        chain = _verify(conn, row["intro_id"])
    terms = _load(agreement["terms"], {}) if agreement else {}
    money_events = ("checkout", "paid", "released", "refunded", "direct_paid_claimed", "settled_direct",
                    "amount_set", "release_confirmed")
    return {
        "agreement": {"id": agreement["id"], "terms": terms, "terms_hash": agreement["terms_hash"],
                      "hash_ok": terms_hash(terms) == agreement["terms_hash"],
                      "redacted": bool(terms.get("redacted")),
                      "client_signed_at": agreement["client_signed_at"],
                      "listing_signed_at": agreement["listing_signed_at"],
                      "lock_until": agreement["lock_until"]} if agreement else None,
        "offers": network._offers(intro) if intro else [],
        "close_event": next((e for e in ledger if e["event"] in ("closed", "closed_elsewhere")), None),
        "closure": _load(agreement["closure"], None) if agreement else None,
        "settlement": view,
        "payments": [e for e in ledger if e["event"] in money_events],
        "disputes": [_dispute_view(d, viewer) for d in disputes],
        "ledger": ledger, "chain": chain,
    }


# ---------------------------------------------------------------- time passing (tick)


def _tick(moment: datetime | None = None) -> dict:
    """Overdue after 7 days; auto-release 72 h after payment (no open dispute); a co-deal
    closed elsewhere ends cleanly when nobody challenged in 7 days. Runs on trust reads."""
    moment = moment or now()
    at = _stamp(moment)
    with _connect(write=False) as conn:
        late = conn.execute("SELECT 1 FROM settlements WHERE due_at < ? AND (status = 'due' OR "
                            "(status = 'awaiting_payment' AND method = 'safesplit')) LIMIT 1", (at,)).fetchone()
        ripe = conn.execute("SELECT 1 FROM settlements WHERE status = 'held' AND release_after <= ? "
                            "LIMIT 1", (at,)).fetchone()
        ending = conn.execute("SELECT 1 FROM agreements WHERE closure LIKE '%\"state\":\"elsewhere\"%' "
                              "LIMIT 1").fetchone()
    done = {"overdue": 0, "released": 0, "ended": 0}
    if not (late or ripe or ending):
        return done
    with _connect() as conn:
        rows = conn.execute("SELECT id FROM settlements WHERE due_at < ? AND (status = 'due' OR "
                            "(status = 'awaiting_payment' AND method = 'safesplit'))", (at,)).fetchall()
        for (sid,) in rows:
            row = _settlement(conn, sid)
            conn.execute("UPDATE settlements SET status = 'overdue' WHERE id = ?", (sid,))
            append(conn, row["intro_id"], "system", "overdue",
                   {"settlement_id": sid, "collector": row["collected_by_broker_id"]}, moment)
            share = _load(row["breakdown"], {})
            partner = _partner_of(row, row["collected_by_broker_id"])
            side = "client_broker" if partner == row["client_broker_id"] else "listing_broker"
            money = plans.inr(share.get(side, {}).get("share_paise", 0))
            notify(conn, row["collected_by_broker_id"], "overdue", {
                "en": f"Overdue: settle {money} with your partner. Your network access is paused until then.",
                "te": f"Overdue: partner ki {money} settle cheyandi. Appati varaku mee network pause.",
                "hi": f"Overdue: partner ko {money} dijiye. Tab tak aapka network pause hai.",
                "kn": f"Overdue: partner ge {money} settle maadi. Alliyavaregu nimma network pause."},
                f"#/network/deal/{row['intro_id']}", moment)
            notify(conn, partner, "overdue", {
                "en": f"Your share {money} is overdue. Their network access is paused until they pay.",
                "te": f"Mee share {money} overdue. Vaallu ichhe varaku vaalla network pause.",
                "hi": f"Aapka share {money} overdue hai. Dene tak unka network pause hai.",
                "kn": f"Nimma share {money} overdue. Avaru kodovaregu avara network pause."},
                f"#/network/deal/{row['intro_id']}", moment)
            done["overdue"] += 1
        for (sid,) in conn.execute("SELECT id FROM settlements WHERE status = 'held' AND "
                                   "release_after <= ?", (at,)).fetchall():
            if _open_dispute(conn, sid):
                continue
            _release(conn, _settlement(conn, sid), moment, auto=True)
            _SYNC.append(sid)
            done["released"] += 1
        for row in conn.execute("SELECT a.intro_id, a.closure, i.client_broker_id, i.listing_broker_id "
                                "FROM agreements a JOIN intros i ON i.id = a.intro_id "
                                "WHERE a.closure IS NOT NULL").fetchall():
            closure = _load(row["closure"], {})
            if closure.get("state") != "elsewhere" or closure.get("challenge_until", "") > at:
                continue
            conn.execute("UPDATE agreements SET closure = ? WHERE intro_id = ?",
                         (_canon({**closure, "state": "ended"}), row["intro_id"]))
            for deal in _deal_rows(conn, row["intro_id"]):
                if deal["stage"] != "lost":
                    _move_deal(conn, deal, "lost", moment, reason="closed elsewhere")
            append(conn, row["intro_id"], "system", "codeal_ended",
                   {"reason": "closed elsewhere", "owed_paise": 0}, moment)
            done["ended"] += 1
    return done


# ---------------------------------------------------------------- trust score + network pause


def score_in(conn: sqlite3.Connection, broker_id: str) -> dict:
    """The one trust score (F18 trust_score.trust_card): old fields + level, reasons, factors."""
    return trust_score.card_in(conn, broker_id, now())


def chips_in(conn: sqlite3.Connection, brokers) -> dict[str, dict]:
    """{broker_id: {trust_band, settled_count, trust}} for blind cards (never a name or id in it).

    `trust` is the F18 Trust card: level, score (none when new), reasons, factors."""
    cards = trust_score.cards_in(conn, brokers, now())
    return {broker: {"trust_band": card["band"], "settled_count": card["settled_count"],
                     "trust": trust_score.public(card)} for broker, card in cards.items()}


def trust_question(text: str, broker_id: str) -> dict | None:
    """'trust enta?' / 'trust kitna hai?' / "what's his trust?" -> the other broker's card, spoken."""
    if not trust_score.is_question(text):
        return None
    with _connect(write=False) as conn:
        return trust_score.answer(text, broker_id, conn, now())


def get_filter(broker_id: str) -> dict:
    """GET /api/trust/filter: {min_trust (None = off), options}."""
    with _connect(write=False) as conn:
        return {"min_trust": trust_score.min_trust(conn, broker_id),
                "options": list(trust_score.FILTER_OPTIONS)}


def set_filter(broker_id: str, value) -> dict:
    """PUT /api/trust/filter {min_trust}: None/0 = off, else 55 / 70 / 85."""
    if value in (None, "", 0, "0", "off"):
        value = None
    else:
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = -1
        if value not in trust_score.FILTER_OPTIONS:
            raise TrustError("Pick Off, 55, 70 or 85")
    with _connect() as conn:
        conn.execute("UPDATE brokers SET min_trust = ? WHERE id = ?", (value, broker_id))
    return get_filter(broker_id)


def paused_ids(conn: sqlite3.Connection) -> set[str]:
    """Brokers with an overdue settlement they collected: their network is paused."""
    return {row[0] for row in conn.execute(
        "SELECT DISTINCT collected_by_broker_id FROM settlements WHERE status = 'overdue'")}


def pause_state(broker_id: str) -> dict | None:
    """None, or {settlement_id, amount, say} when this broker's network is paused."""
    tick()
    with _connect(write=False) as conn:
        row = conn.execute("SELECT id FROM settlements WHERE collected_by_broker_id = ? AND "
                           "status = 'overdue' ORDER BY id LIMIT 1", (broker_id,)).fetchone()
        if row is None:
            return None
        view = settlement_view(conn, _settlement(conn, row[0]), broker_id)
    money = view["partner_share"]
    return {"settlement_id": view["id"], "intro_id": view["intro_id"], "amount": money,
            "say": {"en": f"Settle {money} with your partner to unpause the network.",
                    "te": f"Network malli on avvadaniki partner ki {money} settle cheyandi.",
                    "hi": f"Network chalu karne ke liye partner ko {money} settle kijiye.",
                    "kn": f"Network matte on aagalu partner ge {money} settle maadi."}}


def _my_settlements(conn: sqlite3.Connection, viewer: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT s.*, i.client_broker_id, i.listing_broker_id, i.listing_id FROM "
                        "settlements s JOIN intros i ON i.id = s.intro_id WHERE i.client_broker_id = ? "
                        "OR i.listing_broker_id = ? ORDER BY s.id DESC", (viewer, viewer)).fetchall()


def summary_counts(viewer: str) -> dict:
    """For GET /api/network/summary: settlements_due, held_paise, disputes_open, unread."""
    with _connect(write=False) as conn:
        rows = _my_settlements(conn, viewer)
        unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE broker_id = ? AND read = 0",
                              (viewer,)).fetchone()[0]
        held = 0
        for row in rows:
            if row["status"] == "held":
                side = "client_broker" if _side(row, viewer) == "client" else "listing_broker"
                held += _load(row["breakdown"], {}).get(side, {}).get("net_paise", 0)
    return {"settlements_due": sum(1 for r in rows if r["status"] in ("due", "overdue")
                                   and r["collected_by_broker_id"] == viewer),
            "held_paise": held, "disputes_open": sum(1 for r in rows if r["status"] == "disputed"),
            "unread_notifications": unread}


def me(viewer: str) -> dict:
    """GET /api/trust/me: score, band, settled count, overdue list, settlements, notifications."""
    tick()
    with _connect(write=False) as conn:
        score = score_in(conn, viewer)
        views = [settlement_view(conn, row, viewer) for row in _my_settlements(conn, viewer)]
        unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE broker_id = ? AND read = 0",
                              (viewer,)).fetchone()[0]
        drafts = conn.execute("SELECT a.id, a.intro_id FROM agreements a JOIN intros i ON i.id = a.intro_id "
                              "WHERE a.status = 'draft' AND ((i.client_broker_id = ? AND a.client_signed_at "
                              "IS NULL) OR (i.listing_broker_id = ? AND a.listing_signed_at IS NULL))",
                              (viewer, viewer)).fetchall()
    return {**score, "card": trust_score.public(score), "paused": pause_state(viewer),
            "overdue": [v for v in views if v["status"] == "overdue" and v["i_collect"]],
            "settlements": views,
            "open": [v for v in views if v["status"] not in ("released", "settled_direct", "cancelled")],
            "history": [v for v in views if v["status"] in ("released", "settled_direct", "cancelled")],
            "disputes_open": [v for v in views if v["status"] == "disputed"],
            "to_sign": [{"agreement_id": r[0], "intro_id": r[1]} for r in drafts],
            "notifications": notifications(viewer), "unread_notifications": unread,
            "payments": payments.mode()}


# ---------------------------------------------------------------- one co-deal (the timeline page)


def codeal(viewer: str, intro_id: str, language: str | None = None) -> dict:
    """GET /api/trust/codeals/{id}: 5 steps, my one next button, my net in big numbers."""
    tick()
    with _connect(write=False) as conn:
        row = _agreement_for_intro(conn, intro_id)
        if row is None or _side(row, viewer) is None:
            raise TrustError("Co-deal not found", 404)
        agreement = agreement_view(row, viewer, language)
        found = conn.execute("SELECT id FROM settlements WHERE intro_id = ? ORDER BY "
                             "(status = 'cancelled'), id DESC LIMIT 1", (row["intro_id"],)).fetchone()
        settlement = settlement_view(conn, _settlement(conn, found[0]), viewer) if found else None
        deal = conn.execute("SELECT id, stage FROM deals WHERE intro_id = ? AND broker_id = ?",
                            (row["intro_id"], viewer)).fetchone()
        verify = _verify(conn, row["intro_id"])
    closure = _load(row["closure"], None)
    terms = agreement["terms"]
    side_key = "client_broker" if agreement["side"] == "client" else "listing_broker"
    live = settlement and settlement["status"] != "cancelled"
    status = settlement["status"] if live else None
    if live:
        net = settlement["my"]["net_paise"]
    else:
        est = breakdown(_estimate_paise(terms), terms["split"]["client_broker_pct"], terms["fees"])
        net = est[side_key]["net_paise"]
    steps = [
        {"key": "agreed", "label": "Agreed split", "done": True},
        {"key": "signed", "label": "Signed by both", "done": agreement["status"] == "signed"},
        {"key": "closed", "label": "Deal closed", "done": bool(live)},
        {"key": "held", "label": "Money in SafeSplit",
         "done": status in ("held", "released", "settled_direct") or bool(settlement and settlement["paid_at"])},
        {"key": "released", "label": "Released", "done": status in SETTLED},
    ]
    nxt = None
    if agreement["status"] == "draft":
        nxt = {"action": "sign", "label": "Sign with PIN"} if not agreement["i_signed"] else \
            {"action": "wait", "label": "Waiting for your partner to sign"}
    elif live:
        nxt = settlement["next"]
    elif closure and closure.get("state") == "elsewhere" and closure.get("by") != viewer:
        nxt = {"action": "challenge", "label": "Challenge", "until": closure.get("challenge_until")}
    return {"intro_id": row["intro_id"], "side": agreement["side"], "agreement": agreement,
            "settlement": settlement, "closure": closure, "steps": steps, "next": nxt,
            "my_net_paise": net, "my_net": plans.inr(net), "net_is_estimate": not live,
            "deal": {"id": deal["id"], "stage": deal["stage"]} if deal else None,
            "title": flat_title(terms.get("listing", {})), "partner_name": agreement["partner_name"],
            "client_first_name": terms.get("client_first_name"), "chain": verify,
            "review_note": REVIEW_NOTE}


def codeal_brief(conn: sqlite3.Connection, intro_id: str, viewer: str) -> dict | None:
    """For network.active cards: agreement + settlement state in one line."""
    row = _agreement_for_intro(conn, intro_id)
    if row is None:
        return None
    side = _side(row, viewer)
    mine = row["client_signed_at"] if side == "client" else row["listing_signed_at"]
    found = conn.execute("SELECT status FROM settlements WHERE intro_id = ? AND status != 'cancelled'",
                         (intro_id,)).fetchone()
    return {"agreement_id": row["id"], "agreement_status": row["status"], "i_signed": bool(mine),
            "settlement_status": found[0] if found else None, "link": f"#/network/deal/{intro_id}"}


# ---------------------------------------------------------------- privacy + demo reset


def keep_records(conn: sqlite3.Connection, broker_id: str) -> None:
    """'Delete everything' keeps the agreements, settlements and ledger the OTHER broker needs
    as proof, with this broker's name replaced by 'Deleted broker' (legal-record exception)."""
    rows = conn.execute("SELECT a.id, a.terms FROM agreements a JOIN intros i ON i.id = a.intro_id "
                        "WHERE i.client_broker_id = ? OR i.listing_broker_id = ?",
                        (broker_id, broker_id)).fetchall()
    for agreement_id, text in rows:
        terms = _load(text, {})
        for party in terms.get("parties", {}).values():
            if party.get("id") == broker_id:
                party.update(name=DELETED, city="")
        terms["text"] = _lines(terms)
        terms["redacted"] = {"at": _stamp(now()),
                             "note": "A party deleted their account; the hash is of the original terms."}
        conn.execute("UPDATE agreements SET terms = ? WHERE id = ?", (_canon(terms), agreement_id))


def forget_intros(conn: sqlite3.Connection, intro_ids: list[str]) -> None:
    """Demo reset: its co-deals' agreements, settlements and disputes go (the ledger stays,
    append-only; a score only counts ledger rows of agreements that still exist)."""
    for intro_id in intro_ids:
        sids = [r[0] for r in conn.execute("SELECT id FROM settlements WHERE intro_id = ?", (intro_id,))]
        for sid in sids:
            conn.execute("DELETE FROM disputes WHERE settlement_id = ?", (sid,))
        conn.execute("DELETE FROM settlements WHERE intro_id = ?", (intro_id,))
        conn.execute("DELETE FROM agreements WHERE intro_id = ?", (intro_id,))
        conn.execute("DELETE FROM notifications WHERE link = ?", (f"#/network/deal/{intro_id}",))


# ---------------------------------------------------------------- voice


OWN_RE = re.compile(r"\b(?:naa|na|nā|my|mera|meri|mere|apna|apne|own|maa|mee|mine)\s+(?:own\s+)?clients?\b|"
                    r"\bown\s+client\b|\bmy\s+client\b")
OTHER_RE = re.compile(r"\b(?:someone\s+else|somebody\s+else|someone|vere\s+(?:valla|vallaki|evarikaina|"
                      r"vyakti)|verevallaki|kisi\s+aur|kisi\s+or|dusre|doosre|outside|bayati|other)\b")
PARTNER_RE = re.compile(r"\bpartner(?:'s)?\s+client\b|\bpartner\s+ki\b|\btheir\s+client\b")
DIRECT_RE = re.compile(r"\b(?:paid|pay\s+chesa\w*|pampinch\w*|pampa\w*|icch\w*|ichch\w*|iche\w*|"
                       r"de\s+di(?:ye|ya|a)|diye|diya|bhej\s+di(?:ye|ya)|transfer\w*|sent)\b")
WHO_RE = re.compile(r"\b(?:partner|share|brokerage|commission)\b")


def _pending(conn: sqlite3.Connection, broker_id: str, moment: datetime) -> sqlite3.Row | None:
    row = conn.execute("SELECT * FROM trust_pending WHERE broker_id = ?", (broker_id,)).fetchone()
    if row is None:
        return None
    asked = _time(row["asked_at"])
    if asked is None or moment - asked > timedelta(minutes=PENDING_MINUTES):
        return None
    return row


def _answer(text: str, rows: list[sqlite3.Row]) -> tuple[str, str | None] | None:
    """('partner_client', 'N001') / ('own_client', None) / ('other', None) from 'Priya ki'."""
    low = text.lower()
    words = set(re.findall(r"[a-z]+", low))
    for row in rows:
        name, _ = _client_label(row)
        if name.lower() in words:
            return "partner_client", row["id"]
    if OWN_RE.search(low):
        return "own_client", None
    if PARTNER_RE.search(low) and len({r["id"] for r in rows}) == 1:
        return "partner_client", rows[0]["id"]
    if OTHER_RE.search(low):
        return "other", None
    return None


def answer_in(text: str, broker_id: str) -> tuple[str, str | None] | None:
    """The answer said in the SAME sentence ('Kondapur 2BHK rented Priya ki'), if any."""
    with _connect(write=False) as conn:
        rows = _locked(conn, broker_id, now())
    return _answer(text, rows) if rows else None


def _amount_said(text: str) -> int | None:
    from app.parse import normalise, tokenize

    values = [t.value for t in tokenize(normalise(text)) if t.is_num and t.value >= 100]
    return int(values[0]) if values else None


def voice(text: str, broker_id: str) -> dict | None:
    """/api/command after the deal intents: the answer to 'who took it?' ('Priya ki',
    'naa client ki'), or the cash path ('I paid my partner 13500'). None if neither."""
    from app import commands

    moment = now()
    with _connect(write=False) as conn:
        pend = _pending(conn, broker_id, moment)
        rows = _locked(conn, broker_id, moment) if pend else []
    short = len(re.findall(r"[a-z]+", text.lower())) <= ANSWER_MAX_WORDS
    if pend and rows and short and commands.intent(text) == "amended":
        got = _answer(text, rows)  # 'Priya ki' / 'naa client ki' (a whole sentence is a new command)
        if got:
            out = commands.close_listing(pend["listing_id"], broker_id, closed_to=got[0],
                                         intro_id=got[1], language=pend["language"])
            out["language"] = pend["language"]
            return out
    low = text.lower()
    if DIRECT_RE.search(low) and (WHO_RE.search(low) or _partner_named(low, broker_id)):
        amount = _amount_said(text)
        if amount:
            return _voice_direct(text, broker_id, amount)
    return None


def _partner_named(low: str, broker_id: str) -> bool:
    with _connect(write=False) as conn:
        for row in _my_settlements(conn, broker_id):
            if row["collected_by_broker_id"] != broker_id:
                continue
            name = _plain(_party(conn, _partner_of(row, broker_id))["name"]).lower()
            if name and name in low:
                return True
    return False


def _voice_direct(text: str, broker_id: str, amount: int) -> dict:
    language = deals.language_of(text)
    low = text.lower()
    with _connect(write=False) as conn:
        open_rows = [r for r in _my_settlements(conn, broker_id)
                     if r["collected_by_broker_id"] == broker_id and (r["status"] in ("due", "overdue") or (
                         r["status"] == "awaiting_payment" and r["method"] == "safesplit"))]
        named = [r for r in open_rows
                 if _plain(_party(conn, _partner_of(r, broker_id))["name"]).lower() in low]
        views = [settlement_view(conn, r, broker_id) for r in (named or open_rows)]
    base = {"kind": "settlement", "listing": None, "changes": [], "language": language, "options": []}
    if not views:
        return {**base, "action": "not_found", "say": {
            "en": "You have no settlement to pay right now.",
            "te": "Ippudu meeru settle cheyyalsindi emi ledu.",
            "hi": "Abhi aapka koi settlement baaki nahi hai.",
            "kn": "Eega neevu settle maadbekaadaddu enu illa."}}
    if len(views) > 1:
        options = [{"id": v["id"], "title": f"{v['title']} · {v['partner_name']}"} for v in views[:3]]
        names = " or ".join(f"{o['id']} ({o['title']})" for o in options)
        return {**base, "action": "ask", "options": options, "say": {
            "en": f"Which settlement? {names}?", "te": f"Ye settlement Anna? {names}?",
            "hi": f"Kaun sa settlement? {names}?",
            "kn": f"Yaava settlement guru? {names}?"}}
    view = direct(broker_id, views[0]["id"], amount)
    money = plans.inr(amount * 100)
    partner = _plain(view["partner_name"])
    return {**base, "action": "direct_recorded", "settlement": view, "say": {
        "en": f"Noted: you paid {partner} {money}. They'll confirm with their PIN.",
        "te": f"Sare Anna, {partner} ki {money} icchinattu record chesanu. Vaallu PIN tho confirm chestaru.",
        "hi": f"Theek hai, {partner} ko {money} diye — record kiya. Woh PIN se confirm karenge.",
        "kn": f"Sari guru, {partner} ge {money} kottiddu record maadide. Avaru PIN inda confirm maadtaare."}}



# ---------------------------------------------------------------- real payments (F09D)


def release(viewer: str, settlement_id: str, pin) -> dict:
    """POST release {pin}: both confirmed -> released at once (else 72 h after payment)."""
    view = _release_confirm(viewer, settlement_id, pin)
    _flush_sync()
    return view


def agree(viewer: str, dispute_id: str, pin) -> dict:
    """Agree to the partner's proposal: paid money releases with the new split."""
    view = _agree(viewer, dispute_id, pin)
    _flush_sync()
    return view


def tick(moment: datetime | None = None) -> dict:
    """Overdue, auto-release after 72 h, end unchallenged 'elsewhere' closes (then Route holds)."""
    done = _tick(moment)
    _flush_sync()
    return done


def owner_of_order(order_id: str) -> str | None:
    """The settlement that ordered this Razorpay order (None if it isn't SafeSplit's)."""
    with _connect(write=False) as conn:
        row = conn.execute("SELECT id FROM settlements WHERE provider = ? AND provider_ref = ?",
                           (payments.RAZORPAY, order_id)).fetchone()
    return row[0] if row else None


def paid_by_order(order_id: str, payment_id: str, amount_paise: int | None = None) -> dict | None:
    """A VERIFIED Razorpay payment (checkout signature or webhook) -> settlement held for 72 h.
    Idempotent: browser + webhook both arriving changes it once. None if not a SafeSplit order."""
    moment = now()
    with _connect() as conn:
        found = conn.execute("SELECT id FROM settlements WHERE provider = ? AND provider_ref = ?",
                             (payments.RAZORPAY, order_id)).fetchone()
        if found is None:
            return None
        row = _settlement(conn, found[0])  # with both brokers (joined from the intro)
        out = {"kind": "safesplit", "settlement_id": row["id"], "intro_id": row["intro_id"]}
        if row["paid_at"]:
            return {**out, "already": True}
        if amount_paise is not None and amount_paise != row["amount_total_paise"]:
            append(conn, row["intro_id"], "razorpay", "payment_mismatch",
                   {"settlement_id": row["id"], "order_id": order_id, "amount_paise": amount_paise}, moment)
            return {**out, "already": False, "ignored": "amount differs from the settlement"}
        if row["status"] not in ("awaiting_payment", "overdue") or row["method"] != "safesplit":
            append(conn, row["intro_id"], "razorpay", "payment_unexpected",
                   {"settlement_id": row["id"], "order_id": order_id, "status": row["status"]}, moment)
            return {**out, "already": False, "ignored": f"settlement is {row['status']}"}
        _mark_paid(conn, row, "payer", moment)
    sync_route(row["id"], payment_id)
    return {**out, "already": False}


def _flush_sync() -> None:
    while _SYNC:
        sync_route(_SYNC.pop())


def _save_route(settlement_id: str, route: dict, event: str | None = None, data: dict | None = None) -> None:
    moment = now()
    with _connect() as conn:
        row = _settlement(conn, settlement_id)
        split = _load(row["breakdown"], {})
        split["route"] = route
        conn.execute("UPDATE settlements SET breakdown = ? WHERE id = ?", (_canon(split), settlement_id))
        if event:
            append(conn, row["intro_id"], "razorpay", event, {"settlement_id": settlement_id, **(data or {})}, moment)


def sync_route(settlement_id: str, payment_id: str | None = None) -> None:
    """Razorpay Route payouts, only when Route is active AND both brokers saved a linked account:
    paid -> transfers of each broker's net with on_hold; released -> lift the holds; a dispute
    keeps them on. Otherwise payouts stay recorded by Cheeti (never claimed as bank payouts)."""
    if payments.provider() != payments.RAZORPAY:
        return
    with _connect(write=False) as conn:
        row = _settlement(conn, settlement_id)
        if row is None or row["provider"] != payments.RAZORPAY or not row["paid_at"]:
            return
        split = _load(row["breakdown"], {})
        route = dict(split.get("route") or {})
        payment_id = payment_id or payments.payment_of(conn, row["provider_ref"] or "")
        accounts = {}
        for side, broker in (("client_broker", row["client_broker_id"]), ("listing_broker", row["listing_broker_id"])):
            found = conn.execute("SELECT payout_account FROM brokers WHERE id = ?", (broker,)).fetchone()
            accounts[side] = found[0] if found and found[0] else None
        held = row["status"] == "held"
        released = row["status"] == "released"
        disputed = _open_dispute(conn, row["id"]) is not None
    if not payment_id or not (held or released):
        return
    status = payments.route_status(payment_id)
    if not status["active"]:
        if route.get("active") is not False:
            _save_route(settlement_id, {"active": False, "why": status["why"]})
        return
    if not route.get("transfers"):
        if not all(accounts.values()):
            _save_route(settlement_id, {"active": True, "problem": "a broker hasn't saved a payout account"})
            return
        wanted = [{"account": accounts[side], "amount": split.get(side, {}).get("net_paise", 0), "ref": settlement_id}
                  for side in ("client_broker", "listing_broker")]
        try:
            made = payments.transfer_on_hold(payment_id, wanted)
        except payments.PaymentError as exc:
            payments.route_failed(exc.message)
            _save_route(settlement_id, {"active": False, "why": exc.message})
            return
        route = {"active": True, "transfers": made}
        _save_route(settlement_id, route, "route_transfers",
                    {"transfers": [{"transfer_id": t["transfer_id"], "amount_paise": t["amount"]} for t in made]})
    if not released or disputed:
        return  # held, or a dispute: the holds stay on
    nets = sorted(split.get(side, {}).get("net_paise", 0) for side in ("client_broker", "listing_broker"))
    if sorted(t["amount"] for t in route["transfers"]) != [n for n in nets if n >= payments.ROUTE_MIN_PAISE]:
        _save_route(settlement_id, {**route, "problem": "the split changed after payment: Cheeti team adjusts it by hand"})
        return
    lifted = []
    for t in route["transfers"]:
        if t.get("on_hold") and t.get("transfer_id"):
            try:
                payments.release_hold(t["transfer_id"])
            except payments.PaymentError as exc:
                _save_route(settlement_id, {**route, "problem": exc.message})
                return
            t = {**t, "on_hold": False}
        lifted.append(t)
    _save_route(settlement_id, {"active": True, "transfers": lifted}, "route_released",
                {"transfers": [t["transfer_id"] for t in lifted]})
    with _connect() as conn:  # the payout rows now say what really happened
        row = _settlement(conn, settlement_id)
        split = _load(row["breakdown"], {})
        for p in split.get("payouts", []):
            p["status"] = "sent by Razorpay Route (test mode)" if payments.test_mode() else "sent by Razorpay Route"
        conn.execute("UPDATE settlements SET breakdown = ? WHERE id = ?", (_canon(split), settlement_id))
