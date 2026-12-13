"""F15 scenarios 21-23: cross-broker access over EVERY route, privacy leaks, one PIN lockout."""

from __future__ import annotations

import json
import logging
import re

import pytest
from fastapi.routing import APIRoute

from app import trust
from app.main import app
from sc_helpers import accept, request, settlement, sign

TEN_DIGITS = re.compile(r"(?<![0-9a-f])[6-9]\d{9}(?![0-9a-f])")
REFUSED = {400, 401, 403, 404, 405, 409, 422, 423}
SKIP_PARAMS = {"sample_id", "path", "token"}  # public samples, the app shell, the public pay link
B01_SECRETS = ("Priya", "Ravi", "Srinivas", "Padma", "C01", "L01")


def _kiran_listing(kiran) -> str:
    """The new broker lists a Gachibowli 2BHK and shares it blind (it fits Ravi's Priya)."""
    saved = kiran.post("/api/text", json={"text": "2BHK in Gachibowli rent 29 thousand family only "
                                                  "owner Ramesh 9876512345", "kind": "listing"})
    assert saved.status_code == 200, saved.text
    listing_id = saved.json()["listing"]["id"]
    assert kiran.put(f"/api/network/share/{listing_id}", json={"shared": True}).status_code == 200
    return listing_id


def _ravi_world(world) -> dict:
    """B01 (Ravi) owns one of everything: a co-deal with a new broker (agreement, settlement,
    dispute), an invoice + checkout, a team + invite. Returns the ids to attack with."""
    ravi = world.web("B01")
    kiran, kid, _ = world.signup()
    lid = _kiran_listing(kiran)
    iid = request(ravi, "C01", 50, locality="Gachibowli")
    accept(kiran, iid)
    agreement = sign(ravi, iid, "1111")
    sign(kiran, iid, "4321")
    kiran.post("/api/command", json={"text": f"{lid} rented out", "closed_to": "partner_client"})
    sid = settlement(ravi, iid)["id"]
    did = ravi.post(f"/api/trust/settlements/{sid}/dispute", json={"reason": "other"}).json()["dispute"]["id"]
    ck = ravi.post("/api/billing/checkout", json={"plan": "team", "period": "month"}).json()
    invoice = ravi.post(f"/api/billing/checkout/{ck['id']}/confirm", json={}).json()["invoice_id"]
    assert ravi.post("/api/team", json={"name": "Ravi Team"}).status_code == 201
    invite = ravi.post("/api/team/invite", json={"phone": "9123499999"}).json()["invite_id"]
    deal_id = ravi.get("/api/deals").json()[0]["id"]
    from time import monotonic

    from app import longnote
    longnote.JOBS["LRravi"] = {"id": "LRravi", "broker_id": "B01", "at": monotonic(),
                               "stage": "done", "done": 1, "chunks": 1, "seconds": 60, "items": 1,
                               "result": {"items": [{"id": "L01", "transcript_en": "Priya"}]},
                               "error": None}
    return {"listing_id": "L01", "client_id": "C01", "deal_id": deal_id, "intro_id": iid,
            "agreement_id": agreement["id"], "settlement_id": sid, "dispute_id": did,
            "invoice_id": invoice, "checkout_id": ck["id"], "invite_id": invite, "member_id": "B01",
            "job_id": "LRravi"}


HOSTILE_BODY = {"pin": "2222", "split_client_pct": 50, "amount_rupees": 1000, "reason": "other",
                "into": "L01", "shared": True, "field": "status", "value": "closed",
                "text": "rent 99 thousand", "stage": "closed", "note": "x", "phone": "9876543210"}


def _routes() -> list[tuple[str, str, list[str]]]:
    out = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        params = re.findall(r"{(\w+)(?::\w+)?}", route.path)
        if not params or set(params) & SKIP_PARAMS:
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            out.append((method, route.path, params))
    return out


def test_21_another_broker_with_b01s_ids_gets_nothing_on_every_route(world) -> None:
    ids = _ravi_world(world)
    sri = world.web("B02")
    checked = 0
    for method, path, params in _routes():
        missing = [p for p in params if p not in ids]
        assert not missing, f"no B01 id for {missing} in {path}: add one to _ravi_world"
        url = path
        for name in params:
            url = re.sub(r"{" + name + r"(?::\w+)?}", ids[name], url)
        res = sri.request(method, url, json=HOSTILE_BODY if method != "GET" else None,
                          follow_redirects=False)
        assert res.status_code in REFUSED, (method, url, res.status_code, res.text[:200])
        for secret in B01_SECRETS:
            assert secret not in res.text, (method, url, secret)
        checked += 1
    assert checked >= 40
    # nothing of B01's changed: his listing is still active, his settlement still disputed
    ravi = world.web("B01")
    assert ravi.get("/api/listings/L01").json()["listing"]["status"] == "active"
    assert ravi.get(f"/api/trust/settlements/{ids['settlement_id']}").json()["status"] == "disputed"
    assert world.web().get("/pay/pt_nottherealtoken").status_code == 404


# ---------------------------------------------------------------- 22


def _no_secrets(blob, *secrets: str) -> None:
    text = json.dumps(blob, ensure_ascii=False) if not isinstance(blob, str) else blob
    assert not TEN_DIGITS.search(text), TEN_DIGITS.search(text)
    for secret in secrets:  # whole words: "B01" must not match inside Sri's own "LB01"
        assert not re.search(rf"\b{re.escape(secret)}", text), secret


