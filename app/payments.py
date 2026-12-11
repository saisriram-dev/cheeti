"""THE only place that talks to a payment provider (F09B).

Provider "sandbox" (default, no keys): records nothing outside Cheeti, moves no money and
sends the broker to the Cheeti page #/pay/<checkout id>, clearly labelled
"SANDBOX · no real money moves". Provider "razorpay" only when RAZORPAY_KEY_ID and
RAZORPAY_KEY_SECRET are set: its order call is a stub until F09D wires the real test-mode
checkout. Cheeti never holds money itself. Never log a key, a card or a UPI id.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets

from app import config

log = logging.getLogger("cheeti")
SANDBOX = "sandbox"
RAZORPAY = "razorpay"
SANDBOX_NOTE = "SANDBOX · no real money moves"
# F09D flips this when the real Razorpay test-mode checkout exists. Until then keys in
# .env are kept but every checkout runs on the sandbox, so Upgrade never dead-ends.
RAZORPAY_CHECKOUT_READY = False


class PaymentError(Exception):
    """A payment step failed; the message is safe to show, `status` is the HTTP status."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def provider() -> str:
    """'razorpay' when both its keys are set and its checkout is built (F09D), else 'sandbox'."""
    return RAZORPAY if RAZORPAY_CHECKOUT_READY and config.razorpay_enabled() else SANDBOX


def create_order(amount_paise: int, purpose: str, ref: str, notes: dict | None = None) -> dict:
    """An order for `amount_paise` -> {provider, order_ref, pay_url}."""
    if not isinstance(amount_paise, int) or isinstance(amount_paise, bool) or amount_paise <= 0:
        raise PaymentError("Amount must be a whole number of paise above zero")
    if provider() == RAZORPAY:
        return _razorpay_order(amount_paise, purpose, ref, notes or {})
    order_ref = f"sbx_{ref}_{secrets.token_hex(4)}"
    log.info("Sandbox order %s for %s (%s paise)", order_ref, purpose, amount_paise)
    return {"provider": SANDBOX, "order_ref": order_ref, "pay_url": f"#/pay/{ref}"}


def _razorpay_order(amount_paise: int, purpose: str, ref: str, notes: dict) -> dict:
    """STUB until F09D: the real Razorpay test-mode order (POST /v1/orders) goes here."""
    raise PaymentError("Razorpay checkout arrives in the next update. Remove the RAZORPAY_* "
                       "keys to use the sandbox for now.", 501)


def verify(provider_name: str, order_ref: str, payment_id: str = "",
           signature: str = "") -> bool:
    """Was this order really paid? Sandbox orders: yes (no money moves). Razorpay: the
    HMAC-SHA256 of 'order_id|payment_id' with the key secret must match the signature."""
    if provider_name == SANDBOX:
        return bool(order_ref) and order_ref.startswith("sbx_")
    if provider_name == RAZORPAY:
        secret = config.razorpay_key_secret()
        if not (secret and order_ref and payment_id and signature):
            return False
        want = hmac.new(secret.encode("utf-8"), f"{order_ref}|{payment_id}".encode("utf-8"),
                        hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, signature)
    return False
