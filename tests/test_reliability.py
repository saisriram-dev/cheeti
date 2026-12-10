"""F08B: real data. Persistence, concurrency, isolation by id, migrations, seeds, sessions,
rate limits, security headers (offline, temp DB)."""

import sqlite3
import threading
from datetime import date, datetime

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import auth, deals, migrations, pipeline, ratelimit, store
from app.main import app

NOW = datetime(2026, 12, 10, 9, 30)
OWNED = {"listing_id": "L01", "client_id": "C01", "deal_id": "D001"}   # B01's ids
ANY_BODY = {"text": "rent 30000", "field": "rent", "value": "30000", "pin": "2222",
            "stage": "lost", "name": "Someone", "phone": "9876543210", "confirm": "DELETE"}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB, no keys, fixed today + now."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "CHEETI_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "today", lambda: NOW.date())
    monkeypatch.setattr(deals, "now", lambda: NOW)


@pytest.fixture
def web() -> TestClient:
    return TestClient(app)


def demo(web: TestClient, broker_id: str) -> TestClient:
    assert web.post("/api/auth/demo", json={"broker_id": broker_id}).status_code == 200
    return web


def restart() -> None:
    """What a new process sees: nothing cached, the same DB file."""
    store._ready.clear()
    auth._brokers_ready.clear()


def listing(text_id: str, broker_id: str, rent: int) -> dict:
    return {"deal": "rent", "bhk": 2, "locality": "Kondapur", "rent": rent, "id": text_id}


# ---------------------------------------------------------------- persistence


def test_brand_new_db_gets_seeds_and_wal() -> None:
    assert len(store.list_listings("B01")) == 8 and len(store.list_clients("B01")) == 12
    assert len(deals.list_deals("B01")) == 3
    assert store.list_listings("B02") == []
    auth.ensure_demo_brokers()                       # demo brokers come with the first auth use
    assert len(store.list_listings("B02")) == 3
    conn = store.open_db()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == store.BUSY_MS
    conn.close()


def test_data_survives_reopen() -> None:
    saved = store.save_listing(listing(None, "B01", 31000), {"source": "test"})
    restart()
    raw = sqlite3.connect(store.db_path())          # a plain new connection to the same file
    row = raw.execute("SELECT broker_id FROM listings WHERE id = ?", (saved["id"],)).fetchone()
    raw.close()
    assert row == ("B01",)
    assert saved["id"] in [L["id"] for L in store.list_listings("B01")]
    assert len(store.list_listings("B01")) == 9      # seeds not loaded twice


