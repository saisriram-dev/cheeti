"""Privacy center routes (F05): reveal a number with the PIN, access log, export, delete."""

from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from app import auth, privacy

router = APIRouter()


class PinIn(BaseModel):
    pin: str = ""


class DeleteIn(BaseModel):
    confirm: str = ""
    pin: str = ""


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


def _broker_id(request: Request) -> str:
    return auth.current_broker(request)["id"]


@router.post("/api/listings/{listing_id}/owner-phone")
def owner_phone(listing_id: str, body: PinIn, request: Request) -> JSONResponse:
    """{pin} -> {phone}; 401 wrong PIN, 423 locked (same lockout as login)."""
    try:
        found = privacy.owner_phone(listing_id.strip().upper(), _broker_id(request), body.pin)
    except privacy.PrivacyError as exc:
        return error(exc.message, exc.status)
    return JSONResponse(found, headers={"Cache-Control": "no-store"})


@router.post("/api/clients/{client_id}/phone")
def client_phone(client_id: str, body: PinIn, request: Request) -> JSONResponse:
    """{pin} -> {phone} of one of the broker's clients."""
    try:
        found = privacy.client_phone(client_id.strip().upper(), _broker_id(request), body.pin)
    except privacy.PrivacyError as exc:
        return error(exc.message, exc.status)
    return JSONResponse(found, headers={"Cache-Control": "no-store"})


@router.get("/api/privacy")
def overview(request: Request) -> JSONResponse:
    """{counts: {listings, clients, deals, photos}, log: [last 20]}."""
    return JSONResponse(privacy.overview(_broker_id(request)))


@router.get("/api/me/export")
def export(request: Request) -> Response:
    """All of this broker's data as a JSON download (the only place phones are in full)."""
    broker_id = _broker_id(request)
    body = json.dumps(privacy.export(broker_id), ensure_ascii=False, indent=2)
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="cheeti-{broker_id}.json"',
        "Cache-Control": "no-store"})


@router.post("/api/me/delete")
def delete_me(body: DeleteIn, request: Request) -> JSONResponse:
    """{confirm: "DELETE", pin} -> delete everything (demo brokers: reset to samples)."""
    broker_id = _broker_id(request)
    try:
        gone = privacy.delete_everything(broker_id, body.confirm, body.pin)
    except privacy.PrivacyError as exc:
        return error(exc.message, exc.status)
    response = JSONResponse({"ok": True, "account_deleted": gone})
    if gone:
        auth.end_session(request.cookies.get(auth.COOKIE))
        response.delete_cookie(auth.COOKIE, path="/")
    return response
