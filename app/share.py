"""Build WhatsApp texts, wa.me links and spoken read-backs.

Shared text never contains a phone number (and the group post never the owner name).
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import quote

from app.util.names import first_name  # noqa: F401  (one copy, still importable from here)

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


def price_text(amount: int | float) -> str:
    """Sale price in words brokers say: 9200000 -> '₹92 lakh', 12000000 -> '₹1.2 Cr'."""
    if amount >= 10_000_000:
        return f"₹{amount / 10_000_000:.2f}".rstrip("0").rstrip(".") + " Cr"
    if amount >= 100_000:
        return f"₹{amount / 100_000:.2f}".rstrip("0").rstrip(".") + " lakh"
    return f"₹{inr(amount)}"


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
        return f"Price {price_text(listing['price'])}" if listing.get("price") else None
    return f"₹{inr(listing['rent'])}/month" if listing.get("rent") else None


# ---------------------------------------------------------------- listing texts


def listing_message(listing: dict, language: str = "te-en") -> str:
    """The client-facing WhatsApp message for a listing (last line in Telugu-English, or in
    Hindi-English / Kannada-English for a hi-en / kn-en listing)."""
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
             " · ".join(p for p in terms if p),
             LOCAL_LINE.get(language, _telugu_line)(listing),
             "— Shared via Cheeti"]
    return scrub("\n".join(line for line in lines if line))


def _telugu_line(listing: dict) -> str:
    """'Kondapur lo 2BHK adde ki undi — rent ₹28,000. Visit kosam reply cheyyandi.'"""
    where = f"{listing['locality']} lo " if listing.get("locality") else ""
    if listing.get("deal") == "sale":
        head = f"{where}{_bhk(listing)} ammakaniki undi"
        tail = f" — price {price_text(listing['price'])}" if listing.get("price") else ""
    else:
        head = f"{where}{_bhk(listing)} adde ki undi"
        tail = f" — rent ₹{inr(listing['rent'])}" if listing.get("rent") else ""
    return f"{head}{tail}. Visit kosam reply cheyyandi."


def _hindi_line(listing: dict) -> str:
    """'Kondapur mein 2BHK kiraye ke liye — ₹25,000. Visit ke liye reply karein.'"""
    where = f"{listing['locality']} mein " if listing.get("locality") else ""
    if listing.get("deal") == "sale":
        head = f"{where}{_bhk(listing)} sale ke liye"
        tail = f" — {price_text(listing['price'])}" if listing.get("price") else ""
    else:
        head = f"{where}{_bhk(listing)} kiraye ke liye"
        tail = f" — ₹{inr(listing['rent'])}" if listing.get("rent") else ""
    return f"{head}{tail}. Visit ke liye reply karein."


def _kannada_line(listing: dict) -> str:
    """'Koramangala alli 2BHK baadige ge ide — ₹38,000. Visit ge reply maadi.'"""
    where = f"{listing['locality']} alli " if listing.get("locality") else ""
    if listing.get("deal") == "sale":
        head = f"{where}{_bhk(listing)} maarata ke ide"
        tail = f" — {price_text(listing['price'])}" if listing.get("price") else ""
    else:
        head = f"{where}{_bhk(listing)} baadige ge ide"
        tail = f" — ₹{inr(listing['rent'])}" if listing.get("rent") else ""
    return f"{head}{tail}. Visit ge reply maadi."


LOCAL_LINE = {"hi-en": _hindi_line, "kn-en": _kannada_line}


def client_message(listing: dict, client_name: str | None, language: str = "te-en") -> str:
    """Listing message addressed to one client: starts with 'Hi <first name>,'."""
    name = first_name(client_name)
    body = listing_message(listing, language)
    return f"Hi {name},\n{body}" if name else body


def group_post(listing: dict) -> str:
    """Broker-group post: no owner name, no phone."""
    sale = listing.get("deal") == "sale"
    if sale:
        price = f"Sale {price_text(listing['price'])}" if listing.get("price") else None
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


def listing_share(listing: dict, language: str = "te-en") -> dict:
    """{text, whatsapp_url, group_text, group_whatsapp_url} for a listing."""
    text, group = listing_message(listing, language), group_post(listing)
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
          "price": "Price enta?", "deal": "Rent ki aa, sale ki aa?"}
ASK_EN = {"bhk": "How many BHK?", "locality": "Which area?", "rent": "What's the rent?",
          "price": "What's the price?", "deal": "Rent or sale?"}
ASK_ORDER = ["bhk", "locality", "rent", "price", "deal"]
READBACK_MAX = 350
SPOKEN_FURNISHING = {"full": "fully furnished", "semi": "semi furnished", "unfurnished": "unfurnished"}
SPOKEN_PARKING = {"car": "car parking", "bike": "bike parking", "none": "no parking"}
TENANT_EN = {"family": "family only", "bachelor": "bachelors only", "any": "family or bachelors"}
TENANT_TE = {"family": "family ki matrame", "bachelor": "bachelors ki matrame",
             "any": "family or bachelors ok"}
ASK_HI = {"bhk": "Kitne BHK?", "locality": "Kahan pe?", "rent": "Kiraya kitna?",
          "price": "Keemat kitni?", "deal": "Kiraye pe hai ya bechna hai?"}
TENANT_HI = {"family": "sirf family", "bachelor": "sirf bachelors",
             "any": "family ya bachelors chalega"}
PARKING_HI = {"car": "car parking hai", "bike": "bike parking hai", "none": "parking nahi hai"}
ASK_KN = {"bhk": "Eshtu BHK?", "locality": "Elli?", "rent": "Baadige eshtu?",
          "price": "Bele eshtu?", "deal": "Baadige ga, maarata ga?"}
TENANT_KN = {"family": "family ge matra", "bachelor": "bachelors ge matra",
             "any": "family athava bachelors ok"}
PARKING_KN = {"car": "car parking ide", "bike": "bike parking ide", "none": "parking illa"}


# ---- Telugu-English (Tenglish) read-back: English field words and English numbers,
# ---- only the small joining words in Telugu ("Anna", "lo", "undi", "ki", "correct-aa?").

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
        "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
ORDINALS = ["zeroth", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth",
            "ninth", "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth",
            "sixteenth", "seventeenth", "eighteenth", "nineteenth", "twentieth"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]
TENANT_TENGLISH = {"family": "family only", "bachelor": "bachelors only",
                   "any": "family or bachelors ok"}
PARKING_TENGLISH = {"car": "car parking undi", "bike": "bike parking undi", "none": "no parking"}


def _words_below_1000(n: int) -> str:
    """0-999 in English words: 28 -> 'twenty eight', 450 -> 'four hundred fifty'."""
    parts = []
    if n >= 100:
        parts.append(f"{ONES[n // 100]} hundred")
        n %= 100
    if n >= 20:
        parts.append(TENS[n // 10] + (f" {ONES[n % 10]}" if n % 10 else ""))
    elif n or not parts:
        parts.append(ONES[n])
    return " ".join(parts)


def _decimal_words(value: float) -> str:
    """1.2 -> 'one point two', 92.5 -> 'ninety two point five', 92 -> 'ninety two'."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    whole, _, frac = text.partition(".")
    out = say_number(int(whole))
    return f"{out} point {' '.join(ONES[int(d)] for d in frac)}" if frac else out


