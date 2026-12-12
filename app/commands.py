"""Voice updates of the inventory (M9): close, reopen or change a listing by voice.

"Kondapur 2BHK rented out", "L06 available again", "L02 rent reduced to 29 thousand".
The listing is found by its id, or by bhk / locality / deal / rent-or-price (within 2%).
"""

from __future__ import annotations

import re

from app import pipeline, store
from app.match import amount
from app.parse import LABELS, normalise, parse_listing, tokenize
from app.share import inr, money

REOPEN_RE = re.compile(
    r"\b(?:available\s+again|again\s+available|back\s+on\s+(?:the\s+)?market|re-?open(?:ed)?|"
    r"malli\s+(?:undi|undhi|available|vachindi)|vacant\s+again|free\s+again|"
    r"(?:phir\s+se|phirse|wapas|vapas|dobara)\s+(?:available|khali|aa\s+gaya|aagaya))\b")
CLOSE_RE = re.compile(
    r"\b(?:rented(?:\s+out)?|given|sold(?:\s+out)?|booked|closed|not\s+available|"
    r"a[iy]i?poyindi|aipoyindhi|ayipoyindhi|i[c]?chesa(?:m|mu|nu)|ammesa(?:m|mu|nu|aamu)|"
    r"ammudupoyindi|taken|occupied|"
    r"de\s+di(?:ya|a|ye)|bik\s+gay[ai]|chala\s+gaya|chali\s+gayi|lag\s+gaya)\b")  # hi-en (F15)
ID_RE = re.compile(r"\bl\s*-?\s*0*(\d{1,4})\b", re.IGNORECASE)
FILTER_FIELDS = ("bhk", "locality", "deal")
MONEY_TOLERANCE = 0.02
MIN_MONEY = 1000
MAX_OPTIONS = 3


def _listing_id(text: str, broker_id: str) -> tuple[str | None, str]:
    """('L06', text without the id) if an id like L06 / L009 / LB01 is said and exists."""
    listings = store.list_listings(broker_id)
    for listing in listings:  # an exact id first: LB01 (B02's ids) has no plain number
        exact = re.search(rf"\b{re.escape(listing['id'])}\b", text, re.IGNORECASE)
        if exact:
            rest = (text[:exact.start()] + " " + text[exact.end():]).strip()
            return listing["id"], rest
    found = ID_RE.search(text)
    if not found:
        return None, text
    number = int(found.group(1))
    for listing in listings:
        if listing["id"][1:].isdigit() and int(listing["id"][1:]) == number:
            rest = (text[:found.start()] + " " + text[found.end():]).strip()
            return listing["id"], rest
    return None, text


def intent(text: str) -> str:
    """'reopened', 'closed' or 'amended' (reopen is checked first: 'malli undi')."""
    low = text.lower()
    if REOPEN_RE.search(low):
        return "reopened"
    if CLOSE_RE.search(low):
        return "closed"
    return "amended"


def _money_said(text: str) -> list[float]:
    """Amounts in the text (27k, 1.1 crore...), used to pick a listing by its rent/price."""
    return [t.value for t in tokenize(normalise(text)) if t.is_num and t.value >= MIN_MONEY]


def _filters(text: str, with_money: bool) -> dict:
    """Which listing was meant: {bhk, locality, deal, amounts} from the words said."""
    data, found = parse_listing(text, pipeline.today())
    filters = {name: data[name] for name in FILTER_FIELDS
               if name in found and data.get(name) is not None}
    if with_money:
        amounts = _money_said(text)
        if amounts:
            filters["amounts"] = amounts
    return filters


def _fits(listing: dict, filters: dict) -> bool:
    for name in FILTER_FIELDS:
        if name in filters and listing.get(name) != filters[name]:
            return False
    if "amounts" in filters:
        price = amount(listing)
        if not price or not any(abs(price - a) <= a * MONEY_TOLERANCE for a in filters["amounts"]):
            return False
    return True


def find_listings(text: str, status: str, with_money: bool,
                  broker_id: str = store.DEFAULT_BROKER) -> list[dict]:
    """Listings with this status that fit what was said (none if nothing identifying was said)."""
    filters = _filters(text, with_money)
    if not filters:
        return []
    return [L for L in store.list_listings(broker_id)
            if (L.get("status") or "active") == status and _fits(L, filters)]


