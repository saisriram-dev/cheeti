"""Group inbox routes (M8): import a WhatsApp broker-group export."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth, entitlements, inbox

router = APIRouter()
log = logging.getLogger("cheeti")
SAMPLE_CHAT = Path(__file__).resolve().parent / "fixtures" / "group_chat_sample.txt"
IMPORT_DOCS = {"requestBody": {"content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["file"],
    "properties": {"file": {"type": "string", "format": "binary"}}}}}}}
FAILED = "Could not read that chat. Try the sample group chat."


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


async def _run(export: inbox.Export, request: Request) -> JSONResponse:
    """Run an import for the current broker; friendly errors only (details in the log)."""
    try:
        broker = auth.current_broker(request)
        entitlements.guard(broker, "active_listing")  # imports add listings (text: no voice note)
        return JSONResponse(await inbox.run_import(export, broker["id"]))
    except entitlements.PlanLimit as exc:
        return JSONResponse(exc.payload(), status_code=402)
    except inbox.InboxError as exc:
        return error(str(exc))
    except Exception:  # never show a stack trace
        log.exception("Group import failed")
        return error(FAILED, 500)


async def _upload(request: Request):
    """The uploaded file from form field 'file' (or 'files'), or None."""
    try:
        form = await request.form()
    except Exception:  # not multipart, or broken body
        log.info("Could not read the import form", exc_info=True)
        return None
    items = form.getlist("file") + form.getlist("files")
    return next((item for item in items if hasattr(item, "read")), None)


@router.post("/api/import/whatsapp", openapi_extra=IMPORT_DOCS)
async def import_whatsapp(request: Request) -> JSONResponse:
    """WhatsApp export (.txt, or .zip with media; max 20 MB) -> INBOX RESULT."""
    upload = await _upload(request)
    if upload is None:
        return error("Please attach a WhatsApp chat export (.txt or .zip)")
    data = await upload.read(inbox.MAX_UPLOAD_BYTES + 1)
    if len(data) > inbox.MAX_UPLOAD_BYTES:
        return error("That file is too big (max 20 MB)", 413)
    try:
        export = inbox.read_upload(data, upload.filename or "")
    except inbox.InboxError as exc:
        return error(str(exc))
    return await _run(export, request)


@router.post("/api/samples/group/run")
async def run_group_sample(request: Request) -> JSONResponse:
    """The sample broker-group chat (no keys needed)."""
    return await _run(inbox.Export(SAMPLE_CHAT.read_text(encoding="utf-8")), request)


def _go_first() -> None:
    """Put these routes ahead of main.py's POST /api/samples/{sample_id}/run.

    main.py includes route modules after its own routes, so without this the
    sample route would catch /api/samples/group/run as sample "group" (404).
    main.py imports this module while it is loading, so its `app` already exists;
    the normal include that follows adds harmless second copies at the end.
    """
    main = sys.modules.get("app.main")
    app = getattr(main, "app", None)
    if app is not None:
        app.router.routes[0:0] = list(router.routes)


_go_first()
