"""Run text through parse -> match -> share and build RESULT dicts for the API."""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import date
from pathlib import Path
from time import perf_counter

from app import areas, config, dupes, llm, metrics, privacy, store
from app.match import amount, match_listing, match_requirement
from app.parse import (LABELS, apply_confidence, heard_numbers, is_hindi, listing_fields,
                       new_area_offer, normalise, parse_full, parse_listing, parse_requirement,
                       question, tokenize)
from app.share import (client_message, floor_text, inr, listing_readback, listing_share,
                       money, requirement_readback, requirement_share, scrub, short_date,
                       wa_link)

TELUGU_HINTS = {
    "lo", "undi", "undhi", "kavali", "ki", "ku", "velu", "veyyi", "laksha", "koti", "adde",
    "ammakaniki", "matrame", "nunchi", "peru", "leda", "varaku", "lopu", "anna", "garu",
    "ledu", "enta", "rendu", "moodu", "nelalu", "cheyyandi", "avvali",
}
INT_FIELDS = {"bhk", "area_sqft", "floor", "rent", "price", "deposit", "maintenance"}
SCIENTIFIC_RE = re.compile(r"\d\s*e\s*[+-]?\d", re.IGNORECASE)
TEXT_FIELDS = {"owner_name", "notes"}
CHOICES = {
    "deal": {"rent", "sale"},
    "property_type": {"flat", "independent house", "villa", "plot", "commercial"},
    "furnishing": {"full", "semi", "unfurnished"},
    "parking": {"car", "bike", "none"},
    "tenant": {"family", "bachelor", "any"},
    "facing": {"east", "west", "north", "south", "north-east", "north-west",
               "south-east", "south-west"},
    "status": {"active", "closed"},
}
REQ_LABELS = {"name": "Client", "deal": "Deal", "bhk": "BHK", "localities": "Areas",
              "budget": "Budget", "parking": "Parking", "tenant": "Tenant",
              "move_in": "Move in by", "furnishing": "Furnishing"}
REQ_QUESTIONS = {"bhk": "How many BHK? / Enni BHK?", "budget": "What's the budget? / Budget enta?",
                 "localities": "Which area? / Ye area?"}
HINDI_HINTS = set(json.loads((Path(__file__).resolve().parent / "lang" / "hi.json")
                             .read_text(encoding="utf-8"))["markers"])
KANNADA_HINTS = set(json.loads((Path(__file__).resolve().parent / "lang" / "kn.json")
                               .read_text(encoding="utf-8"))["markers"])
KANNADA_MIN = 2   # "Koramangala alli 2BHK ide": two Kannada words
log = logging.getLogger("cheeti")


def today() -> date:
    """Today's date (tests monkeypatch this)."""
    return date.today()


# Plain English sentence words. Numbers, "yes/ok/haan", area names and broker words
# (rent, BHK, parking) are said the same in every language, so they are NOT here.
ENGLISH_HINTS = {
    "in", "at", "on", "near", "the", "is", "it", "its", "for", "of", "and", "with", "there",
    "have", "has", "available", "please", "what", "how", "about", "flat", "apartment",
    "house", "per", "month", "only", "want", "this", "that", "to", "from", "are", "be", "we",
    "my", "an", "owner", "furnished", "change", "make", "rented", "sell", "selling",
}


def language_signal(text: str) -> str | None:
    """'hi-en' for 2+ Hindi marker words (more than Telugu ones), 'kn-en' for 2+ Kannada words
    (more than Telugu ones), 'te-en' for Telugu words, 'en' for plain English words, None for no
    signal ("28000", "haan", "Kondapur"): the caller keeps the language it had."""
    words = set(re.findall(r"[a-z]+", (text or "").lower()))
    telugu = words & TELUGU_HINTS
    if is_hindi(text) and len(words & HINDI_HINTS) > len(telugu):
        return "hi-en"
    kannada = words & KANNADA_HINTS
    if len(kannada) >= KANNADA_MIN and len(kannada) > len(telugu):
        return "kn-en"
    if telugu:
        return "te-en"
    return "en" if words & ENGLISH_HINTS else None


def detect_language(text: str) -> str:
    """'hi-en' / 'te-en' / 'kn-en' from the words, else 'en'."""
    signal = language_signal(text)
    return signal if signal in ("te-en", "hi-en", "kn-en") else "en"


