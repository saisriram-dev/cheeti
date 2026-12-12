"""Plan checkouts, sandbox payment, invoices (F09B). Money in integer paise only.

Every payment goes through app/payments.py. Without Razorpay keys the provider is the
sandbox: "SANDBOX · no real money moves", and confirming a checkout activates the plan
and writes one invoice. Cheeti never holds money itself.
"""

from __future__ import annotations

import html
import json
import sqlite3

from app import entitlements, payments, plans, store

SELLER = "Cheeti (pilot)"
GSTIN = "applied for"


class BillingError(Exception):
    """Bad billing request; the message is safe to show, `status` is the HTTP status."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    return [dict(row) for row in cur.execute(sql, args)]


def _next_checkout_id(conn: sqlite3.Connection) -> str:
    numbers = [int(row[0][2:]) for row in conn.execute("SELECT id FROM checkouts")
               if row[0][2:].isdigit()]
    return f"CK{max([0, *numbers]) + 1:03d}"


def _next_invoice_id(conn: sqlite3.Connection, year: int) -> str:
    prefix = f"INV-{year}-"
    numbers = [int(row[0][len(prefix):]) for row in conn.execute(
        "SELECT id FROM invoices WHERE id LIKE ?", (prefix + "%",)) if row[0][len(prefix):].isdigit()]
    return f"{prefix}{max([0, *numbers]) + 1:04d}"


def _checkout_view(row: dict) -> dict:
    sandbox = row["provider"] == payments.SANDBOX
    razorpay = row["provider"] == payments.RAZORPAY and row["status"] == "created" and row.get("provider_ref")
    return {**row, "label": plans.plan(row["plan"])["label"],
            "pay_url": f"#/pay/{row['id']}", "sandbox": sandbox,
            "sandbox_note": payments.SANDBOX_NOTE if sandbox else None,
            "badge": payments.badge(row["provider"]),
            "razorpay": payments.checkout_options(row["provider_ref"], row["total_paise"], "plan") if razorpay else None,
            "amount": plans.inr(row["amount_paise"]), "gst": plans.inr(row["gst_paise"]),
            "total": plans.inr(row["total_paise"])}


def quote(plan_key: str, period: str, coupon: str | None = None) -> dict:
    """{amount_paise, gst_paise, total_paise, coupon} (ValueError on a bad plan/coupon)."""
    coupon = (coupon or "").strip().upper() or None
    amount = plans.price_paise(plan_key, period, coupon)
    gst = plans.gst_paise(amount)
    return {"amount_paise": amount, "gst_paise": gst, "total_paise": amount + gst, "coupon": coupon}


def create_checkout(broker_id: str, plan_key: str, period: str, coupon: str | None = None) -> dict:
    """POST /api/billing/checkout: price + 18% GST + a payment order -> the checkout."""
    try:
        price = quote(plan_key, period, coupon)
    except ValueError as exc:
        raise BillingError(str(exc)) from None
    with store.connect() as conn:  # the id is taken under the write lock, then the order made
        checkout_id = _next_checkout_id(conn)
        conn.execute(
            "INSERT INTO checkouts (id, broker_id, plan, period, coupon, amount_paise, gst_paise, "
            "total_paise, provider, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'created', ?)",
            (checkout_id, broker_id, plan_key, period, price["coupon"], price["amount_paise"],
             price["gst_paise"], price["total_paise"], payments.provider(),
             entitlements.stamp(entitlements.now())))
    try:
        order = payments.create_order(price["total_paise"], "plan", checkout_id,
                                      {"broker_id": broker_id, "plan": plan_key, "period": period})
    except payments.PaymentError as exc:
        with store.connect() as conn:
            conn.execute("UPDATE checkouts SET status = 'failed' WHERE id = ?", (checkout_id,))
        raise BillingError(exc.message, exc.status) from None
    with store.connect() as conn:
        conn.execute("UPDATE checkouts SET provider = ?, provider_ref = ? WHERE id = ?",
                     (order["provider"], order["order_ref"], checkout_id))
    return get_checkout(broker_id, checkout_id)


def get_checkout(broker_id: str, checkout_id: str) -> dict:
    """One of the broker's checkouts (404 otherwise)."""
    with store.connect(write=False) as conn:
        rows = _rows(conn, "SELECT * FROM checkouts WHERE id = ? AND broker_id = ?",
                     ((checkout_id or "").strip().upper(), broker_id))
    if not rows:
        raise BillingError("Checkout not found", 404)
    return _checkout_view(rows[0])


def _lines(row: dict) -> list[dict]:
    label = plans.plan(row["plan"])["label"]
    period = "monthly" if row["period"] == "month" else "yearly"
    text = f"Cheeti {label} · {period}"
    if row["coupon"] and row["coupon"] in plans.COUPONS:
        text += f" ({plans.COUPONS[row['coupon']]['label']})"
    return [{"description": text, "amount_paise": row["amount_paise"]}]


