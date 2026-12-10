"""M5A: two readers (English + romanized), voice routes and Sarvam helpers. All offline:
fake transcripts and fake Sarvam replies, no network, no keys needed, no ffmpeg."""

import asyncio
import io
import json
import wave
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import audio, pipeline, stt, tts
from app.main import app

TODAY = date(2026, 11, 27)
SAMPLES = {s["id"]: s for s in json.loads(
    (Path(__file__).resolve().parents[1] / "app/fixtures/samples.json").read_text("utf-8"))}
client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: TODAY)
    stt._cache.clear()
    tts._cache.clear()


def chips(result: dict) -> dict[str, dict]:
    return {f["name"]: f for f in result["fields"]}


# ---------------------------------------------------------------- the merge itself


def test_english_is_primary_and_gaps_come_from_romanized() -> None:
    english = "2BHK in Kondapur, rent 28,000."
    romanized = SAMPLES["s1"]["transcript_original"]
    data, found, checks = pipeline.read_listing(english, romanized, two_readers=True)
    assert data["rent"] == 28000 and data["bhk"] == 2 and data["locality"] == "Kondapur"
    assert data["parking"] == "car" and data["tenant"] == "family"
    assert data["maintenance"] == 3000 and data["floor"] == 3
    assert {"parking", "tenant", "maintenance", "floor"} <= found
    assert checks == []


def test_different_rent_keeps_english_and_adds_a_check() -> None:
    english = "2BHK in Kondapur, rent 27,000, car parking."
    romanized = "Kondapur lo 2BHK, rent iravai enimidi velu, car parking undi."
    data, found, checks = pipeline.read_listing(english, romanized, two_readers=True)
    assert data["rent"] == 27000
    assert checks == [{"field": "rent", "question": "What's the rent? / Rent enta?",
                       "english": 27000, "romanized": 28000}]


def test_one_reader_unless_asked() -> None:
    data, found, checks = pipeline.read_listing("2BHK in Kondapur, rent 27,000.",
                                                "rent iravai enimidi velu, car parking undi")
    assert data["parking"] is None and checks == []


def test_merge_fills_unknown_values_and_ignores_empty_backup() -> None:
    primary = {"bhk": 2, "locality": None, "rent": None, "localities": []}
    backup = {"bhk": 3, "locality": "Kondapur", "rent": None, "localities": ["Madhapur"]}
    data, found, checks = pipeline.merge_readers(
        primary, {"bhk", "locality"}, backup, {"bhk", "locality", "rent", "localities"},
        ("bhk",))
    assert data["locality"] == "Kondapur" and data["localities"] == ["Madhapur"]
    assert data["rent"] is None and "rent" not in found
    assert data["bhk"] == 2 and [c["field"] for c in checks] == ["bhk"]


def test_requirement_two_readers_fill_gaps() -> None:
    req, found = pipeline.read_requirement("Client Priya needs a 2BHK in Kondapur.",
                                           SAMPLES["s5"]["transcript_original"], True)
    assert req["name"] == "Priya" and req["localities"][0] == "Kondapur"
    assert req["budget"] == 30000 and req["parking"] == "car"


# ---------------------------------------------------------------- /api/notes with fake Sarvam


def fake_hearing(monkeypatch: pytest.MonkeyPatch, english: str, romanized: str,
                 language: str = "te-en") -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(audio, "prepare", lambda data, name="audio": [data])

    async def fake_transcribe(chunks, audio_hash=None):
        return {"transcript_en": english, "transcript_original": romanized,
                "language": language, "language_code": "te-IN", "stt_ms": 40, "cached": False}
    monkeypatch.setattr(stt, "transcribe", fake_transcribe)


def test_note_gives_one_result_per_file_with_checks_and_timings(monkeypatch) -> None:
    fake_hearing(monkeypatch, "2BHK in Kondapur, rent 27,000, car parking.",
                 "Kondapur lo 2BHK, rent iravai enimidi velu, family ki matrame.")
    files = [("files", ("a.webm", b"one", "audio/webm")), ("files", ("b.m4a", b"two", "audio/mp4"))]
    res = client.post("/api/notes", files=files)
    assert res.status_code == 200
    results = res.json()
    assert len(results) == 2 and results[0]["id"] != results[1]["id"]
    first = results[0]
    assert first["source"] == "voice" and first["language"] == "te-en"
    assert first["listing"]["rent"] == 27000 and first["listing"]["tenant"] == "family"
    assert chips(first)["rent"]["status"] == "yellow"
    assert first["checks"][0]["field"] == "rent"
    assert first["readback"]["en"].endswith("What's the rent?")
    timings = first["timings_ms"]
    assert timings["stt"] == 40 and "convert" in timings
    assert timings["total"] == timings["stt"] + timings["parse"] + timings["match"] + timings["convert"]


