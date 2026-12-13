"""Talk mode (F06): a hands-free conversation that builds one listing, turn by turn.

Cheeti asks for the missing MUST fields one at a time (bhk, locality, rent/price), asks once
for extras, reads the listing back and saves it on "haan". Sessions live in memory only
(15-minute TTL, at most 200) and belong to the broker who started them.

F06b: the language is decided again on every turn (a hand-picked language wins, then the
language Sarvam heard, then the words; short answers keep the language). Every line has a
caption (`say`, romanized for the screen) and a `voice` text (Telugu in Telugu script, with
broker English words like rent/BHK/parking left in English letters: Sarvam sounds best so).
F12: Kannada-English ("kn"): captions romanized ("Baadige eshtu?"), the voice in Kannada script.
"""

from __future__ import annotations

import difflib
import re
import secrets
import threading
import time

from app import areas, auth, llm, metrics, pipeline, store
from app.parse import listing_fields, localities, normalise, parse_listing, tokenize
from app.share import first_name, floor_text, listing_readback
from app.util.errors import CheetiError

TTL_SECONDS = 15 * 60
MAX_SESSIONS = 200
MAX_TURNS = 8
SMALL_RENT = 500  # "rent iravai enimidi" (28) means 28 thousand
LANGUAGES = ("te-en", "hi-en", "en", "kn-en")
FROM_SARVAM = {"te-IN": "te-en", "hi-IN": "hi-en", "kn-IN": "kn-en", "en-IN": "en"}
SHORT_WORDS = 3   # an answer this short with no language words never flips the language

# What Cheeti SAYS (voice): te in Telugu script.
LINES: dict[str, dict[str, str]] = {
    "start": {"te": "చెప్పండి అన్నా, ఏ property?", "hi": "Boliye, kaunsi property hai?",
              "en": "Tell me about the property.", "kn": "ಹೇಳಿ ಗುರು, ಯಾವ property?"},
    "bhk": {"te": "ఎన్ని BHK?", "hi": "Kitne BHK?", "en": "How many BHK?", "kn": "ಎಷ್ಟು BHK?"},
    "locality": {"te": "ఎక్కడ?", "hi": "Kahan pe?", "en": "Which area?", "kn": "ಎಲ್ಲಿ?"},
    "rent": {"te": "Rent ఎంత?", "hi": "Kiraya kitna?", "en": "What's the rent?",
             "kn": "ಬಾಡಿಗೆ ಎಷ್ಟು?"},
    "price": {"te": "Price ఎంత?", "hi": "Keemat kitni?", "en": "What's the price?",
              "kn": "ಬೆಲೆ ಎಷ್ಟು?"},
    "extras": {"te": "ఇంకా ఏమైనా? Deposit, parking, family ఆ bachelors ఆ?",
               "hi": "Aur kuch? Deposit, parking, family ya bachelors?",
               "en": "Anything else? Deposit, parking, family or bachelors?",
               "kn": "ಇನ್ನೇನು? Deposit, parking?"},
    "confirm": {"te": "Save చేయనా?", "hi": "Save karun?", "en": "Shall I save it?",
                "kn": "Save ಮಾಡ್ಲಾ?"},
    "change": {"te": "ఏం మార్చాలి?", "hi": "Kya badlun?", "en": "What should I change?",
               "kn": "ಏನು ಬದಲಿಸಲಿ?"},
    "again": {"te": "అర్థం కాలేదు అన్నా.", "hi": "Samjha nahi.", "en": "Sorry, I didn't catch that.",
              "kn": "ಅರ್ಥ ಆಗಲಿಲ್ಲ ಗುರು."},
    "skip": {"te": "సరే అన్నా, తర్వాత చెప్పండి.", "hi": "Theek hai, baad mein bata dena.",
             "en": "Okay, you can add it later.", "kn": "ಸರಿ ಗುರು, ಆಮೇಲೆ ಹೇಳಿ."},
    "go_on": {"te": "చెప్పండి అన్నా.", "hi": "Boliye.", "en": "Go ahead.", "kn": "ಹೇಳಿ ಗುರು."},
    "unknown_area": {"te": "ఆ area నాకు తెలియదు.", "hi": "Yeh area mujhe nahi pata.",
                     "en": "I don't know that area.", "kn": "ಆ area ನನಗೆ ಗೊತ್ತಿಲ್ಲ."},
    "skip_hint": {"te": "తెలియకపోతే 'తెలియదు' అనండి.", "hi": "Pata nahi toh 'pata nahi' boliye.",
                  "en": "If you don't know, just say 'skip'.",
                  "kn": "ಗೊತ್ತಿಲ್ಲ ಅಂದ್ರೆ 'ಗೊತ್ತಿಲ್ಲ' ಅನ್ನಿ."},
    "cancelled": {"te": "సరే అన్నా, cancel చేశాను. ఏమీ save చేయలేదు.",
                  "hi": "Theek hai, cancel kar diya. Kuch save nahi hua.",
                  "en": "Okay, cancelled. Nothing was saved.",
                  "kn": "ಸರಿ ಗುರು, cancel ಮಾಡಿದೆ. ಏನೂ save ಆಗಿಲ್ಲ."},
}
# What the screen SHOWS for kn (romanized, same words).
KN_CAPTIONS = {
    "start": "Heli guru, yaava property?", "bhk": "Eshtu BHK?", "locality": "Elli?",
    "rent": "Baadige eshtu?", "price": "Bele eshtu?", "extras": "Innenu? Deposit, parking?",
    "confirm": "Save maadla?", "change": "Enu badalisali?", "again": "Artha aagalilla guru.",
    "skip": "Sari guru, aamele heli.", "go_on": "Heli guru.",
    "unknown_area": "Aa area nanage gottilla.", "skip_hint": "Gottilla andre 'gottilla' anni.",
    "cancelled": "Sari guru, cancel maadide. Enu save aagilla.",
}
# Kannada examples (caption = voice: romanized), like HINTS.
KN_HINTS = {
    "start": "Udaharanege: Koramangala alli 2BHK, baadige 38 saavira.",
    "bhk": "Udaharanege: 2 BHK.", "locality": "Udaharanege: Koramangala.",
    "rent": "Udaharanege: 25 saavira.", "price": "Udaharanege: 80 laksha.",
    "extras": "Udaharanege: aaru tingalu advance, car parking ide. Illa andre 'illa' anni.",
    "confirm": "'Houdu' athava 'illa' heli.", "change": "Udaharanege: baadige 37 saavira.",
}
# What the screen SHOWS for te (romanized, same words).
TE_CAPTIONS = {
    "start": "Cheppandi Anna, e property?", "bhk": "Enni BHK?", "locality": "Ekkada?",
    "rent": "Rent enta?", "price": "Price enta?",
    "extras": "Inka emaina? Deposit, parking, family aa bachelors aa?",
    "confirm": "Save cheyyana?", "change": "Emi marchali?", "again": "Ardham kaaledu Anna.",
    "skip": "Sare Anna, tarvata cheppandi.", "go_on": "Cheppandi Anna.",
    "unknown_area": "Aa area naaku teliyadu.", "skip_hint": "Teliyakapothe 'teliyadu' anandi.",
    "cancelled": "Sare Anna, cancel chesanu. Emi save cheyyaledu.",
}
# Telugu counting words for "N clients" (script, romanized).
TE_COUNT = {1: ("ఒక్క", "okka"), 2: ("ఇద్దరు", "iddaru"), 3: ("ముగ్గురు", "mugguru"),
            4: ("నలుగురు", "naluguru"), 5: ("ఐదుగురు", "aiduguru")}
