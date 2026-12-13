"""Sarvam text-to-speech (bulbul): read-back text -> WAV bytes, cached by text + voice.

F06b: the voice (model, speaker, pace, temperature, preprocessing) comes from env defaults,
then the broker's saved choice (voice lab), then per-request overrides.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import io
import json
import logging
import re
import wave
from collections import OrderedDict
from dataclasses import asdict, dataclass, replace

import httpx

from app import config, sarvam, store
from app.stt import SarvamError, friendly, network_error

TTS_URL = "https://api.sarvam.ai/text-to-speech"
MODEL = "bulbul:v3"          # the API default; TTS_MODEL can pick bulbul:v4-flash
TIMEOUT_S = 30.0
MAX_CHARS = 2500            # Sarvam limit per request
CACHE_SIZE = 128
SPLIT_AT = 160              # longer read-backs are split into sentences, spoken in parallel
PIECE_CHARS = 120
SENTENCE_END = re.compile(r"(?<=[.?!।])\s+")
LANGUAGE_CODES = {"te": "te-IN", "te-IN": "te-IN", "te-en": "te-IN",
                  "hi": "hi-IN", "hi-IN": "hi-IN", "hi-en": "hi-IN",
                  "kn": "kn-IN", "kn-IN": "kn-IN", "kn-en": "kn-IN",
                  "en": "en-IN", "en-IN": "en-IN"}
# Speakers per model, from docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices.
# Speakers are not shared between models. v4-flash has 200+ personas; only the documented
# Telugu, Hindi-English default and a few named examples are offered here.
SPEAKERS = {
    "bulbul:v3": (
        "shubh", "aditya", "ritu", "priya", "neha", "rahul", "pooja", "rohan", "simran",
        "kavya", "amit", "dev", "ishita", "shreya", "ratan", "varun", "manan", "sumit",
        "roopa", "kabir", "aayan", "ashutosh", "advait", "anand", "tanya", "tarun", "sunny",
        "mani", "gokul", "vijay", "shruti", "suhani", "mohit", "kavitha", "rehan", "soham",
        "rupali"),
    "bulbul:v4-flash": (
        "shubh_enhi_ads", "kavitha_te_conversation", "kavitha_te_narration",
        "pooja_te_conversation", "tarun_te_narration", "simran_en_customer",
        "ishita_hi_devotional"),
}
DEFAULT_SPEAKER = {"bulbul:v3": "shubh", "bulbul:v4-flash": "shubh_enhi_ads"}
log = logging.getLogger("cheeti")
_cache: OrderedDict[str, bytes] = OrderedDict()


# Romanized Telugu ("undi", "lo") can come out as formal, textbook Telugu. So for te-IN
# only the small Telugu joining words are sent in Telugu script; every English word
# (rent, deposit, BHK, floor, numbers...) stays in English letters in the same sentence.
TELUGU_SCRIPT = {
    "anna": "అన్నా", "lo": "లో", "undi": "ఉంది", "ki": "కి", "kavala": "కావాలా",
    "kavali": "కావాలి", "ledu": "లేదు", "inka": "ఇంకా", "enta": "ఎంత", "enni": "ఎన్ని",
    "ye": "ఏ", "aa": "ఆ",
}
JOINING_WORD = re.compile(r"\b(" + "|".join(sorted(TELUGU_SCRIPT, key=len, reverse=True)) + r")\b",
                          re.IGNORECASE)


def speech_text(text: str, code: str) -> str:
    """Text actually sent to Sarvam. te-IN: 'Anna, Kondapur lo 2BHK undi, rent twenty eight
    thousand. Correct-aa?' -> 'అన్నా, Kondapur లో 2BHK ఉంది, rent twenty eight thousand.
    Correct ఆ?'. English text (en-IN) is sent unchanged."""
    if code != "te-IN":
        return text
    text = re.sub(r"\b(\w+)-aa\b", r"\1 aa", text)   # "Correct-aa?" -> "Correct aa?"
    return JOINING_WORD.sub(lambda m: TELUGU_SCRIPT[m.group(1).lower()], text)


def language_code(language: str | None) -> str:
    """'te' / 'te-en' / 'te-IN' -> 'te-IN'; 'en' / 'en-IN' -> 'en-IN'. Default te-IN."""
    return LANGUAGE_CODES.get((language or "te").strip(), "te-IN")


# ---------------------------------------------------------------- voice settings


@dataclass(frozen=True)
class Voice:
    """One voice: everything that changes how a line sounds (and so the cache key)."""

    model: str
    speaker: str
    pace: float
    temperature: float
    preprocess: bool


def speakers(model: str | None = None) -> tuple[str, ...]:
    return SPEAKERS.get(model or config.tts_model(), SPEAKERS[MODEL])


def default_voice() -> Voice:
    """The env voice (TTS_MODEL, TTS_SPEAKER, TTS_PACE, TTS_TEMPERATURE, TTS_PREPROCESS)."""
    model = config.tts_model()
    speaker = config.tts_speaker()
    if speaker not in speakers(model):
        speaker = DEFAULT_SPEAKER[model]
    return Voice(model, speaker, config.tts_pace(), config.tts_temperature(),
                 config.tts_preprocess())


