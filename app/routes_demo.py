"""Demo + proof routes (F10): Judge mode, Stage the SafeSplit scene, Stats."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth, demo, metrics, privacy
from app.routes_auth import _with_session, error, me_body

router = APIRouter()


@router.post("/api/demo/judge")
def judge_mode(request: Request) -> JSONResponse:
    """Demo brokers only: reset both demo brokers, log in as Ravi (B01), ready for the tour."""
    try:
        demo.require_demo(auth.current_broker(request))
        broker, token = demo.judge()
    except demo.DemoError as exc:
        return error(exc.message, exc.status)
    except auth.AuthError as exc:
        return error(exc.message, exc.status)
    auth.end_session(request.cookies.get(auth.COOKIE))  # the old session is not needed now
    privacy.log_event(broker["id"], "login")
    return _with_session(request, {**me_body(broker), "tour": "judge"}, token)


@router.post("/api/demo/safesplit-scene")
def safesplit_scene(request: Request) -> JSONResponse:
    """Demo brokers only: a signed 50/50 co-deal Ravi <-> Sri Homes for Priya + Kondapur 2BHK."""
    try:
        demo.require_demo(auth.current_broker(request))
        return JSONResponse(demo.stage_safesplit(), status_code=201)
    except demo.DemoError as exc:
        return error(exc.message, exc.status)
    except auth.AuthError as exc:
        return error(exc.message, exc.status)


@router.get("/api/stats")
def stats() -> JSONResponse:
    """Proof numbers from real rows on this server: runs, timings, accuracy, plans, SafeSplit."""
    return JSONResponse(metrics.summary())
