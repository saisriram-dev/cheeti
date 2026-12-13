"""Final fix round (finale day, 13 Dec): one section per item."""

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


# ------------------------------------------------------------------ 1. Export my data


def test_export_route_gives_the_demo_brokers_json_every_time() -> None:
    web = TestClient(app)
    for _ in range(2):                                    # a second tap works too (no-store)
        res = web.get("/api/me/export")
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("application/json")
        assert res.headers["content-disposition"].startswith("attachment;")
        assert res.headers["cache-control"] == "no-store"
        data = res.json()
        assert data["broker"]["id"] == "B01"
        assert {"listings", "clients", "privacy_log"} <= set(data)
        assert data["listings"], "demo broker exports its sample listings"


def test_export_downloads_then_shares_then_opens_a_tab() -> None:
    lib = js("lib/download.js")
    chain = lib[lib.index("export async function deliverFile"):]
    a, share, tab = chain.index("saveBlob(blob, filename)"), chain.index("navigator.share({ files"), chain.index("window.open(")
    assert a < share < tab                               # <a download> -> share sheet -> new tab
    assert 'navigator.canShare({ files: [file] })' in chain
    assert 'window.open(blobUrl(blob), "_blank")' in chain and '"noopener")' not in chain
    assert "URL.revokeObjectURL(url)" in lib             # the blob URL is revoked afterwards
    assert "cheeti-my-data-${today.getFullYear()}-" in lib
    page = js("pages/privacy.js")
    assert "const name = exportName();" in page
    assert "await deliverFile(blob, name)" in page
    assert "Couldn't export right now. Please try again." in page   # friendly error
    assert "Saved ${name} · see your Downloads" in page              # success toast
