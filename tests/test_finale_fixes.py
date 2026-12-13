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


# ------------------------------------------------------------------ 2. Export JSON really downloads


def test_export_is_a_named_json_attachment() -> None:
    res = TestClient(app).get("/api/me/export")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/json")
    assert 'attachment; filename="cheeti-B01.json"' == res.headers["content-disposition"]
    assert res.headers["cache-control"] == "no-store"
    assert isinstance(res.json(), dict)


def test_export_saves_a_blob_with_a_filename_and_survives_a_slow_server() -> None:
    lib = js("lib/download.js")
    assert "link.download = filename" in lib and "document.body.appendChild(link)" in lib
    assert "KEEP_MS = 60000" in lib                      # Android reads the blob after the click
    assert "navigator.userActivation" in lib
    page = js("pages/privacy.js")
    assert 'new Blob([await res.text()], { type: "application/json" })' in page
    assert "deliverFile(blob, name)" in page              # final round: saveBlob inside a fallback chain
    assert 'download: name, label: "Save file"' in page  # the tap expired: one more tap saves it
    assert "if (download) go.download = download" in js("ui.js")


# ------------------------------------------------------------------ 3. every sidebar item on a phone


def test_more_sheet_lists_every_sidebar_item_below_the_desktop_breakpoint() -> None:
    import re

    shell = js("components/shell.js")
    css = js("app.css")
    # the sheet is built from the very lists the sidebar uses, so a new sidebar item shows up in it
    body = shell[shell.index("function moreSheetBody"):shell.index("export function openMoreSheet")]
    for group in ('TABS.filter((t) => t[0] !== "more")', "SIDE_EXTRA", "SIDE_MORE"):
        assert group in body
    side = shell[shell.index("function sideNav"):shell.index("/* Phone / tablet")]
    assert {"TABS", "SIDE_EXTRA", "SIDE_MORE"} <= set(re.findall(r"\b(TABS|SIDE_EXTRA|SIDE_MORE)\.map", side))
    assert 'href="#/more"' in body                          # the full More page (plan, demo, log out)
    # the More tab opens it exactly where the tab bar shows (the side nav takes over at 1024px)
    assert 'matchMedia("(max-width: 1023.98px)")' in shell
    assert "@media (min-width: 1024px) {\n  .tabbar { display: none; }" in css
    assert "#tabbar a[href=\"#/more\"]" in shell and "openMoreSheet();" in shell
    assert ".more-grid { display: grid;" in css and "min-height: 72px" in css   # 44px+ touch targets


# ------------------------------------------------------------------ 4. phones: no heavy effects

PHONE = "(max-width: 640px), (hover: none) and (pointer: coarse)"
STATIC = APP_JS.parent


def test_finger_scroll_does_not_wake_the_mic_bars() -> None:
    studio = js("lib/studio.js")
    bind = studio[studio.index("function bindField"):]
    assert 'if (e.pointerType !== "mouse") return;' in bind.split('card.addEventListener("pointerleave"')[0]
    # touch screens: the idle loop checks 4x a second instead of every frame
    assert "if (!busy && !finePointer()) { loopId = setTimeout(" in studio


def test_app_phones_drop_looping_effects_blur_and_scroll_reveals() -> None:
    css = js("studio.css")
    block = css[css.index("10. phones"):]
    assert f"@media {PHONE} {{" in block
    for needle in (".ap-aur", ".mic-field i", "animation: none !important",          # nothing loops
                   "backdrop-filter: none !important",                               # no live blur
                   "--e-3:",                                                         # short shadows
                   ".app-body .l-grid > *"):                                         # no scroll genie
        assert needle in block, needle


def test_landing_phones_get_the_still_page_without_the_motion_library(web=None) -> None:
    page = TestClient(app).get("/").text
    head = page[:page.index("</head>")]
    assert f'window.matchMedia("{PHONE}").matches) d.classList.add("lp-lite")' in head
    assert 'd.classList.contains("lp-lite") || window.matchMedia("(prefers-reduced-motion: reduce)").matches) { d.classList.add("no-fx")' in head
    # GSAP + fx.js load only when the page animates (not phones, not reduced motion), in the old order
    assert '<script src="https://cdn.jsdelivr.net/npm/gsap' not in page
    loader = page[page.index("var MOTION = ["):page.index("})();", page.index("var MOTION = ["))]
    order = ["gsap.min.js", "ScrollTrigger.min.js", "SplitText.min.js", "Flip.min.js", "/static/fx.js"]
    assert [loader.index(x) for x in order] == sorted(loader.index(x) for x in order)
    assert 'if (document.documentElement.classList.contains("no-fx")) return;' in loader
    assert "s.async = false" in loader
    home_js = (STATIC / "home" / "home.js").read_text(encoding="utf-8")
    assert '|| html.classList.contains("lp-lite")' in home_js
    home_css = (STATIC / "home" / "home.css").read_text(encoding="utf-8")
    lite = home_css[home_css.index("16. phones"):]
    assert ".lp-lite body :not(.lp-window, .lp-window *)" in lite and "animation: none !important" in lite
    assert "backdrop-filter: none !important" in lite


