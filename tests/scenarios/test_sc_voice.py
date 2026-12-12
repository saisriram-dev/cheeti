"""F15 scenarios 25-26: parser properties (hypothesis) + voice-command routing in every
language, and Talk mode (cancel, "kaadu" -> fix -> "haan", language switch)."""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from app import commands, deals
from app.parse import parse_listing, parse_requirement

TODAY = date(2026, 12, 11)
MONEY = ("rent", "price", "deposit", "maintenance")
FAST = settings(max_examples=120, deadline=None, database=None,
                suppress_health_check=[HealthCheck.too_slow])

WORDS = ["2BHK", "3 bhk", "Kondapur", "Gachibowli", "rent", "price", "deposit", "advance",
         "28", "thousand", "velu", "hazaar", "lakh", "crore", "-", "minus", "1.5", "two", "months",
         "family", "only", "owner", "Ramesh", "floor", "sq", "ft", "1200", "kiraya", "mein",
         "lo", "undi", "hai", "anna", "bhaiya", "₹", "k", "cr", "0", "00000", "99999999999"]


# ---------------------------------------------------------------- 25: parser properties


def _sane(data: dict) -> None:
    for field in MONEY:
        value = data.get(field)
        assert value is None or (isinstance(value, (int, float)) and value >= 0), (field, value)
    bhk = data.get("bhk")
    assert bhk is None or 1 <= bhk <= 10, bhk


@FAST
@given(st.text(max_size=160))
def test_25a_parser_never_crashes_on_any_text(text: str) -> None:
    data, found = parse_listing(text, TODAY)
    _sane(data)
    assert found <= set(data)
    req, _ = parse_requirement(text, TODAY)
    assert req.get("budget") is None or req["budget"] >= 0
    assert all(1 <= n <= 10 for n in (req.get("bhk") or []))


@FAST
@given(st.lists(st.sampled_from(WORDS), max_size=14))
def test_25b_broker_like_word_soup_stays_sane(words: list[str]) -> None:
    text = " ".join(words)
    data, _ = parse_listing(text, TODAY)
    _sane(data)


MOBILE = st.builds(lambda first, rest: f"{first}{rest:09d}", st.sampled_from("6789"),
                   st.integers(0, 999_999_999))
SPACING = st.sampled_from(["{p}", "{a} {b}", "+91 {p}", "+91-{a}-{b}", "0{p}", "91{p}"])
LEADS = st.sampled_from(["2BHK Kondapur, owner Ramesh", "Kondapur lo 2BHK undi, owner number",
                         "Gachibowli mein 3BHK, malik ka number", "call", "contact owner"])


@FAST
@given(MOBILE, SPACING, LEADS)
def test_25c_a_phone_number_never_becomes_money(phone: str, form: str, lead: str) -> None:
    said = form.format(p=phone, a=phone[:5], b=phone[5:])
    data, _ = parse_listing(f"{lead} {said}", TODAY)
    for field in MONEY:
        value = data.get(field)
        assert value is None or str(int(value)) not in phone or int(value) < 100, (field, value, said)
    assert data.get("phone_masked") is None or "X" in data["phone_masked"]


@FAST
@given(MOBILE, st.integers(5, 95))
def test_25d_phone_next_to_a_real_rent_keeps_the_rent(phone: str, thousands: int) -> None:
    data, _ = parse_listing(f"2BHK Kondapur rent {thousands} thousand owner {phone}", TODAY)
    assert data["rent"] == thousands * 1000


# ---------------------------------------------------------------- 25: voice command routing

LISTING_PHRASES = {
    "closed": {"en": ["L02 rented out", "Kondapur 2BHK sold", "L04 is taken"],
               "te-en": ["L02 adde ki ichesam", "Kondapur 2BHK ayipoyindi", "L04 ammesamu"],
               "hi-en": ["L02 kiraye pe de diya", "Miyapur wala flat bik gaya", "L04 kiraye pe chala gaya"]},
    "reopened": {"en": ["L06 available again", "L06 back on the market"],
                 "te-en": ["L06 malli undi", "L06 malli available"],
                 "hi-en": ["L06 phir se khali hai", "L06 wapas available hai"]},
    "amended": {"en": ["L02 rent reduced to 29 thousand"], "te-en": ["L02 rent 29 velu"],
                "hi-en": ["L02 kiraya 29 hazaar"]},
}
DEAL_PHRASES = {
    "closed": {"en": ["Priya deal closed"], "te-en": ["Priya deal ayipoyindi"],
               "hi-en": ["Priya ki deal ho gayi"]},
    "lost": {"en": ["Rahul not interested"], "te-en": ["Rahul ki vaddu anta"],
             "hi-en": ["Rahul ko nahi chahiye"]},
    "visit": {"en": ["Priya visit tomorrow 11 am"], "te-en": ["Priya repu visit 11 ki"],
              "hi-en": ["Priya kal 11 baje dekhne aayegi"]},
}
FILLER = st.lists(st.sampled_from(["anna", "bhaiya", "sir", "please", "ji", ",", ".", "hmm"]), max_size=3)


def _cases(table: dict) -> list[tuple[str, str, str]]:
    return [(want, lang, phrase) for want, by_lang in table.items()
            for lang, phrases in by_lang.items() for phrase in phrases]


