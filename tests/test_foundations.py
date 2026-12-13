"""F02: new env names, encryption helper, per-broker columns."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import crypto, store
from app.main import app

NEW_KEYS = ("CHEETI_SECRET", "PUBLIC_BASE_URL", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID",
            "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET", "WISPR_API_KEY")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporary DB folder and no keys at all."""
    monkeypatch.setenv("CHEETI_DB", str(tmp_path / "cheeti.db"))
    for name in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", *NEW_KEYS):
        monkeypatch.delenv(name, raising=False)


def test_encrypt_round_trip() -> None:
    token = crypto.encrypt("9876543210")
    assert "9876543210" not in token
    assert crypto.decrypt(token) == "9876543210"


def test_secret_file_made_once_and_reused(tmp_path) -> None:
    token = crypto.encrypt("hello")
    path = tmp_path / "cheeti.secret"
    assert path.is_file()
    first = path.read_text()
    assert crypto.decrypt(token) == "hello"
    assert path.read_text() == first


def test_different_secret_cannot_decrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_SECRET", "secret-one")
    token = crypto.encrypt("9876543210")
    monkeypatch.setenv("CHEETI_SECRET", "secret-two")
    with pytest.raises(ValueError):
        crypto.decrypt(token)
    monkeypatch.setenv("CHEETI_SECRET", "secret-one")
    assert crypto.decrypt(token) == "9876543210"


def test_placeholder_secret_uses_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("CHEETI_SECRET", "your_long_random_secret_optional")
    crypto.encrypt("x")
    assert (tmp_path / "cheeti.secret").is_file()


@pytest.mark.parametrize("raw", ["9876543210", "98765 43210", "+91 98765-43210"])
def test_mask_phone(raw: str) -> None:
    assert crypto.mask_phone(raw) == "98XXXXXX10"


def test_lookup_hash_is_stable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHEETI_SECRET", "s")
    one = crypto.lookup_hash("9876543210")
    assert one == crypto.lookup_hash("+91 98765 43210")
    assert len(one) == 64 and "9876543210" not in one
    assert one != crypto.lookup_hash("9876543211")


def test_health_has_new_keys_in_demo_mode() -> None:
    data = TestClient(app).get("/api/health").json()
    assert data["demo_mode"] is True
    assert data["whatsapp"] == "off" and data["accounts"] is True
    assert data["languages"] == ["te-en", "hi-en", "en", "kn-en"] and data["version"] == "finale"  # F07 + F12


def test_whatsapp_needs_all_three(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "p")
    assert client.get("/api/health").json()["whatsapp"] == "off"
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "v")
    assert client.get("/api/health").json()["whatsapp"] == "on"


def test_old_database_gets_broker_id(tmp_path) -> None:
    """A Round 2 DB file (no broker_id) keeps its rows, which now belong to B01."""
    conn = sqlite3.connect(tmp_path / "cheeti.db")
    conn.executescript("""
        CREATE TABLE listings (id TEXT PRIMARY KEY, seq INTEGER NOT NULL, listed_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active', source_key TEXT, data TEXT NOT NULL,
            meta TEXT NOT NULL DEFAULT '{}');
        CREATE TABLE clients (id TEXT PRIMARY KEY, seq INTEGER NOT NULL, data TEXT NOT NULL);
        INSERT INTO listings VALUES ('L01', 0, '2026-11-01', 'active', NULL,
            '{"id": "L01", "locality": "Oldtown"}', '{}');
        INSERT INTO clients VALUES ('C01', 0, '{"id": "C01", "name": "Old (sample)"}');
    """)
    conn.commit()
    conn.close()

    assert [item["locality"] for item in store.list_listings()] == ["Oldtown"]
    assert [item["name"] for item in store.list_clients()] == ["Old (sample)"]
    with store.connect() as conn:
        for table in ("listings", "clients"):
            assert conn.execute(f"SELECT DISTINCT broker_id FROM {table}").fetchall() == [("B01",)]


def test_new_database_seeds_belong_to_b01() -> None:
    assert len(store.list_listings()) >= 8
    with store.connect() as conn:
        assert conn.execute("SELECT DISTINCT broker_id FROM listings").fetchall() == [("B01",)]
        conn.execute("SELECT broker_id FROM clients").fetchall()
        assert store.ensure_column(conn, "clients", "broker_id", "TEXT") is False
