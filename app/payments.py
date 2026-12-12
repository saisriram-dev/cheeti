"""THE only place that talks to a payment provider (F09B, F09D).

Provider "razorpay" whenever RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are set: real Razorpay
Orders API + Standard Checkout + signature checks + webhooks. With rzp_test_ keys only test
money moves ("Razorpay TEST mode"); going live is a key swap. Without keys the provider is
"sandbox": nothing leaves Cheeti, clearly labelled "SANDBOX · no real money moves".
Cheeti never holds money itself (the payment company does). Never log a key, a card, a UPI
id or a full payment payload: only order id, payment id, amount, status and method type.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

import httpx

from app import config

log = logging.getLogger("cheeti")
SANDBOX = "sandbox"
RAZORPAY = "razorpay"
SANDBOX_NOTE = "SANDBOX · no real money moves"
TEST_NOTE = "Razorpay TEST mode · test money only"
LIVE_NOTE = "Razorpay"
API_BASE = "https://api.razorpay.com/v1"   # the one place the Razorpay API address lives
CHECKOUT_JS = "https://checkout.razorpay.com/v1/checkout.js"
TIMEOUT_S = 15
RECEIPT_MAX = 40          # Razorpay: receipt max 40 characters, unique per order
NOTE_MAX = 256            # Razorpay: notes values max 256 characters
ROUTE_MIN_PAISE = 100     # Razorpay Route: a transfer must be at least 100 paise
IST = timezone(timedelta(hours=5, minutes=30))
_TRANSPORT: httpx.BaseTransport | None = None   # tests put an httpx.MockTransport here
_ROUTE: dict = {}         # the one Route check per process: {"active": bool, "why": str}


class PaymentError(Exception):
    """A payment step failed; the message is safe to show, `status` is the HTTP status."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def provider() -> str:
    """'razorpay' when both its keys are set, else 'sandbox' (CI and keyless judges)."""
    return RAZORPAY if config.razorpay_enabled() else SANDBOX


def test_mode() -> bool:
    key = config.razorpay_key_id() or ""
    return key.startswith("rzp_test_")


def badge(provider_name: str | None = None) -> str:
    """The label shown wherever money shows."""
    name = provider_name or provider()
    if name == SANDBOX:
        return SANDBOX_NOTE
    return TEST_NOTE if test_mode() else LIVE_NOTE


def mode() -> dict:
    """{provider, sandbox, test_mode, badge, key_id}: the key id is public (Checkout needs it)."""
    name = provider()
    return {"provider": name, "sandbox": name == SANDBOX, "test_mode": name == RAZORPAY and test_mode(),
            "badge": badge(name), "key_id": config.razorpay_key_id() if name == RAZORPAY else None}


# ---------------------------------------------------------------- Razorpay HTTP


def _client() -> httpx.Client:
    key_id, secret = config.razorpay_key_id(), config.razorpay_key_secret()
    if not (key_id and secret):
        raise PaymentError("RAZORPAY_KEY_ID not set", 400)
    return httpx.Client(base_url=API_BASE, auth=(key_id, secret), timeout=TIMEOUT_S,
                        transport=_TRANSPORT)


def _call(method: str, path: str, body: dict | None = None) -> dict:
    """One Razorpay API call -> the JSON answer. Errors carry only Razorpay's short description."""
    try:
        with _client() as client:
            res = client.request(method, path, json=body)
    except httpx.HTTPError:
        log.warning("Razorpay %s %s: no answer", method, path.split("/")[1] if "/" in path else path)
        raise PaymentError("Razorpay didn't answer. Please try again.", 502) from None
    try:
        data = res.json()
    except ValueError:
        data = {}
    if res.status_code >= 400:
        why = ((data.get("error") or {}).get("description") or "request refused") if isinstance(data, dict) else "request refused"
        log.warning("Razorpay %s %s: HTTP %s", method, path.split("/")[1], res.status_code)
        raise PaymentError(f"Razorpay: {str(why)[:160]}", 502 if res.status_code >= 500 else 400)
    return data if isinstance(data, dict) else {}


# ---------------------------------------------------------------- orders


