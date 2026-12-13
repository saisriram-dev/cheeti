"""FastAPI app: main page, health check, static files and auto-loaded route modules."""

import asyncio
import hashlib
import importlib
import json
import logging
import pkgutil
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import (audio, auth, clients as client_book, config, entitlements, idempotency, metrics,
                 parse, pipeline, store, stt, tts)

APP_DIR = Path(__file__).resolve().parent
FIXTURES = APP_DIR / "fixtures"
log = logging.getLogger("cheeti")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Cheeti")
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
templates = Jinja2Templates(directory=APP_DIR / "templates")


@app.middleware("http")
async def revalidate_static(request: Request, call_next) -> Response:
    """Static files: the browser re-checks each time (a cheap 304), so updates show at once.

    Without this, lazily imported page modules (e.g. pages/more.js) stay stale after a deploy.
    """
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def _session_city(token: str) -> str | None:
    broker = auth.session_broker(token)
    return broker["city"] if broker else None


@app.middleware("http")
async def broker_city(request: Request, call_next) -> Response:
    """F12: parse and match with the logged-in broker's city (Hyderabad or Bengaluru) areas.
    No session = demo broker B01 = Hyderabad, so nothing changes for "/" and CI."""
    token = request.cookies.get(auth.COOKIE)
    if not token or request.url.path.startswith("/static/"):
        return await call_next(request)
    reset = parse.set_city(await run_in_threadpool(_session_city, token))
    try:
        return await call_next(request)
    finally:
        parse._city.reset(reset)


def _replay(saved: dict) -> Response:
    return Response(content=saved["body"], status_code=saved["status"],
                    media_type=saved["content_type"], headers={"Idempotent-Replay": "true"})


def _key_owner(request: Request) -> str:
    broker = auth.session_broker(request.cookies.get(auth.COOKIE))
    return broker["id"] if broker else store.DEFAULT_BROKER


@app.middleware("http")
async def idempotent_posts(request: Request, call_next) -> Response:
    """F14: the same Idempotency-Key again -> the first answer, nothing runs twice."""
    key = request.headers.get(idempotency.HEADER)
    if not idempotency.applies(request.method, request.url.path, key):
        return await call_next(request)
    owner = await run_in_threadpool(_key_owner, request)
    route = request.url.path
    state, saved = await run_in_threadpool(idempotency.begin, key, owner, route)
    if state == "busy":
        saved = await run_in_threadpool(idempotency.wait, key, owner, route)
        if saved is None:
            return JSONResponse({"error": "Still working on your first tap. Please try again."},
                                status_code=409)
    if saved is not None:
        return _replay(saved)
    try:
        response = await call_next(request)
        body = b"".join([chunk async for chunk in response.body_iterator])
    except BaseException:
        await run_in_threadpool(idempotency.drop, key, owner, route)
        raise
    await run_in_threadpool(idempotency.finish, key, owner, route, response.status_code, body,
                            response.headers.get("content-type", ""))
    out = Response(content=body, status_code=response.status_code)
    out.raw_headers = response.raw_headers
    return out


MAX_JSON_BYTES = 64 * 1024  # F15: a voice note's text is a few KB; 1 MB of JSON is an attack
MAX_TEXT = 5_000            # characters of one typed/spoken text (~5 minutes of speech)
TOO_BIG = "That is too long. Please send a shorter message."


@app.middleware("http")
async def limit_json(request: Request, call_next) -> Response:
    """Refuse a JSON body over 64 KB with a friendly 413 (uploads are multipart: not limited here)."""
    kind = request.headers.get("content-type", "")
    size = request.headers.get("content-length", "")
    if kind.startswith("application/json") and size.isdigit() and int(size) > MAX_JSON_BYTES:
        return JSONResponse({"error": TOO_BIG}, status_code=413)
    return await call_next(request)


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
}


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    """No MIME sniffing, no full URLs to other sites, and Cheeti is never shown inside a frame."""
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def include_route_modules(target: FastAPI) -> list[str]:
    """Include the `router` of every app/routes_*.py module. Returns module names."""
    loaded: list[str] = []
    for info in sorted(pkgutil.iter_modules([str(APP_DIR)]), key=lambda m: m.name):
        if not info.name.startswith("routes_"):
            continue
        module = importlib.import_module(f"app.{info.name}")
        router = getattr(module, "router", None)
        if isinstance(router, APIRouter):
            target.include_router(router)
            loaded.append(info.name)
        else:
            log.warning("app/%s.py has no APIRouter named router; skipped", info.name)
    return loaded


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    """Render the single app page with the current mode badge."""
    return templates.TemplateResponse(request, "index.html", {"health": config.health()})


