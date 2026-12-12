"""Possible duplicate listings / clients (F14): spotted on save, merged only when the broker says so.

Voice, the WhatsApp inbox and Talk can each save the same flat. On save we look for an
ACTIVE listing of the same broker with the same deal, BHK and locality, a price within 5%
and the same floor when both have one -> possible_duplicate {listing_id, title}. Clients:
same first name, deal, a shared BHK, a shared area and a budget within 10%.
Merge = fill the old row's empty fields from the new one, keep the old id, move the new
row's deals (and network rows) to it, delete the new row. Nothing is ever merged by itself.
"""

from __future__ import annotations

import json
import sqlite3

from app import store
from app.match import amount
from app.share import price_text
from app.util.errors import CheetiError
from app.util.names import first_name

LISTING_PRICE_GAP = 0.05
CLIENT_BUDGET_GAP = 0.10
KEEP_ON_MERGE = ("id", "listed_on", "status")


class MergeError(CheetiError):
    """A merge that can't happen: message + HTTP status."""


def _close(a: int | None, b: int | None, gap: float) -> bool:
    return bool(a and b) and abs(a - b) <= gap * max(a, b)


def _same_text(a: str | None, b: str | None) -> bool:
    return bool(a and b) and a.strip().lower() == b.strip().lower()


def listing_title(listing: dict) -> str:
    """'2 BHK Kondapur · ₹25,000' (short, for the Merge prompt)."""
    parts = [f"{listing['bhk']} BHK" if listing.get("bhk") else None, listing.get("locality")]
    price = amount(listing)
    head = " ".join(p for p in parts if p) or "Listing"
    return f"{head} · {price_text(price)}" if price else head


def is_listing_double(new: dict, old: dict) -> bool:
    """Same deal, BHK, locality; price within 5%; same floor when both have one."""
    if new.get("id") == old.get("id") or (old.get("status") or "active") != "active":
        return False
    if new.get("deal") != old.get("deal") or not new.get("bhk") or new.get("bhk") != old.get("bhk"):
        return False
    if not _same_text(new.get("locality"), old.get("locality")):
        return False
    if not _close(amount(new), amount(old), LISTING_PRICE_GAP):
        return False
    floors = new.get("floor"), old.get("floor")
    return None in floors or floors[0] == floors[1]


def possible_listing(listing: dict, broker_id: str) -> dict | None:
    """{listing_id, title} of an older active listing that looks like this one, else None."""
    for old in store.list_listings(broker_id):
        if is_listing_double(listing, old):
            return {"listing_id": old["id"], "title": listing_title(old)}
    return None


def _first(name: str | None) -> str | None:
    first = first_name(name)
    return first.lower() if first and first.lower() != "client" else None


def is_client_double(new: dict, old: dict) -> bool:
    """Same first name and deal, a shared BHK and area, budget within 10%."""
    if new.get("id") == old.get("id") or not _first(new.get("name")):
        return False
    if _first(new.get("name")) != _first(old.get("name")) or new.get("deal") != old.get("deal"):
        return False
    if not set(new.get("bhk") or []) & set(old.get("bhk") or []):
        return False
    areas = {a.lower() for a in new.get("localities") or []}
    if not areas & {a.lower() for a in old.get("localities") or []}:
        return False
    return _close(new.get("budget"), old.get("budget"), CLIENT_BUDGET_GAP)


def client_title(client: dict) -> str:
    """'Priya (sample) · 2 BHK Kondapur'."""
    bhk = "/".join(str(b) for b in client.get("bhk") or [])
    where = ", ".join((client.get("localities") or [])[:2])
    return " · ".join(p for p in (client.get("name"), f"{bhk} BHK {where}".strip() if bhk else where) if p)


def possible_client(client: dict, broker_id: str) -> dict | None:
    """{client_id, title} of an older client that looks like this one, else None."""
    for old in store.list_clients(broker_id):
        if is_client_double(client, old):
            return {"client_id": old["id"], "title": client_title(old)}
    return None


# ---------------------------------------------------------------- merging (only when asked)


def _fill(old: dict, new: dict) -> dict:
    """old's empty fields filled from new (old's id / listed_on / status kept)."""
    out = dict(old)
    for key, value in new.items():
        if key not in KEEP_ON_MERGE and out.get(key) in (None, "", []) and value not in (None, "", []):
            out[key] = value
    return out


