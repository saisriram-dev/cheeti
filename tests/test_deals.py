"""F08: deals + money (commission estimates, from-match, voice deal updates, demo deals, privacy)."""

import json
import re
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app import deals, pipeline
from app.main import app

NOW = datetime(2026, 12, 10, 9, 30)
TEN_DIGITS = re.compile(r"\d{10}")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today + now (Thu 10 Dec 2026, 9:30 AM)."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: NOW.date())
    monkeypatch.setattr(deals, "now", lambda: NOW)


@pytest.fixture
def web() -> TestClient:
    """A fresh client per test, so cookies never leak between tests."""
    return TestClient(app)


def all_deals(web: TestClient, **params) -> list[dict]:
    res = web.get("/api/deals", params=params)
    assert res.status_code == 200, res.text
    return res.json()


def by_client(web: TestClient, client_id: str) -> dict:
    return next(d for d in all_deals(web) if d["client_id"] == client_id)


def command(web: TestClient, text: str) -> dict:
    res = web.post("/api/command", json={"text": text})
    assert res.status_code == 200, res.text
    return res.json()


def money(web: TestClient) -> dict:
    res = web.get("/api/money")
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------- demo deals + money


def test_demo_deals_relative_to_today(web: TestClient) -> None:
    got = {d["client_id"]: d for d in all_deals(web)}
    assert set(got) == {"C01", "C02", "C05"}
    priya, rahul, sneha = got["C01"], got["C02"], got["C05"]
    assert (priya["listing_id"], priya["stage"], priya["commission_expected"]) == ("L01", "visit", 27000)
    assert priya["next_action_at"] == "2026-12-10T17:00"
    assert (rahul["listing_id"], rahul["stage"], rahul["next_action_at"]) == ("L04", "sent", None)
    assert rahul["commission_expected"] == 29000
    assert deals.stage_at(rahul, "sent") == datetime(2026, 12, 8, 9, 30)
    assert (sneha["listing_id"], sneha["stage"], sneha["commission_earned"]) == ("L06", "closed", 48000)
    assert priya["client"]["name"] == "Priya (sample)" and priya["listing"]["title"].startswith("Kondapur")


def test_money_totals_with_demo_deals(web: TestClient) -> None:
    m = money(web)
    assert m["pipeline_expected"] == 27000 + 29000
    assert m["earned_this_month"] == 48000
    assert m["by_stage"] == {"new": 0, "sent": 1, "visit": 1, "negotiating": 0, "closed": 1, "lost": 0}
    assert [d["client_id"] for d in m["needs_reply"]] == ["C02"]
    assert [d["client_id"] for d in m["today"]] == ["C01"]


def test_needs_reply_only_after_24_hours(web: TestClient) -> None:
    web.post("/api/deals/from-match", json={"listing_id": "L02", "client_id": "C03"})
    assert [d["client_id"] for d in money(web)["needs_reply"]] == ["C02"]   # C03 sent just now
    rahul = by_client(web, "C02")
    web.patch(f"/api/deals/{rahul['id']}", json={"next_action_at": "2026-12-11T10:00"})
    assert money(web)["needs_reply"] == []                                  # a next action is set


def test_filters_and_bad_stage(web: TestClient) -> None:
    assert [d["client_id"] for d in all_deals(web, stage="visit")] == ["C01"]
    assert [d["client_id"] for d in all_deals(web, listing_id="L04")] == ["C02"]
    assert [d["listing_id"] for d in all_deals(web, client_id="C05")] == ["L06"]
    assert web.get("/api/deals", params={"stage": "maybe"}).status_code == 400


def test_brief_has_visits_and_money(web: TestClient) -> None:
    out = web.get("/api/brief", params={"today": "2026-12-10"}).json()
    assert out["stats"]["visits_today"] == 1 and out["stats"]["pipeline"] == 56000
    assert "1 visit today, ₹56,000 in pipeline." in out["text_en"]
    assert "Ivvala 1 visit, ₹56,000 pipeline lo undi." in out["text_te"]
    assert "Aaj 1 visit, ₹56,000 pipeline mein hai." in out["text_hi"]
    for key in ("text_en", "text_te", "text_hi"):
        assert len(out[key]) <= 220


# ---------------------------------------------------------------- estimates + API


def test_estimate_rent_sale_and_split() -> None:
    assert deals.estimate({"deal": "rent", "rent": 27000}) == 27000
    assert deals.estimate({"deal": "sale", "price": 9_500_000}) == 95000
    assert deals.estimate({"deal": "rent", "rent": 30000}, split_pct=50) == 15000
    assert deals.estimate({"deal": "sale", "price": 9_500_000}, split_pct=50) == 47500
    assert deals.estimate({"deal": "rent", "rent": None}) is None


