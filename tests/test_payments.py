"""F09D: real Razorpay (test mode) with every HTTP call mocked: orders, Checkout signature,
webhooks (signature, duplicates, webhook-only completion), Route payouts, and the sandbox
fallback with no keys."""

import hashlib
import hmac
import json
import sqlite3
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import deals, entitlements, payments, pipeline, store
from app.main import app

NOW = datetime(2026, 12, 11, 10, 0)
KEY_ID, KEY_SECRET, HOOK_SECRET = "rzp_test_FAKEKEY123", "fake_key_secret", "fake_hook_secret"


class FakeRazorpay:
    """Records every request; answers like the Razorpay API docs."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []
        self.n = 0
        self.route_on = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        self.calls.append((request.method, request.url.path, body))
        assert request.headers["authorization"].startswith("Basic ")
        path = request.url.path
        if path == "/v1/orders":
            self.n += 1
            return httpx.Response(200, json={"id": f"order_T{self.n:03d}", "entity": "order",
                                             "amount": body["amount"], "status": "created"})
        if path.endswith("/transfers") and request.method == "GET":
            return httpx.Response(200 if self.route_on else 400, json={"entity": "collection", "items": []}
                                  if self.route_on else {"error": {"description": "Route not enabled"}})
        if path.endswith("/transfers") and request.method == "POST":
            items = [{"id": f"trf_{i}", "recipient": t["account"], "amount": t["amount"], "on_hold": True}
                     for i, t in enumerate(body["transfers"])]
            return httpx.Response(200, json={"entity": "collection", "items": items})
        if path.startswith("/v1/transfers/") and request.method == "PATCH":
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1], "on_hold": False,
                                             "settlement_status": "pending"})
        if path.endswith("/refund"):
            return httpx.Response(200, json={"id": "rfnd_1", "status": "processed"})
        return httpx.Response(404, json={"error": {"description": "not found"}})

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p, _ in self.calls if method in (None, m)]


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET",
                 "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: NOW.date())
    monkeypatch.setattr(deals, "now", lambda: NOW)
    monkeypatch.setattr(entitlements, "now", lambda: NOW)
    payments._ROUTE.clear()


@pytest.fixture
def rzp(monkeypatch: pytest.MonkeyPatch) -> FakeRazorpay:
    fake = FakeRazorpay()
    monkeypatch.setattr(payments, "_TRANSPORT", httpx.MockTransport(fake))
    monkeypatch.setenv("RAZORPAY_KEY_ID", KEY_ID)
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", KEY_SECRET)
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", HOOK_SECRET)
    return fake


def broker(broker_id: str) -> TestClient:
    web = TestClient(app)
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200
    return web


def rows(sql: str, *args) -> list[tuple]:
    conn = sqlite3.connect(store.db_path())
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def signature(order_id: str, payment_id: str, secret: str = KEY_SECRET) -> str:
    return hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def hook(web: TestClient, payload: dict, event_id: str = "evt_1", secret: str = HOOK_SECRET):
    raw = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return web.post("/api/payments/razorpay/webhook", content=raw,
                    headers={"Content-Type": "application/json", "X-Razorpay-Signature": sig,
                             "X-Razorpay-Event-Id": event_id})


def captured(order_id: str, payment_id: str, amount: int, event: str = "payment.captured") -> dict:
    entity = {"id": payment_id, "entity": "payment", "order_id": order_id, "amount": amount,
              "currency": "INR", "status": "captured", "method": "upi", "vpa": "success@razorpay"}
    payload = {"payment": {"entity": entity}}
    if event == "order.paid":
        payload["order"] = {"entity": {"id": order_id, "amount": amount, "amount_paid": amount, "status": "paid"}}
    return {"entity": "event", "event": event, "contains": list(payload), "payload": payload}


def plan_checkout(web: TestClient) -> dict:
    res = web.post("/api/billing/checkout", json={"plan": "pro", "period": "month"})
    assert res.status_code == 201, res.text
    return res.json()


# ------------------------------------------------------------------ provider + orders


def test_no_keys_means_sandbox_everywhere() -> None:
    assert payments.provider() == payments.SANDBOX
    web = broker("B02")
    c = plan_checkout(web)
    assert c["provider"] == "sandbox" and c["razorpay"] is None
    assert c["badge"] == "SANDBOX · no real money moves"
    assert web.post("/api/payments/razorpay/confirm", json={}).json() == {"error": "RAZORPAY_KEY_ID not set"}
    assert web.post("/api/payments/razorpay/webhook", content=b"{}").status_code == 400
    assert web.get("/api/payments/mode").json()["badge"] == "SANDBOX · no real money moves"


def test_order_creation_request_body(rzp: FakeRazorpay) -> None:
    web = broker("B02")
    c = plan_checkout(web)
    method, path, body = rzp.calls[0]
    assert (method, path) == ("POST", "/v1/orders")
    assert body["amount"] == c["total_paise"] and isinstance(body["amount"], int)
    assert body["currency"] == "INR"
    assert body["receipt"].startswith(c["id"]) and len(body["receipt"]) <= 40
    assert body["notes"]["purpose"] == "plan" and body["notes"]["ref"] == c["id"]
    o = c["razorpay"]
    assert o["order_id"] == "order_T001" and o["key_id"] == KEY_ID and o["amount"] == c["total_paise"]
    assert o["name"] == "Cheeti" and "secret" not in json.dumps(o).lower()
    assert c["badge"] == "Razorpay TEST mode · test money only"


def test_good_checkout_signature_activates_the_plan_once(rzp: FakeRazorpay) -> None:
    web = broker("B02")
    c = plan_checkout(web)
    order = c["razorpay"]["order_id"]
    body = {"razorpay_order_id": order, "razorpay_payment_id": "pay_A1",
            "razorpay_signature": signature(order, "pay_A1")}
    res = web.post("/api/payments/razorpay/confirm", json=body)
    assert res.status_code == 200, res.text
    assert res.json()["kind"] == "plan" and res.json()["invoice_id"]
    assert web.get("/api/billing/me").json()["plan"]["plan"] == "pro"
    again = web.post("/api/payments/razorpay/confirm", json=body)
    assert again.status_code == 200 and again.json()["already"] is True
    assert rows("SELECT COUNT(*) FROM invoices WHERE checkout_id = ?", c["id"]) == [(1,)]


def test_bad_checkout_signature_marks_nothing_paid(rzp: FakeRazorpay) -> None:
    web = broker("B02")
    c = plan_checkout(web)
    order = c["razorpay"]["order_id"]
    for sig in ("0" * 64, signature(order, "pay_A1", secret="wrong"), ""):
        res = web.post("/api/payments/razorpay/confirm", json={
            "razorpay_order_id": order, "razorpay_payment_id": "pay_A1", "razorpay_signature": sig})
        assert res.status_code == 400 and "not verified" in res.json()["error"]
    assert rows("SELECT status FROM checkouts WHERE id = ?", c["id"]) == [("created",)]
    assert web.post("/api/payments/razorpay/confirm", json={
        "razorpay_order_id": "order_NOT_OURS", "razorpay_payment_id": "pay_A1",
        "razorpay_signature": signature("order_NOT_OURS", "pay_A1")}).status_code == 404


# ------------------------------------------------------------------ webhooks


def test_webhook_bad_signature_is_refused(rzp: FakeRazorpay) -> None:
    web = broker("B02")
    c = plan_checkout(web)
    res = hook(web, captured(c["razorpay"]["order_id"], "pay_W1", c["total_paise"]), secret="wrong")
    assert res.status_code == 400
    assert rows("SELECT status FROM checkouts WHERE id = ?", c["id"]) == [("created",)]
    assert rows("SELECT COUNT(*) FROM payment_events") == [(0,)]


def test_webhook_only_completion_and_duplicates(rzp: FakeRazorpay) -> None:
    """The browser never came back: the webhook alone activates the plan; a repeat is ignored."""
    web = broker("B02")
    c = plan_checkout(web)
    payload = captured(c["razorpay"]["order_id"], "pay_W1", c["total_paise"])
    res = hook(web, payload, "evt_A")
    assert res.status_code == 200 and res.json()["done"]["kind"] == "plan"
    assert rows("SELECT status FROM checkouts WHERE id = ?", c["id"]) == [("paid",)]
    dup = hook(web, payload, "evt_A")
    assert dup.status_code == 200 and dup.json()["duplicate"] is True
    other = hook(web, captured(c["razorpay"]["order_id"], "pay_W1", c["total_paise"], "order.paid"), "evt_B")
    assert other.status_code == 200 and other.json()["done"]["already"] is True
    assert rows("SELECT COUNT(*) FROM invoices") == [(1,)]
    saved = rows("SELECT event_id, payment_id, amount_paise, status, method FROM payment_events ORDER BY event_id")
    assert saved == [("evt_A", "pay_W1", c["total_paise"], "captured", "upi"),
                     ("evt_B", "pay_W1", c["total_paise"], "captured", "upi")]
    assert "success@razorpay" not in json.dumps(rows("SELECT * FROM payment_events"))  # no UPI id kept


def test_unknown_event_and_wrong_amount_are_ignored(rzp: FakeRazorpay) -> None:
    web = broker("B02")
    c = plan_checkout(web)
    assert hook(web, {"event": "payment.failed", "payload": {}}, "evt_X").json()["ignored"] == "payment.failed"
    res = hook(web, captured(c["razorpay"]["order_id"], "pay_W9", 100), "evt_Y")
    assert res.status_code == 200 and res.json()["done"]["ignored"]
    assert rows("SELECT status FROM checkouts WHERE id = ?", c["id"]) == [("created",)]


def test_webhook_secret_missing_is_a_polite_400(rzp: FakeRazorpay, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "your_webhook_secret")
    res = broker("B02").post("/api/payments/razorpay/webhook", content=b"{}")
    assert res.status_code == 400 and res.json() == {"error": "RAZORPAY_WEBHOOK_SECRET not set"}


# ------------------------------------------------------------------ SafeSplit with Razorpay


def settlement(ravi: TestClient, sri: TestClient) -> str:
    """Co-deal Priya x LB01 signed, Sri closes it to Priya -> S001 due."""
    cards = ravi.get("/api/network/opportunities").json()
    card = next(c for c in cards if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")
    intro = ravi.post("/api/network/request", json={"opp_id": card["opp_id"], "split_client_pct": 50}).json()["intro_id"]
    assert sri.post(f"/api/network/requests/{intro}/accept", json={}).status_code == 200
    aid = ravi.get(f"/api/trust/codeals/{intro}").json()["agreement"]["id"]
    assert ravi.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "1111"}).status_code == 200
    assert sri.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "2222"}).status_code == 200
    res = sri.post("/api/command", json={"text": "Kondapur 2BHK rented priya ki"})
    assert res.status_code == 200, res.text
    return res.json()["safesplit"]["settlement"]["settlement_id"]


def test_safesplit_real_checkout_then_route_payouts(rzp: FakeRazorpay) -> None:
    ravi, sri = broker("B01"), broker("B02")
    sid = settlement(ravi, sri)
    for web, acc in ((ravi, "acc_RaviTest0001"), (sri, "acc_SriTest00001")):
        assert web.post("/api/payments/payout-account", json={"account_id": acc}).status_code == 200
    assert sri.post("/api/payments/payout-account", json={"account_id": "9876543210"}).status_code == 400
    start = sri.post(f"/api/trust/settlements/{sid}/checkout")
    assert start.status_code == 200, start.text
    order = start.json()["razorpay"]["order_id"]
    assert start.json()["badge"].startswith("Razorpay TEST mode")
    assert sri.post(f"/api/trust/settlements/{sid}/checkout").json()["razorpay"]["order_id"] == order  # retry: same order
    assert sri.post(f"/api/trust/settlements/{sid}/paid").status_code == 409  # no sandbox shortcut
    res = sri.post("/api/payments/razorpay/confirm", json={
        "razorpay_order_id": order, "razorpay_payment_id": "pay_S1", "razorpay_signature": signature(order, "pay_S1")})
    assert res.status_code == 200 and res.json()["kind"] == "safesplit", res.text
    s = sri.get(f"/api/trust/settlements/{sid}").json()
    assert s["status"] == "held"
    sent = [b for m, p, b in rzp.calls if m == "POST" and p == "/v1/payments/pay_S1/transfers"][0]
    assert {t["account"] for t in sent["transfers"]} == {"acc_RaviTest0001", "acc_SriTest00001"}
    assert all(t["on_hold"] is True and t["currency"] == "INR" for t in sent["transfers"])
    assert sorted(t["amount"] for t in sent["transfers"]) == [1_305_000, 1_348_500]
    assert "on hold at Razorpay Route" in s["payout_note"]
    # the webhook for the same payment changes nothing
    assert hook(sri, captured(order, "pay_S1", 2_900_000), "evt_S").json()["done"]["already"] is True
    assert ravi.post(f"/api/trust/settlements/{sid}/release", json={"pin": "1111"}).status_code == 200
    assert sri.post(f"/api/trust/settlements/{sid}/release", json={"pin": "2222"}).status_code == 200
    assert sorted(rzp.paths("PATCH")) == ["/v1/transfers/trf_0", "/v1/transfers/trf_1"]
    done = sri.get(f"/api/trust/settlements/{sid}").json()
    assert done["status"] == "released" and "Razorpay Route" in done["payout_note"]


def test_route_off_records_payouts_and_never_claims_a_bank_payout(rzp: FakeRazorpay) -> None:
    rzp.route_on = False
    ravi, sri = broker("B01"), broker("B02")
    sid = settlement(ravi, sri)
    order = sri.post(f"/api/trust/settlements/{sid}/checkout").json()["razorpay"]["order_id"]
    assert hook(sri, captured(order, "pay_S2", 2_900_000), "evt_R").json()["done"]["kind"] == "safesplit"
    s = sri.get(f"/api/trust/settlements/{sid}").json()
    assert s["status"] == "held"
    assert s["payout_note"] == payments.ROUTE_OFF_NOTE
    assert not rzp.paths("PATCH") and "/v1/payments/pay_S2/transfers" not in rzp.paths("POST")
    status = sri.get("/api/payments/route-status").json()
    assert status["active"] is False and status["payments"]["razorpay"] == 1


def test_public_pay_link_uses_real_checkout_without_names(rzp: FakeRazorpay) -> None:
    ravi, sri = broker("B01"), broker("B02")
    sid = settlement(ravi, sri)
    link = sri.get(f"/api/trust/settlements/{sid}").json()["share_path"]
    stranger = TestClient(app)
    page = stranger.get(link)
    assert page.status_code == 200 and "Pay with Razorpay" in page.text and "Razorpay TEST mode" in page.text
    got = stranger.post(f"{link}/order")
    assert got.status_code == 200, got.text
    o = got.json()["razorpay"]
    for name in ("Ravi", "Sri", "Priya"):
        assert name not in json.dumps(got.json())
    res = stranger.post("/api/payments/razorpay/confirm", json={
        "razorpay_order_id": o["order_id"], "razorpay_payment_id": "pay_P1",
        "razorpay_signature": signature(o["order_id"], "pay_P1")})
    assert res.status_code == 200
    assert "Paid. Thank you." in stranger.get(link).text


def test_no_key_or_payload_in_logs(rzp: FakeRazorpay, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    web = broker("B02")
    c = plan_checkout(web)
    hook(web, captured(c["razorpay"]["order_id"], "pay_L1", c["total_paise"]), "evt_L")
    text = caplog.text
    for secret in (KEY_SECRET, HOOK_SECRET, "success@razorpay", "Basic "):
        assert secret not in text