# ------------------------------------------------------------------ 5. nothing cut off (laptop sidebar, phone clients)


def test_grid_columns_cannot_grow_past_the_screen() -> None:
    css = js("app.css")
    # a grid column without minmax(0, 1fr) grows to its longest line: client rows were 534px on a 375px phone
    assert ".stack { display: grid; grid-template-columns: minmax(0, 1fr);" in css
    assert ".c-list { display: grid; grid-template-columns: minmax(0, 1fr);" in css
    assert ".app-body .matches { grid-template-columns: minmax(0, 1fr);" in css


def test_filter_chips_wrap_for_a_mouse() -> None:
    assert "@media (hover: hover) and (pointer: fine) { .filters { flex-wrap: wrap; overflow-x: visible; } }" in js("app.css")


def test_side_console_fits_short_laptop_screens_and_can_scroll() -> None:
    css = js("studio.css")
    assert "@media (min-width: 1024px) and (max-height: 900px) {" in css
    assert "@media (min-width: 1024px) and (max-height: 760px) {" in css
    fit = css[css.index("(max-height: 900px)"):]
    assert ".app-body .side-link { min-height: 38px; }" in fit and ".app-body .side-link { min-height: 34px; }" in fit
    assert "scrollbar-width: thin" in fit                     # below ~720px tall it scrolls, visibly


# ------------------------------------------------------------------ 6. slow responses: words at once, cache, keep awake


def test_gemini_answers_are_cached_but_errors_are_not(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date

    from app import llm

    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    calls: list[dict] = []
    replies: list = [{"rent": 28000}, RuntimeError("down"), {"rent": 31000}]

    def fake_post(body: dict) -> dict:
        calls.append(body)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(llm, "_post", fake_post)
    day = date(2026, 12, 13)
    first = llm.ask("Kondapur lo 2BHK, 28 velu", day, ["rent"])
    again = llm.ask("Kondapur lo 2BHK, 28 velu", day, ["rent"])
    assert first == again == {"rent": 28000} and len(calls) == 1          # same request: no second call
    again["rent"] = 1                                                       # callers can't change the cache
    assert llm.ask("Kondapur lo 2BHK, 28 velu", day, ["rent"]) == {"rent": 28000}
    assert llm.ask("Madhapur 1BHK", day, ["rent"]) == {} and len(calls) == 2   # error -> rules only
    assert llm.ask("Madhapur 1BHK", day, ["rent"]) == {"rent": 31000} and len(calls) == 3   # not cached: asks again
    llm.clear_cache()
    assert not llm._cache


def test_voice_and_save_actions_show_words_at_once() -> None:
    prog = js("lib/progress.js")
    for kind in ("note:", "text:", "client:", "update:"):
        assert kind in prog
    assert "Reading your voice note…" in prog and "Matching to your clients…" in prog
    assert "show(steps[0][1]);" in prog                                     # the first word on the tap
    assert 'progress(mic.setWorking, steps)' in js("pages/home.js")
    assert 'makeListing(() => sendNote(blob, name, "listing"), "voice note", "note")' in js("pages/home.js")
    assert 'progress((text) => { line.textContent = text; }, "client")' in js("pages/ask.js")
    assert 'progress((words) => { line.textContent = words; }, "update")' in js("pages/update.js")
    assert 'progress((words) => { btn.textContent = words; }, "client")' in js("components/addClient.js")
    assert 'progress(working, "update")' in js("pages/listing.js")
    # small mics: Sarvam reads the recording before the page gets words, so say it during that wait
    voice = js("voice.js")
    assert voice.index("if (opts.onReading) opts.onReading(true);") < voice.index("transcribe(blob, name).then(")
    assert '"Reading your voice note…"' in js("components/mic.js")


def test_open_pages_keep_the_server_awake() -> None:
    keep = (STATIC / "keepawake.js").read_text(encoding="utf-8")
    assert "var EVERY_MS = 10 * 60 * 1000;" in keep
    assert 'fetch("/api/health", { method: "GET", cache: "no-store", credentials: "omit"' in keep
    assert "setInterval(ping, EVERY_MS);" in keep and '"visibilitychange"' in keep
    web = TestClient(app)
    for page in ("/", "/app"):
        assert '<script src="/static/keepawake.js" defer></script>' in web.get(page).text, page
    assert web.get("/static/keepawake.js").status_code == 200
    assert web.get("/api/health").status_code == 200