def title(listing: dict) -> str:
    """Short title: 'Kondapur 2BHK ₹27,000'."""
    price = amount(listing)
    money_text = ""
    if price:
        money_text = f" ₹{money(price)}" if price >= 1_000_000 else f" ₹{inr(price)}"
    bhk = f" {listing['bhk']}BHK" if listing.get("bhk") else ""
    return f"{listing.get('locality') or 'Area?'}{bhk}{money_text}"


def _closed_word(listing: dict) -> tuple[str, str]:
    """('sold', 'ammesam') for sales, ('rented out', 'adde ki ichesam') for rentals."""
    if listing.get("deal") == "sale":
        return "sold", "ammesam"
    return "rented out", "adde ki ichesam"


def _reply(action: str, listing: dict | None = None, options: list[dict] | None = None,
           say: dict | None = None, changes: list[dict] | None = None) -> dict:
    return {"action": action, "listing": listing, "options": options or [],
            "changes": changes or [], "say": say or {}}


def _not_found(mode: str) -> dict:
    if mode == "amended":
        say = {"en": "Couldn't tell which listing or what changed. Try: L02 rent 29 thousand.",
               "te": "Ye listing, emi maarindo ardham kaaledu. Ila cheppandi: L02 rent 29 thousand."}
    else:
        say = {"en": "Couldn't find that listing. Say its id, like L06, or the area and BHK.",
               "te": "Aa listing dorakaledu. ID cheppandi (L06 laaga), leda area, BHK cheppandi."}
    return _reply("not_found", say=say)


def _ask(matches: list[dict]) -> dict:
    options = [{"id": L["id"], "title": title(L)} for L in matches[:MAX_OPTIONS]]
    names = " or ".join(f"{o['id']} ({o['title']})" for o in options)
    names_te = " aa, ".join(f"{o['id']} ({o['title']})" for o in options)
    say = {"en": f"Which one? {names}?", "te": f"Ye listing? {names_te} aa?"}
    return _reply("ask", options=options, say=say)


def _set_status(listing_id: str, status: str, broker_id: str) -> dict:
    """Close or reopen a listing; returns the saved listing."""
    listing, meta = store.get_listing(listing_id, broker_id)
    listing["status"] = status
    return store.save_listing(listing, meta, listing_id, broker_id=broker_id)


def _close(listing_id: str, broker_id: str) -> dict:
    listing = _set_status(listing_id, "closed", broker_id)
    en_word, te_word = _closed_word(listing)
    say = {"en": f"Done. {listing_id} {title(listing)} marked {en_word}. It won't match any more.",
           "te": f"Sare Anna, {listing_id} {title(listing)} {te_word} ani mark chesanu.",
           "hi": f"Theek hai, {listing_id} {title(listing)} close kar diya. Ab match nahi hoga."}
    change = {"field": "status", "label": "Status", "old": "active", "new": "closed"}
    return _reply("closed", listing, say=say, changes=[change])


def _reopen(listing_id: str, broker_id: str) -> dict:
    listing = _set_status(listing_id, "active", broker_id)
    say = {"en": f"{listing_id} {title(listing)} is available again.",
           "te": f"{listing_id} {title(listing)} malli available ga undi.",
           "hi": f"{listing_id} {title(listing)} phir se available hai."}
    change = {"field": "status", "label": "Status", "old": "closed", "new": "active"}
    return _reply("reopened", listing, say=say, changes=[change])


def _shown(field: str, value) -> str:
    if value is None:
        return "not said"
    if field in pipeline.MONEY_FIELDS and isinstance(value, (int, float)):
        return f"₹{money(value)}" if value >= 1_000_000 else f"₹{inr(value)}"
    return str(value)


def _amend(listing_id: str, text: str, broker_id: str) -> dict:
    """Change ONLY the fields said (same rule as /amend)."""
    before, _ = store.get_listing(listing_id, broker_id)
    result = pipeline.amend_listing(listing_id, text, broker_id)
    after = result["listing"]
    changes = [{"field": k, "label": LABELS.get(k, k), "old": before.get(k), "new": after.get(k)}
               for k in store.LISTING_KEYS if before.get(k) != after.get(k)]
    if not changes:
        say = {"en": f"{listing_id}: nothing changed. Try e.g. rent 27 thousand.",
               "te": f"{listing_id} lo emi maarale. Ila cheppandi: rent 27 thousand."}
        return _reply("amended", after, say=say)
    parts = ", ".join(f"{c['label'].lower()} {_shown(c['field'], c['new'])}" for c in changes)
    say = {"en": f"{listing_id} updated: {parts}.", "te": f"{listing_id} update chesanu: {parts}."}
    return _reply("amended", after, say=say, changes=changes)


