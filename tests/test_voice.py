"""F06b: Talk mode language switching, Telugu-script voice lines, and the Sarvam voice settings
(voice lab). Offline: Sarvam is a fake client."""

import asyncio
import base64
import io
import re
import wave
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import config, pipeline, talk, tts
from app.main import app

TELUGU = re.compile(r"[ఀ-౿]")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET", "TTS_MODEL",
                 "TTS_SPEAKER", "TTS_PACE", "TTS_TEMPERATURE", "TTS_PREPROCESS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 12, 10))
    talk.reset()
    tts._cache.clear()


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def start(web: TestClient, **body) -> dict:
    res = web.post("/api/talk/start", json={"kind": "listing", **body})
    assert res.status_code == 200, res.text
    return res.json()


def say(web: TestClient, sid: str, text: str, **extra) -> dict:
    res = web.post("/api/talk/turn", json={"session_id": sid, "text": text, **extra})
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------- language per turn


def test_english_then_telugu_switches_language(web: TestClient) -> None:
    sid = start(web)["session_id"]
    assert say(web, sid, "I have a flat for you")["language"] == "en"
    out = say(web, sid, "Kondapur lo 2BHK undi")
    assert out["language"] == "te-en" and out["say"]["te"] == "Rent enta?"


def test_bare_number_keeps_language(web: TestClient) -> None:
    sid = start(web)["session_id"]
    assert say(web, sid, "Kondapur lo 2BHK undi")["language"] == "te-en"
    assert say(web, sid, "28000")["language"] == "te-en"
    sid = start(web)["session_id"]
    assert say(web, sid, "2 BHK in Gachibowli")["language"] == "en"
    # a short answer: Sarvam's guess alone does not flip it
    assert say(web, sid, "forty thousand", language_code="te-IN")["language"] == "en"
    assert say(web, sid, "haan")["language"] == "en"


def test_sarvam_language_code_switches_on_a_real_sentence(web: TestClient) -> None:
    sid = start(web)["session_id"]
    assert say(web, sid, "2 BHK in Gachibowli")["language"] == "en"
    out = say(web, sid, "rent iravai enimidi velu advance rendu nelalu",
              text_en="rent twenty eight thousand advance two months", language_code="te-IN")
    assert out["language"] == "te-en"


def test_manual_pick_keeps_telugu(web: TestClient) -> None:
    first = start(web, language="te-en")
    assert first["language"] == "te-en"
    sid = first["session_id"]
    out = say(web, sid, "2 BHK in Gachibowli, it is available", language="te-en")
    assert out["language"] == "te-en"
    out = say(web, sid, "the rent is forty thousand", language="te-en", language_code="en-IN")
    assert out["language"] == "te-en"
    assert say(web, sid, "no thanks that is all")["language"] == "en"  # back to Auto


def test_bad_language_is_400(web: TestClient) -> None:
    assert web.post("/api/talk/start", json={"language": "fr"}).status_code == 400
    sid = start(web)["session_id"]
    res = web.post("/api/talk/turn", json={"session_id": sid, "text": "hi", "language": "xx"})
    assert res.status_code == 400


def test_start_uses_broker_language(web: TestClient) -> None:
    assert start(web)["language"] == "te-en"  # demo broker B01 speaks te-en
    res = web.post("/api/auth/signup", json={"name": "English Broker", "phone": "9988776655",
                                             "pin": "4321", "language": "en"})
    assert res.status_code == 201, res.text
    assert start(web)["language"] == "en"


# ---------------------------------------------------------------- Telugu voice lines


def test_every_telugu_line_is_in_telugu_script() -> None:
    for key, line in talk.LINES.items():
        assert TELUGU.search(line["te"]), key
        assert not TELUGU.search(talk.TE_CAPTIONS[key]), key  # captions stay romanized


