"""Long recordings (up to 5 min): chunks -> Sarvam in order -> split into items -> one card each.

Reuses audio.prepare (16 kHz WAV, <= 28 s chunks, 5 min / 25 MB limits), stt.transcribe (one
chunk at a time here, so progress can say "chunk 2 of 6"), segments.split and the normal
pipeline.run_listing / run_requirement. Jobs live in memory only; audio is dropped as soon as
it is heard and never written anywhere except ffmpeg's temp folder (deleted in audio.to_wav).
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from time import monotonic, perf_counter

from app import areas, entitlements, pipeline, privacy, segments, store, stt

PARALLEL = 3                 # chunks sent to Sarvam at once (order is kept by index, not timing)
JOB_TTL_S = 15 * 60
SAMPLE = Path(__file__).resolve().parent / "fixtures" / "long_sample.json"
UNSURE_SAY = ("This may describe more than one flat. Check it, and fix by voice if needed. / "
              "Idi okati kanna ekkuva flats emo, check cheyyandi.")
log = logging.getLogger("cheeti")
JOBS: dict[str, dict] = {}


@lru_cache
def sample() -> dict:
    """The saved Telugu-English demo: 3 listings + 1 client requirement."""
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- hearing


async def hear_chunks(chunks: list[bytes], on_chunk: Callable[[int], None] | None = None) -> dict:
    """Every chunk through Sarvam (a few at a time); transcripts joined in CHUNK order.
    `on_chunk(done)` is called after each chunk finishes. Raises stt.SarvamError."""
    start = perf_counter()
    heard: list[dict | None] = [None] * len(chunks)
    gate = asyncio.Semaphore(PARALLEL)
    done = 0

    async def one(index: int, chunk: bytes) -> None:
        nonlocal done
        async with gate:
            heard[index] = await stt.transcribe([chunk])
        done += 1
        if on_chunk:
            on_chunk(done)

    await asyncio.gather(*(one(i, chunk) for i, chunk in enumerate(chunks)))
    parts = [h for h in heard if h]
    text_en = " ".join(p["transcript_en"] for p in parts if p["transcript_en"]).strip()
    text_original = " ".join(p["transcript_original"] for p in parts
                             if p["transcript_original"]).strip()
    language, code = stt.language_of([p.get("language_code") for p in parts],
                                     pipeline.detect_language(text_original or text_en))
    return {"transcript_en": text_en, "transcript_original": text_original or text_en,
            "language": language, "language_code": code, "chunks": len(chunks),
            "stt_ms": int(round((perf_counter() - start) * 1000))}


# ---------------------------------------------------------------- reading


def summary_text(listings: int, requirements: int) -> str:
    """"1 recording → 3 listings + 1 client requirement"."""
    parts = []
    if listings:
        parts.append(f"{listings} listing{'' if listings == 1 else 's'}")
    if requirements:
        parts.append(f"{requirements} client requirement{'' if requirements == 1 else 's'}")
    return "1 recording → " + (" + ".join(parts) or "nothing we could read")


def _one(seg: segments.Segment, original: str, heard: dict, source: str, broker: dict,
         index: int, source_key: str | None) -> dict:
    """One segment -> its normal RESULT (a saved listing, or a requirement with matches)."""
    args = (seg.text, original, source, heard["language"])
    two = original != seg.text
    if seg.kind == "requirement":
        result = pipeline.run_requirement(*args, two_readers=two, broker_id=broker["id"])
    else:
        key = f"{source_key}:{index}" if source_key else None
        if not (key and store.find_by_source(key, broker["id"])):
            entitlements.guard(broker, "active_listing")
        result = pipeline.run_listing(*args, source_key=key, two_readers=two,
                                      broker_id=broker["id"])
    result["segment"] = {"index": index, "marker": seg.marker, "unsure": seg.unsure}
    if seg.unsure:
        result["split_check"] = UNSURE_SAY
    return result


def split_items(heard: dict, broker: dict) -> list[tuple[segments.Segment, str]]:
    """Reading: the transcripts cut into items (English segment + its romanized twin)."""
    with areas.city_scope(broker["id"]):
        return segments.paired(heard["transcript_en"], heard["transcript_original"])


def read_items(heard: dict, broker: dict, source: str = "voice",
               source_key: str | None = None,
               pairs: list[tuple[segments.Segment, str]] | None = None) -> dict:
    """Transcripts -> split into items -> one RESULT each, plus the summary line."""
    pairs = split_items(heard, broker) if pairs is None else pairs
    items: list[dict] = []
    for index, (seg, original) in enumerate(pairs):
        try:
            items.append(_one(seg, original, heard, source, broker, index, source_key))
        except entitlements.PlanLimit as exc:  # out of listings on this plan: say so, keep going
            items.append({"error": "plan limit", "kind": seg.kind, "limit": exc.payload(),
                          "transcript_en": privacy.mask_phones(seg.text)})
    listings = sum(1 for r in items if r.get("kind") == "listing" and not r.get("error"))
    requirements = sum(1 for r in items if r.get("kind") == "requirement" and not r.get("error"))
    return {"summary": summary_text(listings, requirements), "listings": listings,
            "requirements": requirements, "unsure": sum(1 for r in items if r.get("split_check")),
            "items": items, "language": heard["language"], "chunks": heard.get("chunks", 0),
            "transcript_en": privacy.mask_phones(heard["transcript_en"]),
            "stt_ms": heard.get("stt_ms", 0)}


def run_sample(broker: dict) -> dict:
    """The demo long recording through the SAME splitting code (no key needed)."""
    s = sample()
    heard = {"transcript_en": s["transcript_en"], "transcript_original": s["transcript_original"],
             "language": s["language"], "chunks": -(-s["seconds"] // 28), "stt_ms": 0}
    return {**read_items(heard, broker, "sample", f"sample:{s['id']}"), "demo": True}


# ---------------------------------------------------------------- jobs (live progress)


def _purge() -> None:
    old = [k for k, job in JOBS.items() if monotonic() - job["at"] > JOB_TTL_S]
    for k in old:
        JOBS.pop(k, None)


def start_job(chunks: list[bytes], broker: dict, seconds: float) -> dict:
    """Begin hearing `chunks` in the background; returns the job (poll it with view())."""
    _purge()
    job = {"id": "LR" + secrets.token_hex(6), "broker_id": broker["id"], "at": monotonic(),
           "stage": "listening", "done": 0, "chunks": len(chunks), "seconds": round(seconds),
           "items": 0, "result": None, "error": None}
    JOBS[job["id"]] = job
    job["task"] = asyncio.get_running_loop().create_task(_run(job, chunks, broker))
    return job


async def _run(job: dict, chunks: list[bytes], broker: dict) -> None:
    """listening (chunk k of n) -> reading -> matching -> done | error."""
    try:
        heard = await hear_chunks(chunks, lambda done: job.update(done=done))
        chunks.clear()                       # the audio is gone as soon as it is heard
        if not heard["transcript_en"].strip():
            raise ValueError("nothing heard")
        job["stage"] = "reading"
        pairs = await asyncio.to_thread(split_items, heard, broker)
        job.update(stage="matching", items=len(pairs))
        job["result"] = await asyncio.to_thread(read_items, heard, broker, "voice", None, pairs)
        entitlements.record(broker["id"], "voice_note")
        job["stage"] = "done"
    except stt.SarvamError as exc:
        job.update(stage="error", error=exc.message)
    except ValueError:
        job.update(stage="error", error="Didn't hear anything in that recording. "
                                        "Try again, or try the sample.")
    except Exception:  # details in the log, a friendly line for the broker
        log.exception("Long recording failed")
        job.update(stage="error", error="Something went wrong with that recording. "
                                        "Try again, or try the sample.")
    finally:
        chunks.clear()


def view(job_id: str, broker_id: str) -> dict | None:
    """A job as the UI polls it (only its own broker sees it)."""
    job = JOBS.get(job_id)
    if not job or job["broker_id"] != broker_id:
        return None
    return {k: job[k] for k in ("id", "stage", "done", "chunks", "seconds", "items", "result", "error")}
