"""Today's brief (M9): inventory stats and the best fresh match, as short spoken text."""

from __future__ import annotations

from datetime import date, timedelta

from app import commands, deals, store
from app.share import inr
from app.match import match_listing

STALE_DAYS = 14
FRESH_DAYS = 3
TEXT_MAX = 220


def _day(listing: dict) -> date | None:
    try:
        return date.fromisoformat(listing.get("listed_on") or "")
    except ValueError:
        return None


def stats(listings: list[dict], today: date) -> dict:
    """{active, new_today, stale, closed}. Stale = active and listed > 14 days ago."""
    active = [L for L in listings if (L.get("status") or "active") == "active"]
    stale_before = today - timedelta(days=STALE_DAYS)
    return {
        "active": len(active),
        "new_today": sum(1 for L in active if _day(L) == today),
        "stale": sum(1 for L in active if _day(L) and _day(L) < stale_before),
        "closed": len(listings) - len(active),
    }


def best_match(listings: list[dict], clients: list[dict], today: date) -> dict | None:
    """Highest-scoring client for any active listing listed in the last 3 days."""
    since = today - timedelta(days=FRESH_DAYS)
    best = None
    for listing in listings:
        day = _day(listing)
        if (listing.get("status") or "active") != "active" or not day or not since <= day <= today:
            continue
        top = match_listing(listing, clients)
        if top and (best is None or top[0][1] > best["score"]):
            client, points, _ = top[0]
            best = {"client": {"id": client["id"], "name": client["name"]},
                    "listing": {"id": listing["id"], "title": commands.title(listing)},
                    "score": points}
    return best


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _fit(parts: list[str]) -> str:
    """Join sentences; drop the last optional ones until it fits ~220 characters."""
    while len(parts) > 1 and len(" ".join(parts)) > TEXT_MAX:
        parts = parts[:-1]
    return " ".join(parts)[:TEXT_MAX]


def money_lines(s: dict) -> tuple[str, str, str]:
    """'2 visits today, ₹56,000 in pipeline.' in (en, te, hi); empty when there are no deals."""
    if not s.get("visits_today") and not s.get("pipeline"):
        return "", "", ""
    cash = f"₹{inr(s.get('pipeline') or 0)}"
    visits = s.get("visits_today") or 0
    return (f"{_plural(visits, 'visit')} today, {cash} in pipeline.",
            f"Ivvala {_plural(visits, 'visit')}, {cash} pipeline lo undi.",
            f"Aaj {visits} visit, {cash} pipeline mein hai.")


def texts(s: dict, best: dict | None) -> tuple[str, str]:
    """(text_en, text_te)."""
    en = [f"Good morning! {_plural(s['active'], 'active listing')}, {s['new_today']} new today."]
    te = [f"Namaskaram Anna! {_plural(s['active'], 'active listing')}, "
          f"ivvala {s['new_today']} kotha listing."]
    money_en, money_te, _ = money_lines(s)
    if money_en:
        en.append(money_en)
        te.append(money_te)
    if s["stale"]:
        en.append(f"{_plural(s['stale'], 'listing')} over {STALE_DAYS} days old — check they're still free.")
        te.append(f"{_plural(s['stale'], 'listing')} {STALE_DAYS} rojula kanna paatavi — "
                  "inka free aa check cheyyandi.")
    if best:
        line = f"Best match: {best['client']['name']} — {best['listing']['title']}."
        en.append(line)
        te.append(line)
    return _fit(en), _fit(te)


def text_hi(s: dict, best: dict | None) -> str:
    """The brief in Hindi-English."""
    hi = [f"Namaste! {_plural(s['active'], 'active listing')}, aaj {s['new_today']} nayi listing."]
    money_hi = money_lines(s)[2]
    if money_hi:
        hi.append(money_hi)
    if s["stale"]:
        hi.append(f"{_plural(s['stale'], 'listing')} {STALE_DAYS} din se purani — "
                  "check kijiye abhi khali hai ya nahi.")
    if best:
        hi.append(f"Best match: {best['client']['name']} — {best['listing']['title']}.")
    return _fit(hi)


def today_brief(today: date, broker_id: str = store.DEFAULT_BROKER) -> dict:
    """Stats, money + best match (this broker's data) + spoken text in en / te-en / hi-en."""
    listings = store.list_listings(broker_id)
    s = stats(listings, today)
    money = deals.money_summary(broker_id)
    s.update(visits_today=deals.visits_on(broker_id, today), pipeline=money["pipeline_expected"],
             earned_this_month=money["earned_this_month"])
    best = best_match(listings, store.list_clients(broker_id), today)
    text_en, text_te = texts(s, best)
    return {"today": today.isoformat(), "stats": s, "best_match": best,
            "text_en": text_en, "text_te": text_te, "text_hi": text_hi(s, best)}
