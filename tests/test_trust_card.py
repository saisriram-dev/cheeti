"""F18: the Trust card before an intro (one score, blind, filter, voice, demo histories)."""

import json
import random
import re
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import deals, pipeline, store, trust, trust_score
from app.main import app

NOW = datetime(2026, 12, 11, 10, 0)
TEN_DIGITS = re.compile(r"\d{10}")
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
CARD_KEYS = {"level", "score", "is_new", "reasons", "factors", "say", "demo"}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET",
                 "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: NOW.date())
    monkeypatch.setattr(deals, "now", lambda: NOW)


def broker(broker_id: str) -> TestClient:
    web = TestClient(app)
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200
    return web


def rows(sql: str, *args) -> list[tuple]:
    conn = sqlite3.connect(store.db_path())
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def run_sql(sql: str, *args) -> None:
    conn = sqlite3.connect(store.db_path())
    try:
        conn.execute(sql, args)
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- the formula (pure)


def fact(kind: str, days: int = 1, partner: str = "P1", sid: str | None = None, broker_id: str = "X",
         **extra) -> dict:
    return {"kind": kind, "broker": broker_id, "partner": partner, "sid": sid,
            "at": NOW - timedelta(days=days), **extra}


def card(*facts: dict) -> dict:
    return trust_score.trust_card(list(facts), "X", NOW)


def test_cold_start_is_new_on_cheeti_not_a_low_score() -> None:
    got = card(fact("joined", 3, partner=None))
    assert got["level"] == "New on Cheeti" and got["is_new"] is True
    assert trust_score.public(got)["score"] is None          # no number shown
    assert got["score"] == 70 and got["band"] == "New"        # the old SafeSplit fields are unchanged
    assert got["reasons"] == ["No settled co-deals yet", "Joined this month"]
    assert got["say"]["en"].startswith("New on Cheeti")


def test_old_safesplit_numbers_still_hold() -> None:
    assert card(fact("settled", sid="s1"))["score"] == 75
    assert card(fact("overdue", sid="s1"))["score"] == 55
    two = card(fact("settled", sid="s1", partner="P1"), fact("settled", sid="s2", partner="P2"))
    assert two["score"] == 85 and two["level"] == "Trusted"   # 70 + 10 + 5 clean


def test_on_time_beats_late() -> None:
    on_time = card(fact("settled", sid="s1"))
    late = card(fact("overdue", 8, sid="s1"), fact("settled", 1, sid="s1"))
    assert on_time["score"] == 75 and on_time["level"] == "Good"
    assert late["score"] == 60 and late["level"] == "Mixed"
    assert "100% paid on time" in on_time["reasons"] and "0% paid on time" in late["reasons"]
    unpaid = card(fact("overdue", 2, sid="s9"))
    assert "1 payment overdue now" in unpaid["reasons"] and "overdue" in unpaid["say"]["en"]


def test_a_lost_dispute_costs_20() -> None:
    got = card(fact("settled", sid="s1"), fact("disputed", sid="s1"), fact("lost", sid="s1"))
    assert got["score"] == 55 and "1 dispute lost" in got["reasons"]
    assert any(f["key"] == "lost" and f["points"] == -20 for f in got["factors"])


def test_a_fake_deal_ring_is_capped() -> None:
    ring = card(*[fact("settled", i + 1, partner="FRIEND", sid=f"s{i}") for i in range(10)])
    honest = card(*[fact("settled", i + 1, partner=f"P{i % 5}", sid=f"s{i}") for i in range(10)])
    assert ring["score"] == 80 and honest["score"] == 100
    assert any(f["key"] == "repeats" and "8 repeat deals" in f["text"] for f in ring["factors"])
    assert ring["settled_count"] == 10                        # still shown honestly, just not scored


def test_team_mates_settling_with_each_other_count_zero() -> None:
    got = card(*[fact("settled", i + 1, partner=f"T{i}", sid=f"s{i}", self=True) for i in range(4)])
    assert got["score"] == 70 and any(f["key"] == "own_team" for f in got["factors"])