# Examples Cheeti adds when it did not understand: (te caption, te voice, hi, en).
HINTS = {
    "start": ("Udaharanaki: Kondapur lo 2BHK, rent 28 velu.",
              "ఉదాహరణకి: Kondapur లో 2BHK, rent 28 వేలు.",
              "Jaise: Kondapur mein 2BHK, kiraya 28 hazaar.",
              "For example: 2BHK in Kondapur, rent 28 thousand."),
    "bhk": ("Udaharanaki: 2 BHK.", "ఉదాహరణకి: 2 BHK.", "Jaise: 2 BHK.", "For example: 2 BHK."),
    "locality": ("Udaharanaki: Kondapur.", "ఉదాహరణకి: Kondapur.", "Jaise: Kondapur.",
                 "For example: Kondapur."),
    "rent": ("Udaharanaki: 25 velu.", "ఉదాహరణకి: 25 వేలు.", "Jaise: 25 hazaar.",
             "For example: 25 thousand."),
    "price": ("Udaharanaki: 80 lakshalu.", "ఉదాహరణకి: 80 లక్షలు.", "Jaise: 80 lakh.",
              "For example: 80 lakh."),
    "extras": ("Udaharanaki: advance 2 nelalu, car parking undi. Leda 'anthe' anandi.",
               "ఉదాహరణకి: advance 2 నెలలు, car parking ఉంది. లేదా 'అంతే' అనండి.",
               "Jaise: deposit 2 mahine, car parking. Ya 'bas' boliye.",
               "For example: deposit 2 months, car parking. Or say 'that's all'."),
    "confirm": ("'Avunu' leda 'kaadu' cheppandi.", "'అవును' లేదా 'కాదు' చెప్పండి.",
                "'Haan' ya 'nahi' boliye.", "Say 'yes' or 'no'."),
    "change": ("Udaharanaki: rent 27 velu.", "ఉదాహరణకి: rent 27 వేలు.",
               "Jaise: kiraya 27 hazaar.", "For example: rent 27 thousand."),
}
YES = {"haan", "ha", "han", "haa", "s", "ss", "yess", "ya", "avunu", "aunu", "avnu", "sare", "ok", "okay", "yes", "yeah",
       "yep", "correct", "save", "ji", "theek hai", "thik hai", "sure", "perfect", "right",
       "baagundi", "chesey", "cheyyi", "pettu", "save cheyyi", "save chey", "kar do", "go ahead",
       "houdu", "howdu", "hodu", "sari", "save maadi"}