def test_default_db_path_is_the_volume(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CHEETI_DB")
    assert store.db_path() == "/data/cheeti.db"


def test_failed_write_rolls_back() -> None:
    with pytest.raises(RuntimeError):
        with store.connect() as conn:
            conn.execute("DELETE FROM clients WHERE broker_id = 'B01'")
            raise RuntimeError("boom")
    assert len(store.list_clients("B01")) == 12


# ---------------------------------------------------------------- migrations + seeds


def test_migrations_run_twice_safely() -> None:
    store.init_db()
    conn = store.open_db()
    try:
        assert migrations.migrate(conn) == []
        assert migrations.migrate(conn) == []
        versions = [r[0] for r in conn.execute("SELECT version FROM schema_version ORDER BY version")]
    finally:
        conn.close()
    assert versions == [v for v, _, _ in migrations.MIGRATIONS]
    store.init_db(force=True)
    store.init_db(force=True)
    assert len(store.list_listings("B01")) == 8


def test_migrations_bring_an_empty_file_up_to_date(tmp_path) -> None:
    conn = store.open_db(str(tmp_path / "other.db"))
    try:
        assert migrations.migrate(conn) == [v for v, _, _ in migrations.MIGRATIONS]
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    finally:
        conn.close()
    assert {"listings", "clients", "brokers", "sessions", "deals", "areas", "rate_hits"} <= tables
    assert {"idx_listings_broker", "idx_clients_broker", "idx_deals_broker"} <= indexes


def test_seeds_never_overwrite_existing_rows() -> None:
    L01, meta = store.get_listing("L01", "B01")
    store.save_listing({**L01, "rent": 99999}, meta, "L01", broker_id="B01")
    for client in store.list_clients("B01"):
        store.delete_client(client["id"], "B01")
    with store.connect() as conn:
        conn.execute("DELETE FROM deals WHERE broker_id = 'B01'")
    restart()
    store.init_db(force=True)
    auth.ensure_demo_brokers()
    assert store.get_listing("L01", "B01")[0]["rent"] == 99999
    assert store.list_clients("B01") == []           # not re-seeded over real use
    assert deals.list_deals("B01") == []


def test_demo_reset_is_the_only_way_back_to_samples(web: TestClient) -> None:
    demo(web, "B01")
    store.delete_client("C01", "B01")
    restart()
    assert web.get("/api/clients/C01").status_code == 404
    assert web.post("/api/demo/reset").status_code == 200
    assert web.get("/api/clients/C01").status_code == 200
    assert len(web.get("/api/deals").json()) == 3


# ---------------------------------------------------------------- concurrency


def test_two_brokers_twenty_threads_each() -> None:
    store.init_db()
    auth.ensure_demo_brokers()
    errors: list[str] = []
    made: dict[str, list[tuple[str, str, str]]] = {"B01": [], "B02": []}
    lock = threading.Lock()
    start = threading.Barrier(40)

    def work(broker_id: str, n: int) -> None:
        try:
            start.wait()
            saved = store.save_listing(listing(None, broker_id, 20000 + n), {"source": "thread"},
                                       broker_id=broker_id)
            client = store.save_client({"name": f"Thread {broker_id} {n} (sample)", "deal": "rent"},
                                       broker_id)
            deal = deals.create({"listing_id": saved["id"], "client_id": client["id"]}, broker_id)
            with lock:
                made[broker_id].append((saved["id"], client["id"], deal["id"]))
        except Exception as exc:  # collected and reported below
            with lock:
                errors.append(repr(exc))

    threads = [threading.Thread(target=work, args=(b, n)) for b in ("B01", "B02") for n in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    rows = [r for b in made for r in made[b]]
    assert len(rows) == 40
    listing_ids, client_ids, deal_ids = (sorted({r[i] for r in rows}) for i in range(3))
    assert len(listing_ids) == 40 and len(client_ids) == 40 and len(deal_ids) == 40  # 80 + 40, unique
    for broker_id, other in (("B01", "B02"), ("B02", "B01")):
        mine = {r[0] for r in made[broker_id]}
        theirs = {r[0] for r in made[other]}
        seen = {L["id"] for L in store.list_listings(broker_id)}
        assert mine <= seen and not theirs & seen
        seen_clients = {c["id"] for c in store.list_clients(broker_id)}
        assert {r[1] for r in made[broker_id]} <= seen_clients
        assert not {r[1] for r in made[other]} & seen_clients
        seen_deals = {d["id"] for d in deals.list_deals(broker_id)}
        assert {r[2] for r in made[broker_id]} <= seen_deals
        assert not {r[2] for r in made[other]} & seen_deals
    assert len(store.list_listings("B01")) == 8 + 20 and len(store.list_listings("B02")) == 3 + 20


# ---------------------------------------------------------------- isolation by id


def id_routes() -> list[tuple[str, str, list[str]]]:
    """(method, path, params) for every API route with an id of broker data in its path."""
    out = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or "{" not in route.path:
            continue
        params = [p.split(":")[0] for p in route.path.split("{")[1:]]
        params = [p.split("}")[0] for p in params]
        if not all(p in OWNED for p in params):
            continue   # e.g. /api/samples/{sample_id}: shared samples, not broker data
        for method in route.methods - {"HEAD", "OPTIONS"}:
            out.append((method, route.path, params))
    return out


def test_every_id_route_hides_other_brokers_rows(web: TestClient) -> None:
    routes = id_routes()
    paths = {path for _, path, _ in routes}
    assert {"/api/listings/{listing_id}", "/api/clients/{client_id}", "/api/deals/{deal_id}",
            "/api/listings/{listing_id}/amend", "/api/listings/{listing_id}/fix",
            "/api/listings/{listing_id}/owner-phone", "/api/clients/{client_id}/phone"} <= paths
    demo(web, "B02")
    for method, path, params in routes:
        url = path
        for name in params:
            url = url.replace("{" + name + "}", OWNED[name])
        body = None if method in ("GET", "DELETE") else ANY_BODY
        res = web.request(method, url, json=body)
        assert res.status_code == 404, f"{method} {url} -> {res.status_code} {res.text[:120]}"
    # and B01's rows are untouched
    owner = TestClient(app)
    assert owner.get("/api/listings/L01").json()["listing"]["rent"] == 27000
    assert owner.get("/api/clients/C01").status_code == 200
    assert owner.get("/api/deals/D001").json()["stage"] == "visit"


# ---------------------------------------------------------------- sessions


def test_expired_session_is_no_session(web: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    demo(web, "B02")
    assert web.get("/api/me").json()["id"] == "B02"
    later = auth.now() + auth.SESSION_SECONDS + 60
    monkeypatch.setattr(auth, "now", lambda: later)
    me = web.get("/api/me").json()
    assert me["via_default"] is True and me["id"] == "B01"
    with store.connect(write=False) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions WHERE broker_id = 'B02'").fetchone()[0] == 0


def test_logged_out_session_is_no_session(web: TestClient) -> None:
    demo(web, "B02")
    token = web.cookies.get(auth.COOKIE)
    web.post("/api/auth/logout")
    other = TestClient(app, cookies={auth.COOKIE: token})   # the old cookie, kept by someone
    assert other.get("/api/me").json()["via_default"] is True


def test_log_out_all_devices(web: TestClient) -> None:
    phone, laptop = demo(web, "B02"), demo(TestClient(app), "B02")
    res = phone.post("/api/auth/logout-all")
    assert res.status_code == 200 and res.json()["sessions_ended"] == 2
    assert laptop.get("/api/me").json()["via_default"] is True
    assert phone.get("/api/me").json()["via_default"] is True
    assert TestClient(app).post("/api/auth/logout-all").status_code == 401


# ---------------------------------------------------------------- rate limits + headers


def test_login_rate_limit_by_ip(web: TestClient) -> None:
    codes = [web.post("/api/auth/login", json={"phone": f"98765{n:05d}", "pin": "1234"}).status_code
             for n in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_login_rate_limit_by_phone(web: TestClient) -> None:
    codes = [web.post("/api/auth/login", json={"phone": "9876500001", "pin": "1234"},
                      headers={"X-Forwarded-For": f"10.0.0.{n}"}).status_code for n in range(11)]
    assert 429 not in codes[:10] and codes[10] == 429


def test_pin_rate_limit_and_window(web: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    demo(web, "B02")
    clock = [1_000_000.0]
    monkeypatch.setattr(ratelimit, "now", lambda: clock[0])
    monkeypatch.setattr(auth, "MAX_TRIES", 99)   # test the rate limit, not the 5-try lockout
    codes = [web.post("/api/auth/verify-pin", json={"pin": "0000"}).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    assert web.post("/api/listings/LB01/owner-phone", json={"pin": "2222"}).status_code == 429
    clock[0] += ratelimit.WINDOW + 1                # a minute later it works again
    assert web.post("/api/auth/verify-pin", json={"pin": "2222"}).status_code == 200


def test_security_headers(web: TestClient) -> None:
    for path in ("/", "/app", "/api/health"):
        res = web.get(path)
        assert res.headers["X-Content-Type-Options"] == "nosniff"
        assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert "frame-ancestors 'none'" in res.headers["Content-Security-Policy"]


def test_no_stack_trace_to_users(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args, **_kwargs):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(store, "list_listings", broken)
    res = TestClient(app, raise_server_exceptions=False).get("/api/listings")
    assert res.status_code == 500
    assert "secret internal detail" not in res.text and "Traceback" not in res.text
    assert res.json() == {"error": "Something went wrong. Try a sample."}