def test_old_behaviour_decays() -> None:
    assert card(fact("settled", 30, sid="s"))["score"] == 75
    assert card(fact("settled", 200, sid="s"))["score"] == 73   # half weight
    assert card(fact("settled", 400, sid="s"))["score"] == 71   # quarter weight
    assert card(fact("overdue", 400, sid="s"))["score"] == 66   # an old late payment hurts less
    assert card(fact("overdue", 10, sid="s"))["score"] == 55


def test_replies_count_only_after_three_requests() -> None:
    base = fact("settled", sid="s1")
    assert card(base, fact("ignored"), fact("ignored"))["score"] == 75
    assert card(base, *[fact("ignored")] * 3)["score"] == 70
    assert card(base, *[fact("answered")] * 4)["score"] == 80
    assert "Answers 4 of 4 intro requests" in card(base, *[fact("answered")] * 4)["reasons"]


def test_account_age_needs_a_track_record() -> None:
    old = fact("joined", 400, partner=None)
    assert card(old)["level"] == "New on Cheeti" and card(old)["score"] == 70
    assert card(old, fact("settled", sid="s1"))["score"] == 80
    assert "On Cheeti 1+ year" in card(old)["reasons"]


def test_score_is_deterministic_and_bounded() -> None:
    facts = [fact("settled", d, partner=f"P{d % 3}", sid=f"s{d}") for d in range(1, 30, 4)]
    facts += [fact("overdue", 5, sid="s5"), fact("answered"), fact("ignored")]
    first = card(*facts)
    random.Random(7).shuffle(facts)
    assert card(*facts) == first
    assert card(*[fact("lost", sid=f"s{i}") for i in range(6)])["score"] == 0
    assert card(*[fact("settled", partner=f"P{i}", sid=f"s{i}") for i in range(12)])["score"] == 100


# ---------------------------------------------------------------- blind cards, both directions


def assert_blind(payload) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    for bad in ("B01", "B02", "B03", "sample-", "Ravi", "Sri Homes", "Namma", "phone", "created_at"):
        assert bad not in text, bad
    assert not TEN_DIGITS.search(text) and not ISO_DAY.search(text)


def test_judge_mode_shows_demo_histories_and_reset_restores_them() -> None:
    judge = TestClient(app)
    assert judge.post("/api/demo/judge").status_code == 200
    cards = judge.get("/api/network/opportunities").json()
    sri = next(c["trust"] for c in cards if c["locality"] == "Kondapur")
    assert set(sri) == CARD_KEYS
    assert sri["level"] == "Good" and sri["score"] == 80 and sri["demo"] is True
    assert sri["reasons"] == ["5 co-deals settled", "80% paid on time", "0 disputes lost",
                              "Answers 6 of 7 intro requests"]
    assert_blind([c["trust"] for c in cards])  # (opp_id hex / available_from dates are not the card)
    me = judge.get("/api/trust/me").json()
    assert me["level"] == "Trusted" and me["score"] == 90 and me["card"]["demo"] is True
    conn = sqlite3.connect(store.db_path())
    try:
        b03 = trust_score.card_in(conn, "B03", NOW)
    finally:
        conn.close()
    assert b03["level"] == "Careful" and b03["score"] == 50 and b03["disputes_lost"] == 1
    count = rows("SELECT COUNT(*) FROM trust_demo_history WHERE broker_id = 'B02'")
    run_sql("DELETE FROM trust_demo_history WHERE broker_id = 'B02'")
    from app import auth

    auth.reset_demo("B02")
    assert rows("SELECT COUNT(*) FROM trust_demo_history WHERE broker_id = 'B02'") == count
    assert rows("SELECT COUNT(*) FROM trust_demo_history WHERE broker_id = 'B02'")[0][0] > 0


def test_a_fresh_db_has_no_demo_history() -> None:
    card_ = broker("B01").get("/api/network/opportunities").json()[0]["trust"]
    assert card_["level"] == "New on Cheeti" and card_["score"] is None and card_["demo"] is False


