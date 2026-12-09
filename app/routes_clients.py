"""Client book routes (F03): add, change, delete and open a client (with matching listings)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth, clients, store

router = APIRouter()
NOT_FOUND = "Client not found"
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


@router.post("/api/clients", openapi_extra=BODY_DOCS)
async def create_client(request: Request) -> JSONResponse:
    """{name, phone?, deal, bhk[], localities[], budget, ...} or {from_requirement} -> client."""
    body = await _body(request)
    if body is None:
        return error("Please send the client as JSON")
    try:
        saved = clients.create(body, _broker_id(request))
    except clients.ClientError as exc:
        return error(str(exc))
    return JSONResponse(saved, status_code=201)


@router.get("/api/clients/{client_id}")
def get_client(client_id: str, request: Request) -> JSONResponse:
    """{client, matches}: the client and the broker's listings that fit."""
    found = clients.detail(client_id, _broker_id(request))
    return JSONResponse(found) if found else error(NOT_FOUND, 404)


@router.patch("/api/clients/{client_id}", openapi_extra=BODY_DOCS)
async def update_client(client_id: str, request: Request) -> JSONResponse:
    """Change only the fields sent (phone: "" removes it)."""
    body = await _body(request)
    if body is None:
        return error("Please send the changes as JSON")
    try:
        saved = clients.update(client_id, body, _broker_id(request))
    except clients.ClientError as exc:
        return error(str(exc))
    return JSONResponse(saved) if saved else error(NOT_FOUND, 404)


@router.delete("/api/clients/{client_id}")
def delete_client(client_id: str, request: Request) -> JSONResponse:
    """Delete one of the broker's clients."""
    if not store.delete_client(client_id, _broker_id(request)):
        return error(NOT_FOUND, 404)
    return JSONResponse({"ok": True, "id": client_id})
