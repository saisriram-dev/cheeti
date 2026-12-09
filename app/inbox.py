"""Group inbox (M8): turn a WhatsApp broker-group export into listing cards.

Reads Android ("28/11/26, 9:11 am - Name: text") and iPhone
("[28/11/26, 9:11:05 AM] Name: text") exports, as .txt or .zip (with media).
Every listing message becomes a card, reposts of the same flat are merged and
client requirements are matched against the inventory. Sender names are only
used to count brokers; they are never stored, shown or shared.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import PurePosixPath
from time import perf_counter

from app import audio, config, pipeline, privacy, store, stt
from app.crypto import mask_phone
from app.parse import PHONE_RE

log = logging.getLogger("cheeti")

SOURCE = "whatsapp-group"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_MEMBER_BYTES = 50 * 1024 * 1024  # guard against zip bombs
AUDIO_EXT = {".opus", ".ogg", ".m4a", ".aac", ".mp3", ".wav", ".amr"}
INVISIBLE = dict.fromkeys(map(ord, "‎‏‪‫‬‭‮﻿"))

STAMP_RE = re.compile(
    r"^\[?(?P<date>\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})),?\s+"
    r"(?P<time>\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[ap]\.?\s?m\.?)?)\]?"
    r"\s*(?:-\s*)?(?P<rest>.*)$",
    re.IGNORECASE,
)
SENDER_RE = re.compile(r"^(?P<name>[^:]{1,80}?):\s(?P<text>.*)$", re.DOTALL)
ANDROID_FILE_RE = re.compile(r"^(?P<file>\S+\.\w{2,4}) \(file attached\)", re.IGNORECASE)
IPHONE_FILE_RE = re.compile(r"<attached:\s*(?P<file>[^>]+)>", re.IGNORECASE)
SKIP_TEXTS = {
    "<media omitted>", "this message was deleted", "you deleted this message",
    "image omitted", "video omitted", "sticker omitted", "gif omitted",
    "document omitted", "contact card omitted", "null",
}
VOICE_OMITTED = {"audio omitted"}
REQUIREMENT_RE = re.compile(
    r"\b(need|needs|required|requirement|wanted|looking\s+for|kavali|client)\b", re.IGNORECASE)
COMPARE_GAP = 0.05
SEEN_SCHEMA = """
CREATE TABLE IF NOT EXISTS inbox_seen (
    listing_id TEXT PRIMARY KEY,
    seen_count INTEGER NOT NULL,
    broker_count INTEGER NOT NULL,
    updated_on TEXT NOT NULL
);
"""


class InboxError(ValueError):
    """The upload is not a readable WhatsApp export. The message is safe to show."""


# ---------------------------------------------------------------- reading the export


@dataclass
class Message:
    """One chat message. `sender` is used only for counting brokers."""

    sender: str
    text: str
    attachment: str | None = None


def clean_line(line: str) -> str:
    """Drop invisible direction marks and odd spaces WhatsApp puts in exports."""
    return line.translate(INVISIBLE).replace(" ", " ").replace(" ", " ").rstrip()


def _attachment(text: str) -> str | None:
    """File name of an attached file ('PTT-...opus (file attached)' / '<attached: ...>')."""
    for pattern in (ANDROID_FILE_RE, IPHONE_FILE_RE):
        found = pattern.search(text)
        if found:
            return found.group("file").strip()
    return None


def read_chat(raw: str) -> list[Message]:
    """Split an export into sender messages. System lines are dropped.

    A line without a timestamp continues the previous message.
    """
    messages: list[Message] = []
    current: Message | None = None
    for line in raw.splitlines():
        line = clean_line(line)
        stamp = STAMP_RE.match(line)
        if not stamp:
            if current is not None and line.strip():
                current.text += "\n" + line.strip()
            continue
        sender = SENDER_RE.match(stamp.group("rest"))
        current = None
        if sender:
            current = Message(sender["name"].strip(), sender["text"].strip())
            messages.append(current)
    for message in messages:
        message.attachment = _attachment(message.text)
    return messages


def is_voice_note(message: Message) -> bool:
    """Android 'PTT-...opus', iPhone '...AUDIO....opus' or 'audio omitted'."""
    if message.text.strip().lower() in VOICE_OMITTED:
        return True
    name = message.attachment
    return bool(name) and PurePosixPath(name).suffix.lower() in AUDIO_EXT


def body_text(message: Message) -> str:
    """Message text without an attachment marker (a photo caption is kept)."""
    text = ANDROID_FILE_RE.sub("", IPHONE_FILE_RE.sub("", message.text))
    return text.strip()


def is_skipped(message: Message) -> bool:
    """Media placeholders and deleted messages carry no listing text."""
    text = body_text(message)
    return not text or text.lower() in SKIP_TEXTS


@dataclass
class Export:
    """The chat text plus any audio files from a .zip export."""

    chat: str
    audio_files: dict[str, bytes] = field(default_factory=dict)


def _decode(data: bytes) -> str:
    return data.decode("utf-8-sig", errors="replace")


def _read_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    if info.file_size > MAX_MEMBER_BYTES:
        raise InboxError("A file inside that zip is too big")
    return archive.read(info)


def read_zip(data: bytes) -> Export:
    """Chat .txt and audio files from 'Export chat -> Include media'."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise InboxError("That zip file could not be opened") from None
    with archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        texts = [m for m in members if m.filename.lower().endswith(".txt")]
        if not texts:
            raise InboxError("No chat .txt found inside that zip")
        chat = next((m for m in texts if PurePosixPath(m.filename).name == "_chat.txt"), texts[0])
        sounds = {PurePosixPath(m.filename).name: _read_member(archive, m) for m in members
                  if PurePosixPath(m.filename).suffix.lower() in AUDIO_EXT}
        return Export(_decode(_read_member(archive, chat)), sounds)