def say_number(n: int | float) -> str:
    """How a Hyderabad broker says an amount in English (Indian system):
    28000 -> 'twenty eight thousand', 1200 -> 'twelve hundred',
    9200000 -> 'ninety two lakh', 12000000 -> 'one point two crore'."""
    n = round(n)
    if n >= 10_000_000:
        return f"{_decimal_words(n / 10_000_000)} crore"
    if n >= 100_000:
        return f"{_decimal_words(n / 100_000)} lakh"
    if 1000 < n < 10_000 and n % 100 == 0 and n % 1000:
        return f"{_words_below_1000(n // 100)} hundred"          # 1200 -> twelve hundred
    if n >= 1000:
        rest = n % 1000
        head = f"{_words_below_1000(n // 1000)} thousand"
        return f"{head} {_words_below_1000(rest)}" if rest else head
    return _words_below_1000(n)


def _say_floor(floor: int) -> str:
    """3 -> 'third floor', 0 -> 'ground floor'."""
    if floor == 0:
        return "ground floor"
    word = ORDINALS[floor] if floor < len(ORDINALS) else f"{say_number(floor)}th"
    return f"{word} floor"


def _say_date(iso: str | None) -> str | None:
    """'2026-12-10' -> 'December tenth'."""
    try:
        d = date.fromisoformat(iso or "")
    except ValueError:
        return None
    day = ORDINALS[d.day] if d.day < len(ORDINALS) else (
        f"{TENS[d.day // 10]} {ORDINALS[d.day % 10]}" if d.day % 10 else "thirtieth")
    return f"{MONTH_NAMES[d.month - 1]} {day}"


