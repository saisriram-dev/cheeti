"""A broker's client book (F03): check client fields, mask phones, find matching listings.

Phones are stored only encrypted (+ lookup hash) and shown masked like 98XXXXXX10.
"""

from __future__ import annotations

from datetime import date

from app import auth, crypto, dupes, pipeline, store
from app.match import match_requirement
from app.parse import localities
from app.share import client_message, scrub, wa_link

FIELDS = ("name", "deal", "bhk", "localities", "budget", "parking", "tenant", "move_in",
          "furnishing")
CHOICES = {
    "deal": {"rent", "sale"},
    "parking": {"car", "bike", "none"},
    "tenant": {"family", "bachelor", "any"},
    "furnishing": {"full", "semi", "unfurnished"},
}
MAX_BHK = 10


class ClientError(ValueError):
    """Bad client input; the message is safe to show."""


# ---------------------------------------------------------------- checking fields


def _name(value) -> str:
    name = " ".join(scrub(str(value or "")).split())[:60]
    if not name:
        raise ClientError("Please give the client's name")
    return name


def _bhk(value) -> list[int]:
    items = value if isinstance(value, list) else ([] if value in (None, "") else [value])
    try:
        numbers = sorted({int(item) for item in items})
    except (TypeError, ValueError, OverflowError):  # [1e309] is not a BHK (F15)
        raise ClientError("BHK must be numbers like [2, 3]") from None
    if any(n < 1 or n > MAX_BHK for n in numbers):
        raise ClientError(f"BHK must be between 1 and {MAX_BHK}")
    return numbers


def _localities(value) -> list[str]:
    items = value if isinstance(value, list) else ([] if value in (None, "") else [value])
    names = {loc["name"].lower(): loc["name"] for loc in localities()}
    out: list[str] = []
    for item in items:
        name = names.get(str(item).strip().lower())
        if not name:
            raise ClientError("Pick areas from the list")
        if name not in out:
            out.append(name)
    return out


def _budget(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        return pipeline._to_int(value)
    except ValueError as exc:
        raise ClientError(f"Budget: {exc}") from None


def _choice(field: str, value) -> str | None:
    if value in (None, ""):
        return "rent" if field == "deal" else None
    text = str(value).strip().lower()
    if text not in CHOICES[field]:
        options = ", ".join(sorted(CHOICES[field]))
        raise ClientError(f"{field.capitalize()} must be one of: {options}")
    return text


def _move_in(value) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError:
        raise ClientError("Move-in date must look like 2026-12-10") from None


def clean_field(field: str, value):
    """Check and normalise one client field. ClientError if it is wrong."""
    if field == "name":
        return _name(value)
    if field == "bhk":
        return _bhk(value)
    if field == "localities":
        return _localities(value)
    if field == "budget":
        return _budget(value)
    if field == "move_in":
        return _move_in(value)
    return _choice(field, value)


def clean_client(body: dict) -> dict:
    """All client fields from a request body (missing ones empty)."""
    return {field: clean_field(field, body.get(field)) for field in FIELDS}


def from_requirement(req: dict) -> dict:
    """A RESULT's requirement object -> client fields (no name said -> 'New client')."""
    if not isinstance(req, dict):
        raise ClientError("from_requirement must be the requirement object of a result")
    return clean_client({**req, "name": req.get("name") or "New client"})


def phone_parts(phone) -> tuple[str, str]:
    """(phone_enc, phone_hash) for a phone; ('', '') for none. ClientError if invalid."""
    if phone in (None, ""):
        return "", ""
    try:
        digits = auth.normalise_phone(str(phone))
    except auth.AuthError as exc:
        raise ClientError(exc.message) from None
    return crypto.encrypt(digits), crypto.lookup_hash(digits)


# ---------------------------------------------------------------- views


def _masked(phone_enc: str | None) -> str | None:
    if not phone_enc:
        return None
    try:
        return crypto.mask_phone(crypto.decrypt(phone_enc))
    except ValueError:
        return None


def public(client: dict, broker_id: str) -> dict:
    """The client as the API shows it: phone only masked."""
    return {**client, "phone_masked": _masked(store.client_phone(client["id"], broker_id))}


def list_public(broker_id: str) -> list[dict]:
    """All of a broker's clients, phones masked."""
    return [public(client, broker_id) for client in store.list_clients(broker_id)]


def matches(client: dict, broker_id: str) -> list[dict]:
    """The broker's listings that fit this client (same matcher as everywhere)."""
    return [
        {"listing_id": listing["id"], "title": pipeline._title(listing), "score": points,
         "reasons": reasons, "whatsapp_url": wa_link(client_message(listing, client.get("name")))}
        for listing, points, reasons in match_requirement(client, store.list_listings(broker_id))
    ]


# ---------------------------------------------------------------- actions


def create(body: dict, broker_id: str) -> dict:
    """POST body (fields, or {from_requirement}) -> saved client (public view)."""
    if "from_requirement" in body:
        client = from_requirement(body["from_requirement"])
        if body.get("name"):
            client["name"] = _name(body["name"])
    else:
        client = clean_client(body)
    phone = phone_parts(body.get("phone"))
    saved = store.save_client(client, broker_id, phone=phone)
    out = public(saved, broker_id)
    double = dupes.possible_client(saved, broker_id)
    if double:
        out["possible_duplicate"] = double  # F14: "Looks like C03 - Merge / Keep both"
    return out


def update(client_id: str, body: dict, broker_id: str) -> dict | None:
    """Change only the fields given. None if the client isn't this broker's."""
    client = store.get_client(client_id, broker_id)
    if client is None:
        return None
    for field in FIELDS:
        if field in body:
            client[field] = clean_field(field, body[field])
    phone = phone_parts(body["phone"]) if "phone" in body else None
    saved = store.save_client(client, broker_id, client_id, phone)
    return public(saved, broker_id) if saved else None


def detail(client_id: str, broker_id: str) -> dict | None:
    """{client, matches} or None if the client isn't this broker's."""
    client = store.get_client(client_id, broker_id)
    if client is None:
        return None
    return {"client": public(client, broker_id), "matches": matches(client, broker_id)}