NO = {"kaadu", "kadu", "kaadhu", "no", "nahi", "nahin", "change", "maarchu", "marchu", "badlo",
      "wrong", "tappu", "galat", "not correct", "mistake", "illa", "beda", "alla"}
CANCEL = {"cancel", "stop", "aapu", "vaddu", "rehne do", "ruko", "quit", "exit", "nillisi"}
DONE = {"ledu", "anthe", "no", "nothing", "bas", "nahi", "nahin", "that's it", "thats it",
        "that's all", "thats all", "nothing else", "no more", "enough", "chalu", "saalu",
        "emi ledu", "inka emi ledu", "itna hi", "bas itna", "illa", "ashte", "saaku", "enu illa"}
REPEAT = {"repeat", "again", "malli", "emannaru", "enti", "emi", "what", "sorry", "pardon",
          "kya", "phir se", "dobara", "once more", "come again", "huh"}
HELP = {"help", "emi cheppali", "ela cheppali", "what should i say", "what to say",
        "kya bolun", "kya bolna"}
TE_WORDS = {"naaku", "nenu", "meeru", "cheppu", "cheppandi", "malli", "inko", "konchem", "chala",
            "baagundi", "emi", "enti", "avunu", "kaadu", "anthe", "teliyadu", "chesey", "pettu"}
ENDINGS = ("Correct-aa?", "Is that right?")
# Side fields the parser can pick up from chatter; alone they don't answer a question.
WEAK_FIELDS = {"owner_name", "notes", "property_type", "deal"}
# "I don't know": skip that question (never ask it again in this talk). Also a language signal.
DONT_KNOW = {
    "te-en": {"teliyadu", "teliyadhu", "theliyadu", "theliyadhu", "telidu", "teliyaledu",
              "theliyaledu", "telvadu", "telvadhu", "telvad", "cheppalenu", "cheppalem",
              "tarvata chepta", "taruvata chepta", "tarvata cheptanu", "confirm ledu"},
    "hi-en": {"pata nahi", "pata nahin", "nahi pata", "nahin pata", "maloom nahi",
              "malum nahi", "pata nai", "baad mein", "baad me batata"},
    "kn-en": {"gottilla", "gotilla", "gottila", "gottilla guru", "aamele heltini",
              "amele heltini", "nantara heltini"},
    "en": {"don't know", "dont know", "do not know", "not sure", "no idea", "skip", "later",
           "will tell later", "tell you later", "not decided", "unknown"},
}

_sessions: dict[str, dict] = {}
_lock = threading.Lock()


class TalkError(CheetiError):
    """A turn that can't run: message + HTTP status for the route."""


# ---------------------------------------------------------------- sessions


def _prune(now: float) -> None:
    """Drop expired sessions; keep at most MAX_SESSIONS - 1 (oldest out)."""
    for sid in [s for s, v in _sessions.items() if now - v["seen"] > TTL_SECONDS]:
        del _sessions[sid]
    while len(_sessions) >= MAX_SESSIONS:
        del _sessions[min(_sessions, key=lambda s: _sessions[s]["seen"])]


def _get(session_id: str, broker_id: str) -> dict:
    """This broker's live session, else TalkError 404 (also for another broker's id)."""
    with _lock:
        session = _sessions.get(session_id or "")
        now = time.time()
        if not session or session["broker_id"] != broker_id or now - session["seen"] > TTL_SECONDS:
            raise TalkError("This talk has ended. Start a new one.", 404)
        session["seen"] = now
        return session


def check_language(language: str | None) -> str | None:
    """A hand-picked language ('te-en' / 'hi-en' / 'en'), None for Auto; TalkError if unknown."""
    if language in (None, "", "auto"):
        return None
    if language not in LANGUAGES:
        raise TalkError("Language must be auto, " + ", ".join(LANGUAGES))
    return language


def broker_language(broker_id: str) -> str:
    """The broker's language from their profile, if Talk mode speaks it (else English)."""
    broker = auth.get_broker(broker_id) or {}
    language = broker.get("language") or "te-en"
    return language if language in LANGUAGES else "en"


