"""F15: the classic page "/" as a cinematic landing page with designed light and dark themes (offline, no keys)."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
STYLES = (STATIC / "styles.css").read_text(encoding="utf-8")
HOME_CSS = (STATIC / "home" / "home.css").read_text(encoding="utf-8")
HOME_JS = (STATIC / "home" / "home.js").read_text(encoding="utf-8")
FX_JS = (STATIC / "fx.js").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def page() -> str:
    res = TestClient(app).get("/")
    assert res.status_code == 200
    return res.text


def head(html: str) -> str:
    return html.split("</head>", 1)[0]


# ---------------------------------------------------------------- theme

def test_inline_theme_script_runs_before_any_stylesheet(page: str) -> None:
    top = head(page)
    script = top.index('localStorage.getItem("cheeti.theme")')
    assert script < top.index('rel="stylesheet"')
    assert "d.dataset.theme =" in top and "d.dataset.themePref" in top
    assert "prefers-color-scheme: dark" in top
    assert 'name="theme-color"' in top                 # updated with the theme


def test_theme_toggle_has_an_aria_label_and_cycles_system_light_dark(page: str) -> None:
    toggles = re.findall(r"<button[^>]*data-theme-toggle[^>]*>", page)
    assert len(toggles) >= 2                            # nav + footer
    assert all('aria-label="Theme: ' in t for t in toggles)
    assert '["system", "light", "dark"]' in HOME_JS
    assert 'const KEY = "cheeti.theme"' in HOME_JS     # the same key as /app


def test_both_themes_are_designed_in_styles_css() -> None:
    assert 'html[data-theme="light"]' in STYLES
    assert 'html[data-theme="dark"]' in STYLES
    for token in ("--bg", "--bg-elev-1", "--bg-elev-2", "--fg", "--fg-muted", "--line", "--accent", "--accent-2",
                  "--glow", "--card", "--code-bg"):
        assert re.search(rf"{re.escape(token)}\s*:", STYLES), token


def test_landing_colours_stay_in_the_palette() -> None:
    banned = re.compile(r"indigo|purple|violet|#3730a3|#4f46e5|\bblue-\d", re.I)
    for text in (STYLES, HOME_CSS, HOME_JS):
        assert not banned.search(text)


# ---------------------------------------------------------------- structure

@pytest.mark.parametrize("marker", ['id="top"', 'id="how"', 'id="app"', 'id="accuracy"', 'id="pricing"', "<footer"])
def test_sections_exist(page: str, marker: str) -> None:
    assert marker in page


@pytest.mark.parametrize("hook", [
    'id="hero-mic"', 'data-action="hero-mic"', 'data-action="hero-sample"', 'id="hero-slip"', 'class="hero-slip-wrap"',
    'id="panel-new"', 'id="panel-ask"', 'id="panel-inbox"', 'id="panel-inventory"', 'id="input-card"', 'id="samples"',
    'id="text-form"', 'id="result-card"', 'id="matches-card"', 'id="mic-wrap"', 'id="wave"', 'id="toasts"',
    'id="coach"', 'id="bottom-bar"', 'id="mode-badge"', 'id="help-btn"', 'id="foot-word"', 'class="foot-fill"',
    'data-action="goto-tab"', 'data-action="mic"', 'data-action="brief"', 'id="steps"', 'id="tabs"',
])
def test_workspace_and_script_hooks_are_kept(page: str, hook: str) -> None:
    assert hook in page


def test_headline_is_real_text_for_screen_readers(page: str) -> None:
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S).group(1)
    assert '<span class="sr-only">Speak a property. Cheeti does the rest.</span>' in h1
    assert 'aria-hidden="true"' in h1                  # the per-letter copy is hidden from screen readers


def test_motion_guard_keeps_the_4_second_fallback(page: str) -> None:
    top = head(page)
    assert "prefers-reduced-motion: reduce" in top and "no-fx" in top and "fx-pending" in top
    assert "4000" in top


def test_page_text_is_finished(page: str) -> None:
    for text in (page, HOME_CSS, HOME_JS, FX_JS):
        assert "lorem" not in text.lower()
        assert "TODO" not in text


def test_numbers_come_from_results_md(page: str) -> None:
    results = (Path(__file__).resolve().parents[1] / "RESULTS.md").read_text(encoding="utf-8")
    assert "92% (60/65)" in results                    # held-out field accuracy shown on the page
    assert "60 of 65" in page
    assert "(sample)" in page


# ---------------------------------------------------------------- assets

def test_every_local_asset_on_the_page_is_served(page: str) -> None:
    client = TestClient(app)
    # any quoted /static path: src/href attributes, and the motion loader's list (fx.js loads from there)
    local = sorted(set(re.findall(r'"(/static/[^"]+)"', page)))
    assert "/static/home/home.css" in local and "/static/home/home.js" in local and "/static/fx.js" in local
    for path in local:
        assert client.get(path).status_code == 200, path


def test_first_paint_waits_for_no_cdn(page: str) -> None:
    top = head(page)
    for tag in re.findall(r"<script[^>]+src=[^>]*>", page):
        assert " defer" in tag or " async" in tag, tag
    fonts = re.search(r'<link rel="stylesheet" href="https://fonts[^>]*>', top)
    assert fonts and 'media="print"' in fonts.group(0) and "this.media='all'" in fonts.group(0)


def test_new_javascript_stays_small() -> None:
    assert len(HOME_JS.encode("utf-8")) < 25_000
