"""Talk mode routes (F06): POST /api/talk/start, POST /api/talk/turn; voice lab (F06b):
GET /api/voice, PUT /api/voice."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import auth, config, entitlements, talk, tts

router = APIRouter()
MAX_TEXT = 5_000  # characters in one turn


class StartIn(BaseModel):
    kind: str = "listing"
    language: str | None = None       # None / "auto" = the broker's language


class TurnIn(BaseModel):
    session_id: str = ""
    text: str = ""
    text_en: str = ""
    text_original: str = ""
    language: str | None = None       # a hand-picked language: always wins
    language_code: str | None = None  # what Sarvam heard: te-IN / hi-IN / en-IN
    source: str | None = None         # "speech" / "voice" = spoken (a voice note); typed: none


class VoiceIn(BaseModel):
    speaker: str | None = None
    pace: float | None = None
    temperature: float | None = None
    preprocess: bool | None = None


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


@router.post("/api/talk/start")
def talk_start(body: StartIn, request: Request) -> JSONResponse:
    """Open a talk session for this broker; Cheeti's first line comes back in `say`.

    A talk ends in a NEW listing, so a free broker at the active-listing limit gets 402 here.
    """
    broker = auth.current_broker(request)
    try:
        if body.kind == "listing":
            entitlements.guard(broker, "active_listing")
        return JSONResponse(talk.start(broker["id"], body.kind, body.language))
    except entitlements.PlanLimit as exc:
        return JSONResponse(exc.payload(), status_code=402)
    except talk.TalkError as exc:
        return error(exc.message, exc.status)


@router.post("/api/talk/turn")
def talk_turn(body: TurnIn, request: Request) -> JSONResponse:
    """One thing the broker said (typed/browser text, or both Sarvam texts) -> the next step."""
    text_en = body.text_en or body.text
    text_original = body.text_original or body.text or text_en
    if max(len(text_en), len(text_original)) > MAX_TEXT:  # F15: refused, never parsed
        return error("That is too long. Please say it in shorter parts.")
    broker = auth.current_broker(request)
    spoken = bool(body.language_code) or entitlements.is_voice(body.source)  # Sarvam or browser
    try:
        if spoken:
            entitlements.guard(broker, "voice_note")
        out = talk.turn(body.session_id, broker["id"], text_en, text_original, body.language,
                        body.language_code)
    except entitlements.PlanLimit as exc:
        return JSONResponse(exc.payload(), status_code=402)
    except talk.TalkError as exc:
        return error(exc.message, exc.status)
    if spoken:
        entitlements.record(broker["id"], "voice_note")
    return JSONResponse(out)


def _voice_view(broker_id: str) -> dict:
    """Voice-lab data: the voice in use, the env default, the choices and their ranges."""
    voice = tts.broker_voice(broker_id)
    return {
        "voice": tts.voice_dict(voice),
        "default": tts.voice_dict(tts.default_voice()),
        "saved": tts.saved_settings(broker_id) is not None,
        "speakers": list(tts.speakers(voice.model)),
        "pace_range": list(config.TTS_PACE_RANGE),
        "temperature_range": list(config.TTS_TEMPERATURE_RANGE),
        "live": not config.demo_mode(),
    }


@router.get("/api/voice")
def voice_settings(request: Request) -> JSONResponse:
    """This broker's Cheeti voice (works without a key: the lab still shows the choices)."""
    return JSONResponse(_voice_view(auth.current_broker(request)["id"]))


@router.put("/api/voice")
def save_voice(body: VoiceIn, request: Request) -> JSONResponse:
    """'Use this voice': save speaker / pace / temperature / preprocess for this broker."""
    broker_id = auth.current_broker(request)["id"]
    try:
        tts.save_settings(broker_id, body.speaker, body.pace, body.temperature, body.preprocess)
    except ValueError as exc:
        return error(str(exc))
    return JSONResponse(_voice_view(broker_id))