def _move_deals(conn: sqlite3.Connection, broker_id: str, column: str, src: str, dst: str) -> int:
    """Move the broker's deals from src to dst; a deal that would double one already on
    dst (same listing + client) is dropped (dst's own deal is kept)."""
    moved = 0
    rows = conn.execute(f"SELECT id, listing_id, client_id FROM deals WHERE broker_id = ? AND "
                        f"{column} = ?", (broker_id, src)).fetchall()
    for deal_id, listing_id, client_id in rows:
        listing_id, client_id = (dst, client_id) if column == "listing_id" else (listing_id, dst)
        clash = client_id and conn.execute(
            "SELECT 1 FROM deals WHERE broker_id = ? AND listing_id = ? AND client_id = ? AND id != ?",
            (broker_id, listing_id, client_id, deal_id)).fetchone()
        if clash:
            conn.execute("DELETE FROM deals WHERE id = ?", (deal_id,))
        else:
            conn.execute(f"UPDATE deals SET {column} = ? WHERE id = ?", (dst, deal_id))
            moved += 1
    return moved


def _row(conn: sqlite3.Connection, table: str, row_id: str, broker_id: str) -> sqlite3.Row:
    found = conn.execute(f"SELECT * FROM {table} WHERE id = ? AND broker_id = ?",
                         ((row_id or "").strip().upper(), broker_id)).fetchone()
    if found is None:
        raise MergeError("Not found", 404)
    return found


def _check_pair(new_id: str, into: str) -> None:
    if not into or (new_id or "").strip().upper() == (into or "").strip().upper():
        raise MergeError("Pick the older one to merge into")


def merge_listing(broker_id: str, new_id: str, into: str) -> dict:
    """Keep `into`, fill its empty fields from `new_id`, move deals, delete `new_id`."""
    with store.connect() as conn:
        conn.row_factory = sqlite3.Row
        new = _row(conn, "listings", new_id, broker_id)  # another broker's id: 404 first
        _check_pair(new_id, into)
        old = _row(conn, "listings", into, broker_id)
        if conn.execute("SELECT 1 FROM intros WHERE listing_id = ? AND listing_broker_id = ?",
                        (new["id"], broker_id)).fetchone():
            raise MergeError("This listing already has a network request. Keep both.", 409)
        merged = _fill(json.loads(old["data"]), json.loads(new["data"]))
        meta = json.loads(old["meta"] or "{}")
        new_meta = json.loads(new["meta"] or "{}")
        for key in ("owner_phone_enc", "owner_phone_masked"):
            if new_meta.get(key) and not meta.get(key):
                meta[key] = new_meta[key]
        meta["merged"] = sorted({*meta.get("merged", []), new["id"]})
        moved = _move_deals(conn, broker_id, "listing_id", new["id"], old["id"])
        conn.execute("DELETE FROM network_shares WHERE listing_id = ? AND broker_id = ?",
                     (new["id"], broker_id))
        conn.execute("DELETE FROM inbox_seen WHERE listing_id = ?", (new["id"],))
        conn.execute("DELETE FROM listings WHERE id = ? AND broker_id = ?", (new["id"], broker_id))
        source_key = old["source_key"] or new["source_key"]
        conn.execute("UPDATE listings SET data = ?, meta = ?, source_key = ? WHERE id = ? "
                     "AND broker_id = ?", (json.dumps(merged), json.dumps(meta), source_key,
                                           old["id"], broker_id))
    return {"listing_id": old["id"], "deleted": new["id"], "deals_moved": moved, "listing": merged}


def merge_client(broker_id: str, new_id: str, into: str) -> dict:
    """Keep `into`, fill its empty fields (and phone) from `new_id`, move deals, delete `new_id`."""
    with store.connect() as conn:
        conn.row_factory = sqlite3.Row
        new = _row(conn, "clients", new_id, broker_id)  # another broker's id: 404 first
        _check_pair(new_id, into)
        old = _row(conn, "clients", into, broker_id)
        if conn.execute("SELECT 1 FROM intros WHERE client_id = ? AND client_broker_id = ?",
                        (new["id"], broker_id)).fetchone():
            raise MergeError("This client already has a network request. Keep both.", 409)
        merged = _fill(json.loads(old["data"]), json.loads(new["data"]))
        moved = _move_deals(conn, broker_id, "client_id", new["id"], old["id"])
        conn.execute("UPDATE clients SET data = ?, phone_enc = COALESCE(phone_enc, ?), "
                     "phone_hash = COALESCE(phone_hash, ?) WHERE id = ? AND broker_id = ?",
                     (json.dumps(merged), new["phone_enc"], new["phone_hash"], old["id"], broker_id))
        conn.execute("DELETE FROM clients WHERE id = ? AND broker_id = ?", (new["id"], broker_id))
    return {"client_id": old["id"], "deleted": new["id"], "deals_moved": moved}
