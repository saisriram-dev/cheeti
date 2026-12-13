"""F15 scenarios 27-28: the WhatsApp bot (after F11) and the database under stress."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app import auth, migrations, network, store

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- 27


def test_27_whatsapp_bot_waits_for_f11() -> None:
    if not (ROOT / "app" / "routes_whatsapp.py").exists():
        pytest.skip("WhatsApp bot (F11) is not built yet: duplicate message id -> one reply, "
                    "unknown sender, free broker -> Pro message, Sarvam down -> friendly reply "
                    "must be added here with F11")


# ---------------------------------------------------------------- 28


def _counts(path: str) -> dict:
    conn = sqlite3.connect(path)
    try:
        return {"versions": conn.execute("SELECT COUNT(*), COUNT(DISTINCT version) FROM schema_version").fetchone(),
                "brokers": conn.execute("SELECT COUNT(*) FROM brokers").fetchone()[0],
                "listings": conn.execute("SELECT COUNT(*), COUNT(DISTINCT id) FROM listings").fetchone(),
                "clients": conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0],
                "shares": conn.execute("SELECT COUNT(*) FROM network_shares").fetchone()[0],
                "deals": conn.execute("SELECT COUNT(*) FROM deals").fetchone()[0]}
    finally:
        conn.close()


def test_28a_the_db_file_deleted_under_a_running_app_comes_back(world) -> None:
    web = world.web("B02")
    assert len(web.get("/api/listings").json()) == 3
    path = store.db_path()
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(path + suffix):
            os.remove(path + suffix)
    fresh = world.web()  # the old session is gone with the file: no session = demo B01
    assert fresh.get("/api/health").status_code == 200
    assert len(fresh.get("/api/listings").json()) == 8
    assert fresh.get("/api/network/opportunities").status_code == 200
    assert world.web("B02").get("/api/listings").status_code == 200
    assert _counts(path)["brokers"] == 3   # B01, B02 + B03 (F12)


def test_28b_migrations_twice_change_nothing(world) -> None:
    world.web("B01").get("/api/listings")
    path = store.db_path()
    before = _counts(path)
    conn = store.open_db(path)
    try:
        assert migrations.migrate(conn) == []
        assert migrations.migrate(conn) == []
    finally:
        conn.close()
    store.init_db(force=True)
    assert _counts(path) == before
    assert before["versions"] == (migrations.LATEST, migrations.LATEST)


def test_28c_a_missing_folder_is_made(tmp_path, monkeypatch, world) -> None:
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "new" / "deeper" / "cheeti.db"))
    assert world.web().get("/api/listings").status_code == 200


STARTUP = """
import sys
from app import auth, network, store
from fastapi.testclient import TestClient
from app.main import app
web = TestClient(app)
assert web.get("/api/listings").status_code == 200
assert web.get("/api/network/opportunities").status_code == 200
assert web.post("/api/auth/demo", json={"broker_id": "B02"}).status_code == 200
print("ok")
"""


def test_28d_four_processes_starting_together_seed_once(tmp_path) -> None:
    path = str(tmp_path / "race.db")
    env = {**os.environ, "CHEETI_DB": path, "PYTHONPATH": str(ROOT)}
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET"):
        env.pop(name, None)
    procs = [subprocess.Popen([sys.executable, "-c", STARTUP], cwd=ROOT, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for _ in range(4)]
    outs = [p.communicate(timeout=120) for p in procs]
    for proc, (out, err) in zip(procs, outs):
        assert proc.returncode == 0 and "ok" in out, err[-800:]
    got = _counts(path)
    assert got["versions"] == (migrations.LATEST, migrations.LATEST)
    assert got["brokers"] == 3 and got["listings"][0] == got["listings"][1] == 16  # + B03 (F12)
    assert got["clients"] == 18 and got["shares"] == 6 and got["deals"] == 3  # + B03 (F12)
