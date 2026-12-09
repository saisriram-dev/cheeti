"""M1: app starts without keys and reports the right mode."""

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app

client = TestClient(app)


@pytest.fixture
def no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove all keys from the environment."""
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)


def test_health_demo_mode(no_keys: None) -> None:
    old = {"ok": True, "demo_mode": True, "stt": "browser", "tts": "browser", "llm": "off"}
    data = client.get("/api/health").json()
    assert {key: data.get(key) for key in old} == old  # finale adds keys; old ones unchanged


@pytest.mark.parametrize("value", ["", "   ", "your_sarvam_key_here"])
def test_placeholder_key_is_missing(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", value)
    assert config.sarvam_key() is None
    assert config.demo_mode() is True


def test_live_mode_with_key(monkeypatch: pytest.MonkeyPatch, no_keys: None) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "  real-key  ")
    data = client.get("/api/health").json()
    assert data["demo_mode"] is False and data["stt"] == "sarvam" and data["tts"] == "sarvam"
    assert config.sarvam_key() == "real-key"


def test_gemini_needs_key_and_model(monkeypatch: pytest.MonkeyPatch, no_keys: None) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert client.get("/api/health").json()["llm"] == "off"
    monkeypatch.setenv("GEMINI_MODEL", "m")
    assert client.get("/api/health").json()["llm"] == "gemini"


def test_index_page_shows_header_and_badge(no_keys: None) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "Cheeti — speak a property, get it listed and matched" in res.text
    assert "Demo mode · browser voice + saved samples" in res.text


def test_static_js_served() -> None:
    assert client.get("/static/app.js").status_code == 200


def test_unknown_api_is_json_404() -> None:
    res = client.get("/api/nope")
    assert res.status_code == 404 and res.json() == {"error": "Not found"}
