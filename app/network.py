"""Cheeti Network (F09): BLIND co-broking between brokers.

A broker shares a listing blind (default OFF). Other brokers see it only as a blind card
for one of THEIR clients (score 60+ with the usual matcher): bhk, area, a ₹ band, no id,
no owner, no floor, no notes, no broker. They request an intro; the listing's broker sees
the client blind too. The split is agreed by BOTH: the requester proposes one, the
listing's broker accepts it, counters or declines; after a counter the requester agrees,
counters back or walks away. Only when one side accepts the other's last offer do both
see each other: broker name + city + WhatsApp, the listing (minus owner) and the client's
first name + requirement; one deal lands in each broker's pipeline.

Tables network_shares + intros come from app/migrations.py (m007). Seed shares come from
app/data/seed_network.json: on first use when network_shares is empty, and on demo reset.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator
from urllib.parse import quote

from app import auth, commands, crypto, deals, entitlements, plans, privacy, store, trust_score
from app.match import amount, score as match_score
from app.share import first_name
from app.util.errors import CheetiError
from app.util import ids

MIN_SCORE = 60
MAX_CARDS = 10
DEFAULT_SPLIT = 50
MAX_OFFERS = 6  # propose + counters: then agree or walk away
RENT_STEP = 2_000
PRICE_STEP = 500_000
LAKH = 100_000
CRORE = 10_000_000
NO_NUMBER = "demo — no number"
BLIND_PROMISE = "never your owner, address or name"
SEED_FILE = "seed_network.json"
_ready: set[str] = set()
_ready_lock = threading.Lock()


class NetworkError(CheetiError, ValueError):
    """Bad network request; `status` is the HTTP status, the message is safe to show."""


# ---------------------------------------------------------------- storage + seeds


def _seed_entries() -> list[dict]:
    data = json.loads((store.DATA_DIR / SEED_FILE).read_text(encoding="utf-8"))
    return data.get("shared_listings", [])


def seed_shares(conn: sqlite3.Connection, broker_id: str | None = None) -> None:
    """Share the seed listings (of one broker, or all) that exist. Uses `conn`.

    Status doesn't matter: matches only ever show active listings, and a seed listing that
    was rented before the first network visit comes back shared when it is available again.
    """
    for entry in _seed_entries():
        if broker_id and entry["broker_id"] != broker_id:
            continue
        row = conn.execute("SELECT 1 FROM listings WHERE id = ? AND broker_id = ?",
                           (entry["listing_id"], entry["broker_id"])).fetchone()
        if row:
            conn.execute("INSERT OR IGNORE INTO network_shares (listing_id, broker_id, shared_at) "
                         "VALUES (?, ?, ?)", (entry["listing_id"], entry["broker_id"],
                                              deals.stamp(deals.now())))


def ensure_ready() -> None:
    """Once per process and DB: demo brokers exist; seed shares if nothing is shared yet."""
    path = store.db_path()
    if path in _ready and os.path.exists(path):
        return
    auth.ensure_demo_brokers()
    with _ready_lock:
        with store.connect() as conn:
            if not conn.execute("SELECT COUNT(*) FROM network_shares").fetchone()[0]:
                seed_shares(conn)
        _ready.add(path)


@contextmanager
def connect(write: bool = True) -> Iterator[sqlite3.Connection]:
    """store.connect() with sqlite3.Row rows, after ensure_ready()."""
    ensure_ready()
    with store.connect(write) as conn:
        conn.row_factory = sqlite3.Row
        yield conn


# ---------------------------------------------------------------- the Cheeti fee (by plan)


def fee_note(plan: dict) -> str:
    """'Cheeti fee: 7% of your share, only when a network deal closes (Pro)'."""
    label = plans.plan(plan["plan"])["label"]
    return f"Cheeti fee: {plan['fee_pct']}% of your share, only when a network deal closes ({label})"


def fee(share_rupees: int | None, plan: dict) -> dict | None:
    """Each broker pays HIS plan's fee on HIS share: amounts in paise + a ready line."""
    if not share_rupees:
        return None
    share = int(share_rupees) * 100
    cut = (share * plan["fee_pct"] + 50) // 100
    return {"pct": plan["fee_pct"], "share_paise": share, "fee_paise": cut,
            "net_paise": share - cut,
            "line": f"Your share {plans.inr(share)} · Cheeti fee {plans.inr(cut)} · "
                    f"You get {plans.inr(share - cut)} (estimate)"}


