"""The phone-first app (F04): GET /app and GET /app/{path} serve templates/app.html.

The app itself routes with the URL hash (#/home, #/listings/L01 ...); a path such as
/app/listings is turned into #/listings by the page, so deep links keep working.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app import config

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")


def _page(request: Request) -> HTMLResponse:
    """Render the app shell with the current mode (demo or live)."""
    return templates.TemplateResponse(request, "app.html", {"health": config.health()})


@router.get("/app", response_class=HTMLResponse)
def app_home(request: Request) -> HTMLResponse:
    """The new app."""
    return _page(request)


@router.get("/app/{path:path}", response_class=HTMLResponse)
def app_deep_link(path: str, request: Request) -> HTMLResponse:
    """Any /app/... path serves the same page; the front end picks the screen."""
    return _page(request)