def confirm(broker_id: str, checkout_id: str, payment_id: str = "", signature: str = "") -> dict:
    """Paid: activate the plan for its period and write ONE invoice.

    Sandbox checkouts confirm here directly; a Razorpay one needs a verified payment.
    """
    checkout = get_checkout(broker_id, checkout_id)
    if checkout["status"] == "paid":
        raise BillingError("This checkout is already paid", 409)
    if checkout["status"] != "created":
        raise BillingError("This checkout failed. Start a new one.", 409)
    if not payments.verify(checkout["provider"], checkout["provider_ref"] or "", payment_id,
                           signature):
        raise BillingError("Payment not verified")
    moment = entitlements.now()
    with store.connect() as conn:
        status = conn.execute("SELECT status FROM checkouts WHERE id = ?",
                              (checkout["id"],)).fetchone()[0]
        if status == "paid":  # a double tap: the other request won
            raise BillingError("This checkout is already paid", 409)
        if checkout["provider"] == payments.SANDBOX:
            payments.record(conn, f"sandbox_{checkout['provider_ref']}", provider_name=payments.SANDBOX,
                            source="confirm", event="sandbox.paid", order_id=checkout["provider_ref"],
                            amount_paise=checkout["total_paise"], status="paid", purpose="plan",
                            ref=checkout["id"])
        invoice_id, until = _activate(conn, broker_id, checkout, moment)
    return {"checkout": get_checkout(broker_id, checkout["id"]), "invoice_id": invoice_id,
            "invoice_url": f"/api/billing/invoices/{invoice_id}", "plan_until": until,
            "plan": entitlements.plan_of(broker_id)}


def paid_by_order(order_id: str, payment_id: str, amount_paise: int | None = None) -> dict | None:
    """A VERIFIED Razorpay payment (checkout signature or webhook) for a plan order: activate
    the plan + one invoice. Idempotent: a second call for the same order changes nothing.
    None when the order isn't a plan checkout."""
    moment = entitlements.now()
    with store.connect() as conn:
        rows = _rows(conn, "SELECT * FROM checkouts WHERE provider = ? AND provider_ref = ?",
                     (payments.RAZORPAY, order_id))
        if not rows:
            return None
        checkout = rows[0]
        if checkout["status"] == "paid":
            invoice = conn.execute("SELECT id FROM invoices WHERE checkout_id = ?", (checkout["id"],)).fetchone()
            return {"kind": "plan", "checkout_id": checkout["id"], "already": True,
                    "invoice_id": invoice[0] if invoice else None, "broker_id": checkout["broker_id"]}
        if amount_paise is not None and amount_paise != checkout["total_paise"]:
            return {"kind": "plan", "checkout_id": checkout["id"], "already": False,
                    "ignored": "amount differs from the checkout", "broker_id": checkout["broker_id"]}
        invoice_id, until = _activate(conn, checkout["broker_id"], checkout, moment)
    return {"kind": "plan", "checkout_id": checkout["id"], "already": False, "invoice_id": invoice_id,
            "invoice_url": f"/api/billing/invoices/{invoice_id}", "plan_until": until,
            "broker_id": checkout["broker_id"]}


def _activate(conn, broker_id: str, checkout: dict, moment) -> tuple[str, str]:
    """Plan on, checkout paid, ONE invoice (inside the caller's write transaction)."""
    until = entitlements.activate(conn, broker_id, checkout["plan"], checkout["period"],
                                  checkout["coupon"], moment)
    conn.execute("UPDATE checkouts SET status = 'paid', paid_at = ? WHERE id = ?",
                 (entitlements.stamp(moment), checkout["id"]))
    invoice_id = _next_invoice_id(conn, moment.year)
    conn.execute(
        "INSERT INTO invoices (id, broker_id, checkout_id, lines, subtotal_paise, gst_paise, "
        "total_paise, issued_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (invoice_id, broker_id, checkout["id"], json.dumps(_lines(checkout)),
         checkout["amount_paise"], checkout["gst_paise"], checkout["total_paise"],
         entitlements.stamp(moment)))
    return invoice_id, until


def invoices(broker_id: str) -> list[dict]:
    """The broker's invoices, newest first."""
    with store.connect(write=False) as conn:
        rows = _rows(conn, "SELECT * FROM invoices WHERE broker_id = ? ORDER BY issued_at DESC, "
                     "id DESC", (broker_id,))
    for row in rows:
        row["lines"] = json.loads(row["lines"] or "[]")
        row["total"] = plans.inr(row["total_paise"])
        row["url"] = f"/api/billing/invoices/{row['id']}"
    return rows


