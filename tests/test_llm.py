"""OPT-A: Gemini as an optional second reader. All offline: httpx is replaced by a fake,
so there is no network and no real key."""

import json
import time
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm, pipeline
from app.main import app

TODAY = date(2026, 11, 29)
TEXT = "2BHK in Kondapur, rent 28000, owner Suresh"
client = TestClient(app)


def gemini_reply(answer) -> dict:
    """A generateContent response whose text part is `answer` as JSON."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


class FakeClient:
    """Stands in for httpx.Client; records every request."""

    reply: dict | Exception = gemini_reply({})
    status = 200
    delay = 0.0
    calls: list[dict] = []

    def __init__(self, timeout=None) -> None:
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def post(self, url: str, json=None, headers=None) -> httpx.Response:
        FakeClient.calls.append({"url": url, "json": json, "headers": headers or {}})
        if FakeClient.delay:
            time.sleep(FakeClient.delay)
        if isinstance(FakeClient.reply, Exception):
            raise FakeClient.reply
        return httpx.Response(FakeClient.status, json=FakeClient.reply,
                              request=httpx.Request("POST", url))


@pytest.fixture(autouse=True)
def gemini_on(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setattr(pipeline, "today", lambda: TODAY)
    monkeypatch.setattr(llm.httpx, "Client", FakeClient)
    FakeClient.reply, FakeClient.status, FakeClient.delay = gemini_reply({}), 200, 0.0
    FakeClient.calls = []


def test_gemini_fills_only_empty_fields_and_rules_win() -> None:
    FakeClient.reply = gemini_reply({
        "bhk": 3, "rent": 30000, "locality": "Gachibowli", "owner_name": "Ravi",  # rules said these
        "deposit": 56000, "furnishing": "semi", "floor": 0, "notes": ["lift", "jacuzzi"],
        "parking": "helicopter", "area_sqft": "big",                               # bad values
        "phone": "9876543210", "colour": "blue",                                  # unknown keys
    })
    data, found, _ = pipeline.read_listing(TEXT, TEXT)
    assert (data["bhk"], data["rent"], data["locality"], data["owner_name"]) == (2, 28000, "Kondapur", "Suresh")
    assert (data["deposit"], data["furnishing"], data["floor"], data["notes"]) == (56000, "semi", 0, "lift")
    assert data["parking"] is None and data["area_sqft"] is None
    assert "phone" not in data and "colour" not in data
    assert {"deposit", "furnishing", "floor", "notes"} <= found and "parking" not in found


def test_request_uses_json_mode_header_key_and_no_sampling_settings() -> None:
    pipeline.read_listing(TEXT, TEXT)
    call = FakeClient.calls[0]
    config = call["json"]["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert not {"temperature", "topP", "topK", "top_p", "top_k"} & set(config)
    assert call["url"].endswith("/models/gemini-test:generateContent")
    assert call["headers"]["x-goog-api-key"] == "test-key" and "test-key" not in call["url"]
    asked = set(config["responseSchema"]["properties"])
    assert "rent" not in asked and "bhk" not in asked and "deposit" in asked
    assert "price" not in asked   # a rent listing never asks for a sale price


@pytest.mark.parametrize("reply", [
    httpx.ConnectError("offline"),
    gemini_reply("not json at all"),
    gemini_reply(["a", "list"]),
    {"no": "candidates"},
])
def test_any_gemini_error_means_rules_only(reply) -> None:
    FakeClient.reply = reply
    rules, rules_found = pipeline.parse_listing(TEXT, TODAY)
    data, found, _ = pipeline.read_listing(TEXT, TEXT)
    assert data == rules and found == rules_found


def test_http_error_means_rules_only() -> None:
    FakeClient.status = 500
    data, _, _ = pipeline.read_listing(TEXT, TEXT)
    assert data["deposit"] is None and data["bhk"] == 2


def test_timeout_means_rules_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "TIMEOUT_S", 0.2)
    FakeClient.delay = 1.0
    FakeClient.reply = gemini_reply({"deposit": 56000})
    start = time.perf_counter()
    data, _, _ = pipeline.read_listing(TEXT, TEXT)
    assert time.perf_counter() - start < 0.9
    assert data["deposit"] is None


def test_no_call_without_key_model_or_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    pipeline.read_listing("Ok anna, good morning", "Ok anna, good morning")  # chatter
    monkeypatch.delenv("GEMINI_MODEL")
    pipeline.read_listing(TEXT, TEXT)
    assert FakeClient.calls == []


def test_api_text_uses_gemini_and_health_says_gemini() -> None:
    FakeClient.reply = gemini_reply({"deposit": 56000})
    result = client.post("/api/text", json={"text": TEXT, "kind": "listing"}).json()
    assert result["listing"]["deposit"] == 56000
    assert {f["name"]: f["status"] for f in result["fields"]}["deposit"] == "green"
    assert client.get("/api/health").json()["llm"] == "gemini"
