"""F09: Cheeti Network, BLIND co-broking (shares, blind cards, intros, the reveal, deals)."""

import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import deals, network, pipeline
from app.main import app

NOW = datetime(2026, 12, 10, 9, 30)
OWNER_NAMES = ("Anand", "Shalini", "Prakash")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today + now."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: NOW.date())
    monkeypatch.setattr(deals, "now", lambda: NOW)


def broker(broker_id: str) -> TestClient:
    """A client logged in as a demo broker (own cookie jar)."""
    web = TestClient(app)
    res = web.post("/api/auth/demo", json={"broker_id": broker_id})
    assert res.status_code == 200, res.text
    return web


@pytest.fixture
def ravi() -> TestClient:
    return broker("B01")


@pytest.fixture
def sri() -> TestClient:
    return broker("B02")


def opps(web: TestClient) -> list[dict]:
    res = web.get("/api/network/opportunities")
    assert res.status_code == 200, res.text
    return res.json()


def priya_card(web: TestClient) -> dict:
    return next(c for c in opps(web) if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")


def without_tokens(cards: list[dict]) -> str:
    """The JSON text minus the opaque tokens (random hex could contain anything)."""
    return json.dumps([{k: v for k, v in c.items() if k != "opp_id"} for c in cards], ensure_ascii=False)


def request_priya(ravi: TestClient, split: int | None = None) -> str:
    body = {"opp_id": priya_card(ravi)["opp_id"]}
    if split is not None:
        body["split_client_pct"] = split
    res = ravi.post("/api/network/request", json=body)
    assert res.status_code == 201, res.text
    return res.json()["intro_id"]


# ---------------------------------------------------------------- bands


def test_bands() -> None:
    assert network.rent_band(29000) == "₹28k–30k"
    assert network.rent_band(47000) == "₹46k–48k"
    assert network.price_band(6_800_000) == "₹65–70 L"
    assert network.price_band(12_300_000) == "₹1.2–1.25 Cr"


# ---------------------------------------------------------------- opportunities


def test_priya_sees_b02_kondapur_blind(ravi: TestClient) -> None:
    cards = opps(ravi)
    card = priya_card(ravi)
    assert card["score"] >= 80
    assert card["bhk"] == 2 and card["deal"] == "rent" and card["rent_band"] == "₹28k–30k"
    assert card["my_client"] == {"id": "C01", "first_name": "Priya (sample)"}
    assert card["opp_id"].startswith("op_") and "LB0" not in card["opp_id"].upper()
    assert len(cards) <= network.MAX_CARDS
    assert [c["score"] for c in cards] == sorted((c["score"] for c in cards), reverse=True)
    text = without_tokens(cards)
    for bad in ("LB0", "Sri Homes", '"B02"', "29000", "floor", "owner", "notes",
                "gated", *OWNER_NAMES):
        assert bad not in text, bad
    for c in cards:
        assert set(c) == {"opp_id", "bhk", "deal", "property_type", "locality", "rent_band",
                          "price_band", "furnishing", "parking", "tenant", "available_from",
                          "score", "reasons", "status", "offer", "my_client",
                          "trust_band", "settled_count",  # F09C: the other broker's trust chip
                          "trust"}  # F18: the blind Trust card (level, score, reasons)


def test_sale_card_has_price_band(ravi: TestClient) -> None:
    sale = [c for c in opps(ravi) if c["deal"] == "sale"]
    for card in sale:
        assert card["price_band"] and card["rent_band"] is None
        assert "6800000" not in json.dumps(card)


def test_my_own_listings_are_never_my_opportunities(ravi: TestClient, sri: TestClient) -> None:
    own = {l["id"] for l in network.store.list_listings("B01")}
    assert own
    for res in (ravi.put("/api/network/share/L01", json={"shared": True}),):
        assert res.status_code == 200 and res.json()["shared"] is True
    with network.connect(write=False) as conn:
        cands = network._candidates(conn, "B01")
    assert cands and all(c["listing_broker"] != "B01" for c in cands)
    assert not {c["listing"]["id"] for c in cands} & own
    assert all(c["my_client"]["id"].startswith("CB") for c in opps(sri))


def test_closed_listing_disappears(ravi: TestClient, sri: TestClient) -> None:
    assert priya_card(ravi)
    res = sri.post("/api/command", json={"text": "Kondapur 2BHK rented"})
    assert res.status_code == 200 and res.json()["action"] == "closed", res.text
    assert not [c for c in opps(ravi) if c["locality"] == "Kondapur" and c["rent_band"] == "₹28k–30k"]


def test_mark_rented_by_id_works_for_lb_ids(ravi: TestClient, sri: TestClient) -> None:
    """The listing page's Mark rented sends '<id> rented': B02's ids look like LB01."""
    res = sri.post("/api/command", json={"text": "LB01 rented"})
    assert res.status_code == 200 and res.json()["action"] == "closed", res.text
    assert sri.get("/api/listings/LB01").json()["listing"]["status"] == "closed"
    assert not [c for c in opps(ravi) if c["locality"] == "Kondapur" and c["rent_band"] == "₹28k–30k"]
    assert ravi.post("/api/command", json={"text": "LB01 rented"}).json()["action"] != "closed"
    again = sri.post("/api/command", json={"text": "LB01 available again"})
    assert again.status_code == 200 and again.json()["action"] == "reopened", again.text
    assert priya_card(ravi)["score"] >= 80  # still shared: back in the network


def test_unshared_listing_cannot_be_requested(ravi: TestClient, sri: TestClient) -> None:
    opp = priya_card(ravi)["opp_id"]
    res = sri.put("/api/network/share/LB01", json={"shared": False})
    assert res.status_code == 200 and res.json()["shared"] is False
    assert ravi.post("/api/network/request", json={"opp_id": opp}).status_code == 404
    assert ravi.post("/api/network/request", json={"opp_id": "op_nonsense"}).status_code == 404
    assert ravi.post("/api/network/request", json={}).status_code == 400


# ---------------------------------------------------------------- sharing switch


def test_share_switch_own_active_only(ravi: TestClient, sri: TestClient) -> None:
    state = ravi.get("/api/network/share/L01").json()
    assert state["shared"] is False and state["can_share"] is True  # default OFF
    assert "never your owner, address or name" in state["preview"]
    assert "27000" not in json.dumps(state) and "27,000" not in state["preview"]
    assert ravi.put("/api/network/share/LB01", json={"shared": True}).status_code == 404
    assert ravi.put("/api/network/share/L01", json={"shared": "yes"}).status_code == 400
    shared = ravi.put("/api/network/share/L01", json={"shared": True}).json()
    assert shared["shared"] is True
    ravi.post("/api/command", json={"text": "L03 rented"})
    assert ravi.put("/api/network/share/L03", json={"shared": True}).status_code == 400
    assert ravi.get("/api/network/share/L02").json()["shared"] is True  # from seed_network.json


def test_demo_reset_reloads_seed_shares(ravi: TestClient) -> None:
    ravi.put("/api/network/share/L02", json={"shared": False})
    assert ravi.post("/api/demo/reset").status_code == 200
    assert ravi.get("/api/network/share/L02").json()["shared"] is True


# ---------------------------------------------------------------- intros


def test_request_is_blind_for_listing_broker(ravi: TestClient, sri: TestClient) -> None:
    intro_id = request_priya(ravi)
    again = ravi.post("/api/network/request", json={"opp_id": priya_card(ravi)["opp_id"]})
    assert again.status_code == 409
    assert priya_card(ravi)["status"] == "requested"
    got = sri.get("/api/network/requests").json()
    assert [r["intro_id"] for r in got] == [intro_id]
    item = got[0]
    assert item["listing"]["id"] == "LB01" and item["listing"]["rent"] == 29000  # his own, full
    assert item["client"]["areas"] == ["Kondapur", "Gachibowli"]
    assert item["client"]["budget_band"] and item["client"]["score"] >= 80
    text = json.dumps(got)
    for bad in ("Priya", '"C01"', "Ravi", '"B01"', "phone_enc"):
        assert bad not in text, bad
    assert sri.get("/api/network/summary").json()["incoming_requests"] == 1
    assert ravi.get("/api/network/requests").json() == []


def test_accept_reveals_both_and_makes_two_deals(ravi: TestClient, sri: TestClient) -> None:
    intro_id = request_priya(ravi)
    assert ravi.post(f"/api/network/requests/{intro_id}/accept", json={}).status_code == 404
    res = sri.post(f"/api/network/requests/{intro_id}/accept", json={})
    assert res.status_code == 200, res.text
    mine = res.json()
    assert mine["partner"]["name"] == "Ravi Realty (demo)"
    assert mine["partner"]["phone_note"] == "demo — no number" and mine["partner"]["whatsapp_url"] is None
    assert mine["client"]["first_name"].startswith("Priya") and mine["client"]["budget"] == 30000
    theirs = ravi.get("/api/network/active").json()
    assert len(theirs) == 1
    seen = theirs[0]
    assert seen["partner"]["name"] == "Sri Homes (demo)" and seen["partner"]["city"] == "Hyderabad"
    assert seen["listing"]["rent"] == 29000 and seen["listing"]["floor"] == 5
    assert "owner_name" not in seen["listing"] and "Anand" not in json.dumps(seen)
    assert seen["split"] == {"mine": 50, "theirs": 50}
    assert "7% of your share" in seen["fee_note"]  # F09B: each broker's own plan fee (B01 Pro)
    ravi_deal = next(d for d in ravi.get("/api/deals").json() if d.get("network"))
    sri_deal = next(d for d in sri.get("/api/deals").json() if d.get("network"))
    for deal, partner, fee in ((ravi_deal, "B02", 7), (sri_deal, "B01", 10)):
        assert deal["stage"] == "sent" and deal["split_pct"] == 50
        assert deal["partner_broker_id"] == partner and deal["commission_expected"] == 14500
        assert f"{fee}% of your share" in deal["network"]["fee_note"]  # F09B: by plan
    assert ravi_deal["client_id"] == "C01" and ravi_deal["listing"]["title"] != "Listing removed"
    assert all(c["my_client"]["id"] != "C01" or c["locality"] != "Kondapur"
               or c["rent_band"] != "₹28k–30k" for c in opps(ravi))
    assert sri.post(f"/api/network/requests/{intro_id}/decline").status_code == 409
    assert ravi.get("/api/network/summary").json()["active"] == 1


def network_deals(web: TestClient) -> list[dict]:
    return [d for d in web.get("/api/deals").json() if d.get("network")]


def nothing_revealed(ravi: TestClient, sri: TestClient) -> None:
    assert ravi.get("/api/network/active").json() == [] == sri.get("/api/network/active").json()
    assert not network_deals(ravi) and not network_deals(sri)
    assert "Sri Homes" not in without_tokens(opps(ravi))
    assert "Priya" not in json.dumps(sri.get("/api/network/requests").json())


def test_split_needs_both_brokers(ravi: TestClient, sri: TestClient) -> None:
    """Sri wants 60%: a counter, NOT a deal. Ravi counters 45; Sri accepts -> 45/55 for both."""
    intro_id = request_priya(ravi, split=50)
    assert sri.post(f"/api/network/requests/{intro_id}/accept",
                    json={"split_client_pct": 40}).status_code == 409  # can't change it silently
    assert sri.post(f"/api/network/requests/{intro_id}/counter",
                    json={"split_client_pct": 150}).status_code == 400
    res = sri.post(f"/api/network/requests/{intro_id}/counter", json={"split_client_pct": 40})
    assert res.status_code == 200 and res.json()["status"] == "countered"
    nothing_revealed(ravi, sri)
    card = priya_card(ravi)
    assert card["status"] == "countered" and card["offer"]["mine"] == 40
    assert card["offer"]["waiting_on"] == "you" and opps(ravi)[0]["opp_id"] == card["opp_id"]
    assert ravi.get("/api/network/summary").json()["counter_offers"] == 1
    assert sri.post(f"/api/network/requests/{intro_id}/accept").status_code == 409  # their move
    assert sri.get("/api/network/requests").json()[0]["offer"]["waiting_on"] == "them"
    back = ravi.post(f"/api/network/intros/{intro_id}/counter", json={"split_client_pct": 45})
    assert back.status_code == 200 and back.json()["status"] == "requested"
    nothing_revealed(ravi, sri)
    assert ravi.post(f"/api/network/intros/{intro_id}/agree").status_code == 409  # not my move
    res = sri.post(f"/api/network/requests/{intro_id}/accept", json={})
    assert res.status_code == 200 and res.json()["split"] == {"mine": 55, "theirs": 45}
    agreed = res.json()["agreement"]
    assert agreed["split_client_pct"] == 45 and agreed["rounds"] == 3
    assert agreed["client_agreed_at"] and agreed["listing_agreed_at"]
    ravi_deal, sri_deal = network_deals(ravi)[0], network_deals(sri)[0]
    assert ravi_deal["split_pct"] == 45 and ravi_deal["commission_expected"] == 13050
    assert sri_deal["split_pct"] == 55 and sri_deal["commission_expected"] == 15950
    assert ravi_deal["network"]["agreed_by_both"] is True


def test_client_broker_agrees_to_counter(ravi: TestClient, sri: TestClient) -> None:
    intro_id = request_priya(ravi)
    sri.post(f"/api/network/requests/{intro_id}/counter", json={"split_client_pct": 40})
    assert sri.post(f"/api/network/intros/{intro_id}/agree").status_code == 404  # not his intro
    res = ravi.post(f"/api/network/intros/{intro_id}/agree")
    assert res.status_code == 200 and res.json()["split"] == {"mine": 40, "theirs": 60}
    assert res.json()["partner"]["name"] == "Sri Homes (demo)"
    assert sri.get("/api/network/active").json()[0]["split"] == {"mine": 60, "theirs": 40}


def test_walk_away_reveals_nothing(ravi: TestClient, sri: TestClient) -> None:
    intro_id = request_priya(ravi)
    sri.post(f"/api/network/requests/{intro_id}/counter", json={"split_client_pct": 30})
    res = ravi.post(f"/api/network/intros/{intro_id}/withdraw")
    assert res.status_code == 200 and res.json()["status"] == "withdrawn"
    nothing_revealed(ravi, sri)
    assert sri.get("/api/network/requests").json() == []
    assert priya_card(ravi)["status"] == "withdrawn"
    assert sri.post(f"/api/network/requests/{intro_id}/accept").status_code == 409


def test_counters_are_limited(ravi: TestClient, sri: TestClient) -> None:
    intro_id = request_priya(ravi, split=50)
    for i in range(network.MAX_OFFERS - 1):
        if i % 2 == 0:
            res = sri.post(f"/api/network/requests/{intro_id}/counter", json={"split_client_pct": 40 - i})
        else:
            res = ravi.post(f"/api/network/intros/{intro_id}/counter", json={"split_client_pct": 50 - i})
        assert res.status_code == 200, res.text
    last = sri.post(f"/api/network/requests/{intro_id}/counter", json={"split_client_pct": 20})
    assert last.status_code == 409
    assert ravi.post(f"/api/network/intros/{intro_id}/counter",
                     json={"split_client_pct": 46}).status_code in (404, 409)


def test_declined_intro_reveals_nothing(ravi: TestClient, sri: TestClient) -> None:
    intro_id = request_priya(ravi)
    res = sri.post(f"/api/network/requests/{intro_id}/decline")
    assert res.status_code == 200 and res.json() == {"intro_id": intro_id, "status": "declined"}
    assert ravi.get("/api/network/active").json() == []
    assert sri.get("/api/network/active").json() == []
    card = priya_card(ravi)
    assert card["status"] == "declined"
    text = without_tokens(opps(ravi))
    for bad in ("Sri Homes", "LB0", "29000", *OWNER_NAMES):
        assert bad not in text
    assert not [d for d in ravi.get("/api/deals").json() if d.get("network")]
    assert not [d for d in sri.get("/api/deals").json() if d.get("network")]
    assert ravi.post("/api/network/request", json={"opp_id": card["opp_id"]}).status_code == 409


def test_whatsapp_link_only_with_a_number(ravi: TestClient, sri: TestClient) -> None:
    intro_id = request_priya(ravi)
    sri.post(f"/api/network/requests/{intro_id}/accept", json={})
    res = ravi.get(f"/api/network/active/{intro_id}/whatsapp", follow_redirects=False)
    assert res.status_code == 404 and res.json()["error"] == "demo — no number"
    stranger = TestClient(app)
    signup = stranger.post("/api/auth/signup", json={"name": "Test Broker", "phone": "9876543210",
                                                     "pin": "4321", "city": "Hyderabad"})
    assert signup.status_code in (200, 201), signup.text
    assert stranger.get(f"/api/network/active/{intro_id}/whatsapp",
                        follow_redirects=False).status_code == 404


def test_summary_counts_and_guest_is_b01(ravi: TestClient) -> None:
    guest = TestClient(app)
    summary = guest.get("/api/network/summary").json()
    assert set(summary) == {"opportunities", "incoming_requests", "counter_offers", "active",
                            # F09C (H): SafeSplit counts on the same poll
                            "settlements_due", "held_paise", "disputes_open", "unread_notifications"}
    assert summary["opportunities"] >= 1
    assert summary == ravi.get("/api/network/summary").json()


def test_network_page_is_served() -> None:
    web = TestClient(app)
    assert web.get("/static/app/pages/network.js").status_code == 200
    assert web.get("/static/app/components/netshare.js").status_code == 200
