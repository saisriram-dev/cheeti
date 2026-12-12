"""Deals + money routes (F08): list, create, change deals; deals from a WhatsApp match; money."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth, deals

router = APIRouter()
BODY_DOCS = {"requestBody": {"content": {"application/json": {"schema": {"type": "object"}}}}}


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


async def _body(request: Request) -> dict | None:
    """The JSON object body, or None if it isn't one."""
    try:
        body = await request.json()
    except Exception:  # not JSON
        return None
    return body if isinstance(body, dict) else None


def _broker_id(request: Request) -> str:
    return auth.current_broker(request)["id"]


@router.get("/api/deals")
def list_deals(request: Request, stage: str | None = None, listing_id: str | None = None,
               client_id: str | None = None) -> JSONResponse:
    """The broker's deals; ?stage= / ?listing_id= / ?client_id= filter them."""
    try:
        return JSONResponse(deals.list_deals(_broker_id(request), stage or None, listing_id,
                                             client_id))
    except deals.DealError as exc:
        return error(exc.message, exc.status)


@router.post("/api/deals", openapi_extra=BODY_DOCS)
async def create_deal(request: Request) -> JSONResponse:
    """{listing_id, client_id?, stage?, commission_expected?, split_pct?, next_action_at?}."""
    body = await _body(request)
    if body is None:
        return error("Please send the deal as JSON")
    try:
        deal, created = deals.create_once(body, _broker_id(request))
    except deals.DealError as exc:
        return error(exc.message, exc.status)
    return JSONResponse(deal, status_code=201 if created else 200)


@router.post("/api/deals/from-match", openapi_extra=BODY_DOCS)
async def deal_from_match(request: Request) -> JSONResponse:
    """{listing_id, client_id}: 'Send on WhatsApp' was tapped -> deal at stage 'sent' (idempotent)."""
    body = await _body(request)
    if body is None:
        return error("Please send listing_id and client_id as JSON")
    try:
        deal, created = deals.from_match(str(body.get("listing_id") or ""),
                                         str(body.get("client_id") or ""), _broker_id(request))
    except deals.DealError as exc:
        return error(exc.message, exc.status)
    return JSONResponse({**deal, "created": created}, status_code=201 if created else 200)


@router.get("/api/deals/{deal_id}")
def get_deal(deal_id: str, request: Request) -> JSONResponse:
    """One of the broker's deals."""
    found = deals.get_deal(deal_id, _broker_id(request))
    return JSONResponse(found) if found else error("Deal not found", 404)


@router.patch("/api/deals/{deal_id}", openapi_extra=BODY_DOCS)
async def update_deal(deal_id: str, request: Request) -> JSONResponse:
    """{stage?, commission_expected?, commission_earned?, next_action_at?, next_action_note?}.

    A network deal moving to closed also takes {collected_by: "me"|"partner", commission_total?}."""
    body = await _body(request)
    if body is None:
        return error("Please send the changes as JSON")
    try:
        return JSONResponse(deals.update(deal_id, body, _broker_id(request)))
    except deals.DealError as exc:  # 409 + {need: "sign", link} when the agreement isn't signed
        return JSONResponse({"error": exc.message, **exc.extra}, status_code=exc.status)


@router.get("/api/money")
def money(request: Request) -> JSONResponse:
    """{pipeline_expected, earned_this_month, by_stage, needs_reply, today}."""
    return JSONResponse(deals.money_summary(_broker_id(request)))