def read_upload(data: bytes, filename: str) -> Export:
    """A .txt or .zip upload -> Export. Raises InboxError for anything else."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise InboxError("That file is too big (max 20 MB)")
    if filename.lower().endswith(".zip") or data[:4] == b"PK\x03\x04":
        return read_zip(data)
    if filename.lower().endswith(".txt") or not filename:
        return Export(_decode(data))
    raise InboxError("Please upload a WhatsApp export (.txt or .zip)")


# ---------------------------------------------------------------- sorting messages


def mask_phones(text: str) -> str:
    """Mask every 10-digit phone number in a transcript (98XXXXXX10)."""
    def masked(found: re.Match) -> str:
        return " " + mask_phone(found.group(1)) + " "
    return re.sub(r"\s{2,}", " ", PHONE_RE.sub(masked, text)).strip()


def is_requirement_text(text: str) -> bool:
    """Has a requirement word (need, looking for, kavali, client ...)."""
    return bool(REQUIREMENT_RE.search(text))


def is_listing(data: dict, found: set[str]) -> bool:
    """A listing needs bhk AND (locality or rent or price)."""
    def said(name: str) -> bool:
        return name in found and data.get(name) is not None
    return said("bhk") and (said("locality") or said("rent") or said("price"))


def is_requirement(req: dict, found: set[str]) -> bool:
    """A requirement must say at least one thing we can match on."""
    return bool(found & {"bhk", "localities", "budget"})


@dataclass
class Item:
    """A message (typed or voice) ready to be sorted."""

    sender: str
    text_en: str
    text_original: str
    language: str
    two_readers: bool = False
    stt_ms: int = 0


@dataclass
class Found:
    """A listing seen in the chat, with all its reposts merged in."""

    item: Item
    data: dict
    found: set[str]
    checks: list[dict]
    parse_ms: int
    seen_count: int = 1
    senders: set[str] = field(default_factory=set)


def _amount(data: dict) -> int | float | None:
    return data.get("price") if data.get("deal") == "sale" else data.get("rent")


def close_amounts(a: int | float | None, b: int | float | None) -> bool:
    """Both missing, or both said and at most 5% apart."""
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= COMPARE_GAP * max(a, b)


def same_flat(one: dict, two: dict) -> bool:
    """Same deal, bhk and locality, rent/price within 5%, same floor when both say one."""
    if any(one.get(k) != two.get(k) for k in ("deal", "bhk", "locality")):
        return False
    if not close_amounts(_amount(one), _amount(two)):
        return False
    floors = one.get("floor"), two.get("floor")
    return None in floors or floors[0] == floors[1]


def merge_into(first: Found, copy: Found) -> None:
    """Keep the first post; fill its empty fields from a later copy."""
    for name, value in copy.data.items():
        if first.data.get(name) in (None, []) and value not in (None, []):
            first.data[name] = value
            if name in copy.found:
                first.found.add(name)
    first.seen_count += 1
    first.senders.add(copy.item.sender)


def dedupe(listings: list[Found]) -> list[Found]:
    """Merge reposts of the same flat into the first post, in chat order."""
    unique: list[Found] = []
    for listing in listings:
        same = next((u for u in unique if same_flat(u.data, listing.data)), None)
        if same:
            merge_into(same, listing)
        else:
            listing.senders = {listing.item.sender}
            unique.append(listing)
    return unique


def read_item(item: Item, broker_id: str = store.DEFAULT_BROKER) -> tuple[str, Found | dict | None]:
    """('listing', Found) | ('requirement', RESULT) | ('chatter', None)."""
    if is_requirement_text(item.text_en) or is_requirement_text(item.text_original):
        req, found = pipeline.read_requirement(item.text_en, item.text_original, item.two_readers)
        if not is_requirement(req, found):
            return "chatter", None
        result = pipeline.run_requirement(item.text_en, item.text_original, SOURCE,
                                          item.language, item.stt_ms, item.two_readers,
                                          broker_id)
        for name in ("transcript_en", "transcript_original"):
            result[name] = mask_phones(result[name])
        return "requirement", result
    start = perf_counter()
    data, found, checks = pipeline.read_listing(item.text_en, item.text_original,
                                                item.two_readers)
    if not is_listing(data, found):
        return "chatter", None
    parse_ms = int(round((perf_counter() - start) * 1000))
    return "listing", Found(item, data, found, checks, parse_ms)


# ---------------------------------------------------------------- saving


def save_seen(listing_id: str, seen_count: int, broker_count: int) -> None:
    """Remember how often a listing was posted in the group (table inbox_seen)."""
    with store.connect() as conn:
        conn.executescript(SEEN_SCHEMA)
        conn.execute(
            "INSERT INTO inbox_seen (listing_id, seen_count, broker_count, updated_on) "
            "VALUES (?, ?, ?, ?) ON CONFLICT(listing_id) DO UPDATE SET "
            "seen_count = excluded.seen_count, broker_count = excluded.broker_count, "
            "updated_on = excluded.updated_on",
            (listing_id, seen_count, broker_count, date.today().isoformat()),
        )


def get_seen(listing_id: str) -> dict | None:
    """{'seen_count', 'broker_count'} for a listing imported from a group, or None."""
    with store.connect() as conn:
        conn.executescript(SEEN_SCHEMA)
        row = conn.execute("SELECT seen_count, broker_count FROM inbox_seen WHERE listing_id = ?",
                           (listing_id,)).fetchone()
    return {"seen_count": row[0], "broker_count": row[1]} if row else None


def _source_key(item: Item) -> str:
    """Same post imported again -> same saved listing (no duplicates in the inventory)."""
    digest = hashlib.sha256(" ".join(item.text_en.lower().split()).encode()).hexdigest()
    return f"{SOURCE}:{digest[:16]}"


def save_found(listing: Found, broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Save one unique listing and return its RESULT + seen_count + broker_count."""
    item = listing.item
    key = _source_key(item)
    existing_id = store.find_by_source(key, broker_id)
    existing = store.get_listing(existing_id, broker_id) if existing_id else None
    status = existing[0].get("status") if existing else "active"
    data = {**listing.data, "listed_on": pipeline.today().isoformat(), "status": status}
    original, english = mask_phones(item.text_original), mask_phones(item.text_en)
    meta = {"found": sorted(listing.found), "checks": listing.checks, "source": SOURCE,
            "language": item.language, "transcript_original": original,
            "transcript_en": english, "heard": pipeline.heard_list(original)}
    privacy.owner_phone_meta(meta, item.text_en, item.text_original)  # encrypted only
    saved = store.save_listing(data, meta, existing_id, key, broker_id)
    broker_count = len(listing.senders)
    save_seen(saved["id"], listing.seen_count, broker_count)
    result = pipeline.listing_result(saved, meta, item.stt_ms, listing.parse_ms, broker_id)
    return {**result, "seen_count": listing.seen_count, "broker_count": broker_count}


