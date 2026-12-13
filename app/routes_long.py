"""Long recording routes: up to 5 minutes, several flats + clients in one voice note.

POST /api/long/start   form file=<audio> -> 202 {id, chunks, seconds}  (needs SARVAM_API_KEY)
GET  /api/long/{id}    -> {stage: listening|reading|matching|done|error, done, chunks, result}
POST /api/long/sample  -> the demo long recording, split the same way (no key needed)
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import audio, auth, config, entitlements, longnote

router = APIRouter()
NEEDS_KEY = "Long recordings need the Sarvam key — try the sample"
FORM_DOCS = {"requestBody": {"content": {"multipart/form-data": {"schema": {
    "type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}}}}}


def error(message: str, status: int = 400, **extra) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message, **extra}, status_code=status)


async def _upload(request: Request):
    """The uploaded file (form field 'file' or 'files'), or None."""
    try:
        form = await request.form()
    except Exception:  # not multipart
        return None
    items = [x for x in form.getlist("file") + form.getlist("files") if hasattr(x, "read")]
    return items[0] if items else None


async def _read(upload) -> bytes:
    """Upload bytes; the spooled temp file is closed (deleted) at once."""
    try:
        if (upload.size or 0) > audio.MAX_BYTES:
            raise audio.AudioError("That file is over 25 MB. Long recordings can be up to "
                                   "5 minutes — send a shorter voice note.")
        return await upload.read()
    finally:
        await upload.close()


@router.post("/api/long/start", openapi_extra=FORM_DOCS)
async def long_start(request: Request) -> JSONResponse:
    """Convert + check the recording now (so a 6-minute file is refused at once), then hear it
    in the background. Poll GET /api/long/{id} for progress."""
    if not config.sarvam_key():
        return error("key not set", say=NEEDS_KEY)
    upload = await _upload(request)
    if upload is None:
        return error("Please attach a recording (form field 'file')")
    broker = auth.current_broker(request)
    try:
        entitlements.guard(broker, "voice_note")
    except entitlements.PlanLimit as exc:
        await upload.close()
        return JSONResponse(exc.payload(), status_code=402)
    try:
        data = await _read(upload)
        wav = await asyncio.to_thread(audio.to_wav, data, upload.filename or "audio")
        del data
        seconds = audio.duration_seconds(wav)
        if seconds > audio.MAX_SECONDS:
            minutes = int(seconds // 60)
            return error(f"That recording is {minutes} min {int(seconds % 60)} s long. Long "
                         "recordings can be up to 5 minutes — please send a shorter one.")
        if seconds < 0.3:
            raise audio.AudioError("That recording was too short. Try again.")
        chunks = audio.split_wav(wav)
        del wav
    except audio.AudioError as exc:
        return error(str(exc))
    job = longnote.start_job(chunks, broker, seconds)
    return JSONResponse({"id": job["id"], "chunks": job["chunks"], "seconds": job["seconds"],
                         "stage": job["stage"]}, status_code=202)


@router.get("/api/long/{job_id}")
def long_status(job_id: str, request: Request) -> JSONResponse:
    """Where a long recording is: listening (chunk k of n) -> reading -> matching -> done."""
    job = longnote.view(job_id, auth.current_broker(request)["id"])
    return JSONResponse(job) if job else error("Not found", 404)


@router.post("/api/long/sample")
def long_sample(request: Request) -> JSONResponse:
    """The saved Telugu-English long recording (3 flats + 1 client), no key needed."""
    return JSONResponse(longnote.run_sample(auth.current_broker(request)))
