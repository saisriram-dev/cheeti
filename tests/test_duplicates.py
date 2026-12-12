"""F14: the same thing is never created twice: ids under concurrency, Idempotency-Key replays,
one business object where only one is allowed, Razorpay confirm + webhook, possible
duplicate listings / clients and the Merge that the broker chooses."""

import sqlite3
import threading
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import deals, dupes, entitlements, idempotency, payments, pipeline, store
from app.main import app
from app.util import ids
from app.util.errors import CheetiError
from test_payments import FakeRazorpay, captured, hook, signature  # noqa: F401 (helpers only)

NOW = datetime(2026, 12, 11, 10, 0)
LISTING = {"deal": "rent", "property_type": "apartment", "bhk": 2, "locality": "Kondapur",
           "rent": 25000, "floor": 3}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET",
                 "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: NOW.date())
    monkeypatch.setattr(deals, "now", lambda: NOW)
    monkeypatch.setattr(entitlements, "now", lambda: NOW)
    payments._ROUTE.clear()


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


def together(n: int, fn) -> list:
    """Run fn(i) in n threads released at the same moment; returns results (or exceptions)."""
    gate = threading.Barrier(n)
    out: list = [None] * n

    def run(i: int) -> None:
        gate.wait()
        try:
            out[i] = fn(i)
        except Exception as exc:  # noqa: BLE001 (the test looks at it)
            out[i] = exc

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


# ------------------------------------------------------------------ ids under concurrency


def test_listings_created_together_get_distinct_ids() -> None:
    store.init_db()
    made = together(8, lambda i: store.save_listing({**LISTING, "rent": 20000 + i}, {}))
    got = [m["id"] for m in made]
    assert all(isinstance(m, dict) for m in made) and len(set(got)) == 8
    assert sorted(got) == [f"L{n:03d}" for n in range(9, 17)]


def test_clients_and_deals_created_together() -> None:
    store.init_db()
    made = together(6, lambda i: store.save_client({"name": f"Test{i} (sample)", "deal": "rent"}))
    assert len({c["id"] for c in made}) == 6
    pair = together(6, lambda i: deals.create_once({"listing_id": "L02", "client_id": "C03"}, "B01"))
    assert {d[0]["id"] for d in pair} == {pair[0][0]["id"]}          # one deal for the pair
    assert sorted(created for _, created in pair) == [False] * 5 + [True]
    assert rows("SELECT COUNT(*) FROM deals WHERE listing_id = 'L02' AND client_id = 'C03'") == [(1,)]


def test_same_sample_twice_at_once_is_one_listing() -> None:
    store.init_db()
    made = together(4, lambda i: store.save_listing(dict(LISTING), {}, source_key="sample:s9"))
    assert len({m["id"] for m in made}) == 1
    assert rows("SELECT COUNT(*) FROM listings WHERE source_key = 'sample:s9'") == [(1,)]


def test_insert_new_retries_once_with_a_fresh_id() -> None:
    store.init_db()
    with store.connect() as conn:
        tries = iter(["L01", "L777"])                      # L01 is a seed: a clash
        new_id = ids.insert_new(conn, lambda: next(tries), lambda i: conn.execute(
            "INSERT INTO listings (id, seq, listed_on, status, data, meta, broker_id) "
            "VALUES (?, 999, '2026-12-11', 'active', '{}', '{}', 'B01')", (i,)))
    assert new_id == "L777"
    with store.connect(write=False) as conn:
        assert ids.next_id(conn, "listings", "L", floor=8) == "L778"
        assert ids.next_id(conn, "brokers", "B", width=0, floor=100) == "B101"