# ---------------------------------------------------------------- blind views


def _k(value: int) -> str:
    return f"{value // 1000}k"


def _lakhs(value: int) -> str:
    text = f"{value / CRORE:.2f}".rstrip("0").rstrip(".")
    return text


def rent_band(rent: int) -> str:
    """29000 -> '₹28k–30k' (a ₹2,000 band)."""
    low = rent // RENT_STEP * RENT_STEP
    return f"₹{_k(low)}–{_k(low + RENT_STEP)}"


def price_band(price: int) -> str:
    """6800000 -> '₹65–70 L' (a ₹5 lakh band); a crore or more -> '₹1–1.05 Cr'."""
    low = price // PRICE_STEP * PRICE_STEP
    high = low + PRICE_STEP
    if low >= CRORE:
        return f"₹{_lakhs(low)}–{_lakhs(high)} Cr"
    return f"₹{low // LAKH}–{high // LAKH} L"


def band(deal: str | None, value: int | None) -> str | None:
    """The ₹ band for a rent or sale amount (None if there is no amount)."""
    if not value:
        return None
    return price_band(value) if deal == "sale" else rent_band(value)


def blind_listing(listing: dict) -> dict:
    """What another broker may see of a listing: never id, owner, floor, notes or the amount."""
    value = amount(listing)
    sale = listing.get("deal") == "sale"
    return {
        "bhk": listing.get("bhk"), "deal": listing.get("deal"),
        "property_type": listing.get("property_type"), "locality": listing.get("locality"),
        "rent_band": None if sale else band("rent", value),
        "price_band": band("sale", value) if sale else None,
        "furnishing": listing.get("furnishing"), "parking": listing.get("parking"),
        "tenant": listing.get("tenant"), "available_from": listing.get("available_from"),
    }


def blind_line(listing: dict) -> str:
    """'2BHK · Kondapur · ₹28k–30k'."""
    card = blind_listing(listing)
    parts = [f"{card['bhk']}BHK" if card["bhk"] else None, card["locality"],
             card["rent_band"] or card["price_band"]]
    return " · ".join(p for p in parts if p)


def blind_client(client: dict, points: int) -> dict:
    """What the listing's broker sees of a client before accepting: no name, no phone."""
    return {
        "deal": client.get("deal"), "bhk": client.get("bhk") or [],
        "areas": client.get("localities") or [],
        "budget_band": band(client.get("deal"), client.get("budget")),
        "parking": client.get("parking"), "tenant": client.get("tenant"),
        "move_in": client.get("move_in"), "furnishing": client.get("furnishing"),
        "score": points,
    }


def _first(name: str | None) -> str:
    """'Priya (sample)' -> 'Priya (sample)'; 'Priya Reddy' -> 'Priya' (labels kept)."""
    first = first_name(name) or "Client"
    label = re.search(r"\((sample|demo)\)", name or "")
    return f"{first} ({label.group(1)})" if label else first


def _token(viewer: str, client_id: str, listing_id: str) -> str:
    """Opaque, stable id for one opportunity (an HMAC: the listing id can't be read back)."""
    key = crypto.secret().encode("utf-8")
    digest = hmac.new(key, f"opp|{viewer}|{client_id}|{listing_id}".encode("utf-8"),
                      hashlib.sha256).hexdigest()
    return f"op_{digest[:24]}"


# ---------------------------------------------------------------- opportunities


def _shared_of_others(conn: sqlite3.Connection, viewer: str) -> list[tuple[dict, str]]:
    """(listing, broker_id) of every active listing other brokers shared."""
    from app import trust  # late import: trust imports us

    paused = trust.paused_ids(conn)  # an overdue settlement takes his shares off the network
    rows = conn.execute(
        "SELECT l.data, l.broker_id FROM network_shares s JOIN listings l "
        "ON l.id = s.listing_id AND l.broker_id = s.broker_id "
        "WHERE s.broker_id != ? AND l.status = 'active'", (viewer,))
    found = [(json.loads(row[0]), row[1]) for row in rows if row[1] not in paused]
    return [(listing, broker) for listing, broker in found if listing.get("status") == "active"]


