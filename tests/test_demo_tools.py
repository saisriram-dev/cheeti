"""F10: proof + demo tools (metrics, Stats, Judge mode, the staged SafeSplit scene)."""

import json
import re
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import deals, metrics, pipeline, store, trust
from app.main import app

NOW = datetime(2026, 12, 11, 10, 0)
TEN_DIGITS = re.compile(r"\d{10}")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, a fixed clock."""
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


# Every reference between tables; an orphan is a row whose parent is gone.
# trust_ledger and payment_events are append-only audit logs: they keep old ids on purpose.
ORPHANS = {
    "deals without their listing": "SELECT d.id FROM deals d LEFT JOIN listings l ON l.id = d.listing_id "
                                   "WHERE d.listing_id IS NOT NULL AND l.id IS NULL",
    "deals without their client": "SELECT d.id FROM deals d LEFT JOIN clients c ON c.id = d.client_id "
                                  "AND c.broker_id = d.broker_id WHERE d.client_id IS NOT NULL AND c.id IS NULL",
    "deals without their intro": "SELECT d.id FROM deals d LEFT JOIN intros i ON i.id = d.intro_id "
                                 "WHERE d.intro_id IS NOT NULL AND i.id IS NULL",
    "intros without their listing": "SELECT i.id FROM intros i LEFT JOIN listings l ON l.id = i.listing_id "
                                    "AND l.broker_id = i.listing_broker_id WHERE l.id IS NULL",
    "intros without their client": "SELECT i.id FROM intros i LEFT JOIN clients c ON c.id = i.client_id "
                                   "AND c.broker_id = i.client_broker_id WHERE c.id IS NULL",
    "agreements without their intro": "SELECT a.id FROM agreements a LEFT JOIN intros i "
                                      "ON i.id = a.intro_id WHERE i.id IS NULL",
    "settlements without their intro": "SELECT s.id FROM settlements s LEFT JOIN intros i "
                                       "ON i.id = s.intro_id WHERE i.id IS NULL",
    "disputes without their settlement": "SELECT d.id FROM disputes d LEFT JOIN settlements s "
                                         "ON s.id = d.settlement_id WHERE s.id IS NULL",
    "shares without their listing": "SELECT s.listing_id FROM network_shares s LEFT JOIN listings l "
                                    "ON l.id = s.listing_id AND l.broker_id = s.broker_id WHERE l.id IS NULL",
    "news about a gone co-deal": "SELECT n.id FROM notifications n WHERE n.link LIKE '#/network/deal/%' "
                                 "AND substr(n.link, 16) NOT IN (SELECT id FROM intros)",
    "sessions without their broker": "SELECT s.broker_id FROM sessions s LEFT JOIN brokers b "
                                     "ON b.id = s.broker_id WHERE b.id IS NULL",
}


def orphans() -> dict[str, list]:
    found = {name: rows(sql) for name, sql in ORPHANS.items()}
    return {name: got for name, got in found.items() if got}


def full_scene(ravi: TestClient, sri: TestClient) -> str:
    """Stage the scene, then rented to Priya -> pay (sandbox) -> both release."""
    scene = ravi.post("/api/demo/safesplit-scene")
    assert scene.status_code == 201, scene.text
    intro_id = scene.json()["intro_id"]
    assert sri.post("/api/command", json={"text": "Kondapur 2BHK rented priya ki"}).status_code == 200
    sid = sri.get(f"/api/trust/codeals/{intro_id}").json()["settlement"]["id"]
    assert sri.post(f"/api/trust/settlements/{sid}/checkout").status_code == 200
    assert sri.post(f"/api/trust/settlements/{sid}/paid").json()["status"] == "held"
    assert ravi.post(f"/api/trust/settlements/{sid}/release", json={"pin": "1111"}).status_code == 200
    assert sri.post(f"/api/trust/settlements/{sid}/release", json={"pin": "2222"}).json()["status"] == "released"
    return intro_id


# ---------------------------------------------------------------- metrics + stats


def test_every_run_is_recorded_without_text() -> None:
    web = TestClient(app)
    assert web.post("/api/text", json={"text": "2BHK Kondapur rent 25k", "kind": "listing"}).status_code == 200
    assert web.post("/api/text", json={"text": "client wants 2BHK Kondapur 30k", "kind": "requirement"}
                    ).status_code == 200
    got = rows("SELECT source, language, kind, total_ms FROM metrics ORDER BY id")
    assert [(r[0], r[2]) for r in got] == [("text", "listing"), ("text", "requirement")]
    assert all(isinstance(r[3], int) and r[3] >= 0 for r in got)
    columns = {r[1] for r in rows("PRAGMA table_info(metrics)")}
    assert columns == {"id", "source", "language", "kind", "stt_ms", "parse_ms", "match_ms", "total_ms", "at"}


def test_stats_show_no_fake_numbers_before_any_voice_note() -> None:
    s = TestClient(app).get("/api/stats").json()
    assert s["runs"]["voice_notes"] == 0
    assert s["runs"]["median_ms"] is None and s["runs"]["p90_ms"] is None
    assert s["runs"]["speech_cost_paise"] is None and "estimate" in s["runs"]["cost_note"]
    assert s["safesplit"]["ledger"] == {"chains": 0, "rows": 0, "verified": True, "broken": []}


def test_voice_timings_give_median_and_p90() -> None:
    for total in (900, 1000, 1100, 1200, 5000):
        metrics.record({"kind": "listing", "language": "te-en",
                        "timings_ms": {"stt": 700, "convert": 50, "parse": 10, "match": 5, "total": total}},
                       "voice")
    runs = TestClient(app).get("/api/stats").json()["runs"]
    assert runs["voice_notes"] == 5 and runs["median_ms"] == 1100 and runs["p90_ms"] == 5000
    assert runs["speech_cost_paise"] == 125 and runs["by_language"] == {"te-en": 5}
    assert rows("SELECT stt_ms FROM metrics LIMIT 1") == [(750,)]


def test_percentile_nearest_rank() -> None:
    assert metrics.percentile([], 50) is None
    assert metrics.percentile([3], 90) == 3
    assert metrics.percentile([1, 2, 3, 4], 50) == 2


def test_accuracy_comes_from_eval_results(tmp_path) -> None:
    real = json.loads(metrics.RESULTS.read_text(encoding="utf-8"))
    acc = metrics.accuracy()
    assert acc["run_on"] == real["run_on"]
    heldout = next(s for s in acc["splits"] if s["key"] == "heldout")
    part = real["summary"]["heldout"]
    assert heldout["pct"] == round(100 * part["field_ok"] / part["fields"], 1)
    missing = metrics.accuracy(tmp_path / "nope.json")
    assert missing["run_on"] is None and all(s["pct"] is None for s in missing["splits"])
    if not real.get("dev_real_rows"):
        assert next(s for s in acc["splits"] if s["key"] == "dev-real")["pct"] is None


def test_stats_count_plans_sandbox_money_and_a_verified_ledger() -> None:
    ravi, sri = broker("B01"), broker("B02")
    full_scene(ravi, sri)
    s = TestClient(app).get("/api/stats").json()
    assert s["plans"]["brokers"]["pro"] >= 1 and s["plans"]["brokers"]["free"] >= 1
    assert s["plans"]["revenue_paise"]["razorpay"] == 0
    assert s["safesplit"]["released_paise"] == 29000 * 100 and s["safesplit"]["held_paise"] == 0
    assert s["safesplit"]["ledger"]["verified"] is True and s["safesplit"]["ledger"]["chains"] == 1
    assert not TEN_DIGITS.search(json.dumps(s))


# ---------------------------------------------------------------- Stage the SafeSplit scene


def test_stage_makes_a_signed_50_50_co_deal_locked_90_days() -> None:
    ravi, sri = broker("B01"), broker("B02")
    out = ravi.post("/api/demo/safesplit-scene")
    assert out.status_code == 201, out.text
    scene = out.json()
    assert scene["status"] == "signed" and scene["split_client_pct"] == 50
    assert scene["lock_until"] == deals.stamp(NOW + timedelta(days=90))
    assert scene["link"] == f"#/network/deal/{scene['intro_id']}"
    a = ravi.get(f"/api/trust/agreements/{scene['agreement_id']}").json()
    assert a["i_signed"] and a["they_signed"] and a["partner_name"] == "Sri Homes (demo)"
    assert a["terms"]["listing"]["locality"] == "Kondapur" and a["terms"]["client_first_name"].startswith("Priya")
    assert sri.get(f"/api/trust/codeals/{scene['intro_id']}").status_code == 200
    assert trust.verify_chain(scene["intro_id"])["ok"] is True
    # tapping it again replaces the scene: still exactly one co-deal for the pair
    again = ravi.post("/api/demo/safesplit-scene").json()
    assert again["intro_id"] != scene["intro_id"]
    assert rows("SELECT COUNT(*) FROM intros") == [(1,)] and rows("SELECT COUNT(*) FROM agreements") == [(1,)]
    assert not orphans()


def test_stage_then_rented_settlement_pay_release() -> None:
    ravi, sri = broker("B01"), broker("B02")
    intro_id = full_scene(ravi, sri)
    assert trust.verify_chain(intro_id)["ok"] is True


def test_demo_reset_removes_the_scene_without_orphans() -> None:
    ravi, sri = broker("B01"), broker("B02")
    full_scene(ravi, sri)
    assert ravi.post("/api/demo/reset").status_code == 200
    assert rows("SELECT COUNT(*) FROM intros") == [(0,)]
    assert rows("SELECT COUNT(*) FROM agreements") == [(0,)]
    assert rows("SELECT COUNT(*) FROM settlements") == [(0,)]
    assert rows("SELECT COUNT(*) FROM deals WHERE intro_id IS NOT NULL") == [(0,)]
    assert not orphans()


def test_stage_works_after_sri_rented_the_flat_out() -> None:
    ravi, sri = broker("B01"), broker("B02")
    full_scene(ravi, sri)  # LB01 is closed now
    out = ravi.post("/api/demo/safesplit-scene")
    assert out.status_code == 201, out.text
    assert sri.get("/api/listings/LB01").json()["listing"]["status"] == "active"
    assert not orphans()


def test_demo_tools_refuse_real_brokers() -> None:
    web = TestClient(app)
    res = web.post("/api/auth/signup", json={"name": "Real Broker", "phone": "9876543210", "pin": "4321",
                                             "city": "Hyderabad", "language": "te-en"})
    assert res.status_code == 201
    assert web.post("/api/demo/safesplit-scene").status_code == 403
    assert web.post("/api/demo/judge").status_code == 403
    assert rows("SELECT COUNT(*) FROM intros") == [(0,)]


# ---------------------------------------------------------------- Judge mode


def test_judge_mode_resets_both_demo_brokers_and_logs_in_as_ravi() -> None:
    ravi, sri = broker("B01"), broker("B02")
    full_scene(ravi, sri)
    sri.post("/api/text", json={"text": "3BHK Madhapur rent 40k", "kind": "listing"})
    ravi.post("/api/text", json={"text": "1BHK Kukatpally rent 12k", "kind": "listing"})
    judge = TestClient(app)  # a fresh phone, no session (acts as Ravi by default)
    res = judge.post("/api/demo/judge")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["id"] == "B01" and body["tour"] == "judge" and body["via_default"] is False
    assert "cheeti_session" in res.cookies
    me = judge.get("/api/me").json()
    assert me["id"] == "B01" and me["via_default"] is False
    assert me["counts"] == {"listings": 8, "clients": len(store.list_clients("B01"))}
    assert len(store.list_listings("B02")) == 3
    assert rows("SELECT COUNT(*) FROM intros") == [(0,)]
    assert rows("SELECT COUNT(*) FROM settlements") == [(0,)]
    assert not orphans()
    # the network is ready for the tour again: Priya's blind match is back
    assert any(c["my_client"]["id"] == "C01" for c in judge.get("/api/network/opportunities").json())


def test_judge_mode_from_sri_moves_the_phone_to_ravi() -> None:
    sri = broker("B02")
    res = sri.post("/api/demo/judge")
    assert res.status_code == 200 and res.json()["id"] == "B01"
    assert sri.get("/api/me").json()["id"] == "B01"