def test_unique_rules_exist() -> None:
    store.init_db()
    names = {r[0] for r in rows("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"idx_invoices_one_per_checkout", "idx_listings_one_per_source", "idx_intros_one_open",
            "idx_deals_one_per_pair", "idx_settlements_one_open"} <= names
    conn = sqlite3.connect(store.db_path())
    try:
        with pytest.raises(sqlite3.IntegrityError):    # D001 (seed) already is B01 x L01 x C01
            conn.execute("INSERT INTO deals (id, broker_id, listing_id, client_id, created_at, "
                         "updated_at) VALUES ('D900', 'B01', 'L01', 'C01', 'x', 'x')")
    finally:
        conn.close()


def test_errors_share_one_base() -> None:
    from app import auth, billing, network, teams, trust

    for cls in (auth.AuthError, billing.BillingError, teams.TeamError, network.NetworkError,
                deals.DealError, trust.TrustError, payments.PaymentError, dupes.MergeError):
        assert issubclass(cls, CheetiError)
    assert issubclass(network.NetworkError, ValueError) and trust.TrustError("x", 409).status == 409


# ------------------------------------------------------------------ Idempotency-Key


def test_same_key_twice_same_answer_one_row() -> None:
    web = TestClient(app)
    head = {"Idempotency-Key": "tap-1"}
    first = web.post("/api/text", json={"text": "2bhk Madhapur rent 31k 4th floor"}, headers=head)
    again = web.post("/api/text", json={"text": "2bhk Madhapur rent 31k 4th floor"}, headers=head)
    assert first.status_code == again.status_code == 200
    assert again.json() == first.json() and again.headers["Idempotent-Replay"] == "true"
    assert len(store.list_listings("B01")) == 9                       # 8 seeds + 1
    other = web.post("/api/text", json={"text": "1bhk Miyapur rent 12k"}, headers={"Idempotency-Key": "tap-2"})
    assert other.json()["id"] != first.json()["id"]


def test_same_key_at_the_same_moment_runs_once() -> None:
    TestClient(app).get("/api/health")
    made = together(3, lambda i: TestClient(app).post(
        "/api/clients", json={"name": "Zara", "deal": "rent", "bhk": [2], "localities": ["Kondapur"],
                              "budget": 30000}, headers={"Idempotency-Key": "same-tap"}))
    assert {r.json()["id"] for r in made} == {made[0].json()["id"]}
    assert rows("SELECT COUNT(*) FROM clients WHERE data LIKE '%Zara%'") == [(1,)]


def test_key_is_per_broker_and_route_and_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    ravi, sri = broker("B01"), broker("B02")
    head = {"Idempotency-Key": "k"}
    a = ravi.post("/api/text", json={"text": "2bhk Kondapur rent 26k"}, headers=head).json()["id"]
    b = sri.post("/api/text", json={"text": "2bhk Kondapur rent 26k"}, headers=head).json()["id"]
    assert a in {r[0] for r in rows("SELECT id FROM listings WHERE broker_id = 'B01'")}
    assert b in {r[0] for r in rows("SELECT id FROM listings WHERE broker_id = 'B02'")}
    later = idempotency.now() + idempotency.TTL_SECONDS + 5
    monkeypatch.setattr(idempotency, "now", lambda: later)
    c = ravi.post("/api/text", json={"text": "2bhk Kondapur rent 26k"}, headers=head).json()["id"]
    assert c != a                                                       # 24 h later: a new action


def test_errors_replay_but_server_errors_do_not() -> None:
    web = TestClient(app)
    head = {"Idempotency-Key": "bad"}
    assert web.post("/api/deals", json={"listing_id": "L99"}, headers=head).status_code == 404
    assert web.post("/api/deals", json={"listing_id": "L99"}, headers=head).headers["Idempotent-Replay"] == "true"
    idempotency.finish("x", "B01", "/r", 500, b"{}", "application/json")
    assert rows("SELECT COUNT(*) FROM idempotency WHERE key = 'x'") == [(0,)]


# ------------------------------------------------------------------ network + SafeSplit


def request_intro(ravi: TestClient) -> str:
    cards = ravi.get("/api/network/opportunities").json()
    card = next(c for c in cards if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")
    res = ravi.post("/api/network/request", json={"opp_id": card["opp_id"], "split_client_pct": 50})
    assert res.status_code == 201, res.text
    again = ravi.post("/api/network/request", json={"opp_id": card["opp_id"], "split_client_pct": 50})
    assert again.status_code == 409                                    # one open intro per pair
    return res.json()["intro_id"]


def test_double_tapped_accept_makes_two_deals_not_four() -> None:
    ravi = broker("B01")
    intro = request_intro(ravi)
    sris = [broker("B02"), broker("B02")]
    out = together(2, lambda i: sris[i].post(f"/api/network/requests/{intro}/accept", json={},
                                             headers={"Idempotency-Key": "accept-tap"}))
    assert [r.status_code for r in out] == [200, 200] and out[0].json() == out[1].json()
    assert rows("SELECT COUNT(*) FROM deals WHERE intro_id = ?", intro) == [(2,)]
    assert rows("SELECT COUNT(*) FROM agreements WHERE intro_id = ?", intro) == [(1,)]
    late = sris[0].post(f"/api/network/requests/{intro}/accept", json={})  # a new tap, no key
    assert late.status_code == 409
    assert rows("SELECT COUNT(*) FROM deals WHERE intro_id = ?", intro) == [(2,)]


def signed_codeal() -> tuple[TestClient, TestClient, str]:
    ravi, sri = broker("B01"), broker("B02")
    intro = request_intro(ravi)
    assert sri.post(f"/api/network/requests/{intro}/accept", json={}).status_code == 200
    aid = ravi.get(f"/api/trust/codeals/{intro}").json()["agreement"]["id"]
    assert ravi.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "1111"}).status_code == 200
    assert sri.post(f"/api/trust/agreements/{aid}/sign", json={"pin": "2222"}).status_code == 200
    return ravi, sri, intro


def test_settlement_closed_twice_at_once_is_one_settlement() -> None:
    _, _, intro = signed_codeal()
    sris = [broker("B02"), broker("B02")]
    out = together(2, lambda i: sris[i].post("/api/command", json={"text": "Kondapur 2BHK rented priya ki"}))
    assert all(r.status_code == 200 for r in out)
    assert rows("SELECT COUNT(*) FROM settlements WHERE intro_id = ?", intro) == [(1,)]