def request_priya(ravi: TestClient) -> str:
    card_ = next(c for c in ravi.get("/api/network/opportunities").json()
                 if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")
    res = ravi.post("/api/network/request", json={"opp_id": card_["opp_id"], "split_client_pct": 50})
    assert res.status_code == 201, res.text
    return res.json()["intro_id"]


def test_incoming_request_shows_the_requesters_card_blind() -> None:
    TestClient(app).post("/api/demo/judge")
    ravi, sri = broker("B01"), broker("B02")
    request_priya(ravi)
    req = sri.get("/api/network/requests").json()[0]
    assert set(req["trust"]) == CARD_KEYS and req["trust"]["level"] == "Trusted"
    assert req["trust"]["score"] == 90
    assert_blind(req["trust"])


# ---------------------------------------------------------------- the filter


def test_trust_filter_hides_low_brokers_but_not_new_ones() -> None:
    ravi = broker("B01")
    assert ravi.get("/api/trust/filter").json() == {"min_trust": None, "options": [None, 55, 70, 85]}
    assert ravi.put("/api/trust/filter", json={"min_trust": 85}).json()["min_trust"] == 85
    assert ravi.get("/api/network/opportunities").json()     # Sri is new: still shown
    TestClient(app).post("/api/demo/judge")                   # now Sri has a history: Good 80
    ravi = broker("B01")
    ravi.put("/api/trust/filter", json={"min_trust": 85})
    assert ravi.get("/api/network/opportunities").json() == []
    ravi.put("/api/trust/filter", json={"min_trust": 70})
    assert ravi.get("/api/network/opportunities").json()
    assert ravi.put("/api/trust/filter", json={"min_trust": None}).json()["min_trust"] is None
    assert ravi.put("/api/trust/filter", json={"min_trust": 42}).status_code == 400
    assert TestClient(app).put("/api/trust/filter", json={"min_trust": 70}).status_code == 401


def test_trust_filter_hides_a_new_request_from_a_low_broker() -> None:
    ravi, sri = broker("B01"), broker("B02")
    for i in range(2):  # Ravi lost two disputes (demo rows): 70 - 40 = 30, Careful
        run_sql("INSERT INTO trust_demo_history (broker_id, partner, kind, sid, at) VALUES "
                "('B01', 'sample-x', 'lost', ?, '2026-12-01T10:00')", f"x{i}")
    request_priya(ravi)
    assert len(sri.get("/api/network/requests").json()) == 1
    sri.put("/api/trust/filter", json={"min_trust": 70})
    assert sri.get("/api/network/requests").json() == []
    sri.put("/api/trust/filter", json={"min_trust": None})
    assert sri.get("/api/network/requests").json()[0]["trust"]["level"] == "Careful"


# ---------------------------------------------------------------- voice


@pytest.mark.parametrize("said, language, key", [
    ("trust enta?", "te-en", "te"), ("trust kitna hai?", "hi-en", "hi"),
    ("what's his trust?", "en", "en"), ("trust eshtu?", "kn-en", "kn")])
def test_trust_question_speaks_the_other_brokers_card(said: str, language: str, key: str) -> None:
    TestClient(app).post("/api/demo/judge")
    ravi, sri = broker("B01"), broker("B02")
    intro_id = request_priya(ravi)
    out = ravi.post("/api/command", json={"text": said}).json()
    assert out["action"] == "trust_card" and out["language"] == language and out["intro_id"] == intro_id
    assert out["trust"]["level"] == "Good" and out["say"][key]
    assert "80" in out["say"][key]
    back = sri.post("/api/command", json={"text": said}).json()   # the listing side hears Ravi's
    assert back["trust"]["level"] == "Trusted" and "90" in back["say"][key]
    assert_blind([out["trust"], out["say"], back["trust"], back["say"]])


def test_trust_question_without_an_open_intro() -> None:
    out = broker("B01").post("/api/command", json={"text": "trust enta?"}).json()
    assert out["action"] == "trust_card" and out["trust"] is None
    assert out["say"]["en"].startswith("No open intro")


def test_a_normal_update_is_not_a_trust_question() -> None:
    assert not trust_score.is_question("Kondapur 2BHK rented out")
    assert not trust_score.is_question("I trust the owner but the flat in Kondapur is rented out now ok")


def test_talk_mode_answers_trust_and_keeps_the_question() -> None:
    TestClient(app).post("/api/demo/judge")
    ravi = broker("B01")
    request_priya(ravi)
    start = ravi.post("/api/talk/start", json={"kind": "listing"}).json()
    res = ravi.post("/api/talk/turn", json={"session_id": start["session_id"], "text": "what's his trust?"})
    out = res.json()
    assert res.status_code == 200 and out["turns"] == 0 and out["state"] == start["state"]
    assert out["asking"] == start["asking"]                    # the talk itself didn't move
    assert out["say"]["en"].startswith("Trust Good, 80 out of 100.")
    assert out["say"]["en"].endswith(start["say"]["en"])


# ---------------------------------------------------------------- the app pages (static checks)


def test_the_app_shows_the_card_filter_and_voice_answer() -> None:
    from pathlib import Path

    static = Path(__file__).resolve().parents[1] / "app" / "static" / "app"
    card_js = (static / "components" / "trustcard.js").read_text(encoding="utf-8")
    assert "Why this score?" in card_js and "aria-label" in card_js
    network = (static / "pages" / "network.js").read_text(encoding="utf-8")
    assert network.count("trustCard(") >= 2                    # blind match + incoming request
    assert 'id="st-trust"' in (static / "pages" / "settings.js").read_text(encoding="utf-8")
    assert "trust_card" in (static / "pages" / "update.js").read_text(encoding="utf-8")
    css = (static / "app.css").read_text(encoding="utf-8")
    block = css[css.index("F18 Trust card"):css.index("7. reduced motion")]
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgb\(", block)   # palette variables only


# ---------------------------------------------------------------- delete + re-create


def test_a_recreated_account_keeps_its_bad_record_not_the_good() -> None:
    kiran = TestClient(app)
    old_id = kiran.post("/api/auth/signup", json={"name": "Kiran Homes", "phone": "9000011111",
                                                  "pin": "4321"}).json()["id"]
    with store.connect() as conn:  # a proven co-deal record (agreement exists) naming Kiran
        conn.execute("INSERT INTO intros (id, client_broker_id, client_id, listing_broker_id, listing_id, "
                     "score, status, created_at) VALUES ('N900', 'B01', 'C01', 'B02', 'LB01', 80, "
                     "'accepted', '2026-12-01T10:00')")
        conn.execute("INSERT INTO agreements (id, intro_id, terms, terms_hash, created_at) VALUES "
                     "('A900', 'N900', '{}', 'x', '2026-12-01T10:00')")
        trust.append(conn, "N900", "system", "released", {"settlement_id": "S900", "collector": old_id},
                     NOW - timedelta(days=3))
        trust.append(conn, "N900", "system", "overdue", {"settlement_id": "S901", "collector": old_id},
                     NOW - timedelta(days=2))
    assert kiran.get("/api/trust/me").json()["score"] == 60
    assert kiran.post("/api/me/delete", json={"confirm": "DELETE", "pin": "4321"}).json()["account_deleted"]
    assert rows("SELECT old_id FROM trust_carry") == [(old_id,)]
    again = TestClient(app)
    new_id = again.post("/api/auth/signup", json={"name": "Kiran New", "phone": "9000011111",
                                                  "pin": "4321"}).json()["id"]
    assert new_id != old_id
    me = again.get("/api/trust/me").json()
    assert me["overdue_count"] == 1 and me["settled_count"] == 0 and me["carried"] is True
    assert me["score"] == 55 and me["level"] == "Mixed"
