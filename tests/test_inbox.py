"""M8: Group inbox — WhatsApp export -> listing cards (offline, temp DB, no keys)."""

import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app import inbox, pipeline
from app.main import app

client = TestClient(app)
SAMPLE = Path(__file__).resolve().parents[1] / "app/fixtures/group_chat_sample.txt"
TEN_DIGITS = re.compile(r"\d{10}")
SENDERS = ["Ramesh Realty", "Sai Homes", "Lakshmi Properties", "Ravi Estates",
           "Anwar Associates", "Kiran Rentals"]
EXPECTED = {"messages": 13, "listings_found": 7, "unique_listings": 5, "duplicates_merged": 2,
            "requirements": 1, "voice_notes": 1, "voice_notes_skipped": 1}


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Own seeded DB, no keys and a fixed today for every test."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 11, 28))


def run_sample() -> dict:
    res = client.post("/api/samples/group/run")
    assert res.status_code == 200, res.text
    return res.json()


def upload(name: str, data: bytes) -> dict:
    res = client.post("/api/import/whatsapp", files={"file": (name, data)})
    assert res.status_code == 200, res.text
    return res.json()


def kondapur(result: dict) -> dict:
    return next(r for r in result["listings"]
                if r["listing"]["locality"] == "Kondapur" and r["listing"]["bhk"] == 2)


def test_sample_summary() -> None:
    result = run_sample()
    assert result["summary"] == EXPECTED
    assert len(result["listings"]) == 5 and len(result["requirements"]) == 1
    assert any("1 voice note skipped" in note and ".zip" in note for note in result["notes"])


def test_kondapur_reposts_merged() -> None:
    result = run_sample()
    flat = kondapur(result)
    assert flat["seen_count"] == 3 and flat["broker_count"] == 2
    # first post kept, its details intact
    assert flat["listing"]["rent"] == 32000 and flat["listing"]["floor"] == 4
    assert flat["source"] == "whatsapp-group"
    assert inbox.get_seen(flat["id"]) == {"seen_count": 3, "broker_count": 2}
    others = [r for r in result["listings"] if r is not flat]
    assert all(r["seen_count"] == 1 and r["broker_count"] == 1 for r in others)


def test_listing_results_are_full_and_saved() -> None:
    result = run_sample()
    for item in result["listings"]:
        assert item["kind"] == "listing" and item["id"].startswith("L")
        assert item["share"]["whatsapp_url"].startswith("https://wa.me/?text=")
        assert "matches" in item and "readback" in item
    saved = {row["id"] for row in client.get("/api/listings").json()}
    assert {item["id"] for item in result["listings"]} <= saved
    requirement = result["requirements"][0]
    assert requirement["kind"] == "requirement"
    assert requirement["requirement"]["localities"] == ["Madhapur", "Hitech City"]


def test_running_twice_does_not_duplicate_inventory() -> None:
    first = {item["id"] for item in run_sample()["listings"]}
    second = {item["id"] for item in run_sample()["listings"]}
    assert first == second


def _shared_texts(result: dict) -> list[str]:
    texts = []
    for item in result["listings"] + result["requirements"]:
        texts += [item["share"]["text"], item["share"]["group_text"],
                  unquote(item["share"]["whatsapp_url"]),
                  unquote(item["share"]["group_whatsapp_url"])]
        texts += [unquote(m["whatsapp_url"]) for m in item["matches"]]
    return texts


def test_no_phone_or_sender_in_shared_text() -> None:
    result = run_sample()
    for text in _shared_texts(result):
        assert not TEN_DIGITS.search(re.sub(r"[\s-]", "", text)), text
        assert not any(name in text for name in SENDERS), text
    dumped = json.dumps(result, ensure_ascii=False)
    assert not any(name in dumped for name in SENDERS)
    assert "90000 00001" not in dumped and "9000000001" not in dumped
    assert kondapur(result)["listing"]["phone_masked"] == "90XXXXXX01"


def test_iphone_line_and_multiline_message() -> None:
    chat = (
        "‎[28/11/2026, 21:05:11] Group: ‎Messages are end-to-end encrypted.\n"
        "[28/11/26, 9:11:05 AM] Ramesh Realty: AVAILABLE 2BHK\n"
        "Kondapur, rent 32k\n"
        "4th floor, family only\n"
        "[28/11/26, 9:12:00 PM] Sai Homes: ‎<attached: 00000012-AUDIO-2026-11-28.opus>\n"
        "[28/11/26, 9:13:00 PM] Sai Homes: ‎This message was deleted\n"
    )
    messages = inbox.read_chat(chat)
    assert [m.sender for m in messages] == ["Group", "Ramesh Realty", "Sai Homes", "Sai Homes"]
    assert messages[1].text == "AVAILABLE 2BHK\nKondapur, rent 32k\n4th floor, family only"
    assert inbox.is_voice_note(messages[2]) and inbox.is_skipped(messages[3])

    result = upload("_chat.txt", chat.encode("utf-8"))
    assert result["summary"]["voice_notes"] == 1
    assert result["summary"]["voice_notes_skipped"] == 1
    assert result["summary"]["listings_found"] == 1
    listing = result["listings"][0]["listing"]
    assert (listing["bhk"], listing["locality"], listing["rent"], listing["floor"],
            listing["tenant"]) == (2, "Kondapur", 32000, 4, "family")


def test_android_24_hour_and_system_lines() -> None:
    chat = ("28/11/2026, 21:05 - Ramesh Realty (sample) created group \"Hyd brokers\"\n"
            "28/11/2026, 21:06 - Ramesh Realty (sample): Miyapur 2BHK rent 18 thousand\n")
    messages = inbox.read_chat(chat)
    assert len(messages) == 1 and messages[0].text == "Miyapur 2BHK rent 18 thousand"


def test_zip_with_only_txt_gives_same_summary() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("WhatsApp Chat with Hyd Brokers.txt", SAMPLE.read_bytes())
    result = upload("WhatsApp Chat with Hyd Brokers.zip", buffer.getvalue())
    assert result["summary"] == EXPECTED


def test_txt_upload_matches_sample() -> None:
    assert upload("chat.txt", SAMPLE.read_bytes())["summary"] == EXPECTED


@pytest.mark.parametrize("name, data", [
    ("photo.jpg", b"\xff\xd8\xff"),
    ("chat.txt", b"hello, this is not a chat export"),
    ("chat.zip", b"PK\x03\x04broken"),
])
def test_bad_uploads_get_friendly_errors(name: str, data: bytes) -> None:
    res = client.post("/api/import/whatsapp", files={"file": (name, data)})
    assert res.status_code == 400 and "error" in res.json()


def test_missing_file() -> None:
    res = client.post("/api/import/whatsapp")
    assert res.status_code == 400 and "error" in res.json()


def test_same_flat_rules() -> None:
    base = {"deal": "rent", "bhk": 2, "locality": "Kondapur", "rent": 32000, "floor": 4}
    assert inbox.same_flat(base, {**base, "rent": 31000})
    assert inbox.same_flat(base, {**base, "floor": None})
    assert not inbox.same_flat(base, {**base, "rent": 30000})
    assert not inbox.same_flat(base, {**base, "floor": 2})
    assert not inbox.same_flat(base, {**base, "bhk": 3})
