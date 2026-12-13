"""F07: accuracy 2.0 (more areas, learned areas, confidence) + Hindi-English."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import pipeline, stt, talk
from app.main import app
from app.parse import (heard_numbers, listing_fields, localities, normalise, parse_full,
                       parse_listing, parse_requirement, tokenize)
from app.share import client_message, listing_readback

ROOT = Path(__file__).resolve().parents[1]
FINALE = {s["id"]: s for s in json.loads(
    (ROOT / "app/fixtures/samples_finale.json").read_text("utf-8"))}
TODAY = "2026-12-09"


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today, no leftover talk sessions."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: date(2026, 12, 9))
    talk.reset()


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def chips(fields: list[dict]) -> dict[str, dict]:
    return {f["name"]: f for f in fields}


# ---------------------------------------------------------------- Hindi-English samples


def test_hi1_listing() -> None:
    data, found = parse_listing(FINALE["hi1"]["transcript_original"], TODAY)
    assert data["deal"] == "rent" and "deal" in found
    assert (data["bhk"], data["locality"], data["rent"], data["deposit"]) == (2, "Kondapur", 25000, 50000)
    assert (data["floor"], data["parking"], data["tenant"]) == (3, "car", "family")
    assert data["available_from"] == "2026-12-15"
    assert data["furnishing"] is None          # "khali hai" = vacant, not unfurnished


def test_hi2_requirement() -> None:
    req, _found = parse_requirement(FINALE["hi2"]["transcript_original"], TODAY)
    assert req["name"] == "Rohan" and req["bhk"] == [2]
    assert req["localities"] == ["Gachibowli", "Madhapur"]
    assert req["budget"] == 30000 and req["parking"] == "car"


def hindi_number(text: str) -> float:
    toks = [t for t in tokenize(normalise(text), hindi=True) if t.is_num]
    assert len(toks) == 1, (text, toks)
    return toks[0].value


def test_every_hindi_number_1_to_100() -> None:
    words = json.loads((ROOT / "app/lang/hi.json").read_text("utf-8"))["numbers"]
    assert set(words.values()) == set(range(1, 100))
    for word, value in words.items():
        assert hindi_number(word) == value, word
    assert hindi_number("sau") == 100


@pytest.mark.parametrize("text, value", [
    ("pachchees hazaar", 25000), ("pachees hazar", 25000), ("dedh lakh", 150000),
    ("dhai laakh", 250000), ("saadhe teen hazaar", 3500), ("sawa lakh", 125000),
    ("paune do", 1.75), ("ek karod", 10_000_000), ("do sau", 200), ("chalis hazaar", 40000),
])
def test_hindi_amounts(text: str, value: float) -> None:
    assert hindi_number(text) == value


@pytest.mark.parametrize("text, field, value", [
    ("Kondapur mein 2BHK, kiraya 20 hazaar hai", "rent", 20000),
    ("Kondapur mein 2BHK, bhada 20 hazaar hai", "rent", 20000),
    ("Kondapur mein 2BHK bechna hai, 80 lakh", "deal", "sale"),
    ("Kondapur mein 2BHK bikau hai", "deal", "sale"),
    ("Kondapur mein 2BHK, kiraya 20 hazaar, jama 60 hazaar", "deposit", 60000),
    ("Kondapur mein 2BHK, kiraya 20 hazaar, security 40000", "deposit", 40000),
    ("Kondapur mein 2BHK hai, pehli manzil", "floor", 1),
    ("Kondapur mein 2BHK hai, dusri manzil", "floor", 2),
    ("Kondapur mein 2BHK hai, chauthi manzil", "floor", 4),
    ("Kondapur mein 2BHK hai, paanchvi manzil", "floor", 5),
    ("Kondapur mein 2BHK hai, gaadi parking hai", "parking", "car"),
    ("Kondapur mein 2BHK hai, sirf family", "tenant", "family"),
    ("Kondapur mein 2BHK hai, bachelors chalega", "tenant", "any"),
    ("Kondapur mein 2BHK hai, bachelors allowed", "tenant", "any"),
    ("Kondapur mein 2BHK hai, sirf bachelors", "tenant", "bachelor"),
    ("Kondapur mein 2BHK hai, turant", "available_from", TODAY),
    ("Kondapur mein 2BHK hai, abhi khali hai", "available_from", TODAY),
    ("Kondapur mein 2BHK hai, 15 December se", "available_from", "2026-12-15"),
])
def test_hindi_words(text: str, field: str, value) -> None:
    assert parse_listing(text, TODAY)[0][field] == value


def test_hindi_requirement_words() -> None:
    req, _ = parse_requirement("Client Amit ko Kondapur ya Madhapur mein 2 ya 3 BHK chahiye, "
                               "budget 35 hazaar tak", TODAY)
    assert req["bhk"] == [2, 3] and req["localities"] == ["Kondapur", "Madhapur"]
    assert req["budget"] == 35000


def test_do_is_english_outside_hindi_text() -> None:
    data, _ = parse_listing("2BHK in Kondapur, do call me, rent 20000", TODAY)
    assert data["rent"] == 20000 and data["bhk"] == 2
    assert not [t for t in tokenize(normalise("do call me")) if t.is_num]


def test_language_detection() -> None:
    assert pipeline.detect_language(FINALE["hi1"]["transcript_original"]) == "hi-en"
    assert pipeline.detect_language("Kondapur mein 2BHK hai") == "hi-en"
    assert pipeline.detect_language("Kondapur lo 2BHK undi, rent 28 velu") == "te-en"
    assert pipeline.detect_language("2BHK in Kondapur for rent") == "en"
    assert pipeline.detect_language("hai") == "en"         # one marker is not enough
    assert stt.language_of(["hi-IN", "hi-IN", None]) == ("hi-en", "hi-IN")


def test_hindi_readback_and_client_line() -> None:
    data, found = parse_listing("Kondapur mein 2BHK, kiraya 25,000, advance 50,000", TODAY)
    said = listing_readback(data, listing_fields(data, found))
    assert said["hi"] == "Kondapur mein 2BHK, kiraya 25,000, advance 50,000. Sahi hai?"
    message = client_message(data, None, "hi-en")
    assert "Kondapur mein 2BHK kiraye ke liye — ₹25,000. Visit ke liye reply karein." in message
    assert "adde ki undi" not in message
    assert "adde ki undi" in client_message(data, None)          # Telugu line by default


def test_hi_sample_runs_with_hindi_readback(web: TestClient) -> None:
    ids = [s["id"] for s in web.get("/api/samples?all=1").json()]
    assert ids == ["s1", "s2", "s3", "s4", "s5", "hi1", "hi2"]
    result = web.post("/api/samples/hi1/run").json()
    assert result["language"] == "hi-en" and result["listing"]["rent"] == 25000
    assert result["readback"]["hi"].startswith("Kondapur mein 2BHK, kiraya 25,000, advance 50,000")
    assert "Visit ke liye reply karein." in result["share"]["text"]
    req = web.post("/api/samples/hi2/run").json()
    assert req["kind"] == "requirement" and req["requirement"]["budget"] == 30000
    assert web.get("/api/samples").json()[-1]["id"] == "s5"     # Round 2 list unchanged


def test_typed_hindi_gets_hindi_language(web: TestClient) -> None:
    res = web.post("/api/text", json={"text": "Kondapur mein 2BHK khali hai, kiraya pachees hazaar",
                                      "kind": "listing"}).json()
    assert res["language"] == "hi-en" and res["listing"]["rent"] == 25000


def test_health_languages(web: TestClient) -> None:
    assert web.get("/api/health").json()["languages"] == ["te-en", "hi-en", "en", "kn-en"]  # + F12


# ---------------------------------------------------------------- localities


def test_locality_file_shape() -> None:
    locs = localities()
    names = {loc["name"] for loc in locs}
    assert len(locs) >= 120 and len(names) == len(locs)
    zones = {loc["zone"] for loc in locs}
    assert {"west", "central", "north", "east", "south", "old city", "outer ring"} <= zones
    for loc in locs:
        assert set(loc["near"]) <= names, loc["name"]     # near names only real entries
    first = {loc["name"]: loc for loc in locs[:29]}        # Round 2 entries kept as they were
    assert first["Kukatpally"]["aliases"] == ["kukatpally", "kukatpalli", "kukat pally", "kphb",
                                              "kphb colony", "k p h b"]
    assert first["Hitech City"]["near"] == ["Madhapur", "Kondapur", "Gachibowli", "Raidurg"]


@pytest.mark.parametrize("said, name", [
    ("dilsukh nagar", "Dilsukhnagar"), ("lb nagar", "LB Nagar"), ("trimulgiri", "Trimulgherry"),
    ("kacheguda", "Kachiguda"), ("lakdi ka pul", "Lakdikapul"), ("golkonda", "Golconda"),
    ("moosarambagh", "Musarambagh"), ("as rao nagar", "AS Rao Nagar"), ("qutbullapur", "Quthbullapur"),
    ("bollaram", "Bolarum"), ("ecil", "ECIL"), ("langar house", "Langar Houz"),
])
def test_new_localities_and_aliases(said: str, name: str) -> None:
    data, _ = parse_listing(f"2BHK in {said}, rent 20000", TODAY)
    assert data["locality"] == name


# ---------------------------------------------------------------- confidence


def test_fuzzy_only_locality_is_amber() -> None:
    data, found, fuzzy = parse_full("2BHK in Shanti Nagar, rent 20000", TODAY)
    assert fuzzy["locality"]["score"] < 0.92
    loc = chips(listing_fields(data, found, fuzzy=fuzzy))["locality"]
    assert loc["status"] == "yellow" and loc["confidence"] < 0.92
    assert "check" in loc["check"] and loc["question"]
    exact = chips(listing_fields(*parse_listing("2BHK in Kondapur, rent 20000", TODAY)))
    assert exact["locality"]["status"] == "green" and exact["locality"]["confidence"] == 1.0
    assert exact["deposit"]["confidence"] is None          # not said


def test_disputed_field_has_low_confidence() -> None:
    data, found = parse_listing("2BHK in Kondapur rent 28000", TODAY)
    rent = chips(listing_fields(data, found, disputed={"rent"}))["rent"]
    assert rent["status"] == "yellow" and rent["confidence"] == 0.5


def test_saved_listing_keeps_amber_fuzzy_field(web: TestClient) -> None:
    res = web.post("/api/text", json={"text": "2BHK in Shanti Nagar, rent 20000",
                                      "kind": "listing"}).json()
    loc = chips(res["fields"])["locality"]
    assert loc["status"] == "yellow" and loc["confidence"] < 0.92
    again = web.get(f"/api/listings/{res['id']}").json()
    assert chips(again["fields"])["locality"]["status"] == "yellow"
    fixed = web.post(f"/api/listings/{res['id']}/fix",
                     json={"field": "locality", "value": "Sanath Nagar"}).json()
    assert chips(fixed["fields"])["locality"]["status"] == "green"


def test_lone_amount_is_a_guess_not_green() -> None:
    data, found, fuzzy = parse_full("Independent house for rent in Alwal, 2 BHK, 15,000", TODAY)
    assert data["rent"] == 15000
    assert chips(listing_fields(data, found, fuzzy=fuzzy))["rent"]["status"] == "yellow"
    rupee, found2, fuzzy2 = parse_full("AVAILABLE 2 BHK ₹31,000 Kondapur", TODAY)
    assert rupee["rent"] == 31000
    assert chips(listing_fields(rupee, found2, fuzzy=fuzzy2))["rent"]["status"] == "green"


def test_sqft_after_the_word() -> None:
    assert parse_listing("2bhk sft 1200 Kondapur rent 30k", TODAY)[0]["area_sqft"] == 1200


def test_heard_numbers_still_work_in_hindi() -> None:
    items = heard_numbers("Kondapur mein 2BHK, kiraya pachchees hazaar hai", TODAY)
    assert {"text": "pachchees hazaar", "value": 25000, "field": "rent"} in items


# ---------------------------------------------------------------- new areas


def test_unknown_area_offers_add_chip(web: TestClient) -> None:
    res = web.post("/api/text", json={"text": "2BHK in Xyzpuram Colony, rent 20000",
                                      "kind": "listing"}).json()
    loc = chips(res["fields"])["locality"]
    assert loc["status"] == "red" and loc["heard"] == "Xyzpuram Colony"
    assert loc["add_label"] == "New area? Add 'Xyzpuram Colony'"


def test_learned_area_is_used_next_time(web: TestClient) -> None:
    first = web.post("/api/text", json={"text": "2BHK in Xyzpuram, rent 20000", "kind": "listing"})
    first = first.json()
    assert first["listing"]["locality"] is None
    res = web.post("/api/areas", json={"name": "xyzpuram", "near": ["Kondapur", "kphb"]})
    assert res.status_code == 201
    assert res.json()["area"] == {"name": "Xyzpuram", "near": ["Kondapur", "Kukatpally"],
                                  "zone": "learned"}
    fixed = web.post(f"/api/listings/{first['id']}/fix",
                     json={"field": "locality", "value": "Xyzpuram"}).json()
    assert fixed["listing"]["locality"] == "Xyzpuram"
    again = web.post("/api/text", json={"text": "Xyzpuram lo 3BHK, rent 30 velu",
                                        "kind": "listing"}).json()
    assert again["listing"]["locality"] == "Xyzpuram"
    assert chips(again["fields"])["locality"]["status"] == "green"
    assert web.get("/api/areas").json()["learned"] == [{"name": "Xyzpuram",
                                                       "near": ["Kondapur", "Kukatpally"]}]
    assert web.post("/api/areas", json={"name": "Xyzpuram"}).json()["existing"] is True


def test_learned_area_is_only_for_that_broker(web: TestClient) -> None:
    web.post("/api/areas", json={"name": "Xyzpuram"})
    other = TestClient(app)
    assert other.post("/api/auth/demo", json={"broker_id": "B02"}).status_code == 200
    res = other.post("/api/text", json={"text": "2BHK in Xyzpuram, rent 20000",
                                        "kind": "listing"}).json()
    assert res["listing"]["locality"] is None
    assert other.get("/api/areas").json()["learned"] == []


@pytest.mark.parametrize("body", [{"name": "1"}, {"name": ""}, {"name": "Ok", "near": ["Atlantis"]},
                                  {"name": "Good Area", "near": "Kondapur"}])
def test_add_area_rejects_bad_input(web: TestClient, body: dict) -> None:
    res = web.post("/api/areas", json=body)
    assert res.status_code == 400 and "error" in res.json()


def test_known_area_is_not_added_twice(web: TestClient) -> None:
    res = web.post("/api/areas", json={"name": "KPHB"})
    assert res.status_code == 200 and res.json() == {"area": {"name": "Kukatpally"}, "existing": True}


# ---------------------------------------------------------------- Talk mode in Hindi


def turn(web: TestClient, sid: str, text: str) -> dict:
    res = web.post("/api/talk/turn", json={"session_id": sid, "text": text})
    assert res.status_code == 200, res.text
    return res.json()


def test_talk_in_hindi(web: TestClient) -> None:
    sid = web.post("/api/talk/start", json={"kind": "listing"}).json()["session_id"]
    out = turn(web, sid, "Kondapur mein 2BHK hai")
    assert (out["language"], out["asking"], out["say"]["hi"]) == ("hi-en", "rent", "Kiraya kitna?")
    out = turn(web, sid, "pachchees hazaar")
    assert out["asking"] == "extras" and out["language"] == "hi-en"
    out = turn(web, sid, "nahi")
    assert out["state"] == "confirm"
    assert out["say"]["hi"] == "Kondapur mein 2BHK, kiraya 25,000. Save karun?"
    out = turn(web, sid, "haan")
    assert out["state"] == "saved"
    assert out["result"]["listing"]["rent"] == 25000 and out["result"]["language"] == "hi-en"


# ---------------------------------------------------------------- eval


def test_eval_writes_results_json(tmp_path: Path) -> None:
    rows = tmp_path / "rows.csv"
    rows.write_text("id,language,kind,text,expected,split\n"
                    'x1,en,listing,"2 BHK in KPHB, rent 30k, bachelors only",'
                    "locality=KPHB;rent=30000;tenant=bachelors,dev\n"
                    'x2,en,listing,"2 BHK in Kondapur, rent 30k, advance 2 months",'
                    "rent=30000;deposit=2months,heldout\n", encoding="utf-8")
    out = tmp_path / "results.json"
    done = subprocess.run([sys.executable, str(ROOT / "eval/run_eval.py"), str(rows), "--out", str(out)],
                          capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    assert done.returncode == 0, done.stderr
    assert "Field accuracy (raw)" in done.stdout and "Field accuracy (normalised)" in done.stdout
    data = json.loads(out.read_text("utf-8"))
    assert data["run_on"] == date.today().isoformat() and data["rows"] == 2
    dev, held = data["summary"]["dev"], data["summary"]["heldout"]
    assert (dev["field_ok_raw"], dev["field_ok"], dev["fields"]) == (1, 3, 3)
    assert (held["field_ok_raw"], held["field_ok"]) == (1, 2)
    assert "2 BHK" not in out.read_text("utf-8")                 # no row texts on disk
