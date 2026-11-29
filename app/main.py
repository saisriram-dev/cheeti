"""FastAPI app: main page, health check, static files and auto-loaded route modules."""

import importlib
import json
import logging
import pkgutil
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config, pipeline, store

APP_DIR = Path(__file__).resolve().parent
FIXTURES = APP_DIR / "fixtures"
log = logging.getLogger("cheeti")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Cheeti")
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
templates = Jinja2Templates(directory=APP_DIR / "templates")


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


class AmendIn(BaseModel):
    text: str = ""


class FixIn(BaseModel):
    field: str
    value: Any = None


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


@lru_cache
def load_samples() -> list[dict]:
    """Saved demo samples s1-s5."""
    return json.loads((FIXTURES / "samples.json").read_text(encoding="utf-8"))


def sample_by_id(sample_id: str) -> dict | None:
    return next((s for s in load_samples() if s["id"] == sample_id), None)


def audio_path(sample: dict) -> Path | None:
    """Recorded audio for a sample, if the file exists."""
    name = sample.get("audio")
    path = FIXTURES / "audio" / name if name else None
    return path if path and path.is_file() else None


@app.get("/api/samples")
def samples() -> list[dict]:
    """Sample buttons; audio_url is null when the recording is missing."""
    return [
        {"id": s["id"], "title": s["title"], "language": s["language"], "kind": s["kind"],
         "audio_url": f"/api/samples/{s['id']}/audio" if audio_path(s) else None}
        for s in load_samples()
    ]


@app.get("/api/samples/{sample_id}/audio", response_model=None)
def sample_audio(sample_id: str) -> FileResponse | JSONResponse:
    """Serve a sample's recording."""
    sample = sample_by_id(sample_id)
    path = audio_path(sample) if sample else None
    return FileResponse(path) if path else error("Not found", 404)


@app.post("/api/samples/{sample_id}/run")
def run_sample(sample_id: str) -> JSONResponse:
    """Run a sample's saved transcript through parse -> match -> share (no keys needed)."""
    sample = sample_by_id(sample_id)
    if not sample:
        return error("Not found", 404)
    args = (sample["transcript_en"], sample["transcript_original"], "sample", sample["language"])
    if sample["kind"] == "requirement":
        result = pipeline.run_requirement(*args)
    else:
        result = pipeline.run_listing(*args, source_key=f"sample:{sample_id}")
    path = audio_path(sample)
    result["audio_url"] = f"/api/samples/{sample_id}/audio" if path else None
    return JSONResponse(result)


@app.post("/api/text")
def run_text(body: TextIn) -> JSONResponse:
    """Typed (or browser-spoken) listing or requirement."""
    if not body.text.strip():
        return error("Please say or type something first")
    return JSONResponse(pipeline.run_text(body.text.strip(), body.kind))


@app.post("/api/listings/{listing_id}/amend")
def amend(listing_id: str, body: AmendIn) -> JSONResponse:
    """Update only the fields said in the text, then re-match."""
    if not body.text.strip():
        return error("Please say or type the fix first")
    result = pipeline.amend_listing(listing_id, body.text.strip())
    return JSONResponse(result) if result else error("Listing not found", 404)


@app.post("/api/listings/{listing_id}/fix")
def fix(listing_id: str, body: FixIn) -> JSONResponse:
    """Set one field to a typed or picked value."""
    try:
        result = pipeline.fix_listing(listing_id, body.field, body.value)
    except ValueError as exc:
        return error(str(exc))
    return JSONResponse(result) if result else error("Listing not found", 404)


@app.get("/api/listings")
def listings() -> list[dict]:
    """All listings, newest first."""
    return store.list_listings()


@app.get("/api/clients")
def clients() -> list[dict]:
    """Saved clients (samples)."""
    return store.list_clients()


def _needs_sarvam() -> JSONResponse:
    """Voice endpoints: 400 without a key; live voice arrives in a later milestone."""
    if not config.sarvam_key():
        return error("key not set")
    return error("Live voice is not switched on yet. Try a sample.", 503)


@app.post("/api/stt")
def stt() -> JSONResponse:
    return _needs_sarvam()


@app.post("/api/notes")
def notes() -> JSONResponse:
    return _needs_sarvam()


@app.post("/api/tts")
def tts() -> JSONResponse:
    return _needs_sarvam()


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
    log.info("Validation error on %s: %s", request.url.path, exc.errors())
    return JSONResponse({"error": "Please check the input and try again"}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Log the stack trace on the server; show the user a friendly message."""
    log.exception("Unexpected error on %s", request.url.path)
    return JSONResponse(
        {"error": "Something went wrong. Try a sample."}, status_code=500
    )


ROUTE_MODULES = include_route_modules(app)
