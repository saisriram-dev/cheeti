"""Finale bug fixes (after F15): one section per fix."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

APP_JS = Path(__file__).resolve().parents[1] / "app" / "static" / "app"


def js(name: str) -> str:
    return (APP_JS / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET",
                 "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)


# ------------------------------------------------------------------ 1. merge updates the UI at once


def test_merged_listing_is_gone_from_the_list_the_ui_reloads() -> None:
    web = TestClient(app)
    web.post("/api/text", json={"text": "2bhk Kondapur rent 26000 3rd floor semi furnished"})
    second = web.post("/api/text", json={"text": "2 bhk flat in Kondapur rent 26500 3rd floor owner Ramesh"}).json()
    old = second["possible_duplicate"]["listing_id"]
    assert web.post(f"/api/listings/{second['id']}/merge", json={"into": old}).status_code == 200
    ids = [x["id"] for x in web.get("/api/listings").json()]
    assert second["id"] not in ids and old in ids


def test_merge_sheet_updates_app_state_and_tells_open_pages() -> None:
    double = js("components/double.js")
    assert "forgetMerged(kind, newId, into)" in double
    assert "app.results.delete(deleted)" in double
    assert "inbox.listings.filter((x) => x.id !== deleted)" in double     # group inbox card goes
    assert 'new CustomEvent("cheeti:merged"' in double
    for page in ("pages/listings.js", "pages/clients.js"):
        src = js(page)
        assert 'document.addEventListener("cheeti:merged", onMerged)' in src, page
        assert 'document.removeEventListener("cheeti:merged", onMerged)' in src, page
