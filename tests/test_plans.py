"""F09B: plans (Free / Pro / Team), limits (402), sandbox billing, invoices, fee by plan, teams."""

import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import deals, entitlements, pipeline, plans, store
from app.main import app

NOW = datetime(2026, 12, 10, 9, 30)
LISTING_TEXT = "2BHK for rent in Kondapur, rent 25000, semi furnished"


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today + now."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET",
                 "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: NOW.date())
    monkeypatch.setattr(deals, "now", lambda: NOW)
    monkeypatch.setattr(entitlements, "now", lambda: NOW)


def broker(broker_id: str) -> TestClient:
    """A client logged in as a demo broker (own cookie jar)."""
    web = TestClient(app)
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200
    return web


def signup(phone: str, name: str = "Test Broker (sample)") -> TestClient:
    web = TestClient(app)
    res = web.post("/api/auth/signup", json={"name": name, "phone": phone, "pin": "4826"})
    assert res.status_code == 201, res.text
    return web


def plan(web: TestClient) -> dict:
    return web.get("/api/billing/me").json()["plan"]


def speak(web: TestClient, kind: str = "requirement", source: str | None = "speech"):
    body = {"text": "Need 2BHK in Kondapur, budget 30000", "kind": kind}
    if source:
        body["source"] = source
    return web.post("/api/text", json=body)


def assert_402(res, kind: str, used: int, limit: int) -> None:
    assert res.status_code == 402, res.text
    body = res.json()
    assert body["error"] == "plan limit" and body["kind"] == kind and body["upgrade_to"] == "pro"
    assert (body["used"], body["limit"]) == (used, limit)
    assert set(body["say"]) == {"en", "te", "hi", "kn"} and f"({used}/{limit})" in body["say"]["te"]


# ---------------------------------------------------------------- plans + defaults


def test_plan_table_lives_in_one_file() -> None:
    table = {p["id"]: p for p in TestClient(app).get("/api/plans").json()["plans"]}
    assert table["free"]["limits"] == {"voice_note": 30, "active_listing": 25, "network_request": 1}
    assert table["pro"]["price"] == {"month": 499, "year": 4999} and table["pro"]["fee_pct"] == 7
    assert table["team"]["price_paise"]["month"] == 199_900 and table["team"]["max_members"] == 5
    assert table["free"]["fee_pct"] == 10 and table["team"]["fee_pct"] == 5


def test_no_session_is_b01_pro_and_never_blocked() -> None:
    web = TestClient(app)
    me = web.get("/api/billing/me").json()
    assert me["plan"]["plan"] == "pro" and me["sandbox"] is True
    entitlements.record("B01", "voice_note", 500)
    assert speak(web).status_code == 200


def test_demo_plans_b01_pro_founding_b02_free() -> None:
    ravi = plan(broker("B01"))
    assert ravi["plan"] == "pro" and ravi["coupon"] == "FOUNDING299" and ravi["period"] == "month"
    assert ravi["until"].startswith((NOW + timedelta(days=30)).date().isoformat())
    assert plan(broker("B02"))["plan"] == "free"


# ---------------------------------------------------------------- limits


def test_free_blocked_at_31st_voice_note_and_typed_never_counts() -> None:
    sri = broker("B02")
    entitlements.record("B02", "voice_note", 29)
    assert speak(sri).status_code == 200                       # the 30th
    assert_402(speak(sri), "voice_note", 30, 30)               # the 31st
    assert speak(sri, source=None).status_code == 200          # typed: fine, not counted
    assert speak(sri, source="typed").status_code == 200
    usage = sri.get("/api/billing/me").json()["usage"]
    assert usage["voice_note"] == {"used": 30, "limit": 30}
    started = sri.post("/api/talk/start", json={"kind": "listing"}).json()
    spoken = sri.post("/api/talk/turn", json={"session_id": started["session_id"],
                                              "text": "2BHK Kondapur", "source": "speech"})
    assert_402(spoken, "voice_note", 30, 30)
    typed = sri.post("/api/talk/turn", json={"session_id": started["session_id"],
                                             "text": "2BHK Kondapur"})
    assert typed.status_code == 200


