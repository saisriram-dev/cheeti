"""Inventory update routes (M9): voice commands and Today's brief."""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import auth, brief, commands, deals, pipeline, trust

router = APIRouter()
log = logging.getLogger("cheeti")
MAX_TEXT = 5_000  # characters (F15: a huge text is refused, not parsed)


class CommandIn(BaseModel):
    text: str = ""
    closed_to: str | None = None   # F09C Deal Lock answer: partner_client | own_client | other
    intro_id: str | None = None    # which partner's client, when there are several
    amount_rupees: str | int | None = None  # the commission really collected (optional)
    inline_question: bool = False  # the app asks "who took it?" itself: answer 200, not 409


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


@router.post("/api/command")
def command(body: CommandIn, request: Request) -> JSONResponse:
    """'Kondapur 2BHK rented out', 'L06 available again', 'L02 rent 29 thousand'.

    Deal updates ('Priya visit tomorrow 11 am', 'Rahul not interested') are checked first,
    then SafeSplit answers ('Priya ki', 'I paid my partner 13500').
    """
    text = body.text.strip()
    if not text:
        return error("Please say or type the update first")
    if len(text) > MAX_TEXT:
        return error("That is too long. Please say one update at a time.")
    broker_id = auth.current_broker(request)["id"]
    try:
        out = (trust.trust_question(text, broker_id)  # F18: "trust enta?" while an intro is open
               or deals.voice(text, broker_id) or trust.voice(text, broker_id)
               or commands.run_command(text, broker_id, body.closed_to, body.intro_id, body.amount_rupees))
    except (trust.TrustError, deals.DealError) as exc:  # "commission 50 crore" -> 400, not 500
        return JSONResponse({"error": exc.message, **exc.extra}, status_code=exc.status)
    out.setdefault("language", deals.language_of(text))  # the page replies in the broker's language
    # A signed co-deal is locked: "who rented it?" must be answered first (409 + the question).
    asked = out.get("action") == "ask_closed_to" and not body.inline_question
    return JSONResponse(out, status_code=409 if asked else 200)


@router.get("/api/brief")
def today_brief(request: Request, today: str | None = None) -> JSONResponse:
    """Today's brief; ?today=YYYY-MM-DD picks the day (for tests and demos)."""
    try:
        day = date.fromisoformat(today) if today else pipeline.today()
    except ValueError:
        return error("today must look like 2026-11-27")
    return JSONResponse(brief.today_brief(day, auth.current_broker(request)["id"]))
