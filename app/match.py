"""Score listings against clients. The same rules are used in both directions."""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

from app.parse import CITY_FILES, localities
from app.share import inr, money, short_date

MIN_SCORE = 50
TOP_N = 3
FURNISHING_REASON = {"full": "✓ Fully furnished", "semi": "✓ Semi-furnished",
                     "unfurnished": "✓ Unfurnished"}


@lru_cache
def _near() -> dict[str, set[str]]:
    """Locality name -> names listed as near it (every city: the names never clash)."""
    return {loc["name"]: set(loc["near"]) for city in CITY_FILES for loc in localities(city)}


def is_near(a: str, b: str) -> bool:
    """True if a and b are neighbours (checked in both directions)."""
    near = _near()
    return b in near.get(a, set()) or a in near.get(b, set())


def amount(listing: dict) -> int | None:
    """Rent for rentals, price for sales."""
    return listing.get("price") if listing.get("deal") == "sale" else listing.get("rent")


def _budget_points(price: int, budget: int | None) -> tuple[int, str | None] | None:
    if not budget:
        return 0, "? Budget not said"
    if price <= budget:
        return 30, f"✓ Within budget ₹{money(budget) if budget >= 1_000_000 else inr(budget)}"
    if price <= budget * 1.10:
        return 15, "~ Slightly over budget"
    return None


def _locality_points(place: str | None, wanted: list[str]) -> tuple[int, str | None]:
    if not wanted:
        return 10, "✓ Any area"
    if not place:
        return 0, None
    if place in wanted:
        return 35, f"✓ Wants {place}"
    for area in wanted:
        if is_near(place, area):
            return 20, f"~ Near {area}"
    return 0, None


def _parking_points(listing_parking: str | None, need: str | None) -> tuple[int, str | None]:
    if need != "car":
        return 0, None
    if listing_parking == "car":
        return 10, "✓ Car parking"
    if listing_parking in ("bike", "none"):
        return -15, "✗ No car parking"
    return 0, "? Parking not said"


def _ready_points(available: str | None, move_in: str | None) -> tuple[int, str | None]:
    if not available or not move_in:
        return 0, None
    try:
        ready = date.fromisoformat(available) <= date.fromisoformat(move_in) + timedelta(days=15)
    except ValueError:
        return 0, None
    return (10, f"✓ Ready by {short_date(move_in)}") if ready else (0, None)


def score(listing: dict, client: dict) -> tuple[int, list[str]] | None:
    """(score, reasons) for one listing/client pair, or None if it can never match."""
    if listing.get("status") == "closed" or listing.get("deal") != client.get("deal"):
        return None
    if listing.get("bhk") not in (client.get("bhk") or []):
        return None
    price = amount(listing)
    if price is None:
        return None
    if listing.get("tenant") == "family" and client.get("tenant") == "bachelor":
        return None
    budget = _budget_points(price, client.get("budget"))
    if budget is None:
        return None
    parts = [
        budget,
        _locality_points(listing.get("locality"), client.get("localities") or []),
        _parking_points(listing.get("parking"), client.get("parking")),
        (5, None),  # tenant compatible
        _ready_points(listing.get("available_from"), client.get("move_in")),
    ]
    want = client.get("furnishing")
    if want and want == listing.get("furnishing"):
        parts.append((5, FURNISHING_REASON.get(want)))
    total = sum(points for points, _ in parts)
    return total, [reason for _, reason in parts if reason]


def _top(scored: list[tuple[int, int, str, dict, list[str]]]) -> list[tuple[dict, int, list[str]]]:
    """Keep score >= 50, highest first; ties -> lower amount, then id."""
    kept = [s for s in scored if s[0] >= MIN_SCORE]
    kept.sort(key=lambda s: (-s[0], s[1], s[2]))
    return [(item, points, reasons) for points, _, _, item, reasons in kept[:TOP_N]]


def match_listing(listing: dict, clients: list[dict]) -> list[tuple[dict, int, list[str]]]:
    """Top clients for a listing: [(client, score, reasons)]."""
    scored = []
    for client in clients:
        result = score(listing, client)
        if result:
            scored.append((result[0], amount(listing) or 0, client["id"], client, result[1]))
    return _top(scored)


def match_requirement(req: dict, listings: list[dict]) -> list[tuple[dict, int, list[str]]]:
    """Top listings for a client requirement: [(listing, score, reasons)]."""
    scored = []
    for listing in listings:
        result = score(listing, req)
        if result:
            scored.append((result[0], amount(listing) or 0, listing["id"], listing, result[1]))
    return _top(scored)