def _ms(start: float) -> int:
    return int(round((perf_counter() - start) * 1000))


def _measure(result: dict, source: str) -> None:
    """F10 metrics: one row per run. Voice notes are recorded by the caller, once the audio
    convert time is in their total (main._note_result)."""
    if source != "voice":
        metrics.record(result, source)


MONEY_FIELDS = {"rent", "price", "deposit", "maintenance", "budget"}
DATE_FIELDS = {"available_from", "move_in"}


def _means(item: dict) -> str | None:
    """What a heard number means, ready to show: '₹28,000', '3rd floor', '10 Dec'."""
    field, value = item["field"], item.get("value")
    if value is None:
        return None
    if field in MONEY_FIELDS:
        text = f"₹{money(value)}" if value >= 1_000_000 else f"₹{inr(value)}"
        return f"{text} ({item['months']} months)" if item.get("months") else text
    if field == "bhk":
        return f"{value}BHK"
    if field == "area_sqft":
        return f"{value} sq ft"
    if field == "floor":
        return floor_text(value)
    if field in DATE_FIELDS:
        return short_date(value)
    return str(value)


def heard_list(text_original: str, kind: str = "listing") -> list[dict]:
    """Underline data for the 'Heard:' line: [{text, value, field, means}]."""
    try:
        items = heard_numbers(text_original, today(), kind)
    except Exception:  # never let a display helper break a result
        log.exception("heard_numbers failed")
        return []
    return [{**item, "means": _means(item)} for item in items]


# ---------------------------------------------------------------- two readers (Sarvam)

CHECK_FIELDS = ("bhk", "rent", "price", "area_sqft")


def _empty(value) -> bool:
    return value is None or value == []


def merge_readers(primary: dict, primary_found: set[str], backup: dict, backup_found: set[str],
                  check_fields: tuple[str, ...] = ()) -> tuple[dict, set[str], list[dict]]:
    """English reader is primary; fill its gaps from the romanized reader.

    A field is filled when the backup said it explicitly and the primary did not say it
    (or said it without a usable value). If both said a check field with different
    values, the primary value stays and a check item is added.
    """
    data, found, checks = dict(primary), set(primary_found), []
    for name in sorted(backup_found):
        mine, theirs = primary.get(name), backup.get(name)
        if _empty(theirs):
            continue
        if name not in primary_found or _empty(mine):
            data[name] = theirs
            found.add(name)
        elif name in check_fields and mine != theirs:
            checks.append({"field": name, "question": question(name),
                           "english": mine, "romanized": theirs})
    return data, found, checks


def read_listing(text_en: str, text_original: str, two_readers: bool = False,
                 broker_id: str = store.DEFAULT_BROKER,
                 language: str | None = None,
                 hot: bool = False) -> tuple[dict, set[str], list[dict]]:
    """Parse a listing with one reader (English) or two (English + romanized).

    The broker's learned areas count as known areas; `language` ('hi-en') goes to the
    romanized reader. With a Gemini key + model (OPT-A), Gemini then fills only the
    fields still empty (hot=True, someone waiting on a voice note: only when a MUST field
    is missing, 2 s at most).
    """
    learned = areas.learned(broker_id)
    with areas.city_scope(broker_id):
        data, found = parse_listing(text_en, today(), learned)
        checks: list[dict] = []
        if two_readers and (text_original or "").strip() and text_original != text_en:
            backup, backup_found = parse_listing(text_original, today(), learned, language)
            data, found, checks = merge_readers(data, found, backup, backup_found, CHECK_FIELDS)
            if data.get("locality") and "locality_heard" in data:
                del data["locality_heard"]
        data, found = llm.fill(data, found, text_en, today(), hot)
    return data, found, checks


def read_requirement(text_en: str, text_original: str, two_readers: bool = False,
                     broker_id: str = store.DEFAULT_BROKER,
                     language: str | None = None) -> tuple[dict, set[str]]:
    """Parse a requirement with one or two readers (gaps filled, no checks)."""
    learned = areas.learned(broker_id)
    with areas.city_scope(broker_id):
        req, found = parse_requirement(text_en, today(), learned)
        if not two_readers or not (text_original or "").strip() or text_original == text_en:
            return req, found
        backup, backup_found = parse_requirement(text_original, today(), learned, language)
    req, found, _ = merge_readers(req, found, backup, backup_found)
    if req.get("localities") and "locality_heard" in req:
        del req["locality_heard"]
    return req, found


