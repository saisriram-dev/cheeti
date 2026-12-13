"""F12 (finale day): Bengaluru mode. Kannada-English + Bengaluru areas, demo broker B03."""

import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import areas, auth, config, entitlements, pipeline, store, stt, talk, trust, tts
from app.main import app
from app.parse import parse_listing, parse_requirement, use_city
from app.share import client_message, listing_readback

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = {s["id"]: s for s in json.loads(
    (ROOT / "app" / "fixtures" / "samples_finale.json").read_text(encoding="utf-8"))}
TODAY = date(2026, 12, 13)


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, today = 13 Dec 2026, no leftover talk sessions."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: TODAY)
    talk.reset()


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def as_broker(web: TestClient, broker_id: str) -> TestClient:
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200
    return web


# ---------------------------------------------------------------- the parser


def test_k1_listing_kannada_english() -> None:
    with use_city("Bengaluru"):
        for text in (SAMPLES["k1"]["transcript_original"], SAMPLES["k1"]["transcript_en"]):
            data, found = parse_listing(text, TODAY)
            assert data["locality"] == "Koramangala" and data["bhk"] == 2
            assert (data["rent"], data["deposit"], data["floor"]) == (38000, 200000, 2)
            assert (data["parking"], data["tenant"]) == ("car", "family")
            assert data["available_from"] == "2026-12-15" and data["deal"] == "rent"
            assert {"rent", "deposit", "locality"} <= found


def test_k2_requirement_kannada_english() -> None:
    with use_city("Bengaluru"):
        req, _found = parse_requirement(SAMPLES["k2"]["transcript_original"], TODAY)
    assert req["name"] == "Arun" and req["bhk"] == [2]
    assert req["localities"] == ["Koramangala", "HSR Layout"]
    assert (req["budget"], req["parking"]) == (40000, "car")


@pytest.mark.parametrize("words, value", [
    ("ippattu aidu saavira", 25000), ("moovattu entu saavira", 38000),
    ("nalavattu saavira", 40000), ("eradu laksha", 200000), ("hattombattu saavira", 19000),
    ("ondu laksha ippattu saavira", 120000), ("embattu laksha", 8000000),
])
def test_kannada_numbers(words: str, value: int) -> None:
    data, _ = parse_listing(f"Koramangala alli 2BHK, baadige {words}", TODAY)
    assert (data.get("rent") or data.get("price")) == value


def test_kannada_words() -> None:
    with use_city("Bengaluru"):
        data, _ = parse_listing("HSR alli 1BHK ide, baadige ippattu aidu saavira, aaru tingalu "
                                "advance, mooraneya floor, bachelors ok", TODAY)
        sale, _ = parse_listing("Whitefield alli 3BHK maarata, price ondu koti", TODAY)
        req, _ = parse_requirement("Client Meghana, 1BHK beku, BTM athava HSR, "
                                   "budget ippattu saavira varege", TODAY)
    assert data["locality"] == "HSR Layout" and data["deposit"] == 6 * 25000
    assert (data["floor"], data["tenant"]) == (3, "any")
    assert sale["deal"] == "sale" and sale["price"] == 10_000_000
    assert req["localities"] == ["BTM Layout", "HSR Layout"] and req["budget"] == 20000


def test_city_decides_the_areas() -> None:
    data, _ = parse_listing("Kondapur lo 2BHK rent 25000", TODAY)
    assert data["locality"] == "Kondapur"                         # Hyderabad, unchanged
    data, _ = parse_listing("HSR alli 2BHK, baadige 25000", TODAY)
    assert data["locality"] is None                               # not a Hyderabad area
    with use_city("Bengaluru"):
        data, _ = parse_listing("HSR alli 2BHK, baadige 25000", TODAY)
        assert data["locality"] == "HSR Layout"
        data, _ = parse_listing("Kondapur lo 2BHK rent 25000", TODAY)
        assert data["locality"] is None


def test_hyderabad_broker_kondapur_bengaluru_broker_hsr(web: TestClient) -> None:
    assert areas.resolve("Kondapur", "B01") == "Kondapur"
    assert areas.resolve("HSR", "B01") is None
    assert areas.resolve("HSR", "B03") == "HSR Layout"
    assert areas.resolve("Kondapur", "B03") is None
    out = web.post("/api/text", json={"text": "Kondapur lo 2BHK, rent 25000", "kind": "listing"})
    assert out.json()["listing"]["locality"] == "Kondapur"        # no session = B01 = Hyderabad
    as_broker(web, "B03")
    out = web.post("/api/text", json={"text": "HSR alli 2BHK ide, baadige 30000", "kind": "listing"})
    body = out.json()
    assert out.status_code == 200 and body["listing"]["locality"] == "HSR Layout"
    assert body["language"] == "kn-en"


