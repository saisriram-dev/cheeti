"""Cheeti SafeSplit routes (F09C): agreements, settlements, disputes, trust, the pay link."""

from __future__ import annotations

import html

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app import auth, trust

router = APIRouter()
BODY_DOCS = {"requestBody": {"content": {"application/json": {"schema": {"type": "object"}}}}}


async def _body(request: Request) -> dict:
    """The JSON object body ({} when empty or not an object)."""
    try:
        body = await request.json()
    except Exception:  # empty or not JSON
        return {}
    return body if isinstance(body, dict) else {}


def _me(request: Request) -> dict:
    return auth.current_broker(request)


def _run(fn, *args, status: int = 200) -> JSONResponse:
    try:
        return JSONResponse(fn(*args), status_code=status)
    except trust.TrustError as exc:
        return JSONResponse({"error": exc.message, **exc.extra}, status_code=exc.status)


# ---------------------------------------------------------------- me + notifications


@router.get("/api/trust/me")
def me(request: Request) -> JSONResponse:
    """Trust score + band, settled count, overdue list, settlements, notifications."""
    return _run(trust.me, _me(request)["id"])


@router.get("/api/trust/filter")
def trust_filter(request: Request) -> JSONResponse:
    """F18: my 'only show intros from brokers with trust >= X' setting (None = off)."""
    return _run(trust.get_filter, _me(request)["id"])


@router.put("/api/trust/filter", openapi_extra=BODY_DOCS)
async def set_trust_filter(request: Request) -> JSONResponse:
    """{min_trust: null | 55 | 70 | 85} (logged-in brokers only)."""
    broker = _me(request)
    if broker["via_default"]:
        return JSONResponse({"error": "Please log in first"}, status_code=401)
    body = await _body(request)
    return _run(trust.set_filter, broker["id"], body.get("min_trust"))


@router.post("/api/trust/notifications/read")
def read_all(request: Request) -> JSONResponse:
    """Mark every notification read (the bell was opened)."""
    return _run(lambda b: {"marked": trust.mark_read(b)}, _me(request)["id"])


# ---------------------------------------------------------------- agreements + co-deals


@router.get("/api/trust/codeals/{intro_id}")
def codeal(intro_id: str, request: Request) -> JSONResponse:
    """One co-deal: 5-step timeline, my next button, my net (only the two brokers)."""
    broker = _me(request)
    return _run(trust.codeal, broker["id"], intro_id, broker.get("language"))


@router.get("/api/trust/agreements/{agreement_id}")
def agreement(agreement_id: str, request: Request) -> JSONResponse:
    broker = _me(request)
    return _run(trust.get_agreement, broker["id"], agreement_id, broker.get("language"))


@router.post("/api/trust/agreements/{agreement_id}/sign", openapi_extra=BODY_DOCS)
async def sign(agreement_id: str, request: Request) -> JSONResponse:
    """{pin}: sign with my PIN (wrong PIN 403, locked 423). Both signed -> 90-day Deal Lock."""
    body = await _body(request)
    return _run(trust.sign, _me(request)["id"], agreement_id, body.get("pin"))


@router.get("/trust/agreement/{agreement_id}", response_class=HTMLResponse)
def agreement_page(agreement_id: str, request: Request) -> HTMLResponse:
    """Printable agreement with the hash and both signature times (others get 404)."""
    try:
        return HTMLResponse(trust.agreement_html(_me(request)["id"], agreement_id))
    except trust.TrustError as exc:
        return HTMLResponse(f"<!DOCTYPE html><title>Not found</title><p>{html.escape(exc.message)}</p>",
                            status_code=exc.status)


@router.post("/api/trust/intros/{intro_id}/challenge", openapi_extra=BODY_DOCS)
async def challenge(intro_id: str, request: Request) -> JSONResponse:
    """{note}: 'my client DID take it' within 7 days -> a disputed settlement + evidence."""
    body = await _body(request)
    return _run(trust.challenge, _me(request)["id"], intro_id, str(body.get("note") or ""),
                status=201)


# ---------------------------------------------------------------- settlements


@router.get("/api/trust/settlements/{settlement_id}")
def settlement(settlement_id: str, request: Request) -> JSONResponse:
    return _run(trust.get_settlement, _me(request)["id"], settlement_id)