def create_order(amount_paise: int, purpose: str, ref: str, notes: dict | None = None) -> dict:
    """An order for `amount_paise` -> {provider, order_ref, pay_url, ...checkout options}."""
    if not isinstance(amount_paise, int) or isinstance(amount_paise, bool) or amount_paise <= 0:
        raise PaymentError("Amount must be a whole number of paise above zero")
    if provider() == RAZORPAY:
        return _razorpay_order(amount_paise, purpose, ref, notes or {})
    order_ref = f"sbx_{ref}_{secrets.token_hex(4)}"
    log.info("Sandbox order %s for %s (%s paise)", order_ref, purpose, amount_paise)
    return {"provider": SANDBOX, "order_ref": order_ref, "pay_url": f"#/pay/{ref}"}


def receipt_for(ref: str) -> str:
    """Our id + a short suffix: Razorpay wants a unique receipt, and one settlement can be
    ordered again (amount changed, old order abandoned)."""
    return f"{ref}-{secrets.token_hex(3)}"[:RECEIPT_MAX]


def _razorpay_order(amount_paise: int, purpose: str, ref: str, notes: dict) -> dict:
    """POST /v1/orders (amount in paise, INR, receipt, notes {purpose, ref})."""
    clean = {"purpose": purpose, "ref": ref}
    for key, value in notes.items():
        if len(clean) >= 15:  # Razorpay: at most 15 notes
            break
        clean.setdefault(str(key)[:40], str(value)[:NOTE_MAX])
    order = _call("POST", "/orders", {"amount": amount_paise, "currency": "INR",
                                      "receipt": receipt_for(ref), "notes": clean})
    order_id = order.get("id")
    if not order_id:
        raise PaymentError("Razorpay didn't make the order. Please try again.", 502)
    log.info("Razorpay order %s for %s (%s paise)", order_id, purpose, amount_paise)
    return {"provider": RAZORPAY, "order_ref": order_id, "pay_url": f"#/pay/{ref}",
            **checkout_options(order_id, amount_paise, purpose)}


def checkout_options(order_id: str, amount_paise: int, purpose: str) -> dict:
    """What the browser hands to Razorpay Standard Checkout (never the secret)."""
    return {"order_id": order_id, "key_id": config.razorpay_key_id(), "amount": amount_paise,
            "currency": "INR", "name": "Cheeti",
            "description": "Cheeti plan" if purpose == "plan" else "Commission · Cheeti SafeSplit",
            "test_mode": test_mode(), "badge": badge(RAZORPAY)}


# ---------------------------------------------------------------- checking payments


def verify(provider_name: str, order_ref: str, payment_id: str = "",
           signature: str = "") -> bool:
    """Was this order really paid? Sandbox orders: yes (no money moves). Razorpay: the
    HMAC-SHA256 hex of '<our stored order id>|<payment_id>' with the key secret must match."""
    if provider_name == SANDBOX:
        return bool(order_ref) and order_ref.startswith("sbx_")
    if provider_name == RAZORPAY:
        secret = config.razorpay_key_secret()
        if not (secret and order_ref and payment_id and signature):
            return False
        want = hmac.new(secret.encode("utf-8"), f"{order_ref}|{payment_id}".encode("utf-8"),
                        hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, str(signature))
    return False


def verify_webhook(raw_body: bytes, signature: str) -> bool:
    """X-Razorpay-Signature = HMAC-SHA256 hex of the RAW body with RAZORPAY_WEBHOOK_SECRET."""
    secret = config.razorpay_webhook_secret()
    if not (secret and signature):
        return False
    want = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, str(signature))


def record(conn: sqlite3.Connection, event_id: str, *, provider_name: str, source: str, event: str,
           order_id: str | None = None, payment_id: str | None = None, amount_paise: int | None = None,
           status: str | None = None, method: str | None = None, purpose: str | None = None,
           ref: str | None = None) -> bool:
    """One payment event (ids, amount, status, method TYPE only). False if already recorded."""
    at = datetime.now(IST).strftime("%Y-%m-%dT%H:%M")
    cur = conn.execute(
        "INSERT OR IGNORE INTO payment_events (event_id, provider, source, event, order_id, payment_id, "
        "amount_paise, status, method, purpose, ref, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (event_id[:120], provider_name, source, event, order_id, payment_id,
         amount_paise if isinstance(amount_paise, int) else None, status,
         (method or "")[:20] or None, purpose, ref, at))
    return cur.rowcount == 1


