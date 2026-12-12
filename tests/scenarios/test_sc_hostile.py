"""F15 scenario 24: hostile input on EVERY POST/PUT/PATCH/DELETE route -> a friendly 4xx,
never a 500, never stored HTML that runs."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import app

IDS = {"listing_id": "L01", "client_id": "C01", "deal_id": "D001", "intro_id": "N001",
       "agreement_id": "A001", "settlement_id": "S001", "dispute_id": "DS001",
       "invoice_id": "INV-2026-0001", "checkout_id": "CK001", "invite_id": "TI001",
       "member_id": "B02", "sample_id": "s1", "token": "pt_x", "path": "home"}
SKIP = {("POST", "/api/auth/logout"), ("POST", "/api/auth/logout-all"), ("POST", "/api/demo/judge")}
BIG = "a" * 1_000_000
SCRIPT = "<script>alert('x')</script>"
SQL = "'); DROP TABLE listings; --"
EMOJI = "🏠🔥😀" * 50
FIELDS = ("text", "name", "phone", "pin", "kind", "opp_id", "split_client_pct", "amount_rupees",
          "commission_total", "commission_earned", "commission_expected", "stage", "listing_id",
          "client_id", "budget", "bhk", "localities", "field", "value", "reason", "note", "into",
          "shared", "plan", "period", "coupon", "confirm", "session_id", "language", "speaker",
          "pace", "temperature", "account_id", "next_action_at", "closed_to", "deal", "city")


def _fill(value) -> dict:
    return {name: value for name in FIELDS}


BODIES: dict[str, bytes | dict | list | str | None] = {
    "nothing": None,
    "empty object": {},
    "not json": b"{not json",
    "a list": [1, 2, 3],
    "a string": "hello",
    "1 MB text": {"text": BIG, "name": BIG, "note": BIG},
    "emoji": _fill(EMOJI),
    "script": _fill(SCRIPT),
    "sql": _fill(SQL),
    "negative": _fill(-5000),
    "nan": b'{"amount_rupees": NaN, "split_client_pct": NaN, "budget": NaN, "value": NaN, '
           b'"commission_earned": NaN, "commission_total": NaN, "bhk": NaN, "pace": NaN}',
    "infinity": b'{"amount_rupees": 1e309, "split_client_pct": 1e309, "budget": 1e309, '
                b'"value": 1e309, "commission_earned": 1e309, "bhk": [1e309], "text": "rent 1e309", '
                b'"commission_expected": 1e309, "temperature": 1e309, "pace": -1e309}',
    "huge int": _fill(10 ** 40),
    "wrong types": _fill({"nested": [1, {"x": None}]}),
    "booleans": _fill(True),
    "nulls": _fill(None),
}


def _routes() -> list[tuple[str, str]]:
    out = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods & {"POST", "PUT", "PATCH", "DELETE"}):
            if (method, route.path) not in SKIP:
                url = route.path
                for name in re.findall(r"{(\w+)(?::\w+)?}", route.path):
                    url = re.sub(r"{" + name + r"(?::\w+)?}", IDS[name], url)
                out.append((method, url))
    return out


def _send(web, method: str, url: str, body):
    if body is None:
        return web.request(method, url)
    if isinstance(body, bytes):
        return web.request(method, url, content=body, headers={"content-type": "application/json"})
    return web.request(method, url, content=json.dumps(body).encode(),
                       headers={"content-type": "application/json"})


@pytest.mark.parametrize("label", list(BODIES))
def test_24_hostile_bodies_never_500(world, label: str) -> None:
    web = TestClient(app, raise_server_exceptions=False)  # no session = demo B01 (Pro)
    body = BODIES[label]
    failures = []
    for method, url in _routes():
        res = _send(web, method, url, body)
        kind = res.headers.get("content-type", "")
        if res.status_code >= 500:
            failures.append((method, url, res.status_code, res.text[:120]))
        elif res.status_code >= 400 and not (
                (kind.startswith("application/json") and "error" in res.json()) or kind.startswith("text/html")):
            failures.append((method, url, res.status_code, f"unfriendly {kind}: {res.text[:80]}"))
        assert "Traceback" not in res.text and "sqlite3" not in res.text
    assert not failures, failures


def test_24b_huge_text_is_refused_quickly(world) -> None:
    web = world.web()
    sid = web.post("/api/talk/start", json={}).json()["session_id"]
    for text in (BIG, "2BHK Kondapur " * 500):  # 1 MB body, and a 7,000-character text
        for url, body in (("/api/text", {"text": text, "kind": "listing"}),
                          ("/api/command", {"text": text}),
                          ("/api/listings/L01/amend", {"text": text}),
                          ("/api/talk/turn", {"session_id": sid, "text": text})):
            res = web.post(url, json=body)
            assert res.status_code in (400, 413), (url, len(text), res.status_code)
            assert "too long" in res.json()["error"]
    assert len(web.get("/api/listings").json()) == 8  # nothing was saved


def test_24c_stored_script_never_runs_on_server_pages(world) -> None:
    web = world.web()
    saved = web.post("/api/clients", json={"name": SCRIPT, "deal": "rent"})
    assert saved.status_code in (201, 400)
    kiran = world.signup(name="<img src=x onerror=alert(1)> Homes")[0]
    ck = kiran.post("/api/billing/checkout", json={"plan": "pro", "period": "month"}).json()
    invoice = kiran.post(f"/api/billing/checkout/{ck['id']}/confirm", json={}).json()["invoice_url"]
    page = kiran.get(invoice).text
    assert "<img src=x" not in page and "&lt;img src=x" in page
    listing = web.post("/api/text", json={"text": f"2BHK Kondapur rent 20 thousand {SCRIPT}"}).json()
    assert web.get("/api/listings").headers["content-type"].startswith("application/json")
    assert listing["listing"]["id"]


def test_24d_bad_amounts_get_friendly_errors(world, signed_codeal) -> None:
    ravi, sri, iid = signed_codeal["ravi"], signed_codeal["sri"], signed_codeal["intro_id"]
    sri.post("/api/command", json={"text": "LB01 rented out", "closed_to": "partner_client"})
    sid = sri.get(f"/api/trust/codeals/{iid}").json()["settlement"]["id"]
    for amount in (-1, 0, "abc", "1e309", 10 ** 12, "", None, [5]):
        res = sri.post(f"/api/trust/settlements/{sid}/amount", json={"amount_rupees": amount})
        assert res.status_code == 400, (amount, res.text)
    said = ravi.post("/api/command", json={"text": "Priya deal closed commission 50 crore"})
    assert said.status_code in (200, 400), said.text
    deal = ravi.get("/api/deals").json()[0]["id"]
    for bad in ({"commission_earned": -1}, {"split_pct": 0}, {"stage": "won"},
                {"next_action_at": "someday"}, {"commission_expected": "1e400"}):
        assert ravi.patch(f"/api/deals/{deal}", json=bad).status_code == 400, bad