def test_new_deal_estimates_by_api(web: TestClient) -> None:
    rent = web.post("/api/deals", json={"listing_id": "L02", "client_id": "C03"})
    assert rent.status_code == 201
    assert rent.json()["commission_expected"] == 30000 and rent.json()["estimate"] == 30000
    sale = web.post("/api/deals", json={"listing_id": "L08", "client_id": "C06", "split_pct": 50})
    assert sale.json()["commission_expected"] == 47500 and sale.json()["stage"] == "new"
    edited = web.patch(f"/api/deals/{sale.json()['id']}", json={"commission_expected": "60k"})
    assert edited.json()["commission_expected"] == 60000 and edited.json()["estimate"] == 47500
    assert web.post("/api/deals", json={"listing_id": "L99"}).status_code == 404


def test_from_match_is_idempotent(web: TestClient) -> None:
    first = web.post("/api/deals/from-match", json={"listing_id": "L02", "client_id": "C01"})
    assert first.status_code == 201
    deal = first.json()
    assert deal["created"] is True and deal["stage"] == "sent" and deal["commission_expected"] == 30000
    again = web.post("/api/deals/from-match", json={"listing_id": "l02", "client_id": "c01"})
    assert again.status_code == 200 and again.json()["created"] is False
    assert again.json()["id"] == deal["id"]
    assert len(all_deals(web, listing_id="L02")) == 1
    # an existing deal further along keeps its stage
    priya = web.post("/api/deals/from-match", json={"listing_id": "L01", "client_id": "C01"}).json()
    assert priya["created"] is False and priya["stage"] == "visit"


def test_from_match_moves_a_new_deal_to_sent(web: TestClient) -> None:
    new = web.post("/api/deals", json={"listing_id": "L03", "client_id": "C09"}).json()
    moved = web.post("/api/deals/from-match", json={"listing_id": "L03", "client_id": "C09"}).json()
    assert moved["id"] == new["id"] and moved["stage"] == "sent" and moved["created"] is False
    assert [h["to"] for h in moved["history"]] == ["new", "sent"]


def test_patch_closed_defaults_earned_and_keeps_history(web: TestClient) -> None:
    rahul = by_client(web, "C02")
    out = web.patch(f"/api/deals/{rahul['id']}", json={"stage": "closed"}).json()
    assert out["commission_earned"] == 29000 and out["next_action_at"] is None
    assert out["history"][-1] == {"at": "2026-12-10T09:30", "from": "sent", "to": "closed"}
    assert money(web)["earned_this_month"] == 48000 + 29000
    assert web.patch(f"/api/deals/{rahul['id']}", json={"stage": "won"}).status_code == 400
    assert web.patch(f"/api/deals/{rahul['id']}", json={"next_action_at": "soon"}).status_code == 400
    assert web.patch("/api/deals/D999", json={"stage": "lost"}).status_code == 404


# ---------------------------------------------------------------- voice deal updates

VISITS = [("Priya visit tomorrow 11 am", "en"), ("Priya ki visit repu 11 ki", "te-en"),
          ("Priya ka visit kal 11 baje", "hi-en")]
CLOSES = [("Priya deal closed, commission 28 thousand", "en", 28000),
          ("Priya deal ayipoyindi", "te-en", 27000), ("Priya ki deal ho gayi", "hi-en", 27000)]
LOSTS = [("Rahul not interested", "en"), ("Rahul vaddu annadu", "te-en"),
         ("Rahul ko nahi chahiye", "hi-en")]
SAY_KEY = {"en": "en", "te-en": "te", "hi-en": "hi"}


@pytest.mark.parametrize("text,language", VISITS)
def test_voice_visit(web: TestClient, text: str, language: str) -> None:
    out = command(web, text)
    assert out["kind"] == "deal" and out["action"] == "deal_visit" and out["language"] == language
    assert out["deal"]["client_id"] == "C01" and out["deal"]["stage"] == "visit"
    assert out["deal"]["next_action_at"] == "2026-12-11T11:00"
    assert "Priya" in out["say"][SAY_KEY[language]]
    assert by_client(web, "C01")["next_action_at"] == "2026-12-11T11:00"


@pytest.mark.parametrize("text,language,earned", CLOSES)
def test_voice_closed(web: TestClient, text: str, language: str, earned: int) -> None:
    out = command(web, text)
    assert out["action"] == "deal_closed" and out["language"] == language
    assert out["deal"]["stage"] == "closed" and out["deal"]["commission_earned"] == earned
    assert f"₹{earned:,}" in out["say"][SAY_KEY[language]]
    assert money(web)["earned_this_month"] == 48000 + earned