# ---------------------------------------------------------------- voice notes


async def hear(data: bytes, filename: str) -> dict:
    """Voice note bytes -> Sarvam transcripts (same steps as /api/notes)."""
    chunks = await asyncio.to_thread(audio.prepare, data, filename)
    return await stt.transcribe(chunks, hashlib.sha256(data).hexdigest())


async def voice_item(message: Message, export: Export) -> Item | None:
    """Transcribe one voice note if we have its file and a key; None if skipped."""
    name = PurePosixPath(message.attachment or "").name
    data = export.audio_files.get(name)
    if not data or not config.sarvam_key():
        return None
    try:
        heard = await hear(data, name)
    except Exception:  # one bad note must not sink the import; details in the log
        log.warning("Group voice note %s could not be read", name, exc_info=True)
        return None
    if not heard["transcript_en"].strip():
        return None
    return Item(message.sender, heard["transcript_en"], heard["transcript_original"],
                heard["language"],
                two_readers=True, stt_ms=heard.get("stt_ms", 0))


def text_item(message: Message) -> Item:
    """A typed group message (one reader, language guessed from the words)."""
    text = body_text(message)
    return Item(message.sender, text, text, pipeline.detect_language(text))


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def build_notes(summary: dict, voice_failed: int) -> list[str]:
    """Short human notes shown under the inbox summary."""
    notes = []
    skipped = summary["voice_notes_skipped"]
    if skipped and skipped > voice_failed:
        notes.append(f"{_plural(skipped - voice_failed, 'voice note')} skipped — export with "
                     "media (.zip) and add a Sarvam key to read voice notes")
    if voice_failed:
        notes.append(f"{_plural(voice_failed, 'voice note')} could not be read — try again later")
    if summary["duplicates_merged"]:
        notes.append(f"{_plural(summary['duplicates_merged'], 'repost')} of the same flat merged")
    if not summary["listings_found"] and not summary["requirements"]:
        notes.append("No listings or client requirements found in this chat")
    return notes