def test_note_as_requirement(monkeypatch) -> None:
    sample = SAMPLES["s5"]
    fake_hearing(monkeypatch, sample["transcript_en"], sample["transcript_original"])
    res = client.post("/api/notes", files={"files": ("q.webm", b"x", "audio/webm")},
                      data={"kind": "requirement"})
    result = res.json()[0]
    assert result["kind"] == "requirement" and result["matches"]


def test_sarvam_error_is_friendly_json(monkeypatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(audio, "prepare", lambda data, name="audio": [data])

    async def broken(chunks, audio_hash=None):
        raise stt.SarvamError("Sarvam is busy right now (quota). Wait a minute, or try a sample.", 503)
    monkeypatch.setattr(stt, "transcribe", broken)
    res = client.post("/api/notes", files={"files": ("a.webm", b"x", "audio/webm")})
    assert res.status_code == 503 and "try a sample" in res.json()["error"]
    res = client.post("/api/stt", files={"file": ("a.webm", b"x", "audio/webm")})
    assert res.status_code == 503 and set(res.json()) == {"error"}


def test_bad_audio_and_silence_are_friendly(monkeypatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    res = client.post("/api/stt", files={"file": ("a.webm", b"", "audio/webm")})
    assert res.status_code == 400 and "empty" in res.json()["error"]
    fake_hearing(monkeypatch, "", "")
    res = client.post("/api/notes", files={"files": ("a.webm", b"x", "audio/webm")})
    assert res.status_code == 400 and "Didn't hear anything" in res.json()["error"]
    assert client.post("/api/notes").json()["error"].startswith("Please attach")


def test_stt_route_returns_both_transcripts(monkeypatch) -> None:
    fake_hearing(monkeypatch, "Rent 28,000.", "Rent iravai enimidi velu.")
    body = client.post("/api/stt", files={"file": ("a.webm", b"x", "audio/webm")}).json()
    assert body["transcript_en"] == "Rent 28,000."
    assert body["transcript_original"] == "Rent iravai enimidi velu."
    assert body["language"] == "te-en" and body["timings_ms"]["stt"] == 40


def test_voice_routes_still_need_a_key() -> None:
    for path in ("/api/stt", "/api/notes", "/api/tts"):
        res = client.post(path, files={"file": ("a.webm", b"x", "audio/webm")})
        assert res.status_code == 400 and res.json() == {"error": "key not set"}


# ---------------------------------------------------------------- helpers with fake replies


def silent_wav(seconds: float, rate: int = 16000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\0\0" * int(seconds * rate))
    return out.getvalue()


def test_split_wav_into_28_second_chunks() -> None:
    chunks = audio.split_wav(silent_wav(70))
    assert [round(audio.duration_seconds(c)) for c in chunks] == [28, 28, 14]
    assert audio.split_wav(silent_wav(10)) == [silent_wav(10)]


def test_transcribe_joins_chunks_both_modes_and_caches(monkeypatch) -> None:
    calls = []

    async def fake_call(client_, chunk, mode):
        calls.append((chunk, mode))
        word = {"translate": "rent", "translit": "adde"}[mode]
        return {"transcript": f"{word} {chunk.decode()}", "language_code": "te-IN"}
    monkeypatch.setattr(stt, "_call", fake_call)
    result = asyncio.run(stt.transcribe([b"one", b"two"], "hash1"))
    assert result["transcript_en"] == "rent one rent two"
    assert result["transcript_original"] == "adde one adde two"
    assert result["language"] == "te-en" and result["language_code"] == "te-IN"
    assert sorted(calls) == sorted([(b"one", "translate"), (b"one", "translit"),
                                    (b"two", "translate"), (b"two", "translit")])
    again = asyncio.run(stt.transcribe([b"one", b"two"], "hash1"))
    assert again["cached"] is True and len(calls) == 4


def test_tts_route_returns_wav_and_caches(monkeypatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    sent = []

    class FakeResponse:
        status_code = 200
        def json(self):
            import base64
            return {"request_id": "r1", "audios": [base64.b64encode(silent_wav(0.5)).decode()]}

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None, json=None):
            sent.append((url, headers, json))
            return FakeResponse()
    monkeypatch.setattr(tts.httpx, "AsyncClient", FakeClient)
    body = {"text": "Kondapur lo 2BHK, rent 28,000. Correct-aa?", "language": "te"}
    first = client.post("/api/tts", json=body)
    second = client.post("/api/tts", json=body)
    assert first.status_code == 200 and first.headers["content-type"] == "audio/wav"
    assert first.content[:4] == b"RIFF" and second.content == first.content
    assert len(sent) == 1
    url, headers, payload = sent[0]
    assert url == "https://api.sarvam.ai/text-to-speech"
    assert headers == {"api-subscription-key": "test-key"}
    assert payload == {"text": "Kondapur లో 2BHK, rent 28,000. Correct ఆ?",
                       "language_code": "te-IN", "model": "bulbul:v3",
                       # F06b: the voice is sent on every call (env defaults here)
                       "speaker": "shubh", "pace": 1.0, "temperature": 0.5,
                       "enable_preprocessing": False}
    assert client.post("/api/tts", json={"text": " "}).status_code == 400
