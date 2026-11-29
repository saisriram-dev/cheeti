"""FastAPI app: main page, health check, static files and auto-loaded route modules."""

import importlib
import logging
import pkgutil
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config

APP_DIR = Path(__file__).resolve().parent
log = logging.getLogger("cheeti")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Cheeti", docs_url=None, redoc_url=None)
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
