"""Split one long transcript into separate properties (and client requirements).

A broker walking through a building says several flats in one go: "Kondapur lo 2BHK ...
Inko flat, Madhapur lo 1BHK ... Oka client kooda, 2BHK kavali, budget 30 velu". We cut the
transcript at sentence boundaries when a sentence starts a new item:

* an explicit marker at its start ("next one", "another flat", "inko flat", "ek aur", "innondu");
* a client cue at its start ("client", "customer", "looking for", "kavali", "chahiye", "beku");
* a NEW BHK or a NEW area in its first words (different from the item so far).

We never guess: a piece that would be too thin to stand alone (fewer than two key facts) is put
back into the item before it, and that item is flagged `unsure` (shown amber in the UI).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app import parse

SENTENCE_RE = re.compile(r"(?<=[.!?;])\s+|\n+")
WORD_RE = re.compile(r"[a-z0-9]+")
LEAD_WORDS = 6          # "a new BHK or area starting a sentence" = within its first words
MIN_FACTS = 2           # a piece with fewer key facts cannot stand alone as a card

# Explicit "here comes the next one" markers (English, Telugu, Hindi, Kannada; romanized), only
# at the start of a sentence (after filler like "anna", "ok", "then") and only before a flat-word,
# so "next month" or "inko rendu nelalu advance" never cut a listing.
FILLER = (r"(?:anna|sir|ok|okay|and|then|also|so|inka|aur|mattu|ippudu|now|haan|ha|ji|the|"
          r"brother|bhai|boss|andi|garu|ee|aa|ah|um)")
NOUN = (r"(?:one|flat|property|house|home|illu|unit|apartment|villa|plot|ghar|mane|"
        r"\w*\s*-?\s*bhk)")
MARKER_RE = re.compile(
    rf"^\W*(?:{FILLER}\W+){{0,3}}(?:"
    rf"(?:next|another|one\s+more|second|third|fourth|fifth|inko|inka\s+oka|maroka|ek\s+aur|"
    rf"aur\s+ek|dusra|doosra|agla|mattondu|innondu)\s+(?:\w+\s+)?{NOUN}\b|"
    r"(?:inkokati|inkoti|inkoka|marokati|innondu|mattondu)\b)",
    re.IGNORECASE)

# A client requirement ("there is also a client", "Ramesh garu ki 2BHK kavali").
CLIENT_RE = re.compile(
    r"\b(?:client|customer|party|requirement|looking\s+for|wants?|needs?|kavali|kaavali|"
    r"chustunnaru|vetukutunnaru|chahiye|chaahiye|dhundh\w*|beku|hudukut\w*|budget)\b",
    re.IGNORECASE)
OWNER_RE = re.compile(r"\b(?:owner|undi|available|for\s+rent|for\s+sale|ide|hai)\b", re.IGNORECASE)
CLIENT_START_RE = re.compile(
    r"^(?:\W*\w+\W+){0,3}?\W*(?:client|customer|party|requirement|"
    r"(?:there\s+is\s+)?(?:also\s+)?a\s+client|oka\s+client|ek\s+client|obba\s+client)\b",
    re.IGNORECASE)
BHK_RE = re.compile(
    r"\b(\d|one|two|three|four|five|okati|oka|rendu|moodu|mudu|nalugu|naalugu|ek|do|teen|"
    r"char|chaar|ondu|eradu|mooru|naalku)\s*-?\s*b\.?\s*h\.?\s*k\b", re.IGNORECASE)
BHK_WORDS = {"one": 1, "okati": 1, "oka": 1, "ek": 1, "ondu": 1,
             "two": 2, "rendu": 2, "do": 2, "eradu": 2,
             "three": 3, "moodu": 3, "mudu": 3, "teen": 3, "mooru": 3,
             "four": 4, "nalugu": 4, "naalugu": 4, "char": 4, "chaar": 4, "naalku": 4,
             "five": 5}


@dataclass
class Segment:
    """One item cut from the transcript."""
    sentences: list[str] = field(default_factory=list)
    kind: str = "listing"           # listing | requirement
    bhk: int | None = None
    locality: str | None = None
    marker: str = "start"           # start | explicit | client | implicit (why it began)
    unsure: bool = False

    @property
    def text(self) -> str:
        return " ".join(self.sentences).strip()


def sentences(text: str) -> list[str]:
    """Sentences of a transcript (punctuation kept)."""
    return [s.strip() for s in SENTENCE_RE.split(text or "") if s and s.strip()]


def _bhk(text: str) -> int | None:
    match = BHK_RE.search(text)
    if not match:
        return None
    word = match.group(1).lower()
    return int(word) if word.isdigit() else BHK_WORDS.get(word)


def _lead(text: str) -> str:
    return " ".join(text.split()[:LEAD_WORDS])


def _lead_locality(text: str) -> str | None:
    """An area named in the first words of a sentence (the rules parser's area finder)."""
    data, _found = parse.parse_listing(_lead(text))
    return data.get("locality")


def key_facts(text: str, kind: str = "listing") -> int:
    """How many of BHK, area, money and size the parser finds in `text`."""
    if kind == "requirement":
        data, _ = parse.parse_requirement(text)
        return sum(bool(data.get(k)) for k in ("bhk", "localities", "budget"))
    data, _ = parse.parse_listing(text)
    return sum(bool(data.get(k)) for k in ("bhk", "locality", "area_sqft")) + \
        bool(data.get("rent") or data.get("price"))


def kind_of(text: str) -> str:
    """requirement if the piece talks about a client wanting something, else listing."""
    first = sentences(text)[:1]
    head = first[0] if first else text
    if CLIENT_START_RE.search(head):
        return "requirement"
    if CLIENT_RE.search(head) and not OWNER_RE.search(head):
        return "requirement"
    budget = re.search(r"\bbudget\b", text, re.IGNORECASE)
    return "requirement" if budget and not re.search(r"\bowner\b", text, re.I) else "listing"


def _starts_new(current: Segment, sentence: str) -> str | None:
    """Why `sentence` starts a new item after `current` (None = it continues it)."""
    if MARKER_RE.search(sentence):
        return "explicit"
    if CLIENT_START_RE.search(sentence):
        return "client"
    lead = _lead(sentence)
    bhk, area = _bhk(lead), _lead_locality(sentence)
    if kind_of(current.text) == "requirement":
        # a client may name several areas and BHKs: only a full new flat (BHK + area) breaks it
        new_area = area and area.lower() not in current.text.lower()
        return "implicit" if bhk and new_area else None
    if bhk and current.bhk and bhk != current.bhk:
        return "implicit"
    if area and current.locality and area != current.locality:
        return "implicit"
    return None


def _cut(text: str) -> list[Segment]:
    """First pass: a new segment at every sentence that starts a new item."""
    segments: list[Segment] = []
    for sentence in sentences(text):
        reason = _starts_new(segments[-1], sentence) if segments else "start"
        if reason and (reason == "start" or segments[-1].sentences):
            segments.append(Segment(marker=reason))
        seg = segments[-1]
        seg.sentences.append(sentence)
        seg.bhk = seg.bhk or _bhk(sentence)
        seg.locality = seg.locality or parse.parse_listing(sentence)[0].get("locality")
    for seg in segments:
        seg.kind = kind_of(seg.text)
    return segments


def _merge_thin(segments: list[Segment]) -> list[Segment]:
    """Put pieces too thin to stand alone back where they came from (and flag the doubt)."""
    out: list[Segment] = []
    carry: list[str] = []           # a factless opening ("Anna, cheptha") joins the next piece
    for seg in segments:
        facts = key_facts(seg.text, seg.kind)
        if not out and facts == 0:
            carry += seg.sentences
            continue
        if carry:
            seg.sentences = carry + seg.sentences
            carry = []
        if out and facts < MIN_FACTS:
            prev = out[-1]
            prev.sentences += seg.sentences
            prev.unsure = True      # two flats or one? ask the broker, don't guess
            continue
        out.append(seg)
    if carry:
        if out:
            out[-1].sentences += carry
        else:
            out.append(Segment(sentences=carry))
    for seg in out:
        seg.kind = kind_of(seg.text)
        if seg.kind == "listing" and len({_bhk(s) for s in seg.sentences} - {None}) > 1:
            seg.unsure = True       # two different BHKs left in one listing
    return out


def split(text: str) -> list[Segment]:
    """Transcript -> items, in the order spoken. Always at least one (if any text)."""
    if not (text or "").strip():
        return []
    return _merge_thin(_cut(text))


def paired(text_en: str, text_original: str) -> list[tuple[Segment, str]]:
    """English segments, each with its romanized twin when both readings split the same way
    (same count and kinds); otherwise the English text stands in for both readers."""
    english = split(text_en)
    if not text_original or text_original == text_en:
        return [(seg, seg.text) for seg in english]
    original = split(text_original)
    same = len(original) == len(english) and all(
        a.kind == b.kind for a, b in zip(english, original))
    if same:
        for a, b in zip(english, original):
            a.unsure = a.unsure or b.unsure
        return [(a, b.text) for a, b in zip(english, original)]
    return [(seg, seg.text) for seg in english]