AMOUNT_IN_TEXT = re.compile(r"(?<![A-Za-z\d.])(\d[\d,]*(?:\.\d+)?)(?:\s*(Cr|L)\b)?")


def _say_amounts(text: str) -> str:
    """Digits in a short text -> English words ('28,000' -> 'twenty eight thousand',
    '1.2 Cr' -> 'one point two crore'); ids like 'L01' are left alone."""
    def repl(m: re.Match) -> str:
        value = float(m.group(1).replace(",", ""))
        unit = {"Cr": 10_000_000, "L": 100_000}.get(m.group(2) or "", 1)
        return say_number(value * unit)
    return AMOUNT_IN_TEXT.sub(repl, text)


def _tenglish_head(listing: dict, said: set[str]) -> str:
    """'Anna, Kondapur lo 2BHK undi' / 'Anna, Kukatpally lo 3BHK flat sale ki undi'."""
    bhk = f"{listing['bhk']}BHK" if "bhk" in said else ""
    ptype = listing.get("property_type") if "property_type" in said else ""
    what = " ".join(p for p in (bhk, ptype) if p) or "flat"
    sale = "deal" in said and listing.get("deal") == "sale"
    place = listing.get("locality") if "locality" in said else None
    where = f"{place} lo " if place else ""
    return f"Anna, {where}{what}{' sale ki' if sale else ''} undi"


def _tenglish_details(listing: dict, said: set[str]) -> list[str]:
    """Every said field, English words + English numbers, in read-back order."""
    sale = listing.get("deal") == "sale"
    when = _say_date(listing.get("available_from")) if "available_from" in said else None
    parts = [
        f"price {say_number(listing['price'])}" if sale and "price" in said else None,
        f"rent {say_number(listing['rent'])}" if not sale and "rent" in said else None,
        f"deposit {say_number(listing['deposit'])}" if "deposit" in said else None,
        f"maintenance {say_number(listing['maintenance'])}" if "maintenance" in said else None,
        f"{say_number(listing['area_sqft'])} sq ft" if "area_sqft" in said else None,
        _say_floor(listing["floor"]) if "floor" in said else None,
        SPOKEN_FURNISHING.get(listing.get("furnishing") or "") if "furnishing" in said else None,
        f"{listing['facing']} facing" if "facing" in said else None,
        PARKING_TENGLISH.get(listing.get("parking") or "") if "parking" in said else None,
        TENANT_TENGLISH.get(listing.get("tenant") or "") if "tenant" in said else None,
        f"available from {when}" if when else None,
    ]
    return [p for p in parts if p]


def _said(fields: list[dict]) -> set[str]:
    """Fields the broker actually said (green, or disputed yellow with a value).
    A yellow deal only holds the default "rent", so it counts as not said."""
    return {f["name"] for f in fields
            if f["value"] not in (None, [])
            and (f["status"] == "green" or (f["status"] == "yellow" and f["name"] != "deal"))}


def _heads(listing: dict, said: set[str]) -> tuple[str, str]:
    """Deal + BHK + property type + locality, in Telugu-English and English."""
    sale = listing.get("deal") == "sale"
    bhk = f"{listing['bhk']}BHK" if "bhk" in said else ""
    ptype = listing.get("property_type") if "property_type" in said else ""
    what = " ".join(p for p in (bhk, ptype) if p) or "flat"
    place = listing.get("locality") if "locality" in said else None
    deal_said = "deal" in said
    te_deal = (" ammakaniki" if sale else " adde ki") if deal_said else ""
    en_deal = (" for sale" if sale else " for rent") if deal_said else ""
    te = f"{place} lo {what}{te_deal}" if place else f"{what}{te_deal}"
    en = f"{what}{en_deal} in {place}" if place else f"{what}{en_deal}"
    return te[0].upper() + te[1:], en[0].upper() + en[1:]


