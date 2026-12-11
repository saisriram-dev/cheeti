"""Teams (F09B, Team plan): up to 5 brokers, a team dashboard and the team's inventory.

A team = trusted: members see every member's active listings in full, except owner
names and phones (still masked). Invites store only a hash of the phone number.
"""

from __future__ import annotations

import sqlite3

from app import auth, crypto, deals, entitlements, plans, store


class TeamError(Exception):
    """Bad team request; the message is safe to show, `status` is the HTTP status."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _max() -> int:
    return plans.PLANS["team"]["max_members"]


def _next_id(conn: sqlite3.Connection, table: str, prefix: str) -> str:
    numbers = [int(row[0][len(prefix):]) for row in conn.execute(f"SELECT id FROM {table}")
               if row[0][len(prefix):].isdigit()]
    return f"{prefix}{max([0, *numbers]) + 1:03d}"


def _team_of(conn: sqlite3.Connection, broker_id: str) -> tuple[str, str, str] | None:
    """(team_id, name, owner_broker_id) of the broker's team, or None."""
    row = conn.execute("SELECT t.id, t.name, t.owner_broker_id FROM brokers b JOIN teams t "
                       "ON t.id = b.team_id WHERE b.id = ?", (broker_id,)).fetchone()
    return tuple(row) if row else None


def _members(conn: sqlite3.Connection, team_id: str) -> list[str]:
    return [row[0] for row in conn.execute("SELECT id FROM brokers WHERE team_id = ? ORDER BY id",
                                           (team_id,))]


def _pending(conn: sqlite3.Connection, team_id: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM team_invites WHERE team_id = ? AND status = "
                        "'pending'", (team_id,)).fetchone()[0]


def _owned(conn: sqlite3.Connection, broker_id: str) -> tuple[str, str, str]:
    team = _team_of(conn, broker_id)
    if team is None or team[2] != broker_id:
        raise TeamError("Only the team owner can do this", 403)
    return team


def create(broker: dict, name: str) -> dict:
    """POST /api/team: the Team plan's owner names the team (402 on any other plan)."""
    plan = entitlements.plan_for(broker)
    if plan["plan"] != "team" or plan["member_of"]:
        raise entitlements.PlanLimit("team", 0, 0, "team")
    name = " ".join((name or "").split())[:60]
    if not name:
        raise TeamError("Please give the team a name")
    with store.connect() as conn:
        if _team_of(conn, broker["id"]):
            raise TeamError("You are already in a team", 409)
        team_id = _next_id(conn, "teams", "T")
        conn.execute("INSERT INTO teams (id, name, owner_broker_id, created_at) VALUES (?, ?, ?, ?)",
                     (team_id, name, broker["id"], entitlements.stamp(entitlements.now())))
        conn.execute("UPDATE brokers SET team_id = ? WHERE id = ?", (team_id, broker["id"]))
    return view(broker["id"])


def invite(broker_id: str, phone: str) -> dict:
    """POST /api/team/invite: owner invites a phone (only its hash is kept). Max 5 brokers."""
    try:
        digits = auth.normalise_phone(phone)
    except auth.AuthError as exc:
        raise TeamError(exc.message) from None
    phone_hash = crypto.lookup_hash(digits)
    with store.connect() as conn:
        team_id = _owned(conn, broker_id)[0]
        member = conn.execute("SELECT team_id FROM brokers WHERE phone_hash = ?",
                              (phone_hash,)).fetchone()
        if member and member[0] == team_id:
            raise TeamError("That broker is already in your team", 409)
        same = conn.execute("SELECT id FROM team_invites WHERE team_id = ? AND phone_hash = ? AND "
                            "status = 'pending'", (team_id, phone_hash)).fetchone()
        if same:
            invite_id = same[0]
        else:
            if len(_members(conn, team_id)) + _pending(conn, team_id) >= _max():
                raise TeamError(f"A team has up to {_max()} brokers", 409)
            invite_id = _next_id(conn, "team_invites", "TI")
            conn.execute("INSERT INTO team_invites (id, team_id, phone_hash, status, created_at) "
                         "VALUES (?, ?, ?, 'pending', ?)",
                         (invite_id, team_id, phone_hash, entitlements.stamp(entitlements.now())))
    return {"invite_id": invite_id, "status": "pending", "phone_masked": crypto.mask_phone(digits),
            "join_url": f"/app#/team?join={invite_id}"}


