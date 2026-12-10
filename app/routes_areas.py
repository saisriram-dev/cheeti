"""Learned areas (F07): GET /api/areas, POST /api/areas {name, near[]}."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import areas, auth

router = APIRouter()
BODY_DOCS = {"requestBody": {"content": {"application/json": {"schema": {"type": "object"}}}}}


@router.get("/api/areas")
def list_areas(request: Request) -> dict:
    """{known: number of built-in areas, learned: this broker's own areas}."""
    broker_id = auth.current_broker(request)["id"]
    learned = areas.learned(broker_id)
    return {"known": len(areas.names(broker_id)) - len(learned),
            "learned": [{"name": a["name"], "near": a["near"]} for a in learned]}


@router.post("/api/areas", openapi_extra=BODY_DOCS)
async def add_area(request: Request) -> JSONResponse:
    """Save a new area for this broker; the parser knows it from the next note on."""
    try:
        body = await request.json()
    except Exception:  # not JSON
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"error": "Please send {name, near[]} as JSON"}, status_code=400)
    try:
        out = areas.add(auth.current_broker(request)["id"], body.get("name", ""), body.get("near"))
    except areas.AreaError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(out, status_code=200 if out["existing"] else 201)
