"""Cheeti Network routes (F09): blind sharing, opportunities, intros, the reveal, badges."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from app import auth, entitlements, network, trust

router = APIRouter()
BODY_DOCS = {"requestBody": {"content": {"application/json": {"schema": {"type": "object"}}}}}


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


async def _body(request: Request) -> dict:
    """The JSON object body ({} when empty or not an object)."""
    try:
        body = await request.json()
    except Exception:  # empty or not JSON
        return {}
    return body if isinstance(body, dict) else {}


def _me(request: Request) -> str:
    return auth.current_broker(request)["id"]


def _run(fn, *args) -> JSONResponse:
    try:
        return JSONResponse(fn(*args))
    except network.NetworkError as exc:
        return error(exc.message, exc.status)


@router.get("/api/network/share/{listing_id}")
def share_state(listing_id: str, request: Request) -> JSONResponse:
    """{shared, can_share, card, preview}: exactly what other brokers would see."""
    return _run(network.share_state, _me(request), listing_id)


@router.put("/api/network/share/{listing_id}", openapi_extra=BODY_DOCS)
async def share(listing_id: str, request: Request) -> JSONResponse:
    """{shared: bool}: share one of my active listings blind, or stop sharing it."""
    body = await _body(request)
    if not isinstance(body.get("shared"), bool):
        try:
            network.share_state(_me(request), listing_id)  # another broker's listing: 404 first
        except network.NetworkError as exc:
            return error(exc.message, exc.status)
        return error("Send {\"shared\": true} or {\"shared\": false}")
    return _run(network.set_shared, _me(request), listing_id, body["shared"])


@router.get("/api/network/opportunities")
def opportunities(request: Request) -> JSONResponse:
    """Blind cards: other brokers' shared listings that fit my clients (60+), best first."""
    return _run(network.opportunities, _me(request))


@router.post("/api/network/request", openapi_extra=BODY_DOCS)
async def request_intro(request: Request) -> JSONResponse:
    """{opp_id, split_client_pct?} -> an intro request with my proposed split (default 50).

    Free plan: 1 outgoing request a month (402 after that); receiving is always unlimited.
    An overdue SafeSplit settlement: 423 "network paused" until it is paid.
    """
    body = await _body(request)
    broker = auth.current_broker(request)
    paused = trust.pause_state(broker["id"])  # F09C: an overdue settlement pauses the network
    if paused:
        return JSONResponse({"error": "network paused", "say": paused["say"],
                             "settlement_id": paused["settlement_id"],
                             "intro_id": paused["intro_id"]}, status_code=423)
    try:
        entitlements.guard(broker, "network_request")
        out = network.request_intro(broker["id"], str(body.get("opp_id") or ""),
                                    body.get("split_client_pct"))
    except entitlements.PlanLimit as exc:
        return JSONResponse(exc.payload(), status_code=402)
    except network.NetworkError as exc:
        return error(exc.message, exc.status)
    entitlements.record(broker["id"], "network_request")
    return JSONResponse(out, status_code=201)


@router.get("/api/network/requests")
def requests_for_me(request: Request) -> JSONResponse:
    """Intro requests waiting on my listings (the client shown blind)."""
    return _run(network.incoming, _me(request))


@router.post("/api/network/requests/{intro_id}/accept", openapi_extra=BODY_DOCS)
async def accept(intro_id: str, request: Request) -> JSONResponse:
    """Agree to the split the other broker offered -> both sides revealed, a deal in each pipeline."""
    body = await _body(request)
    return _run(network.decide, _me(request), intro_id, True, body.get("split_client_pct"))


@router.post("/api/network/requests/{intro_id}/counter", openapi_extra=BODY_DOCS)
async def counter(intro_id: str, request: Request) -> JSONResponse:
    """{split_client_pct}: answer with another split; nothing is revealed, their move next."""
    body = await _body(request)
    return _run(network.counter_as_listing, _me(request), intro_id, body.get("split_client_pct"))


@router.post("/api/network/requests/{intro_id}/decline")
def decline(intro_id: str, request: Request) -> JSONResponse:
    """Decline: nothing is revealed to anyone."""
    return _run(network.decide, _me(request), intro_id, False)


@router.post("/api/network/intros/{intro_id}/agree")
def agree(intro_id: str, request: Request) -> JSONResponse:
    """My request was countered: agree to their split -> both sides revealed, two deals."""
    return _run(network.answer_as_client, _me(request), intro_id, "agree")


@router.post("/api/network/intros/{intro_id}/counter", openapi_extra=BODY_DOCS)
async def counter_back(intro_id: str, request: Request) -> JSONResponse:
    """{split_client_pct}: my request was countered; offer another split (my share)."""
    body = await _body(request)
    return _run(network.answer_as_client, _me(request), intro_id, "counter",
                body.get("split_client_pct"))


@router.post("/api/network/intros/{intro_id}/withdraw")
def walk_away(intro_id: str, request: Request) -> JSONResponse:
    """Walk away from my open request: nothing is revealed to anyone."""
    return _run(network.withdraw, _me(request), intro_id)


@router.get("/api/network/active")
def active(request: Request) -> JSONResponse:
    """Accepted co-deals, fully revealed to both brokers."""
    return _run(network.active, _me(request))


@router.get("/api/network/active/{intro_id}/whatsapp", response_model=None)
def whatsapp(intro_id: str, request: Request) -> Response:
    """Open WhatsApp with the partner broker (a redirect, so the number never sits in JSON)."""
    try:
        return RedirectResponse(network.whatsapp_link(_me(request), intro_id), status_code=302)
    except network.NetworkError as exc:
        return error(exc.message, exc.status)


@router.get("/api/network/summary")
def summary(request: Request) -> JSONResponse:
    """{opportunities, incoming_requests, active} for the badges."""
    return _run(network.summary, _me(request))