@app.get("/api/health")
def health() -> dict:
    """Report demo mode and which speech/LLM providers are active."""
    return config.health()


# ---------------------------------------------------------------- core API (M3)


class TextIn(BaseModel):
    text: str = ""
    kind: Literal["listing", "requirement"] = "listing"
    source: str | None = None  # "speech" = browser speech (counts as a voice note); typed: none


class AmendIn(BaseModel):
    text: str = ""
    source: str | None = None


class FixIn(BaseModel):
    field: str
    value: Any = None
    closed_to: str | None = None   # F09C: who took it, when status -> closed on a locked co-deal
    intro_id: str | None = None


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


@lru_cache
def load_samples() -> list[dict]:
    """Saved demo samples s1-s5."""
    return json.loads((FIXTURES / "samples.json").read_text(encoding="utf-8"))


FINALE_SAMPLES = ("hi1", "hi2", "k1", "k2")   # F07 Hindi-English; F12 Kannada-English
BENGALURU_SAMPLES = ("k1", "k2")   # Bengaluru areas: offered to Bengaluru brokers only


@lru_cache
def load_finale_samples() -> list[dict]:
    """Finale samples (no audio): hi1, hi2 (Hindi-English), k1, k2 (Kannada-English)."""
    rows = json.loads((FIXTURES / "samples_finale.json").read_text(encoding="utf-8"))
    return [s for s in rows if s["id"] in FINALE_SAMPLES]


def app_samples(city: str) -> list[dict]:
    """The /app sample buttons for a broker's city: Bengaluru -> k1, k2; Hyderabad -> the
    Round 2 samples + hi1, hi2."""
    finale = load_finale_samples()
    if city == parse.BENGALURU:
        return [s for s in finale if s["id"] in BENGALURU_SAMPLES]
    return [*load_samples(), *(s for s in finale if s["id"] not in BENGALURU_SAMPLES)]


def sample_by_id(sample_id: str) -> dict | None:
    return next((s for s in [*load_samples(), *load_finale_samples()] if s["id"] == sample_id),
                None)


def audio_path(sample: dict) -> Path | None:
    """Recorded audio for a sample, if the file exists."""
    name = sample.get("audio")
    path = FIXTURES / "audio" / name if name else None
    return path if path and path.is_file() else None


@app.get("/api/samples")
def samples(all: int = 0) -> list[dict]:  # noqa: A002 - query name the UI sends
    """Sample buttons; audio_url is null when the recording is missing.
    ?all=1 (the /app): the broker's city's samples: Hyderabad = Round 2 + hi1, hi2;
    Bengaluru = k1, k2 (F12)."""
    rows = app_samples(parse.current_city()) if all else load_samples()
    return [
        {"id": s["id"], "title": s["title"], "language": s["language"], "kind": s["kind"],
         "audio_url": f"/api/samples/{s['id']}/audio" if audio_path(s) else None}
        for s in rows
    ]


@app.get("/api/samples/{sample_id}/audio", response_model=None)
def sample_audio(sample_id: str) -> FileResponse | JSONResponse:
    """Serve a sample's recording."""
    sample = sample_by_id(sample_id)
    path = audio_path(sample) if sample else None
    return FileResponse(path) if path else error("Not found", 404)


def broker_id(request: Request) -> str:
    """Id of the logged-in broker (demo broker B01 without a session)."""
    return auth.current_broker(request)["id"]


