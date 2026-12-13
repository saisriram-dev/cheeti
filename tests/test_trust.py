"""F09C: Cheeti SafeSplit (signed agreements, Deal Lock, escrow, cash path, disputes, trust)."""

import json
import re
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import deals, pipeline, store, trust
from app.main import app

NOW = datetime(2026, 12, 11, 10, 0)
clock = {"now": NOW}
TEN_DIGITS = re.compile(r"\d{10}")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, a clock the test can move."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET",
                 "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    clock["now"] = NOW
    monkeypatch.setattr(pipeline, "today", lambda: clock["now"].date())
    monkeypatch.setattr(deals, "now", lambda: clock["now"])


def later(**delta) -> None:
    clock["now"] = clock["now"] + timedelta(**delta)


def broker(broker_id: str) -> TestClient:
    web = TestClient(app)
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200
    return web


@pytest.fixture
def ravi() -> TestClient:
    return broker("B01")


@pytest.fixture
def sri() -> TestClient:
    return broker("B02")


def rows(sql: str, *args) -> list[tuple]:
    conn = sqlite3.connect(store.db_path())
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def priya_card(web: TestClient) -> dict:
    cards = web.get("/api/network/opportunities").json()
    return next(c for c in cards if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")


def co_deal(ravi: TestClient, sri: TestClient) -> str:
    """Ravi asks for Priya at 50/50; Sri accepts -> intro id (agreement in draft)."""
    res = ravi.post("/api/network/request", json={"opp_id": priya_card(ravi)["opp_id"],
                                                    "split_client_pct": 50})
    assert res.status_code == 201, res.text
    intro_id = res.json()["intro_id"]
    assert sri.post(f"/api/network/requests/{intro_id}/accept", json={}).status_code == 200
    return intro_id


def agreement_id(web: TestClient, intro_id: str) -> str:
    return web.get(f"/api/trust/codeals/{intro_id}").json()["agreement"]["id"]


def signed(ravi: TestClient, sri: TestClient) -> str:
    intro_id = co_deal(ravi, sri)
    aid = agreement_id(ravi, intro_id)
    assert ravi.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "1111"}).status_code == 200
    assert sri.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "2222"}).status_code == 200
    return intro_id


def close_to_priya(sri: TestClient) -> dict:
    res = sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "partner_client"})
    assert res.status_code == 200, res.text
    return res.json()


def settlement_of(web: TestClient, intro_id: str) -> dict:
    return web.get(f"/api/trust/codeals/{intro_id}").json()["settlement"]


def network_deal(web: TestClient, intro_id: str) -> dict:
    return next(d for d in web.get("/api/deals").json()
                if d.get("network") and d["network"]["intro_id"] == intro_id)


def score(web: TestClient) -> dict:
    return web.get("/api/trust/me").json()


# ---------------------------------------------------------------- 1. the signed agreement


def test_accept_creates_one_draft_agreement_with_a_stable_hash(ravi: TestClient, sri: TestClient) -> None:
    intro_id = co_deal(ravi, sri)
    assert rows("SELECT COUNT(*) FROM agreements WHERE intro_id = ?", intro_id) == [(1,)]
    assert sri.post(f"/api/network/requests/{intro_id}/accept", json={}).status_code == 409
    assert rows("SELECT COUNT(*) FROM agreements") == [(1,)]
    a = ravi.get(f"/api/trust/agreements/{agreement_id(ravi, intro_id)}").json()
    assert a["status"] == "draft" and a["hash_ok"] is True
    assert a["terms_hash"] == trust.terms_hash(a["terms"])
    assert a["terms"]["split"] == {"client_broker_pct": 50, "listing_broker_pct": 50}
    assert a["terms"]["fees"] == {"client_broker_pct": 7, "listing_broker_pct": 10}  # Pro / Free
    assert a["terms"]["protection_days"] == 90 and len(a["lines"]) == 5
    assert set(a["terms"]["text"]) == {"en", "te", "hi", "kn"}   # kn: F12
    text = json.dumps(a["terms"], ensure_ascii=False)
    for bad in ("owner", "Anand", "address", "floor"):
        assert bad not in text, bad
    assert not TEN_DIGITS.search(text)
    # the old F09 reveal still happens: two deals, partner visible
    assert ravi.get("/api/network/active").json()[0]["partner"]["name"] == "Sri Homes (demo)"


