"""F06: Talk mode, a hands-free conversation that builds and saves one listing."""

import json
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import pipeline, store, talk
from app.main import app


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today, no leftover sessions."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 12, 10))
    talk.reset()


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def start(web: TestClient) -> str:
    res = web.post("/api/talk/start", json={"kind": "listing"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["state"] == "listening"
    assert body["say"] == {"te": "Cheppandi Anna, e property?", "hi": "Boliye, kaunsi property hai?",
                           "en": "Tell me about the property."}
    return body["session_id"]


def say(web: TestClient, sid: str, text: str) -> dict:
    res = web.post("/api/talk/turn", json={"session_id": sid, "text": text})
    assert res.status_code == 200, res.text
    return res.json()


def listing_count(broker_id: str = "B01") -> int:
    return len(store.list_listings(broker_id))


def test_telugu_conversation_saves_listing(web: TestClient) -> None:
    sid = start(web)
    before = listing_count()
    out = say(web, sid, "Kondapur lo 2BHK undi")
    assert (out["state"], out["asking"], out["language"]) == ("listening", "rent", "te-en")
    assert out["say"]["te"] == "Rent enta?" and out["result"] is None
    chips = {f["name"]: f for f in out["draft"]}
    assert chips["bhk"]["status"] == "green" and chips["rent"]["status"] == "yellow"

    out = say(web, sid, "iravai enimidi velu")
    assert out["asking"] == "extras"
    assert out["say"]["te"].startswith("Inka emaina?")
    assert {f["name"]: f["value"] for f in out["draft"]}["rent"] == 28000

    out = say(web, sid, "advance rendu nelalu, car parking undi")
    assert (out["state"], out["asking"]) == ("confirm", "confirm")
    assert out["say"]["te"].endswith("Save cheyyana?")
    assert out["say"]["en"].endswith("Shall I save it?")
    assert listing_count() == before  # nothing saved before "haan"

    out = say(web, sid, "haan")
    assert out["state"] == "saved"
    listing = out["result"]["listing"]
    assert (listing["rent"], listing["deposit"], listing["parking"]) == (28000, 56000, "car")
    assert (listing["bhk"], listing["locality"]) == (2, "Kondapur")
    assert out["result"]["source"] == "talk"
    assert out["say"]["te"].startswith("Saved!")
    assert listing_count() == before + 1


def test_cancel_saves_nothing(web: TestClient) -> None:
    sid = start(web)
    before = listing_count()
    say(web, sid, "Kondapur lo 2BHK undi")
    out = say(web, sid, "vaddu, aapu")
    assert out["state"] == "cancelled" and out["result"] is None
    assert listing_count() == before
    res = web.post("/api/talk/turn", json={"session_id": sid, "text": "haan"})
    assert res.status_code == 409


def test_no_then_amend_then_yes(web: TestClient) -> None:
    sid = start(web)
    say(web, sid, "Kondapur lo 2BHK undi")
    say(web, sid, "iravai enimidi velu")
    assert say(web, sid, "ledu")["asking"] == "confirm"
    out = say(web, sid, "kaadu")
    assert (out["state"], out["asking"], out["say"]["te"]) == ("listening", "change", "Emi marchali?")
    out = say(web, sid, "rent 27 thousand")
    assert out["asking"] == "confirm"
    out = say(web, sid, "avunu")
    assert out["state"] == "saved"
    listing = out["result"]["listing"]
    assert (listing["rent"], listing["bhk"], listing["locality"]) == (27000, 2, "Kondapur")


def test_english_conversation(web: TestClient) -> None:
    sid = start(web)
    out = say(web, sid, "2 BHK in Gachibowli")
    assert (out["asking"], out["language"], out["say"]["en"]) == ("rent", "en", "What's the rent?")
    out = say(web, sid, "forty thousand")
    assert out["asking"] == "extras"
    out = say(web, sid, "no")
    assert out["state"] == "confirm"
    out = say(web, sid, "yes")
    assert out["state"] == "saved"
    assert out["result"]["listing"]["rent"] == 40000
    assert out["say"]["en"].startswith("Saved!")


def test_asks_bhk_then_locality_with_fuzzy_area(web: TestClient) -> None:
    sid = start(web)
    out = say(web, sid, "flat undi")
    assert out["asking"] == "bhk" and out["say"]["en"] == "How many BHK?"
    out = say(web, sid, "moodu")
    assert out["asking"] == "locality" and out["say"]["hi"] == "Kahan pe?"
    out = say(web, sid, "kondapoor")
    assert out["asking"] == "rent"
    values = {f["name"]: f["value"] for f in out["draft"]}
    assert (values["bhk"], values["locality"]) == (3, "Kondapur")


def test_sale_asks_price(web: TestClient) -> None:
    sid = start(web)
    out = say(web, sid, "Kondapur lo 3BHK ammakaniki undi")
    assert out["asking"] == "price"


def test_unclear_answer_asks_again(web: TestClient) -> None:
    sid = start(web)
    say(web, sid, "Kondapur lo 2BHK undi")
    out = say(web, sid, "hmm")
    assert out["asking"] == "rent" and out["say"]["en"] == "Sorry, I didn't catch that. What's the rent?"


def test_max_turns_goes_to_confirm(web: TestClient) -> None:
    sid = start(web)
    out = say(web, sid, "flat undi")
    for _ in range(talk.MAX_TURNS - 1):
        out = say(web, sid, "hmm")
    assert out["state"] == "confirm"


def test_other_broker_cannot_use_session(web: TestClient) -> None:
    sid = start(web)  # no cookie -> demo broker B01
    other = TestClient(app)
    assert other.post("/api/auth/demo", json={"broker_id": "B02"}).status_code == 200
    res = other.post("/api/talk/turn", json={"session_id": sid, "text": "Kondapur lo 2BHK undi"})
    assert res.status_code == 404
    assert say(web, sid, "Kondapur lo 2BHK undi")["asking"] == "rent"


def test_bad_requests(web: TestClient) -> None:
    assert web.post("/api/talk/start", json={"kind": "requirement"}).status_code == 400
    assert web.post("/api/talk/turn", json={"session_id": "nope", "text": "hi"}).status_code == 404
    sid = start(web)
    assert web.post("/api/talk/turn", json={"session_id": sid, "text": "  "}).status_code == 400


def test_sessions_expire_and_are_capped(web: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    sid = start(web)
    real = talk.time.time
    monkeypatch.setattr(talk.time, "time", lambda: real() + talk.TTL_SECONDS + 1)
    assert web.post("/api/talk/turn", json={"session_id": sid, "text": "x"}).status_code == 404
    monkeypatch.setattr(talk.time, "time", real)
    for _ in range(talk.MAX_SESSIONS + 20):
        talk.start("B01")
    assert len(talk._sessions) <= talk.MAX_SESSIONS


def test_owner_number_never_in_turns(web: TestClient) -> None:
    sid = start(web)
    out = say(web, sid, "Owner Ramesh 9876543210, Kondapur lo 2BHK undi")
    out = say(web, sid, "rent 28 thousand")
    out = say(web, sid, "ledu")
    out = say(web, sid, "haan")
    assert out["state"] == "saved"
    assert not re.search(r"\d{10}", json.dumps(out, ensure_ascii=False))
