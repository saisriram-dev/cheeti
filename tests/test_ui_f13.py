"""F13: design tokens, dark theme, one component kit, motion off under reduced motion, sharper "/"."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
APP_JS = STATIC / "app"
APP_CSS = (APP_JS / "app.css").read_text(encoding="utf-8")

PROMISES = [
    "Your listings are yours. We never sell or share them.",
    "Owner numbers are encrypted and hidden.",
    "Voice notes become text, then the audio is deleted.",
    "Nothing leaves your phone without your tap.",
    "The Cheeti Network is blind and off by default.",
    "Delete everything, anytime.",
]


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def js(name: str) -> str:
    return (APP_JS / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- tokens + dark theme

@pytest.mark.parametrize("token", [
    "--fs-12", "--fs-14", "--fs-16", "--fs-20", "--fs-24", "--fs-32", "--fs-44",
    "--sp-1", "--sp-2", "--sp-3", "--sp-4", "--sp-5", "--sp-6", "--sp-7",
    "--r-sm", "--r-md", "--r-lg", "--e-1", "--e-2", "--e-3",
    "--d-fast", "--d-base", "--d-slow", "--ease-out",
])
def test_app_css_defines_the_token_scale(token: str) -> None:
    assert re.search(rf"{re.escape(token)}\s*:", APP_CSS), token


def test_durations_are_120_200_320() -> None:
    assert re.search(r"--d-fast:\s*120ms", APP_CSS)
    assert re.search(r"--d-base:\s*200ms", APP_CSS)
    assert re.search(r"--d-slow:\s*320ms", APP_CSS)


def test_dark_theme_overrides_the_same_tokens() -> None:
    dark = APP_CSS[APP_CSS.index('html[data-theme="dark"] {'):]
    dark = dark[:dark.index("}")]
    for name in ("--bone", "--paper", "--ink", "--line"):
        assert f"{name}:" in dark, name


def test_app_html_paints_the_theme_before_first_frame(web: TestClient) -> None:
    html = web.get("/app").text
    assert '<meta name="color-scheme" content="light dark">' in html
    assert "cheeti.theme" in html and "prefers-color-scheme: dark" in html
    assert html.index("cheeti.theme") < html.index("/static/app/main.js")


def test_settings_has_the_theme_toggle() -> None:
    page = js("pages/settings.js")
    assert 'role="radiogroup"' in page and "data-theme-opt" in page
    theme = js("lib/theme.js")
    assert "cheeti.theme" in theme
    assert '["system", "System"' in theme and '["light", "Light"' in theme and '["dark", "Dark"' in theme


def test_reduced_motion_turns_the_new_motion_off() -> None:
    block = APP_CSS[APP_CSS.rindex("@media (prefers-reduced-motion: reduce)"):]
    for name in (".stagger", ".ok-check", "::view-transition"):
        assert name in block, name


def test_no_banned_colours_in_new_files() -> None:
    banned = re.compile(r"indigo|purple|violet|#3730a3|#4f46e5|\bblue-\d", re.I)
    for name in ("components/kit.js", "lib/meter.js", "lib/theme.js"):
        assert not banned.search(js(name)), name


# ---------------------------------------------------------------- one component kit

def test_kit_exports_the_components() -> None:
    kit = js("components/kit.js")
    for name in ("btn", "statusPill", "avatar", "listRow", "moneyFig", "countTo", "scoreRing", "okCheck", "emptyArt", "buzz"):
        assert re.search(rf"export function {name}\b", kit), name


@pytest.mark.parametrize("status", ["due", "held", "released", "disputed", "overdue", "rented", "sold"])
def test_status_pills_have_a_look(status: str) -> None:
    assert f".pill-{status}" in APP_CSS


def test_buzz_respects_reduced_motion_and_support() -> None:
    kit = js("components/kit.js")
    body = kit[kit.index("export function buzz"):]
    body = body[:body.index("\n}")]
    assert "navigator.vibrate" in body and "reducedMotion()" in body


def test_old_avatar_markup_is_gone() -> None:
    for path in APP_JS.rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert 'class="avatar w-' not in text, path.name


def test_kit_and_new_libs_are_served_and_reachable(web: TestClient) -> None:
    for name in ("components/kit.js", "lib/meter.js", "lib/theme.js"):
        assert web.get(f"/static/app/{name}").status_code == 200, name
    assert 'from "./components/kit.js"' in js("main.js")
    assert 'from "../lib/meter.js"' in js("pages/talk.js")
    assert 'from "../lib/theme.js"' in js("pages/settings.js")


def test_talk_orb_listens_to_a_real_analyser() -> None:
    meter = js("lib/meter.js")
    assert "createAnalyser" in meter and "getUserMedia" in meter
    assert "getTracks().forEach" in meter          # the mic is released when the meter stops


def test_view_transitions_have_a_fallback() -> None:
    router = js("router.js")
    assert "document.startViewTransition" in router
    assert "Boolean(document.startViewTransition)" in router


# ---------------------------------------------------------------- classic page "/"

def test_classic_page_has_the_sharper_hero(web: TestClient) -> None:
    html = web.get("/").text
    assert "Cheeti" in html
    assert 'href="/app"' in html
    assert "Watch 60-sec demo" in html and 'href="/app#/home?tour=1"' in html
    assert 'id="hero-mic"' in html                   # fx.js + app.js still find it


def test_classic_page_has_steps_promises_pricing_and_safesplit(web: TestClient) -> None:
    html = web.get("/").text
    for step in ("<h3>Speak</h3>", "<h3>Check</h3>", "<h3>Send</h3>"):
        assert step in html
    for line in PROMISES:
        assert line in html, line
    assert "₹499/month" in html and "₹1,999/month" in html
    assert "Cheeti SafeSplit" in html and "Cheeti never touches it" in html


def test_watch_demo_link_starts_the_tour() -> None:
    main = js("main.js")
    assert "tour=1" in main and "startTour" in main
