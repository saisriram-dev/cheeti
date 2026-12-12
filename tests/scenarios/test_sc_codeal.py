"""F15 scenarios 1-14: co-broking + SafeSplit, end to end through the HTTP API.

Ravi (B01, Pro 7%) brings Priya (C01) for Sri's (B02, Free 10%) Kondapur 2BHK LB01
(rent ₹29,000 -> commission estimate ₹29,000 = 2,900,000 paise) at 50/50.
"""

from __future__ import annotations

import threading

from app import commands, store, trust
from sc_helpers import (accept, codeal, kiran_client, network_deal, request, settlement, sign,
                        World)

TOTAL = 2_900_000
HALF = 1_450_000


def close_lb01(sri, **answer) -> dict:
    res = sri.post("/api/command", json={"text": "LB01 rented out", **answer})
    assert res.status_code == 200, res.text
    return res.json()


def pay_into_safesplit(sri, sid: str) -> dict:
    assert sri.post(f"/api/trust/settlements/{sid}/checkout").status_code == 200
    res = sri.post(f"/api/trust/settlements/{sid}/paid")
    assert res.status_code == 200, res.text
    return res.json()


def count_open_settlements(world: World, intro_id: str | None = None) -> int:
    sql = "SELECT COUNT(*) FROM settlements WHERE status != 'cancelled'"
    return world.rows(sql + (" AND intro_id = ?" if intro_id else ""), *([intro_id] if intro_id else []))[0][0]


# ---------------------------------------------------------------- 1


