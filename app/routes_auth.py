"""Account routes (F03): signup, login, demo login, logout, PIN check, profile, demo reset."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import auth, privacy, ratelimit, store

router = APIRouter()


class SignupIn(BaseModel):
    name: str = ""
    phone: str = ""
    pin: str = ""
    city: str = ""
    language: str = "te-en"


class LoginIn(BaseModel):
    phone: str = ""
    pin: str = ""


class DemoIn(BaseModel):
    broker_id: str = ""


class PinIn(BaseModel):
    pin: str = ""


class ProfileIn(BaseModel):
    name: str | None = None
    city: str | None = None
    language: str | None = None


def error(message: str, status: int = 400) -> JSONResponse:
    """Small JSON error the UI can show as-is."""
    return JSONResponse({"error": message}, status_code=status)


def too_many() -> JSONResponse:
    """429 with Retry-After (login / PIN rate limit)."""
    return JSONResponse({"error": ratelimit.MESSAGE}, status_code=429,
                        headers={"Retry-After": str(int(ratelimit.WINDOW))})


def _is_https(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or forwarded == "https"


def _with_session(request: Request, body: dict, token: str, status: int = 200) -> JSONResponse:
    """JSON response that sets the HttpOnly session cookie (30 days)."""
    response = JSONResponse(body, status_code=status)
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_SECONDS, path="/",
                        httponly=True, samesite="lax", secure=_is_https(request))
    return response


def me_body(broker: dict) -> dict:
    """GET /api/me shape: the broker plus how many listings and clients they have."""
    counts = {"listings": store.count_rows("listings", broker["id"]),
              "clients": store.count_rows("clients", broker["id"])}
    return {**broker, "counts": counts}


@router.post("/api/auth/signup")
def signup(body: SignupIn, request: Request) -> JSONResponse:
    """{name, phone, pin, city, language} -> new broker + session cookie."""
    try:
        broker, token = auth.signup(body.name, body.phone, body.pin, body.city, body.language)
    except auth.AuthError as exc:
        return error(exc.message, exc.status)
    return _with_session(request, me_body(broker), token, 201)


@router.post("/api/auth/login")
def login(body: LoginIn, request: Request) -> JSONResponse:
    """{phone, pin} -> session cookie, or 401 wrong PIN / 423 locked / 429 too many tries."""
    if not ratelimit.allow(ratelimit.login_keys(request, body.phone)):
        return too_many()
    try:
        broker, token = auth.login(body.phone, body.pin)
    except auth.AuthError as exc:
        return error(exc.message, exc.status)
    privacy.log_event(broker["id"], "login")
    return _with_session(request, me_body(broker), token)


@router.post("/api/auth/demo")
def demo_login(body: DemoIn, request: Request) -> JSONResponse:
    """{broker_id: "B01" | "B02"} -> session for that demo broker."""
    try:
        broker, token = auth.demo_login(body.broker_id.strip().upper())
    except auth.AuthError as exc:
        return error(exc.message, exc.status)
    privacy.log_event(broker["id"], "login")
    return _with_session(request, me_body(broker), token)


@router.post("/api/auth/logout")
def logout(request: Request) -> JSONResponse:
    """Forget this session and clear the cookie."""
    broker = auth.session_broker(request.cookies.get(auth.COOKIE))
    if broker:
        privacy.log_event(broker["id"], "logout")
    auth.end_session(request.cookies.get(auth.COOKIE))
    response = JSONResponse({"ok": True})
    response.delete_cookie(auth.COOKIE, path="/")
    return response


@router.post("/api/auth/logout-all")
def logout_all(request: Request) -> JSONResponse:
    """Log out all devices: delete every session of this broker (this one too)."""
    broker = auth.current_broker(request)
    if broker["via_default"]:
        return error("Please log in first", 401)
    ended = auth.end_all_sessions(broker["id"])
    privacy.log_event(broker["id"], "logout")
    response = JSONResponse({"ok": True, "sessions_ended": ended})
    response.delete_cookie(auth.COOKIE, path="/")
    return response


@router.post("/api/auth/verify-pin")
def verify_pin(body: PinIn, request: Request) -> JSONResponse:
    """{pin} -> {ok: true}, or 401 / 423 (same lockout as login) / 429 too many tries."""
    broker = auth.current_broker(request)
    if not ratelimit.allow(ratelimit.pin_keys(request, broker["id"])):
        return too_many()
    try:
        auth.verify_pin(broker["id"], body.pin)
    except auth.AuthError as exc:
        return error(exc.message, exc.status)
    return JSONResponse({"ok": True})


@router.get("/api/me")
def me(request: Request) -> JSONResponse:
    """The current broker (demo broker B01 with via_default when not logged in)."""
    return JSONResponse(me_body(auth.current_broker(request)))


@router.patch("/api/me")
def update_me(body: ProfileIn, request: Request) -> JSONResponse:
    """Change name, city or language of the logged-in broker."""
    broker = auth.current_broker(request)
    if broker["via_default"]:
        return error("Please log in first", 401)
    try:
        updated = auth.update_profile(broker["id"], body.name, body.city, body.language)
    except auth.AuthError as exc:
        return error(exc.message, exc.status)
    return JSONResponse(me_body(updated))


@router.get("/api/demo/brokers")
def demo_brokers() -> list[dict]:
    """The demo brokers for one-tap login: id, name, city, demo_pin."""
    return auth.demo_brokers()


@router.post("/api/demo/reset")
def demo_reset(request: Request) -> JSONResponse:
    """Demo brokers only: delete their rows everywhere and reload their seed data."""
    broker = auth.current_broker(request)
    try:
        auth.reset_demo(broker["id"])
    except auth.AuthError as exc:
        return error(exc.message, exc.status)
    return JSONResponse({"ok": True, **me_body(broker)})