def _in_range(name: str, value, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number") from None
    if not low <= number <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return round(number, 2)


def with_overrides(voice: Voice, speaker=None, pace=None, temperature=None,
                   preprocess=None) -> Voice:
    """`voice` with the given values changed. ValueError for a value Sarvam would refuse."""
    changes: dict = {}
    if speaker not in (None, ""):
        name = str(speaker).strip().lower()
        if name not in speakers(voice.model):
            raise ValueError(f"Unknown speaker for {voice.model}")
        changes["speaker"] = name
    if pace is not None:
        changes["pace"] = _in_range("Pace", pace, *config.TTS_PACE_RANGE)
    if temperature is not None:
        changes["temperature"] = _in_range("Temperature", temperature,
                                           *config.TTS_TEMPERATURE_RANGE)
    if preprocess is not None:
        if not isinstance(preprocess, bool):
            raise ValueError("Preprocess must be true or false")
        changes["preprocess"] = preprocess
    return replace(voice, **changes)


def saved_settings(broker_id: str) -> dict | None:
    """The broker's saved voice-lab choice {speaker, pace, temperature, preprocess}, or None."""
    with store.connect(write=False) as conn:
        row = conn.execute("SELECT settings FROM voice_settings WHERE broker_id = ?",
                           (broker_id,)).fetchone()
    try:
        return json.loads(row[0]) if row else None
    except ValueError:
        return None


def broker_voice(broker_id: str | None) -> Voice:
    """Env voice + this broker's saved choice (a saved value that no longer fits is skipped)."""
    voice = default_voice()
    saved = saved_settings(broker_id) if broker_id else None
    for name, value in (saved or {}).items():
        try:
            voice = with_overrides(voice, **{name: value})
        except (TypeError, ValueError):
            continue
    return voice


def save_settings(broker_id: str, speaker=None, pace=None, temperature=None,
                  preprocess=None) -> Voice:
    """Validate and save the broker's voice; returns the voice now in use."""
    voice = with_overrides(broker_voice(broker_id), speaker, pace, temperature, preprocess)
    settings = {"speaker": voice.speaker, "pace": voice.pace,
                "temperature": voice.temperature, "preprocess": voice.preprocess}
    with store.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO voice_settings (broker_id, settings) VALUES (?, ?)",
                     (broker_id, json.dumps(settings)))
    return voice


def voice_dict(voice: Voice) -> dict:
    return asdict(voice)


def request_body(text: str, code: str, voice: Voice) -> dict:
    """JSON body for POST /text-to-speech."""
    return {"text": text, "language_code": code, "model": voice.model,
            "speaker": voice.speaker, "pace": voice.pace, "temperature": voice.temperature,
            "enable_preprocessing": voice.preprocess}


def cache_key(text: str, code: str, voice: Voice) -> str:
    parts = [voice.model, voice.speaker, str(voice.pace), str(voice.temperature),
             str(voice.preprocess), code, text]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def join_wavs(parts: list[bytes]) -> bytes:
    """Several WAVs (same format) -> one WAV."""
    if len(parts) == 1:
        return parts[0]
    out = io.BytesIO()
    with wave.open(out, "wb") as joined:
        for index, part in enumerate(parts):
            with wave.open(io.BytesIO(part)) as wav:
                if index == 0:
                    joined.setparams(wav.getparams())
                joined.writeframes(wav.readframes(wav.getnframes()))
    return out.getvalue()


def _decode(body: dict) -> bytes:
    audios = body.get("audios") or []
    if not audios:
        raise ValueError("no audio in response")
    return join_wavs([base64.b64decode(a) for a in audios])


def pieces(text: str) -> list[str]:
    """A long read-back -> sentence groups of about PIECE_CHARS, synthesised in parallel
    (Sarvam's time grows with the text). Short text stays one piece."""
    if len(text) <= SPLIT_AT:
        return [text]
    out: list[str] = []
    for sentence in SENTENCE_END.split(text):
        if out and len(out[-1]) + len(sentence) < PIECE_CHARS:
            out[-1] = f"{out[-1]} {sentence}"
        elif sentence.strip():
            out.append(sentence.strip())
    return out or [text]


async def _one(text: str, code: str, voice: Voice) -> bytes:
    """One Sarvam TTS request on the shared keep-alive client -> WAV bytes."""
    response = await sarvam.client().post(
        TTS_URL,
        headers={"api-subscription-key": config.sarvam_key() or ""},
        json=request_body(text, code, voice),
    )
    if response.status_code != 200:
        raise friendly(response)
    return _decode(response.json())


async def speak(text: str, language: str | None = "te", voice: Voice | None = None) -> bytes:
    """WAV bytes for `text`. Raises ValueError for bad text, SarvamError for Sarvam trouble."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Nothing to read out")
    if len(text) > MAX_CHARS:
        raise ValueError(f"Text is too long to read out (max {MAX_CHARS} characters)")
    code = language_code(language)
    text = speech_text(text, code)
    voice = voice or default_voice()
    key = cache_key(text, code, voice)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    try:
        parts = await asyncio.gather(*(_one(piece, code, voice) for piece in pieces(text)))
        audio = join_wavs(list(parts))
    except SarvamError:
        raise
    except (httpx.HTTPError, ValueError, binascii.Error, wave.Error, EOFError) as exc:
        raise network_error(exc) from None
    _cache[key] = audio
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return audio
