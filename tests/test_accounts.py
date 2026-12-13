"""F03: accounts (phone + PIN), sessions, demo brokers and per-broker data."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import auth, pipeline
from app.main import app

PHONE = "+91 98765-43210"
DIGITS = "9876543210"


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 12, 9))


@pytest.fixture
def web() -> TestClient:
    """A fresh client per test, so cookies never leak between tests."""
    return TestClient(app)


def signup(web: TestClient, phone: str = PHONE, pin: str = "4321") -> dict:
    res = web.post("/api/auth/signup", json={"name": "Test Broker", "phone": phone, "pin": pin,
                                             "city": "Hyderabad", "language": "te-en"})
    assert res.status_code == 201, res.text
    return res.json()


def demo(web: TestClient, broker_id: str) -> None:
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200


def listing_ids(web: TestClient) -> list[str]:
    return sorted(item["id"] for item in web.get("/api/listings").json())


def client_ids(web: TestClient) -> list[str]:
    return sorted(item["id"] for item in web.get("/api/clients").json())


# ---------------------------------------------------------------- accounts


def test_signup_then_me(web: TestClient) -> None:
    body = signup(web)
    assert body["id"] == "B101"
    cookie = web.cookies.get(auth.COOKIE)
    assert cookie and len(cookie) >= 40
    me = web.get("/api/me").json()
    assert me["id"] == "B101" and me["name"] == "Test Broker"
    assert me["via_default"] is False and me["is_demo"] is False
    assert me["demo_pin"] is None
    assert me["phone_masked"] == "98XXXXXX10"
    assert me["counts"] == {"listings": 0, "clients": 0}
    assert DIGITS not in json.dumps(me)


def test_signup_cookie_flags(web: TestClient) -> None:
    res = web.post("/api/auth/signup", json={"name": "A", "phone": PHONE, "pin": "4321"})
    header = res.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "path=/" in header
    assert "secure" not in header  # plain http in tests


def test_signup_same_phone_twice_is_409(web: TestClient) -> None:
    signup(web)
    res = TestClient(app).post("/api/auth/signup",
                               json={"name": "B", "phone": "9876543210", "pin": "1234"})
    assert res.status_code == 409


@pytest.mark.parametrize("phone,pin", [("12345", "1234"), ("5876543210", "1234"),
                                       (PHONE, "123"), (PHONE, "12a4"), (PHONE, "12345")])
def test_signup_rejects_bad_phone_or_pin(web: TestClient, phone: str, pin: str) -> None:
    res = web.post("/api/auth/signup", json={"name": "A", "phone": phone, "pin": pin})
    assert res.status_code == 400
    assert "error" in res.json()


def test_phone_stored_only_encrypted(web: TestClient) -> None:
    signup(web)
    with auth.connect() as conn:
        row = conn.execute("SELECT * FROM brokers WHERE id = 'B101'").fetchone()
    assert DIGITS not in json.dumps(dict(row))
    assert row["pin_hash"] != "4321"


def test_login_logout(web: TestClient) -> None:
    signup(web)
    web.post("/api/auth/logout")
    assert web.get("/api/me").json()["via_default"] is True
    res = web.post("/api/auth/login", json={"phone": DIGITS, "pin": "4321"})
    assert res.status_code == 200
    assert web.get("/api/me").json()["id"] == "B101"


def test_five_wrong_pins_lock_for_five_minutes(web: TestClient, monkeypatch) -> None:
    signup(web)
    clock = [1_000_000.0]
    monkeypatch.setattr(auth, "now", lambda: clock[0])
    other = TestClient(app)
    for _ in range(4):
        res = other.post("/api/auth/login", json={"phone": PHONE, "pin": "0000"})
        assert res.status_code == 401
        assert "Wrong PIN" in res.json()["error"]
    res = other.post("/api/auth/login", json={"phone": PHONE, "pin": "0000"})
    assert res.status_code == 423
    assert res.json()["error"].startswith("Locked for 5 minutes")
    # even the right PIN waits
    res = other.post("/api/auth/login", json={"phone": PHONE, "pin": "4321"})
    assert res.status_code == 423
    clock[0] += 61
    assert "4 minutes" in other.post("/api/auth/login",
                                     json={"phone": PHONE, "pin": "4321"}).json()["error"]
    clock[0] += 5 * 60
    assert other.post("/api/auth/login", json={"phone": PHONE, "pin": "4321"}).status_code == 200


def test_verify_pin_uses_same_lockout(web: TestClient) -> None:
    demo(web, "B02")
    assert web.post("/api/auth/verify-pin", json={"pin": "2222"}).json() == {"ok": True}
    for _ in range(4):
        assert web.post("/api/auth/verify-pin", json={"pin": "9999"}).status_code == 401
    assert web.post("/api/auth/verify-pin", json={"pin": "9999"}).status_code == 423
    assert web.post("/api/auth/verify-pin", json={"pin": "2222"}).status_code == 423


def test_session_expires_after_30_days(web: TestClient, monkeypatch) -> None:
    clock = [1_000_000.0]
    monkeypatch.setattr(auth, "now", lambda: clock[0])
    signup(web)
    assert web.get("/api/me").json()["via_default"] is False
    clock[0] += 31 * 24 * 3600
    assert web.get("/api/me").json()["via_default"] is True


def test_patch_me(web: TestClient) -> None:
    signup(web)
    res = web.patch("/api/me", json={"city": "Bengaluru", "language": "kn-en"})
    assert res.status_code == 200
    assert res.json()["city"] == "Bengaluru" and res.json()["name"] == "Test Broker"
    assert web.patch("/api/me", json={"language": "xx"}).status_code == 400
    assert TestClient(app).patch("/api/me", json={"name": "X"}).status_code == 401


# ---------------------------------------------------------------- demo brokers


def test_demo_brokers_list(web: TestClient) -> None:
    brokers = web.get("/api/demo/brokers").json()
    assert [(b["id"], b["demo_pin"]) for b in brokers] == [("B01", "1111"), ("B02", "2222"),
                                                           ("B03", "3333")]  # B03: F12
    assert all("(demo)" in b["name"] for b in brokers)


def test_no_cookie_acts_as_b01(web: TestClient) -> None:
    me = web.get("/api/me").json()
    assert me["id"] == "B01" and me["via_default"] is True and me["demo_pin"] == "1111"
    ids = listing_ids(web)
    assert "L01" in ids and not any(i.startswith("LB") for i in ids)
    assert len(client_ids(web)) == 12


def test_demo_b02_sees_only_its_data(web: TestClient) -> None:
    demo(web, "B02")
    assert web.get("/api/me").json()["id"] == "B02"
    assert listing_ids(web) == ["LB01", "LB02", "LB03"]
    assert client_ids(web) == ["CB01", "CB02"]


def test_unknown_demo_broker_is_404(web: TestClient) -> None:
    assert web.post("/api/auth/demo", json={"broker_id": "B999"}).status_code == 404


def test_b02_text_matches_only_b02_data(web: TestClient) -> None:
    demo(web, "B02")
    res = web.post("/api/text", json={"text": "need 3bhk in Nanakramguda budget 50 thousand",
                                      "kind": "requirement"}).json()
    assert [m["listing_id"] for m in res["matches"]] == ["LB02"]
    saved = web.post("/api/text", json={"text": "3bhk flat in Gachibowli rent 45 thousand "
                                                "full furnished car parking"}).json()
    assert saved["id"].startswith("L0")
    assert {m["client_id"] for m in saved["matches"]} <= {"CB01", "CB02"}
    assert saved["id"] in listing_ids(web)
    assert saved["id"] not in listing_ids(TestClient(app))  # B01 doesn't see it


def test_b02_cannot_touch_b01_listing(web: TestClient) -> None:
    demo(web, "B02")
    assert web.post("/api/listings/L01/amend", json={"text": "rent 1 thousand"}).status_code == 404
    assert web.post("/api/listings/L01/fix", json={"field": "rent", "value": 1}).status_code == 404
    assert web.post("/api/command", json={"text": "L01 rented out"}).json()["action"] == "not_found"


def test_brief_is_per_broker(web: TestClient) -> None:
    demo(web, "B02")
    stats = web.get("/api/brief", params={"today": "2026-12-09"}).json()["stats"]
    assert stats["active"] == 3


def test_reset_demo_restores_seeds(web: TestClient) -> None:
    demo(web, "B02")
    assert web.post("/api/command", json={"text": "Miyapur 2BHK sold"}).json()["action"] == "closed"
    assert web.delete("/api/clients/CB01").status_code == 200
    assert client_ids(web) == ["CB02"]
    assert web.post("/api/demo/reset").status_code == 200
    assert client_ids(web) == ["CB01", "CB02"]
    listings = {item["id"]: item for item in web.get("/api/listings").json()}
    assert sorted(listings) == ["LB01", "LB02", "LB03"]
    assert listings["LB03"]["status"] == "active"
    assert web.get("/api/me").json()["id"] == "B02"  # still logged in
    assert len(listing_ids(TestClient(app))) >= 8  # B01 untouched


def test_reset_refused_for_real_broker(web: TestClient) -> None:
    signup(web)
    assert web.post("/api/demo/reset").status_code == 403


# ---------------------------------------------------------------- clients


def test_client_phone_never_returned(web: TestClient) -> None:
    signup(web)
    body = {"name": "Kavya (sample)", "phone": "+91 98765 43210", "deal": "rent", "bhk": [2],
            "localities": ["kondapur"], "budget": "30k", "parking": "car", "tenant": "family",
            "move_in": "2026-12-20", "furnishing": None}
    res = web.post("/api/clients", json=body)
    assert res.status_code == 201
    saved = res.json()
    assert saved["phone_masked"] == "98XXXXXX10" and saved["localities"] == ["Kondapur"]
    assert saved["budget"] == 30000
    responses = [res.text, web.get("/api/clients").text,
                 web.get(f"/api/clients/{saved['id']}").text,
                 web.patch(f"/api/clients/{saved['id']}", json={"budget": 32000}).text,
                 web.get("/api/me").text]
    for text in responses:
        assert DIGITS not in text and "98765" not in text
    with auth.connect() as conn:
        row = conn.execute("SELECT * FROM clients WHERE id = ?", (saved["id"],)).fetchone()
    assert DIGITS not in json.dumps(dict(row))


def test_client_detail_has_matches(web: TestClient) -> None:
    demo(web, "B02")
    found = web.get("/api/clients/CB01").json()
    assert found["client"]["name"] == "Harish (sample)"
    assert found["client"]["phone_masked"] is None
    assert [m["listing_id"] for m in found["matches"]] == ["LB02"]


def test_client_from_requirement(web: TestClient) -> None:
    signup(web)
    result = web.post("/api/text", json={"text": "client Ramesh needs 2bhk in Kondapur "
                                                 "budget 30 thousand", "kind": "requirement"})
    req = result.json()["requirement"]
    saved = web.post("/api/clients", json={"from_requirement": req}).json()
    assert saved["name"] == "Ramesh" and saved["bhk"] == [2] and saved["budget"] == 30000
    assert saved["id"] == "C013"
    assert client_ids(web) == ["C013"]


def test_client_bad_input(web: TestClient) -> None:
    signup(web)
    assert web.post("/api/clients", json={"name": "", "bhk": [2]}).status_code == 400
    bad_area = {"name": "A", "localities": ["Atlantis"]}
    assert web.post("/api/clients", json=bad_area).status_code == 400
    assert web.post("/api/clients", json={"name": "A", "phone": "123"}).status_code == 400
    assert web.post("/api/clients", json={"name": "A", "deal": "lease"}).status_code == 400


def test_b02_gets_404_on_b01_client(web: TestClient) -> None:
    demo(web, "B02")
    assert web.get("/api/clients/C01").status_code == 404
    assert web.patch("/api/clients/C01", json={"budget": 1}).status_code == 404
    assert web.delete("/api/clients/C01").status_code == 404
    b01 = TestClient(app)
    assert b01.get("/api/clients/C01").json()["client"]["budget"] == 30000