def payment_of(conn: sqlite3.Connection, order_id: str) -> str | None:
    """The captured payment id we recorded for an order."""
    row = conn.execute("SELECT payment_id FROM payment_events WHERE order_id = ? AND payment_id IS NOT NULL "
                       "ORDER BY at LIMIT 1", (order_id,)).fetchone()
    return row[0] if row else None


def counts(conn: sqlite3.Connection) -> dict:
    """For the stats page: real (test) Razorpay payments vs sandbox ones, counted apart."""
    out = {"razorpay": 0, "sandbox": 0}
    for name, n in conn.execute("SELECT provider, COUNT(DISTINCT COALESCE(payment_id, order_id)) FROM "
                                "payment_events WHERE status IN ('captured', 'paid') GROUP BY provider"):
        out[name] = n
    return out


# ---------------------------------------------------------------- refunds


def refund(provider_name: str, order_ref: str, amount_paise: int, payment_id: str | None = None) -> dict:
    """Give a paid order's money back -> {provider, refund_ref}. Sandbox: nothing moves.
    Razorpay: POST /v1/payments/{payment_id}/refund for the amount."""
    if provider_name == RAZORPAY:
        if not payment_id:
            raise PaymentError("No Razorpay payment found for this order", 409)
        got = _call("POST", f"/payments/{payment_id}/refund", {"amount": amount_paise})
        return {"provider": RAZORPAY, "refund_ref": got.get("id"), "status": got.get("status")}
    refund_ref = f"sbx_rf_{secrets.token_hex(4)}"
    log.info("Sandbox refund %s of %s (%s paise)", refund_ref, order_ref, amount_paise)
    return {"provider": SANDBOX, "refund_ref": refund_ref}


# ---------------------------------------------------------------- Route (automatic payouts)


ROUTE_OFF_NOTE = "Payouts: recorded by Cheeti — automatic bank payout after Razorpay Route activation"


def route_status(sample_payment_id: str | None = None) -> dict:
    """Tries Route once per process: GET /v1/payments/{id}/transfers on a real test payment.
    No payment yet -> not checked; any refusal -> not active. Never claims a bank payout."""
    if provider() != RAZORPAY:
        return {"active": False, "checked": False, "why": "no Razorpay keys (sandbox)", "note": ROUTE_OFF_NOTE}
    if _ROUTE:
        return {**_ROUTE, "checked": True, "note": None if _ROUTE["active"] else ROUTE_OFF_NOTE}
    if not sample_payment_id:
        return {"active": False, "checked": False, "why": "checked after the first test payment",
                "note": ROUTE_OFF_NOTE}
    try:
        _call("GET", f"/payments/{sample_payment_id}/transfers")
        _ROUTE.update(active=True, why="Route answered")
    except PaymentError as exc:
        _ROUTE.update(active=False, why=exc.message)
    return route_status()


def route_failed(why: str) -> None:
    """A transfer call was refused: treat Route as off for this process."""
    _ROUTE.update(active=False, why=why)


def transfer_on_hold(payment_id: str, transfers: list[dict]) -> list[dict]:
    """POST /v1/payments/{id}/transfers with on_hold true -> [{account, amount, transfer_id}]."""
    body = {"transfers": [{"account": t["account"], "amount": t["amount"], "currency": "INR",
                           "on_hold": True, "notes": {"ref": str(t.get("ref", ""))[:NOTE_MAX]}}
                          for t in transfers if t["amount"] >= ROUTE_MIN_PAISE]}
    if not body["transfers"]:
        return []
    got = _call("POST", f"/payments/{payment_id}/transfers", body)
    items = got.get("items") or []
    return [{"account": item.get("recipient") or sent["account"], "amount": item.get("amount", sent["amount"]),
             "transfer_id": item.get("id"), "on_hold": item.get("on_hold", True)}
            for sent, item in zip(body["transfers"], items)]


def release_hold(transfer_id: str) -> dict:
    """PATCH /v1/transfers/{id} {on_hold: false}: the linked account's settlement can go out."""
    got = _call("PATCH", f"/transfers/{transfer_id}", {"on_hold": False})
    return {"transfer_id": transfer_id, "on_hold": got.get("on_hold", False),
            "settlement_status": got.get("settlement_status")}
