"""Sale prices in lakh / crore (never rent) and the full read-back of every said field."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.parse import heard_numbers, listing_fields, parse_listing
from app.share import group_post, listing_message, listing_readback, price_text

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
    for line in (said["te"], said["en"]):
        assert "price ₹92 lakh" in line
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
        assert "price ₹1.2 Cr" in said["te"] and "price ₹1.2 Cr" in said["en"]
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
        for line in (said["te"], said["en"]):
            for part in ("rent 28,000", "deposit 56,000", "maintenance 3,000", "3rd floor",
                         "semi furnished", "east facing", "car parking", "family", "10 Dec"):
                assert part in line, (part, line)
            assert len(line) <= 350
        assert said["te"].endswith("Correct-aa?") and said["en"].endswith("Is that right?")
        assert said["te"].startswith("Kondapur lo 2BHK")


def test_readback_skips_unsaid_fields_and_ends_with_missing_question() -> None:
    said = readback("2BHK in Kondapur, car parking")
    assert said["en"] == "2BHK in Kondapur, car parking. What's the rent?"
    assert said["te"] == "Kondapur lo 2BHK, car parking. Rent enta?"


def test_readback_stays_under_350_characters() -> None:
    data = {"deal": "rent", "property_type": "independent house", "bhk": 4, "locality": "Kondapur",
            "rent": 125000, "deposit": 375000, "maintenance": 12000, "area_sqft": 4500, "floor": 12,
            "furnishing": "full", "facing": "north-east", "parking": "car", "tenant": "any",
            "available_from": "2026-12-10", "price": None}
    fields = [{"name": k, "status": "green", "value": v} for k, v in data.items() if v]
    said = listing_readback(data, fields)
    assert all(len(line) <= 350 for line in said.values())
    assert said["en"].endswith("Is that right?")
