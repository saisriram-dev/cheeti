"""Optional second reader (OPT-A): Gemini fills listing fields the rules left empty.

Only on when GEMINI_API_KEY and GEMINI_MODEL are both set. The rules always win:
Gemini is asked only about fields that are still empty, its answer is checked
field by field (unknown keys and bad values are dropped) and any error or a
5 s timeout means "rules only". The API key goes in a header, never in a URL or log.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import date, timedelta

import httpx

from app import config
from app.parse import NOTE_PATTERNS, localities

log = logging.getLogger("cheeti")

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TIMEOUT_S = 5.0
HOT_TIMEOUT_S = 2.0         # voice note / Talk turn: a person is waiting
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="gemini")

INT_RANGES = {
    "bhk": (1, 10), "area_sqft": (100, 100_000), "floor": (0, 100),
    "rent": (1_000, 10_000_000), "price": (100_000, 10_000_000_000),
    "deposit": (1_000, 100_000_000), "maintenance": (100, 1_000_000),
}
CHOICES = {
    "furnishing": ["full", "semi", "unfurnished"],
    "facing": ["east", "west", "north", "south", "north-east", "north-west",
               "south-east", "south-west"],
    "parking": ["car", "bike", "none"],
    "tenant": ["family", "bachelor", "any"],
}
TEXT_FIELDS = ("locality", "available_from", "owner_name", "notes")
FILLABLE = (*INT_RANGES, *CHOICES, *TEXT_FIELDS)
NOTE_NAMES = [name for name, _ in NOTE_PATTERNS]
LISTING_SIGNS = {"bhk", "locality", "rent", "price", "area_sqft"}   # rules saw a listing
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .']{0,39}$")


def enabled() -> bool:
    """Gemini is used only when both its key and model are set."""
    return config.llm_enabled()


# ---------------------------------------------------------------- what to ask


def missing_fields(data: dict) -> list[str]:
    """Fillable fields the rules left empty (rent only for rent, price only for sale)."""
    skip = "rent" if data.get("deal") == "sale" else "price"
    return [name for name in FILLABLE if name != skip and data.get(name) in (None, "", [])]


def _schema(fields: list[str]) -> dict:
    """JSON output schema: one nullable property per field asked about."""
    props: dict[str, dict] = {}
    for name in fields:
        if name in INT_RANGES:
            props[name] = {"type": "INTEGER", "nullable": True}
        elif name in CHOICES:
            props[name] = {"type": "STRING", "enum": CHOICES[name], "nullable": True}
        elif name == "notes":
            props[name] = {"type": "ARRAY", "items": {"type": "STRING", "enum": NOTE_NAMES},
                           "nullable": True}
        else:
            props[name] = {"type": "STRING", "nullable": True}
    return {"type": "OBJECT", "properties": props}


def _prompt(text: str, today: date, fields: list[str]) -> str:
    return (
        "You read a Hyderabad property broker's listing and return JSON only.\n"
        f"Fill ONLY these fields: {', '.join(fields)}.\n"
        "Use null for anything not clearly stated. Never guess. Never include phone numbers.\n"
        "Money and areas are plain integers in rupees / sq ft (28k -> 28000, 1.2 crore -> 12000000).\n"
        "floor: 0 = ground floor. available_from: YYYY-MM-DD "
        f"(today is {today.isoformat()}). locality: the Hyderabad area name.\n"
        f"Listing: {text}"
    )


def request_body(text: str, today: date, fields: list[str]) -> dict:
    """Gemini generateContent body: JSON output mode, no sampling settings."""
    return {
        "contents": [{"role": "user", "parts": [{"text": _prompt(text, today, fields)}]}],
        "generationConfig": {"responseMimeType": "application/json",
                             "responseSchema": _schema(fields)},
    }


# ---------------------------------------------------------------- calling Gemini


def _post(body: dict) -> dict:
    """POST to Gemini and return the JSON object it wrote. Raises on any problem."""
    model = (config.gemini_model() or "").removeprefix("models/")
    with httpx.Client(timeout=TIMEOUT_S) as client:
        response = client.post(URL.format(model=model), json=body,
                               headers={"x-goog-api-key": config.gemini_key() or ""})
    response.raise_for_status()
    text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    answer = json.loads(text)
    if not isinstance(answer, dict):
        raise ValueError("Gemini did not return a JSON object")
    return answer


CACHE_SIZE = 256
_cache: OrderedDict[str, dict] = OrderedDict()


def _cache_key(text: str, today: date, fields: list[str]) -> str:
    """Same model + day + text + missing fields = the same request, so the same answer.
    Hashed: the text itself is not kept as a key (it is in memory only, like stt._cache)."""
    raw = json.dumps([config.gemini_model(), today.isoformat(), sorted(fields), text], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def clear_cache() -> None:
    _cache.clear()


def ask(text: str, today: date, fields: list[str], timeout: float | None = None) -> dict:
    """Raw Gemini answer, or {} on any error or after TIMEOUT_S (or `timeout`) seconds.
    Good answers are cached (a re-sent voice note or the same typed text costs ~0.7 s of
    Gemini each time otherwise); errors and timeouts are not, so a retry asks again."""
    key = _cache_key(text, today, fields)
    if key in _cache:
        _cache.move_to_end(key)
        return dict(_cache[key])
    wait = min(TIMEOUT_S, timeout) if timeout else TIMEOUT_S
    future = _pool.submit(_post, request_body(text, today, fields))
    try:
        answer = future.result(timeout=wait)
        _cache[key] = dict(answer)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
        return answer
    except FutureTimeout:
        log.warning("Gemini timed out after %.1f s; using rules only", wait)
    except httpx.HTTPStatusError as exc:
        log.warning("Gemini HTTP %s; using rules only", exc.response.status_code)
    except Exception as exc:  # network, bad JSON, odd shape: rules only
        log.warning("Gemini failed (%s); using rules only", type(exc).__name__)
    return {}


# ---------------------------------------------------------------- checking the answer


def _whole_number(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return value if isinstance(value, int) else None


def _locality(value) -> str | None:
    """Only a known locality name or alias, returned as its canonical name."""
    if not isinstance(value, str):
        return None
    wanted = value.strip().lower()
    for loc in localities():
        if wanted in [loc["name"].lower(), *(a.lower() for a in loc.get("aliases", []))]:
            return loc["name"]
    return None


def _date(value, today: date) -> str | None:
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        return None
    ok = today - timedelta(days=31) <= day <= today + timedelta(days=730)
    return day.isoformat() if ok else None


def _owner(value) -> str | None:
    """A short name: letters only (so never a phone number)."""
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())
    return name if NAME_RE.match(name) and len(name.split()) <= 3 else None


def _notes(value) -> str | None:
    items = value if isinstance(value, list) else [value]
    keep = [n for n in NOTE_NAMES if n in {str(i).strip().lower() for i in items}]
    return ", ".join(keep) or None


def clean(answer: dict, fields: list[str], today: date) -> dict:
    """Valid values for the fields asked about. Unknown keys and bad values are dropped."""
    out: dict = {}
    for name in fields:
        value = answer.get(name)
        if value is None:
            continue
        if name in INT_RANGES:
            number = _whole_number(value)
            low, high = INT_RANGES[name]
            good = number if number is not None and low <= number <= high else None
        elif name in CHOICES:
            good = value if value in CHOICES[name] else None
        elif name == "locality":
            good = _locality(value)
        elif name == "available_from":
            good = _date(value, today)
        elif name == "owner_name":
            good = _owner(value)
        else:
            good = _notes(value)
        if good is not None:
            out[name] = good
    return out


def must_missing(data: dict) -> bool:
    """A MUST field (bhk, locality, rent / price) is still empty after the rules."""
    money = "price" if data.get("deal") == "sale" else "rent"
    return any(data.get(name) in (None, "", []) for name in ("bhk", "locality", money))


def fill(data: dict, found: set[str], text: str, today: date,
         hot: bool = False) -> tuple[dict, set[str]]:
    """Fill the rules' empty fields from Gemini. Rules always win; errors -> unchanged.

    hot=True (a voice note or Talk turn, someone is waiting): ask only when a MUST field is
    still missing, and wait at most HOT_TIMEOUT_S."""
    if not enabled() or not (text or "").strip() or not found & LISTING_SIGNS:
        return data, found   # off, empty, or chatter ("Ok anna"): no call
    if hot and not must_missing(data):
        return data, found   # the card is complete enough: no 0.7 s Gemini wait
    fields = missing_fields(data)
    if not fields:
        return data, found
    extra = clean(ask(text, today, fields, HOT_TIMEOUT_S if hot else None), fields, today)
    if not extra:
        return data, found
    log.info("Gemini filled: %s", ", ".join(sorted(extra)))
    return {**data, **extra}, found | set(extra)


# ---------------------------------------------------------------- Talk mode replies


TALK_INTENTS = ["details", "yes", "no", "done", "dont_know", "repeat", "cancel", "unclear"]
TALK_FIELDS = [name for name in FILLABLE if name not in ("owner_name", "notes")]


def _talk_prompt(question: str, answer: str, today: date) -> str:
    return (
        "A Hyderabad property broker is answering an assistant's question by voice or text, "
        "in Telugu, English, Hindi or a mix (romanized). Return JSON only.\n"
        "intent: details = gives property details; yes = agrees / save it; no = disagrees / "
        "wants a change; done = nothing more to add; dont_know = does not know this value; "
        "repeat = asks to hear the question again; cancel = wants to stop without saving; "
        "unclear = none of these.\n"
        "fields: only values clearly stated in the answer, else null. Never guess. "
        "Money in rupees as integers (28 velu / 28 thousand -> 28000, 1.2 crore -> 12000000). "
        f"locality: a Hyderabad area name. Today is {today.isoformat()}.\n"
        f"Question: {question}\nAnswer: {answer}"
    )


def talk_understand(question: str, answer: str, today: date) -> dict:
    """Gemini's reading of one Talk-mode reply: {'intent', 'fields'} (fields checked like
    the listing reader's), or {} when Gemini is off, fails, times out or answers oddly."""
    if not enabled() or not (answer or "").strip():
        return {}
    body = {
        "contents": [{"role": "user", "parts": [{"text": _talk_prompt(question, answer, today)}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": {
            "type": "OBJECT", "required": ["intent"],
            "properties": {"intent": {"type": "STRING", "enum": TALK_INTENTS},
                           "fields": _schema(TALK_FIELDS)}}},
    }
    future = _pool.submit(_post, body)
    try:
        raw = future.result(timeout=TIMEOUT_S)
    except Exception as exc:  # timeout, HTTP, bad JSON: the rules' answer stands
        log.warning("Gemini talk reading failed (%s)", type(exc).__name__)
        return {}
    intent = raw.get("intent")
    if intent not in TALK_INTENTS:
        return {}
    fields = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    return {"intent": intent, "fields": clean(fields, TALK_FIELDS, today)}