def test_signing_needs_the_right_pin(ravi: TestClient, sri: TestClient) -> None:
    aid = agreement_id(ravi, co_deal(ravi, sri))
    assert ravi.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "9999"}).status_code == 403
    first = ravi.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "1111"}).json()
    assert first["i_signed"] and not first["they_signed"] and first["status"] == "draft"
    assert ravi.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "1111"}).status_code == 409
    both = sri.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "2222"}).json()
    assert both["status"] == "signed"
    assert both["lock_until"] == deals.stamp(NOW + timedelta(days=90))
    page = ravi.get(f"/trust/agreement/{aid}")
    assert page.status_code == 200 and both["terms_hash"] in page.text and "Print / Save as PDF" in page.text


def test_network_deal_cannot_close_before_signing(ravi: TestClient, sri: TestClient) -> None:
    intro_id = co_deal(ravi, sri)
    deal = network_deal(ravi, intro_id)
    res = ravi.patch(f"/api/deals/{deal['id']}", json={"stage": "closed"})
    assert res.status_code == 409 and res.json()["error"] == "Sign the agreement first"
    assert res.json()["need"] == "sign" and res.json()["link"] == f"#/network/deal/{intro_id}"
    voice = ravi.post("/api/command", json={"text": "Priya deal closed"}).json()
    assert voice["action"] in ("sign_first", "ask")
    assert network_deal(ravi, intro_id)["stage"] != "closed"


# ---------------------------------------------------------------- 2. Deal Lock