def start(broker_id: str, kind: str = "listing", language: str | None = None) -> dict:
    """New session -> {session_id, state: listening, asking, language, say, voice}."""
    if kind != "listing":
        raise TalkError("Talk mode does listings for now")
    language = check_language(language) or broker_language(broker_id)
    sid = secrets.token_urlsafe(16)
    say, voice = _line("start")
    session = {"id": sid, "broker_id": broker_id, "seen": time.time(), "turns": 0,
               "state": "listening", "asking": "start", "language": language,
               "data": None, "found": set(), "checks": [], "texts_en": [], "texts_original": [],
               "result": None, "say": say, "voice": voice}
    with _lock:
        _prune(time.time())
        _sessions[sid] = session
    return {"session_id": sid, "state": "listening", "asking": "start", "language": language,
            "say": _shown(say, language), "voice": _shown(voice, language)}


def _shown(lines: dict, language: str) -> dict:
    """The lines sent to the app: Kannada ("kn") only in a Kannada-English talk."""
    return lines if language == "kn-en" else {k: v for k, v in lines.items() if k != "kn"}


def reset() -> None:
    """Forget every session (tests)."""
    with _lock:
        _sessions.clear()


# ---------------------------------------------------------------- reading answers


def _phrase_in(text: str, words: set[str]) -> bool:
    """Is any word / phrase from `words` said as whole words in `text`?"""
    low = " " + " ".join(re.findall(r"[a-z']+", text.lower())) + " "
    return any(f" {w} " in low for w in words)


def _first_number(*texts: str, hindi: bool = False) -> int | None:
    """First number said in any of the texts (digits, English, Telugu or Hindi number words)."""
    for text in texts:
        for tok in tokenize(normalise(text or ""), hindi):
            if tok.is_num:
                return int(tok.value)
    return None


def _fuzzy_locality(*texts: str, learned: list[dict] = ()) -> str | None:
    """Closest known locality (built-in or the broker's own) to the answer or any of its words."""
    names = {}
    for loc in [*localities(), *learned]:
        names[loc["name"].lower()] = loc["name"]
        for alias in loc["aliases"]:
            names[alias.lower()] = loc["name"]
    for text in texts:
        words = re.findall(r"[a-z]+", (text or "").lower())
        for phrase in [" ".join(words), *words]:
            if len(phrase) < 4:
                continue
            close = difflib.get_close_matches(phrase, list(names), n=1, cutoff=0.7)
            if close:
                return names[close[0]]
    return None


def _hindi(session: dict) -> bool:
    return session.get("language") == "hi-en"


def _read_answer(text_en: str, text_original: str, draft: dict, session: dict) -> dict:
    """Fields explicitly said in an answer (both readers; months-deposit uses the draft rent).
    In a Hindi talk, Hindi number words count even in a short answer ('pachchees hazaar')."""
    learned = areas.learned(session["broker_id"])
    lang = session.get("language")
    new, found = parse_listing(text_en, pipeline.today(), learned, lang)
    if text_original and text_original != text_en:
        backup, backup_found = parse_listing(text_original, pipeline.today(), learned, lang)
        new, found, _ = pipeline.merge_readers(new, found, backup, backup_found)
    pipeline._with_months_deposit(draft, text_en, new, found)
    if text_original != text_en:
        pipeline._with_months_deposit(draft, text_original, new, found)
    return {name: new[name] for name in found if new.get(name) is not None}


def _merge(session: dict, said: dict) -> set[str]:
    """Merge said fields into the draft; drop their disputes. Returns the changed names."""
    data, found = session["data"], session["found"]
    for name, value in said.items():
        data[name] = value
        found.add(name)
    if "price" in said and data.get("deal") == "sale":
        data["rent"] = None
    session["checks"] = [c for c in session["checks"] if c["field"] not in said]
    return set(said)


def _fallback(session: dict, asking: str, text_en: str, text_original: str) -> dict:
    """Nothing parsed: take the first number (bhk/rent/price) or a fuzzy locality."""
    if asking in ("bhk", "rent", "price"):
        number = _first_number(text_en, text_original, hindi=_hindi(session))
        if number is None or number <= 0:
            return {}
        if asking == "rent" and number < SMALL_RENT:
            number *= 1000
        return {asking: number}
    if asking == "locality":
        name = _fuzzy_locality(text_original, text_en,
                               learned=areas.learned(session["broker_id"]))
        return {"locality": name} if name else {}
    return {}


# ---------------------------------------------------------------- the conversation


def _missing(session: dict) -> str | None:
    """Next MUST field to ask: bhk, locality, then rent (or price for a sale)."""
    data = session["data"]
    money = "price" if data.get("deal") == "sale" else "rent"
    skipped = session.get("skipped", set())
    return next((name for name in ("bhk", "locality", money)
                 if data.get(name) is None and name not in skipped), None)


def _fields(session: dict) -> list[dict]:
    disputed = {c["field"] for c in session["checks"]}
    return listing_fields(session["data"], session["found"], disputed,
                          options=areas.names(session["broker_id"]))


def _readback(session: dict) -> dict:
    return listing_readback(session["data"], _fields(session))


