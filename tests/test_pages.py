"""F04: the phone-first app at /app (pages, static files, open-a-listing API)."""

import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.main import app

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
APP_JS = STATIC / "app"
IMPORT_RE = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+)["'](\.{1,2}/[^"']+)["']""")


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


@pytest.mark.parametrize("path", ["/app", "/app/", "/app/listings", "/app/listings/L01", "/app/more"])
def test_app_pages_serve_the_shell(web: TestClient, path: str) -> None:
    res = web.get(path)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    assert "Cheeti" in res.text
    assert '<script type="module" src="/static/app/main.js"></script>' in res.text


def test_classic_page_still_works_and_links_the_app(web: TestClient) -> None:
    res = web.get("/")
    assert res.status_code == 200
    assert "cheeti" in res.text.lower()
    assert 'href="/app"' in res.text


def test_every_static_file_app_html_references_exists(web: TestClient) -> None:
    html = web.get("/app").text
    refs = sorted(set(re.findall(r'(?:src|href)="(/static/[^"#?]+)"', html)))
    assert "/static/app/main.js" in refs and "/static/app/app.css" in refs
    for ref in refs:
        assert web.get(ref).status_code == 200, ref


def _module_files() -> list[Path]:
    """Every JS module reachable from main.js through static or dynamic imports."""
    seen: set[Path] = set()
    todo = [APP_JS / "main.js"]
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        assert path.is_file(), f"missing module {path}"
        for spec in IMPORT_RE.findall(path.read_text(encoding="utf-8")):
            todo.append((path.parent / spec).resolve())
    return sorted(seen)


def test_every_imported_module_is_served(web: TestClient) -> None:
    files = _module_files()
    names = {p.relative_to(APP_JS).as_posix() for p in files}
    for want in ("router.js", "api.js", "ui.js", "voice.js", "share.js", "pages/home.js",
                 "pages/login.js", "pages/listing.js", "components/shell.js"):
        assert want in names, want
    for path in files:
        url = "/static/" + path.relative_to(STATIC).as_posix()
        res = web.get(url)
        assert res.status_code == 200, url
        assert "javascript" in res.headers["content-type"], url


def test_app_ui_uses_only_palette_colours() -> None:
    """No cool brand colours (indigo/purple/blue) in the app's own files."""
    banned = re.compile(r"indigo|purple|violet|#3730a3|#4f46e5|\bblue-\d", re.IGNORECASE)
    for path in [APP_JS / "app.css", *APP_JS.rglob("*.js")]:
        assert not banned.search(path.read_text(encoding="utf-8")), path.name


def test_manifest_opens_the_app() -> None:
    manifest = json.loads((STATIC / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["start_url"] == "/app"


# ---------------------------------------------------------------- GET /api/listings/{id}


def test_open_a_seed_listing(web: TestClient) -> None:
    res = web.get("/api/listings/L01")
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == "L01" and data["kind"] == "listing"
    assert data["listing"]["locality"] == "Kondapur"
    assert {"fields", "readback", "matches", "share"} <= set(data)
    deal = next(f for f in data["fields"] if f["name"] == "deal")
    assert deal["status"] == "green"   # a seed row counts as said, not "deal missing"
    shared = data["share"]["text"] + data["share"]["group_text"]
    assert not re.search(r"\d{10}", shared)   # never a phone number in share texts


def test_open_a_spoken_listing_keeps_its_transcript(web: TestClient) -> None:
    made = web.post("/api/text", json={"text": "Kondapur lo 2BHK rent 28 thousand", "kind": "listing"}).json()
    data = web.get(f"/api/listings/{made['id'].lower()}").json()
    assert data["id"] == made["id"]
    assert data["transcript_en"] == "Kondapur lo 2BHK rent 28 thousand"
    assert [f["status"] for f in data["fields"]] == [f["status"] for f in made["fields"]]


def test_open_listing_is_per_broker(web: TestClient) -> None:
    assert web.get("/api/listings/L99").status_code == 404
    assert web.post("/api/auth/demo", json={"broker_id": "B02"}).status_code == 200
    assert web.get("/api/listings/L01").status_code == 404   # B01's listing: not visible to B02
