"""Parse a spoken listing or client requirement into structured fields.

Input is English (Sarvam translate) or romanized Telugu-English / Hindi-English / Kannada-English
(Sarvam transliteration, browser speech or typing). Areas come from the current city's list
(F12: Hyderabad = data/localities.json, Bengaluru = data/cities/bengaluru_localities.json). Hindi number words count only in Hindi text
(2+ Hindi marker words, or lang="hi-en"): "do" and "saath" are English and Hindi words. Both parsers return (data, found):
`found` holds only fields explicitly present in the text, never defaults such
as deal="rent" or property_type="flat".

Pipeline: mask + remove phone -> normalise phrases -> tokenise -> merge number
words into numbers -> claim unit-bound numbers (bhk, sqft, floor, dates) ->
read money fields near their keywords -> read word-based fields.
"""

from __future__ import annotations

import difflib
import json
import math
import re
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Iterator

from app.crypto import mask_phone as mask_digits

APP_DIR = Path(__file__).resolve().parent

# ---------------------------------------------------------------- vocabulary

RENT_KEYS = {"rent", "rental", "adde", "permonth", "kiraya", "kiraaya", "kiraye", "bhada",
             "bhaada", "baadige", "badige"}
PRICE_KEYS = {"price", "cost", "rate", "asking", "keemat", "kimat", "keemath"}
RUPEE_KEYS = {"inr"}   # "₹31,000" / "Rs 31000" with no other money word: the rent (or price)
DEPOSIT_KEYS = {"deposit", "advance", "jama"}
MAINT_KEYS = {"maintenance", "maint"}
BUDGET_KEYS = {"budget", "under", "upto", "below", "within", "max", "maximum", "varaku", "tak",
               "varege"}
MONEY_KEYS = RENT_KEYS | PRICE_KEYS | DEPOSIT_KEYS | MAINT_KEYS | {"budget"}
SENTENCE_END = {".", ";", "!", "?"}
LIST_SEPARATORS = {"or", "leda", "and", ",", "/", "ya", "aur", "athava"}
IMMEDIATE = {"immediately", "immediate", "readytomove", "ventane", "vente", "turant", "abhi"}
HINDI_MIN_MARKERS = 2
FUZZY_SURE = 0.92  # a fuzzy match below this similarity is shown amber "check", not green
MIN_AMOUNT = 500  # smaller numbers near "rent" are stray words, not money
# Short units that count only right after a number ("92L", "1.2 crs"); the long forms
# (lakh, lakhs, lac, lacs, laksha, lakshalu, crore, crores, cr, koti, kotlu) are in lang/*.json.
SHORT_UNITS = {"l": 100_000, "crs": 10_000_000}
LAKH = 100_000

# Words that are never part of a locality name (used to keep fuzzy matching honest).
NOT_PLACE = set("""
a an the in at near lo lo, ki ku tho undi undhi kavali ledu leda or and for on of to is it
there this that our my your good nice prime main posh new old gated community society
apartment apartments building complex flat flats house villa plot land area city hyderabad
floor floors rent rental sale sell deposit advance maintenance price budget bhk sqft month
months family bachelors bachelor only owner client brother anna sir madam semi fully
furnished unfurnished facing parking car bike lift ready from available needs wants needed
looking total front back side road metro office shop commercial independent individual
dhaggara daggara please call contact details number phone with without also very
bhaiya bhai mein hai hain khali khaali sirf liye chahiye chaahiye kiraya kiraaya kiraye bhada
manzil gaadi chalega wala wali milega abhi turant jama mahine mahina tak aur
bengaluru bangalore alli ide illa beku beda baadige badige maarata matra ge varege athava inda
houdu tingalu eshtu elli maadi
""".split())

PROPERTY_PATTERNS = [
    ("villa", r"\bvillas?\b"),
    ("plot", r"\b(?:open\s+)?plots?\b|\bland\b"),
    ("commercial", r"\bcommercial\b|\boffice\s+space\b|\bshops?\b"),
    ("independent house", r"\b(?:independent|individual)\s+house\b|\bhouse\b"),
    ("flat", r"\bflats?\b|\bapartments?\b"),
]
NOTE_PATTERNS = [
    ("lift", r"\blifts?\b|\belevator\b"),
    ("gated community", r"\bgated\b"),
    ("power backup", r"\bpower\s+back\s*up\b|\bgenerator\b"),
    ("pool", r"\b(?:swimming\s+)?pool\b"),
    ("gym", r"\bgym\b"),
    ("near metro", r"\bmetro\b"),
]
SALE_RE = (r"\b(?:sale|sell|selling|resale|ammakaniki|ammakam|ammutunnaru|ammutaru"
           r"|bechna|bechni|bechne|bechenge|bikau|bikaau|maarata|maratakke)\b")
BUY_RE = r"\b(?:buy|buying|purchase|kontaniki|konali|konadaniki|kharidna|khareedna)\b"
RENT_DEAL_RE = (r"\bfor\s+rent(?:al)?\b|\bon\s+rent\b|\btolet\b|\badde\s+ki\b"
                r"|\b(?:kiraya|kiraaya|kiraye|bhada|bhaada|baadige|badige)\b")

