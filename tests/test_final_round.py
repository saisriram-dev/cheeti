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


# ------------------------------------------------------------------ 2. Trust card on incoming requests


def _demo(broker_id: str) -> TestClient:
    web = TestClient(app)
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200
    return web


def test_incoming_request_and_blind_match_both_carry_a_trust_card() -> None:
    judge = TestClient(app)
    assert judge.post("/api/demo/judge", json={}).status_code == 200      # Ravi, demo histories
    opp = judge.get("/api/network/opportunities").json()[0]
    assert {"level", "score", "reasons"} <= set(opp["trust"])            # requester's blind card
    assert judge.post("/api/network/request", json={"opp_id": opp["opp_id"]}).status_code == 201
    incoming = _demo("B02").get("/api/network/requests").json()
    assert incoming and incoming[0]["status"] == "requested"
    card = incoming[0]["trust"]
    assert card["level"] == "Trusted" and card["score"] == 90
    assert 3 <= len(card["reasons"]) <= 4
    assert "Ravi" not in str(card)                                       # still blind


def test_request_card_puts_the_trust_card_right_above_accept() -> None:
    page = js("pages/network.js")
    req = page[page.index("function requestCard"):page.index("function partnerBlock")]
    assert req.index('trustCard(trustOf(r), { title: "Requesting broker\'s trust" })') < req.index("${decide}")
    opp = page[page.index("function oppCard"):]
    assert 'trustCard(trustOf(o), { title: "Listing broker\'s trust" })' in opp
    helper = page[page.index("export function trustOf"):page.index("function oppCard")]
    assert "x.trust_band" in helper and "trustChip" not in page            # never just a chip


# ------------------------------------------------------------------ 3. Speed


def test_hot_path_skips_gemini_when_must_fields_are_there(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import llm
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    asked = []
    monkeypatch.setattr(llm, "ask", lambda text, today, fields, timeout=None: asked.append(timeout) or {})
    full = {"bhk": 2, "locality": "Kondapur", "rent": 28000, "deal": "rent", "deposit": None}
    llm.fill(full, {"bhk", "locality", "rent"}, "2bhk Kondapur rent 28k", None, hot=True)
    assert asked == []                                       # nothing MUST missing: no call
    llm.fill({**full, "locality": None}, {"bhk", "rent"}, "2bhk rent 28k", None, hot=True)
    assert asked == [llm.HOT_TIMEOUT_S] == [2.0]             # MUST missing: asked, 2 s cap
    llm.fill(full, {"bhk", "locality", "rent"}, "2bhk Kondapur rent 28k", None)
    assert asked[-1] is None                                 # typed text: unchanged behaviour


def test_tts_splits_long_text_into_parallel_sentences_and_keeps_short_text_whole() -> None:
    from app import tts
    assert tts.pieces("Kondapur lo 2BHK, rent 28,000. Correct-aa?") == ["Kondapur lo 2BHK, rent 28,000. Correct-aa?"]
    long = " ".join(f"Sentence number {i} has some words in it." for i in range(8))
    parts = tts.pieces(long)
    assert len(parts) > 1 and all(len(p) <= tts.PIECE_CHARS + 45 for p in parts)
    assert " ".join(parts) == long


def test_sarvam_calls_share_one_keep_alive_client() -> None:
    import asyncio
    from app import sarvam

    async def twice():
        return sarvam.client() is sarvam.client()
    assert asyncio.run(twice())
    for name in ("stt.py", "tts.py"):
        src = (APP_JS.parents[1] / name).read_text(encoding="utf-8")
        assert "sarvam.client()" in src and "async with httpx.AsyncClient" not in src