# ---------------------------------------------------------------- demo broker B03


def test_b03_namma_homes(web: TestClient) -> None:
    brokers = {b["id"]: b for b in web.get("/api/demo/brokers").json()}
    assert brokers["B03"]["name"] == "Namma Homes (demo)" and brokers["B03"]["city"] == "Bengaluru"
    as_broker(web, "B03")
    me = web.get("/api/me").json()
    assert (me["id"], me["city"], me["language"]) == ("B03", "Bengaluru", "kn-en")
    assert {item["id"] for item in web.get("/api/listings").json()} >= {"LK01", "LK05"}
    with store.connect(write=False) as conn:              # a demo on stage never hits a limit
        assert conn.execute("SELECT plan FROM brokers WHERE id = 'B03'").fetchone()[0] == "pro"


def test_b03_added_to_an_older_db() -> None:
    auth.ensure_demo_brokers()
    with store.connect() as conn:                 # an F11 DB: only B01 and B02
        conn.execute("DELETE FROM listings WHERE broker_id = 'B03'")
        conn.execute("DELETE FROM clients WHERE broker_id = 'B03'")
        conn.execute("DELETE FROM brokers WHERE id = 'B03'")
    auth._brokers_ready.clear()
    auth.ensure_demo_brokers()
    assert auth.get_broker("B03")["city"] == "Bengaluru"
    assert len(store.list_listings("B03")) == 5 and len(store.list_clients("B03")) == 4
    assert len(store.list_listings("B01")) == 8                   # B01 untouched


def test_b03_reset(web: TestClient) -> None:
    as_broker(web, "B03")
    web.post("/api/text", json={"text": "HSR alli 2BHK ide, baadige 30000", "kind": "listing"})
    assert len(web.get("/api/listings").json()) == 6
    assert web.post("/api/demo/reset").status_code == 200
    assert {item["id"] for item in web.get("/api/listings").json()} == {
        "LK01", "LK02", "LK03", "LK04", "LK05"}


def test_samples_for_bengaluru_brokers(web: TestClient) -> None:
    ids = [s["id"] for s in web.get("/api/samples?all=1").json()]
    assert "hi1" in ids and "k1" not in ids                       # B01: Hyderabad samples
    assert [s["id"] for s in web.get("/api/samples").json()] == ["s1", "s2", "s3", "s4", "s5"]
    as_broker(web, "B03")
    shown = web.get("/api/samples?all=1").json()
    assert [(s["id"], s["language"]) for s in shown] == [("k1", "kn-en"), ("k2", "kn-en")]


def test_k1_and_k2_sample_buttons_as_b03(web: TestClient) -> None:
    as_broker(web, "B03")
    k2 = web.post("/api/samples/k2/run").json()           # before k1: k1 adds a twin of LK01
    req = k2["requirement"]
    assert req["name"] == "Arun" and req["localities"] == ["Koramangala", "HSR Layout"]
    assert req["budget"] == 40000 and req["parking"] == "car" and req["bhk"] == [2]
    assert k2["matches"][0]["listing_id"] == "LK01"
    assert k2["readback"]["kn"].startswith("Guru, client Arun ge")
    k1 = web.post("/api/samples/k1/run").json()
    listing = k1["listing"]
    assert (listing["locality"], listing["bhk"], listing["rent"], listing["deposit"]) == (
        "Koramangala", 2, 38000, 200000)
    assert k1["language"] == "kn-en" and k1["readback"]["kn"].startswith("Koramangala alli 2BHK")
    assert "Visit ge reply maadi." in k1["share"]["text"]
    assert k1["possible_duplicate"]                        # the twin of LK01 is flagged


def test_kn_requirement_tops_lk01_directly() -> None:
    auth.ensure_demo_brokers()
    k2 = SAMPLES["k2"]
    out = pipeline.run_requirement(k2["transcript_en"], k2["transcript_original"], "sample",
                                   "kn-en", two_readers=True, broker_id="B03")
    assert out["matches"][0]["listing_id"] == "LK01"


# ---------------------------------------------------------------- replies in Kannada-English