def _candidates(conn: sqlite3.Connection, viewer: str) -> list[dict]:
    """Every (my client, shared listing) pair scoring 60+, best first."""
    shared = _shared_of_others(conn, viewer)
    clients = [json.loads(row[0]) for row in conn.execute(
        "SELECT data FROM clients WHERE broker_id = ? ORDER BY seq", (viewer,))]
    out = []
    for client in clients:
        for listing, owner_broker in shared:
            result = match_score(listing, client)
            if result and result[0] >= MIN_SCORE:
                out.append({"opp_id": _token(viewer, client["id"], listing["id"]),
                            "client": client, "listing": listing, "listing_broker": owner_broker,
                            "score": result[0], "reasons": result[1]})
    out.sort(key=lambda c: (-c["score"], amount(c["listing"]) or 0, c["client"]["id"]))
    return out


def _my_intros(conn: sqlite3.Connection, viewer: str) -> dict[tuple[str, str], sqlite3.Row]:
    """(client_id, 'broker|listing') -> my intro row for that pair (the newest wins)."""
    rows = conn.execute("SELECT * FROM intros WHERE client_broker_id = ? ORDER BY id", (viewer,))
    return {(row["client_id"], f"{row['listing_broker_id']}|{row['listing_id']}"): row
            for row in rows}


def _intro_for(intros: dict, cand: dict) -> sqlite3.Row | None:
    return intros.get((cand["client"]["id"], f"{cand['listing_broker']}|{cand['listing']['id']}"))


# countered = the other broker answered with a new split: my move, so it comes first
ORDER = {"countered": 0, None: 1, "requested": 2, "declined": 3, "withdrawn": 4, "cancelled": 4}
CLOSED = ("accepted", "declined", "withdrawn", "cancelled")


def _offers(row: sqlite3.Row) -> list[dict]:
    try:
        return json.loads(row["offers"] or "[]")
    except (TypeError, ValueError, IndexError):
        return []


def _card(cand: dict, intro: sqlite3.Row | None) -> dict:
    """A blind card; with an intro, its state and the split on the table (my share first)."""
    client = cand["client"]
    status = intro["status"] if intro else None
    offer = None
    if intro:
        mine = intro["split_client_pct"]
        offer = {"intro_id": intro["id"], "mine": mine, "theirs": 100 - mine,
                 "waiting_on": {"requested": "them", "countered": "you"}.get(status),
                 "rounds": len(_offers(intro))}
    return {"opp_id": cand["opp_id"], **blind_listing(cand["listing"]), "score": cand["score"],
            "reasons": cand["reasons"], "status": status, "offer": offer,
            "my_client": {"id": client["id"], "first_name": _first(client.get("name"))}}


def opportunities(viewer: str) -> list[dict]:
    """Blind cards: other brokers' shared listings for MY clients (my move first), max 10.

    Each card carries the OTHER broker's trust band + settled count (never a name or id)."""
    from app import trust

    trust.tick()
    with connect(write=False) as conn:
        cands = _candidates(conn, viewer)
        intros = _my_intros(conn, viewer)
        chips = trust.chips_in(conn, {c["listing_broker"] for c in cands})
        floor = trust_score.min_trust(conn, viewer)
        cards = [{**_card(c, _intro_for(intros, c)), **chips[c["listing_broker"]]} for c in cands]
    cards = [c for c in cards if c["status"] != "accepted"]
    cards = [c for c in cards if c["status"] or trust_score.passes(c["trust"], floor)]  # F18 filter
    cards.sort(key=lambda c: ORDER.get(c["status"], 5))  # stable: score order kept inside
    return cards[:MAX_CARDS]


def _next_intro_id(conn: sqlite3.Connection) -> str:
    """N001 ...; never reuses an id the append-only trust ledger already knows (demo resets)."""
    return ids.next_id(conn, "intros", "N", extra_sql="SELECT intro_id FROM trust_ledger")


def _split(value) -> int:
    """The client broker's share in %, 1-99 (default 50)."""
    if value in (None, ""):
        return DEFAULT_SPLIT
    try:
        split = int(value)
    except (TypeError, ValueError, OverflowError):
        raise NetworkError("Split must be a percentage like 50") from None
    if not 1 <= split <= 99:
        raise NetworkError("Split must be between 1 and 99")
    return split


def _offer(by: str, action: str, split: int, moment) -> dict:
    return {"by": by, "action": action, "split_client_pct": split, "at": deals.stamp(moment)}


