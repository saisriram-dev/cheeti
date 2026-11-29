"""M9: voice updates of the inventory and Today's brief (offline, temp DB, today = 2026-11-27)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.main import app

client = TestClient(app)
TODAY = "2026-11-27"


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test gets its own seeded DB, no keys and a fixed today."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 11, 27))


def command(text: str) -> dict:
    res = client.post("/api/command", json={"text": text})
    assert res.status_code == 200
    return res.json()


def listing(listing_id: str) -> dict:
    return next(L for L in client.get("/api/listings").json() if L["id"] == listing_id)


def requirement_ids(text: str) -> list[str]:
    res = client.post("/api/text", json={"text": text, "kind": "requirement"})
    assert res.status_code == 200
    return [m["listing_id"] for m in res.json()["matches"]]


GACHIBOWLI_3BHK = "Client Sneha, 3BHK in Gachibowli, budget under 50k"


def test_close_by_id_stops_matching() -> None:
    assert "L06" in requirement_ids(GACHIBOWLI_3BHK)
    out = command("L06 rented out")
    assert out["action"] == "closed" and out["listing"]["id"] == "L06"
    assert listing("L06")["status"] == "closed"
    assert out["say"]["en"] and out["say"]["te"]
    assert "L06" not in requirement_ids(GACHIBOWLI_3BHK)


def test_two_kondapur_2bhk_asks_which() -> None:
    out = command("Kondapur 2BHK rented out")
    assert out["action"] == "ask"
    assert {o["id"] for o in out["options"]} == {"L01", "L03"}
    assert all(o["title"] for o in out["options"])
    assert out["say"]["en"] and out["say"]["te"]
    assert listing("L01")["status"] == "active" and listing("L03")["status"] == "active"


def test_rent_picks_the_listing() -> None:
    out = command("the 27k Kondapur 2BHK is rented out")
    assert out["action"] == "closed" and out["listing"]["id"] == "L01"
    assert listing("L01")["status"] == "closed"
    assert listing("L03")["status"] == "active"


def test_change_only_the_fields_said() -> None:
    before = listing("L02")
    out = command("L02 rent reduced to 29 thousand")
    assert out["action"] == "amended"
    after = listing("L02")
    assert after["rent"] == 29000
    assert {k: v for k, v in after.items() if k != "rent"} == \
        {k: v for k, v in before.items() if k != "rent"}
    assert [c["field"] for c in out["changes"]] == ["rent"]


def test_available_again() -> None:
    command("L06 rented out")
    out = command("L06 available again")
    assert out["action"] == "reopened"
    assert listing("L06")["status"] == "active"


def test_telugu_words() -> None:
    assert command("Miyapur 3BHK ammesam")["action"] == "closed"
    assert listing("L08")["status"] == "closed"
    assert command("Miyapur 3BHK malli undi")["action"] == "reopened"
    out = command("L05 rent 20 thousand ki tagginchu")
    assert out["action"] == "amended" and listing("L05")["rent"] == 20000


def test_not_found() -> None:
    assert command("Banjara Hills 4BHK rented out")["action"] == "not_found"
    assert command("hello there")["action"] == "not_found"
    assert client.post("/api/command", json={"text": " "}).status_code == 400


def test_brief_on_seeds() -> None:
    res = client.get("/api/brief", params={"today": TODAY})
    assert res.status_code == 200
    out = res.json()
    assert out["stats"]["active"] == 8
    assert out["stats"]["new_today"] == 1
    assert out["stats"]["stale"] == 3
    assert out["stats"]["closed"] == 0
    assert out["best_match"] is not None
    assert len(out["text_en"]) <= 220 and len(out["text_te"]) <= 220
    assert out["text_te"].startswith("Namaskaram Anna!")


def test_brief_counts_closed() -> None:
    command("L06 rented out")
    stats = client.get("/api/brief", params={"today": TODAY}).json()["stats"]
    assert stats["active"] == 7 and stats["closed"] == 1


def test_brief_bad_date() -> None:
    assert client.get("/api/brief", params={"today": "soon"}).status_code == 400