def test_readback_and_client_line() -> None:
    listing = {"deal": "rent", "bhk": 2, "locality": "Koramangala", "rent": 38000}
    fields = [{"name": n, "value": listing[n], "status": "green"} for n in ("bhk", "locality", "rent")]
    assert listing_readback(listing, fields)["kn"] == "Koramangala alli 2BHK, baadige 38,000. Sari na?"
    text = client_message(listing, "Arun (sample)", "kn-en")
    assert "Koramangala alli 2BHK baadige ge ide — ₹38,000. Visit ge reply maadi." in text
    assert "adde ki undi" not in text


def test_language_codes() -> None:
    assert stt.LANGUAGES["kn-IN"] == "kn-en"
    assert stt.language_of(["kn-IN", "kn-IN", "en-IN"]) == ("kn-en", "kn-IN")
    assert tts.language_code("kn-en") == "kn-IN" and tts.language_code("kn") == "kn-IN"
    assert pipeline.detect_language("Koramangala alli 2BHK ide") == "kn-en"
    assert pipeline.detect_language("Kondapur lo 2BHK undi") == "te-en"
    assert "kn-en" in config.health()["languages"]


def test_health_lists_kannada(web: TestClient) -> None:
    assert web.get("/api/health").json()["languages"] == ["te-en", "hi-en", "en", "kn-en"]


def test_plan_limit_and_safesplit_in_kannada() -> None:
    body = entitlements.PlanLimit("active_listing", 10, 10).payload()
    assert body["say"]["kn"].startswith("Free plan alli 10 active listings")
    assert trust._say_key("kn-en") == "kn"
    terms = {"parties": {"client_broker": {"name": "Namma Homes (demo)"},
                         "listing_broker": {"name": "Sri Homes (demo)"}},
             "client_first_name": "Arun", "listing": {"locality": "Koramangala", "bhk": 2},
             "split": {"client_broker_pct": 50, "listing_broker_pct": 50},
             "fees": {"client_broker_pct": 1, "listing_broker_pct": 2}, "protection_days": 90}
    lines = trust._lines(terms)["kn"]
    assert len(lines) == 5 and "Koramangala 2BHK" in lines[0] and "dina" in lines[2]


# ---------------------------------------------------------------- Talk mode in Kannada-English


def talk_turn(web: TestClient, sid: str, text: str) -> dict:
    res = web.post("/api/talk/turn", json={"session_id": sid, "text": text})
    assert res.status_code == 200, res.text
    return res.json()


def test_kannada_talk_mode(web: TestClient) -> None:
    as_broker(web, "B03")
    start = web.post("/api/talk/start", json={"kind": "listing"}).json()
    assert start["language"] == "kn-en" and start["say"]["kn"] == "Heli guru, yaava property?"
    sid = start["session_id"]
    out = talk_turn(web, sid, "Koramangala alli 2BHK ide")
    assert (out["asking"], out["language"]) == ("rent", "kn-en")
    assert out["say"]["kn"] == "Baadige eshtu?"
    out = talk_turn(web, sid, "moovattu entu saavira")
    assert out["asking"] == "extras" and out["say"]["kn"] == "Innenu? Deposit, parking?"
    out = talk_turn(web, sid, "illa")
    assert out["state"] == "confirm" and out["say"]["kn"].endswith("Save maadla?")
    assert out["say"]["kn"].startswith("Koramangala alli 2BHK, baadige 38,000")
    out = talk_turn(web, sid, "houdu")
    assert out["state"] == "saved"
    saved = out["result"]["listing"]
    assert (saved["locality"], saved["bhk"], saved["rent"]) == ("Koramangala", 2, 38000)
    assert out["say"]["kn"].startswith("Save aaytu!")
    assert any(item["id"] == saved["id"] for item in web.get("/api/listings").json())


def test_kannada_talk_no_then_fix(web: TestClient) -> None:
    as_broker(web, "B03")
    sid = web.post("/api/talk/start", json={"kind": "listing"}).json()["session_id"]
    talk_turn(web, sid, "HSR alli 1BHK ide, baadige ippattu saavira")
    out = talk_turn(web, sid, "ashte")
    assert out["state"] == "confirm"
    out = talk_turn(web, sid, "illa, ippattu eradu saavira")
    assert out["state"] == "confirm" and "22,000" in out["say"]["kn"]
    assert talk_turn(web, sid, "sari")["state"] == "saved"


def test_telugu_talk_has_no_kannada_lines(web: TestClient) -> None:
    start = web.post("/api/talk/start", json={"kind": "listing"}).json()
    assert "kn" not in start["say"] and start["language"] == "te-en"