def request_intro(viewer: str, opp_id: str, split_client_pct=None) -> dict:
    """POST /api/network/request: a blind card + my proposed split -> intro 'requested'."""
    opp_id = (opp_id or "").strip()
    if not opp_id:
        raise NetworkError("opp_id is needed")
    split = _split(split_client_pct)
    moment = deals.now()
    with connect() as conn:
        found = next((c for c in _candidates(conn, viewer) if c["opp_id"] == opp_id), None)
        if found is None:
            raise NetworkError("This match is no longer available", 404)
        if _intro_for(_my_intros(conn, viewer), found):
            raise NetworkError("You already asked for this intro", 409)
        intro_id = _next_intro_id(conn)
        conn.execute(
            "INSERT INTO intros (id, client_broker_id, client_id, listing_broker_id, listing_id, "
            "score, status, split_client_pct, created_at, offers) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (intro_id, viewer, found["client"]["id"], found["listing_broker"],
             found["listing"]["id"], found["score"], "requested", split,
             deals.stamp(moment), json.dumps([_offer("client", "propose", split, moment)])))
    return {"intro_id": intro_id, "status": "requested", "opp_id": opp_id,
            "offer": {"mine": split, "theirs": 100 - split, "waiting_on": "them"}}


# ---------------------------------------------------------------- requests for my listings


def _load_intro(conn: sqlite3.Connection, intro_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM intros WHERE id = ?",
                        ((intro_id or "").strip().upper(),)).fetchone()


def _listing(conn: sqlite3.Connection, listing_id: str, broker_id: str) -> dict | None:
    row = conn.execute("SELECT data FROM listings WHERE id = ? AND broker_id = ?",
                       (listing_id, broker_id)).fetchone()
    return json.loads(row[0]) if row else None


def _client(conn: sqlite3.Connection, client_id: str, broker_id: str) -> dict | None:
    row = conn.execute("SELECT data FROM clients WHERE id = ? AND broker_id = ?",
                       (client_id, broker_id)).fetchone()
    return json.loads(row[0]) if row else None


def incoming(viewer: str) -> list[dict]:
    """GET /api/network/requests: open intros on MY listings (client blind), my move first."""
    from app import trust

    out = []
    with connect(write=False) as conn:
        rows = conn.execute("SELECT * FROM intros WHERE listing_broker_id = ? AND status IN "
                            "('requested', 'countered') ORDER BY id DESC", (viewer,)).fetchall()
        chips = trust.chips_in(conn, {row["client_broker_id"] for row in rows})
        floor = trust_score.min_trust(conn, viewer)
        for row in rows:
            if row["status"] == "requested" and not trust_score.passes(
                    chips[row["client_broker_id"]]["trust"], floor):
                continue  # F18: "only show intros from brokers with trust >= X"
            listing = _listing(conn, row["listing_id"], viewer)
            client = _client(conn, row["client_id"], row["client_broker_id"])
            if listing is None or client is None:
                continue
            theirs = row["split_client_pct"]
            out.append({"intro_id": row["id"], "listing": listing, "status": row["status"],
                        "client": blind_client(client, row["score"]),
                        "split_client_pct": theirs,
                        "offer": {"mine": 100 - theirs, "theirs": theirs,
                                  "waiting_on": "you" if row["status"] == "requested" else "them",
                                  "rounds": len(_offers(row))},
                        "created_at": row["created_at"], **chips[row["client_broker_id"]]})
    out.sort(key=lambda item: item["status"] != "requested")
    return out


def _open_intro(conn: sqlite3.Connection, viewer: str, intro_id: str, side: str,
                status: str) -> sqlite3.Row:
    """My intro (as `side`), and it must be my move (`status`). NetworkError otherwise."""
    row = _load_intro(conn, intro_id)
    column = "listing_broker_id" if side == "listing" else "client_broker_id"
    if row is None or row[column] != viewer:
        raise NetworkError("Request not found", 404)
    if row["status"] in CLOSED:
        raise NetworkError(f"This request was already {row['status']}", 409)
    if row["status"] != status:
        raise NetworkError("Waiting for the other broker to answer your split", 409)
    return row