def test_voice_close_asks_who_then_priya_ki_makes_a_settlement(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    ask = sri.post("/api/command", json={"text": "Kondapur 2BHK rented out"})
    assert ask.status_code == 409, ask.text
    q = ask.json()
    assert q["action"] == "ask_closed_to" and "Priya" in q["say"]["te"] and "Evariki" in q["say"]["te"]
    assert [o["closed_to"] for o in q["options"]] == ["partner_client", "own_client", "other"]
    assert sri.get("/api/listings/LB01").json()["listing"]["status"] == "active"  # not closed quietly
    out = sri.post("/api/command", json={"text": "Priya ki"})
    assert out.status_code == 200 and out.json()["action"] == "closed", out.text
    s = settlement_of(sri, intro_id)
    assert s["status"] == "due" and s["i_collect"] and s["amount_total_paise"] == 29000 * 100
    assert s["due_at"] == deals.stamp(NOW + timedelta(days=7))
    note = score(ravi)["notifications"][0]["text"]["en"]
    assert note == "Sri Homes closed the Kondapur 2BHK with Priya. Your share ₹14,500 is due by 18 Dec."
    assert network_deal(ravi, intro_id)["stage"] == "closed"


def test_answer_in_the_same_sentence_closes_to_priya(ravi: TestClient, sri: TestClient) -> None:
    """'Kondapur 2BHK rented priya ki' (no question asked before): settlement with Ravi."""
    intro_id = signed(ravi, sri)
    res = sri.post("/api/command", json={"text": "Kondapur 2BHK rented priya ki"})
    assert res.status_code == 200 and res.json()["action"] == "closed", res.text
    done = res.json()["safesplit"]["settlement"]
    assert done["intro_id"] == intro_id and done["partner_name"] == "Ravi Realty"
    assert "Settlement S001" in res.json()["say"]["en"]
    assert settlement_of(ravi, intro_id)["status"] == "due"


@pytest.mark.parametrize("text, made", [("Kondapur 2BHK rented naa client ki", 0),
                                        ("Kondapur 2BHK rented out to someone else", 0)])
def test_own_or_other_in_the_same_sentence(ravi: TestClient, sri: TestClient, text: str, made: int) -> None:
    signed(ravi, sri)
    res = sri.post("/api/command", json={"text": text})
    assert res.status_code == 200 and res.json()["action"] == "closed", res.text
    assert rows("SELECT COUNT(*) FROM settlements") == [(made,)]
    assert res.json()["safesplit"]["elsewhere"]


def test_a_new_sentence_is_not_taken_as_the_answer(ravi: TestClient, sri: TestClient) -> None:
    """While 'who took it?' waits, a longer sentence with Priya in it must not close anything."""
    signed(ravi, sri)
    assert sri.post("/api/command", json={"text": "LB01 rented out"}).status_code == 409
    sri.post("/api/command", json={"text": "tell Priya the visit is tomorrow at 11 am please"})
    assert sri.get("/api/listings/LB01").json()["listing"]["status"] == "active"
    assert rows("SELECT COUNT(*) FROM settlements") == [(0,)]
    assert sri.post("/api/command", json={"text": "Priya ki"}).json()["action"] == "closed"
    assert rows("SELECT COUNT(*) FROM settlements") == [(1,)]


def test_the_app_can_take_the_question_as_200(ravi: TestClient, sri: TestClient) -> None:
    signed(ravi, sri)
    res = sri.post("/api/command", json={"text": "LB01 rented out", "inline_question": True})
    assert res.status_code == 200 and res.json()["action"] == "ask_closed_to"
    fixed = sri.post("/api/listings/LB01/fix", json={"field": "status", "value": "closed"})
    assert fixed.status_code == 409 and fixed.json()["action"] == "ask_closed_to"
    done = sri.post("/api/listings/LB01/fix", json={"field": "status", "value": "closed",
                                                     "closed_to": "partner_client"})
    assert done.status_code == 200 and rows("SELECT COUNT(*) FROM settlements") == [(1,)]


def test_own_client_close_owes_nothing_but_partner_can_challenge(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    res = sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "own_client"})
    assert res.status_code == 200 and res.json()["action"] == "closed"
    assert rows("SELECT COUNT(*) FROM settlements") == [(0,)]
    assert "went to another client" in score(ravi)["notifications"][0]["text"]["en"]
    assert ravi.get(f"/api/trust/codeals/{intro_id}").json()["next"]["action"] == "challenge"
    assert sri.post(f"/api/trust/intros/{intro_id}/challenge", json={}).status_code == 409  # not his
    later(days=3)
    res = ravi.post(f"/api/trust/intros/{intro_id}/challenge", json={"note": "Priya moved in"})
    assert res.status_code == 201 and res.json()["status"] == "disputed"
    assert res.json()["amount_total_paise"] == 29000 * 100
    evidence = ravi.get(f"/api/trust/settlements/{res.json()['id']}/evidence").json()
    assert evidence["close_event"]["event"] == "closed_elsewhere" and evidence["chain"]["ok"]


def test_no_challenge_ends_the_codeal_cleanly(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "other"})
    later(days=7, minutes=1)
    assert score(ravi)["score"] == 70 and score(sri)["score"] == 70  # no penalty
    assert network_deal(ravi, intro_id)["stage"] == "lost"
    assert network_deal(sri, intro_id)["history"][-1]["reason"] == "closed elsewhere"
    assert rows("SELECT COUNT(*) FROM settlements") == [(0,)]
    assert ravi.post(f"/api/trust/intros/{intro_id}/challenge", json={}).status_code == 409


def test_two_codeals_on_one_listing_only_the_buyers_partner_is_owed(ravi: TestClient, sri: TestClient) -> None:
    other = TestClient(app)
    res = other.post("/api/auth/signup", json={"name": "Kiran Homes", "phone": "9000011111", "pin": "4321"})
    assert res.status_code == 201
    kiran_id = res.json()["id"]
    store.save_client({"name": "Meena", "deal": "rent", "bhk": [2], "localities": ["Kondapur"],
                       "budget": 30000, "parking": "car", "tenant": "family"}, kiran_id)
    ravi_intro = signed(ravi, sri)
    card = next(c for c in other.get("/api/network/opportunities").json() if c["locality"] == "Kondapur"
                and c["rent_band"] == "₹28k–30k")
    kiran_intro = other.post("/api/network/request", json={"opp_id": card["opp_id"]}).json()["intro_id"]
    assert sri.post(f"/api/network/requests/{kiran_intro}/accept", json={}).status_code == 200
    aid = agreement_id(other, kiran_intro)
    other.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "4321"})
    sri.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "2222"})

    ask = sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "partner_client"})
    assert ask.status_code == 409 and len([o for o in ask.json()["options"] if o["intro_id"]]) == 2
    res = sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "partner_client",
                                         "intro_id": kiran_intro})
    assert res.status_code == 200
    assert rows("SELECT intro_id FROM settlements") == [(kiran_intro,)]
    assert network_deal(ravi, ravi_intro)["stage"] == "lost"
    assert "went to another client" in score(ravi)["notifications"][0]["text"]["en"]
    assert ravi.get(f"/api/trust/codeals/{ravi_intro}").json()["next"]["action"] == "challenge"