@pytest.mark.parametrize("text,language", LOSTS)
def test_voice_lost(web: TestClient, text: str, language: str) -> None:
    out = command(web, text)
    assert out["action"] == "deal_lost" and out["language"] == language
    assert out["deal"]["client_id"] == "C02" and out["deal"]["stage"] == "lost"
    assert money(web)["pipeline_expected"] == 27000


def test_voice_visit_times() -> None:
    assert deals._when("visit today 4", NOW)[0] == "2026-12-10T16:00"
    assert deals._when("visit 2BHK saturday 10.30 am", NOW)[0] == "2026-12-12T10:30"
    assert deals._when("visit kal sham 6 baje", NOW)[0] == "2026-12-11T18:00"
    assert deals._when("visit at 8", NOW)[0] == "2026-12-11T08:00"     # 8 AM already passed today


def test_two_clients_same_first_name_asks(web: TestClient) -> None:
    res = web.post("/api/clients", json={"name": "Priya Reddy", "deal": "rent", "bhk": [2],
                                         "localities": ["Kondapur"], "budget": 28000})
    assert res.status_code == 201
    out = command(web, "Priya visit tomorrow 11 am")
    assert out["action"] == "ask" and len(out["options"]) == 2
    assert {o["id"] for o in out["options"]} == {"C01", res.json()["id"]}
    picked = command(web, "C01 Priya visit tomorrow 11 am")
    assert picked["action"] == "deal_visit" and picked["deal"]["client_id"] == "C01"


def test_client_without_deal_and_listing_commands_still_work(web: TestClient) -> None:
    out = command(web, "Meena visit tomorrow 5 pm")
    assert out["action"] == "not_found" and out["kind"] == "deal"
    made = command(web, "Meena visit L01 tomorrow 5 pm")
    assert made["action"] == "deal_visit" and made["deal"]["listing_id"] == "L01"
    assert made["deal"]["next_action_at"] == "2026-12-11T17:00"
    assert command(web, "Kondapur 2BHK rented out")["action"] in ("closed", "ask")
    assert command(web, "L06 available again")["action"] == "reopened"


# ---------------------------------------------------------------- reset + privacy


def test_demo_reset_recreates_deals(web: TestClient) -> None:
    assert web.post("/api/auth/demo", json={"broker_id": "B01"}).status_code == 200
    command(web, "Rahul not interested")
    web.post("/api/deals/from-match", json={"listing_id": "L02", "client_id": "C03"})
    assert len(all_deals(web)) == 4
    assert web.post("/api/demo/reset").status_code == 200
    got = {d["client_id"]: d["stage"] for d in all_deals(web)}
    assert got == {"C01": "visit", "C02": "sent", "C05": "closed"}
    assert money(web)["pipeline_expected"] == 56000


def test_b02_never_sees_b01_deals(web: TestClient) -> None:
    b01 = all_deals(web)
    assert web.post("/api/auth/demo", json={"broker_id": "B02"}).status_code == 200
    assert all_deals(web) == []
    m = money(web)
    assert m["pipeline_expected"] == 0 and m["earned_this_month"] == 0 and m["today"] == []
    deal_id = b01[0]["id"]
    assert web.get(f"/api/deals/{deal_id}").status_code == 404
    assert web.patch(f"/api/deals/{deal_id}", json={"stage": "lost"}).status_code == 404
    assert web.post("/api/deals/from-match",
                    json={"listing_id": "L01", "client_id": "C01"}).status_code == 404
    assert command(web, "Priya deal closed").get("kind") != "deal"   # B02 has no Priya
    mine = web.post("/api/deals/from-match", json={"listing_id": "LB01", "client_id": "CB01"})
    assert mine.status_code == 201
    other = TestClient(app)                       # B01 (no session) still has only its own 3
    assert {d["client_id"] for d in all_deals(other)} == {"C01", "C02", "C05"}
    assert other.get("/api/deals/D001").json()["stage"] == "visit"


def test_deal_responses_have_no_phone_numbers(web: TestClient) -> None:
    web.patch("/api/clients/C01", json={"phone": "9876543210"})
    for path in ("/api/deals", "/api/money", "/api/deals/D001"):
        raw = json.dumps(web.get(path).json(), ensure_ascii=False)
        assert not TEN_DIGITS.search(raw), path
    raw = json.dumps(command(web, "Priya visit tomorrow 11 am"), ensure_ascii=False)
    assert not TEN_DIGITS.search(raw)