def _body(text: str) -> str:
    """Read-back without its closing question ("Is that right?", or "Which area?" when a
    skipped field is still open)."""
    for end in (*ENDINGS, "Sahi hai?", "Sari na?"):
        if text.endswith(end):
            return text[: -len(end)].rstrip()
    return re.sub(r"\s*[^.?!]*\?$", "", text) if text.endswith("?") else text


def dont_know(*texts: str) -> str | None:
    """The language of an "I don't know" answer ('te-en' / 'hi-en' / 'en'), else None."""
    for language, phrases in DONT_KNOW.items():
        if any(_phrase_in(text, phrases) for text in texts):
            return language
    return None


# ---------------------------------------------------------------- lines (caption + voice)


def _line(key: str) -> tuple[dict, dict]:
    """(caption, voice) for a fixed line."""
    voice = dict(LINES[key])
    return {**voice, "te": TE_CAPTIONS[key], "kn": KN_CAPTIONS[key]}, voice


def _join(first: tuple[dict, dict], second: tuple[dict, dict]) -> tuple[dict, dict]:
    """Two lines spoken one after the other."""
    say = {k: f"{first[0][k]} {second[0][k]}" for k in second[0]}
    voice = {k: f"{first[1][k]} {second[1][k]}" for k in second[1]}
    return say, voice


def te_amount(amount: int | float, script: bool = True) -> str:
    """28000 -> '28 వేలు', 120000 -> '1 లక్ష 20 వేలు', 12000000 -> '1.2 కోట్లు'."""
    n = int(amount)
    words = (("కోటి", "కోట్లు", "లక్ష", "లక్షలు", "వేలు", "వెయ్యి", "వేల") if script else
             ("koti", "kotlu", "laksha", "lakshalu", "velu", "veyyi", "vela"))
    koti, kotlu, laksha, lakshalu, velu, veyyi, vela = words
    if n >= 10_000_000:
        crores = f"{n / 10_000_000:.2f}".rstrip("0").rstrip(".")
        return f"{crores} {koti if crores == '1' else kotlu}"
    if n >= 100_000:
        lakhs, thousands = n // 100_000, (n % 100_000) // 1000
        head = f"{lakhs} {laksha if lakhs == 1 else lakshalu}"
        return f"{head} {thousands} {velu}" if thousands else head
    if n >= 1000:
        thousands, rest = divmod(n, 1000)
        if rest:
            return f"{thousands} {vela} {rest}"
        return veyyi if thousands == 1 else f"{thousands} {velu}"
    return str(n)


def te_readback(data: dict, script: bool = True) -> str:
    """'Kondapur లో 2BHK, rent 28 వేలు, advance 56 వేలు, car parking ఉంది.' (or romanized)."""
    lo, ki, undi, ledu, only = (("లో", "కి", "ఉంది", "లేదు", "మాత్రమే") if script else
                                ("lo", "ki", "undi", "ledu", "matrame"))
    bhk = f"{data['bhk']}BHK" if data.get("bhk") else "flat"
    parts = [f"{data['locality']} {lo} {bhk}" if data.get("locality") else bhk]
    if data.get("deal") == "sale":
        parts[0] += f", sale {ki}"
        if data.get("price"):
            parts.append(f"price {te_amount(data['price'], script)}")
    elif data.get("rent"):
        parts.append(f"rent {te_amount(data['rent'], script)}")
    if data.get("deposit"):
        parts.append(f"advance {te_amount(data['deposit'], script)}")
    parking = data.get("parking")
    if parking in ("car", "bike"):
        parts.append(f"{parking} parking {undi}")
    elif parking == "none":
        parts.append(f"parking {ledu}")
    tenant = data.get("tenant")
    if tenant == "family":
        parts.append(f"family {ki} {only}")
    elif tenant == "bachelor":
        parts.append(f"bachelors {ki} ok")
    if data.get("furnishing") in ("full", "semi"):
        parts.append("fully furnished" if data["furnishing"] == "full" else "semi furnished")
    if data.get("floor") is not None:
        parts.append(floor_text(data["floor"]) or "")
    if data.get("area_sqft"):
        parts.append(f"{data['area_sqft']} sqft")
    return ", ".join(p for p in parts if p) + "."


def _confirm_lines(session: dict) -> tuple[dict, dict]:
    readback = _readback(session)
    en, hi, kn = _body(readback["en"]), _body(readback["hi"]), _body(readback["kn"])
    data = session["data"]
    say = {"te": f"{te_readback(data, False)} {TE_CAPTIONS['confirm']}",
           "hi": f"{hi} {LINES['confirm']['hi']}", "en": f"{en} {LINES['confirm']['en']}",
           "kn": f"{kn} {KN_CAPTIONS['confirm']}"}
    return say, {**say, "te": f"{te_readback(data)} {LINES['confirm']['te']}"}