def _finalize(conn: sqlite3.Connection, row: sqlite3.Row, side: str, moment) -> None:
    """Both agreed on the split on the table: two deals, status accepted (the reveal)."""
    split = row["split_client_pct"]
    listing = _listing(conn, row["listing_id"], row["listing_broker_id"])
    client = _client(conn, row["client_id"], row["client_broker_id"])
    if listing is None or listing.get("status") != "active":
        raise NetworkError("This listing is no longer available", 409)
    if client is None:
        raise NetworkError("The other broker's client is no longer there", 409)
    for broker, client_id, mine, partner in (
            (row["client_broker_id"], row["client_id"], split, row["listing_broker_id"]),
            (row["listing_broker_id"], None, 100 - split, row["client_broker_id"])):
        deals._insert(conn, broker, row["listing_id"], client_id, "sent",
                      deals.estimate(listing, mine), moment, split_pct=mine,
                      partner_broker_id=partner, intro_id=row["id"])
    offers = _offers(row) + [_offer(side, "agree", split, moment)]
    conn.execute("UPDATE intros SET status = 'accepted', decided_at = ?, offers = ? WHERE id = ?",
                 (deals.stamp(moment), json.dumps(offers), row["id"]))
    from app import trust  # F09C: the co-broking agreement, in this same transaction

    trust.create_agreement(conn, row, listing, client, moment)


def _counter(conn: sqlite3.Connection, row: sqlite3.Row, side: str, split: int, moment) -> None:
    """A new split on the table; the other broker must answer next."""
    offers = _offers(row)
    if len(offers) >= MAX_OFFERS:
        raise NetworkError("Too many counters. Agree, walk away, or talk it over first.", 409)
    if split == row["split_client_pct"]:
        raise NetworkError("That is the split already on the table. Agree to it instead.", 409)
    status = "countered" if side == "listing" else "requested"
    conn.execute("UPDATE intros SET status = ?, split_client_pct = ?, offers = ? WHERE id = ?",
                 (status, split, json.dumps(offers + [_offer(side, "counter", split, moment)]),
                  row["id"]))


def _stop(conn: sqlite3.Connection, row: sqlite3.Row, side: str, status: str, moment) -> None:
    offers = _offers(row) + [_offer(side, status, row["split_client_pct"], moment)]
    conn.execute("UPDATE intros SET status = ?, decided_at = ?, offers = ? WHERE id = ?",
                 (status, deals.stamp(moment), json.dumps(offers), row["id"]))


def decide(viewer: str, intro_id: str, accept: bool, split_client_pct=None) -> dict:
    """Listing broker: accept the client broker's split as offered, or decline (no reveal)."""
    moment = deals.now()
    with connect() as conn:
        row = _open_intro(conn, viewer, intro_id, "listing", "requested")
        if not accept:
            _stop(conn, row, "listing", "declined", moment)
            return {"intro_id": row["id"], "status": "declined"}
        if split_client_pct not in (None, "") and _split(split_client_pct) != row["split_client_pct"]:
            raise NetworkError("To change the split, send a counter offer", 409)
        _finalize(conn, row, "listing", moment)
    return next(item for item in active(viewer) if item["intro_id"] == row["id"])


def counter_as_listing(viewer: str, intro_id: str, split_client_pct) -> dict:
    """Listing broker: answer with another split (nothing revealed; their move next)."""
    if split_client_pct in (None, ""):
        raise NetworkError("Send split_client_pct: the other broker's share in %")
    split = _split(split_client_pct)
    with connect() as conn:
        row = _open_intro(conn, viewer, intro_id, "listing", "requested")
        _counter(conn, row, "listing", split, deals.now())
    return {"intro_id": row["id"], "status": "countered",
            "offer": {"mine": 100 - split, "theirs": split, "waiting_on": "them"}}


def answer_as_client(viewer: str, intro_id: str, action: str, split_client_pct=None) -> dict:
    """Client broker after a counter: agree (the reveal), counter back, or walk away."""
    moment = deals.now()
    with connect() as conn:
        row = _open_intro(conn, viewer, intro_id, "client", "countered")
        if action == "agree":
            _finalize(conn, row, "client", moment)
        elif action == "counter":
            if split_client_pct in (None, ""):
                raise NetworkError("Send split_client_pct: your share in %")
            split = _split(split_client_pct)
            _counter(conn, row, "client", split, moment)
            return {"intro_id": row["id"], "status": "requested",
                    "offer": {"mine": split, "theirs": 100 - split, "waiting_on": "them"}}
        elif action == "withdraw":
            _stop(conn, row, "client", "withdrawn", moment)
            return {"intro_id": row["id"], "status": "withdrawn"}
        else:
            raise NetworkError("Unknown action", 404)
    return next(item for item in active(viewer) if item["intro_id"] == row["id"])