def over_limit(broker: dict, *kinds: str) -> JSONResponse | None:
    """HTTP 402 (plan limit) if one more of any `kind` breaks the broker's plan, else None."""
    try:
        for kind in kinds:
            entitlements.guard(broker, kind)
    except entitlements.PlanLimit as exc:
        return JSONResponse(exc.payload(), status_code=402)
    return None


@app.post("/api/samples/{sample_id}/run")
def run_sample(sample_id: str, request: Request) -> JSONResponse:
    """Run a sample's saved transcript through parse -> match -> share (no keys needed)."""
    sample = sample_by_id(sample_id)
    if not sample:
        return error("Not found", 404)
    args = (sample["transcript_en"], sample["transcript_original"], "sample", sample["language"])
    broker = auth.current_broker(request)
    owner = broker["id"]
    if sample["kind"] != "requirement" and not store.find_by_source(f"sample:{sample_id}", owner):
        blocked = over_limit(broker, "active_listing")  # a sample is never a voice note
        if blocked:
            return blocked
    if sample["kind"] == "requirement":
        result = pipeline.run_requirement(*args, broker_id=owner)
    else:
        result = pipeline.run_listing(*args, source_key=f"sample:{sample_id}", broker_id=owner)
    path = audio_path(sample)
    result["audio_url"] = f"/api/samples/{sample_id}/audio" if path else None
    return JSONResponse(result)


@app.post("/api/text")
def run_text(body: TextIn, request: Request) -> JSONResponse:
    """Typed (or browser-spoken: source "speech", counted as a voice note) listing or requirement."""
    if not body.text.strip():
        return error("Please say or type something first")
    if len(body.text) > MAX_TEXT:
        return error(TOO_BIG)
    broker = auth.current_broker(request)
    voice = entitlements.is_voice(body.source)
    kinds =(["voice_note"] if voice else []) + (["active_listing"] if body.kind == "listing" else [])
    blocked = over_limit(broker, *kinds)
    if blocked:
        return blocked
    result = pipeline.run_text(body.text.strip(), body.kind, broker_id=broker["id"])
    if voice:
        entitlements.record(broker["id"], "voice_note")
    return JSONResponse(result)


@app.post("/api/listings/{listing_id}/amend")
def amend(listing_id: str, body: AmendIn, request: Request) -> JSONResponse:
    """Update only the fields said in the text, then re-match."""
    if not body.text.strip():
        return error("Please say or type the fix first")
    if len(body.text) > MAX_TEXT:
        return error(TOO_BIG)
    broker = auth.current_broker(request)
    voice = entitlements.is_voice(body.source)
    blocked = over_limit(broker, "voice_note") if voice else None
    if blocked:
        return blocked
    result = pipeline.amend_listing(listing_id, body.text.strip(), broker["id"])
    if not result:
        return error("Listing not found", 404)
    if voice:
        entitlements.record(broker["id"], "voice_note")
    return JSONResponse(result)


@app.post("/api/listings/{listing_id}/fix")
def fix(listing_id: str, body: FixIn, request: Request) -> JSONResponse:
    """Set one field to a typed or picked value (status closed/active runs the Deal Lock)."""
    from app import trust

    owner = broker_id(request)
    listing_id = listing_id.strip().upper()
    status = str(body.value or "").strip().lower() if body.field == "status" else None
    try:
        if status == "closed" and store.get_listing(listing_id, owner):
            ask = trust.ask_who(owner, listing_id, "en", body.closed_to, body.intro_id)
            if ask:
                return JSONResponse(ask, status_code=409)
        result = pipeline.fix_listing(listing_id, body.field, body.value, owner)
        if result and status == "closed":
            trust.on_listing_closed(owner, listing_id, body.closed_to, body.intro_id)
        elif result and status == "active":
            trust.on_reopened(owner, listing_id)
    except trust.TrustError as exc:
        return JSONResponse({"error": exc.message, **exc.extra}, status_code=exc.status)
    except ValueError as exc:
        return error(str(exc))
    return JSONResponse(result) if result else error("Listing not found", 404)