def fuzzy_for(data: dict, texts: list[tuple[str, str | None]], kind: str = "listing",
              broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Fields of `data` that every reader giving that same value read only by fuzzy
    matching -> {field: {score, heard}} (an exact reading anywhere makes the field sure)."""
    learned = areas.learned(broker_id)
    exact: set[str] = set()
    fuzzy: dict[str, dict] = {}
    for text, language in texts:
        if not (text or "").strip():
            continue
        with areas.city_scope(broker_id):
            got, found, hits = parse_full(text, today(), kind, learned, language)
        for name in found:
            if _empty(got.get(name)) or got.get(name) != data.get(name):
                continue
            if name in hits:
                fuzzy.setdefault(name, hits[name])
            else:
                exact.add(name)
    return {name: hit for name, hit in fuzzy.items() if name not in exact}


# ---------------------------------------------------------------- listing results


def listing_result(listing: dict, meta: dict, stt_ms: int = 0, parse_ms: int = 0,
                   broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Full RESULT for a saved listing: fields, read-back, matches (this broker's clients)."""
    start = perf_counter()
    found = set(meta.get("found", []))
    checks = meta.get("checks", [])
    language = meta.get("language", "en")
    view = listing if listing.get("locality") else {**listing,
                                                    "locality_heard": meta.get("locality_heard")}
    fields = listing_fields(view, found, {c["field"] for c in checks}, meta.get("fuzzy"),
                            areas.names(broker_id))
    matches = [
        {"client_id": client["id"], "name": client["name"], "score": points,
         "reasons": reasons,
         "whatsapp_url": wa_link(client_message(listing, client["name"], language))}
        for client, points, reasons in match_listing(listing, store.list_clients(broker_id))
    ]
    match_ms = _ms(start)
    return {
        "id": listing["id"],
        "kind": "listing",
        "demo_mode": config.demo_mode(),
        "source": meta.get("source", "text"),
        "language": language,
        "transcript_original": privacy.mask_phones(meta.get("transcript_original", "")),
        "transcript_en": privacy.mask_phones(meta.get("transcript_en", "")),
        "heard": privacy.safe_heard(meta.get("heard", [])),
        "timings_ms": {"stt": stt_ms, "parse": parse_ms, "match": match_ms,
                       "total": stt_ms + parse_ms + match_ms},
        "listing": listing,
        "fields": fields,
        "checks": checks,
        "readback": listing_readback(listing, fields, checks),
        "matches": matches,
        "share": listing_share(listing, language),
    }


def run_listing(text_en: str, text_original: str, source: str, language: str,
                source_key: str | None = None, stt_ms: int = 0,
                two_readers: bool = False, broker_id: str = store.DEFAULT_BROKER,
                hot: bool = False) -> dict:
    """Parse a spoken listing, save it (new id) and return its RESULT (hot: see read_listing)."""
    start = perf_counter()
    data, found, checks = read_listing(text_en, text_original, two_readers, broker_id, language,
                                       hot)
    parse_ms = _ms(start)
    result = save_new_listing(data, found, checks, text_en, text_original, source, language,
                              source_key, stt_ms, parse_ms, broker_id)
    _measure(result, source)
    return result


def save_new_listing(data: dict, found: set[str], checks: list[dict], text_en: str,
                     text_original: str, source: str, language: str,
                     source_key: str | None = None, stt_ms: int = 0, parse_ms: int = 0,
                     broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Save already-read listing data (new id, or the row for source_key) -> its RESULT."""
    data = {**data, "listed_on": today().isoformat(), "status": "active"}
    heard_area = data.pop("locality_heard", None)
    meta = {"found": sorted(found), "checks": checks, "source": source, "language": language,
            "transcript_original": privacy.mask_phones(text_original),
            "transcript_en": privacy.mask_phones(text_en),
            "heard": privacy.safe_heard(heard_list(text_original)),
            "fuzzy": fuzzy_for(data, [(text_en, None), (text_original, language)],
                               "listing", broker_id)}
    if heard_area and not data.get("locality"):
        meta["locality_heard"] = heard_area
    privacy.owner_phone_meta(meta, text_en, text_original)  # full number: encrypted only
    existing = store.find_by_source(source_key, broker_id) if source_key else None
    saved = store.save_listing(data, meta, existing, source_key, broker_id)
    return with_double(listing_result(saved, meta, stt_ms, parse_ms, broker_id), existing, broker_id)


def with_double(result: dict, existing: str | None, broker_id: str) -> dict:
    """F14: a NEW listing that looks like an older one -> result['possible_duplicate']."""
    if not existing:
        double = dupes.possible_listing(result["listing"], broker_id)
        if double:
            result["possible_duplicate"] = double
    return result


def _with_months_deposit(listing: dict, text: str, new: dict, new_found: set[str]) -> None:
    """'advance 2 months' in a fix uses the saved rent."""
    if "deposit" in new_found or not listing.get("rent"):
        return
    retry, retry_found = parse_listing(f"rent {listing['rent']}. {text}", today())
    if "deposit" in retry_found:
        new["deposit"] = retry["deposit"]
        new_found.add("deposit")


def _save_and_result(listing: dict, meta: dict, parse_ms: int, broker_id: str) -> dict:
    saved = store.save_listing(listing, meta, listing["id"], broker_id=broker_id)
    return listing_result(saved, meta, 0, parse_ms, broker_id)


def amend_listing(listing_id: str, text: str,
                  broker_id: str = store.DEFAULT_BROKER) -> dict | None:
    """Update ONLY the fields explicitly said in `text`, re-match. None if not found."""
    got = store.get_listing(listing_id, broker_id)
    if not got:
        return None
    listing, meta = got
    start = perf_counter()
    with areas.city_scope(broker_id):
        new, new_found, new_fuzzy = parse_full(text, today(), "listing", areas.learned(broker_id))
    _with_months_deposit(listing, text, new, new_found)
    parse_ms = _ms(start)
    changed = {name for name in new_found if new.get(name) is not None}
    for name in changed:
        listing[name] = new[name]
    privacy.owner_phone_meta(meta, text)
    found = (set(meta.get("found", [])) | changed)
    meta["found"] = sorted(found)
    meta["checks"] = [c for c in meta.get("checks", []) if c["field"] not in changed]
    meta["fuzzy"] = {**{k: v for k, v in meta.get("fuzzy", {}).items() if k not in changed},
                     **{k: v for k, v in new_fuzzy.items() if k in changed}}
    if "locality" in changed:
        meta.pop("locality_heard", None)
    return _save_and_result(listing, meta, parse_ms, broker_id)


def _to_int(value) -> int:
    """56000, '56,000', '56k' or 'fifty six thousand' -> 56000."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("Please give a number")
    if isinstance(value, float) and not math.isfinite(value):  # NaN / 1e309 (F15)
        raise ValueError("Please give a number")
    if isinstance(value, (int, float)):
        number = value
    else:
        if SCIENTIFIC_RE.search(value):  # '1e309' is not a spoken amount
            raise ValueError("Please give a number")
        nums = [t.value for t in tokenize(normalise(str(value))) if t.is_num]
        if not nums:
            raise ValueError("Please give a number")
        number = nums[0]
    if number < 0:
        raise ValueError("Please give a positive number")
    return int(number)


def clean_value(field: str, value, broker_id: str = store.DEFAULT_BROKER):
    """Validate and normalise a value typed or picked for a listing field."""
    if value is None or value == "":
        return None
    if field in INT_FIELDS:
        return _to_int(value)
    if field in CHOICES:
        text = str(value).strip().lower()
        if text not in CHOICES[field]:
            raise ValueError(f"{LABELS.get(field, field)} must be one of: "
                             + ", ".join(sorted(CHOICES[field])))
        return text
    if field == "locality":
        name = areas.resolve(str(value), broker_id)   # built-in list + the broker's own areas
        if not name:
            raise ValueError("Pick an area from the list")
        return name
    if field == "available_from":
        try:
            return date.fromisoformat(str(value).strip()).isoformat()
        except ValueError:
            raise ValueError("Date must look like 2026-12-10") from None
    if field in TEXT_FIELDS:
        return scrub(str(value)).strip()[:200] or None
    raise ValueError("This field can't be changed")


def fix_listing(listing_id: str, field: str, value,
                broker_id: str = store.DEFAULT_BROKER) -> dict | None:
    """Set one field to a typed/picked value. None if not found; ValueError if invalid."""
    got = store.get_listing(listing_id, broker_id)
    if not got:
        return None
    listing, meta = got
    listing[field] = clean_value(field, value, broker_id)
    meta["fuzzy"] = {k: v for k, v in meta.get("fuzzy", {}).items() if k != field}
    if field == "locality":
        meta.pop("locality_heard", None)
    found = set(meta.get("found", []))
    if listing[field] is None:
        found.discard(field)
    else:
        found.add(field)
    meta["found"] = sorted(found)
    meta["checks"] = [c for c in meta.get("checks", []) if c["field"] != field]
    return _save_and_result(listing, meta, 0, broker_id)


# ---------------------------------------------------------------- requirement results


def _title(listing: dict) -> str:
    price = amount(listing)
    if listing.get("deal") == "sale":
        money_text = f"₹{money(price)}" if price else "price not said"
    else:
        money_text = f"₹{inr(price)}/month" if price else "rent not said"
    bhk = f"{listing['bhk']}BHK" if listing.get("bhk") else "Flat"
    return f"{bhk} · {listing.get('locality') or 'Area not said'} · {money_text}"


def requirement_fields(req: dict, found: set[str], fuzzy: dict | None = None,
                       options: list[str] | None = None) -> list[dict]:
    """Field chips for a requirement (green / yellow / grey / red), each with a confidence."""
    fields = []
    for name, label in REQ_LABELS.items():
        value = req.get(name)
        item = {"name": name, "label": label, "value": value, "status": "grey", "question": None,
                "confidence": None}
        if name == "deal" or value not in (None, []):
            item.update(status="green", confidence=1.0)
        elif name == "localities" and "localities" in found:
            item.update(status="red", question="Area not recognised — pick from the list / "
                                               "Area teliyaledu — list lo select cheyyandi",
                        options=options or areas.names(store.DEFAULT_BROKER))
            new_area_offer(item, req.get("locality_heard"))
        elif name in REQ_QUESTIONS:
            item.update(status="yellow", question=REQ_QUESTIONS[name])
        fields.append(item)
    return apply_confidence(fields, set(), fuzzy)


def run_requirement(text_en: str, text_original: str, source: str, language: str,
                    stt_ms: int = 0, two_readers: bool = False,
                    broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Parse a client requirement and return matching listings ("Ask your inventory")."""
    start = perf_counter()
    req, found = read_requirement(text_en, text_original, two_readers, broker_id, language)
    fuzzy = fuzzy_for(req, [(text_en, None), (text_original, language)], "requirement", broker_id)
    parse_ms = _ms(start)
    start = perf_counter()
    top = match_requirement(req, store.list_listings(broker_id))
    matches = [
        {"listing_id": listing["id"], "title": _title(listing), "score": points,
         "reasons": reasons,
         "whatsapp_url": wa_link(client_message(listing, req.get("name"), language))}
        for listing, points, reasons in top
    ]
    match_ms = _ms(start)
    shorts = [{"short": f"{listing['id']} {listing.get('locality') or ''} "
                        f"{money(amount(listing) or 0)}".replace("  ", " ")}
              for listing, _, _ in top]
    result = {
        "id": None,
        "kind": "requirement",
        "demo_mode": config.demo_mode(),
        "source": source,
        "language": language,
        "transcript_original": privacy.mask_phones(text_original),
        "transcript_en": privacy.mask_phones(text_en),
        "heard": privacy.safe_heard(heard_list(text_original, "requirement")),
        "timings_ms": {"stt": stt_ms, "parse": parse_ms, "match": match_ms,
                       "total": stt_ms + parse_ms + match_ms},
        "requirement": req,
        "fields": requirement_fields(req, found, fuzzy, areas.names(broker_id)),
        "checks": [],
        "readback": requirement_readback(req, shorts),
        "matches": matches,
        "share": requirement_share(req),
    }
    _measure(result, source)
    return result


def run_text(text: str, kind: str, source: str = "text",
             broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Typed or browser-spoken text: one reader, language guessed from the words."""
    language = detect_language(text)
    if kind == "requirement":
        return run_requirement(text, text, source, language, broker_id=broker_id)
    return run_listing(text, text, source, language, broker_id=broker_id)