def _saved_lines(result: dict) -> tuple[dict, dict]:
    matches = result.get("matches") or []
    if not matches:
        say = {"te": "Saved! Inka clients evaru match avvaledu.",
               "hi": "Save ho gaya! Abhi koi client match nahi hua.",
               "en": "Saved! No clients fit yet.",
               "kn": "Save aaytu! Innu yaava client match aagilla."}
        return say, {**say, "te": "Saved! ఇంకా clients ఎవరూ match అవ్వలేదు."}
    n, top = len(matches), first_name(matches[0]["name"]) or "client"
    script, roman = TE_COUNT.get(n, (str(n), str(n)))
    word = "client" if n == 1 else "clients"
    say = {"te": f"Saved! Ayipoyindi Anna — {roman} {word} ki saripotundi, {top} top.",
           "hi": f"Save ho gaya! {n} clients fit hain — top: {top}.",
           "en": f"Saved! {n} {'client fits' if n == 1 else 'clients fit'} — top: {top}.",
           "kn": f"Save aaytu! {n} {word} ge sariyaagide — top: {top}."}
    return say, {**say, "te": f"Saved! అయిపోయింది అన్నా! {script} {word} కి సరిపోతుంది — {top} top."}


# ---------------------------------------------------------------- the steps


def _ask(session: dict, asking: str, lines: tuple[dict, dict],
         prefix: tuple[dict, dict] | None = None) -> None:
    session["state"] = "confirm" if asking == "confirm" else "listening"
    session["asking"] = asking
    session["say"], session["voice"] = _join(prefix, lines) if prefix else lines
    session["plain"] = lines


def _next_question(session: dict, retry: bool = False) -> None:
    """Ask the next MUST field, the extras question once, or go to confirm."""
    field = _missing(session)
    if session["turns"] >= MAX_TURNS or (field is None and session.get("asked_extras")):
        _ask(session, "confirm", _confirm_lines(session))
    elif field == "locality" and "locality" in session["found"] and not session.get("misses"):
        _unknown_area(session)   # "2BHK in Xyzpuram": a place we don't know
    elif field:
        _ask(session, field, _line(field), _line("again") if retry else None)
    else:
        session["asked_extras"] = True
        _ask(session, "extras", _line("extras"))


def _first_turn(session: dict, text_en: str, text_original: str) -> None:
    data, found, checks = pipeline.read_listing(text_en, text_original, True,
                                                session["broker_id"], session["language"], hot=True)
    if not found and not session.get("misses", {}).get("start"):
        if _short(text_original, 3) and _said_any(REPEAT | HELP, text_original, text_en):
            session["turns"] -= 1
            _ask(session, "start", _join(_line("start"), _hint("start")))
            return
        _prompt_back(session, "start", _line("start"))   # "hello anna": tell me the property
        return
    session.update(data=data, found=set(found), checks=checks)
    _next_question(session)


def _save(session: dict) -> None:
    result = pipeline.save_new_listing(
        session["data"], session["found"], session["checks"],
        ". ".join(session["texts_en"]), ". ".join(session["texts_original"]),
        "talk", session["language"], broker_id=session["broker_id"])
    metrics.record(result, "talk")  # F10: a hands-free listing counts as one run
    say, voice = _saved_lines(result)
    session.update(state="saved", asking=None, result=result, say=say, voice=voice)


def _said_any(words: set[str], *texts: str) -> bool:
    return any(_phrase_in(text, words) for text in texts)


def _short(text: str, words: int = 4) -> bool:
    return len(re.findall(r"[a-z0-9']+", (text or "").lower())) <= words


def _question(session: dict) -> str:
    """The question Cheeti just asked, in English (for the AI reader)."""
    return session.get("voice", {}).get("en", "")


def understand(session: dict, text_en: str, text_original: str) -> tuple[str, dict]:
    """(intent, fields said) for one reply. intent: details, yes, no, done, dont_know,
    repeat, help, unclear. Rules first; Gemini only when the rules found nothing."""
    texts = (text_original, text_en)
    asking = session["asking"]
    said = (_read_answer(text_en, text_original, session["data"] or {}, session)
            if session["data"] else {})
    if asking in ("bhk", "locality", "rent", "price"):
        if asking not in said:
            said = {**_fallback(session, asking, text_en, text_original), **said}
        if not set(said) - WEAK_FIELDS:   # "owner tho matladi..." is not an owner called "Tho"
            said = {}
    if dont_know(*texts) and not said:
        return "dont_know", {}
    if said:
        return "details", said
    if _short(text_original) and _said_any(HELP, *texts):
        return "help", {}
    if asking in ("confirm", "change") and _said_any(NO, *texts):
        return "no", {}
    if _said_any(DONE, *texts):
        return "done", {}
    if _said_any(YES, *texts):
        return "yes", {}
    if _short(text_original, 3) and _said_any(REPEAT, *texts):
        return "repeat", {}
    ai = llm.talk_understand(_question(session), text_original or text_en, pipeline.today())
    if ai.get("fields"):
        return "details", ai["fields"]
    intent = ai.get("intent")
    return (intent, {}) if intent in ("yes", "no", "done", "dont_know", "repeat", "cancel") \
        else ("unclear", {})


