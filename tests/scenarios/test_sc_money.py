"""F15 scenarios 17-20: free limits, plan expiry, paying twice, teams."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
from datetime import datetime

import httpx
import pytest

from app import payments

KEY_ID, KEY_SECRET, HOOK_SECRET = "rzp_test_FAKEKEY123", "fake_key_secret", "fake_hook_secret"
SPOKEN = {"text": "2BHK in Kondapur budget 30 thousand family", "kind": "requirement", "source": "speech"}
TEN_DIGITS = re.compile(r"\d{10}")


def plan(web) -> dict:
    return web.get("/api/billing/me").json()["plan"]


def buy(web, plan_key: str = "pro", period: str = "month") -> dict:
    ck = web.post("/api/billing/checkout", json={"plan": plan_key, "period": period}).json()
    res = web.post(f"/api/billing/checkout/{ck['id']}/confirm", json={})
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------- 17


def test_17_free_broker_30_voice_notes_then_402_typed_never_counts_month_resets(world) -> None:
    sri = world.web("B02")
    assert plan(sri)["plan"] == "free"
    for n in range(30):
        res = sri.post("/api/text", json=SPOKEN)
        assert res.status_code == 200, (n, res.text)
    blocked = sri.post("/api/text", json=SPOKEN)
    assert blocked.status_code == 402
    assert blocked.json()["kind"] == "voice_note" and blocked.json()["used"] == 30
    typed = {k: v for k, v in SPOKEN.items() if k != "source"}
    for _ in range(3):
        assert sri.post("/api/text", json=typed).status_code == 200
    talk = sri.post("/api/talk/start", json={}).json()
    spoken_turn = sri.post("/api/talk/turn", json={"session_id": talk["session_id"],
                                                   "text": "2BHK Kondapur", "language_code": "te-IN"})
    assert spoken_turn.status_code == 402
    assert sri.get("/api/billing/me").json()["usage"]["voice_note"] == {"used": 30, "limit": 30}
    world.now = datetime(2027, 1, 1, 0, 5)  # a new month
    assert sri.post("/api/text", json=SPOKEN).status_code == 200
    assert sri.get("/api/billing/me").json()["usage"]["voice_note"] == {"used": 1, "limit": 30}


def test_17b_no_session_is_demo_pro_and_never_limited(world) -> None:
    web = world.web()
    for _ in range(32):
        assert web.post("/api/text", json=SPOKEN).status_code == 200


# ---------------------------------------------------------------- 18


def test_18a_trial_ends_to_free_on_read(world) -> None:
    kiran, _, _ = world.signup()
    p = plan(kiran)
    assert p["plan"] == "pro" and p["trial"] is True and p["trial_days_left"] == 14
    world.later(days=14, minutes=1)
    assert plan(kiran)["plan"] == "free"
    assert plan(kiran)["fee_pct"] == 10


def test_18b_paid_plan_expires_to_free(world) -> None:
    sri = world.web("B02")
    buy(sri, "pro", "month")
    assert plan(sri)["plan"] == "pro"
    world.later(days=29)
    assert plan(sri)["plan"] == "pro"
    world.later(days=2)
    assert plan(sri)["plan"] == "free"


def test_18c_cancel_keeps_the_plan_until_its_end(world) -> None:
    sri = world.web("B02")
    buy(sri, "pro", "month")
    after = sri.post("/api/billing/cancel").json()
    assert after["plan"] == "pro" and after["cancelled"] is True
    world.later(days=29)
    assert plan(sri)["plan"] == "pro"
    world.later(days=2)
    assert plan(sri)["plan"] == "free"
    world.later(days=1)
    assert plan(sri)["plan"] == "free"  # stays free: nothing renews a cancelled plan


# ---------------------------------------------------------------- 19


def test_19a_sandbox_double_confirm_one_activation_one_invoice(world) -> None:
    sri = world.web("B02")
    ck = sri.post("/api/billing/checkout", json={"plan": "pro", "period": "month"}).json()
    assert ck["sandbox"] is True and ck["total_paise"] == 49_900 + 8_982
    first = sri.post(f"/api/billing/checkout/{ck['id']}/confirm", json={})
    second = sri.post(f"/api/billing/checkout/{ck['id']}/confirm", json={})
    assert first.status_code == 200 and second.status_code == 409
    assert len(sri.get("/api/billing/me").json()["invoices"]) == 1
    assert plan(sri)["until"] == "2027-01-10T10:00:00"


def test_19b_two_confirms_at_the_same_moment_make_one_invoice(world) -> None:
    sri = world.web("B02")
    ck = sri.post("/api/billing/checkout", json={"plan": "pro", "period": "month"}).json()
    start = threading.Barrier(2)
    codes: list[int] = []

    def tap() -> None:
        web = world.web("B02")
        start.wait()
        codes.append(web.post(f"/api/billing/checkout/{ck['id']}/confirm", json={}).status_code)

    threads = [threading.Thread(target=tap) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(codes) == [200, 409]
    assert world.rows("SELECT COUNT(*) FROM invoices") == [(1,)]


class FakeRazorpay:
    def __init__(self) -> None:
        self.n = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        if request.url.path == "/v1/orders":
            self.n += 1
            return httpx.Response(200, json={"id": f"order_T{self.n:03d}", "amount": body["amount"]})
        return httpx.Response(400, json={"error": {"description": "Route not enabled"}})


@pytest.fixture
def rzp(monkeypatch: pytest.MonkeyPatch) -> FakeRazorpay:
    fake = FakeRazorpay()
    monkeypatch.setattr(payments, "_TRANSPORT", httpx.MockTransport(fake))
    monkeypatch.setenv("RAZORPAY_KEY_ID", KEY_ID)
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", KEY_SECRET)
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", HOOK_SECRET)
    return fake


def _sig(secret: str, text: bytes) -> str:
    return hmac.new(secret.encode(), text, hashlib.sha256).hexdigest()


def _hook(web, order_id: str, payment_id: str, amount: int, event_id: str, secret: str = HOOK_SECRET):
    raw = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": payment_id, "order_id": order_id, "amount": amount, "status": "captured",
        "method": "upi"}}}}).encode()
    return web.post("/api/payments/razorpay/webhook", content=raw, headers={
        "x-razorpay-signature": _sig(secret, raw), "x-razorpay-event-id": event_id,
        "content-type": "application/json"})


def test_19c_confirm_then_webhook_then_replay_activate_once(world, rzp) -> None:
    sri = world.web("B02")
    ck = sri.post("/api/billing/checkout", json={"plan": "pro", "period": "month"}).json()
    order = ck["provider_ref"]
    assert order == "order_T001"
    good = _sig(KEY_SECRET, f"{order}|pay_1".encode())
    res = sri.post("/api/payments/razorpay/confirm", json={
        "razorpay_order_id": order, "razorpay_payment_id": "pay_1", "razorpay_signature": good})
    assert res.status_code == 200 and res.json()["already"] is False
    until = plan(sri)["until"]
    hook = _hook(world.web(), order, "pay_1", ck["total_paise"], "evt_1")
    assert hook.status_code == 200 and hook.json()["done"]["already"] is True
    replay = _hook(world.web(), order, "pay_1", ck["total_paise"], "evt_1")
    assert replay.json() == {"ok": True, "duplicate": True}
    again = sri.post("/api/payments/razorpay/confirm", json={
        "razorpay_order_id": order, "razorpay_payment_id": "pay_1", "razorpay_signature": good})
    assert again.status_code == 200 and again.json()["already"] is True
    assert world.rows("SELECT COUNT(*) FROM invoices") == [(1,)]
    assert plan(sri)["until"] == until


def test_19d_bad_signatures_change_nothing(world, rzp) -> None:
    sri = world.web("B02")
    ck = sri.post("/api/billing/checkout", json={"plan": "pro", "period": "month"}).json()
    bad = sri.post("/api/payments/razorpay/confirm", json={
        "razorpay_order_id": ck["provider_ref"], "razorpay_payment_id": "pay_1",
        "razorpay_signature": "0" * 64})
    assert bad.status_code == 400
    forged = _hook(world.web(), ck["provider_ref"], "pay_1", ck["total_paise"], "evt_9", secret="wrong")
    assert forged.status_code == 400
    sandbox_way = sri.post(f"/api/billing/checkout/{ck['id']}/confirm", json={"payment_id": "pay_1",
                                                                              "signature": "abc"})
    assert sandbox_way.status_code == 400
    assert plan(sri)["plan"] == "free"
    assert world.rows("SELECT status FROM checkouts") == [("created",)]
    assert world.rows("SELECT COUNT(*) FROM invoices") == [(0,)]
    assert world.rows("SELECT COUNT(*) FROM payment_events") == [(0,)]


# ---------------------------------------------------------------- 20


def test_20_team_cap_removal_and_outsiders(world) -> None:
    sri = world.web("B02")
    ravi = world.web("B01")
    assert sri.post("/api/team", json={"name": "Sri Team"}).status_code == 402  # free plan
    buy(sri, "team", "month")
    assert sri.post("/api/team", json={"name": "Sri Team"}).status_code == 201
    member, member_id, member_phone = world.signup("Mohan Realty")
    invites = [sri.post("/api/team/invite", json={"phone": member_phone}).json()]
    for phone in ("9123400001", "9123400002", "9123400003"):
        res = sri.post("/api/team/invite", json={"phone": phone})
        assert res.status_code == 201, res.text
    sixth = sri.post("/api/team/invite", json={"phone": "9123400004"})
    assert sixth.status_code == 409 and "5" in sixth.json()["error"]
    assert ravi.post(f"/api/team/join/{invites[0]['invite_id']}").status_code == 403  # not his number
    assert member.post(f"/api/team/join/{invites[0]['invite_id']}").status_code == 200
    seen = member.get("/api/team/listings")
    assert seen.status_code == 200 and {L["id"] for L in seen.json()} >= {"LB01", "LB02"}
    assert not TEN_DIGITS.search(json.dumps(seen.json()))
    assert all("Anand" not in (L.get("owner_name") or "") for L in seen.json())
    assert ravi.get("/api/team/listings").status_code == 403
    assert member.delete(f"/api/team/members/{member_id}").status_code == 403  # owner only
    assert sri.delete(f"/api/team/members/{member_id}").status_code == 200
    assert member.get("/api/team/listings").status_code == 403
    assert member.get("/api/team").json() == {"team": None}
    assert sri.delete("/api/team/members/B02").status_code == 400
