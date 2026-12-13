"""Sarvam speech-to-text (saaras:v4): English (translate) + romanized (translit) per chunk."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import Counter, OrderedDict
from time import perf_counter

import httpx

from app import config, sarvam
from app.pipeline import detect_language

STT_URL = "https://api.sarvam.ai/speech-to-text"
MODEL = "saaras:v4"
TIMEOUT_S = 30.0
CACHE_SIZE = 64
LANGUAGES = {"te-IN": "te-en", "hi-IN": "hi-en", "kn-IN": "kn-en", "en-IN": "en"}
log = logging.getLogger("cheeti")
_cache: OrderedDict[str, dict] = OrderedDict()


class SarvamError(Exception):
    """A Sarvam call failed. `message` is safe to show; `status` is our HTTP status."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.message, self.status = message, status


def friendly(response: httpx.Response) -> SarvamError:
    """Map a Sarvam error response to a friendly message (details go to the log)."""
    log.error("Sarvam %s returned %s: %s", response.request.url.path, response.status_code,
              response.text[:500])
    if response.status_code in (401, 403):
        return SarvamError("Sarvam didn't accept the API key. Check SARVAM_API_KEY in .env, "
                           "or try a sample.")
    if response.status_code == 429:
        return SarvamError("Sarvam is busy right now (quota). Wait a minute, or try a sample.", 503)
    if response.status_code == 400:
        return SarvamError("Sarvam couldn't use that recording. Try again, or try a sample.")
    return SarvamError("Sarvam voice is having trouble right now. Try a sample.", 503)


def network_error(exc: Exception) -> SarvamError:
    """Timeouts and connection problems -> friendly error."""
    log.error("Sarvam request failed: %r", exc)
    if isinstance(exc, httpx.TimeoutException):
        return SarvamError("Sarvam took too long to answer. Try again, or try a sample.", 504)
    return SarvamError("Couldn't reach Sarvam. Check the internet, or try a sample.", 503)


async def _call(client: httpx.AsyncClient, chunk: bytes, mode: str) -> dict:
    """One speech-to-text request for one WAV chunk."""
    response = await client.post(
        STT_URL,
        headers={"api-subscription-key": config.sarvam_key() or ""},
        files={"file": ("chunk.wav", chunk, "audio/wav")},
        data={"model": MODEL, "mode": mode, "language_code": "unknown"},
    )
    if response.status_code != 200:
        raise friendly(response)
    body = response.json()
    return {"transcript": (body.get("transcript") or "").strip(),
            "language_code": body.get("language_code")}


async def _call_safe(client: httpx.AsyncClient, chunk: bytes, mode: str) -> dict:
    try:
        return await _call(client, chunk, mode)
    except SarvamError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise network_error(exc) from None


def language_of(codes: list[str | None], fallback: str = "en") -> tuple[str, str | None]:
    """Most common detected code -> ('te-en' | 'hi-en' | 'kn-en' | 'en', 'te-IN' | ... | None)."""
    known = [code for code in codes if code]
    if not known:
        return fallback, None
    code = Counter(known).most_common(1)[0][0]
    return LANGUAGES.get(code, fallback), code


def _join(parts: list[dict]) -> str:
    return " ".join(p["transcript"] for p in parts if p["transcript"]).strip()


async def transcribe(chunks: list[bytes], audio_hash: str | None = None) -> dict:
    """All chunks, both modes in parallel. Returns transcript_en, transcript_original,
    language ('te-en' | 'hi-en' | 'kn-en' | 'en'), language_code and stt_ms. Raises SarvamError."""
    key = audio_hash or hashlib.sha256(b"".join(chunks)).hexdigest()
    if key in _cache:
        _cache.move_to_end(key)
        return {**_cache[key], "stt_ms": 0, "cached": True}
    start = perf_counter()
    client = sarvam.client()   # one keep-alive connection pool, not a handshake per note
    jobs = [_call_safe(client, chunk, mode) for chunk in chunks
            for mode in ("translate", "translit")]
    replies = await asyncio.gather(*jobs)
    english, romanized = list(replies[0::2]), list(replies[1::2])
    text_en, text_original = _join(english), _join(romanized)
    language, code = language_of([r["language_code"] for r in romanized + english],
                                 detect_language(text_original))
    result = {"transcript_en": text_en, "transcript_original": text_original or text_en,
              "language": language, "language_code": code, "chunks": len(chunks)}
    _cache[key] = result
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return {**result, "stt_ms": int(round((perf_counter() - start) * 1000)), "cached": False}
