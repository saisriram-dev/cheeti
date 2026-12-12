"""Studio: the landing's look + creative motion on every /app screen, and the cursor + mic bars back on "/" (offline, no keys)."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
APP = STATIC / "app"
STUDIO_CSS = (APP / "studio.css").read_text(encoding="utf-8")
STUDIO_JS = (APP / "lib" / "studio.js").read_text(encoding="utf-8")
SHELL_JS = (APP / "components" / "shell.js").read_text(encoding="utf-8")
MIC_JS = (APP / "components" / "mic.js").read_text(encoding="utf-8")
HOME_CSS = (STATIC / "home" / "home.css").read_text(encoding="utf-8")
HOME_JS = (STATIC / "home" / "home.js").read_text(encoding="utf-8")
BANNED = re.compile(r"indigo|purple|violet|#3730a3|#4f46e5|\bblue-\d", re.I)


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


# ---------------------------------------------------------------- /app: the studio layer is wired in

def test_app_html_loads_studio_after_app_css_and_paints_the_glow(web: TestClient) -> None:
    html = web.get("/app").text
    assert html.index("/static/app/app.css") < html.index("/static/app/studio.css")
    assert '<div class="ap-bg" aria-hidden="true">' in html
    for part in ("ap-grid", "ap-aur a1", "ap-aur a2", "ap-grain", "ap-spot"):
        assert part in html, part
    assert web.get("/static/app/studio.css").status_code == 200
    assert web.get("/static/app/lib/studio.js").status_code == 200


def test_main_starts_the_studio_after_the_router() -> None:
    main = (APP / "main.js").read_text(encoding="utf-8")
    assert 'import { startStudio } from "./lib/studio.js"' in main
    assert main.index("start(drawShell)") < main.index("startStudio()")


def test_studio_designs_light_and_dark_and_keeps_the_palette() -> None:
    assert 'html[data-theme="dark"] .app-body {' in STUDIO_CSS
    for name in ("--e-1", "--e-2", "--e-3"):
        assert f"{name}:" in STUDIO_CSS, name
    assert not BANNED.search(STUDIO_CSS)
    assert not BANNED.search(STUDIO_JS)


def test_reduced_motion_stops_the_studio() -> None:
    block = STUDIO_CSS[STUDIO_CSS.rindex("@media (prefers-reduced-motion: reduce)"):]
    for name in (".ap-aur", ".ap-cur-dot", ".ap-ping", ".mic-field i", "[data-page-title]", ".money-card"):
        assert name in block, name
    assert "reduced()" in STUDIO_JS and "prefers-reduced-motion: reduce" in STUDIO_JS


def test_cursor_and_magnets_need_a_fine_pointer() -> None:
    body = STUDIO_JS[STUDIO_JS.index("function pointerFx"):]
    body = body[:body.index("\n}\n")]
    assert "if (!finePointer() || reduced()) return;" in body
    assert '"Speak"' in STUDIO_JS and "document.body.append(" in body   # overlays live on <body>, never inside the page


def test_frame_has_the_theme_switch_and_the_speak_card() -> None:
    assert 'from "../lib/theme.js"' in SHELL_JS
    assert "data-theme-cycle" in SHELL_JS and "aria-label=\"Theme: ${label}. Switch to ${next[1]}\"" in SHELL_JS
    assert 'class="side-cta" data-side-cta' in SHELL_JS and "Speak a listing" in SHELL_JS
    for hook in ("#topbar", "#tabbar", "#sidenav", "data-bell", "top-lock"):
        assert hook in SHELL_JS, hook


def test_big_mic_carries_the_mic_pattern() -> None:
    assert 'class="mic-field" data-mic-field aria-hidden="true"' in MIC_JS
    assert MIC_JS.index("${MIC_FIELD}") < MIC_JS.index('class="mic-wrap big-mic"')
    assert "[data-wave] span" in STUDIO_JS     # the bars follow the real voice level while recording


def test_tap_targets_stay_44px_in_the_new_frame() -> None:
    assert re.search(r"\.top-theme \{[^}]*width: 44px; height: 44px;", STUDIO_CSS)


# ---------------------------------------------------------------- "/": cursor + mic bars are back

def test_home_has_the_mic_bars_in_hero_and_final(web: TestClient) -> None:
    html = web.get("/").text
    assert html.count('class="lp-micbars" data-bars aria-hidden="true"') == 2
    hero = html[html.index('<section id="top"'):html.index("</section>", html.index('<section id="top"'))]
    assert "data-bars" in hero and hero.count("<i style=\"--h:") == 72


def test_home_js_brings_back_cursor_bars_wave_and_pings() -> None:
    for name in ("initCursor", "initBars", "initHeadWave", "initPings"):
        assert f"function {name}()" in HOME_JS, name
        assert name in HOME_JS[HOME_JS.index("function boot()"):], name
    assert '"Speak"' in HOME_JS and "cheeti:listening" in HOME_JS
    assert len(HOME_JS.encode("utf-8")) < 25_000


def test_home_play_styles_respect_reduced_motion() -> None:
    for name in (".lp-micbars", ".cur-dot", ".cur-ring", ".lp-ping", "html.has-cursor"):
        assert name in HOME_CSS, name
    tail = HOME_CSS[HOME_CSS.index("15b. play"):]
    block = tail[tail.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".cur-dot, .cur-ring, .lp-ping { display: none !important; }" in block
    assert not BANNED.search(HOME_CSS) and not BANNED.search(HOME_JS)


# ---------------------------------------------------------------- smooth native scrolling + scroll-driven genie

def test_scrolling_is_native_not_lenis(web: TestClient) -> None:
    html = web.get("/").text
    assert "lenis" not in html.lower()                       # the main-thread scroller is gone
    fx = (STATIC / "fx.js").read_text(encoding="utf-8")
    assert "new window.Lenis" not in fx
    assert 'scrollIntoView({ behavior: "smooth", block })' in fx and 'behavior: "smooth" })' in fx
    assert "@media (prefers-reduced-motion: no-preference) { html { scroll-behavior: smooth; } }" in HOME_CSS


def test_bars_hold_still_while_scrolling() -> None:
    assert "now - scrolledAt < 160" in HOME_JS
    assert "!recording && now - scrolledAt < 160" in STUDIO_JS


@pytest.mark.parametrize("which,keyframes", [("home", "@keyframes lp-genie"), ("app", "@keyframes ap-genie")])
def test_genie_scroll_animations_run_on_scroll_timelines_and_respect_reduced_motion(which: str, keyframes: str) -> None:
    css = HOME_CSS if which == "home" else STUDIO_CSS
    assert keyframes in css
    block = css[css.index("@supports (animation-timeline: view()) {") + 40:]
    assert block.index("@media (prefers-reduced-motion: no-preference)") < block.index("animation-timeline: view();")
    genie = css[css.index(keyframes):]
    genie = genie[:genie.index("} }") + 3]
    assert "transform" not in genie                          # only translate/scale/clip-path: tilt keeps working


def test_home_has_a_scroll_progress_line_and_keeps_the_workspace_unanimated(web: TestClient) -> None:
    assert '<div class="lp-progress" aria-hidden="true"></div>' in web.get("/").text
    assert "animation-timeline: scroll(root)" in HOME_CSS
    assert ".lp-window {" not in HOME_CSS[HOME_CSS.index("15c. scroll-driven"):HOME_CSS.index("16. reduced motion")]