def test_01_signed_codeal_rented_to_partner_client_settles_and_releases(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    out = close_lb01(sri, closed_to="partner_client")
    assert out["safesplit"]["settlement"]["created"] is True
    s = settlement(sri, iid)
    assert s["status"] == "due" and s["i_collect"] is True
    b = s["breakdown"]
    assert b["total_paise"] == TOTAL and b["split_client_pct"] == 50
    assert b["client_broker"] == {"share_paise": HALF, "fee_pct": 7, "fee_paise": 101_500,
                                  "net_paise": 1_348_500}
    assert b["listing_broker"] == {"share_paise": HALF, "fee_pct": 10, "fee_paise": 145_000,
                                   "net_paise": 1_305_000}
    assert b["cheeti_fee_total_paise"] == 246_500
    assert all(isinstance(v, int) for side in ("client_broker", "listing_broker")
               for v in b[side].values())
    assert count_open_settlements(world) == 1
    for web in (ravi, sri):  # both deals closed with each one's share in rupees
        deal = network_deal(web, iid)
        assert deal["stage"] == "closed" and deal["commission_earned"] == 14_500
    assert pay_into_safesplit(sri, s["id"])["status"] == "held"
    first = ravi.post(f"/api/trust/settlements/{s['id']}/release", json={"pin": "1111"}).json()
    assert first["status"] == "held" and first["i_confirmed"] and not first["they_confirmed"]
    done = sri.post(f"/api/trust/settlements/{s['id']}/release", json={"pin": "2222"}).json()
    assert done["status"] == "released"
    payouts = {p["broker_id"]: p["net_paise"] for p in done["breakdown"]["payouts"]}
    assert payouts == {"B01": 1_348_500, "B02": 1_305_000}
    assert codeal(ravi, iid)["chain"]["ok"] is True
    assert count_open_settlements(world) == 1


# ---------------------------------------------------------------- 2


def test_02_own_client_means_no_settlement_partner_told_and_can_challenge(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    out = close_lb01(sri, closed_to="own_client")
    assert out["safesplit"]["settlement"] is None and out["safesplit"]["elsewhere"] == [iid]
    assert count_open_settlements(world) == 0
    news = ravi.get("/api/trust/me").json()["notifications"]
    assert any(n["kind"] == "closed_elsewhere" for n in news)
    view = codeal(ravi, iid)
    assert view["closure"]["state"] == "elsewhere" and view["next"]["action"] == "challenge"
    assert sri.post(f"/api/trust/intros/{iid}/challenge", json={}).status_code == 409  # not the closer
    res = ravi.post(f"/api/trust/intros/{iid}/challenge", json={"note": "Priya took it"})
    assert res.status_code == 201, res.text
    got = res.json()
    assert got["status"] == "disputed" and got["i_collect"] is False
    assert ravi.post(f"/api/trust/intros/{iid}/challenge", json={}).status_code == 409  # only once
    assert count_open_settlements(world) == 1


def test_02b_no_challenge_in_7_days_ends_the_codeal_with_nothing_owed(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="other")
    world.later(days=7, minutes=1)
    ravi.get("/api/trust/me")  # time passing runs on reads
    view = codeal(ravi, iid)
    assert view["closure"]["state"] == "ended" and view["settlement"] is None
    assert network_deal(ravi, iid)["stage"] == "lost"
    assert ravi.post(f"/api/trust/intros/{iid}/challenge", json={}).status_code == 409
    assert count_open_settlements(world) == 0


# ---------------------------------------------------------------- 3


def test_03_two_codeals_on_one_listing_only_the_taker_settles(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    kiran, kid, _ = world.signup()
    their_client = kiran_client(kiran, "Mohan (sample)")
    n_ravi = request(ravi, "C01")
    n_kiran = request(kiran, their_client)
    for iid in (n_ravi, n_kiran):
        accept(sri, iid)
    sign(ravi, n_ravi, "1111"), sign(sri, n_ravi, "2222")
    sign(kiran, n_kiran, "4321"), sign(sri, n_kiran, "2222")
    asked = sri.post("/api/command", json={"text": "LB01 rented out"})
    assert asked.status_code == 409
    options = {o.get("intro_id") for o in asked.json()["options"]}
    assert {n_ravi, n_kiran} <= options
    close_lb01(sri, closed_to="partner_client", intro_id=n_kiran)
    assert settlement(kiran, n_kiran)["status"] == "due"
    assert settlement(ravi, n_ravi) is None
    assert codeal(ravi, n_ravi)["closure"]["state"] == "elsewhere"
    lost = network_deal(ravi, n_ravi)
    assert lost["stage"] == "lost" and lost["history"][-1]["reason"] == "listing closed elsewhere"
    assert world.rows("SELECT intro_id FROM settlements") == [(n_kiran,)]
    world.later(days=8)
    ravi.get("/api/trust/me")
    assert codeal(ravi, n_ravi)["closure"]["state"] == "ended"
    assert count_open_settlements(world) == 1


# ---------------------------------------------------------------- 4 + 5


def test_04_client_broker_closes_first_then_listing_broker_still_one_settlement(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    deal = network_deal(ravi, iid)
    res = ravi.patch(f"/api/deals/{deal['id']}", json={"stage": "closed", "collected_by": "partner"})
    assert res.status_code == 200, res.text
    s = settlement(ravi, iid)
    assert s["status"] == "due" and s["i_collect"] is False and s["amount_total_paise"] == TOTAL
    again = sri.post("/api/command", json={"text": "LB01 rented out"})  # no question: already closed
    assert again.status_code == 200 and again.json()["action"] == "closed"
    sri_deal = network_deal(sri, iid)
    assert sri.patch(f"/api/deals/{sri_deal['id']}", json={"stage": "closed"}).status_code == 200
    assert count_open_settlements(world) == 1


def test_05_both_close_in_the_same_second_one_settlement(world, signed_codeal) -> None:
    iid = signed_codeal["intro_id"]
    deal_id = network_deal(signed_codeal["ravi"], iid)["id"]
    start = threading.Barrier(3)
    errors: list[BaseException] = []

    def run(fn) -> None:
        try:
            start.wait()
            fn()
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    jobs = [lambda: commands.close_listing("LB01", "B02", closed_to="partner_client"),
            lambda: trust.on_deal_closed(deal_id, "B01", {}),
            lambda: commands.close_listing("LB01", "B02", closed_to="partner_client")]
    with store.connect() as conn:  # the deal row is marked closed first, as deals.update does
        conn.execute("UPDATE deals SET stage = 'closed' WHERE id = ?", (deal_id,))
    threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors, errors
    assert count_open_settlements(world) == 1
    assert len(world.rows("SELECT id FROM settlements")) == 1


# ---------------------------------------------------------------- 6


def test_06_closing_before_both_signed_is_blocked_then_works(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    iid = request(ravi, "C01")
    accept(sri, iid)
    deal = network_deal(ravi, iid)
    blocked = ravi.patch(f"/api/deals/{deal['id']}", json={"stage": "closed"})
    assert blocked.status_code == 409 and blocked.json()["need"] == "sign"
    said = ravi.post("/api/command", json={"text": f"{deal['id']} deal closed"}).json()
    assert said["action"] == "sign_first"  # (just "Priya" asks which deal: she has a demo deal too)
    assert network_deal(ravi, iid)["stage"] != "closed"
    sign(ravi, iid, "1111")
    assert ravi.patch(f"/api/deals/{deal['id']}", json={"stage": "closed"}).status_code == 409
    sign(sri, iid, "2222")
    assert ravi.patch(f"/api/deals/{deal['id']}", json={"stage": "closed"}).status_code == 200
    assert settlement(ravi, iid)["status"] == "due"


# ---------------------------------------------------------------- 7


def test_07a_reopen_while_due_cancels_the_settlement(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="partner_client")
    out = sri.post("/api/command", json={"text": "LB01 available again"}).json()
    assert out["action"] == "reopened" and out["safesplit"]["reopened"][0]["result"] == "cancelled"
    assert world.rows("SELECT status FROM settlements") == [("cancelled",)]
    assert codeal(ravi, iid)["closure"] is None
    assert network_deal(ravi, iid)["stage"] == "negotiating"


def test_07b_reopen_while_held_needs_both_pins_to_refund(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="partner_client")
    sid = settlement(sri, iid)["id"]
    pay_into_safesplit(sri, sid)
    out = sri.post("/api/command", json={"text": "LB01 available again"}).json()
    assert out["safesplit"]["reopened"][0]["result"] == "held_needs_both_pins"
    assert sri.post(f"/api/trust/settlements/{sid}/cancel", json={"pin": "2222"}).json()["status"] == "held"
    assert ravi.post(f"/api/trust/settlements/{sid}/cancel", json={"pin": "0000"}).status_code == 403
    done = ravi.post(f"/api/trust/settlements/{sid}/cancel", json={"pin": "1111"}).json()
    assert done["status"] == "cancelled"
    assert any(e["event"] == "refunded" for e in sri.get(f"/api/trust/settlements/{sid}/evidence").json()["ledger"])


def test_07c_reopen_after_release_changes_nothing(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="partner_client")
    sid = settlement(sri, iid)["id"]
    pay_into_safesplit(sri, sid)
    ravi.post(f"/api/trust/settlements/{sid}/release", json={"pin": "1111"})
    sri.post(f"/api/trust/settlements/{sid}/release", json={"pin": "2222"})
    out = sri.post("/api/command", json={"text": "LB01 available again"}).json()
    assert out["safesplit"]["reopened"][0]["result"] == "already_settled"
    assert world.rows("SELECT status FROM settlements") == [("released",)]


# ---------------------------------------------------------------- 8


def test_08_rent_amended_after_signing_keeps_terms_amount_disputed_and_resolved(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    before = codeal(ravi, iid)["agreement"]
    assert sri.post("/api/command", json={"text": "LB01 rent 35 thousand"}).json()["action"] == "amended"
    after = codeal(ravi, iid)["agreement"]
    assert after["terms"] == before["terms"] and after["terms_hash"] == before["terms_hash"]
    assert after["hash_ok"] is True and after["my_split_pct"] == 50 and after["my_fee_pct"] == 7
    close_lb01(sri, closed_to="partner_client")
    s = settlement(sri, iid)
    assert s["amount_total_paise"] == TOTAL  # the signed estimate, until the collector enters one
    entered = sri.post(f"/api/trust/settlements/{s['id']}/amount", json={"amount_rupees": 35000}).json()
    assert entered["amount_total_paise"] == 3_500_000
    assert entered["breakdown"]["split_client_pct"] == 50 and entered["breakdown"]["listing_broker"]["fee_pct"] == 10
    assert ravi.post(f"/api/trust/settlements/{s['id']}/amount", json={"amount_rupees": 1}).status_code == 403
    disputed = ravi.post(f"/api/trust/settlements/{s['id']}/dispute",
                         json={"reason": "wrong_amount", "note": "It was 40k"}).json()
    did = disputed["dispute"]["id"]
    assert disputed["status"] == "disputed"
    ravi.post(f"/api/trust/disputes/{did}/propose", json={"amount_rupees": 40000})
    assert ravi.post(f"/api/trust/disputes/{did}/agree", json={"pin": "1111"}).status_code == 409
    done = sri.post(f"/api/trust/disputes/{did}/agree", json={"pin": "2222"}).json()
    assert done["status"] == "due" and done["amount_total_paise"] == 4_000_000
    assert done["breakdown"]["client_broker"]["share_paise"] == 2_000_000


# ---------------------------------------------------------------- 9


def test_09_plan_changes_after_signing_never_change_the_fees(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    world.execute("UPDATE brokers SET plan = 'free', plan_until = NULL WHERE id = 'B01'")  # pro -> free
    ck = sri.post("/api/billing/checkout", json={"plan": "team", "period": "month"}).json()
    assert sri.post(f"/api/billing/checkout/{ck['id']}/confirm", json={}).status_code == 200  # free -> team
    assert ravi.get("/api/billing/me").json()["plan"]["fee_pct"] == 10
    assert sri.get("/api/billing/me").json()["plan"]["fee_pct"] == 5
    close_lb01(sri, closed_to="partner_client")
    s = settlement(sri, iid)
    assert s["breakdown"]["client_broker"]["fee_pct"] == 7 and s["breakdown"]["listing_broker"]["fee_pct"] == 10
    held = pay_into_safesplit(sri, s["id"])
    assert held["breakdown"]["client_broker"]["fee_paise"] == 101_500
    assert held["breakdown"]["listing_broker"]["fee_paise"] == 145_000


# ---------------------------------------------------------------- 10


def test_10_unsharing_cancels_pending_requests_but_accepted_codeals_continue(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    kiran, _, _ = world.signup()
    accepted = request(kiran, kiran_client(kiran, "Mohan (sample)"))
    accept(sri, accepted)
    pending = request(ravi, "C01")
    assert sri.put("/api/network/share/LB01", json={"shared": False}).json()["shared"] is False
    assert world.rows("SELECT status FROM intros WHERE id = ?", pending) == [("cancelled",)]
    assert sri.get("/api/network/requests").json() == []
    assert sri.post(f"/api/network/requests/{pending}/accept", json={}).status_code == 409
    news = ravi.get("/api/trust/me").json()["notifications"]
    assert any(n["kind"] == "request_closed" for n in news)
    assert "LB01" not in str(news) and "Sri" not in str(news)  # still blind
    assert any(a["intro_id"] == accepted for a in kiran.get("/api/network/active").json())
    assert any(a["intro_id"] == accepted for a in sri.get("/api/network/active").json())


# ---------------------------------------------------------------- 11


def test_11_client_deleted_after_accept_codeal_and_settlement_still_work(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    assert ravi.delete("/api/clients/C01").status_code == 200
    for web in (ravi, sri):  # the co-deal stays visible from the signed snapshot
        item = next(a for a in web.get("/api/network/active").json() if a["intro_id"] == iid)
        assert item["client"]["first_name" if web is sri else "name"].startswith("Priya")
    close_lb01(sri, closed_to="partner_client")
    s = settlement(sri, iid)
    assert s["status"] == "due" and s["client_first_name"].startswith("Priya")
    pay_into_safesplit(sri, s["id"])
    ravi.post(f"/api/trust/settlements/{s['id']}/release", json={"pin": "1111"})
    assert sri.post(f"/api/trust/settlements/{s['id']}/release", json={"pin": "2222"}).json()["status"] == "released"


def test_11b_a_deleted_clients_id_is_never_given_to_a_new_client(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    newest = kiran_client(ravi, "Teja (sample)")
    iid = request(ravi, newest)
    accept(sri, iid)
    assert ravi.delete(f"/api/clients/{newest}").status_code == 200
    again = kiran_client(ravi, "Uma (sample)")
    assert again != newest
    seen = next(a for a in sri.get("/api/network/active").json() if a["intro_id"] == iid)
    assert seen["client"]["first_name"].startswith("Teja")


# ---------------------------------------------------------------- 12


def test_12_broker_deletes_account_mid_settlement(world) -> None:
    sri = world.web("B02")
    kiran, kid, _ = world.signup()
    iid = request(kiran, kiran_client(kiran, "Mohan (sample)"))
    accept(sri, iid)
    sign(kiran, iid, "4321"), sign(sri, iid, "2222")
    close_lb01(sri, closed_to="partner_client")
    sid = settlement(sri, iid)["id"]
    gone = kiran.post("/api/me/delete", json={"confirm": "DELETE", "pin": "4321"})
    assert gone.status_code == 200 and gone.json()["account_deleted"] is True
    view = codeal(sri, iid)
    assert view["partner_name"] == "Deleted broker" and view["agreement"]["redacted"] is True
    assert view["chain"]["ok"] is True
    evidence = sri.get(f"/api/trust/settlements/{sid}/evidence").json()
    assert evidence["agreement"]["terms"]["parties"]["client_broker"]["name"] == "Deleted broker"
    assert len(evidence["ledger"]) >= 4
    pay_into_safesplit(sri, sid)
    sri.post(f"/api/trust/settlements/{sid}/release", json={"pin": "2222"})
    world.later(hours=73)
    sri.get("/api/trust/me")
    assert settlement(sri, iid)["status"] == "released"
    # nothing else of his remains: no row with his id in any broker-owned table
    for table, column in (("brokers", "id"), ("sessions", "broker_id"), ("listings", "broker_id"),
                          ("clients", "broker_id"), ("deals", "broker_id"), ("usage", "broker_id"),
                          ("notifications", "broker_id"), ("privacy_log", "broker_id"),
                          ("network_shares", "broker_id"), ("checkouts", "broker_id")):
        assert world.rows(f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", kid) == [(0,)], table
    assert "Kiran" not in str(world.rows("SELECT terms FROM agreements"))
    # and his id is never handed to the next broker who signs up
    _, next_id, _ = world.signup("Lalitha Homes")
    assert next_id != kid
    assert codeal(sri, iid)["partner_name"] == "Deleted broker"
    assert world.orphans() == {}


# ---------------------------------------------------------------- 13


def test_13_overdue_pauses_the_network_until_paid(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="partner_client")
    harish = next(c for c in sri.get("/api/network/opportunities").json() if c["my_client"]["id"] == "CB01")
    sid = settlement(sri, iid)["id"]
    world.later(days=7, minutes=1)
    assert sri.get("/api/trust/me").json()["paused"]["settlement_id"] == sid
    paused = sri.post("/api/network/request", json={"opp_id": harish["opp_id"]})
    assert paused.status_code == 423 and paused.json()["error"] == "network paused"
    shared = {c["locality"] for c in ravi.get("/api/network/opportunities").json()}
    assert "Nanakramguda" not in shared  # Sri's LB02 is hidden while he is overdue
    held = pay_into_safesplit(sri, sid)
    assert held["status"] == "held"
    assert sri.get("/api/trust/me").json()["paused"] is None
    assert sri.post("/api/network/request", json={"opp_id": harish["opp_id"]}).status_code == 201


# ---------------------------------------------------------------- 14


def test_14a_direct_payment_confirmed_with_pin(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="partner_client")
    sid = settlement(sri, iid)["id"]
    claimed = sri.post(f"/api/trust/settlements/{sid}/direct", json={"amount_rupees": 14500}).json()
    assert claimed["status"] == "awaiting_payment" and claimed["method"] == "direct"
    assert sri.post(f"/api/trust/settlements/{sid}/direct/confirm", json={"pin": "2222"}).status_code == 403
    assert sri.post(f"/api/trust/settlements/{sid}/checkout").status_code == 409
    done = ravi.post(f"/api/trust/settlements/{sid}/direct/confirm", json={"pin": "1111"}).json()
    assert done["status"] == "settled_direct"
    assert ravi.get("/api/trust/me").json()["settled_count"] == 0  # Ravi didn't collect
    assert sri.get("/api/trust/me").json()["settled_count"] == 1


def test_14b_direct_denied_becomes_a_dispute_then_settled(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="partner_client")
    sid = settlement(sri, iid)["id"]
    sri.post(f"/api/trust/settlements/{sid}/direct", json={"amount_rupees": 10000})
    denied = ravi.post(f"/api/trust/settlements/{sid}/direct/deny", json={"note": "Only got 10k of 14.5k"}).json()
    assert denied["status"] == "disputed" and denied["dispute"]["reason"] == "not_paid"
    did = denied["dispute"]["id"]
    sri.post(f"/api/trust/disputes/{did}/propose", json={"split_client_pct": 40})
    back = ravi.post(f"/api/trust/disputes/{did}/agree", json={"pin": "1111"}).json()
    assert back["status"] == "due" and back["breakdown"]["split_client_pct"] == 40
    sri.post(f"/api/trust/settlements/{sid}/direct", json={"amount_rupees": 11600})
    assert ravi.post(f"/api/trust/settlements/{sid}/direct/confirm", json={"pin": "1111"}).json()["status"] == "settled_direct"


def test_14c_held_money_disputed_then_new_split_agreed_releases(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    close_lb01(sri, closed_to="partner_client")
    sid = settlement(sri, iid)["id"]
    pay_into_safesplit(sri, sid)
    did = ravi.post(f"/api/trust/settlements/{sid}/dispute", json={"reason": "other"}).json()["dispute"]["id"]
    assert sri.post(f"/api/trust/settlements/{sid}/release", json={"pin": "2222"}).status_code == 409
    world.later(hours=80)  # an open dispute keeps the money frozen past 72 h
    ravi.get("/api/trust/me")
    assert settlement(ravi, iid)["status"] == "disputed"
    ravi.post(f"/api/trust/disputes/{did}/propose", json={"split_client_pct": 60})
    done = sri.post(f"/api/trust/disputes/{did}/agree", json={"pin": "2222"}).json()
    assert done["status"] == "released"
    assert done["breakdown"]["client_broker"]["share_paise"] == 1_740_000
    assert sum(p["net_paise"] for p in done["breakdown"]["payouts"]) == (
        TOTAL - done["breakdown"]["cheeti_fee_total_paise"])