@app.get("/api/listings")
def listings(request: Request) -> list[dict]:
    """The broker's listings, newest first."""
    return store.list_listings(broker_id(request))


@app.get("/api/clients")
def clients(request: Request) -> list[dict]:
    """The broker's saved clients (phones masked)."""
    return client_book.list_public(broker_id(request))


# ---------------------------------------------------------------- Sarvam voice (M5A)

NOTHING_HEARD = "Didn't hear anything in that recording. Try again, or try a sample."
# The routes read the body themselves (key check first), so describe it for /docs.
BINARY = {"type": "string", "format": "binary"}
STT_DOCS = {"requestBody": {"content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["file"], "properties": {"file": BINARY}}}}}}
NOTES_DOCS = {"requestBody": {"content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["files"],
    "properties": {"files": {"type": "array", "items": BINARY},
                   "kind": {"type": "string", "enum": ["listing", "requirement"],
                            "default": "listing"}}}}}}}
TTS_DOCS = {"requestBody": {"content": {"application/json": {"schema": {
    "type": "object", "required": ["text"],
    "properties": {"text": {"type": "string"},
                   "language": {"type": "string", "enum": ["te", "hi", "kn", "en"], "default": "te"},
                   "speaker": {"type": "string"}, "pace": {"type": "number"},
                   "temperature": {"type": "number"}, "preprocess": {"type": "boolean"}}}}}}}


class TtsIn(BaseModel):
    text: str = ""
    language: str = "te"
    speaker: str | None = None        # F06b voice-lab overrides (checked in tts.with_overrides)
    pace: float | None = None
    temperature: float | None = None
    preprocess: bool | None = None


async def _uploads(request: Request) -> list:
    """Uploaded files from form fields 'files' (several) or 'file' (one)."""
    try:
        form = await request.form()
    except Exception:  # not multipart, or broken body
        log.info("Could not read upload form on %s", request.url.path, exc_info=True)
        return []
    items = form.getlist("files") + form.getlist("file")
    return [item for item in items if hasattr(item, "read")]


async def _close(uploads: list) -> None:
    """Close uploads so no spooled audio stays on disk."""
    for upload in uploads:
        try:
            await upload.close()
        except Exception:  # already closed
            pass


async def _hear(upload) -> dict:
    """One upload -> convert -> Sarvam STT. Adds convert_ms. Raises AudioError/SarvamError."""
    try:
        data = await upload.read()
    finally:
        await _close([upload])
    start = perf_counter()
    chunks = await asyncio.to_thread(audio.prepare, data, upload.filename or "audio")
    convert_ms = int(round((perf_counter() - start) * 1000))
    heard = await stt.transcribe(chunks, hashlib.sha256(data).hexdigest())
    return {**heard, "convert_ms": convert_ms}


def _voice_error(exc: Exception) -> tuple[str, int]:
    """Friendly message + status for a voice failure."""
    if isinstance(exc, audio.AudioError):
        return str(exc), 400
    if isinstance(exc, stt.SarvamError):
        return exc.message, exc.status
    log.exception("Voice note failed")
    return "Something went wrong with that recording. Try a sample.", 500


def _note_result(heard: dict, kind: str, owner: str = store.DEFAULT_BROKER) -> dict:
    """Transcripts -> TWO READERS -> match -> share RESULT, with full timings."""
    args = (heard["transcript_en"], heard["transcript_original"], "voice", heard["language"])
    if kind == "requirement":
        result = pipeline.run_requirement(*args, stt_ms=heard["stt_ms"], two_readers=True,
                                          broker_id=owner)
    else:
        result = pipeline.run_listing(*args, stt_ms=heard["stt_ms"], two_readers=True,
                                      broker_id=owner, hot=True)
    timings = result["timings_ms"]
    timings["convert"] = heard["convert_ms"]
    timings["total"] += heard["convert_ms"]
    result["language_code"] = heard.get("language_code")
    metrics.record(result, "voice")  # F10: the full voice-to-card time, convert included
    return result