def test_samples_never_count_as_voice_notes() -> None:
    sri = broker("B02")
    entitlements.record("B02", "voice_note", 30)
    assert sri.post("/api/samples/s1/run").status_code == 200
    assert sri.get("/api/billing/me").json()["usage"]["voice_note"]["used"] == 30


def test_free_26th_active_listing_blocked_closing_one_frees_a_slot() -> None:
    sri = broker("B02")
    have = len([L for L in store.list_listings("B02") if L["status"] == "active"])
    for n in range(25 - have):
        store.save_listing({"deal": "rent", "bhk": 2, "locality": "Kondapur", "rent": 20000 + n},
                           {"source": "test"}, broker_id="B02")
    assert_402(sri.post("/api/text", json={"text": LISTING_TEXT, "kind": "listing"}),
               "active_listing", 25, 25)
    assert len(store.list_listings("B02")) == 25                     # nothing deleted
    closed = sri.post("/api/command", json={"text": "LB01 rented"})
    assert closed.status_code == 200, closed.text
    assert sri.post("/api/text", json={"text": LISTING_TEXT, "kind": "listing"}).status_code == 200


def test_free_second_network_request_402_pro_never_blocked() -> None:
    sri, ravi = broker("B02"), broker("B01")
    first = sri.post("/api/network/request", json={"opp_id": "op_nonsense"})
    assert first.status_code == 404                                  # not blocked: no such match
    entitlements.record("B02", "network_request")                    # this month's 1 is used
    assert_402(sri.post("/api/network/request", json={"opp_id": "op_nonsense"}),
               "network_request", 1, 1)
    entitlements.record("B01", "network_request", 40)
    card = next(c for c in ravi.get("/api/network/opportunities").json()
                if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")
    assert ravi.post("/api/network/request", json={"opp_id": card["opp_id"]}).status_code == 201


# ---------------------------------------------------------------- checkout + invoices


def checkout(web: TestClient, plan_key: str = "pro", period: str = "month", coupon=None):
    body = {"plan": plan_key, "period": period}
    if coupon:
        body["coupon"] = coupon
    return web.post("/api/billing/checkout", json=body)


def test_checkout_math_and_founding_coupon_only_on_monthly_pro() -> None:
    sri = broker("B02")
    ck = checkout(sri).json()
    assert (ck["amount_paise"], ck["gst_paise"], ck["total_paise"]) == (49_900, 8_982, 58_882)
    assert ck["total"] == "₹588.82" and ck["provider"] == "sandbox" and ck["pay_url"] == "#/pay/CK001"
    assert ck["sandbox_note"] == "SANDBOX · no real money moves"
    yearly = checkout(sri, period="year").json()
    assert yearly["total_paise"] == 499_900 + 89_982
    founding = checkout(sri, coupon="founding299").json()
    assert (founding["amount_paise"], founding["total_paise"]) == (29_900, 35_282)
    assert checkout(sri, period="year", coupon="FOUNDING299").status_code == 400
    assert checkout(sri, plan_key="team", coupon="FOUNDING299").status_code == 400
    assert checkout(sri, coupon="FREEMONEY").status_code == 400
    assert checkout(sri, plan_key="free").status_code == 400
    assert all(isinstance(v, int) for v in (ck["amount_paise"], ck["gst_paise"], ck["total_paise"]))


def test_sandbox_confirm_activates_pro_and_writes_one_invoice() -> None:
    sri, ravi = broker("B02"), broker("B01")
    ck = checkout(sri).json()
    paid = sri.post(f"/api/billing/checkout/{ck['id']}/confirm")
    assert paid.status_code == 200, paid.text
    assert paid.json()["invoice_id"] == "INV-2026-0001"
    assert sri.post(f"/api/billing/checkout/{ck['id']}/confirm").status_code == 409
    me = sri.get("/api/billing/me").json()
    assert me["plan"]["plan"] == "pro" and me["plan"]["period"] == "month"
    assert me["plan"]["until"].startswith((NOW + timedelta(days=30)).date().isoformat())
    assert len(me["invoices"]) == 1 and me["invoices"][0]["total_paise"] == 58_882
    page = sri.get("/api/billing/invoices/INV-2026-0001")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "SANDBOX" in page.text and "Cheeti (pilot)" in page.text and "₹588.82" in page.text
    assert "applied for" in page.text
    assert ravi.get("/api/billing/invoices/INV-2026-0001").status_code == 404
    assert ravi.post(f"/api/billing/checkout/{ck['id']}/confirm").status_code == 404
    entitlements.record("B02", "voice_note", 100)
    assert speak(sri).status_code == 200                              # Pro: no voice-note cap


def test_expired_plan_falls_back_to_free_on_read(monkeypatch: pytest.MonkeyPatch) -> None:
    ravi = broker("B01")
    assert plan(ravi)["plan"] == "pro"
    monkeypatch.setattr(entitlements, "now", lambda: NOW + timedelta(days=31))
    after = plan(ravi)
    assert after["plan"] == "free" and after["coupon"] == "FOUNDING299"   # coupon is for life
    with store.connect(write=False) as conn:
        assert conn.execute("SELECT plan FROM brokers WHERE id = 'B01'").fetchone()[0] == "free"
    assert TestClient(app).get("/api/billing/me").json()["plan"]["plan"] == "pro"  # no session


def test_cancel_keeps_plan_until_the_end() -> None:
    ravi = broker("B01")
    out = ravi.post("/api/billing/cancel").json()
    assert out["plan"] == "pro" and out["cancelled"] is True


def test_signup_gets_14_day_pro_trial(monkeypatch: pytest.MonkeyPatch) -> None:
    web = signup("9876500011")
    mine = plan(web)
    assert mine["plan"] == "pro" and mine["trial"] is True and mine["trial_days_left"] == 14
    assert mine["label"] == "Pro trial"
    monkeypatch.setattr(entitlements, "now", lambda: NOW + timedelta(days=15))
    assert plan(web)["plan"] == "free"


def test_demo_reset_puts_the_demo_plan_back() -> None:
    sri = broker("B02")
    ck = checkout(sri).json()
    sri.post(f"/api/billing/checkout/{ck['id']}/confirm")
    assert plan(sri)["plan"] == "pro"
    assert sri.post("/api/demo/reset").status_code == 200
    assert plan(sri)["plan"] == "free" and sri.get("/api/billing/me").json()["invoices"] == []


# ---------------------------------------------------------------- network fee by plan


def test_network_fee_follows_each_sides_plan() -> None:
    ravi, sri = broker("B01"), broker("B02")
    card = next(c for c in ravi.get("/api/network/opportunities").json()
                if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")
    intro = ravi.post("/api/network/request", json={"opp_id": card["opp_id"]}).json()["intro_id"]
    assert sri.post(f"/api/network/requests/{intro}/accept", json={}).status_code == 200
    mine, theirs = ravi.get("/api/network/active").json()[0], sri.get("/api/network/active").json()[0]
    assert mine["fee_note"] == "Cheeti fee: 7% of your share, only when a network deal closes (Pro)"
    assert theirs["fee_note"].startswith("Cheeti fee: 10% of your share")
    assert mine["fee"]["line"] == "Your share ₹14,500 · Cheeti fee ₹1,015 · You get ₹13,485 (estimate)"
    assert theirs["fee"]["line"] == "Your share ₹14,500 · Cheeti fee ₹1,450 · You get ₹13,050 (estimate)"
    assert mine["fee"]["fee_paise"] == 101_500 and theirs["fee"]["net_paise"] == 1_305_000
    sri_deal = next(d for d in sri.get("/api/deals").json() if d.get("network"))
    assert sri_deal["network"]["fee"]["pct"] == 10


def test_inr_uses_indian_grouping() -> None:
    assert plans.inr(58_882) == "₹588.82" and plans.inr(1_234_567_00) == "₹12,34,567"
    assert plans.inr(100_000) == "₹1,000" and plans.inr(0) == "₹0"


# ---------------------------------------------------------------- team


def test_team_invite_join_dashboard_and_limits() -> None:
    ravi, sri = broker("B01"), broker("B02")
    assert ravi.post("/api/team", json={"name": "Ravi & Co"}).status_code == 402  # Pro, not Team
    ck = checkout(ravi, plan_key="team").json()
    assert ck["total_paise"] == 199_900 + 35_982
    assert ravi.post(f"/api/billing/checkout/{ck['id']}/confirm").status_code == 200
    made = ravi.post("/api/team", json={"name": "Ravi & Co"})
    assert made.status_code == 201, made.text
    phones = [f"98765000{n:02d}" for n in range(21, 26)]
    members = []
    for phone in phones[:4]:
        web = signup(phone)
        inv = ravi.post("/api/team/invite", json={"phone": phone})
        assert inv.status_code == 201, inv.text
        assert phone not in inv.text and inv.json()["phone_masked"].startswith("98")
        assert web.post(f"/api/team/join/{inv.json()['invite_id']}").status_code == 200
        members.append(web)
    with store.connect(write=False) as conn:
        assert phones[0] not in json.dumps(conn.execute("SELECT * FROM team_invites").fetchall())
    assert ravi.post("/api/team/invite", json={"phone": phones[4]}).status_code == 409  # 6th
    assert plan(members[0])["plan"] == "team" and plan(members[0])["fee_pct"] == 5
    team = ravi.get("/api/team").json()
    assert len(team["members"]) == 5 and team["team"]["is_owner"] is True
    expected = sum(deals.money_summary(m["id"])["pipeline_expected"] for m in team["members"])
    assert team["dashboard"]["pipeline_expected"] == expected > 0
    assert sum(team["dashboard"]["deals_by_stage"].values()) == 3       # Ravi's 3 demo deals
    seen = members[0].get("/api/team/listings")
    assert seen.status_code == 200
    ids = {L["id"] for L in seen.json()}
    assert "L01" in ids and all("•••" in (L["owner_name"] or "•••") for L in seen.json())
    assert sri.get("/api/team/listings").status_code == 403             # not a member
    member_id = team["members"][1]["id"]
    assert members[0].delete(f"/api/team/members/{member_id}").status_code == 403  # not owner
    assert ravi.delete(f"/api/team/members/{member_id}").status_code == 200
    assert len(ravi.get("/api/team").json()["members"]) == 4


def test_join_needs_the_invited_phone() -> None:
    ravi = broker("B01")
    ck = checkout(ravi, plan_key="team").json()
    ravi.post(f"/api/billing/checkout/{ck['id']}/confirm")
    ravi.post("/api/team", json={"name": "Ravi & Co"})
    inv = ravi.post("/api/team/invite", json={"phone": "9876500031"}).json()
    other = signup("9876500032")
    assert other.post(f"/api/team/join/{inv['invite_id']}").status_code == 403
    assert TestClient(app).post(f"/api/team/join/{inv['invite_id']}").status_code == 401


def test_razorpay_keys_switch_to_real_razorpay_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    """F09D replaced the F09B stub (which kept keys on the sandbox): keys -> a real Razorpay
    order (HTTP mocked here), no keys -> sandbox exactly as before."""
    import httpx
    from app import payments
    monkeypatch.setattr(payments, "_TRANSPORT", httpx.MockTransport(
        lambda req: httpx.Response(200, json={"id": "order_TEST123", "status": "created"})))
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_dummy")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "dummy_secret")
    assert payments.provider() == payments.RAZORPAY
    web = broker("B02")
    res = checkout(web)
    assert res.status_code == 201, res.text
    assert res.json()["provider"] == "razorpay" and res.json()["razorpay"]["order_id"] == "order_TEST123"
    monkeypatch.delenv("RAZORPAY_KEY_ID")
    assert payments.provider() == payments.SANDBOX