@pytest.mark.parametrize("want,lang,phrase", _cases(LISTING_PHRASES))
@settings(max_examples=25, deadline=None, database=None)
@given(before=FILLER, after=FILLER, upper=st.booleans())
def test_25e_listing_commands_route_in_every_language(want, lang, phrase, before, after, upper) -> None:
    text = " ".join([*before, phrase, *after])
    assert commands.intent(text.upper() if upper else text) == want, (lang, text)


@pytest.mark.parametrize("want,lang,phrase", _cases(DEAL_PHRASES))
@settings(max_examples=25, deadline=None, database=None)
@given(before=FILLER, after=FILLER)
def test_25f_deal_updates_route_in_every_language(want, lang, phrase, before, after) -> None:
    text = " ".join([*before, phrase, *after])
    assert deals.deal_intent(text) == want, (lang, text)


def test_25g_kannada_english_waits_for_f12() -> None:
    from pathlib import Path

    import app

    if not (Path(app.__file__).parent / "lang" / "kn.json").exists():
        pytest.skip("kn-en voice commands arrive with F12 (Bengaluru mode): add kn-en phrases "
                    "to LISTING_PHRASES / DEAL_PHRASES and re-run after F12")


def test_25h_spoken_commands_work_end_to_end(world, signed_codeal) -> None:
    sri = signed_codeal["sri"]
    asked = sri.post("/api/command", json={"text": "LB01 kiraye pe de diya"})
    assert asked.status_code == 409 and asked.json()["action"] == "ask_closed_to"
    assert asked.json()["language"] == "hi-en"
    done = sri.post("/api/command", json={"text": "LB01 kiraye pe de diya", "closed_to": "partner_client"})
    assert done.json()["action"] == "closed"
    again = sri.post("/api/command", json={"text": "LB01 phir se khali hai"}).json()
    assert again["action"] == "reopened"


@pytest.mark.parametrize("text, lang, action", [
    ("L06 kiraye pe de diya", "hi-en", "closed"), ("L06 phir se khali hai", "hi-en", "reopened"),
    ("L06 adde ki ichesam", "te-en", "closed"), ("L06 rented out", "en", "closed")])
def test_25i_plain_listing_commands_say_which_language_to_reply_in(world, text, lang, action) -> None:
    """The Update page shows the reply in out.language; without it a Hindi close was answered in Telugu."""
    out = world.web().post("/api/command", json={"text": text, "inline_question": True}).json()
    assert out["action"] == action and out["language"] == lang
    assert out["say"][{"hi-en": "hi", "te-en": "te", "en": "en"}[lang]]


# ---------------------------------------------------------------- 26: Talk mode


def _talk(web) -> str:
    res = web.post("/api/talk/start", json={})
    assert res.status_code == 200, res.text
    return res.json()["session_id"]


def _say(web, sid: str, text: str, **extra) -> dict:
    res = web.post("/api/talk/turn", json={"session_id": sid, "text": text, **extra})
    assert res.status_code == 200, res.text
    return res.json()


def _to_confirm(web, sid: str, first: str) -> dict:
    out = _say(web, sid, first)
    for _ in range(8):
        if out["asking"] == "confirm":
            return out
        out = _say(web, sid, "anthe")
    raise AssertionError(out)


def test_26a_cancel_mid_way_saves_nothing(world) -> None:
    web = world.web("B01")
    before = len(web.get("/api/listings").json())
    sid = _talk(web)
    _say(web, sid, "Kondapur lo 2BHK undi anna")
    out = _say(web, sid, "cancel")
    assert out["state"] == "cancelled" and out["result"] is None
    assert web.post("/api/talk/turn", json={"session_id": sid, "text": "rent 28 velu"}).status_code == 409
    assert len(web.get("/api/listings").json()) == before


def test_26b_kaadu_then_fix_then_haan_saves_the_fix(world) -> None:
    web = world.web("B01")
    sid = _talk(web)
    out = _to_confirm(web, sid, "Kondapur lo 2BHK, rent 28 velu, family ki matrame, car parking undi")
    assert out["readback"]
    fixed = _say(web, sid, "kaadu, 30 velu")
    assert fixed["asking"] == "confirm"
    assert any(f["name"] == "rent" and f["value"] == 30000 for f in fixed["draft"]), fixed["draft"]
    saved = _say(web, sid, "haan")
    assert saved["state"] == "saved"
    listing = saved["result"]["listing"]
    assert listing["rent"] == 30000 and listing["bhk"] == 2 and listing["locality"] == "Kondapur"
    assert web.get(f"/api/listings/{listing['id']}").json()["listing"]["rent"] == 30000


def test_26c_language_follows_the_broker_mid_conversation(world) -> None:
    web = world.web("B01")
    sid = _talk(web)
    first = _say(web, sid, "Kondapur lo 2BHK undi anna")
    assert first["language"] == "te-en"
    second = _say(web, sid, "bhaiya kiraya pachchees hazaar hai, parking nahi hai")
    assert second["language"] == "hi-en"
    third = _say(web, sid, "it is semi furnished, east facing, available from next month")
    assert third["language"] == "en"