@router.post("/api/trust/settlements/{settlement_id}/amount", openapi_extra=BODY_DOCS)
async def amount(settlement_id: str, request: Request) -> JSONResponse:
    """{amount_rupees}: the commission I really collected (collector only, while due)."""
    body = await _body(request)
    return _run(trust.set_amount, _me(request)["id"], settlement_id, body.get("amount_rupees"))


@router.post("/api/trust/settlements/{settlement_id}/checkout")
def checkout(settlement_id: str, request: Request) -> JSONResponse:
    """Pay the whole commission into SafeSplit -> pay_url (+ a share link for the payer)."""
    return _run(trust.checkout, _me(request)["id"], settlement_id)


@router.post("/api/trust/settlements/{settlement_id}/paid")
def paid(settlement_id: str, request: Request) -> JSONResponse:
    """Sandbox confirm -> held for 72 h (Razorpay confirms through its webhook in F09D)."""
    return _run(trust.paid, _me(request)["id"], settlement_id)


@router.post("/api/trust/settlements/{settlement_id}/release", openapi_extra=BODY_DOCS)
async def release(settlement_id: str, request: Request) -> JSONResponse:
    """{pin}: confirm the release; both confirmed -> released at once."""
    body = await _body(request)
    return _run(trust.release, _me(request)["id"], settlement_id, body.get("pin"))


@router.post("/api/trust/settlements/{settlement_id}/cancel", openapi_extra=BODY_DOCS)
async def cancel(settlement_id: str, request: Request) -> JSONResponse:
    """{pin}: the flat was reopened while money is held; both PINs -> refund."""
    body = await _body(request)
    return _run(trust.cancel_held, _me(request)["id"], settlement_id, body.get("pin"))


@router.post("/api/trust/settlements/{settlement_id}/direct", openapi_extra=BODY_DOCS)
async def direct(settlement_id: str, request: Request) -> JSONResponse:
    """{amount_rupees}: I paid my partner outside Cheeti (cash/UPI)."""
    body = await _body(request)
    return _run(trust.direct, _me(request)["id"], settlement_id, body.get("amount_rupees"))


@router.post("/api/trust/settlements/{settlement_id}/direct/confirm", openapi_extra=BODY_DOCS)
async def direct_confirm(settlement_id: str, request: Request) -> JSONResponse:
    """{pin}: the partner confirms he got it -> settled_direct."""
    body = await _body(request)
    return _run(trust.direct_confirm, _me(request)["id"], settlement_id, body.get("pin"))


@router.post("/api/trust/settlements/{settlement_id}/direct/deny", openapi_extra=BODY_DOCS)
async def direct_deny(settlement_id: str, request: Request) -> JSONResponse:
    """{note?}: 'I did not get it' -> a dispute (not_paid)."""
    body = await _body(request)
    return _run(trust.direct_deny, _me(request)["id"], settlement_id, str(body.get("note") or ""))


@router.post("/api/trust/settlements/{settlement_id}/dispute", openapi_extra=BODY_DOCS)
async def dispute(settlement_id: str, request: Request) -> JSONResponse:
    """{reason, note}: freeze the money before release."""
    body = await _body(request)
    return _run(trust.open_dispute, _me(request)["id"], settlement_id,
                str(body.get("reason") or ""), str(body.get("note") or ""))


@router.get("/api/trust/settlements/{settlement_id}/evidence")
def evidence(settlement_id: str, request: Request) -> JSONResponse:
    """Signed agreement + hash, offers, the close event, payments, ledger + chain check."""
    return _run(trust.evidence, _me(request)["id"], settlement_id)


@router.post("/api/trust/disputes/{dispute_id}/propose", openapi_extra=BODY_DOCS)
async def propose(dispute_id: str, request: Request) -> JSONResponse:
    """{split_client_pct?, amount_rupees?}: a fix on the table."""
    body = await _body(request)
    return _run(trust.propose, _me(request)["id"], dispute_id, body.get("split_client_pct"),
                body.get("amount_rupees"))


@router.post("/api/trust/disputes/{dispute_id}/agree", openapi_extra=BODY_DOCS)
async def agree(dispute_id: str, request: Request) -> JSONResponse:
    """{pin}: agree to the other side's proposal -> resolved (paid money is released)."""
    body = await _body(request)
    return _run(trust.agree, _me(request)["id"], dispute_id, body.get("pin"))