def _invoice(broker_id: str, invoice_id: str) -> tuple[dict, dict, str]:
    with store.connect(write=False) as conn:
        found = _rows(conn, "SELECT * FROM invoices WHERE id = ? AND broker_id = ?",
                      ((invoice_id or "").strip().upper(), broker_id))
        if not found:
            raise BillingError("Invoice not found", 404)
        checkout = _rows(conn, "SELECT * FROM checkouts WHERE id = ?", (found[0]["checkout_id"],))
        name = conn.execute("SELECT name FROM brokers WHERE id = ?", (broker_id,)).fetchone()
    return found[0], (checkout[0] if checkout else {}), (name[0] if name else broker_id)


def invoice_html(broker_id: str, invoice_id: str) -> str:
    """GET /api/billing/invoices/{id}: a printable invoice (SANDBOX watermark when sandbox)."""
    inv, checkout, buyer = _invoice(broker_id, invoice_id)
    sandbox = checkout.get("provider", payments.SANDBOX) == payments.SANDBOX
    e = html.escape
    lines = "".join(f"<tr><td>{e(line['description'])}</td><td class='num'>"
                    f"{e(plans.inr(line['amount_paise']))}</td></tr>"
                    for line in json.loads(inv["lines"] or "[]"))
    mark = (f"<div class='mark' aria-hidden='true'>SANDBOX</div><p class='note'>"
            f"{e(payments.SANDBOX_NOTE)}. This invoice is a test.</p>") if sandbox else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Invoice {e(inv['id'])} · Cheeti</title>
<link rel="stylesheet" href="/static/styles.css">
<style>
body {{ background: var(--bone); color: var(--ink); font-family: var(--f-sans); margin: 0; padding: 24px; }}
.inv {{ position: relative; max-width: 640px; margin: 0 auto; background: var(--paper); border: 1px solid var(--line);
  border-radius: 16px; padding: 28px; overflow: hidden; }}
h1 {{ font-family: var(--f-display); font-size: 28px; margin: 0 0 4px; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
td, th {{ padding: 10px 0; border-bottom: 1px solid var(--line); text-align: left; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.total td {{ font-weight: 800; border-bottom: 0; }}
.muted {{ color: var(--dust); font-size: 14px; }}
.note {{ background: var(--turmeric-tint); color: var(--turmeric-ink); padding: 10px 12px; border-radius: 10px; font-weight: 700; }}
.mark {{ position: absolute; inset: 40% -10% auto; transform: rotate(-18deg); text-align: center; font-size: 72px;
  font-weight: 900; color: var(--brick); opacity: .12; pointer-events: none; }}
.print {{ margin-top: 20px; min-height: 44px; padding: 0 18px; border-radius: 9999px; border: 0;
  background: var(--ink); color: var(--paper); font-weight: 700; cursor: pointer; }}
.print:focus-visible {{ outline: 3px solid var(--saffron); outline-offset: 2px; }}
@media print {{ .print {{ display: none; }} body {{ background: var(--paper); }} }}
</style></head>
<body><main class="inv">
{mark}
<h1>Tax invoice</h1>
<p class="muted">{e(inv['id'])} · issued {e(inv['issued_at'][:10])}</p>
<p><b>Seller:</b> {e(SELLER)} · GSTIN {e(GSTIN)}<br><b>Billed to:</b> {e(buyer)}</p>
<table aria-label="Invoice lines">
<tr><th>Item</th><th class="num">Amount</th></tr>
{lines}
<tr><td>Subtotal</td><td class="num">{e(plans.inr(inv['subtotal_paise']))}</td></tr>
<tr><td>GST {plans.GST_PCT}%</td><td class="num">{e(plans.inr(inv['gst_paise']))}</td></tr>
<tr class="total"><td>Total</td><td class="num">{e(plans.inr(inv['total_paise']))}</td></tr>
</table>
<p class="muted">Payment {e(checkout.get('id', ''))} · {e('sandbox' if sandbox else checkout.get('provider', ''))}</p>
<button type="button" class="print" onclick="window.print()">Print</button>
</main></body></html>"""


def me(broker: dict) -> dict:
    """GET /api/billing/me: plan + this month's usage + invoices + the provider."""
    via_default = bool(broker.get("via_default"))
    return {"plan": entitlements.plan_of(broker["id"], via_default),
            "usage": entitlements.usage(broker["id"], via_default),
            "invoices": invoices(broker["id"]), "provider": payments.provider(),
            "badge": payments.badge(),
            "sandbox": payments.provider() == payments.SANDBOX,
            "sandbox_note": payments.SANDBOX_NOTE, "gst_pct": plans.GST_PCT}
