"""Open one saved listing (F04): GET /api/listings/{id} -> the full RESULT.

The app's listing page needs the same RESULT a fresh voice note gives (field chips,
read-back, matches, share texts) for a listing saved earlier.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth, pipeline, store

router = APIRouter()


@router.get("/api/listings/{listing_id}")
def open_listing(listing_id: str, request: Request) -> JSONResponse:
    """The broker's listing as a RESULT, or 404 (also for another broker's listing)."""
    broker_id = auth.current_broker(request)["id"]
    got = store.get_listing(listing_id.strip().upper(), broker_id)
    if not got:
        return JSONResponse({"error": "Listing not found"}, status_code=404)
    listing, meta = got
    if "found" not in meta:  # seed rows were never spoken: every saved value counts as said
        meta = {**meta, "found": sorted(k for k, v in listing.items() if v is not None)}
    return JSONResponse(pipeline.listing_result(listing, meta, broker_id=broker_id))