@app.post("/api/stt", openapi_extra=STT_DOCS)
async def speech_to_text(request: Request) -> JSONResponse:
    """One recording -> {transcript_en, transcript_original, language, timings_ms}."""
    if not config.sarvam_key():
        return error("key not set")
    uploads = await _uploads(request)
    if not uploads:
        return error("Please attach a recording (form field 'file')")
    try:
        heard = await _hear(uploads[0])
    except Exception as exc:  # friendly message, details in the log
        return error(*_voice_error(exc))
    finally:
        await _close(uploads)
    return JSONResponse({
        "transcript_en": heard["transcript_en"],
        "transcript_original": heard["transcript_original"],
        "language": heard["language"],
        "language_code": heard["language_code"],
        "timings_ms": {"convert": heard["convert_ms"], "stt": heard["stt_ms"],
                       "total": heard["convert_ms"] + heard["stt_ms"]},
    })


@app.post("/api/notes", openapi_extra=NOTES_DOCS)
async def voice_notes(request: Request) -> JSONResponse:
    """One or more voice notes -> one RESULT each (a list, in upload order).

    Form: files=<audio> (repeatable) and optional kind=listing|requirement.
    A failed file gives {"error", "filename"} in its place; if all fail, the first error.
    """
    if not config.sarvam_key():
        return error("key not set")
    uploads = await _uploads(request)
    if not uploads:
        return error("Please attach a voice note (form field 'files')")
    form = await request.form()
    kind = "requirement" if form.get("kind") == "requirement" else "listing"
    broker = auth.current_broker(request)
    owner = broker["id"]
    blocked = over_limit(broker, "voice_note", *(["active_listing"] if kind == "listing" else []))
    if blocked:
        await _close(uploads)
        return blocked
    results, failures = [], []
    try:
        for upload in uploads:
            try:
                heard = await _hear(upload)
                if not heard["transcript_en"].strip():
                    raise audio.AudioError(NOTHING_HEARD)
                results.append(_note_result(heard, kind, owner))
            except Exception as exc:  # one bad file must not sink the others
                message, status = _voice_error(exc)
                failures.append(status)
                results.append({"error": message, "filename": upload.filename})
    finally:
        await _close(uploads)
    entitlements.record(owner, "voice_note", len(uploads) - len(failures))
    if len(failures) == len(uploads):
        return error(results[0]["error"], failures[0])
    return JSONResponse(results)


@app.post("/api/tts", response_model=None, openapi_extra=TTS_DOCS)
async def text_to_speech(request: Request) -> Response | JSONResponse:
    """Body {"text", "language": "te" (default) | "hi" | "kn" | "en", optional speaker/pace/
    temperature/preprocess} -> WAV (Sarvam bulbul, in this broker's saved voice)."""
    if not config.sarvam_key():
        return error("key not set")
    try:
        body = TtsIn.model_validate(await request.json())
    except Exception:  # not JSON, or wrong shape
        return error("Please send JSON like {\"text\": \"...\", \"language\": \"te\"}")
    try:
        voice = tts.with_overrides(tts.broker_voice(broker_id(request)), body.speaker,
                                   body.pace, body.temperature, body.preprocess)
        wav = await tts.speak(body.text, body.language, voice)
    except ValueError as exc:
        return error(str(exc))
    except stt.SarvamError as exc:
        return error(exc.message, exc.status)
    return Response(content=wav, media_type="audio/wav")


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Return HTTP errors as small JSON, never an HTML error page."""
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
    if exc.status_code == 404:
        detail = "Not found"
    return JSONResponse({"error": detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Bad input -> friendly 422 without internals."""
    where = [(".".join(str(p) for p in e.get("loc", ())), e.get("type")) for e in exc.errors()]
    log.info("Validation error on %s: %s", request.url.path, where)  # never the input (phones, PINs)
    return JSONResponse({"error": "Please check the input and try again"}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Log the stack trace on the server; show the user a friendly message."""
    log.exception("Unexpected error on %s", request.url.path)
    return JSONResponse(
        {"error": "Something went wrong. Try a sample."}, status_code=500
    )


ROUTE_MODULES = include_route_modules(app)
