"""F15 scenario 15: Demo reset in the middle of every co-broking flow -> clean state, no
orphan rows, and "Stage the SafeSplit scene" works again right after."""

from __future__ import annotations

import pytest

from sc_helpers import accept, kiran_client, request, settlement, sign


def _until(world, stage: str) -> None:
    """Drive Ravi (B01) <-> Sri (B02) on Priya + LB01 up to `stage`, plus a co-deal of a new
    broker on the same flat, so a reset also meets a third party's rows."""
    ravi, sri = world.web("B01"), world.web("B02")
    kiran, _, _ = world.signup()
    other = request(kiran, kiran_client(kiran, "Mohan (sample)"))
    accept(sri, other)
    iid = request(ravi, "C01", 50)
    if stage == "requested":
        return
    if stage == "countered":
        sri.post(f"/api/network/requests/{iid}/counter", json={"split_client_pct": 40})
        return
    accept(sri, iid)
    if stage == "accepted":
        return
    sign(ravi, iid, "1111"), sign(sri, iid, "2222")
    if stage == "signed":
        return
    sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "partner_client",
                                   "intro_id": iid})
    sid = settlement(sri, iid)["id"]
    if stage == "due":
        return
    if stage == "overdue":
        world.later(days=8)
        sri.get("/api/trust/me")
        return
    if stage == "elsewhere":
        sri.post("/api/command", json={"text": "LB01 available again"})
        sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "own_client"})
        return
    sri.post(f"/api/trust/settlements/{sid}/checkout")
    sri.post(f"/api/trust/settlements/{sid}/paid")
    if stage == "held":
        return
    if stage == "disputed":
        ravi.post(f"/api/trust/settlements/{sid}/dispute", json={"reason": "other"})
        return
    ravi.post(f"/api/trust/settlements/{sid}/release", json={"pin": "1111"})
    sri.post(f"/api/trust/settlements/{sid}/release", json={"pin": "2222"})
    assert settlement(sri, iid)["status"] == "released"


STAGES = ("requested", "countered", "accepted", "signed", "due", "overdue", "elsewhere", "held",
          "disputed", "released")


@pytest.mark.parametrize("who", ["B01", "B02"])
@pytest.mark.parametrize("stage", STAGES)
def test_15_demo_reset_mid_flow_is_clean_and_the_scene_stages_again(world, stage: str, who: str) -> None:
    _until(world, stage)
    web = world.web(who)
    assert web.post("/api/demo/reset").status_code == 200
    assert world.orphans() == {}
    mine = world.rows("SELECT COUNT(*) FROM intros WHERE client_broker_id = ? OR listing_broker_id = ?",
                      who, who)
    assert mine == [(0,)]
    assert web.get("/api/trust/me").json()["paused"] is None
    scene = web.post("/api/demo/safesplit-scene")
    assert scene.status_code == 201, scene.text
    assert scene.json()["status"] == "signed"
    assert world.orphans() == {}
    # the scene can be finished like in the demo
    sri = world.web("B02")
    said = sri.post("/api/command", json={"text": "Kondapur 2BHK rented priya ki"})
    assert said.status_code == 200, said.text
    assert settlement(sri, scene.json()["intro_id"])["status"] == "due"
