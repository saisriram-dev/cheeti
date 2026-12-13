"""Areas a broker taught Cheeti (F07): "New area? Add 'Shanti Nagar'".

Each broker has their own list (table `areas`, made by app/migrations.py); the parser matches it like the built-in
list of the broker's city from then on (F12: Hyderabad or Bengaluru). Another broker never sees or uses it.
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import date
from typing import Iterator

from app import store
from app.parse import alias_key, city_key, localities, use_city

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,39}$")
MAX_NEAR = 6


class AreaError(ValueError):
    """A bad name or near list; the message is safe to show."""


def _rows(broker_id: str) -> list[tuple[str, str]]:
    with store.connect(write=False) as conn:
        return conn.execute("SELECT name, near FROM areas WHERE broker_id = ? ORDER BY added_on, name",
                            (broker_id,)).fetchall()


def city_of(broker_id: str) -> str:
    """'Hyderabad' or 'Bengaluru': the city whose built-in areas this broker uses."""
    from app import auth  # late import: auth -> entitlements -> store; keeps this module light

    broker = auth.get_broker(broker_id)
    return city_key(broker["city"] if broker else None)


@contextmanager
def city_scope(broker_id: str) -> Iterator[str]:
    """Parse and match with this broker's city's areas inside the block."""
    with use_city(city_of(broker_id)) as city:
        yield city


def learned(broker_id: str) -> list[dict]:
    """This broker's areas, shaped like localities.json entries (zone 'learned')."""
    return [{"name": name, "aliases": [name.lower()], "near": json.loads(near), "zone": "learned"}
            for name, near in _rows(broker_id)]


def names(broker_id: str) -> list[str]:
    """Every area this broker can pick: the built-in list, then their own."""
    return ([loc["name"] for loc in localities(city_of(broker_id))]
            + [a["name"] for a in learned(broker_id)])


def resolve(text: str, broker_id: str) -> str | None:
    """'kphb' / 'shanti nagar' -> the canonical name this broker knows, else None."""
    key = alias_key(text)
    for loc in [*localities(city_of(broker_id)), *learned(broker_id)]:
        if key in {alias_key(loc["name"]), *(alias_key(a) for a in loc.get("aliases", []))}:
            return loc["name"]
    return None


def clean_name(raw: str) -> str:
    """'  shanti   nagar ' -> 'Shanti Nagar'; AreaError if it can't be an area name."""
    name = " ".join(str(raw or "").split())
    if not NAME_RE.match(name):
        raise AreaError("Area name: 2-40 letters (spaces, dots and dashes are fine)")
    return " ".join(w[0].upper() + w[1:] for w in name.split())


def add(broker_id: str, name: str, near: list | None = None) -> dict:
    """Save a new area for this broker -> {area, existing}. Known names are not added twice."""
    clean = clean_name(name)
    known = resolve(clean, broker_id)
    if known:
        return {"area": {"name": known}, "existing": True}
    if near is not None and not isinstance(near, list):
        raise AreaError("near must be a list of area names")
    near_names: list[str] = []
    for item in (near or [])[:MAX_NEAR]:
        hit = resolve(str(item), broker_id)
        if not hit:
            raise AreaError(f"Unknown area in near: {str(item)[:40]}")
        if hit not in near_names:
            near_names.append(hit)
    with store.connect() as conn:
        conn.execute("INSERT OR IGNORE INTO areas (broker_id, name, near, added_on) VALUES (?, ?, ?, ?)",
                     (broker_id, clean, json.dumps(near_names), date.today().isoformat()))
    return {"area": {"name": clean, "near": near_names, "zone": "learned"}, "existing": False}
