"""F15 scenario 16: counter-offer loops, withdraw, accept after withdraw, decline is blind."""

from __future__ import annotations

import json
import re

from sc_helpers import card_for, network_deal, request

TEN_DIGITS = re.compile(r"(?<![0-9a-f])\d{10}(?![0-9a-f])")


def test_16a_counter_counter_agree_lands_on_the_last_split(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    iid = request(ravi, "C01", 50)
    assert sri.post(f"/api/network/requests/{iid}/accept", json={"split_client_pct": 30}).status_code == 409
    got = sri.post(f"/api/network/requests/{iid}/counter", json={"split_client_pct": 40}).json()
    assert got["status"] == "countered" and got["offer"] == {"mine": 60, "theirs": 40, "waiting_on": "them"}
    assert sri.post(f"/api/network/requests/{iid}/counter", json={"split_client_pct": 35}).status_code == 409
    assert ravi.post(f"/api/network/intros/{iid}/counter", json={"split_client_pct": 40}).status_code == 409
    back = ravi.post(f"/api/network/intros/{iid}/counter", json={"split_client_pct": 45}).json()
    assert back["status"] == "requested" and back["offer"]["mine"] == 45
    assert ravi.post(f"/api/network/intros/{iid}/agree").status_code == 409  # not his move
    done = sri.post(f"/api/network/requests/{iid}/accept", json={}).json()
    assert done["split"] == {"mine": 55, "theirs": 45}
    assert network_deal(ravi, iid)["split_pct"] == 45 and network_deal(sri, iid)["split_pct"] == 55
    terms = ravi.get(f"/api/trust/codeals/{iid}").json()["agreement"]["terms"]
    assert terms["split"] == {"client_broker_pct": 45, "listing_broker_pct": 55}
    assert done["agreement"]["rounds"] == 3


def test_16b_too_many_counters_are_refused(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    iid = request(ravi, "C01", 50)
    splits = iter([40, 48, 41, 47, 42])
    for turn in range(5):
        web, path = (sri, "requests") if turn % 2 == 0 else (ravi, "intros")
        res = web.post(f"/api/network/{path}/{iid}/counter", json={"split_client_pct": next(splits)})
        assert res.status_code == 200, (turn, res.text)
    assert ravi.post(f"/api/network/intros/{iid}/counter", json={"split_client_pct": 44}).status_code == 409
    assert ravi.post(f"/api/network/intros/{iid}/agree").status_code == 200  # agreeing still works


def test_16c_withdraw_before_accept_then_accept_is_refused(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    iid = request(ravi, "C01", 50)
    assert ravi.post(f"/api/network/intros/{iid}/withdraw").json()["status"] == "withdrawn"
    late = sri.post(f"/api/network/requests/{iid}/accept", json={})
    assert late.status_code == 409 and "withdrawn" in late.json()["error"]
    assert ravi.post(f"/api/network/intros/{iid}/withdraw").status_code == 409
    assert ravi.get("/api/network/active").json() == [] and sri.get("/api/network/active").json() == []
    assert world.rows("SELECT COUNT(*) FROM deals WHERE intro_id = ?", iid) == [(0,)]
    assert world.rows("SELECT COUNT(*) FROM agreements") == [(0,)]


def test_16d_decline_reveals_nothing_to_either_side(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    iid = request(ravi, "C01", 50)
    blind = sri.get("/api/network/requests").json()[0]
    assert "name" not in blind["client"] and "Priya" not in json.dumps(blind)
    assert sri.post(f"/api/network/requests/{iid}/decline").json() == {"intro_id": iid, "status": "declined"}
    card = card_for(ravi, "C01")
    assert card["status"] == "declined"
    text = json.dumps({k: v for k, v in card.items() if k != "opp_id"}, ensure_ascii=False)
    for secret in ("LB01", "Sri", "B02", "Anand", "owner"):
        assert secret not in text, secret
    assert not TEN_DIGITS.search(text)
    assert ravi.get("/api/network/active").json() == [] and sri.get("/api/network/active").json() == []
    assert ravi.get(f"/api/network/active/{iid}/whatsapp").status_code == 404
    assert ravi.get(f"/api/trust/codeals/{iid}").status_code == 404
    assert sri.post(f"/api/network/requests/{iid}/accept", json={}).status_code == 409


def test_16e_only_the_right_side_can_act(world) -> None:
    ravi, sri = world.web("B01"), world.web("B02")
    iid = request(ravi, "C01", 50)
    assert ravi.post(f"/api/network/requests/{iid}/accept", json={}).status_code == 404
    assert ravi.post(f"/api/network/requests/{iid}/decline").status_code == 404
    assert sri.post(f"/api/network/intros/{iid}/withdraw").status_code == 404
    assert sri.post(f"/api/network/intros/{iid}/agree").status_code == 404
    again = ravi.post("/api/network/request", json={"opp_id": card_for(ravi, "C01")["opp_id"]})
    assert again.status_code == 409