def _hint(asking: str) -> tuple[dict, dict]:
    te_caption, te_voice, hi, en = HINTS[asking]
    kn = KN_HINTS[asking]
    return ({"te": te_caption, "hi": hi, "en": en, "kn": kn},
            {"te": te_voice, "hi": hi, "en": en, "kn": kn})


def _prompt_back(session: dict, asking: str, lines: tuple[dict, dict]) -> None:
    """Didn't understand: say so, ask again with an example; from the 2nd miss, how to skip."""
    if session["turns"] >= MAX_TURNS and session["data"] is not None and asking != "confirm":
        _ask(session, "confirm", _confirm_lines(session))   # long enough: read back what we have
        return
    misses = session.setdefault("misses", {})
    misses[asking] = misses.get(asking, 0) + 1
    out = lines
    if misses[asking] >= 2 or asking == "start":            # 2nd miss: add an example
        out = _join(out, _hint(asking))
    if misses[asking] >= 2 and asking in ("bhk", "locality", "rent", "price"):
        out = _join(out, _line("skip_hint"))
    _ask(session, asking, out, _line("again"))
    session["plain"] = lines


def _bare_correction(session: dict, text_en: str, text_original: str) -> dict:
    """'kaadu, 27 velu' at the read-back: a lone number fixes BHK (1-10) or the rent/price."""
    number = _first_number(text_original, text_en, hindi=_hindi(session))
    if not number:
        return {}
    if number <= 10:
        return {"bhk": number}
    money = "price" if session["data"].get("deal") == "sale" else "rent"
    if money == "rent" and number < SMALL_RENT:
        number *= 1000
    return {money: number}


def _skip(session: dict, asking: str) -> None:
    """'Naaku teliyadu': skip this field, go on."""
    session.setdefault("skipped", set()).add(asking)
    field = _missing(session)
    if field:
        _ask(session, field, _line(field), _line("skip"))
    elif not session.get("asked_extras"):
        session["asked_extras"] = True
        _ask(session, "extras", _line("extras"), _line("skip"))
    else:
        _ask(session, "confirm", _confirm_lines(session), _line("skip"))


def _answer(session: dict, text_en: str, text_original: str) -> None:
    """One reply to the current question: understand it, then act on it."""
    asking = session["asking"]
    intent, said = understand(session, text_en, text_original)
    if intent == "cancel":
        session.update(state="cancelled", asking=None)
        session["say"], session["voice"] = _line("cancelled")
        return
    if intent in ("repeat", "help"):
        session["turns"] -= 1  # asking again is free
        lines = session.get("plain") or (session["say"], session["voice"])
        _ask(session, asking, _join(lines, _hint(asking)) if intent == "help" else lines)
        return
    if asking in ("confirm", "change"):
        _at_confirm(session, asking, intent, said, text_en, text_original)
        return
    if asking == "extras":
        if intent == "details":
            _merge(session, said)
        elif intent == "yes":  # "haan, undi": he has more to say
            _ask(session, "extras", _line("go_on"))
            return
        elif intent == "unclear":
            _prompt_back(session, "extras", _line("extras"))
            return
        _next_question(session)
        return
    if intent in ("dont_know", "no", "done"):
        _skip(session, asking)
        return
    if intent != "details":
        if asking == "locality" and _named_place(text_original, text_en):
            _unknown_area(session)
        else:
            _prompt_back(session, asking, _line(asking))
        return
    if asking in ("rent", "price") and "rent" in said and "deposit" not in said:
        extra, extra_found = {}, set()  # "28 thousand, advance 2 months"
        for text in {text_en, text_original}:
            pipeline._with_months_deposit({"rent": said["rent"]}, text, extra, extra_found)
        if "deposit" in extra_found:
            said["deposit"] = extra["deposit"]
    _merge(session, said)
    _next_question(session)


def _named_place(*texts: str) -> bool:
    """Did the answer name some place (a word that isn't yes/no/filler)?"""
    words = {w for text in texts for w in re.findall(r"[a-z]{4,}", (text or "").lower())}
    return bool(words - YES - NO - DONE - REPEAT - TE_WORDS - {"area", "place", "location"})


def _unknown_area(session: dict) -> None:
    """'I don't know that area. Which area?' (+ an example, then how to skip, on repeats)."""
    misses = session.setdefault("misses", {})
    misses["locality"] = misses.get("locality", 0) + 1
    lines = _line("locality")
    if misses["locality"] >= 2:
        lines = _join(_join(lines, _hint("locality")), _line("skip_hint"))
    _ask(session, "locality", lines, _line("unknown_area"))
    session["plain"] = _line("locality")