def withdraw(viewer: str, intro_id: str) -> dict:
    """Client broker: walk away while it is still open (either side's move)."""
    with connect() as conn:
        row = _load_intro(conn, intro_id)
        if row is None or row["client_broker_id"] != viewer:
            raise NetworkError("Request not found", 404)
        if row["status"] not in ("requested", "countered"):
            raise NetworkError(f"This request was already {row['status']}", 409)
        _stop(conn, row, "client", "withdrawn", deals.now())
    return {"intro_id": row["id"], "status": "withdrawn"}


def agreement(row: sqlite3.Row) -> dict | None:
    """Who agreed to the final split, and when: the last offer + the final 'agree'."""
    offers = _offers(row)
    if row["status"] != "accepted" or len(offers) < 2:
        return None
    final, offered = offers[-1], offers[-2]
    times = {final["by"]: final["at"], offered["by"]: offered["at"]}
    return {"split_client_pct": row["split_client_pct"], "client_agreed_at": times.get("client"),
            "listing_agreed_at": times.get("listing"), "rounds": len(offers) - 1}


# ---------------------------------------------------------------- after accept: the reveal


def _broker_phone(conn: sqlite3.Connection, broker_id: str) -> str | None:
    row = conn.execute("SELECT phone_enc FROM brokers WHERE id = ?", (broker_id,)).fetchone()
    if not row or not row[0]:
        return None
    try:
        return crypto.digits_only(crypto.decrypt(row[0]))[-10:] or None
    except ValueError:
        return None


def _partner(conn: sqlite3.Connection, partner_id: str, intro_id: str) -> dict:
    """Name + city + masked phone + a WhatsApp link (a redirect: no full number in JSON)."""
    row = conn.execute("SELECT * FROM brokers WHERE id = ?", (partner_id,)).fetchone()
    has_phone = bool(_broker_phone(conn, partner_id))
    view = auth.public(row) if row else {"name": "Broker", "city": "", "phone_masked": None}
    return {"name": view["name"], "city": view["city"], "phone_masked": view["phone_masked"],
            "whatsapp_url": f"/api/network/active/{intro_id}/whatsapp" if has_phone else None,
            "phone_note": None if has_phone else NO_NUMBER}


def revealed_listing(listing: dict) -> dict:
    """The full listing for the partner, except the owner's name and number."""
    out = {k: v for k, v in listing.items() if k not in ("owner_name", "phone_masked")}
    out["notes"] = privacy.mask_phones(out.get("notes") or "") or None
    out["title"] = commands.title(listing)
    return out


def _requirement(client: dict) -> dict:
    keys = ("deal", "bhk", "localities", "budget", "parking", "tenant", "move_in", "furnishing")
    return {key: client.get(key) for key in keys}


def _active_item(conn: sqlite3.Connection, row: sqlite3.Row, viewer: str,
                 plan: dict) -> dict | None:
    client_side = row["client_broker_id"] == viewer
    partner_id = row["listing_broker_id"] if client_side else row["client_broker_id"]
    listing = _listing(conn, row["listing_id"], row["listing_broker_id"])
    client = _client(conn, row["client_id"], row["client_broker_id"])
    if listing is None or client is None:  # deleted since: the signed snapshot keeps it going
        snap = _from_terms(conn, row)
        if snap is None:
            return None
        listing, client = listing or snap[0], client or snap[1]
    deal = conn.execute("SELECT id, stage FROM deals WHERE broker_id = ? AND intro_id = ?",
                        (viewer, row["id"])).fetchone()
    mine = row["split_client_pct"] if client_side else 100 - row["split_client_pct"]
    expected = deals.estimate(listing, mine)
    return {
        "intro_id": row["id"], "side": "client" if client_side else "listing",
        "partner": _partner(conn, partner_id, row["id"]),
        "listing": revealed_listing(listing) if client_side else listing,
        "client": ({"id": client["id"], "name": client.get("name"), **_requirement(client)}
                   if client_side else
                   {"first_name": _first(client.get("name")), **_requirement(client)}),
        "score": row["score"], "split": {"mine": mine, "theirs": 100 - mine},
        "commission_expected": expected,
        "deal": {"id": deal["id"], "stage": deal["stage"]} if deal else None,
        "fee_note": fee_note(plan), "fee": fee(expected, plan),
        "accepted_at": row["decided_at"], "agreement": agreement(row),
        "safesplit": _safesplit(conn, row["id"], viewer),
    }


