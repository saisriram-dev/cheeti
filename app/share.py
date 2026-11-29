"""Build WhatsApp texts, wa.me links and spoken read-backs.

Shared text never contains a phone number (and the group post never the owner name).
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import quote

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FURNISHING = {"full": "Fully furnished", "semi": "Semi-furnished", "unfurnished": "Unfurnished"}
PARKING = {"car": "Car parking", "bike": "Bike parking", "none": "No parking"}
TENANT = {"family": "Family only", "bachelor": "Bachelors only", "any": "Family or bachelors"}
PHONE_LIKE = re.compile(r"\+?(?:\d[\s-]?){10,}")


# ---------------------------------------------------------------- formatting


def inr(amount: int | float) -> str:
    """Indian digit grouping: 28000 -> '28,000', 100000 -> '1,00,000'."""
    n = str(int(round(amount)))
    if len(n) <= 3:
        return n
    head, tail = n[:-3], n[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])


def money(amount: int | float) -> str:
    """Short money text: 12000000 -> '1.2 Cr', 9500000 -> '95 L', 28000 -> '28,000'."""
    if amount >= 10_000_000:
        return f"{amount / 10_000_000:.2f}".rstrip("0").rstrip(".") + " Cr"
    if amount >= 1_000_000:
        return f"{amount / 100_000:.1f}".rstrip("0").rstrip(".") + " L"
    return inr(amount)


def short_date(iso: str | None) -> str | None:
    """'2026-12-10' -> '10 Dec'."""
    if not iso:
        return None
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return None
    return f"{d.day} {MONTHS[d.month - 1]}"


def floor_text(floor: int | None) -> str | None:
    """3 -> '3rd floor', 0 -> 'Ground floor'."""
    if floor is None:
        return None
    if floor == 0:
        return "Ground floor"
    suffix = "th" if 10 <= floor % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(floor % 10, "th")
    return f"{floor}{suffix} floor"


def first_name(name: str | None) -> str | None:
    """'Priya (sample)' -> 'Priya'."""
    if not name:
        return None
    clean = re.sub(r"\(.*?\)", "", name).strip()
    return clean.split()[0] if clean else None


def scrub(text: str) -> str:
    """Safety net: drop anything that looks like a phone number."""
    return PHONE_LIKE.sub("", text)


def wa_link(text: str) -> str:
    """WhatsApp share link without a recipient number."""
    return "https://wa.me/?text=" + quote(text, safe="")


def _bhk(listing: dict) -> str:
    return f"{listing['bhk']}BHK" if listing.get("bhk") else (listing.get("property_type") or "flat").title()


def _price_part(listing: dict) -> str | None:
    if listing.get("deal") == "sale":
        return f"₹{money(listing['price'])}" if listing.get("price") else None
    return f"₹{inr(listing['rent'])}/month" if listing.get("rent") else None


# ---------------------------------------------------------------- listing texts


def listing_message(listing: dict) -> str:
    """The client-facing WhatsApp message for a listing."""
    sale = listing.get("deal") == "sale"
    place = listing.get("locality")
    title = f"🏠 {_bhk(listing)} for {'sale' if sale else 'rent'}" + (f" in {place}" if place else "")
    money_parts = []
    price = _price_part(listing)
    if price and listing.get("maintenance") and not sale:
        price += f" + ₹{inr(listing['maintenance'])} maintenance"
    if price:
        money_parts.append(price)
    if listing.get("deposit") and not sale:
        money_parts.append(f"Deposit ₹{inr(listing['deposit'])}")
    details = [
        f"{listing['area_sqft']} sq ft" if listing.get("area_sqft") else None,
        floor_text(listing.get("floor")),
        FURNISHING.get(listing.get("furnishing") or ""),
        f"{listing['facing'].capitalize()} facing" if listing.get("facing") else None,
        PARKING.get(listing.get("parking") or ""),
    ]
    when = short_date(listing.get("available_from"))
    terms = [TENANT.get(listing.get("tenant") or ""), f"Available from {when}" if when else None]
    lines = [title, " · ".join(money_parts), " · ".join(p for p in details if p),
             " · ".join(p for p in terms if p), _telugu_line(listing), "— Shared via Cheeti"]
    return scrub("\n".join(line for line in lines if line))


def _telugu_line(listing: dict) -> str:
    """'Kondapur lo 2BHK adde ki undi — rent ₹28,000. Visit kosam reply cheyyandi.'"""
    where = f"{listing['locality']} lo " if listing.get("locality") else ""
    if listing.get("deal") == "sale":
        head = f"{where}{_bhk(listing)} ammakaniki undi"
        tail = f" — price ₹{money(listing['price'])}" if listing.get("price") else ""
    else:
        head = f"{where}{_bhk(listing)} adde ki undi"
        tail = f" — rent ₹{inr(listing['rent'])}" if listing.get("rent") else ""
    return f"{head}{tail}. Visit kosam reply cheyyandi."


def client_message(listing: dict, client_name: str | None) -> str:
    """Listing message addressed to one client: starts with 'Hi <first name>,'."""
    name = first_name(client_name)
    body = listing_message(listing)
    return f"Hi {name},\n{body}" if name else body


def group_post(listing: dict) -> str:
    """Broker-group post: no owner name, no phone."""
    sale = listing.get("deal") == "sale"
    if sale:
        price = f"Sale ₹{money(listing['price'])}" if listing.get("price") else None
    else:
        price = f"₹{inr(listing['rent'])}" if listing.get("rent") else None
        if price and listing.get("maintenance"):
            price += f" + ₹{inr(listing['maintenance'])} maint"
    when = short_date(listing.get("available_from"))
    parts = [
        "AVAILABLE", _bhk(listing), listing.get("locality"), price,
        FURNISHING.get(listing.get("furnishing") or ""),
        PARKING.get(listing.get("parking") or ""),
        TENANT.get(listing.get("tenant") or ""),
        f"From {when}" if when else None,
        "Co-broking welcome, DM me",
    ]
    return scrub(" · ".join(p for p in parts if p) + "\n— Listed by voice on Cheeti")


def listing_share(listing: dict) -> dict:
    """{text, whatsapp_url, group_text, group_whatsapp_url} for a listing."""
    text, group = listing_message(listing), group_post(listing)
    return {"text": text, "whatsapp_url": wa_link(text),
            "group_text": group, "group_whatsapp_url": wa_link(group)}


# ---------------------------------------------------------------- requirement texts


def requirement_message(req: dict) -> str:
    """Short summary of a client requirement."""
    bhk = " or ".join(str(b) for b in req.get("bhk") or [])
    places = " / ".join(req.get("localities") or [])
    parts = [
        f"{bhk}BHK" if bhk else None,
        f"for {'sale' if req.get('deal') == 'sale' else 'rent'}",
        f"in {places}" if places else None,
        f"· budget ₹{money(req['budget'])}" if req.get("budget") else None,
        f"· {PARKING[req['parking']]}" if req.get("parking") in PARKING else None,
        f"· move in by {short_date(req.get('move_in'))}" if req.get("move_in") else None,
    ]
    return scrub("🔎 Looking for " + " ".join(p for p in parts if p) + "\n— Shared via Cheeti")


def requirement_post(req: dict) -> str:
    """Broker-group 'WANTED' post: no client name, no phone."""
    bhk = "/".join(str(b) for b in req.get("bhk") or [])
    parts = [
        "WANTED", f"{bhk}BHK" if bhk else None,
        " / ".join(req.get("localities") or []) or None,
        f"Budget ₹{money(req['budget'])}" if req.get("budget") else None,
        PARKING.get(req.get("parking") or ""),
        f"By {short_date(req.get('move_in'))}" if req.get("move_in") else None,
        "Co-broking welcome, DM me",
    ]
    return scrub(" · ".join(p for p in parts if p) + "\n— Listed by voice on Cheeti")


def requirement_share(req: dict) -> dict:
    """{text, whatsapp_url, group_text, group_whatsapp_url} for a requirement."""
    text, group = requirement_message(req), requirement_post(req)
    return {"text": text, "whatsapp_url": wa_link(text),
            "group_text": group, "group_whatsapp_url": wa_link(group)}


# ---------------------------------------------------------------- read-backs

ASK_TE = {"bhk": "Enni BHK?", "locality": "Ye area?", "rent": "Rent enta?",
          "price": "Price enta?", "deal": "Adde aa, ammakam aa?"}
ASK_EN = {"bhk": "How many BHK?", "locality": "Which area?", "rent": "What's the rent?",
          "price": "What's the price?", "deal": "Rent or sale?"}
ASK_ORDER = ["bhk", "locality", "rent", "price", "deal"]


def listing_readback(listing: dict, fields: list[dict], checks: list[dict] | None = None) -> dict:
    """Short spoken summary {te, en}; ends with a question if a MUST field is open."""
    bhk = f"{listing['bhk']}BHK" if listing.get("bhk") else None
    place = listing.get("locality")
    te_head = f"{place} lo {bhk}" if place and bhk else (bhk or (f"{place} lo flat" if place else "Flat"))
    en_head = f"{bhk} in {place}" if place and bhk else (bhk or (f"Flat in {place}" if place else "Flat"))
    amounts = []
    if listing.get("deal") == "sale" and listing.get("price"):
        amounts.append(f"price {money(listing['price'])}")
    elif listing.get("rent"):
        amounts.append(f"rent {inr(listing['rent'])}")
    if listing.get("deposit") and listing.get("deal") != "sale":
        amounts.append(f"deposit {inr(listing['deposit'])}")
    te_body = ", ".join([te_head, *amounts])
    en_body = ", ".join([en_head, *amounts])

    open_fields = {f["name"] for f in fields if f["status"] in ("yellow", "red") and f["value"] is None}
    ask = next((name for name in ASK_ORDER if name in open_fields), None)
    if checks:
        en_q, _, te_q = checks[0]["question"].partition(" / ")
        return {"te": f"{te_body}. {te_q or en_q}", "en": f"{en_body}. {en_q}"}
    if ask:
        return {"te": f"{te_body}. {ASK_TE[ask]}", "en": f"{en_body}. {ASK_EN[ask]}"}
    return {"te": f"{te_body}. Correct-aa?", "en": f"{en_body}. Is that right?"}


def requirement_readback(req: dict, matches: list[dict]) -> dict:
    """Spoken summary of the top matching listings {te, en}."""
    who = first_name(req.get("name"))
    if not matches:
        return {"te": f"{who + ' kosam ' if who else ''}matches levu.",
                "en": f"No matching listings{' for ' + who if who else ''} yet."}
    items = "; ".join(m["short"] for m in matches)
    n = len(matches)
    word = "match" if n == 1 else "matches"
    return {"te": f"{who + ' kosam ' if who else ''}{n} {word}: {items}.",
            "en": f"{n} {word}{' for ' + who if who else ''}: {items}."}
