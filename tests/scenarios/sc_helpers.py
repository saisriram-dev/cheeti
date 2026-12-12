"""F15 scenario helpers (fixtures re-exported by conftest.py): a temporary DB, no keys, a fixed clock, and brokers to act as.

`world.web("B01")` / `world.web("B02")` = one-tap demo logins (Ravi PIN 1111, Sri PIN 2222);
`world.signup()` = a brand-new broker "B9X" (14-day Pro trial) with PIN 4321.
`world.later(days=8)` moves every Cheeti clock (deals, SafeSplit, plans, parser today).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import deals, entitlements, payments, pipeline, store, talk
from app.main import app

NOW = datetime(2026, 12, 11, 10, 0)
PINS = {"B01": "1111", "B02": "2222"}
NEW_PIN = "4321"
KEYS = ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET", "RAZORPAY_KEY_ID",
        "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "WHATSAPP_TOKEN", "WISPR_API_KEY")

# Rows that point at something that is gone (same idea as tests/test_demo_tools.py).
ORPHANS = {
    "deals without their listing": "SELECT d.id FROM deals d LEFT JOIN listings l ON l.id = d.listing_id "
                                   "WHERE d.intro_id IS NULL AND l.id IS NULL",
    "deals without their client": "SELECT d.id FROM deals d LEFT JOIN clients c ON c.id = d.client_id "
                                  "AND c.broker_id = d.broker_id WHERE d.client_id IS NOT NULL "
                                  "AND d.intro_id IS NULL AND c.id IS NULL",
    "deals without their intro": "SELECT d.id FROM deals d LEFT JOIN intros i ON i.id = d.intro_id "
                                 "WHERE d.intro_id IS NOT NULL AND i.id IS NULL",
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
    "news for a gone broker": "SELECT n.id FROM notifications n LEFT JOIN brokers b ON b.id = n.broker_id "
                              "WHERE b.id IS NULL",
    "sessions without their broker": "SELECT s.broker_id FROM sessions s LEFT JOIN brokers b "
                                     "ON b.id = s.broker_id WHERE b.id IS NULL",
    "open intros on a gone listing": "SELECT i.id FROM intros i LEFT JOIN listings l ON l.id = i.listing_id "
                                     "AND l.broker_id = i.listing_broker_id WHERE l.id IS NULL "
                                     "AND i.status IN ('requested', 'countered')",
}


@dataclass
class World:
    """The scenario's clock, brokers and small DB helpers."""

    now: datetime = NOW
    phones: int = 0
    pins: dict = field(default_factory=lambda: dict(PINS))

    def later(self, **delta) -> None:
        self.now = self.now + timedelta(**delta)

    def web(self, broker_id: str | None = None) -> TestClient:
        """A browser: logged in as a demo broker, or no session (= demo B01) when None."""
        client = TestClient(app)
        if broker_id:
            res = client.post("/api/auth/demo", json={"broker_id": broker_id})
            assert res.status_code == 200, res.text
        return client

    def signup(self, name: str = "Kiran Estates") -> tuple[TestClient, str, str]:
        """A brand-new broker (B9X): (browser, broker id, phone)."""
        self.phones += 1
        phone = f"90000{self.phones:05d}"
        client = TestClient(app)
        res = client.post("/api/auth/signup", json={"name": name, "phone": phone, "pin": NEW_PIN,
                                                    "city": "Hyderabad", "language": "te-en"})
        assert res.status_code == 201, res.text
        broker_id = res.json()["id"]
        self.pins[broker_id] = NEW_PIN
        return client, broker_id, phone

    @staticmethod
    def rows(sql: str, *args) -> list[tuple]:
        conn = sqlite3.connect(store.db_path())
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    @staticmethod
    def execute(sql: str, *args) -> None:
        conn = sqlite3.connect(store.db_path())
        try:
            conn.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    def orphans(self) -> dict:
        found = {name: self.rows(sql) for name, sql in ORPHANS.items()}
        return {name: got for name, got in found.items() if got}


@pytest.fixture
def world(tmp_path, monkeypatch: pytest.MonkeyPatch) -> World:
    """Temporary DB, no keys, every clock fixed at 11 Dec 2026 10:00 (moved by world.later)."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)
    w = World()
    monkeypatch.setattr(deals, "now", lambda: w.now)
    monkeypatch.setattr(entitlements, "now", lambda: w.now)
    monkeypatch.setattr(pipeline, "today", lambda: w.now.date())
    payments._ROUTE.clear()
    talk.reset()
    return w


# ---------------------------------------------------------------- co-broking helpers


def card_for(web: TestClient, client_id: str, locality: str = "Kondapur") -> dict:
    """The blind card for one of my clients in one locality."""
    cards = web.get("/api/network/opportunities").json()
    found = [c for c in cards if c["my_client"]["id"] == client_id and c["locality"] == locality]
    assert found, json.dumps(cards)[:400]
    return found[0]


def request(web: TestClient, client_id: str, split: int = 50, locality: str = "Kondapur") -> str:
    res = web.post("/api/network/request", json={"opp_id": card_for(web, client_id, locality)["opp_id"],
                                                 "split_client_pct": split})
    assert res.status_code == 201, res.text
    return res.json()["intro_id"]


def accept(web: TestClient, intro_id: str) -> None:
    res = web.post(f"/api/network/requests/{intro_id}/accept", json={})
    assert res.status_code == 200, res.text


def agreement_id(web: TestClient, intro_id: str) -> str:
    return web.get(f"/api/trust/codeals/{intro_id}").json()["agreement"]["id"]


def sign(web: TestClient, intro_id: str, pin: str) -> dict:
    res = web.post(f"/api/trust/agreements/{agreement_id(web, intro_id)}/sign", json={"pin": pin})
    assert res.status_code == 200, res.text
    return res.json()


def codeal(web: TestClient, intro_id: str) -> dict:
    res = web.get(f"/api/trust/codeals/{intro_id}")
    assert res.status_code == 200, res.text
    return res.json()


def settlement(web: TestClient, intro_id: str) -> dict | None:
    return codeal(web, intro_id)["settlement"]


def network_deal(web: TestClient, intro_id: str) -> dict:
    return next(d for d in web.get("/api/deals").json()
                if d.get("network") and d["network"]["intro_id"] == intro_id)


def kiran_client(web: TestClient, name: str = "Kiran (sample)") -> str:
    """A client of the new broker that fits Sri's Kondapur 2BHK (LB01)."""
    res = web.post("/api/clients", json={"name": name, "deal": "rent", "bhk": [2],
                                         "localities": ["Kondapur"], "budget": 30000,
                                         "tenant": "family", "parking": "car"})
    assert res.status_code == 201, res.text
    return res.json()["id"]


@pytest.fixture
def signed_codeal(world: World) -> dict:
    """Ravi (B01) brings Priya (C01) for Sri's (B02) LB01 at 50/50; both signed."""
    ravi, sri = world.web("B01"), world.web("B02")
    intro_id = request(ravi, "C01", 50)
    accept(sri, intro_id)
    sign(ravi, intro_id, "1111")
    sign(sri, intro_id, "2222")
    return {"ravi": ravi, "sri": sri, "intro_id": intro_id}