def _from_terms(conn: sqlite3.Connection, row: sqlite3.Row) -> tuple[dict, dict] | None:
    """(listing, client) from the co-deal's agreement snapshot, when the rows were deleted."""
    found = conn.execute("SELECT terms FROM agreements WHERE intro_id = ?", (row["id"],)).fetchone()
    if found is None:
        return None
    terms = json.loads(found[0] or "{}")
    listing = {**terms.get("listing", {}), "id": row["listing_id"], "status": None}
    client = {"id": row["client_id"], "name": terms.get("client_first_name") or "Client"}
    return listing, client


def _safesplit(conn: sqlite3.Connection, intro_id: str, viewer: str) -> dict | None:
    from app import trust

    return trust.codeal_brief(conn, intro_id, viewer)


def active(viewer: str) -> list[dict]:
    """GET /api/network/active: accepted intros on either side, fully revealed to both."""
    with connect(write=False) as conn:
        rows = conn.execute("SELECT * FROM intros WHERE status = 'accepted' AND "
                            "(client_broker_id = ? OR listing_broker_id = ?) ORDER BY id DESC",
                            (viewer, viewer)).fetchall()
        plan = entitlements.plan_in(conn, viewer)
        items = [_active_item(conn, row, viewer, plan) for row in rows]
    return [item for item in items if item]


def whatsapp_link(viewer: str, intro_id: str) -> str:
    """wa.me link to the partner broker's own phone (only for an accepted intro of mine)."""
    with connect(write=False) as conn:
        row = _load_intro(conn, intro_id)
        if row is None or row["status"] != "accepted" or viewer not in (
                row["client_broker_id"], row["listing_broker_id"]):
            raise NetworkError("Co-deal not found", 404)
        partner = row["listing_broker_id"] if row["client_broker_id"] == viewer else row["client_broker_id"]
        phone = _broker_phone(conn, partner)
        me = conn.execute("SELECT name FROM brokers WHERE id = ?", (viewer,)).fetchone()
        listing = _listing(conn, row["listing_id"], row["listing_broker_id"]) or {}
    if not phone:
        raise NetworkError(NO_NUMBER, 404)
    who = me["name"] if me else "a broker"
    text = (f"Namaskaram! This is {who} from Cheeti Network, about our co-deal {row['id']} "
            f"({blind_line(listing)}).")
    return f"https://wa.me/91{phone}?text={quote(text)}"


def summary(viewer: str) -> dict:
    """GET /api/network/summary: counts for the badges (+ SafeSplit: due, held, disputes, bell)."""
    from app import trust

    cards = opportunities(viewer)
    with connect(write=False) as conn:
        waiting = conn.execute("SELECT COUNT(*) FROM intros WHERE listing_broker_id = ? AND "
                               "status = 'requested'", (viewer,)).fetchone()[0]
        live = conn.execute("SELECT COUNT(*) FROM intros WHERE status = 'accepted' AND "
                            "(client_broker_id = ? OR listing_broker_id = ?)",
                            (viewer, viewer)).fetchone()[0]
        counters = conn.execute("SELECT COUNT(*) FROM intros WHERE client_broker_id = ? AND "
                                "status = 'countered'", (viewer,)).fetchone()[0]
    return {"opportunities": sum(1 for c in cards if c["status"] is None),
            "incoming_requests": waiting, "counter_offers": counters, "active": live,
            **trust.summary_counts(viewer)}


# ---------------------------------------------------------------- sharing switch


def _best_other_score(conn: sqlite3.Connection, listing: dict, viewer: str) -> int | None:
    """Best score of this listing for other brokers' clients (60+), else None."""
    best = None
    for row in conn.execute("SELECT data FROM clients WHERE broker_id != ?", (viewer,)):
        result = match_score(listing, json.loads(row[0]))
        if result and result[0] >= MIN_SCORE and (best is None or result[0] > best):
            best = result[0]
    return best


