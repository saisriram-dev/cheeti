"""Long recording (up to 5 min): split one transcript into several flats + client requirements,
keep the chunk order, refuse a 6-minute file politely. Offline: Sarvam and ffmpeg are mocked."""

import asyncio
import io
import time
import wave
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import audio, longnote, pipeline, segments, stt
from app.main import app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 12, 13))
    longnote.JOBS.clear()


def silent_wav(seconds: float, rate: int = 1000) -> bytes:
    """A silent mono WAV (low rate keeps a 6-minute file small)."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * int(seconds * rate))
    return out.getvalue()


# ---------------------------------------------------------------- the splitter


def test_demo_transcript_splits_into_3_listings_and_1_requirement() -> None:
    s = longnote.sample()
    for text in (s["transcript_en"], s["transcript_original"]):
        kinds = [seg.kind for seg in segments.split(text)]
        assert kinds == ["listing", "listing", "listing", "requirement"], text
        assert not any(seg.unsure for seg in segments.split(text))


def test_ordinary_words_do_not_cut_a_listing() -> None:
    text = "Kondapur lo 2BHK, rent 28 thousand. Available from next month. Deposit another two months."
    assert len(segments.split(text)) == 1


def test_new_bhk_and_area_starting_a_sentence_cuts() -> None:
    text = ("Kondapur lo 2BHK, rent 28 thousand, 1200 sqft. "
            "Gachibowli lo 3BHK rent 40 thousand 1500 sqft.")
    got = segments.split(text)
    assert [g.marker for g in got] == ["start", "implicit"] and not any(g.unsure for g in got)


def test_ambiguous_split_is_one_amber_card() -> None:
    got = segments.split("Kondapur lo 2BHK, rent 28 thousand. Gachibowli daggara untundi.")
    assert len(got) == 1 and got[0].unsure


def test_client_with_two_areas_stays_one_requirement() -> None:
    got = segments.split("My client wants 2 or 3 BHK in Kondapur. Gachibowli aina ok, budget 40 thousand.")
    assert [g.kind for g in got] == ["requirement"] and not got[0].unsure


def test_sample_route_makes_one_card_each_without_a_key() -> None:
    web = TestClient(app)
    res = web.post("/api/long/sample")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["summary"] == "1 recording → 3 listings + 1 client requirement"
    assert (body["listings"], body["requirements"]) == (3, 1)
    kinds = [item["kind"] for item in body["items"]]
    assert kinds == ["listing", "listing", "listing", "requirement"]
    places = [item["listing"]["locality"] for item in body["items"][:3]]
    assert places == ["Kondapur", "Gachibowli", "Madhapur"]
    assert [item["listing"]["bhk"] for item in body["items"][:3]] == [2, 3, 1]
    assert body["items"][3]["requirement"]["budget"] == 30000
    # each card is a normal saved listing: fix-by-voice and matches work on it
    first = body["items"][0]["id"]
    fixed = web.post(f"/api/listings/{first}/amend", json={"text": "rent 27 thousand"})
    assert fixed.status_code == 200 and fixed.json()["listing"]["rent"] == 27000
    # running the sample again updates the same listings (no duplicates)
    again = web.post("/api/long/sample").json()
    assert [i.get("id") for i in again["items"][:3]] == [i["id"] for i in body["items"][:3]]


# ---------------------------------------------------------------- hearing + limits


def test_chunk_order_is_kept_when_later_chunks_answer_first(monkeypatch) -> None:
    async def fake(chunks, audio_hash=None):
        index = int(chunks[0].decode())
        await asyncio.sleep(0.01 * (6 - index))      # chunk 0 is the slowest
        return {"transcript_en": f"part{index}", "transcript_original": f"bhagam{index}",
                "language": "te-en", "language_code": "te-IN", "stt_ms": 1}

    monkeypatch.setattr(stt, "transcribe", fake)
    seen = []
    heard = asyncio.run(longnote.hear_chunks([str(i).encode() for i in range(6)], seen.append))
    assert heard["transcript_en"] == "part0 part1 part2 part3 part4 part5"
    assert heard["transcript_original"] == " ".join(f"bhagam{i}" for i in range(6))
    assert seen == [1, 2, 3, 4, 5, 6] and heard["chunks"] == 6 and heard["language"] == "te-en"


def test_six_minute_file_is_refused_politely(monkeypatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(audio, "to_wav", lambda data, name="audio": silent_wav(6 * 60))
    res = TestClient(app).post("/api/long/start",
                               files={"file": ("long.opus", b"fake-audio", "audio/ogg")})
    assert res.status_code == 400
    assert "6 min" in res.json()["error"] and "up to 5 minutes" in res.json()["error"]
    assert not longnote.JOBS


def test_no_key_says_try_the_sample() -> None:
    res = TestClient(app).post("/api/long/start", files={"file": ("a.m4a", b"x", "audio/mp4")})
    assert res.status_code == 400
    assert res.json()["error"] == "key not set"
    assert "try the sample" in res.json()["say"]


def test_upload_to_cards_with_live_progress(monkeypatch) -> None:
    """A 2-minute note: 5 chunks heard (in order), split, one card each; no audio kept."""
    s = longnote.sample()
    words_en, words_te = s["transcript_en"].split(" "), s["transcript_original"].split(" ")

    def piece(words, i, n=5):
        size = -(-len(words) // n)
        return " ".join(words[i * size:(i + 1) * size])

    async def fake(chunks, audio_hash=None):
        i = int(chunks[0].decode())
        await asyncio.sleep(0.01)
        return {"transcript_en": piece(words_en, i), "transcript_original": piece(words_te, i),
                "language": "te-en", "language_code": "te-IN", "stt_ms": 1}

    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(audio, "to_wav", lambda data, name="audio": silent_wav(130))
    monkeypatch.setattr(audio, "split_wav", lambda wav, max_seconds=28: [str(i).encode() for i in range(5)])
    monkeypatch.setattr(stt, "transcribe", fake)
    with TestClient(app) as web:
        res = web.post("/api/long/start", files={"file": ("note.opus", b"fake", "audio/ogg")})
        assert res.status_code == 202, res.text
        job = res.json()
        assert job["chunks"] == 5 and job["seconds"] == 130 and job["stage"] == "listening"
        stages = set()
        for _ in range(200):
            now = web.get(f"/api/long/{job['id']}").json()
            stages.add(now["stage"])
            if now["stage"] in ("done", "error"):
                break
            time.sleep(0.02)
    assert now["stage"] == "done", now
    result = now["result"]
    assert result["summary"] == "1 recording → 3 listings + 1 client requirement"
    assert [i["listing"]["locality"] for i in result["items"][:3]] == ["Kondapur", "Gachibowli", "Madhapur"]
    assert "task" not in now
    # privacy: the job holds no audio once heard
    assert not any(isinstance(v, (bytes, bytearray)) for v in longnote.JOBS[job["id"]].values())


def test_another_broker_cannot_see_my_job(monkeypatch) -> None:
    longnote.JOBS["LRx"] = {"id": "LRx", "broker_id": "B02", "at": time.monotonic(),
                            "stage": "done", "done": 1, "chunks": 1, "seconds": 9, "items": 1,
                            "result": {}, "error": None}
    assert TestClient(app).get("/api/long/LRx").status_code == 404   # no session = B01


def test_app_has_the_long_recording_actions() -> None:
    router = (ROOT / "app/static/app/router.js").read_text(encoding="utf-8")
    assert '["long", "home", () => import("./pages/long.js")]' in router
    for page in ("home.js", "listings.js"):
        text = (ROOT / "app/static/app/pages" / page).read_text(encoding="utf-8")
        assert 'href="#/long"' in text and "Long recording (up to 5 min)" in text
    long_js = (ROOT / "app/static/app/pages/long.js").read_text(encoding="utf-8")
    for needed in ("Record now", "Upload a voice note", ".opus", "MAX_S = 300",
                   "Long recordings need the Sarvam key — try the sample", "Long recording (demo)",
                   "Uploading", "Listening (chunk", "Reading", "Matching"):
        assert needed in long_js, needed
