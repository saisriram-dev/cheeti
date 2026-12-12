"""F14 merge routes: 'Looks like L03 - Merge' (only when the broker taps Merge)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth, dupes

router = APIRouter()
BODY_DOCS = {"requestBody": {"content": {"application/json": {"schema": {
    "type": "object", "properties": {"into": {"type": "string"}}}}}}}


async def _into(request: Request) -> str:
    try:
        body = await request.json()
    except ValueError:
        return ""
    return str(body.get("into") or "") if isinstance(body, dict) else ""


@router.post("/api/listings/{listing_id}/merge", openapi_extra=BODY_DOCS)
async def merge_listing(listing_id: str, request: Request) -> JSONResponse:
    """{into: 'L03'}: keep L03, fill its empty fields from this one, move deals, delete this one."""
    into = await _into(request)
    try:
        return JSONResponse(dupes.merge_listing(auth.current_broker(request)["id"], listing_id, into))
    except dupes.MergeError as exc:
        return JSONResponse({"error": exc.message}, status_code=exc.status)


@router.post("/api/clients/{client_id}/merge", openapi_extra=BODY_DOCS)
async def merge_client(client_id: str, request: Request) -> JSONResponse:
    """{into: 'C03'}: keep C03, fill its empty fields from this one, move deals, delete this one."""
    into = await _into(request)
    try:
        return JSONResponse(dupes.merge_client(auth.current_broker(request)["id"], client_id, into))
    except dupes.MergeError as exc:
        return JSONResponse({"error": exc.message}, status_code=exc.status)