def test_razorpay_confirm_and_webhook_activate_once(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    fake = FakeRazorpay()
    monkeypatch.setattr(payments, "_TRANSPORT", httpx.MockTransport(fake))
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_FAKEKEY123")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "fake_key_secret")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "fake_hook_secret")
    web = broker("B02")
    c = web.post("/api/billing/checkout", json={"plan": "pro", "period": "month"}).json()
    order = c["razorpay"]["order_id"]
    body = {"razorpay_order_id": order, "razorpay_payment_id": "pay_D1",
            "razorpay_signature": signature(order, "pay_D1")}
    out = together(3, lambda i: (web.post("/api/payments/razorpay/confirm", json=body) if i < 2
                                 else hook(web, captured(order, "pay_D1", c["total_paise"]), "evt_D1")))
    assert all(r.status_code == 200 for r in out)
    assert rows("SELECT COUNT(*) FROM invoices WHERE checkout_id = ?", c["id"]) == [(1,)]
    assert rows("SELECT status FROM checkouts WHERE id = ?", c["id"]) == [("paid",)]
    assert hook(web, captured(order, "pay_D1", c["total_paise"]), "evt_D2").json()["done"]["already"] is True
    assert rows("SELECT COUNT(*) FROM invoices") == [(1,)]


# ------------------------------------------------------------------ possible duplicates + merge


def test_possible_duplicate_listing_and_merge_moves_deals() -> None:
    web = TestClient(app)
    first = web.post("/api/text", json={"text": "2bhk Kondapur rent 26000 3rd floor semi furnished"}).json()
    assert "possible_duplicate" not in first or first["possible_duplicate"]["listing_id"] != first["id"]
    second = web.post("/api/text", json={"text": "2 bhk flat in Kondapur rent 26500 3rd floor owner Ramesh"}).json()
    double = second["possible_duplicate"]
    assert double["listing_id"] in {first["id"], *[x["id"] for x in store.list_listings("B01")]}
    old = double["listing_id"]
    assert web.post("/api/deals/from-match", json={"listing_id": second["id"], "client_id": "C08"}).status_code == 201
    assert len(store.list_listings("B01")) == 10                       # nothing merged by itself
    merged = web.post(f"/api/listings/{second['id']}/merge", json={"into": old})
    assert merged.status_code == 200, merged.text
    assert merged.json()["deals_moved"] == 1 and merged.json()["listing_id"] == old
    assert web.get(f"/api/listings/{second['id']}").status_code == 404
    assert rows("SELECT listing_id FROM deals WHERE client_id = 'C08'") == [(old,)]
    assert store.get_listing(old, "B01")[0]["owner_name"]                # empty field filled


def test_not_a_duplicate_when_price_or_floor_differs() -> None:
    old = {"id": "L01", **LISTING, "status": "active"}
    assert dupes.is_listing_double({**LISTING, "id": "L50", "rent": 26200}, old)
    assert not dupes.is_listing_double({**LISTING, "id": "L50", "rent": 27000}, old)   # > 5%
    assert not dupes.is_listing_double({**LISTING, "id": "L50", "floor": 4}, old)
    assert dupes.is_listing_double({**LISTING, "id": "L50", "floor": None}, old)
    assert not dupes.is_listing_double({**LISTING, "id": "L50"}, {**old, "status": "rented"})
    assert not dupes.is_listing_double({**LISTING, "id": "L50", "bhk": 3}, old)


def test_possible_duplicate_client_and_merge() -> None:
    web = TestClient(app)
    res = web.post("/api/clients", json={"name": "Priya Reddy", "deal": "rent", "bhk": [2],
                                         "localities": ["Kondapur"], "budget": 28000, "furnishing": "semi"})
    assert res.status_code == 201
    assert res.json()["possible_duplicate"]["client_id"] == "C01"
    far = web.post("/api/clients", json={"name": "Priya", "deal": "rent", "bhk": [2],
                                         "localities": ["Kondapur"], "budget": 40000}).json()
    assert "possible_duplicate" not in far                              # budget > 10% away
    new_id = res.json()["id"]
    assert web.post("/api/deals/from-match", json={"listing_id": "L02", "client_id": new_id}).status_code == 201
    out = web.post(f"/api/clients/{new_id}/merge", json={"into": "C01"})
    assert out.status_code == 200 and out.json()["deals_moved"] == 1
    assert store.get_client(new_id) is None and store.get_client("C01")["furnishing"] == "semi"
    assert web.post(f"/api/clients/{new_id}/merge", json={"into": "C01"}).status_code == 404
    assert broker("B02").post("/api/clients/C01/merge", json={"into": "C02"}).status_code == 404


def test_merge_keeps_one_deal_when_both_had_the_same_client() -> None:
    web = TestClient(app)
    new = web.post("/api/text", json={"text": "2bhk Kondapur rent 25500 owner Suresh"}).json()["id"]
    old = "L01"   # seed: 2 BHK Kondapur; D001 = L01 x C01 already
    assert web.post("/api/deals/from-match", json={"listing_id": new, "client_id": "C01"}).status_code == 201
    assert dupes.merge_listing("B01", new, old)["deals_moved"] == 0
    assert rows("SELECT COUNT(*) FROM deals WHERE listing_id = ? AND client_id = 'C01'", old) == [(1,)]