def test_captions_romanized_voice_in_script(web: TestClient) -> None:
    first = start(web)
    assert first["say"]["te"] == "Cheppandi Anna, e property?"
    assert TELUGU.search(first["voice"]["te"])
    sid = first["session_id"]
    say(web, sid, "Kondapur lo 2BHK undi")
    say(web, sid, "iravai enimidi velu")
    out = say(web, sid, "advance rendu nelalu, car parking undi")
    assert out["say"]["te"] == ("Kondapur lo 2BHK, rent 28 velu, advance 56 velu, "
                                "car parking undi. Save cheyyana?")
    assert out["voice"]["te"] == ("Kondapur లో 2BHK, rent 28 వేలు, advance 56 వేలు, "
                                  "car parking ఉంది. Save చేయనా?")
    out = say(web, sid, "haan")
    assert out["say"]["te"].startswith("Saved!") and not TELUGU.search(out["say"]["te"])
    assert "ముగ్గురు clients కి సరిపోతుంది" in out["voice"]["te"]


@pytest.mark.parametrize("amount, script, roman", [
    (28000, "28 వేలు", "28 velu"),
    (1000, "వెయ్యి", "veyyi"),
    (120000, "1 లక్ష 20 వేలు", "1 laksha 20 velu"),
    (250000, "2 లక్షలు 50 వేలు", "2 lakshalu 50 velu"),
    (12000000, "1.2 కోట్లు", "1.2 kotlu"),
    (10000000, "1 కోటి", "1 koti"),
])
def test_telugu_amounts(amount: int, script: str, roman: str) -> None:
    assert talk.te_amount(amount) == script
    assert talk.te_amount(amount, script=False) == roman


# ---------------------------------------------------------------- Sarvam voice settings


def silent_wav() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\0\0" * 1600)
    return out.getvalue()


@pytest.fixture
def sarvam(monkeypatch: pytest.MonkeyPatch) -> list:
    """Fake Sarvam TTS; returns the list of request bodies sent."""
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    sent: list = []

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"request_id": "r1", "audios": [base64.b64encode(silent_wav()).decode()]}

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

        async def post(self, url, headers=None, json=None):
            sent.append(json)
            return FakeResponse()

    monkeypatch.setattr(tts.httpx, "AsyncClient", FakeClient)
    return sent


def test_tts_body_carries_voice_and_cache_key_follows_speaker(sarvam: list) -> None:
    voice = tts.default_voice()
    asyncio.run(tts.speak("Rent ఎంత?", "te", voice))
    body = sarvam[0]
    assert (body["speaker"], body["pace"], body["temperature"]) == ("shubh", 1.0, 0.5)
    assert body["model"] == "bulbul:v3" and body["enable_preprocessing"] is False
    other = tts.with_overrides(voice, speaker="kavya")
    assert tts.cache_key("x", "te-IN", voice) != tts.cache_key("x", "te-IN", other)
    asyncio.run(tts.speak("Rent ఎంత?", "te", voice))     # cached
    asyncio.run(tts.speak("Rent ఎంత?", "te", other))     # new speaker: new request
    assert len(sarvam) == 2 and sarvam[1]["speaker"] == "kavya"


def test_env_voice_settings_and_safe_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_MODEL", "bulbul:v4-flash")
    monkeypatch.setenv("TTS_SPEAKER", "kavitha_te_conversation")
    monkeypatch.setenv("TTS_PACE", "1.2")
    monkeypatch.setenv("TTS_TEMPERATURE", "0.3")
    monkeypatch.setenv("TTS_PREPROCESS", "true")
    voice = tts.default_voice()
    assert voice == tts.Voice("bulbul:v4-flash", "kavitha_te_conversation", 1.2, 0.3, True)
    monkeypatch.setenv("TTS_MODEL", "bulbul:v9")
    monkeypatch.setenv("TTS_SPEAKER", "nobody")
    monkeypatch.setenv("TTS_PACE", "9")
    monkeypatch.setenv("TTS_TEMPERATURE", "abc")
    assert tts.default_voice() == tts.Voice("bulbul:v3", "shubh", 1.0, 0.5, True)
    assert config.tts_temperature() == 0.5