def _details(listing: dict, said: set[str], telugu: bool) -> list[str]:
    """Every said field after the head, in read-back order."""
    sale = listing.get("deal") == "sale"
    when = short_date(listing.get("available_from"))
    parts = [
        f"price {price_text(listing['price'])}" if sale and "price" in said else None,
        f"rent {inr(listing['rent'])}" if not sale and "rent" in said else None,
        f"deposit {inr(listing['deposit'])}" if "deposit" in said else None,
        f"maintenance {inr(listing['maintenance'])}" if "maintenance" in said else None,
        f"{inr(listing['area_sqft'])} square feet" if "area_sqft" in said else None,
        floor_text(listing.get("floor")) if "floor" in said else None,
        SPOKEN_FURNISHING.get(listing.get("furnishing") or "") if "furnishing" in said else None,
        f"{listing['facing']} facing" if "facing" in said else None,
        SPOKEN_PARKING.get(listing.get("parking") or "") if "parking" in said else None,
        (TENANT_TE if telugu else TENANT_EN).get(listing.get("tenant") or "") if "tenant" in said else None,
        (f"{when} nunchi ready" if telugu else f"available from {when}") if when and "available_from" in said else None,
    ]
    return [p for p in parts if p]


def _fit(head: str, details: list[str], ending: str) -> str:
    """'head, detail, detail. ending' — drops the last details until it fits ~350 chars."""
    details = list(details)
    while True:
        text = ", ".join([head, *details]) + f". {ending}"
        if len(text) <= READBACK_MAX or not details:
            return text
        details.pop()


def _hindi_head(listing: dict, said: set[str]) -> str:
    """'Kondapur mein 2BHK' / 'Kukatpally mein 3BHK sale ke liye'."""
    bhk = f"{listing['bhk']}BHK" if "bhk" in said else ""
    ptype = listing.get("property_type") if "property_type" in said else ""
    what = " ".join(p for p in (bhk, ptype) if p) or "flat"
    sale = "deal" in said and listing.get("deal") == "sale"
    place = listing.get("locality") if "locality" in said else None
    head = f"{place} mein {what}" if place else what
    return head[0].upper() + head[1:] + (" sale ke liye" if sale else "")


def _hindi_details(listing: dict, said: set[str]) -> list[str]:
    """'kiraya 25,000', 'advance 50,000', '3rd floor', 'car parking hai', 'sirf family'."""
    sale = listing.get("deal") == "sale"
    when = short_date(listing.get("available_from")) if "available_from" in said else None
    parts = [
        f"keemat {price_text(listing['price'])[1:]}" if sale and "price" in said else None,
        f"kiraya {inr(listing['rent'])}" if not sale and "rent" in said else None,
        f"advance {inr(listing['deposit'])}" if "deposit" in said else None,
        f"maintenance {inr(listing['maintenance'])}" if "maintenance" in said else None,
        f"{inr(listing['area_sqft'])} square feet" if "area_sqft" in said else None,
        floor_text(listing.get("floor")) if "floor" in said else None,
        SPOKEN_FURNISHING.get(listing.get("furnishing") or "") if "furnishing" in said else None,
        f"{listing['facing']} facing" if "facing" in said else None,
        PARKING_HI.get(listing.get("parking") or "") if "parking" in said else None,
        TENANT_HI.get(listing.get("tenant") or "") if "tenant" in said else None,
        f"{when} se ready" if when else None,
    ]
    return [p for p in parts if p]


def _kannada_head(listing: dict, said: set[str]) -> str:
    """'Koramangala alli 2BHK' / 'Sarjapur Road alli 3BHK maarata ke'."""
    bhk = f"{listing['bhk']}BHK" if "bhk" in said else ""
    ptype = listing.get("property_type") if "property_type" in said else ""
    what = " ".join(p for p in (bhk, ptype) if p) or "flat"
    sale = "deal" in said and listing.get("deal") == "sale"
    place = listing.get("locality") if "locality" in said else None
    head = f"{place} alli {what}" if place else what
    return head[0].upper() + head[1:] + (" maarata ke" if sale else "")