def test_closing_twice_or_from_both_sides_makes_one_settlement(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    deal = network_deal(ravi, intro_id)
    ravi.patch(f"/api/deals/{deal['id']}", json={"stage": "closed"})
    sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "partner_client"})
    sri_deal = network_deal(sri, intro_id)
    sri.patch(f"/api/deals/{sri_deal['id']}", json={"stage": "closed"})
    assert rows("SELECT COUNT(*) FROM settlements") == [(1,)]


def test_client_broker_closing_his_deal_makes_the_settlement(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    deal = network_deal(ravi, intro_id)
    res = ravi.patch(f"/api/deals/{deal['id']}", json={"stage": "closed", "collected_by": "partner",
                                                       "commission_total": 28000})
    assert res.status_code == 200, res.text
    s = settlement_of(sri, intro_id)
    assert s["i_collect"] and s["amount_total_paise"] == 28000 * 100 and s["trigger"] == "deal_closed"


def test_reopening_cancels_a_due_settlement(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    res = sri.post("/api/command", json={"text": "LB01 available again"})
    assert res.json()["action"] == "reopened"
    assert rows("SELECT status FROM settlements") == [("cancelled",)]
    assert network_deal(ravi, intro_id)["stage"] == "negotiating"
    assert score(sri)["score"] == 70
    again = sri.post("/api/command", json={"text": "LB01 rented out"})
    assert again.status_code == 409  # the lock is still on: who took it this time?


def test_after_the_lock_ends_closing_creates_nothing(ravi: TestClient, sri: TestClient) -> None:
    signed(ravi, sri)
    later(days=91)
    res = sri.post("/api/command", json={"text": "LB01 rented out"})
    assert res.status_code == 200 and res.json()["action"] == "closed"
    assert rows("SELECT COUNT(*) FROM settlements") == [(0,)]


# ---------------------------------------------------------------- 3. SafeSplit escrow


def paid_in(ravi: TestClient, sri: TestClient) -> tuple[str, dict]:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    sid = settlement_of(sri, intro_id)["id"]
    out = sri.post(f"/api/trust/settlements/{sid}/checkout").json()
    assert out["pay_url"] == f"#/pay/{sid}" and out["sandbox"] is True
    held = sri.post(f"/api/trust/settlements/{sid}/paid")
    assert held.status_code == 200, held.text
    return intro_id, held.json()


def test_sandbox_pay_holds_with_the_signed_split_and_plan_fees(ravi: TestClient, sri: TestClient) -> None:
    _, held = paid_in(ravi, sri)
    assert held["status"] == "held" and held["release_after"] == deals.stamp(NOW + timedelta(hours=72))
    b = held["breakdown"]
    assert b["client_broker"] == {"share_paise": 1_450_000, "fee_pct": 7, "fee_paise": 101_500,
                                  "net_paise": 1_348_500}  # Ravi, Pro
    assert b["listing_broker"] == {"share_paise": 1_450_000, "fee_pct": 10, "fee_paise": 145_000,
                                   "net_paise": 1_305_000}  # Sri, Free
    assert b["cheeti_fee_total_paise"] == 246_500
    assert ravi.get("/api/network/summary").json()["held_paise"] == 1_348_500


def test_auto_release_after_72_hours_not_before(ravi: TestClient, sri: TestClient) -> None:
    intro_id, held = paid_in(ravi, sri)
    later(hours=71)
    assert settlement_of(ravi, intro_id)["status"] == "held"
    later(hours=1)
    s = settlement_of(ravi, intro_id)
    assert s["status"] == "released" and s["breakdown"]["payouts"][0]["status"] == "paid out (sandbox)"
    assert score(sri)["settled_count"] == 1 and score(sri)["score"] == 75


def test_both_confirm_releases_at_once(ravi: TestClient, sri: TestClient) -> None:
    intro_id, held = paid_in(ravi, sri)
    sid = held["id"]
    assert ravi.post(f"/api/trust/settlements/{sid}/release", json={"pin": "0000"}).status_code == 403
    assert ravi.post(f"/api/trust/settlements/{sid}/release", json={"pin": "1111"}).json()["status"] == "held"
    assert sri.post(f"/api/trust/settlements/{sid}/release", json={"pin": "2222"}).json()["status"] == "released"


def test_a_dispute_freezes_release_and_an_agreed_split_releases(ravi: TestClient, sri: TestClient) -> None:
    intro_id, held = paid_in(ravi, sri)
    sid = held["id"]
    res = ravi.post(f"/api/trust/settlements/{sid}/dispute", json={"reason": "wrong_amount", "note": "x"})
    assert res.json()["status"] == "disputed"
    later(hours=80)
    assert settlement_of(ravi, intro_id)["status"] == "disputed"
    assert ravi.post(f"/api/trust/settlements/{sid}/release", json={"pin": "1111"}).status_code == 409
    did = settlement_of(ravi, intro_id)["dispute"]["id"]
    assert ravi.post(f"/api/trust/disputes/{did}/propose", json={"split_client_pct": 60}).status_code == 200
    assert ravi.post(f"/api/trust/disputes/{did}/agree", json={"pin": "1111"}).status_code == 409  # own
    out = sri.post(f"/api/trust/disputes/{did}/agree", json={"pin": "2222"}).json()
    assert out["status"] == "released"
    assert out["breakdown"]["client_broker"]["share_paise"] == 1_740_000
    assert out["dispute"]["status"] == "resolved"


def test_a_dispute_counter_proposal_is_agreed_with_its_numbers(ravi: TestClient, sri: TestClient) -> None:
    intro_id, held = paid_in(ravi, sri)
    sid = held["id"]
    ravi.post(f"/api/trust/settlements/{sid}/dispute", json={"reason": "wrong_amount", "note": "x"})
    did = settlement_of(ravi, intro_id)["dispute"]["id"]
    assert ravi.post(f"/api/trust/disputes/{did}/propose", json={"split_client_pct": 60}).status_code == 200
    seen = settlement_of(sri, intro_id)
    assert seen["next"]["action"] == "agree" and seen["next"]["also"]["action"] == "propose"
    assert seen["proposal"]["by"] == "partner" and seen["proposal"]["split_client_pct"] == 60
    assert seen["proposal"]["my_share_paise"] + seen["proposal"]["partner_share_paise"] == seen["proposal"]["total_paise"]
    counter = sri.post(f"/api/trust/disputes/{did}/propose", json={"split_client_pct": 40, "amount_rupees": 20000})
    assert counter.status_code == 200
    back = settlement_of(ravi, intro_id)
    assert back["next"]["action"] == "agree" and back["proposal"]["total_paise"] == 2_000_000
    out = ravi.post(f"/api/trust/disputes/{did}/agree", json={"pin": "1111"}).json()
    assert out["dispute"]["status"] == "resolved" and out["amount_total_paise"] == 2_000_000
    assert out["breakdown"]["split_client_pct"] == 40
    assert out["breakdown"]["client_broker"]["share_paise"] == 800_000
    assert out["breakdown"]["listing_broker"]["share_paise"] == 1_200_000


def test_other_statuses_keep_one_main_button(ravi: TestClient, sri: TestClient) -> None:
    intro_id, held = paid_in(ravi, sri)
    view = settlement_of(ravi, intro_id)
    assert view["next"] is None or "also" not in view["next"]
    assert view["proposal"] is None


def test_direct_payment_confirm_and_deny(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    sid = settlement_of(sri, intro_id)["id"]
    out = sri.post("/api/command", json={"text": "partner ko 14500 de diye"}).json()
    assert out["action"] == "direct_recorded" and out["language"] == "hi-en"
    assert ravi.post(f"/api/trust/settlements/{sid}/direct/confirm", json={"pin": "0000"}).status_code == 403
    done = ravi.post(f"/api/trust/settlements/{sid}/direct/confirm", json={"pin": "1111"}).json()
    assert done["status"] == "settled_direct" and score(sri)["settled_count"] == 1


def test_direct_payment_denied_opens_a_dispute(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    sid = settlement_of(sri, intro_id)["id"]
    out = sri.post("/api/command", json={"text": "I paid my partner 14500"}).json()
    assert out["action"] == "direct_recorded" and out["language"] == "en"
    assert sri.post(f"/api/trust/settlements/{sid}/direct/confirm", json={"pin": "2222"}).status_code == 403
    denied = ravi.post(f"/api/trust/settlements/{sid}/direct/deny", json={}).json()
    assert denied["status"] == "disputed" and denied["dispute"]["reason"] == "not_paid"


# ---------------------------------------------------------------- 6. trust + network pause


def test_overdue_pauses_the_network_until_paid(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    shared_before = len(ravi.get("/api/network/opportunities").json())
    sri.put("/api/network/share/LB02", json={"shared": True})
    later(days=7, minutes=1)
    me = score(sri)
    assert me["score"] == 55 and me["band"] == "New" and me["overdue"][0]["status"] == "overdue"
    assert me["paused"]["say"]["en"] == "Settle ₹14,500 with your partner to unpause the network."
    res = sri.post("/api/network/request", json={"opp_id": "op_x"})
    assert res.status_code == 423 and res.json()["error"] == "network paused"
    assert ravi.get("/api/network/opportunities").json() == []  # his shares vanished
    sid = settlement_of(sri, intro_id)["id"]
    sri.post(f"/api/trust/settlements/{sid}/checkout")
    assert sri.post("/api/network/request", json={"opp_id": "op_x"}).status_code == 423  # not paid yet
    sri.post(f"/api/trust/settlements/{sid}/paid")
    assert score(sri)["paused"] is None
    assert sri.post("/api/network/request", json={"opp_id": "op_x"}).status_code == 404
    assert len(ravi.get("/api/network/opportunities").json()) >= shared_before
    assert score(sri)["score"] == 55  # paying later doesn't erase the overdue


def test_tampering_one_ledger_row_breaks_the_chain(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    assert trust.verify_chain(intro_id)["ok"] is True
    first = rows("SELECT id FROM trust_ledger WHERE intro_id = ? ORDER BY id", intro_id)[1][0]
    conn = sqlite3.connect(store.db_path())
    conn.execute("UPDATE trust_ledger SET data = '{\"side\":\"forged\"}' WHERE id = ?", (first,))
    conn.commit()
    conn.close()
    assert trust.verify_chain(intro_id) == {"ok": False, "broken_at": first, "rows": 4}


def test_ledger_is_append_only_in_code() -> None:
    from pathlib import Path

    for path in Path("app").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(UPDATE|DELETE FROM)\s+trust_ledger", text), path


# ---------------------------------------------------------------- privacy + access


def test_public_pay_page_and_blind_cards_say_no_names(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    s = settlement_of(sri, intro_id)
    page = TestClient(app).get(s["share_path"])
    assert page.status_code == 200
    assert "Commission for a 2BHK in Kondapur · ₹29,000 · Cheeti SafeSplit" in page.text
    assert "SANDBOX · no real money moves" in page.text
    for text in (page.text, json.dumps(ravi.get("/api/network/opportunities").json(), ensure_ascii=False),
                 json.dumps(sri.get("/api/network/requests").json(), ensure_ascii=False)):
        for bad in ("Sri Homes", "Ravi", "Priya", "LB01", "LB02", "LB03", '"B02"', '"B01"'):
            assert bad not in text, bad
        assert not TEN_DIGITS.search(re.sub(r"op_[0-9a-f]+", "", text))
    paid = TestClient(app).post(f"{s['share_path']}/paid")
    assert paid.status_code == 200 and "Paid. Thank you." in paid.text
    assert settlement_of(sri, intro_id)["status"] == "held"
    assert TestClient(app).get("/pay/pt_nope").status_code == 404


def test_cards_carry_the_trust_chip(ravi: TestClient) -> None:
    card = priya_card(ravi)
    assert card["trust_band"] == "New" and card["settled_count"] == 0


def test_a_third_broker_gets_404(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    close_to_priya(sri)
    sid = settlement_of(sri, intro_id)["id"]
    aid = agreement_id(ravi, intro_id)
    third = TestClient(app)
    assert third.post("/api/auth/signup", json={"name": "Third", "phone": "9000033333",
                                                 "pin": "4321"}).status_code == 201
    for url in (f"/api/trust/agreements/{aid}", f"/trust/agreement/{aid}",
                f"/api/trust/settlements/{sid}", f"/api/trust/settlements/{sid}/evidence",
                f"/api/trust/codeals/{intro_id}"):
        assert third.get(url).status_code == 404, url
    assert third.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "4321"}).status_code == 404
    assert third.post(f"/api/trust/settlements/{sid}/dispute", json={"reason": "other"}).status_code == 404


def test_delete_everything_keeps_the_partners_proof(sri: TestClient) -> None:
    kiran = TestClient(app)
    kiran_id = kiran.post("/api/auth/signup", json={"name": "Kiran Homes", "phone": "9000011111",
                                                    "pin": "4321"}).json()["id"]
    store.save_client({"name": "Meena", "deal": "rent", "bhk": [2], "localities": ["Kondapur"],
                       "budget": 30000, "parking": "car", "tenant": "family"}, kiran_id)
    card = next(c for c in kiran.get("/api/network/opportunities").json() if c["locality"] == "Kondapur")
    intro_id = kiran.post("/api/network/request", json={"opp_id": card["opp_id"]}).json()["intro_id"]
    sri.post(f"/api/network/requests/{intro_id}/accept", json={})
    aid = agreement_id(sri, intro_id)
    kiran.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "4321"})
    sri.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "2222"})
    res = kiran.post("/api/me/delete", json={"confirm": "DELETE", "pin": "4321"})
    assert res.json()["account_deleted"] is True
    a = sri.get(f"/api/trust/agreements/{aid}").json()
    assert a["terms"]["parties"]["client_broker"]["name"] == "Deleted broker"
    assert a["redacted"] is True and "Kiran" not in json.dumps(a["lines"])
    assert trust.verify_chain(intro_id)["ok"] is True


def test_demo_reset_clears_codeals_without_reusing_ids(ravi: TestClient, sri: TestClient) -> None:
    first = signed(ravi, sri)
    from app import auth

    auth.reset_demo("B02")
    assert rows("SELECT COUNT(*) FROM agreements") == [(0,)]
    assert score(ravi)["score"] == 70
    second = co_deal(ravi, sri)
    assert second != first


def test_network_deal_knows_it_is_unsigned_before_mark_closed(ravi: TestClient, sri: TestClient) -> None:
    """The app shows "Sign the agreement first" BEFORE asking who collected the money."""
    intro_id = co_deal(ravi, sri)
    deal = next(d for d in ravi.get("/api/deals").json() if (d.get("network") or {}).get("intro_id") == intro_id)
    assert deal["network"]["safesplit"]["agreement_status"] == "draft"
    aid = agreement_id(ravi, intro_id)
    ravi.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "1111"})
    sri.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "2222"})
    deal = next(d for d in ravi.get("/api/deals").json() if (d.get("network") or {}).get("intro_id") == intro_id)
    assert deal["network"]["safesplit"]["agreement_status"] == "signed"


def test_every_safesplit_text_has_hindi(ravi: TestClient, sri: TestClient) -> None:
    intro_id = signed(ravi, sri)
    sri.post("/api/command", json={"text": "Kondapur 2BHK rented priya ki"})
    a = ravi.get(f"/api/trust/agreements/{agreement_id(ravi, intro_id)}").json()
    assert len(a["terms"]["text"]["hi"]) == 5
    notes = ravi.get("/api/trust/me").json()["notifications"]
    assert notes and all(set(n["text"]) == {"en", "te", "hi", "kn"} for n in notes)  # kn: F12