# Phrase rewrites applied to the lowercased text before tokenising.
REWRITES = [
    (r"₹", " inr "),
    (r"\b(?:rs|inr)\b\.?", " inr "),
    (r"(?<=\d),(?=\d)", ""),
    (r"(?<=\d)\s+k\b", "k"),
    (r"(\d)(?!k\b)([a-z])", r"\1 \2"),
    (r"\bsq(?:uare)?\.?\s*(?:feet|foot|ft|fts)\b\.?|\bsft\b|\bsquarefeet\b", " sqft "),
    (r"\b(?:two|2)[\s-]*wheelers?\b|\bscoot(?:er|y)s?\b|\bbikes?\b", " bike "),
    (r"\bper\s+month\b|\bmonthly\b", " permonth "),
    (r"\bup\s*to\b", " upto "),
    (r"\bb\s*h\s*k'?s?\b", " bhk "),
    (r"\bsingle\s+bed\s*rooms?\b", " 1 bhk "),
    (r"\bdouble\s+bed\s*rooms?\b", " 2 bhk "),
    (r"\btriple\s+bed\s*rooms?\b", " 3 bhk "),
    (r"\bbed\s*rooms?\b", " bhk "),
    (r"\bready\s+to\s+move(?:\s+in)?\b", " readytomove "),
    (r"\b(north|south)[\s-]+(east|west)\b", r" \1\2 "),
    (r"\ba\s+(lakh|lac|crore|thousand|hundred)\b", r" one \1"),
    (r"\bto[\s-]?let\b", " tolet "),
    (r"\bmanzil\b", " floor "),
    (r"\bsecurity\s+deposit\b", " deposit "),
    (r"\bsecurity\b(?=\s*\d)", " deposit "),
]
TOKEN_RE = re.compile(r"\d+(?:\.\d+)?k\b|\d+(?:\.\d+)?|[a-z]+(?:'[a-z]+)?|[.,;!?/]")
PHONE_RE = re.compile(r"(?<![\d+])(?:\+?91[\s-]*)?([6-9](?:[\s-]*\d){9})(?!\d)")


@lru_cache
def _lang(code: str) -> dict:
    """Load app/lang/<code>.json."""
    return json.loads((APP_DIR / "lang" / f"{code}.json").read_text(encoding="utf-8"))


HYDERABAD, BENGALURU = "Hyderabad", "Bengaluru"
CITY_FILES = {HYDERABAD: "localities.json", BENGALURU: "cities/bengaluru_localities.json"}
CITY_NAMES = {"bengaluru": BENGALURU, "bangalore": BENGALURU, "bengalooru": BENGALURU,
              "blr": BENGALURU, "hyderabad": HYDERABAD}
_city: ContextVar[str] = ContextVar("cheeti_city", default=HYDERABAD)


def city_key(city: str | None) -> str:
    """'bangalore' / 'Bengaluru' -> 'Bengaluru'; anything else (or nothing) -> 'Hyderabad'."""
    return CITY_NAMES.get(" ".join((city or "").lower().split()), HYDERABAD)


def current_city() -> str:
    """The city whose areas the parser uses now (the request's broker; default Hyderabad)."""
    return _city.get()


def set_city(city: str | None) -> Token:
    """Set the current city (the middleware does this per request); returns the reset token."""
    return _city.set(city_key(city))


@contextmanager
def use_city(city: str | None) -> Iterator[str]:
    """`with use_city("Bengaluru"):` parse and match with Bengaluru's areas."""
    token = set_city(city)
    try:
        yield _city.get()
    finally:
        _city.reset(token)


@lru_cache
def _places(city: str) -> list[dict]:
    return json.loads((APP_DIR / "data" / CITY_FILES[city]).read_text(encoding="utf-8"))


def localities(city: str | None = None) -> list[dict]:
    """Known localities of `city` (default: the current city): [{name, aliases, near, zone}]."""
    return _places(city_key(city) if city else _city.get())


def alias_key(text: str) -> str:
    """'Hi-Tech  City' -> 'hi tech city' (how aliases are compared)."""
    return " ".join(re.sub(r"[^a-z ]", " ", (text or "").lower()).split())