def test_tts_route_overrides_are_validated(web: TestClient, sarvam: list) -> None:
    ok = web.post("/api/tts", json={"text": "Rent ఎంత?", "language": "te", "speaker": "vijay",
                                    "pace": 1.1, "temperature": 0.4, "preprocess": True})
    assert ok.status_code == 200 and ok.headers["content-type"] == "audio/wav"
    assert sarvam[-1]["speaker"] == "vijay" and sarvam[-1]["pace"] == 1.1
    assert sarvam[-1]["enable_preprocessing"] is True
    for bad in ({"speaker": "nobody"}, {"pace": 2.5}, {"pace": 0.2}, {"temperature": 0}):
        res = web.post("/api/tts", json={"text": "hi", "language": "en", **bad})
        assert res.status_code == 400, bad


def test_hindi_tts_language_code(sarvam: list) -> None:
    asyncio.run(tts.speak("Kiraya kitna?", "hi-en"))
    assert sarvam[0]["language_code"] == "hi-IN"


def test_voice_lab_save_is_per_broker(web: TestClient, sarvam: list) -> None:
    lab = web.get("/api/voice").json()
    assert lab["voice"]["speaker"] == "shubh" and "kavitha" in lab["speakers"]
    assert lab["pace_range"] == [0.5, 2.0] and lab["saved"] is False
    res = web.put("/api/voice", json={"speaker": "kavitha", "pace": 0.9, "temperature": 0.3,
                                      "preprocess": True})
    assert res.status_code == 200 and res.json()["saved"] is True
    assert web.put("/api/voice", json={"temperature": 1.5}).status_code == 400
    web.post("/api/tts", json={"text": "Rent ఎంత?", "language": "te"})
    assert (sarvam[-1]["speaker"], sarvam[-1]["pace"]) == ("kavitha", 0.9)
    other = TestClient(app)
    assert other.post("/api/auth/demo", json={"broker_id": "B02"}).status_code == 200
    assert other.get("/api/voice").json()["voice"]["speaker"] == "shubh"


def test_voice_lab_works_without_key(web: TestClient) -> None:
    lab = web.get("/api/voice").json()
    assert lab["live"] is False
    assert web.post("/api/tts", json={"text": "hi"}).json() == {"error": "key not set"}


# ---------------------------------------------------------------- "I don't know" (F06b fix)


def test_naaku_teliyadu_skips_the_question(web: TestClient) -> None:
    sid = start(web, language="te-en")["session_id"]
    assert say(web, sid, "I have a flat for you", language="te-en")["asking"] == "bhk"
    out = say(web, sid, "Naaku teliyadu", language="te-en")
    assert out["asking"] == "locality"                       # moved on, not "Ardham kaaledu"
    assert out["say"]["te"] == "Sare Anna, tarvata cheppandi. Ekkada?"
    assert out["voice"]["te"] == "సరే అన్నా, తర్వాత చెప్పండి. ఎక్కడ?"
    say(web, sid, "Kondapur", language="te-en")
    say(web, sid, "28000", language="te-en")
    out = say(web, sid, "ledu", language="te-en")
    assert out["state"] == "confirm"                         # bhk is never asked again
    assert out["say"]["te"] == "Kondapur lo flat, rent 28 velu. Save cheyyana?"
    out = say(web, sid, "haan", language="te-en")
    assert out["state"] == "saved" and out["result"]["listing"]["bhk"] is None
    chips = {f["name"]: f["status"] for f in out["result"]["fields"]}
    assert chips["bhk"] == "yellow"                          # still open, to fill in later


def test_dont_know_is_telugu_in_auto_mode(web: TestClient) -> None:
    sid = start(web)["session_id"]
    assert say(web, sid, "I have a flat for you")["language"] == "en"
    out = say(web, sid, "Naaku teliyadu")
    assert out["language"] == "te-en" and out["asking"] == "locality"


def test_english_dont_know_and_confirm(web: TestClient) -> None:
    sid = start(web)["session_id"]
    say(web, sid, "2 BHK in Gachibowli")
    out = say(web, sid, "I don't know")
    assert out["asking"] == "extras" and out["say"]["en"].startswith("Okay, you can add it later.")
    out = say(web, sid, "no")
    assert out["say"]["en"] == "2BHK in Gachibowli. Shall I save it?"
    out = say(web, sid, "pata nahi")                         # not "nahi" = change
    assert out["asking"] == "confirm" and out["language"] == "en"
    assert say(web, sid, "yes")["state"] == "saved"
