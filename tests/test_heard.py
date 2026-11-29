"""The "Heard:" list: numbers Cheeti understood, as exact pieces of the original line."""

import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.main import app
from app.parse import heard_numbers

TODAY = date(2026, 11, 27)
SAMPLES = {s["id"]: s for s in json.loads(
    (Path(__file__).resolve().parents[1] / "app/fixtures/samples.json").read_text("utf-8"))}


def by_field(items: list[dict]) -> dict[str, dict]:
    return {item["field"]: item for item in items}


def test_s1_telugu_numbers_are_found_in_the_original_line() -> None:
    text = SAMPLES["s1"]["transcript_original"]
    heard = by_field(heard_numbers(text, TODAY))
    assert heard["rent"]["text"] == "iravai enimidi velu" and heard["rent"]["value"] == 28000
    assert heard["maintenance"]["text"] == "moodu velu"
    assert heard["deposit"]["text"] == "rendu nelalu" and heard["deposit"]["months"] == 2
    assert heard["deposit"]["value"] == 56000
    assert heard["area_sqft"]["text"] == "Twelve hundred"
    assert heard["floor"]["text"] == "moodo" and heard["floor"]["value"] == 3
    assert heard["available_from"]["text"] == "December padi"
    assert heard["available_from"]["value"] == "2026-12-10"
    for item in heard.values():
        assert item["text"] in text


def test_digits_with_commas_and_k() -> None:
    heard = by_field(heard_numbers("2BHK Miyapur, rent ₹28,000, deposit 56k", TODAY))
    assert heard["rent"]["text"] == "28,000"
    assert heard["deposit"]["text"] == "56k"
    assert heard["bhk"]["text"] == "2"


def test_phone_digits_are_never_heard() -> None:
    items = heard_numbers("Owner Ramesh 9876543210, 2BHK Miyapur rent 18k", TODAY)
    assert all("98765" not in item["text"] for item in items)
    assert by_field(items)["rent"]["text"] == "18k"


@pytest.fixture
def api(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    monkeypatch.setattr(pipeline, "today", lambda: TODAY)
    return TestClient(app)


def test_result_carries_heard_with_means(api: TestClient) -> None:
    result = api.post("/api/samples/s1/run").json()
    heard = by_field(result["heard"])
    assert heard["rent"]["means"] == "₹28,000"
    assert heard["deposit"]["means"] == "₹56,000 (2 months)"
    assert heard["floor"]["means"] == "3rd floor"
    assert heard["available_from"]["means"] == "10 Dec"
    amended = api.post(f"/api/listings/{result['id']}/amend", json={"text": "rent 27k"}).json()
    assert amended["heard"] == result["heard"]


def test_requirement_heard(api: TestClient) -> None:
    result = api.post("/api/samples/s5/run").json()
    heard = by_field(result["heard"])
    assert heard["budget"]["text"] == "muppai velu" and heard["budget"]["means"] == "₹30,000"
    assert heard["move_in"]["means"] == "15 Dec"