def _aliases_of(places: list[dict] | tuple[dict, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for loc in places:
        out[alias_key(loc["name"])] = loc["name"]
        for alias in loc.get("aliases", []):
            out[alias_key(alias)] = loc["name"]
    out.pop("", None)
    return out


@lru_cache
def _city_aliases(city: str) -> dict[str, str]:
    return _aliases_of(_places(city))


def _alias_map() -> dict[str, str]:
    """Lowercase alias (and name) -> canonical locality name (current city)."""
    return _city_aliases(_city.get())


def _every_alias() -> set[str]:
    """Aliases of every city (words the number fuzzy-matcher must never touch)."""
    return {alias for city in CITY_FILES for alias in _city_aliases(city)}


def is_hindi(text: str) -> bool:
    """2+ different Hindi marker words ('Kondapur mein 2BHK khali hai')."""
    words = set(re.findall(r"[a-z]+", (text or "").lower()))
    return len(words & _vocab()["hi_markers"]) >= HINDI_MIN_MARKERS


@lru_cache
def _vocab() -> dict:
    """Merged English + Telugu + Kannada (+ Hindi words that clash with nothing) vocabulary.
    Kannada number words (F12) clash with nothing English or Telugu, so they always count."""
    en, te, hi, kn = _lang("en"), _lang("te"), _lang("hi"), _lang("kn")
    ordinals = {**en["ordinals"], **te["ordinals"], **hi["ordinals"], **kn["ordinals"]}
    protected = (set(ordinals) | set(en["months"]) | NOT_PLACE | _every_alias()
                 | set(kn["markers"]))
    hi_numbers = {**hi["numbers"], **hi["fractions"]}
    return {
        "numbers": {**en["numbers"], **te["numbers"], **te["fractions"], **kn["numbers"]},
        "hi_numbers": hi_numbers,
        "modifiers": hi["modifiers"],
        "multipliers": {**en["multipliers"], **te["multipliers"], **hi["multipliers"],
                        **kn["multipliers"]},
        "ordinals": ordinals,
        "months": en["months"],
        "month_words": (set(en["month_words"]) | set(te["month_words"]) | set(hi["month_words"])
                        | set(kn["month_words"])),
        "directions": {**en["directions"], **te["directions"]},
        "te_directions": te["directions"],
        "fuzzy": [w for w in {**te["numbers"], **te["multipliers"]} if len(w) >= 5],
        "hi_fuzzy": [w for w in {**hi_numbers, **hi["multipliers"]} if len(w) >= 5],
        "protected": protected | set(hi_numbers) | set(hi["modifiers"]),
        "hi_markers": set(hi["markers"]),
        "kn_markers": set(kn["markers"]),
    }


# ---------------------------------------------------------------- tokens


@dataclass
class Tok:
    """One token; `value` is set for numbers, `used` once a field claims it.

    `src` is the normalised words the token came from ("iravai enimidi velu");
    `field` names the field that claimed it (for the "Heard:" line).
    """

    text: str
    value: float | None = None
    used: bool = False
    src: str = ""
    field: str | None = None
    extra: dict | None = None
    fuzzy: float | None = None   # lowest similarity of a fuzzily matched word in `src`

    @property
    def is_num(self) -> bool:
        return self.value is not None


def _as_int(value: float) -> int | float:
    """28000.0 -> 28000; keep real fractions."""
    return int(value) if float(value).is_integer() else value


def mask_phone(text: str) -> tuple[str, str | None]:
    """Remove the first 10-digit phone number; return (text, '98XXXXXX10' or None)."""
    match = PHONE_RE.search(text)
    if not match:
        return text, None
    masked = mask_digits(match.group(1))
    return text[: match.start()] + " , " + text[match.end():], masked


def normalise(text: str) -> str:
    """Lowercase and rewrite common phrases into single tokens."""
    out = text.lower()
    for pattern, repl in REWRITES:
        out = re.sub(pattern, repl, out)
    return out


@lru_cache(maxsize=8192)
def _classify(word: str, hindi: bool = False) -> tuple[str, float] | None:
    """('k'|'digit'|'mult'|'word'|'mod', value) for number-ish words, else None.
    Hindi number words and modifiers (saadhe, sawa, paune) count only when `hindi`."""
    vocab = _vocab()
    if re.fullmatch(r"\d+(?:\.\d+)?k", word):
        return "k", float(word[:-1]) * 1000
    if re.fullmatch(r"\d+(?:\.\d+)?", word):
        return "digit", float(word)
    if word in SHORT_UNITS:
        return "unit", float(SHORT_UNITS[word])
    if word in vocab["multipliers"]:
        return "mult", float(vocab["multipliers"][word])
    if word in vocab["numbers"]:
        return "word", float(vocab["numbers"][word])
    if hindi and word in vocab["hi_numbers"]:
        return "word", float(vocab["hi_numbers"][word])
    if hindi and word in vocab["modifiers"]:
        return "mod", float(vocab["modifiers"][word])
    close = _fuzzy_word(word, hindi)
    return _classify(close[0], hindi) if close else None


@lru_cache(maxsize=8192)
def _fuzzy_word(word: str, hindi: bool = False) -> tuple[str, float] | None:
    """(known number word, similarity) for a misspelt number word ('padhyenmidhi')."""
    vocab = _vocab()
    if len(word) < 5 or not word.isalpha() or word in vocab["protected"]:
        return None
    if word in vocab["numbers"] or word in vocab["multipliers"]:
        return None
    pool = vocab["fuzzy"] + (vocab["hi_fuzzy"] if hindi else [])
    close = difflib.get_close_matches(word, pool, n=1, cutoff=0.85)
    if not close:
        return None
    return close[0], round(difflib.SequenceMatcher(None, word, close[0]).ratio(), 2)


def _fits(current: float, value: float) -> bool:
    """Can `value` be added to `current` ("twenty" + "eight", "hundred" + "twenty")?"""
    if value < 1:
        return float(current).is_integer()
    return current > value and current % (10 ** len(str(int(value)))) == 0


def _smaller_mult_ahead(words: list[str], j: int, last_mult: float,
                        hindi: bool = False) -> bool:
    """After "one lakh", does "twenty thousand" follow (a smaller multiplier)?"""
    while j < len(words):
        c = _classify(words[j], hindi)
        if c is None or c[0] == "k":
            return False
        if c[0] in ("mult", "unit"):
            return c[1] < last_mult
        j += 1
    return False


def _read_number(words: list[str], i: int, hindi: bool = False) -> tuple[float | None, int]:
    """Read one number starting at words[i]; return (value, next index).

    Hindi modifiers change the next number: 'saadhe teen hazaar' = 3500,
    'sawa lakh' = 125000, 'paune do' = 1.75."""
    total = current = 0.0
    last_mult = math.inf
    has = False
    offset = 0.0
    j = i
    while j < len(words):
        c = _classify(words[j], hindi)
        if c is not None and c[0] == "mod":
            nxt = _classify(words[j + 1], hindi) if j + 1 < len(words) else None
            if current or offset or not nxt or nxt[0] not in ("word", "digit", "mult"):
                break
            offset, j = c[1], j + 1
            continue
        if c is None:
            nxt = _classify(words[j + 1], hindi) if j + 1 < len(words) else None
            if words[j] == "and" and has and nxt and nxt[0] != "k":
                j += 1
                continue
            break
        kind, val = c
        if kind == "unit":
            if not has:   # a lone "l" is a letter, not a lakh
                break
            kind = "mult"
        if kind == "k":
            if has:
                break
            return val, j + 1
        if kind == "mult" and offset and not current:
            current, offset = 1 + offset, 0.0   # "sawa lakh" = 1.25 lakh
        if kind == "mult":
            if val == 100:
                current = (current or 1) * 100
            elif val >= last_mult:
                break
            else:
                total += (current or 1) * val
                current, last_mult = 0.0, val
            has, j = True, j + 1
            continue
        if current and (kind == "digit" or not _fits(current, val)):
            break
        if not current and total and not _smaller_mult_ahead(words, j, last_mult, hindi):
            break
        current += val + offset
        offset = 0.0
        has, j = True, j + 1
    return (total + current if has else None), j


def tokenize(text: str, hindi: bool = False) -> list[Tok]:
    """Normalised text -> tokens with number words merged into values."""
    words = TOKEN_RE.findall(text)
    toks: list[Tok] = []
    i = 0
    while i < len(words):
        value, j = _read_number(words, i, hindi)
        if value is None:
            toks.append(Tok(words[i], src=words[i]))
            i += 1
        else:
            scores = [f[1] for w in words[i:j] if (f := _fuzzy_word(w, hindi))]
            toks.append(Tok(str(_as_int(value)), value, src=" ".join(words[i:j]),
                            fuzzy=min(scores) if scores else None))
            i = j
    return toks


def _joined(toks: list[Tok]) -> str:
    """Tokens back to one string for regex checks."""
    return " " + " ".join(t.text for t in toks) + " "


# ---------------------------------------------------------------- numbers by unit


def _claim(tok: Tok, field: str | None = None) -> int | float:
    tok.used = True
    tok.field = field
    return _as_int(tok.value)


def _bhk_values(toks: list[Tok]) -> list[int]:
    """Numbers right before "bhk": "2 bhk" -> [2]; "2 or 3 bhk" -> [2, 3]."""
    for i, t in enumerate(toks):
        if t.text != "bhk" or i == 0:
            continue
        j = i - 1
        values: list[int] = []
        while j >= 0 and toks[j].is_num and not toks[j].used and 1 <= toks[j].value <= 10:
            values.insert(0, int(_claim(toks[j], "bhk")))
            if j >= 2 and toks[j - 1].text in LIST_SEPARATORS and toks[j - 2].is_num:
                j -= 2
            else:
                break
        if values:
            return values
    return []


def _area(toks: list[Tok]) -> int | None:
    """Number right before "sqft" ("1200 sft"), else right after it ("2bhk sft 1200")."""
    for i, t in enumerate(toks):
        if t.text == "sqft" and i and toks[i - 1].is_num and not toks[i - 1].used:
            return int(_claim(toks[i - 1], "area_sqft"))
    for i, t in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if t.text == "sqft" and nxt and nxt.is_num and not nxt.used and 100 <= nxt.value <= 20000:
            return int(_claim(nxt, "area_sqft"))
    return None


def _floor(toks: list[Tok]) -> int | None:
    """'3rd floor', 'third floor', 'moodo floor', 'ground floor', '3 floor'."""
    ordinals = _vocab()["ordinals"]
    for i, t in enumerate(toks):
        if t.text not in ("floor", "floors") or i == 0:
            continue
        prev = toks[i - 1]
        if prev.text in ordinals:
            prev.field, prev.extra = "floor", {"value": ordinals[prev.text]}
            return ordinals[prev.text]
        if prev.text in ("st", "nd", "rd", "th") and i >= 2 and toks[i - 2].is_num:
            return int(_claim(toks[i - 2], "floor"))
        if prev.is_num and not prev.used and prev.value <= 100:
            return int(_claim(prev, "floor"))
    return None


def _is_day(tok: Tok) -> bool:
    return tok.is_num and not tok.used and float(tok.value).is_integer() and 1 <= tok.value <= 31


def _next_date(today: date, month: int, day: int) -> date | None:
    """The next date with this month/day on or after today."""
    try:
        when = date(today.year, month, day)
        return when if when >= today else date(today.year + 1, month, day)
    except ValueError:
        return None


def _date(toks: list[Tok], today: date, field: str = "available_from") -> date | None:
    """'December 10', '10th December', 'December padi', 'immediately', 'next month'."""
    months = _vocab()["months"]
    for i, t in enumerate(toks):
        month = months.get(t.text)
        if not month:
            continue
        day_tok = toks[i + 1] if i + 1 < len(toks) and _is_day(toks[i + 1]) else None
        month_first = day_tok is not None
        if day_tok is None:
            j = i - 1
            if j >= 0 and toks[j].text == "of":
                j -= 1
            if j >= 0 and toks[j].text in ("st", "nd", "rd", "th"):
                j -= 1
            if j >= 0 and _is_day(toks[j]):
                day_tok = toks[j]
        when = _next_date(today, month, int(day_tok.value)) if day_tok else None
        if when:
            day_tok.used, day_tok.field = True, field
            day_tok.extra = {"value": when.isoformat()}
            if month_first:
                day_tok.src = f"{t.src} {day_tok.src}"
            return when
    texts = [t.text for t in toks]
    for t in toks:
        if t.text in IMMEDIATE:
            t.field, t.extra = field, {"value": today.isoformat()}
            return today
    if any(a == "next" and b == "month" for a, b in zip(texts, texts[1:])):
        return date(today.year + today.month // 12, today.month % 12 + 1, 1)
    return None


def _amount_index(toks: list[Tok], keys: set[str], window: int = 5) -> int | None:
    """Index of the unused number nearest after (then before) a keyword."""
    hits = [i for i, t in enumerate(toks) if t.text in keys]
    for direction in (1, -1):
        for i in hits:
            j = i + direction
            while 0 <= j < len(toks) and abs(j - i) <= window:
                t = toks[j]
                if t.text in SENTENCE_END or (t.text == "," and (direction < 0 or j > i + 1)):
                    break
                if t.text in MONEY_KEYS and t.text not in keys:
                    break
                if t.is_num and not t.used:
                    return j
                j += direction
    return None


def _amount(toks: list[Tok], keys: set[str], field: str) -> int | None:
    """Money amount near a keyword (ignores stray small numbers)."""
    j = _amount_index(toks, keys)
    if j is None or toks[j].value < MIN_AMOUNT:
        return None
    return int(_claim(toks[j], field))


def _rupee_amount(toks: list[Tok], field: str) -> int | None:
    """The amount right after '₹' / 'Rs' ("AVAILABLE 2 BHK ₹31,000")."""
    for i, t in enumerate(toks[:-1]):
        nxt = toks[i + 1]
        if t.text in RUPEE_KEYS and nxt.is_num and not nxt.used and nxt.value >= MIN_AMOUNT:
            return int(_claim(nxt, field))
    return None


GUESS_CONFIDENCE = 0.6   # a lone amount with no money word: shown amber "check", never green


def _lone_amount(toks: list[Tok], field: str) -> int | None:
    """Exactly one unclaimed rent-sized number ("for rent in Alwal, 2 BHK, 15,000") -> a guess.
    The token is marked fuzzy so the chip asks the broker to check it."""
    nums = [t for t in toks if t.is_num and not t.used and t.field is None
            and 1000 <= t.value <= 1_000_000 and not 1900 <= t.value <= 2100]
    if len(nums) != 1:
        return None
    nums[0].fuzzy = GUESS_CONFIDENCE
    return int(_claim(nums[0], field))


def _big_amount(toks: list[Tok], field: str) -> int | None:
    """First unused amount said with lakh/crore ("92L", "92 lakhs", "1.2 Cr", "koti")."""
    for tok in toks:
        if tok.is_num and not tok.used and tok.value >= LAKH and len(tok.src.split()) > 1:
            last = _classify(tok.src.split()[-1]) or _classify(tok.src.split()[-2])
            if last and last[0] in ("mult", "unit") and last[1] >= LAKH:
                return int(_claim(tok, field))
    return None


def _sale_price(toks: list[Tok], price: int | None, rent: int | None) -> int | None:
    """For a sale, the amount is the price, never rent: rent's number moves to price,
    or a lakh/crore amount without a keyword ("3BHK for sale, 92L") becomes the price."""
    if price is None and rent is not None:
        for tok in toks:
            if tok.field == "rent":
                tok.field = "price"
        return rent
    for tok in toks:
        if tok.field == "rent":
            tok.field = None
    return price if price is not None else _big_amount(toks, "price")


def _deposit(toks: list[Tok], rent: int | None) -> int | None:
    """'deposit 56000', or 'advance 2 months' / 'advance rendu nelalu' = 2 x rent."""
    j = _amount_index(toks, DEPOSIT_KEYS)
    if j is None:
        return None
    value = toks[j].value
    next_tok = toks[j + 1] if j + 1 < len(toks) else None
    is_months_word = next_tok is not None and next_tok.text in _vocab()["month_words"]
    if is_months_word or value <= 12:
        toks[j].used = True
        if not rent:
            return None
        toks[j].field = "deposit"
        toks[j].extra = {"value": int(value * rent), "months": _as_int(value)}
        if is_months_word:
            toks[j].src = f"{toks[j].src} {next_tok.src}"
        return int(value * rent)
    return int(_claim(toks[j], "deposit")) if value >= MIN_AMOUNT else None


# ---------------------------------------------------------------- word fields


def _first_pattern(text: str, patterns: list[tuple[str, str]]) -> str | None:
    for value, pattern in patterns:
        if re.search(pattern, text):
            return value
    return None


def _property_type(text: str) -> str | None:
    return _first_pattern(text, PROPERTY_PATTERNS)


def _facing(text: str) -> str | None:
    """'east facing', 'facing north-east', 'toorpu'."""
    vocab = _vocab()
    english = "|".join(sorted(_lang("en")["directions"], key=len, reverse=True))
    m = re.search(rf"\b({english})\s+fac(?:ing|e)\b|\bfacing\s+({english})\b", text)
    if m:
        return vocab["directions"][m.group(1) or m.group(2)]
    for word, direction in vocab["te_directions"].items():
        if re.search(rf"\b{word}\b", text):
            return direction
    return None


def _furnishing(text: str) -> str | None:
    return _first_pattern(text, [
        ("semi", r"\bsemi\b"),
        ("unfurnished", r"\bunfurnished\b|\b(?:non|not|un)\s+furnished\b|\bbare\s+shell\b"),
        ("full", r"\bfurnished\b|\bfully\s+furnished\b"),
    ])


def _parking(text: str) -> str | None:
    return _first_pattern(text, [
        ("none", r"\bno\s+(?:car\s+)?parking\b|\bparking\s+(?:ledu|not\s+available|nahi|illa)\b"
                 r"|\bwithout\s+parking\b"),
        ("car", r"\bcars?\s+park|\bparking\s+(?:for\s+)?cars?\b|\bcovered\s+car\b"
                r"|\bgaa?di\s+(?:ki\s+)?parking\b"),
        ("bike", r"\bbike\b"),
    ])


def _tenant(text: str) -> str | None:
    return _first_pattern(text, [
        ("family", r"\bfamil(?:y|ies)\s+(?:only|ki\s+matrame|matrame)\b"
                   r"|\bonly\s+(?:for\s+)?famil(?:y|ies)\b|\bno\s+bachelors?\b"
                   r"|\bbachelors?\s+(?:not\s+allowed|no|nahi)\b|\bsirf\s+famil(?:y|ies)\b"
                   r"|\bfamil(?:y|ies)\s+ke\s+liye\b|\bfamil(?:y|ies)\s+ge\s+matra\b"),
        ("any", r"\bbachelors?\s+(?:allowed|ok|okay|fine|also|chalega|chalenge|bhi)\b"
                r"|\banyone\b|\banybody\b"
                r"|\bany\s+(?:tenant|one)\b|\bfamil(?:y|ies)\s+(?:or|and|leda)\s+bachelors?\b"
                r"|\bbachelors?\s+(?:or|and|leda)\s+famil(?:y|ies)\b|\ball\s+allowed\b"),
        ("bachelor", r"\bbachelors?\b"),
        ("family", r"\bfamil(?:y|ies)\b"),
    ])


def _notes(text: str) -> str | None:
    found = [name for name, pattern in NOTE_PATTERNS if re.search(pattern, text)]
    return ", ".join(found) or None


def _name_after(text: str, keyword: str, skip: set[str]) -> str | None:
    """'owner Suresh', "owner's name is Suresh", 'owner peru Suresh' -> 'Suresh'."""
    m = re.search(
        rf"\b{keyword}(?:'s|s)?\s+(?:name\s+(?:is\s+)?|peru\s+|is\s+|garu\s+)?([A-Za-z]+)",
        text, re.IGNORECASE,
    )
    if not m or m.group(1).lower() in skip:
        return None
    word = m.group(1)
    return word[0].upper() + word[1:].lower()


NAME_SKIP = {"name", "is", "peru", "number", "phone", "garu", "ki", "ku", "details", "contact",
             "will", "says", "said", "needs", "wants", "requirement", "looking", "kosam",
             "kavali", "has", "wants", "the", "a"}


# ---------------------------------------------------------------- localities


def _scored_localities(toks: list[Tok], areas: list[dict] | tuple[dict, ...] = ()
                       ) -> list[tuple[str, float, str]]:
    """[(name, similarity, words heard)] in order of appearance; similarity 1.0 = exact.

    `areas` are the broker's own learned areas, matched like the built-in list."""
    aliases = {**_alias_map(), **_aliases_of(areas)} if areas else _alias_map()
    keys = list(aliases)
    taken = [False] * len(toks)
    hits: list[tuple[int, str, float, str]] = []

    def window(i: int, size: int) -> str | None:
        win = toks[i:i + size]
        if len(win) < size or any(taken[i + k] or not t.text.isalpha() for k, t in enumerate(win)):
            return None
        return " ".join(t.text for t in win)

    def scan(match) -> None:
        for i in range(len(toks)):
            for size in (3, 2, 1):
                phrase = window(i, size)
                got = match(phrase) if phrase else None
                if got:
                    hits.append((i, got[0], got[1], phrase))
                    for k in range(size):
                        taken[i + k] = True
                    break

    def exact(phrase: str) -> tuple[str, float] | None:
        return (aliases[phrase], 1.0) if phrase in aliases else None

    def fuzzy(phrase: str) -> tuple[str, float] | None:
        words = phrase.split()
        if len(phrase.replace(" ", "")) < 5 or any(w in NOT_PLACE for w in words):
            return None
        if any(w in _vocab()["hi_markers"] | _vocab()["kn_markers"] for w in words):   # "karna" is not Kapra
            return None
        close = difflib.get_close_matches(phrase, keys, n=1, cutoff=0.8)
        if not close:
            return None
        return aliases[close[0]], round(difflib.SequenceMatcher(None, phrase, close[0]).ratio(), 2)

    scan(exact)
    scan(fuzzy)
    out: list[tuple[str, float, str]] = []
    for _, name, score, phrase in sorted(hits):
        if name not in [o[0] for o in out]:
            out.append((name, score, phrase))
    return out


PLACE_BEFORE = ("lo", "mein", "alli")   # "Xyzpuram lo", "Xyzpuram mein", "Xyzpura alli"
PLACE_AFTER = ("in", "at", "near")    # "in Xyzpuram"


def heard_place(toks: list[Tok]) -> str | None:
    """The words of an area we did not recognise: 'in Shanti Nagar' -> 'Shanti Nagar'."""
    for i, t in enumerate(toks):
        words: list[str] = []
        if t.text in PLACE_AFTER:
            j = i + 1
            while j < len(toks) and len(words) < 3 and _place_like(toks[j], bool(words)):
                words.append(toks[j].text)
                j += 1
        elif t.text in PLACE_BEFORE:
            j = i - 1
            while j >= 0 and len(words) < 3 and _place_like(toks[j], bool(words)):
                words.insert(0, toks[j].text)
                j -= 1
        if words:
            return " ".join(w[0].upper() + w[1:] for w in words)
    return None


def _place_like(tok: Tok, more: bool = False) -> bool:
    """Could this word be (part of) an area name? `more`: a 2nd/3rd word ('Nagar') may be short."""
    vocab = _vocab()
    word = tok.text
    return (word.isalpha() and len(word) >= (3 if more else 4) and word not in NOT_PLACE
            and word not in vocab["months"] and word not in vocab["ordinals"]
            and word not in vocab["hi_markers"] and word not in vocab["kn_markers"]
            and _classify(word) is None
            and not tok.is_num)


# ---------------------------------------------------------------- public API


def _prepare(text: str, lang: str | None = None) -> tuple[str, str | None, list[Tok]]:
    """Return (original text without phone, masked phone, tokens)."""
    original, phone = mask_phone(text or "")
    hindi = lang == "hi-en" or is_hindi(original)
    return original, phone, tokenize(normalise(original), hindi)


def _as_date(today: date | str | None) -> date:
    if today is None:
        return date.today()
    return date.fromisoformat(today) if isinstance(today, str) else today


def parse_listing(text: str, today: date | str | None = None, areas: list[dict] | tuple[dict, ...] = (),
                  lang: str | None = None) -> tuple[dict, set[str]]:
    """Parse a spoken property listing. Returns (data, found).

    `areas`: the broker's learned areas; `lang`: 'hi-en' turns on Hindi numbers for short
    answers ('pachchees hazaar') that have no Hindi marker words of their own."""
    data, found, _toks, _fuzzy = _parse_listing(text, today, areas, lang)
    return data, found


def parse_full(text: str, today: date | str | None = None, kind: str = "listing",
               areas: list[dict] | tuple[dict, ...] = (), lang: str | None = None) -> tuple[dict, set[str], dict]:
    """(data, found, fuzzy). `fuzzy` = {field: {"score": 0.85, "heard": "kondapr"}} for
    fields read only through fuzzy matching (a misspelt area or number word)."""
    parser = _parse_requirement if kind == "requirement" else _parse_listing
    data, found, _toks, fuzzy = parser(text, today, areas, lang)
    return data, found, fuzzy


def _fuzzy_fields(toks: list[Tok], places: list[tuple[str, float, str]],
                  place_field: str) -> dict[str, dict]:
    """Fields whose value came from a fuzzy match, with the similarity and the words heard."""
    out: dict[str, dict] = {}
    for tok in toks:
        if tok.field and tok.fuzzy is not None:
            out[tok.field] = {"score": tok.fuzzy, "heard": tok.src}
    fuzzy_places = [p for p in places if p[1] < 1.0]
    if place_field == "locality" and places and places[0][1] < 1.0:
        out["locality"] = {"score": places[0][1], "heard": places[0][2]}
    elif place_field == "localities" and fuzzy_places:
        worst = min(fuzzy_places, key=lambda p: p[1])
        out["localities"] = {"score": worst[1], "heard": worst[2]}
    return out


def _parse_listing(text: str, today: date | str | None, areas: list[dict] | tuple[dict, ...] = (),
                   lang: str | None = None) -> tuple[dict, set[str], list[Tok], dict]:
    today = _as_date(today)
    original, phone, toks = _prepare(text, lang)
    joined = _joined(toks)

    bhk = _bhk_values(toks)
    area = _area(toks)
    floor = _floor(toks)
    available = _date(toks, today)
    rent = _amount(toks, RENT_KEYS, "rent")
    price = _amount(toks, PRICE_KEYS, "price")
    maintenance = _amount(toks, MAINT_KEYS, "maintenance")
    if rent is None and price is None:
        rent = _rupee_amount(toks, "rent")
    deposit = _deposit(toks, rent)
    if rent is None and price is None and re.search(RENT_DEAL_RE, _joined(toks)):
        rent = _lone_amount(toks, "rent")
    scored = _scored_localities(toks, areas)
    places = [name for name, _s, _h in scored]
    sale = re.search(SALE_RE, joined) is not None
    if sale:
        price, rent = _sale_price(toks, price, rent), None
    ptype = _property_type(joined)

    data = {
        "deal": "sale" if sale else "rent",
        "property_type": ptype or "flat",
        "bhk": bhk[0] if bhk else None,
        "locality": places[0] if places else None,
        "area_sqft": area,
        "floor": floor,
        "rent": rent,
        "price": price,
        "deposit": deposit,
        "maintenance": maintenance,
        "furnishing": _furnishing(joined),
        "facing": _facing(joined),
        "parking": _parking(joined),
        "tenant": _tenant(joined),
        "available_from": available.isoformat() if available else None,
        "owner_name": _name_after(original, "owner", NAME_SKIP),
        "phone_masked": phone,
        "notes": _notes(joined),
    }
    found = {k for k, v in data.items() if v is not None and k not in ("deal", "property_type")}
    if sale or re.search(RENT_DEAL_RE, joined):
        found.add("deal")
    if ptype:
        found.add("property_type")
    heard = None if places else heard_place(toks)
    if heard:
        found.add("locality")  # said but not recognised -> red "New area? Add ..."
        data["locality_heard"] = heard
    return data, found, toks, _fuzzy_fields(toks, scored, "locality")


def parse_requirement(text: str, today: date | str | None = None, areas: list[dict] | tuple[dict, ...] = (),
                      lang: str | None = None) -> tuple[dict, set[str]]:
    """Parse a spoken client requirement. Returns (data, found)."""
    data, found, _toks, _fuzzy = _parse_requirement(text, today, areas, lang)
    return data, found


def _parse_requirement(text: str, today: date | str | None, areas: list[dict] | tuple[dict, ...] = (),
                       lang: str | None = None) -> tuple[dict, set[str], list[Tok], dict]:
    today = _as_date(today)
    original, _phone, toks = _prepare(text, lang)
    joined = _joined(toks)

    bhk = _bhk_values(toks)
    move_in = _date(toks, today, "move_in")
    budget = (_amount(toks, BUDGET_KEYS, "budget")
              or _amount(toks, RENT_KEYS | PRICE_KEYS, "budget"))
    scored = _scored_localities(toks, areas)
    places = [name for name, _s, _h in scored]
    sale = re.search(SALE_RE, joined) or re.search(BUY_RE, joined)
    parking = _parking(joined)

    data = {
        "name": _name_after(original, "client", NAME_SKIP),
        "deal": "sale" if sale else "rent",
        "bhk": bhk,
        "localities": places,
        "budget": budget,
        "parking": parking,
        "tenant": _tenant(joined),
        "move_in": move_in.isoformat() if move_in else None,
        "furnishing": _furnishing(joined),
    }
    found = {k for k, v in data.items() if v not in (None, []) and k != "deal"}
    if sale or re.search(RENT_DEAL_RE, joined):
        found.add("deal")
    heard = None if places else heard_place(toks)
    if heard:
        found.add("localities")
        data["locality_heard"] = heard
    return data, found, toks, _fuzzy_fields(toks, scored, "localities")


# ---------------------------------------------------------------- "Heard:" spans


def _word_pattern(word: str) -> str:
    """Regex for one normalised word as it may appear in the original text."""
    k = re.fullmatch(r"(\d+(?:\.\d+)?)k", word)
    if k:
        return _word_pattern(k.group(1)) + r"\s?k\b"
    if re.fullmatch(r"\d+(?:\.\d+)?", word):
        body = "".join(re.escape(c) + (",?" if c.isdigit() else "") for c in word)
        return rf"(?<![\d,]){body.rstrip(',?')}(?!\d)"
    return rf"\b{re.escape(word)}\b"


def _locate(src: str, text: str, start: int) -> re.Match | None:
    """Find the original words for a token's `src` at or after `start`."""
    words = src.split()
    pattern = _word_pattern(words[0]) if words else ""
    for prev, word in zip(words, words[1:]):
        if word in SHORT_UNITS or (prev[0].isdigit() and word.isalpha()):
            # "92L", "1.2Cr": the unit may be glued to the number
            pattern += rf"[\s,.\-]*{re.escape(word)}\b"
        else:
            pattern += r"[\s,.\-]+" + _word_pattern(word)
    return re.compile(pattern, re.IGNORECASE).search(text, start) if pattern else None


def heard_numbers(text: str, today: date | str | None = None,
                  kind: str = "listing") -> list[dict]:
    """Numbers Cheeti understood, as exact pieces of `text`, in order.

    [{"text": "iravai enimidi velu", "value": 28000, "field": "rent"}, ...];
    deposits given as months also carry "months".
    """
    parser = _parse_requirement if kind == "requirement" else _parse_listing
    _data, _found, toks, _fuzzy = parser(text, today)
    items: list[dict] = []
    pos = 0
    for tok in toks:
        if not tok.field or not tok.src:
            continue
        match = _locate(tok.src, text or "", pos)
        if not match:
            continue
        pos = match.end()
        item = {"text": match.group(0), "value": _as_int(tok.value) if tok.is_num else None,
                "field": tok.field}
        item.update(tok.extra or {})
        items.append(item)
    return items


# ---------------------------------------------------------------- field status

LABELS = {
    "deal": "Deal", "property_type": "Type", "bhk": "BHK", "locality": "Locality",
    "rent": "Rent", "price": "Price", "deposit": "Deposit", "maintenance": "Maintenance",
    "area_sqft": "Area (sq ft)", "floor": "Floor", "furnishing": "Furnishing",
    "facing": "Facing", "parking": "Parking", "tenant": "Tenant",
    "available_from": "Available from", "owner_name": "Owner", "notes": "Notes",
}
QUESTIONS = {
    "deal": ("Rent or sale?", "Adde aa, ammakam aa?"),
    "bhk": ("How many BHK?", "Enni BHK?"),
    "locality": ("Which area?", "Ye area?"),
    "rent": ("What's the rent?", "Rent enta?"),
    "price": ("What's the price?", "Price enta?"),
    "area_sqft": ("How many square feet?", "Enni square feet?"),
}
RED_LOCALITY_QUESTION = "Area not recognised — pick from the list / Area teliyaledu — list lo select cheyyandi"
NICE_FIELDS = ["deposit", "area_sqft", "floor", "furnishing", "facing", "parking", "tenant",
               "available_from"]
EXTRA_FIELDS = ["property_type", "maintenance", "owner_name", "notes"]


def question(field: str) -> str | None:
    """'What's the rent? / Rent enta?' for a field, if it has one."""
    pair = QUESTIONS.get(field)
    return f"{pair[0]} / {pair[1]}" if pair else None


def must_fields(data: dict) -> list[str]:
    """MUST fields for this listing (price instead of rent for a sale)."""
    return ["deal", "bhk", "locality", "price" if data.get("deal") == "sale" else "rent"]


def _field(name: str, value, status: str, q: str | None = None) -> dict:
    return {"name": name, "label": LABELS[name], "value": value, "status": status, "question": q,
            "confidence": 1.0 if status == "green" and value not in (None, []) else None}


def new_area_offer(item: dict, heard: str | None) -> None:
    """Red locality chip: offer 'New area? Add '<words>'' when we kept the words heard."""
    if heard:
        item["heard"] = heard
        item["add_label"] = f"New area? Add '{heard}'"


def apply_confidence(fields: list[dict], disputed: set[str] | frozenset = frozenset(),
                     fuzzy: dict | None = None) -> list[dict]:
    """Amber "check" (status yellow) for a value read only by fuzzy matching (similarity under
    0.92) or that the two readers disagreed on; `confidence` = that similarity (0.5 if disputed)."""
    fuzzy = fuzzy or {}
    for item in fields:
        name = item["name"]
        if item["value"] in (None, []):
            continue
        hit = fuzzy.get(name)
        if hit and hit.get("score", 1.0) < FUZZY_SURE:
            item["confidence"] = hit["score"]
            item["status"] = "yellow"
            item["question"] = item.get("question") or question(name) or (
                f"Is it {item['value']}? / {item['value']} aa?")
            item["check"] = f"Heard '{hit.get('heard', '')}' — check it"
        if name in disputed:
            item["confidence"] = min(item.get("confidence") or 1.0, 0.5)
            item["status"] = "yellow"
            item["question"] = question(name)
    return fields


def listing_fields(data: dict, found: set[str], disputed: set[str] = frozenset(),
                   fuzzy: dict | None = None, options: list[str] | None = None) -> list[dict]:
    """Field chips: green found, yellow MUST missing/disputed/fuzzy, grey not said, red locality.

    `options`: area names for the red chip's picker (default: the built-in list)."""
    fields: list[dict] = []
    for name in must_fields(data):
        value = data.get(name)
        if name == "locality" and value is None and "locality" in found:
            item = _field(name, None, "red", RED_LOCALITY_QUESTION)
            item["options"] = options or [loc["name"] for loc in localities()]
            new_area_offer(item, data.get("locality_heard"))
        elif name == "deal":
            said = found & {"deal", "rent", "price"}
            item = _field(name, value, "green" if said else "yellow", None if said else question(name))
        elif value is None:
            item = _field(name, None, "yellow", question(name))
        else:
            item = _field(name, value, "green")
        fields.append(item)
    for name in NICE_FIELDS:
        value = data.get(name)
        fields.append(_field(name, value, "green") if value is not None
                      else _field(name, None, "grey"))
    for name in EXTRA_FIELDS:
        if data.get(name) is not None and (name != "property_type" or name in found):
            fields.append(_field(name, data[name], "green"))
    return apply_confidence(fields, disputed, fuzzy)