def _kannada_details(listing: dict, said: set[str]) -> list[str]:
    """'baadige 38,000', 'deposit 2,00,000', '2nd floor', 'car parking ide', 'family ge matra'."""
    sale = listing.get("deal") == "sale"
    when = short_date(listing.get("available_from")) if "available_from" in said else None
    parts = [
        f"bele {price_text(listing['price'])[1:]}" if sale and "price" in said else None,
        f"baadige {inr(listing['rent'])}" if not sale and "rent" in said else None,
        f"deposit {inr(listing['deposit'])}" if "deposit" in said else None,
        f"maintenance {inr(listing['maintenance'])}" if "maintenance" in said else None,
        f"{inr(listing['area_sqft'])} square feet" if "area_sqft" in said else None,
        floor_text(listing.get("floor")) if "floor" in said else None,
        SPOKEN_FURNISHING.get(listing.get("furnishing") or "") if "furnishing" in said else None,
        f"{listing['facing']} facing" if "facing" in said else None,
        PARKING_KN.get(listing.get("parking") or "") if "parking" in said else None,
        TENANT_KN.get(listing.get("tenant") or "") if "tenant" in said else None,
        f"{when} inda ready" if when else None,
    ]
    return [p for p in parts if p]


def listing_readback(listing: dict, fields: list[dict], checks: list[dict] | None = None) -> dict:
    """Spoken summary {te, en, hi, kn} of every said field; ends with a question if one is open."""
    said = _said(fields)
    _, en_head = _heads(listing, said)
    open_fields = {f["name"] for f in fields if f["status"] in ("yellow", "red") and f["value"] is None}
    ask = next((name for name in ASK_ORDER if name in open_fields), None)
    if checks:
        en_q, _, te_q = checks[0]["question"].partition(" / ")
        te_end, en_end = te_q or en_q, en_q
        hi_end = f"{checks[0]['field'].replace('_', ' ').capitalize()} check karein — sahi hai?"
        kn_end = f"{checks[0]['field'].replace('_', ' ').capitalize()} check maadi — sari na?"
    elif ask:
        te_end, en_end, hi_end, kn_end = ASK_TE[ask], ASK_EN[ask], ASK_HI[ask], ASK_KN[ask]
    else:
        te_end, en_end, hi_end, kn_end = "Correct-aa?", "Is that right?", "Sahi hai?", "Sari na?"
    return {"te": _fit(_tenglish_head(listing, said), _tenglish_details(listing, said), te_end),
            "en": _fit(en_head, _details(listing, said, False), en_end),
            "hi": _fit(_hindi_head(listing, said), _hindi_details(listing, said), hi_end),
            "kn": _fit(_kannada_head(listing, said), _kannada_details(listing, said), kn_end)}


def requirement_readback(req: dict, matches: list[dict]) -> dict:
    """Spoken summary of the top matching listings {te, en, hi, kn}."""
    who = first_name(req.get("name"))
    client = f"client {who} ki " if who else ""
    hi_client = f"client {who} ke liye " if who else ""
    kn_client = f"client {who} ge " if who else ""
    if not matches:
        return {"te": f"Anna, {client}match ledu inka.",
                "en": f"No matching listings{' for ' + who if who else ''} yet.",
                "hi": f"Bhaiya, {hi_client}abhi koi match nahi hai.",
                "kn": f"Guru, {kn_client}innu match illa."}
    items = "; ".join(m["short"] for m in matches)
    n = len(matches)
    word = "match" if n == 1 else "matches"
    spoken = "; ".join(_say_amounts(m["short"]) for m in matches)
    return {"te": f"Anna, {client}{say_number(n)} {word} undi: {spoken}.",
            "en": f"{n} {word}{' for ' + who if who else ''}: {items}.",
            "hi": f"Bhaiya, {hi_client}{n} {'match hai' if n == 1 else 'match hain'}: {items}.",
            "kn": f"Guru, {kn_client}{n} match ide: {items}."}
