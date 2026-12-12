"""Plans + billing + team routes (F09B). Payments only through app/payments.py."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app import auth, billing, entitlements, payments, plans, teams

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


def _run(fn, *args, status: int = 200) -> JSONResponse:
    """Call fn and turn our errors into friendly JSON (402 for plan limits)."""
    try:
        return JSONResponse(fn(*args), status_code=status)
    except entitlements.PlanLimit as exc:
        return JSONResponse(exc.payload(), status_code=402)
    except (billing.BillingError, teams.TeamError) as exc:
        return error(exc.message, exc.status)


@router.get("/api/plans")
def price_table() -> JSONResponse:
    """The public price table: Free / Pro / Team, GST, the founding coupon, the provider."""
    return JSONResponse({"plans": plans.public_table(), "gst_pct": plans.GST_PCT,
                         "trial_days": plans.TRIAL_DAYS, "currency": "INR",
                         "coupons": [{"code": code, "plan": c["plan"], "period": c["period"],
                                      "price": c["price"], "label": c["label"]}
                                     for code, c in plans.COUPONS.items()],
                         "provider": payments.provider(), "sandbox_note": payments.SANDBOX_NOTE,
                         "fee_note": "Network fee only on closed network deals"})


@router.get("/api/billing/me")
def billing_me(request: Request) -> JSONResponse:
    """My plan, this month's usage (used/limit per kind) and my invoices."""
    return JSONResponse(billing.me(auth.current_broker(request)))


@router.post("/api/billing/checkout", openapi_extra=BODY_DOCS)
async def checkout(request: Request) -> JSONResponse:
    """{plan, period, coupon?} -> checkout: amount, 18% GST, total (paise) and pay_url."""
    body = await _body(request)
    return _run(billing.create_checkout, auth.current_broker(request)["id"],
                str(body.get("plan") or ""), str(body.get("period") or "month"),
                str(body.get("coupon") or "") or None, status=201)


@router.get("/api/billing/checkout/{checkout_id}")
def get_checkout(checkout_id: str, request: Request) -> JSONResponse:
    """One of my checkouts (for the pay page)."""
    return _run(billing.get_checkout, auth.current_broker(request)["id"], checkout_id)


@router.post("/api/billing/checkout/{checkout_id}/confirm", openapi_extra=BODY_DOCS)
async def confirm(checkout_id: str, request: Request) -> JSONResponse:
    """Sandbox: mark paid, activate the plan, write the invoice. Razorpay: verified payments only."""
    body = await _body(request)
    return _run(billing.confirm, auth.current_broker(request)["id"], checkout_id,
                str(body.get("payment_id") or ""), str(body.get("signature") or ""))


@router.post("/api/billing/cancel")
def cancel(request: Request) -> JSONResponse:
    """Stop renewing: the plan stays active until plan_until, then free."""
    return JSONResponse(entitlements.cancel(auth.current_broker(request)["id"]))


@router.get("/api/billing/invoices/{invoice_id}", response_model=None)
def invoice(invoice_id: str, request: Request) -> Response:
    """A printable HTML invoice (only my own)."""
    try:
        return HTMLResponse(billing.invoice_html(auth.current_broker(request)["id"], invoice_id))
    except billing.BillingError as exc:
        return error(exc.message, exc.status)


# ---------------------------------------------------------------- team


@router.get("/api/team")
def team(request: Request) -> JSONResponse:
    """My team: members + dashboard ({"team": null} when I'm in none)."""
    return _run(teams.view, auth.current_broker(request)["id"])


@router.post("/api/team", openapi_extra=BODY_DOCS)
async def create_team(request: Request) -> JSONResponse:
    """{name}: make a team (Team plan only)."""
    body = await _body(request)
    return _run(teams.create, auth.current_broker(request), str(body.get("name") or ""),
                status=201)


@router.post("/api/team/invite", openapi_extra=BODY_DOCS)
async def invite(request: Request) -> JSONResponse:
    """{phone}: invite a broker (owner only, up to 5 brokers; only a hash is stored)."""
    body = await _body(request)
    return _run(teams.invite, auth.current_broker(request)["id"], str(body.get("phone") or ""),
                status=201)


@router.post("/api/team/join/{invite_id}")
def join(invite_id: str, request: Request) -> JSONResponse:
    """The invited broker (logged in with that phone) joins the team."""
    return _run(teams.join, auth.current_broker(request), invite_id)


@router.delete("/api/team/members/{member_id}")
def remove_member(member_id: str, request: Request) -> JSONResponse:
    """The owner removes a member."""
    return _run(teams.remove, auth.current_broker(request)["id"], member_id)


@router.get("/api/team/listings")
def team_listings(request: Request) -> JSONResponse:
    """Every member's active listings, in full (owner names + phones masked)."""
    return _run(teams.listings, auth.current_broker(request)["id"])
