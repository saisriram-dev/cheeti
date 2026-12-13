"""Cheeti plans (F09B): ONE dict, easy to change. Prices here are in RUPEES.

Everywhere else money is integer paise (rupees * 100). A limit of None = unlimited.
"""

from __future__ import annotations

GST_PCT = 18
TRIAL_DAYS = 14
TRIAL_PLAN = "pro"
FREE = "free"
PERIODS = ("month", "year")
PERIOD_DAYS = {"month": 30, "year": 365}
KINDS = ("voice_note", "active_listing", "network_request")

PLANS: dict[str, dict] = {
    "free": {
        "label": "Free", "price": {"month": 0, "year": 0},
        "limits": {"voice_note": 30, "active_listing": 25, "network_request": 1},
        "fair_use": {}, "fee_pct": 10, "whatsapp_bot": False, "export": False,
        "team": False, "max_members": 1,
        "points": ["30 voice notes a month", "25 active listings",
                   "1 network intro request a month (receiving is unlimited)",
                   "Cheeti fee 10% of your share on closed network deals"],
    },
    "pro": {
        "label": "Pro", "price": {"month": 499, "year": 4_999},
        "limits": {"voice_note": None, "active_listing": None, "network_request": None},
        "fair_use": {"voice_note": 1_000}, "fee_pct": 7, "whatsapp_bot": True, "export": True,
        "team": False, "max_members": 1,
        "points": ["Unlimited voice notes (fair use 1,000 a month)", "Unlimited listings",
                   "Unlimited network intros", "Cheeti fee 7% of your share",
                   "WhatsApp bot (coming soon)", "Data export"],
    },
    "team": {
        "label": "Team", "price": {"month": 1_999, "year": 19_999},
        "limits": {"voice_note": None, "active_listing": None, "network_request": None},
        "fair_use": {"voice_note": 1_000}, "fee_pct": 5, "whatsapp_bot": True, "export": True,
        "team": True, "max_members": 5,
        "points": ["Up to 5 brokers", "Everything in Pro", "Cheeti fee 5% of your share",
                   "Team inventory view", "Team dashboard"],
    },
}

# FOUNDING299: Pro at ₹299/month, locked for life (only monthly Pro).
COUPONS: dict[str, dict] = {
    "FOUNDING299": {"plan": "pro", "period": "month", "price": 299,
                    "label": "Founding broker · ₹299/month, locked for life"},
}

# Demo brokers' plans (seeded with the brokers and on Demo -> Reset).
DEMO_PLANS: dict[str, dict] = {
    "B01": {"plan": "pro", "period": "month", "coupon": "FOUNDING299", "days": 30},
    "B02": {"plan": "free"},
    "B03": {"plan": "pro", "period": "month", "coupon": "FOUNDING299", "days": 30},  # F12
}


def plan(key: str) -> dict:
    """The plan dict (free for an unknown key)."""
    return PLANS.get(key) or PLANS[FREE]


def price_paise(key: str, period: str, coupon: str | None = None) -> int:
    """Price before GST in paise, with a coupon that applies (else ValueError)."""
    if key not in PLANS or key == FREE:
        raise ValueError("Pick Pro or Team")
    if period not in PERIODS:
        raise ValueError("Period must be month or year")
    if coupon:
        deal = COUPONS.get(coupon.strip().upper())
        if not deal:
            raise ValueError("That coupon code isn't valid")
        if deal["plan"] != key or deal["period"] != period:
            raise ValueError(f"{coupon.strip().upper()} is only for monthly Pro")
        return deal["price"] * 100
    return PLANS[key]["price"][period] * 100


def gst_paise(amount_paise: int) -> int:
    """18% GST, rounded to the nearest paisa (integers only)."""
    return (amount_paise * GST_PCT + 50) // 100


def inr(paise: int) -> str:
    """5888200 -> '₹58,882'; 58882 -> '₹588.82' (Indian digit grouping, paise when not whole)."""
    sign = "-" if paise < 0 else ""
    rupees, rest = divmod(abs(int(paise)), 100)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
    return f"{sign}₹{digits}" + (f".{rest:02d}" if rest else "")


def public_table() -> list[dict]:
    """GET /api/plans: the price table (rupees and paise)."""
    out = []
    for key, p in PLANS.items():
        out.append({
            "id": key, "label": p["label"], "price": dict(p["price"]),
            "price_paise": {k: v * 100 for k, v in p["price"].items()},
            "limits": dict(p["limits"]), "fair_use": dict(p["fair_use"]),
            "fee_pct": p["fee_pct"], "whatsapp_bot": p["whatsapp_bot"], "export": p["export"],
            "team": p["team"], "max_members": p["max_members"], "points": list(p["points"]),
        })
    return out
