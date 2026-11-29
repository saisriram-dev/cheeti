"""Sarvam text-to-speech (bulbul:v3): read-back text -> WAV bytes, cached by text hash."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import logging
import wave
from collections import OrderedDict

import httpx

from app import config
from app.stt import SarvamError, friendly, network_error

TTS_URL = "https://api.sarvam.ai/text-to-speech"
MODEL = "bulbul:v3"
TIMEOUT_S = 30.0
MAX_CHARS = 2500            # Sarvam limit per request
CACHE_SIZE = 128
LANGUAGE_CODES = {"te": "te-IN", "te-IN": "te-IN", "te-en": "te-IN",
                  "en": "en-IN", "en-IN": "en-IN"}
log = logging.getLogger("cheeti")
_cache: OrderedDict[str, bytes] = OrderedDict()


def language_code(language: str | None) -> str:
    """'te' / 'te-en' / 'te-IN' -> 'te-IN'; 'en' / 'en-IN' -> 'en-IN'. Default te-IN."""
    return LANGUAGE_CODES.get((language or "te").strip(), "te-IN")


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


async def speak(text: str, language: str | None = "te") -> bytes:
    """WAV bytes for `text`. Raises ValueError for bad text, SarvamError for Sarvam trouble."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Nothing to read out")
    if len(text) > MAX_CHARS:
        raise ValueError(f"Text is too long to read out (max {MAX_CHARS} characters)")
    code = language_code(language)
    key = hashlib.sha256(f"{MODEL}|{code}|{text}".encode("utf-8")).hexdigest()
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            response = await client.post(
                TTS_URL,
                headers={"api-subscription-key": config.sarvam_key() or ""},
                json={"text": text, "language_code": code, "model": MODEL},
            )
        if response.status_code != 200:
            raise friendly(response)
        audio = _decode(response.json())
    except SarvamError:
        raise
    except (httpx.HTTPError, ValueError, binascii.Error, wave.Error, EOFError) as exc:
        raise network_error(exc) from None
    _cache[key] = audio
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return audio
