"""F20 UI v2: the Voice Dock, the folding side console, the resizable list | detail split (static checks, offline)."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

APP = Path(__file__).resolve().parents[1] / "app" / "static" / "app"
VOICE_CSS = (APP / "voice.css").read_text(encoding="utf-8")
DOCK_JS = (APP / "components" / "dock.js").read_text(encoding="utf-8")
LAYOUT_JS = (APP / "lib" / "layout.js").read_text(encoding="utf-8")
SHELL_JS = (APP / "components" / "shell.js").read_text(encoding="utf-8")
MAIN_JS = (APP / "main.js").read_text(encoding="utf-8")
BANNED = re.compile(r"indigo|purple|violet|#3730a3|#4f46e5|\bblue-\d", re.IGNORECASE)


def test_app_page_has_the_dock_and_loads_the_voice_layer_last() -> None:
    html = TestClient(app).get("/app").text
    assert 'id="dock" class="dock" role="region" aria-label="Speak to Cheeti" hidden' in html
    assert html.index("/static/app/studio.css") < html.index("/static/app/voice.css")
    assert 'localStorage.getItem("cheeti.rail")' in html          # the rail is set before the first paint
    assert TestClient(app).get("/static/app/voice.css").status_code == 200


def test_main_starts_dock_and_layout_after_the_router() -> None:
    assert 'import { startDock } from "./components/dock.js"' in MAIN_JS
    assert 'import { startLayout } from "./lib/layout.js"' in MAIN_JS
    assert MAIN_JS.index("start(drawShell)") < MAIN_JS.index("startDock()") < MAIN_JS.index("startLayout()")


def test_dock_only_presses_the_pages_own_voice_buttons() -> None:
    # no logic of its own: no API calls, it clicks the big mic (Home) or the page's mini mic (Ask, Update)
    assert "api(" not in DOCK_JS and "fetch(" not in DOCK_JS
    assert '#view [data-action="big-mic"], #view .mini-mic' in DOCK_JS
    assert "el.click();" in DOCK_JS and 'location.hash = "#/home"' in DOCK_JS
    assert 'attributeFilter: ["aria-pressed"]' in DOCK_JS          # mirrors the real recording state
    assert "IntersectionObserver" in DOCK_JS                       # tucks away while the big mic is on screen


def test_dock_markup_is_accessible_and_keeps_the_old_hooks() -> None:
    body = SHELL_JS[SHELL_JS.index("function dockHTML"):SHELL_JS.index("function sideNav")]
    assert 'class="side-cta" data-side-cta data-dock-mic aria-label="Speak a listing"' in body
    assert 'aria-live="polite"' in body and "data-dock-type" in body and 'href="#/talk"' in body
    assert 'dock.hidden = bare || name === "talk"' in SHELL_JS


def test_rail_and_split_are_keyboard_reachable_and_remembered() -> None:
    assert '"cheeti.rail"' in LAYOUT_JS and '"cheeti.split"' in LAYOUT_JS and '"cheeti.split.fold"' in LAYOUT_JS
    assert 'role="separator" aria-orientation="vertical" tabindex="0"' in LAYOUT_JS
    for key in ("ArrowLeft", "ArrowRight", '"Enter"', '"Home"', 'event.key === "["'):
        assert key in LAYOUT_JS, key
    assert "!typing(event.target)" in LAYOUT_JS                    # "[" while typing stays a "["
    assert "data-rail-toggle aria-pressed" in SHELL_JS


def test_voice_layer_keeps_44px_targets_palette_and_phone_rules() -> None:
    assert not BANNED.search(VOICE_CSS) and not BANNED.search(DOCK_JS) and not BANNED.search(LAYOUT_JS)
    assert ".app-body { --orb: 64px;" in VOICE_CSS                  # the phone mic is 64px
    assert re.search(r"\.rail-btn \{ display: grid; place-items: center; width: 44px; height: 44px;", VOICE_CSS)
    assert re.search(r"\.dock-side \{ display: inline-flex; align-items: center; gap: 6px; min-height: 44px;", VOICE_CSS)
    phones = VOICE_CSS[VOICE_CSS.index("6. phones"):]
    assert "backdrop-filter: none !important" in phones and "animation: none !important" in phones


def test_the_mic_flows_into_the_new_listing() -> None:
    # one view-transition name on both ends: Home's big mic and the listing cover (router skips VT under reduced motion)
    assert ".app-body .big-mic .mic-btn, .app-body .ld-cover { view-transition-name: cheeti-voice; }" in VOICE_CSS
    assert "::view-transition-group(cheeti-voice)" in VOICE_CSS
    # reading state is pure CSS from the mic's own state + words: no new logic
    assert '.mic-card:has(.mic-btn[aria-pressed="false"]):has(.mic-live:not(:empty))' in VOICE_CSS


def test_dock_steps_aside_while_reading_down_and_never_mid_recording() -> None:
    assert "{ passive: true }" in DOCK_JS and "requestAnimationFrame(check)" in DOCK_JS
    assert ".dock.is-away:not(.is-rec):not(:focus-within)" in VOICE_CSS


def test_reduced_motion_stills_the_new_frame() -> None:
    block = VOICE_CSS[VOICE_CSS.rindex("@media (prefers-reduced-motion: reduce)"):]
    for name in (".dock", ".dock-ring", ".shell", ".split-view", "::view-transition-group(cheeti-voice)"):
        assert name in block, name
    assert "transition: none !important; animation: none !important;" in block
