"""F05: privacy center: owner/client numbers never leak, PIN reveal, access log, export,
delete everything, and no audio left on disk."""

import io
import json
import logging
import re
import sqlite3
import subprocess
import tempfile
import wave
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import audio, auth, pipeline, privacy, store, stt
from app.main import app

OWNER_TEXT = "Owner Ramesh 9876543210, 2BHK Miyapur rent 18k"
OWNER = "9876543210"
CLIENT = "9123456780"
TEN_DIGITS = re.compile(r"\d{10}")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 12, 9))


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def signup(web: TestClient, phone: str = "+91 99887-76655", pin: str = "4321") -> str:
    res = web.post("/api/auth/signup", json={"name": "Test Broker", "phone": phone, "pin": pin})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def add_listing(web: TestClient, text: str = OWNER_TEXT) -> dict:
    res = web.post("/api/text", json={"text": text, "kind": "listing"})
    assert res.status_code == 200, res.text
    return res.json()


def no_ten_digits(res) -> None:
    """The response is JSON and has no run of 10 digits anywhere."""
    assert res.status_code == 200, res.text
    raw = json.dumps(res.json(), ensure_ascii=False)
    assert not TEN_DIGITS.search(raw), TEN_DIGITS.search(raw).group(0)


def db_rows(sql: str, *args) -> list:
    conn = sqlite3.connect(store.db_path())
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


# ---------------------------------------------------------------- never leaks


def test_owner_number_is_encrypted_and_masked(web: TestClient) -> None:
    signup(web)
    result = add_listing(web)
    assert result["listing"]["phone_masked"] == "98XXXXXX10"
    assert result["listing"]["owner_name"] == "Ramesh"
    meta = json.loads(db_rows("SELECT meta FROM listings WHERE id = ?", result["id"])[0][0])
    assert meta["owner_phone_enc"] and OWNER not in meta["owner_phone_enc"]
    assert OWNER not in json.dumps(meta).replace(meta["owner_phone_enc"], "")
    assert "98XXXXXX10" in meta["transcript_en"]


