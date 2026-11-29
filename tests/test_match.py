"""M3: storage, matching, sharing and the API (offline, temp DB, today = 2026-11-27)."""

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.main import app

client = TestClient(app)
TEN_DIGITS = re.compile(r"\d{10}")


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test gets its own seeded DB, no keys and a fixed today."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 11, 27))


def run(sample_id: str) -> dict:
    res = client.post(f"/api/samples/{sample_id}/run")
    assert res.status_code == 200
    return res.json()


def client_ids(result: dict) -> list[str]:
    return [m["client_id"] for m in result["matches"]]


def test_s1_matches_priya_rahul_anjali_not_meena_or_farhan() -> None:
    ids = client_ids(run("s1"))
    assert {"C01", "C02", "C03"} <= set(ids)
    assert "C08" not in ids and "C09" not in ids


def test_s1_result_shape() -> None:
    result = run("s1")
    assert result["id"] == "L009" and result["kind"] == "listing" and result["source"] == "sample"
    assert result["demo_mode"] is True
    top = result["matches"][0]
    assert top["client_id"] == "C01" and top["score"] == 90
    assert "✓ Within budget ₹30,000" in top["reasons"]
    assert top["whatsapp_url"].startswith("https://wa.me/?text=")
    assert result["readback"]["te"] == (
        "Anna, Kondapur lo 2BHK undi, rent twenty eight thousand, deposit fifty six thousand, "
        "maintenance three thousand, twelve hundred sq ft, third floor, semi furnished, "
        "east facing, car parking undi, family only, available from December tenth. Correct-aa?")
    assert result["readback"]["en"] == (
        "2BHK for rent in Kondapur, rent 28,000, deposit 56,000, maintenance 3,000, "
        "1,200 square feet, 3rd floor, semi furnished, east facing, car parking, "
        "family only, available from 10 Dec. Is that right?")
    assert set(result["timings_ms"]) == {"stt", "parse", "match", "total"}


def test_s2_matches_sneha_and_ravi() -> None:
    assert {"C05", "C11"} <= set(client_ids(run("s2")))


def test_s5_requirement_top_two_are_l01_l02() -> None:
    result = run("s5")
    assert result["kind"] == "requirement"
    assert [m["listing_id"] for m in result["matches"][:2]] == ["L01", "L02"]


def test_s1_share_has_no_phone_and_group_has_no_owner() -> None:
    share = run("s1")["share"]
    assert not TEN_DIGITS.search(share["text"])
    assert not TEN_DIGITS.search(share["group_text"])
    assert "Suresh" not in share["group_text"]
    assert share["text"].startswith("🏠 2BHK for rent in Kondapur")
    assert "Kondapur lo 2BHK adde ki undi — rent ₹28,000." in share["text"]
    assert share["group_text"].startswith("AVAILABLE · 2BHK · Kondapur · ₹28,000 + ₹3,000 maint")


def test_amend_s3_updates_only_said_fields() -> None:
    listing_id = run("s3")["id"]
    res = client.post(f"/api/listings/{listing_id}/amend",
                      json={"text": "deposit thirty thousand, first floor"})
    assert res.status_code == 200
    listing = res.json()["listing"]
    assert listing["deposit"] == 30000
    assert listing["floor"] == 1
    assert listing["rent"] == 15000
    assert listing["locality"] == "Madhapur"


def test_phone_in_typed_listing_never_shared() -> None:
    res = client.post("/api/text", json={"text": "Owner Ramesh 9876543210, 2BHK Miyapur rent 18k"})
    result = res.json()
    assert result["listing"]["phone_masked"] == "98XXXXXX10"
    for text in (result["share"]["text"], result["share"]["group_text"]):
        assert not TEN_DIGITS.search(text) and "9876" not in text
    assert all("9876" not in m["whatsapp_url"] for m in result["matches"])


def test_fix_field_and_listings_newest_first() -> None:
    listing_id = run("s3")["id"]
    res = client.post(f"/api/listings/{listing_id}/fix", json={"field": "deposit", "value": "45,000"})
    assert res.json()["listing"]["deposit"] == 45000
    bad = client.post(f"/api/listings/{listing_id}/fix", json={"field": "parking", "value": "boat"})
    assert bad.status_code == 400 and "error" in bad.json()
    assert client.get("/api/listings").json()[0]["id"] == listing_id


def test_rerunning_a_sample_reuses_its_listing() -> None:
    assert run("s1")["id"] == run("s1")["id"] == "L009"


def test_closed_listing_never_matches() -> None:
    listing_id = run("s1")["id"]
    client.post(f"/api/listings/{listing_id}/fix", json={"field": "status", "value": "closed"})
    req = client.post("/api/text", json={"text": "client Priya 2BHK Kondapur budget 30k",
                                         "kind": "requirement"}).json()
    assert listing_id not in [m["listing_id"] for m in req["matches"]]


def test_voice_endpoints_need_key() -> None:
    for path in ("/api/stt", "/api/notes", "/api/tts"):
        res = client.post(path)
        assert res.status_code == 400 and res.json() == {"error": "key not set"}


def test_samples_list_and_errors() -> None:
    samples = client.get("/api/samples").json()
    assert [s["id"] for s in samples] == ["s1", "s2", "s3", "s4", "s5"]
    assert all("audio_url" in s for s in samples)
    assert client.post("/api/samples/zz/run").status_code == 404
    assert client.post("/api/text", json={"text": "  "}).status_code == 400
    assert client.post("/api/listings/L999/amend", json={"text": "rent 20k"}).status_code == 404
    assert len(client.get("/api/clients").json()) == 12
