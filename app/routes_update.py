"""Inventory update routes (M9): voice commands and Today's brief."""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import auth, brief, commands, pipeline

router = APIRouter()
log = logging.getLogger("cheeti")


class CommandIn(BaseModel):
    text: str = ""


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


@router.post("/api/command")
def command(body: CommandIn, request: Request) -> JSONResponse:
    """'Kondapur 2BHK rented out', 'L06 available again', 'L02 rent 29 thousand'."""
    text = body.text.strip()
    if not text:
        return error("Please say or type the update first")
    return JSONResponse(commands.run_command(text, auth.current_broker(request)["id"]))


@router.get("/api/brief")
def today_brief(request: Request, today: str | None = None) -> JSONResponse:
    """Today's brief; ?today=YYYY-MM-DD picks the day (for tests and demos)."""
    try:
        day = date.fromisoformat(today) if today else pipeline.today()
    except ValueError:
        return error("today must look like 2026-11-27")
    return JSONResponse(brief.today_brief(day, auth.current_broker(request)["id"]))