def share_state(viewer: str, listing_id: str) -> dict:
    """GET /api/network/share/{id}: shared?, and exactly what other brokers would see."""
    listing_id = (listing_id or "").strip().upper()
    with connect(write=False) as conn:
        listing = _listing(conn, listing_id, viewer)
        if listing is None:
            raise NetworkError("Listing not found", 404)
        shared = bool(conn.execute("SELECT 1 FROM network_shares WHERE listing_id = ? AND "
                                   "broker_id = ?", (listing_id, viewer)).fetchone())
        best = _best_other_score(conn, listing, viewer)
    line = blind_line(listing) + (f" · {best}% match" if best else "")
    return {"listing_id": listing_id, "shared": shared,
            "can_share": listing.get("status") == "active", "card": blind_listing(listing),
            "best_score": best, "preview": f"{line} — {BLIND_PROMISE}", "promise": BLIND_PROMISE}


def set_shared(viewer: str, listing_id: str, shared: bool) -> dict:
    """PUT /api/network/share/{id}: share blind (own active listings only) or stop sharing."""
    listing_id = (listing_id or "").strip().upper()
    with connect() as conn:
        listing = _listing(conn, listing_id, viewer)
        if listing is None:
            raise NetworkError("Listing not found", 404)
        if shared:
            if listing.get("status") != "active":
                raise NetworkError("Only active listings can be shared")
            conn.execute("INSERT OR IGNORE INTO network_shares (listing_id, broker_id, shared_at) "
                         "VALUES (?, ?, ?)", (listing_id, viewer, deals.stamp(deals.now())))
        else:
            conn.execute("DELETE FROM network_shares WHERE listing_id = ? AND broker_id = ?",
                         (listing_id, viewer))
            _cancel_open(conn, viewer, listing_id)
    return share_state(viewer, listing_id)


UNSHARED_NOTE = {
    "en": "A flat you asked about is no longer on the Cheeti Network. Your request was closed.",
    "te": "Meeru adigina flat ippudu Cheeti Network lo ledu. Mee request close ayindi.",
    "hi": "Jis flat ke liye aapne poocha tha, woh ab Cheeti Network par nahi hai. Request band ho gayi.",
    "kn": "Neevu kelida flat eega Cheeti Network alli illa. Nimma request close aaytu.",
}


def _cancel_open(conn: sqlite3.Connection, viewer: str, listing_id: str) -> None:
    """Stop sharing (F15): open requests on it are cancelled (still blind); accepted co-deals go on."""
    from app import trust  # late import: trust imports us

    moment = deals.now()
    rows = conn.execute("SELECT * FROM intros WHERE listing_broker_id = ? AND listing_id = ? AND "
                        "status IN ('requested', 'countered')", (viewer, listing_id)).fetchall()
    for row in rows:
        _stop(conn, row, "listing", "cancelled", moment)
        trust.notify(conn, row["client_broker_id"], "request_closed", UNSHARED_NOTE, "#/network", moment)


# ---------------------------------------------------------------- deal cards


def decorate_deal(deal: dict, out: dict) -> None:
    """A deal made from an intro: partner, split, the Cheeti fee note, a readable listing."""
    with connect(write=False) as conn:
        row = _load_intro(conn, deal["intro_id"])
        partner = conn.execute("SELECT name, city FROM brokers WHERE id = ?",
                               (deal["partner_broker_id"],)).fetchone()
        if row is None:
            listing, client = None, None
        else:
            listing = _listing(conn, row["listing_id"], row["listing_broker_id"])
            client = _client(conn, row["client_id"], row["client_broker_id"])
        plan = entitlements.plan_in(conn, deal["broker_id"])
        from app import trust  # late import: trust imports us
        brief = trust.codeal_brief(conn, deal["intro_id"], deal["broker_id"])
    share = deal.get("commission_earned") or deal.get("commission_expected")
    out["network"] = {"intro_id": deal["intro_id"],
                      "partner_name": partner["name"] if partner else "Partner broker",
                      "partner_city": partner["city"] if partner else "",
                      "split_pct": deal["split_pct"], "fee_note": fee_note(plan),
                      "fee": fee(share, plan),
                      "agreed_by_both": bool(row is not None and agreement(row)),
                      "codeal_url": f"#/network/deal/{deal['intro_id']}", "safesplit": brief}
    if listing and out["listing"].get("title") == "Listing removed":
        out["listing"] = {"id": listing["id"], "title": commands.title(listing),
                          "deal": listing.get("deal"), "status": listing.get("status")}
        out["estimate"] = deals.estimate(listing, deal["split_pct"])
    if client and not deal["client_id"]:
        out["client"] = {"id": None, "name": f"{_first(client.get('name'))} · network"}