def test_22_no_number_name_or_id_in_blind_cards_pay_page_share_texts_news_or_logs(world, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    ravi, sri = world.web("B01"), world.web("B02")
    kiran, kid, phone = world.signup()
    kiran.post("/api/clients", json={"name": "Mohan (sample)", "deal": "rent", "bhk": [2], "budget": 31000,
                                     "localities": ["Kondapur", "Gachibowli"], "phone": "9876500022"})
    # blind cards (both directions) and the share preview
    for web, owner_secrets in ((ravi, ("LB0", "B02", "Sri", "Anand", "Shalini", "Prakash")),
                               (kiran, ("LB0", "B02", "Sri", "Anand", "L02", "B01", "Ravi", "Padma"))):
        cards = web.get("/api/network/opportunities").json()
        assert cards
        _no_secrets([{k: v for k, v in c.items() if k not in ("opp_id", "my_client")} for c in cards],
                    *owner_secrets)
    iid = request(ravi, "C01", 50)
    _no_secrets(sri.get("/api/network/requests").json(), "Priya", "Ravi", "C01", "B01")
    share = sri.get("/api/network/share/LB01").json()
    _no_secrets([share["card"], share["preview"]], "Anand", "LB01", "Sri")
    # share texts and group posts never carry the owner's number or name
    said = ravi.post("/api/text", json={"text": "3BHK Madhapur rent 45 thousand owner Ramesh "
                                                "98765 43210 call after 6", "kind": "listing"}).json()
    _no_secrets([said["share"]["text"], said["share"]["group_text"], said["share"]["whatsapp_url"],
                 said["share"]["group_whatsapp_url"]], "Ramesh")
    assert said["listing"]["phone_masked"] == "98XXXXXX10"
    # the public pay page: only "Commission for a 2BHK in Kondapur · ₹29,000"
    accept(sri, iid)
    sign(ravi, iid, "1111"), sign(sri, iid, "2222")
    sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "partner_client"})
    s = settlement(sri, iid)
    page = world.web().get(s["share_path"]).text
    assert "Commission for a 2BHK in Kondapur" in page
    _no_secrets(page, "Priya", "Ravi", "Sri", s["id"], iid, "LB01", "B01", "B02")
    # client phones and the broker's own phone never come back in default answers
    made = ravi.post("/api/clients", json={"name": "Tara (sample)", "phone": "9876500011", "deal": "rent"})
    assert made.status_code == 201 and made.json()["phone_masked"] == "98XXXXXX11"
    _no_secrets(ravi.get("/api/clients").json())
    _no_secrets(kiran.get("/api/me").json())
    # notifications of every broker
    for web in (ravi, sri, kiran):
        _no_secrets(web.get("/api/trust/me").json()["notifications"])
    # a bad request that carries a number must not put it in the log
    assert world.web().post("/api/auth/login", json={"phone": ["9876543210"], "pin": 1234}).status_code == 422
    assert world.web().post("/api/listings/L01/fix", json={"field": ["9876543210"]}).status_code == 422
    ravi.post("/api/clients/C01/phone", json={"pin": "1111"})
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert phone not in logged and "9876543210" not in logged and "9876500011" not in logged
    assert not TEN_DIGITS.search(logged), TEN_DIGITS.search(logged)


# ---------------------------------------------------------------- 23


def test_23_wrong_pins_anywhere_share_one_lockout(world) -> None:
    ravi = world.web("B01")
    kiran, kid, phone = world.signup()
    lid = _kiran_listing(kiran)
    client = kiran.post("/api/clients", json={"name": "Hari (sample)", "phone": "9876501234", "deal": "rent"}).json()
    iid = request(ravi, "C01", 50, locality="Gachibowli")
    accept(kiran, iid)
    aid = sign(ravi, iid, "1111")["id"]
    sign(kiran, iid, "4321")
    kiran.post("/api/command", json={"text": f"{lid} rented out", "closed_to": "partner_client"})
    sid = settlement(kiran, iid)["id"]
    kiran.post(f"/api/trust/settlements/{sid}/checkout")
    assert kiran.post(f"/api/trust/settlements/{sid}/paid").json()["status"] == "held"
    stranger = world.web()
    wrong = [
        lambda: stranger.post("/api/auth/login", json={"phone": phone, "pin": "0000"}),
        lambda: kiran.post(f"/api/clients/{client['id']}/phone", json={"pin": "0000"}),
        lambda: kiran.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "0000"}),
        lambda: kiran.post("/api/auth/verify-pin", json={"pin": "0000"}),
        lambda: kiran.post(f"/api/trust/settlements/{sid}/release", json={"pin": "0000"}),
    ]
    codes = [call().status_code for call in wrong]
    assert codes[:4] in ([401, 401, 403, 401],), codes
    assert codes[4] == 423
    right = {
        "login": stranger.post("/api/auth/login", json={"phone": phone, "pin": "4321"}),
        "reveal": kiran.post(f"/api/clients/{client['id']}/phone", json={"pin": "4321"}),
        "sign": kiran.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "4321"}),
        "release": kiran.post(f"/api/trust/settlements/{sid}/release", json={"pin": "4321"}),
        "verify": kiran.post("/api/auth/verify-pin", json={"pin": "4321"}),
        "delete": kiran.post("/api/me/delete", json={"confirm": "DELETE", "pin": "4321"}),
    }
    assert {name: res.status_code for name, res in right.items()} == {name: 423 for name in right}
    assert all("Locked" in res.json()["error"] for res in right.values())
    assert settlement(kiran, iid)["status"] == "held"
    assert trust.verify_chain(iid)["ok"] is True
