"""Inventory update routes (M9): voice commands and Today's brief."""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import auth, brief, commands, deals, pipeline

router = APIRouter()
log = logging.getLogger("cheeti")


class CommandIn(BaseModel):
    text: str = ""


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


@router.post("/api/command")
def command(body: CommandIn, request: Request) -> JSONResponse:
    """'Kondapur 2BHK rented out', 'L06 available again', 'L02 rent 29 thousand'.

    Deal updates ('Priya visit tomorrow 11 am', 'Rahul not interested') are checked first.
    """
    text = body.text.strip()
    if not text:
        return error("Please say or type the update first")
    broker_id = auth.current_broker(request)["id"]
    return JSONResponse(deals.voice(text, broker_id) or commands.run_command(text, broker_id))


@router.get("/api/brief")
def today_brief(request: Request, today: str | None = None) -> JSONResponse:
    """Today's brief; ?today=YYYY-MM-DD picks the day (for tests and demos)."""
    try:
        day = date.fromisoformat(today) if today else pipeline.today()
    except ValueError:
        return error("today must look like 2026-11-27")
    return JSONResponse(brief.today_brief(day, auth.current_broker(request)["id"]))