def _at_confirm(session: dict, asking: str, intent: str, said: dict,
                text_en: str, text_original: str) -> None:
    """The read-back ('Save cheyyana?') or 'Emi marchali?'."""
    if intent == "details":
        _merge(session, said)
        _ask(session, "confirm", _confirm_lines(session))
    elif intent == "no":
        fix = _bare_correction(session, text_en, text_original)
        if fix:  # "kaadu, 27 velu"
            _merge(session, fix)
            _ask(session, "confirm", _confirm_lines(session))
        else:
            _ask(session, "change", _line("change"))
    elif intent == "yes" and asking == "confirm":
        _save(session)
    elif asking == "change" and intent in ("yes", "done"):  # nothing to change after all
        _ask(session, "confirm", _confirm_lines(session))
    elif asking == "change" and _first_number(text_original, text_en, hindi=_hindi(session)):
        _merge(session, _bare_correction(session, text_en, text_original))
        _ask(session, "confirm", _confirm_lines(session))
    else:
        _prompt_back(session, asking,
                     _line("change") if asking == "change" else _confirm_lines(session))


def decide_language(current: str, text_original: str, picked: str | None = None,
                    sarvam_code: str | None = None) -> str:
    """This turn's language. Strongest first: the broker's pick, the language Sarvam heard,
    the romanized words. A short answer with no language words keeps `current`."""
    if picked:
        return picked
    shrug = dont_know(text_original)  # "Naaku teliyadu" is Telugu; "pata nahi" alone stays
    words = pipeline.language_signal(text_original) or (shrug if shrug != "hi-en" else None)
    if not words and _phrase_in(text_original, TE_WORDS) and not _short(text_original, 1):
        words = "te-en"
    heard = FROM_SARVAM.get(sarvam_code or "")
    short = len(re.findall(r"[a-z0-9]+", text_original.lower())) <= SHORT_WORDS
    if heard and (words or not short):
        return heard
    return words or current


def turn(session_id: str, broker_id: str, text_en: str, text_original: str,
         language: str | None = None, language_code: str | None = None) -> dict:
    """Run one turn of a session -> the TURN response."""
    picked = check_language(language)
    session = _get(session_id, broker_id)
    if session["state"] in ("saved", "cancelled"):
        raise TalkError("This talk is finished. Start a new one.", 409)
    text_en, text_original = (text_en or "").strip(), (text_original or text_en or "").strip()
    if not text_en and not text_original:
        raise TalkError("Please say something first")
    text_en = text_en or text_original
    session["turns"] += 1
    session["texts_en"].append(text_en)
    session["texts_original"].append(text_original)
    session["language"] = decide_language(session["language"], text_original, picked,
                                          language_code)
    trust_said = _trust_reply(broker_id, text_original, text_en)
    if trust_said:  # F18: "trust enta?" mid-talk: speak the card, then the last question again
        session["turns"] -= 1
        session["texts_en"].pop()
        session["texts_original"].pop()
        before = session["say"], session["voice"]
        session["say"] = {k: f"{v} {before[0].get(k, '')}".strip() for k, v in trust_said.items()}
        session["voice"] = {k: f"{v} {before[1].get(k, '')}".strip() for k, v in trust_said.items()}
        out = view(session)
        session["say"], session["voice"] = before  # the talk itself goes on unchanged
        return out
    with areas.city_scope(broker_id):   # F12: this broker's city's areas
        if _phrase_in(text_en, CANCEL) or _phrase_in(text_original, CANCEL):
            say, voice = _line("cancelled")
            session.update(state="cancelled", asking=None, say=say, voice=voice)
        elif session["data"] is None:
            _first_turn(session, text_en, text_original)
        else:
            _answer(session, text_en, text_original)
        return view(session)


def _trust_reply(broker_id: str, *texts: str) -> dict | None:
    """F18: the other broker's Trust card as lines {en, te, hi, kn}, if a trust question."""
    from app import trust  # late import: trust -> network -> commands -> talk chain

    for text in texts:
        if text and trust.trust_score.is_question(text):
            out = trust.trust_question(text, broker_id)
            return dict(out["say"]) if out else None
    return None


def view(session: dict) -> dict:
    """The TURN response for a session's current state."""
    has_draft = session["data"] is not None
    return {
        "session_id": session["id"],
        "state": session["state"],
        "asking": session["asking"],
        "language": session["language"],
        "turns": session["turns"],
        "say": _shown(session["say"], session["language"]),
        "voice": _shown(session["voice"], session["language"]),
        "draft": _fields(session) if has_draft else [],
        "readback": _readback(session) if has_draft else None,
        "result": session["result"],
    }