def _target(listing_id: str | None, text: str, mode: str, broker_id: str) -> list[str]:
    """Ids of the listings that fit (the said id wins)."""
    if listing_id:
        return [listing_id]
    status = "closed" if mode == "reopened" else "active"
    # For a change, the amount said is the NEW rent/price, so it can't pick the listing.
    return [L["id"] for L in find_listings(text, status, mode != "amended", broker_id)]


def _has_change(text: str, by_id: bool) -> bool:
    """True if a field to change was said (bhk/area only count once the id picked the listing)."""
    _, found = parse_listing(text, pipeline.today())
    if not by_id:
        found -= {*FILTER_FIELDS, "property_type"}
    return bool(found)


def close_listing(listing_id: str, broker_id: str, closed_to: str | None = None,
                  intro_id: str | None = None, amount=None, language: str = "en", text: str = "") -> dict:
    """Close a listing; with a signed co-deal (F09C Deal Lock) ask who took it first.

    Returns the 'ask_closed_to' question (the route answers 409), or the closed reply with
    what SafeSplit did (a settlement due, co-deals closed elsewhere)."""
    from app import trust  # late import: trust imports network, network imports us

    if closed_to is None and text:  # answered in the same breath: "Kondapur 2BHK rented Priya ki"
        said = trust.answer_in(text, broker_id)
        if said:
            closed_to, intro_id = said
    ask = trust.ask_who(broker_id, listing_id, language, closed_to, intro_id)
    if ask:
        return ask
    reply = _close(listing_id, broker_id)
    done = trust.on_listing_closed(broker_id, listing_id, closed_to, intro_id, amount)
    if done:
        reply["safesplit"] = done
        settled = done.get("settlement") or {}
        if settled.get("partner_share_paise"):
            from app.plans import inr as paise_inr

            share = paise_inr(settled["partner_share_paise"])
            reply["say"] = {
                "en": f"{reply['say']['en']} Settlement {settled['settlement_id']}: your partner's share {share} is due in 7 days.",
                "te": f"{reply['say']['te']} Settlement {settled['settlement_id']}: partner share {share} 7 rojullo ivvali.",
                "hi": f"Theek hai, {listing_id} close kar diya. Settlement {settled['settlement_id']}: partner ka share {share} 7 din mein dena hai."}
        elif done.get("elsewhere"):
            reply["say"] = {**reply["say"],
                            "en": f"{reply['say']['en']} Your network partner was told; they can challenge within 7 days.",
                            "hi": f"Theek hai, {listing_id} close kar diya. Network partner ko bata diya; woh 7 din mein challenge kar sakte hain."}
    return reply


def _reopen_safesplit(reply: dict, listing_id: str, broker_id: str) -> dict:
    from app import trust

    notes = trust.on_reopened(broker_id, listing_id)
    if notes:
        reply["safesplit"] = {"reopened": notes}
    return reply


def run_command(text: str, broker_id: str = store.DEFAULT_BROKER, closed_to: str | None = None,
                intro_id: str | None = None, amount=None) -> dict:
    """Apply one spoken/typed inventory update (to this broker's listings) and say what happened.

    closed_to / intro_id / amount answer the Deal Lock question when closing (F09C)."""
    listing_id, rest = _listing_id(text, broker_id)
    mode = intent(rest)
    if mode == "amended" and not _has_change(rest, bool(listing_id)):
        return _not_found(mode)
    ids = _target(listing_id, rest, mode, broker_id)
    if not ids:
        return _not_found(mode)
    if len(ids) > 1:
        return _ask([store.get_listing(i, broker_id)[0] for i in ids])
    if mode == "closed":
        from app.deals import language_of  # late import: deals imports us

        return close_listing(ids[0], broker_id, closed_to, intro_id, amount, language_of(text), text)
    if mode == "reopened":
        return _reopen_safesplit(_reopen(ids[0], broker_id), ids[0], broker_id)
    return _amend(ids[0], rest, broker_id)