# ---------------------------------------------------------------- the public pay link


def _pay_page(token: str, info: dict | None, message: str = "") -> str:
    e = html.escape
    if info is None:
        body = f"<p>{e(message or 'This payment link does not exist.')}</p>"
    elif info["paid"]:
        body = f"<p class='line'>{e(info['line'])}</p><p class='ok'>Paid. Thank you.</p>"
    elif not info["payable"]:
        body = f"<p class='line'>{e(info['line'])}</p><p>This payment link is closed.</p>"
    elif info.get("provider") == "razorpay":
        body = (f"<p class='note'>{e(info['badge'])}</p><p class='line'>{e(info['line'])}</p>"
                f"<button type='button' class='pay' data-pay-token='{e(token)}'>Pay with Razorpay</button>"
                "<p class='msg' role='status' aria-live='polite'></p>"
                "<p class='muted'>UPI, card or netbanking through Razorpay. The money is held by the payment "
                "company, never by Cheeti, and split between the two brokers as they signed.</p>"
                "<script src='/static/app/paylink.js' defer></script>")
    else:
        note = f"<p class='note'>{e(info['sandbox_note'])}</p>" if info["sandbox"] else ""
        body = (f"{note}<p class='line'>{e(info['line'])}</p>"
                f"<form method='post' action='/pay/{e(token)}/paid'>"
                f"<button type='submit' class='pay'>Pay (test)</button></form>"
                "<p class='muted'>The money is held by a licensed payment company, never by Cheeti, "
                "and split between the two brokers as they signed.</p>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cheeti SafeSplit</title><meta name="robots" content="noindex">
<link rel="stylesheet" href="/static/styles.css">
<style>
body {{ background: var(--bone); color: var(--ink); font-family: var(--f-sans); margin: 0; padding: 24px; }}
main {{ max-width: 480px; margin: 0 auto; background: var(--paper); border: 1px solid var(--line); border-radius: 16px; padding: 24px; }}
h1 {{ font-family: var(--f-display); font-size: 26px; margin: 0 0 12px; }}
.line {{ font-size: 18px; font-weight: 700; }}
.note {{ background: var(--turmeric-tint); color: var(--turmeric-ink); padding: 10px 12px; border-radius: 10px; font-weight: 700; }}
.ok {{ color: var(--leaf, var(--ink)); font-weight: 800; }}
.muted {{ color: var(--dust); font-size: 14px; }}
.msg {{ font-weight: 700; min-height: 1em; }}
.pay[disabled] {{ opacity: .6; }}
.pay {{ width: 100%; min-height: 48px; border-radius: 9999px; border: 0; background: var(--ink); color: var(--paper);
  font-weight: 800; font-size: 16px; cursor: pointer; margin-top: 8px; }}
.pay:focus-visible {{ outline: 3px solid var(--saffron); outline-offset: 2px; }}
</style></head>
<body><main><h1>Cheeti SafeSplit</h1>{body}</main></body></html>"""


@router.get("/pay/{token}", response_class=HTMLResponse)
def pay_page(token: str) -> HTMLResponse:
    """Works without login; shows only 'Commission for a 2BHK in Kondapur · ₹27,000'."""
    try:
        return HTMLResponse(_pay_page(token, trust.public_pay(token)))
    except trust.TrustError as exc:
        return HTMLResponse(_pay_page(token, None, exc.message), status_code=exc.status)


@router.post("/pay/{token}/paid", response_class=HTMLResponse)
def pay_page_paid(token: str) -> HTMLResponse:
    """The payer pressed Pay (sandbox): money held in SafeSplit for 72 h."""
    try:
        return HTMLResponse(_pay_page(token, trust.public_paid(token)))
    except trust.TrustError as exc:
        return HTMLResponse(_pay_page(token, None, exc.message), status_code=exc.status)


@router.post("/pay/{token}/order")
def pay_page_order(token: str) -> JSONResponse:
    """Razorpay Checkout options for the public link (the amount only; no names)."""
    try:
        return JSONResponse(trust.public_order(token))
    except trust.TrustError as exc:
        return JSONResponse({"error": exc.message}, status_code=exc.status)