# ---------------------------------------------------------------- the whole import


async def _items(messages: list[Message], export: Export) -> tuple[list[Item], dict]:
    """Messages -> items to read, plus voice note counts."""
    items: list[Item] = []
    counts = {"voice_notes": 0, "voice_notes_skipped": 0, "voice_failed": 0, "stt": 0}
    for message in messages:
        if is_voice_note(message):
            counts["voice_notes"] += 1
            item = await voice_item(message, export)
            if item is None:
                counts["voice_notes_skipped"] += 1
                attached = PurePosixPath(message.attachment or "").name in export.audio_files
                counts["voice_failed"] += int(bool(attached and config.sarvam_key()))
                continue
            counts["stt"] += item.stt_ms
            items.append(item)
        elif not is_skipped(message):
            items.append(text_item(message))
    return items, counts


async def run_import(export: Export, broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Read a whole export -> INBOX RESULT for this broker. Raises InboxError if not a chat."""
    start = perf_counter()
    messages = read_chat(export.chat)
    if not messages:
        raise InboxError("That doesn't look like a WhatsApp chat export")
    read_ms = int(round((perf_counter() - start) * 1000))
    items, counts = await _items(messages, export)

    start = perf_counter()
    found: list[Found] = []
    requirements: list[dict] = []
    for item in items:
        kind, value = read_item(item, broker_id)
        if kind == "listing":
            found.append(value)
        elif kind == "requirement":
            requirements.append(value)
    unique = dedupe(found)
    listings = [save_found(listing, broker_id) for listing in unique]
    work_ms = int(round((perf_counter() - start) * 1000))

    summary = {
        "messages": len(messages),
        "listings_found": len(found),
        "unique_listings": len(unique),
        "duplicates_merged": len(found) - len(unique),
        "requirements": len(requirements),
        "voice_notes": counts["voice_notes"],
        "voice_notes_skipped": counts["voice_notes_skipped"],
    }
    return {
        "summary": summary,
        "listings": listings,
        "requirements": requirements,
        "notes": build_notes(summary, counts["voice_failed"]),
        "timings_ms": {"read": read_ms, "stt": counts["stt"], "parse_match": work_ms,
                       "total": read_ms + counts["stt"] + work_ms},
    }