def join(broker: dict, invite_id: str) -> dict:
    """POST /api/team/join/{id}: the invited broker, logged in with that phone, joins."""
    if broker.get("via_default"):
        raise TeamError("Log in with the invited phone number first", 401)
    invite_id = (invite_id or "").strip().upper()
    with store.connect() as conn:
        row = conn.execute("SELECT team_id, phone_hash, status FROM team_invites WHERE id = ?",
                           (invite_id,)).fetchone()
        mine = conn.execute("SELECT phone_hash, team_id FROM brokers WHERE id = ?",
                            (broker["id"],)).fetchone()
        if row is None or mine is None or mine[0] != row[1]:
            raise TeamError("This invite is not for your number", 403)
        if row[2] != "pending":
            raise TeamError(f"This invite was already {row[2]}", 409)
        if mine[1] and mine[1] != row[0]:
            raise TeamError("Leave your current team first", 409)
        if len(_members(conn, row[0])) >= _max():
            raise TeamError(f"A team has up to {_max()} brokers", 409)
        conn.execute("UPDATE brokers SET team_id = ? WHERE id = ?", (row[0], broker["id"]))
        conn.execute("UPDATE team_invites SET status = 'joined' WHERE id = ?", (invite_id,))
    return view(broker["id"])


def remove(owner_id: str, member_id: str) -> dict:
    """DELETE /api/team/members/{id}: the owner removes a member (never themself)."""
    with store.connect() as conn:
        team_id = _owned(conn, owner_id)[0]
        if member_id == owner_id:
            raise TeamError("The owner can't be removed")
        done = conn.execute("UPDATE brokers SET team_id = NULL WHERE id = ? AND team_id = ?",
                            (member_id, team_id)).rowcount
    if not done:
        raise TeamError("Member not found", 404)
    return view(owner_id)


def _member_stats(broker_id: str) -> dict:
    money = deals.money_summary(broker_id)
    with store.connect(write=False) as conn:
        active = conn.execute("SELECT COUNT(*) FROM listings WHERE broker_id = ? AND status = "
                              "'active'", (broker_id,)).fetchone()[0]
    return {"listings": active, "deals": money["open"], "earned": money["earned_this_month"],
            "pipeline_expected": money["pipeline_expected"], "by_stage": money["by_stage"]}


def view(broker_id: str) -> dict:
    """GET /api/team: the team, its members (+ their numbers) and the team dashboard."""
    with store.connect(write=False) as conn:
        team = _team_of(conn, broker_id)
        if team is None:
            return {"team": None}
        ids = _members(conn, team[0])
        cur = conn.cursor()
        cur.row_factory = sqlite3.Row
        rows = {r["id"]: auth.public(r) for r in cur.execute(
            f"SELECT * FROM brokers WHERE id IN ({','.join('?' * len(ids))})", ids)}
        pending = _pending(conn, team[0])
    members, dash = [], {"pipeline_expected": 0, "earned_this_month": 0,
                         "deals_by_stage": {stage: 0 for stage in deals.STAGES}}
    for member_id in ids:
        stats = _member_stats(member_id)
        dash["pipeline_expected"] += stats["pipeline_expected"]
        dash["earned_this_month"] += stats["earned"]
        for stage, n in stats["by_stage"].items():
            dash["deals_by_stage"][stage] = dash["deals_by_stage"].get(stage, 0) + n
        public = rows.get(member_id, {})
        members.append({"id": member_id, "name": public.get("name"), "city": public.get("city"),
                        "phone_masked": public.get("phone_masked"),
                        "role": "owner" if member_id == team[2] else "member",
                        "listings": stats["listings"], "deals": stats["deals"],
                        "earned": stats["earned"]})
    return {"team": {"id": team[0], "name": team[1], "owner_broker_id": team[2],
                     "is_owner": team[2] == broker_id, "max_members": _max(),
                     "pending_invites": pending},
            "members": members, "dashboard": dash}


def _mask_name(name: str | None) -> str | None:
    """'Anand Kumar' -> 'A•••' (team listings never show an owner's name)."""
    name = (name or "").strip()
    return f"{name[0]}•••" if name else None


def listings(broker_id: str) -> list[dict]:
    """GET /api/team/listings: every member's ACTIVE listings in full (owners masked)."""
    with store.connect(write=False) as conn:
        team = _team_of(conn, broker_id)
        if team is None:
            raise TeamError("Only team members can see team listings", 403)
        names = dict(conn.execute("SELECT id, name FROM brokers WHERE team_id = ?", (team[0],)))
    out = []
    for member_id, member_name in names.items():
        for listing in store.list_listings(member_id):
            if listing.get("status") != "active":
                continue
            out.append({**listing, "owner_name": _mask_name(listing.get("owner_name")),
                        "broker_id": member_id, "broker_name": member_name})
    out.sort(key=lambda L: L.get("listed_on") or "", reverse=True)
    return out
