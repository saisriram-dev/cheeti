"""Real payments (F09D): Razorpay Checkout confirm, the webhook, Route status, payout accounts.

The browser's Checkout result and Razorpay's webhook end in the SAME completion code as the
sandbox (plan activation + invoice, or settlement -> held). Signatures are checked first,
always with a constant-time compare. Only ids, amount, status and method type are stored.
"""

from __future__ import annotations

import hashlib
import json
import re

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth, billing, payments, store, trust

router = APIRouter()
BODY_DOCS = {"requestBody": {"content": {"application/json": {"schema": {"type": "object"}}}}}
ACCOUNT_RE = re.compile(r"^acc_[A-Za-z0-9]{6,14}$")  # Razorpay linked account id, max 18 chars
HANDLED = ("payment.captured", "order.paid")


def error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # empty or not JSON
        return {}
    return body if isinstance(body, dict) else {}


def complete(order_id: str, payment_id: str, amount_paise: int | None = None) -> dict | None:
    """A verified payment for one of our orders: plan checkout or SafeSplit settlement."""
    done = billing.paid_by_order(order_id, payment_id, amount_paise)
    if done is None:
        done = trust.paid_by_order(order_id, payment_id, amount_paise)
    return done


def _purpose(order_id: str) -> tuple[str | None, str | None]:
    with store.connect(write=False) as conn:
        row = conn.execute("SELECT id FROM checkouts WHERE provider = ? AND provider_ref = ?",
                           (payments.RAZORPAY, order_id)).fetchone()
    if row:
        return "plan", row[0]
    sid = trust.owner_of_order(order_id)
    return ("safesplit", sid) if sid else (None, None)


@router.get("/api/payments/mode")
def mode() -> JSONResponse:
    """Which provider is on and the badge to show ("Razorpay TEST mode" or "SANDBOX")."""
    return JSONResponse(payments.mode())


@router.post("/api/payments/razorpay/confirm", openapi_extra=BODY_DOCS)
async def confirm(request: Request) -> JSONResponse:
    """{razorpay_order_id, razorpay_payment_id, razorpay_signature} from Checkout's handler.
    Works without a session too (the public pay link): the signature is the proof."""
    if payments.provider() != payments.RAZORPAY:
        return error("RAZORPAY_KEY_ID not set")
    body = await _body(request)
    order_id = str(body.get("razorpay_order_id") or "").strip()
    payment_id = str(body.get("razorpay_payment_id") or "").strip()
    signature = str(body.get("razorpay_signature") or "").strip()
    purpose, ref = _purpose(order_id)
    if purpose is None:  # only OUR stored order ids are ever checked
        return error("Payment not found", 404)
    if not payments.verify(payments.RAZORPAY, order_id, payment_id, signature):
        return error("Payment not verified. Nothing was marked paid.")
    done = complete(order_id, payment_id)
    with store.connect() as conn:
        payments.record(conn, f"checkout_{payment_id}", provider_name=payments.RAZORPAY, source="checkout",
                        event="checkout.success", order_id=order_id, payment_id=payment_id,
                        status="paid", purpose=purpose, ref=ref)
    return JSONResponse({"ok": True, **(done or {}), "purpose": purpose})


@router.post("/api/payments/razorpay/webhook")
async def webhook(request: Request) -> JSONResponse:
    """Razorpay's server-to-server events: X-Razorpay-Signature over the RAW body.
    payment.captured / order.paid complete the payment once; anything else -> 200, ignored."""
    raw = await request.body()
    if payments.provider() != payments.RAZORPAY:
        return error("RAZORPAY_KEY_ID not set")
    from app import config
    if not config.razorpay_webhook_secret():
        return error("RAZORPAY_WEBHOOK_SECRET not set")
    if not payments.verify_webhook(raw, request.headers.get("x-razorpay-signature", "")):
        return error("Bad signature")
    try:
        data = json.loads(raw)
    except ValueError:
        return error("Not JSON")
    event = str(data.get("event") or "")
    event_id = request.headers.get("x-razorpay-event-id") or "sha_" + hashlib.sha256(raw).hexdigest()[:40]
    with store.connect(write=False) as conn:
        seen = conn.execute("SELECT 1 FROM payment_events WHERE event_id = ?", (event_id,)).fetchone()
    if seen:
        return JSONResponse({"ok": True, "duplicate": True})
    if event not in HANDLED:
        return JSONResponse({"ok": True, "ignored": event or "no event"})
    entity = (((data.get("payload") or {}).get("payment") or {}).get("entity")) or {}
    order_id = str(entity.get("order_id") or ((data.get("payload") or {}).get("order") or {}).get("entity", {}).get("id") or "")
    payment_id = str(entity.get("id") or "")
    amount = entity.get("amount") if isinstance(entity.get("amount"), int) else None
    purpose, ref = _purpose(order_id)
    done = complete(order_id, payment_id, amount) if purpose and payment_id else None
    with store.connect() as conn:
        payments.record(conn, event_id, provider_name=payments.RAZORPAY, source="webhook", event=event,
                        order_id=order_id or None, payment_id=payment_id or None, amount_paise=amount,
                        status=str(entity.get("status") or "") or None, method=str(entity.get("method") or "") or None,
                        purpose=purpose, ref=ref)
    return JSONResponse({"ok": True, "purpose": purpose, **({"done": done} if done else {"ignored": "unknown order"})})


@router.get("/api/payments/route-status")
def route_status(request: Request) -> JSONResponse:
    """Is Razorpay Route on (tried once, on a real test payment)? + my saved payout account."""
    broker = auth.current_broker(request)
    with store.connect(write=False) as conn:
        sample = conn.execute("SELECT payment_id FROM payment_events WHERE provider = ? AND payment_id IS NOT NULL "
                              "ORDER BY at DESC LIMIT 1", (payments.RAZORPAY,)).fetchone()
        mine = conn.execute("SELECT payout_account FROM brokers WHERE id = ?", (broker["id"],)).fetchone()
        counts = payments.counts(conn)
    status = payments.route_status(sample[0] if sample else None)
    return JSONResponse({**status, "payout_account": mine[0] if mine else None, "mode": payments.mode(),
                         "payments": counts})


@router.post("/api/payments/payout-account", openapi_extra=BODY_DOCS)
async def payout_account(request: Request) -> JSONResponse:
    """{account_id: "acc_..."} (Razorpay Route linked account, test mode) or "" to remove it."""
    broker = auth.current_broker(request)
    body = await _body(request)
    account = str(body.get("account_id") or "").strip()
    if account and not ACCOUNT_RE.match(account):
        return error("A Razorpay linked account id looks like acc_XXXXXXXXXXXXXX")
    with store.connect() as conn:
        conn.execute("UPDATE brokers SET payout_account = ? WHERE id = ?", (account or None, broker["id"]))
    return JSONResponse({"payout_account": account or None})