def test_no_ten_digit_run_in_any_response(web: TestClient, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    signup(web)
    web.post("/api/clients", json={"name": "Sita (sample)", "phone": CLIENT, "deal": "rent",
                                   "bhk": [2], "localities": ["Miyapur"], "budget": 20000})
    result = add_listing(web)
    raw = json.dumps(result, ensure_ascii=False)
    assert not TEN_DIGITS.search(raw)
    assert result["share"] and result["matches"]
    listing_id = result["id"]
    no_ten_digits(web.get("/api/listings"))
    no_ten_digits(web.get(f"/api/listings/{listing_id}"))
    no_ten_digits(web.post("/api/text", json={
        "text": "Client Sita 9123456780 wants 2BHK Miyapur rent budget 20k", "kind": "requirement"}))
    no_ten_digits(web.get("/api/clients"))
    client_id = web.get("/api/clients").json()[0]["id"]
    no_ten_digits(web.get(f"/api/clients/{client_id}"))
    no_ten_digits(web.post(f"/api/listings/{listing_id}/amend", json={"text": "rent 19k"}))
    no_ten_digits(web.post("/api/samples/group/run"))
    no_ten_digits(web.get("/api/brief", params={"today": "2026-12-09"}))
    no_ten_digits(web.post("/api/command", json={"text": f"{listing_id} rent 20 thousand"}))
    no_ten_digits(web.get("/api/privacy"))
    no_ten_digits(web.get("/api/me"))
    assert OWNER not in caplog.text and CLIENT not in caplog.text


def test_inbox_keeps_owner_number_encrypted(web: TestClient) -> None:
    signup(web)
    out = web.post("/api/samples/group/run").json()
    assert not TEN_DIGITS.search(json.dumps(out, ensure_ascii=False))
    for (meta,) in db_rows("SELECT meta FROM listings WHERE broker_id = 'B101'"):
        meta = json.loads(meta)
        rest = json.dumps(meta).replace(meta.get("owner_phone_enc", ""), "")
        assert not TEN_DIGITS.search(rest)


# ---------------------------------------------------------------- reveal with PIN


def test_reveal_owner_number_needs_the_right_pin(web: TestClient) -> None:
    broker_id = signup(web)
    listing_id = add_listing(web)["id"]
    url = f"/api/listings/{listing_id}/owner-phone"
    wrong = web.post(url, json={"pin": "0000"})
    assert wrong.status_code == 401 and OWNER not in wrong.text
    assert web.post(url, json={"pin": "12"}).status_code == 400
    right = web.post(url, json={"pin": "4321"})
    assert right.status_code == 200 and right.json() == {"phone": OWNER}
    assert right.headers["cache-control"] == "no-store"
    log = web.get("/api/privacy").json()["log"]
    assert log[0]["action"] == "owner_number_viewed" and log[0]["target"] == listing_id
    assert log[0]["text"] == f"You viewed the owner number of {listing_id}"
    assert {item["action"] for item in log} >= {"owner_number_viewed"}
    assert privacy.recent_log(broker_id)[0]["target"] == listing_id


def test_reveal_wrong_pin_five_times_locks(web: TestClient) -> None:
    signup(web)
    url = f"/api/listings/{add_listing(web)['id']}/owner-phone"
    codes = [web.post(url, json={"pin": "0000"}).status_code for _ in range(5)]
    assert codes == [401, 401, 401, 401, 423]
    locked = web.post(url, json={"pin": "4321"})
    assert locked.status_code == 423 and OWNER not in locked.text
    # The same lockout blocks login and the app-lock PIN check.
    assert web.post("/api/auth/verify-pin", json={"pin": "4321"}).status_code == 423


def test_reveal_unknown_or_other_brokers_listing(web: TestClient) -> None:
    listing_id = add_listing(web)["id"]          # demo broker B01, no session
    other = TestClient(app)
    signup(other)
    assert other.post(f"/api/listings/{listing_id}/owner-phone",
                      json={"pin": "4321"}).status_code == 404
    seed = web.post("/api/listings/L01/owner-phone", json={"pin": "1111"})
    assert seed.status_code == 404  # seed rows never had a number
    demo = web.post(f"/api/listings/{listing_id}/owner-phone", json={"pin": "1111"})
    assert demo.json() == {"phone": OWNER}


def test_reveal_client_number(web: TestClient) -> None:
    signup(web)
    client = web.post("/api/clients", json={"name": "Sita", "phone": CLIENT}).json()
    assert client["phone_masked"] == "91XXXXXX80"
    url = f"/api/clients/{client['id']}/phone"
    assert web.post(url, json={"pin": "9999"}).status_code == 401
    assert web.post(url, json={"pin": "4321"}).json() == {"phone": CLIENT}
    assert web.get("/api/privacy").json()["log"][0]["action"] == "client_number_viewed"
    no_number = web.post("/api/clients", json={"name": "Raju"}).json()
    assert web.post(f"/api/clients/{no_number['id']}/phone",
                    json={"pin": "4321"}).status_code == 404


# ---------------------------------------------------------------- access log + counts


def test_privacy_overview_counts_and_login_logout(web: TestClient) -> None:
    signup(web)
    add_listing(web)
    web.post("/api/clients", json={"name": "Sita"})
    body = web.get("/api/privacy").json()
    assert body["counts"] == {"listings": 1, "clients": 1, "deals": 0, "photos": 0}
    web.post("/api/auth/logout")
    web.post("/api/auth/login", json={"phone": "9988776655", "pin": "4321"})
    actions = [item["action"] for item in web.get("/api/privacy").json()["log"]]
    assert actions[:2] == ["login", "logout"]


def test_log_keeps_the_last_twenty(web: TestClient) -> None:
    broker_id = signup(web)
    for n in range(25):
        privacy.log_event(broker_id, "owner_number_viewed", f"L{n:03d}")
    log = web.get("/api/privacy").json()["log"]
    assert len(log) == 20 and log[0]["target"] == "L024"
    with pytest.raises(ValueError):
        privacy.log_event(broker_id, "something_else")


# ---------------------------------------------------------------- export


def test_export_has_only_this_brokers_data(web: TestClient) -> None:
    other = TestClient(app)
    signup(other, phone="9000011111")
    add_listing(other, "Owner Kiran 9555512345, 3BHK Kondapur rent 40k")
    signup(web)
    mine = add_listing(web)["id"]
    web.post("/api/clients", json={"name": "Sita", "phone": CLIENT})
    res = web.get("/api/me/export")
    assert res.status_code == 200
    assert "attachment" in res.headers["content-disposition"]
    data = res.json()
    assert data["broker"]["id"] == "B102" and data["broker"]["phone"] == "9988776655"
    assert [item["id"] for item in data["listings"]] == [mine]
    assert data["listings"][0]["owner_phone"] == OWNER
    assert "owner_phone_enc" not in data["listings"][0]["meta"]
    assert [c["phone"] for c in data["clients"]] == [CLIENT]
    assert "9555512345" not in res.text and "Kiran" not in res.text
    assert "pin_hash" not in res.text and "token" not in res.text
    assert data["privacy_log"][-1]["action"] == "data_exported"
    assert web.get("/api/privacy").json()["log"][0]["action"] == "data_exported"


# ---------------------------------------------------------------- delete everything


def test_delete_needs_word_and_pin(web: TestClient) -> None:
    signup(web)
    assert web.post("/api/me/delete", json={"confirm": "delete", "pin": "4321"}).status_code == 400
    assert web.post("/api/me/delete", json={"confirm": "DELETE", "pin": "0000"}).status_code == 401
    assert web.get("/api/me").json()["id"] == "B101"


def test_delete_removes_every_row_of_that_broker_only(web: TestClient) -> None:
    other = TestClient(app)
    other_id = signup(other, phone="9000011111")
    add_listing(other, "Owner Kiran 9555512345, 3BHK Kondapur rent 40k")
    other.post("/api/clients", json={"name": "Kiran's client", "phone": "9000022222"})
    broker_id = signup(web)
    add_listing(web)
    web.post("/api/clients", json={"name": "Sita", "phone": CLIENT})
    web.post("/api/samples/group/run")
    web.get("/api/me/export")
    before_b01 = db_rows("SELECT COUNT(*) FROM listings WHERE broker_id = 'B01'")[0][0]

    res = web.post("/api/me/delete", json={"confirm": "DELETE", "pin": "4321"})
    assert res.status_code == 200 and res.json()["account_deleted"] is True
    assert auth.COOKIE not in web.cookies

    tables = [row[0] for row in db_rows(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    for table in tables:
        columns = {row[1] for row in db_rows(f"PRAGMA table_info({table})")}
        if "broker_id" in columns:
            assert db_rows(f"SELECT COUNT(*) FROM {table} WHERE broker_id = ?", broker_id)[0][0] == 0
    assert not db_rows("SELECT 1 FROM brokers WHERE id = ?", broker_id)
    assert db_rows("SELECT COUNT(*) FROM listings WHERE broker_id = ?", other_id)[0][0] == 1
    assert db_rows("SELECT COUNT(*) FROM clients WHERE broker_id = ?", other_id)[0][0] == 1
    assert db_rows("SELECT COUNT(*) FROM listings WHERE broker_id = 'B01'")[0][0] == before_b01
    assert other.get("/api/me").json()["id"] == other_id
    assert web.get("/api/me").json()["via_default"] is True  # back to the demo broker
    again = web.post("/api/auth/login", json={"phone": "9988776655", "pin": "4321"})
    assert again.status_code == 401


def test_delete_for_demo_broker_is_reset(web: TestClient) -> None:
    assert web.post("/api/auth/demo", json={"broker_id": "B02"}).status_code == 200
    seeds = sorted(item["id"] for item in web.get("/api/listings").json())
    add_listing(web)
    res = web.post("/api/me/delete", json={"confirm": "DELETE", "pin": "2222"})
    assert res.json() == {"ok": True, "account_deleted": False}
    assert sorted(item["id"] for item in web.get("/api/listings").json()) == seeds
    assert web.get("/api/me").json()["id"] == "B02"
    assert web.get("/api/privacy").json()["log"][0]["action"] == "data_deleted"


# ---------------------------------------------------------------- audio never kept


def _wav(seconds: float = 1.0) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(audio.RATE)
        wav.writeframes(b"\0\0" * int(audio.RATE * seconds))
    return out.getvalue()


def _fake_ffmpeg(seen: list, ok: bool = True):
    def run(command, **_kwargs):
        src, dst = Path(command[command.index("-i") + 1]), Path(command[-1])
        seen.append(src.is_file())          # the recording really was on disk for ffmpeg
        if ok:
            dst.write_bytes(_wav())
        return subprocess.CompletedProcess(command, 0 if ok else 1, b"", b"bad file")
    return run


@pytest.mark.parametrize("ok", [True, False])
def test_no_audio_left_in_temp_after_notes(ok: bool, tmp_path, monkeypatch) -> None:
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    seen: list[bool] = []
    monkeypatch.setattr(audio.subprocess, "run", _fake_ffmpeg(seen, ok))

    async def fake_transcribe(chunks, audio_hash=None):
        return {"transcript_en": OWNER_TEXT, "transcript_original": OWNER_TEXT,
                "language": "en", "language_code": "en-IN", "stt_ms": 5}

    monkeypatch.setattr(stt, "transcribe", fake_transcribe)
    res = TestClient(app).post("/api/notes", files={"files": ("note.webm", b"fake-audio" * 50,
                                                              "audio/webm")})
    assert seen == [True]
    assert list(temp.iterdir()) == []
    if ok:
        assert res.status_code == 200
        assert not TEN_DIGITS.search(json.dumps(res.json(), ensure_ascii=False))
    else:
        assert res.status_code == 400


def test_mask_helpers() -> None:
    assert privacy.mask_phones("call 98765 43210 now") == "call 98XXXXXX10 now"
    assert privacy.find_phone("no number", "+91 98765-43210") == OWNER
    assert privacy.find_phone("rent 18000") is None
    assert privacy.safe_heard([{"text": "9876543210", "field": None}])[0]["text"] == "98XXXXXX10"


def test_privacy_page_files_are_served(web: TestClient) -> None:
    page = web.get("/static/app/pages/privacy.js")
    assert page.status_code == 200
    for promise in ("Your listings are yours. We never sell or share them.",
                    "Owner numbers are encrypted and hidden.",
                    "Voice notes become text, then the audio is deleted.",
                    "Nothing leaves your phone without your tap.",
                    "The Cheeti Network is blind and off by default.",
                    "Delete everything, anytime."):
        assert promise in page.text
    assert web.get("/static/app/components/lock.js").status_code == 200
    assert "pages/privacy.js" in web.get("/static/app/router.js").text
    assert web.get("/app").status_code == 200


def test_static_files_are_revalidated(web: TestClient) -> None:
    """After an update the browser must fetch new page modules, not reuse stale ones."""
    for path in ("/static/app/pages/more.js", "/static/app/main.js", "/static/styles.css"):
        res = web.get(path)
        assert res.status_code == 200 and res.headers["cache-control"] == "no-cache"
    assert "cache-control" not in web.get("/api/health").headers
