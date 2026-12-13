"""Demo tools (F10): Judge mode and "Stage the SafeSplit scene". Demo brokers only.

Judge mode = both demo brokers back to their samples, then a session as Ravi (B01).
The SafeSplit scene = Ravi's Priya (sample) <-> Sri Homes' Kondapur 2BHK, made through the
REAL network + SafeSplit code: request at 50/50 -> Sri accepts -> both sign with their demo
PIN -> a signed agreement with a 90-day Deal Lock. A demo reset removes it again.
"""

from __future__ import annotations

from app import auth, network, store, trust
from app.util.errors import CheetiError

RAVI, SRI = "B01", "B02"
DEMO_IDS = (RAVI, SRI)
SCENE_CLIENT, SCENE_LISTING, SCENE_SPLIT = "C01", "LB01", 50


class DemoError(CheetiError):
    """A demo tool refused: message + HTTP status."""


def require_demo(broker: dict) -> None:
    """Only a demo broker (or the no-session default, which is Ravi) may use demo tools."""
    if not broker.get("is_demo"):
        raise DemoError("Demo tools are for demo brokers only", 403)


def judge() -> tuple[dict, str]:
    """Reset both demo brokers, then log in as Ravi -> (broker, session token)."""
    for broker_id in DEMO_IDS:
        auth.reset_demo(broker_id)
    everyone = [b["id"] for b in auth.demo_brokers()]
    with store.connect() as conn:  # F18: every demo broker (B03 too) shows a Trust history
        for broker_id in everyone:
            trust.trust_score.seed_demo_history(conn, broker_id, trust.now())
    return auth.demo_login(RAVI)


def _pins() -> dict[str, str]:
    return {b["id"]: b["demo_pin"] for b in auth.demo_brokers()}


def _clear_scene(conn) -> None:
    """Any earlier intro for Priya <-> LB01 goes (agreement, settlements, deals, news)."""
    old = [row[0] for row in conn.execute(
        "SELECT id FROM intros WHERE client_broker_id = ? AND client_id = ? AND "
        "listing_broker_id = ? AND listing_id = ?", (RAVI, SCENE_CLIENT, SRI, SCENE_LISTING))]
    trust.forget_intros(conn, old)
    for intro_id in old:
        conn.execute("DELETE FROM deals WHERE intro_id = ?", (intro_id,))
        conn.execute("DELETE FROM intros WHERE id = ?", (intro_id,))


def _scene_ready(conn) -> tuple[bool, bool]:
    """(Priya is in Ravi's book, LB01 is Sri's active listing)."""
    client = network._client(conn, SCENE_CLIENT, RAVI)
    listing = network._listing(conn, SCENE_LISTING, SRI)
    return client is not None, bool(listing and listing.get("status") == "active")


def _prepare() -> None:
    """Clear the old scene; reset whichever demo broker lost Priya or the Kondapur flat."""
    with store.connect() as conn:
        _clear_scene(conn)
        has_client, has_listing = _scene_ready(conn)
        conn.execute("UPDATE brokers SET failed_pins = 0, locked_until = 0 WHERE id IN (?, ?)",
                     DEMO_IDS)
    if not has_client:
        auth.reset_demo(RAVI)
    if not has_listing:
        auth.reset_demo(SRI)
    network.set_shared(SRI, SCENE_LISTING, True)


def _opp_id() -> str:
    with network.connect(write=False) as conn:
        found = next((c for c in network._candidates(conn, RAVI)
                      if c["client"]["id"] == SCENE_CLIENT and c["listing"]["id"] == SCENE_LISTING),
                     None)
    if found is None:
        raise DemoError("Priya and the Kondapur flat don't match right now. Reset demo data first.", 409)
    return found["opp_id"]


def stage_safesplit() -> dict:
    """One tap: an accepted, signed co-deal Ravi <-> Sri for Priya + LB01 (50/50, 90-day lock)."""
    _prepare()
    try:
        intro = network.request_intro(RAVI, _opp_id(), SCENE_SPLIT)
        network.decide(SRI, intro["intro_id"], True)
    except network.NetworkError as exc:
        raise DemoError(exc.message, exc.status) from None
    intro_id = intro["intro_id"]
    agreement = trust.get_agreement(RAVI, _agreement_id(intro_id))
    pins = _pins()
    for broker_id in DEMO_IDS:
        try:
            agreement = trust.sign(broker_id, agreement["id"], pins[broker_id])
        except trust.TrustError as exc:
            raise DemoError(exc.message, exc.status) from None
    return {"intro_id": intro_id, "agreement_id": agreement["id"], "status": agreement["status"],
            "lock_until": agreement["lock_until"], "split_client_pct": SCENE_SPLIT,
            "link": f"#/network/deal/{intro_id}",
            "next": "Sri Homes says \"Kondapur 2BHK rented, Priya ki\" -> Settlement due -> pay -> release"}


def _agreement_id(intro_id: str) -> str:
    with store.connect(write=False) as conn:
        row = conn.execute("SELECT id FROM agreements WHERE intro_id = ?", (intro_id,)).fetchone()
    if row is None:
        raise DemoError("The agreement was not created", 500)
    return row[0]
