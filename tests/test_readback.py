"""Sale prices in lakh / crore (never rent) and the full read-back of every said field."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.parse import heard_numbers, listing_fields, parse_listing
from app.share import (group_post, listing_message, listing_readback, price_text,
                       requirement_readback, say_number)
from app.tts import speech_text

TODAY = date(2026, 11, 27)
SAMPLES = {s["id"]: s for s in json.loads(
    (Path(__file__).resolve().parents[1] / "app/fixtures/samples.json").read_text("utf-8"))}


def readback(text: str) -> dict:
    data, found = parse_listing(text, TODAY)
    return listing_readback(data, listing_fields(data, found))


SALES = [
    "3BHK for sale in Kukatpally 92L",
    "sale 92 lakhs Miyapur 2BHK",
    "Kukatpally lo 3BHK ammakaniki undi, price tombhai rendu laksha",
]


@pytest.mark.parametrize("text", SALES)
def test_sale_lakh_amount_is_the_price_never_rent(text: str) -> None:
    data, found = parse_listing(text, TODAY)
    assert data["deal"] == "sale"
    assert data["price"] == 9_200_000
    assert data["rent"] is None and "rent" not in found
    assert "price" in found


@pytest.mark.parametrize("text", SALES)
def test_sale_readback_says_price_in_lakh(text: str) -> None:
    said = readback(text)
    assert "price ₹92 lakh" in said["en"]
    assert "price ninety two lakh" in said["te"]
    for line in (said["te"], said["en"]):
        assert "rent" not in line.lower()


@pytest.mark.parametrize("text, price", [
    ("3BHK for sale in Kukatpally, 1.2 Cr", 12_000_000),
    ("2BHK sale Miyapur 92.5L", 9_250_000),
    ("villa for sale, 2 crores", 20_000_000),
    ("plot ammakaniki, rendu kotlu", 20_000_000),
    ("sale 85 lacs Kondapur", 8_500_000),
    ("sale, rent 92 lakh, Miyapur", 9_200_000),   # "rent" said by mistake -> still the price
])
def test_more_lakh_and_crore_forms(text: str, price: int) -> None:
    data, _ = parse_listing(text, TODAY)
    assert data["price"] == price and data["rent"] is None


def test_s4_price_unchanged_and_readback_in_crore() -> None:
    for key in ("transcript_en", "transcript_original"):
        data, found = parse_listing(SAMPLES["s4"][key], TODAY)
        assert data["price"] == 12_000_000
        said = listing_readback(data, listing_fields(data, found))
        assert "price one point two crore" in said["te"] and "price ₹1.2 Cr" in said["en"]
        assert "rent" not in (said["te"] + said["en"]).lower()


def test_a_lone_letter_l_is_not_a_lakh() -> None:
    data, _ = parse_listing("2BHK Kondapur rent 28 thousand, L shaped hall", TODAY)
    assert data["rent"] == 28000


def test_heard_finds_92L_glued_together() -> None:
    items = heard_numbers("3BHK for sale in Kukatpally, 92L", TODAY)
    assert {"text": "92L", "value": 9_200_000, "field": "price"} in items


def test_sale_share_texts_use_lakh_and_cr() -> None:
    data, _ = parse_listing("3BHK for sale in Kukatpally 92L", TODAY)
    assert "price ₹92 lakh" in listing_message(data)
    assert "Sale ₹92 lakh" in group_post(data)
    assert "rent" not in listing_message(data).lower()
    assert price_text(12_000_000) == "₹1.2 Cr" and price_text(9_250_000) == "₹92.5 lakh"


def test_s1_readback_reads_every_said_field() -> None:
    for key in ("transcript_en", "transcript_original"):
        said = readback(SAMPLES["s1"][key])
        for part in ("rent 28,000", "deposit 56,000", "maintenance 3,000", "3rd floor",
                     "semi furnished", "east facing", "car parking", "family", "10 Dec"):
            assert part in said["en"], (part, said["en"])
        for part in ("rent twenty eight thousand", "deposit fifty six thousand",
                     "maintenance three thousand", "third floor", "semi furnished",
                     "east facing", "car parking undi", "family", "December tenth"):
            assert part in said["te"], (part, said["te"])
        assert all(len(line) <= 350 for line in said.values())
        assert said["te"].endswith("Correct-aa?") and said["en"].endswith("Is that right?")
        assert said["te"].startswith("Anna, Kondapur lo 2BHK undi")


def test_readback_skips_unsaid_fields_and_ends_with_missing_question() -> None:
    said = readback("2BHK in Kondapur, car parking")
    assert said["en"] == "2BHK in Kondapur, car parking. What's the rent?"
    assert said["te"] == "Anna, Kondapur lo 2BHK undi, car parking undi. Rent enta?"


def test_tenglish_example_and_no_telugu_number_words() -> None:
    said = readback("Kondapur lo 2BHK, rent 28 thousand, deposit 56 thousand, car parking")
    assert said["te"] == ("Anna, Kondapur lo 2BHK undi, rent twenty eight thousand, "
                          "deposit fifty six thousand, car parking undi. Correct-aa?")
    sale = readback("3BHK flat for sale in Kukatpally, price 1.2 crore")
    assert sale["te"] == ("Anna, Kukatpally lo 3BHK flat sale ki undi, "
                          "price one point two crore. Correct-aa?")
    for word in ("iravai", "velu", "laksha", "koti", "adde", "nunchi", "matrame", "₹"):
        assert word not in said["te"] + sale["te"]


@pytest.mark.parametrize("amount, words", [
    (28000, "twenty eight thousand"), (56000, "fifty six thousand"), (3000, "three thousand"),
    (1200, "twelve hundred"), (18500, "eighteen thousand five hundred"), (100000, "one lakh"),
    (9200000, "ninety two lakh"), (9250000, "ninety two point five lakh"),
    (12000000, "one point two crore"), (450, "four hundred fifty"),
])
def test_numbers_said_like_a_broker(amount: int, words: str) -> None:
    assert say_number(amount) == words


def test_tts_text_puts_only_joining_words_in_telugu_script() -> None:
    text = "Anna, Kondapur lo 2BHK undi, rent twenty eight thousand, car parking undi. Correct-aa?"
    assert speech_text(text, "te-IN") == (
        "అన్నా, Kondapur లో 2BHK ఉంది, rent twenty eight thousand, car parking ఉంది. Correct ఆ?")
    assert speech_text("Kukatpally lo flat sale ki undi", "te-IN") == "Kukatpally లో flat sale కి ఉంది"
    assert speech_text("2BHK in Kondapur. Is that right?", "en-IN") == "2BHK in Kondapur. Is that right?"


def test_requirement_readback_in_tenglish() -> None:
    said = requirement_readback({"name": "Priya (sample)"},
                                [{"short": "L01 Kondapur 28,000"}, {"short": "L05 Kukatpally 1.2 Cr"}])
    assert said["te"] == ("Anna, client Priya ki two matches undi: L01 Kondapur twenty eight "
                          "thousand; L05 Kukatpally one point two crore.")
    assert said["en"] == "2 matches for Priya: L01 Kondapur 28,000; L05 Kukatpally 1.2 Cr."


def test_readback_stays_under_350_characters() -> None:
    data = {"deal": "rent", "property_type": "independent house", "bhk": 4, "locality": "Kondapur",
            "rent": 125000, "deposit": 375000, "maintenance": 12000, "area_sqft": 4500, "floor": 12,
            "furnishing": "full", "facing": "north-east", "parking": "car", "tenant": "any",
            "available_from": "2026-12-10", "price": None}
    fields = [{"name": k, "status": "green", "value": v} for k, v in data.items() if v]
    said = listing_readback(data, fields)
    assert all(len(line) <= 350 for line in said.values())
    assert said["en"].endswith("Is that right?")
