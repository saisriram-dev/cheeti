"""M2: parser tests (offline, today = 2026-11-27)."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.parse import listing_fields, parse_listing, parse_requirement

TODAY = date(2026, 11, 27)
SAMPLES = {
    s["id"]: s
    for s in json.loads(
        (Path(__file__).resolve().parents[1] / "app/fixtures/samples.json").read_text("utf-8")
    )
}

EXPECTED_LISTINGS = {
    "s1": {"deal": "rent", "bhk": 2, "locality": "Kondapur", "area_sqft": 1200, "floor": 3,
           "rent": 28000, "maintenance": 3000, "deposit": 56000, "furnishing": "semi",
           "facing": "east", "parking": "car", "tenant": "family",
           "available_from": "2026-12-10", "owner_name": "Suresh"},
    "s2": {"deal": "rent", "bhk": 3, "locality": "Gachibowli", "area_sqft": 1600, "floor": 5,
           "rent": 45000, "deposit": 100000, "furnishing": "full", "parking": "car",
           "tenant": "any", "available_from": "2026-11-27"},
    "s3": {"deal": "rent", "bhk": 1, "locality": "Madhapur", "rent": 15000, "tenant": "any",
           "deposit": None, "area_sqft": None, "floor": None},
    "s4": {"deal": "sale", "bhk": 3, "locality": "Kukatpally", "area_sqft": 1800,
           "price": 12000000, "facing": "east", "parking": "car"},
}
TRANSCRIPTS = ["transcript_original", "transcript_en"]


def _subset(data: dict, expected: dict) -> dict:
    return {k: data.get(k) for k in expected}


@pytest.mark.parametrize("field", TRANSCRIPTS)
@pytest.mark.parametrize("sample_id", sorted(EXPECTED_LISTINGS))
def test_sample_listings(sample_id: str, field: str) -> None:
    data, _found = parse_listing(SAMPLES[sample_id][field], TODAY)
    expected = EXPECTED_LISTINGS[sample_id]
    assert _subset(data, expected) == expected


@pytest.mark.parametrize("field", TRANSCRIPTS)
def test_sample_requirement_s5(field: str) -> None:
    data, _found = parse_requirement(SAMPLES["s5"][field], TODAY)
    expected = {"name": "Priya", "bhk": [2], "localities": ["Kondapur", "Gachibowli"],
                "budget": 30000, "parking": "car", "move_in": "2026-12-15"}
    assert _subset(data, expected) == expected


def test_kphb_double_bedroom_two_wheeler() -> None:
    data, _ = parse_listing(
        "KPHB lo double bedroom, rent 22 thousand, ground floor, two wheeler parking", TODAY)
    assert _subset(data, {"locality": 0, "bhk": 0, "rent": 0, "floor": 0, "parking": 0}) == {
        "locality": "Kukatpally", "bhk": 2, "rent": 22000, "floor": 0, "parking": "bike"}


def test_phone_is_masked_and_not_rent() -> None:
    data, _ = parse_listing("Owner Ramesh 9876543210, 2BHK Miyapur rent 18k", TODAY)
    assert data["owner_name"] == "Ramesh"
    assert data["phone_masked"] == "98XXXXXX10"
    assert data["locality"] == "Miyapur"
    assert data["bhk"] == 2
    assert data["rent"] == 18000


def test_unknown_locality_is_red() -> None:
    data, found = parse_listing("2BHK in Xyzpuram rent 20k", TODAY)
    assert data["locality"] is None
    status = {f["name"]: f["status"] for f in listing_fields(data, found)}
    assert status["locality"] == "red"


def test_only_rent_found() -> None:
    data, found = parse_listing("rent 27 thousand", TODAY)
    assert data["rent"] == 27000
    assert found == {"rent"}


def test_deposit_and_floor_found() -> None:
    data, found = parse_listing("deposit thirty thousand, first floor", TODAY)
    assert data["deposit"] == 30000
    assert data["floor"] == 1
    assert found == {"deposit", "floor"}


# ---- extra coverage of the number reader and field status


@pytest.mark.parametrize("text, rent", [
    ("rent twenty eight thousand", 28000),
    ("rent ₹28,000", 28000),
    ("rent Rs. 28000 per month", 28000),
    ("rent iravai enimidhi velu", 28000),
    ("rent muppayi velu", 30000),
    ("rent one lakh twenty thousand", 120000),
])
def test_rent_number_forms(text: str, rent: int) -> None:
    assert parse_listing(text, TODAY)[0]["rent"] == rent


@pytest.mark.parametrize("text, price", [
    ("3BHK for sale price 1.2 crore", 12000000),
    ("villa ammakaniki, price 1 crore 20 lakh", 12000000),
    ("plot for sale, cost twelve hundred thousand", 1200000),
])
def test_sale_prices(text: str, price: int) -> None:
    data, found = parse_listing(text, TODAY)
    assert data["deal"] == "sale" and "deal" in found
    assert data["price"] == price


def test_next_month_and_requirement_lists() -> None:
    data, _ = parse_listing("2BHK Kondapur available next month", TODAY)
    assert data["available_from"] == "2026-12-01"
    req, _ = parse_requirement("2 or 3 BHK in Kondapur or Madhapur, under 35k", TODAY)
    assert req["bhk"] == [2, 3]
    assert req["localities"] == ["Kondapur", "Madhapur"]
    assert req["budget"] == 35000


def test_missing_rent_is_yellow_and_nice_fields_grey() -> None:
    data, found = parse_listing("2BHK in Kondapur", TODAY)
    fields = {f["name"]: f for f in listing_fields(data, found)}
    assert fields["rent"]["status"] == "yellow"
    assert fields["rent"]["question"] == "What's the rent? / Rent enta?"
    assert fields["locality"]["status"] == "green"
    assert fields["deposit"]["status"] == "grey"


def test_disputed_field_is_yellow() -> None:
    data, found = parse_listing("2BHK in Kondapur rent 28000", TODAY)
    fields = {f["name"]: f for f in listing_fields(data, found, disputed={"rent"})}
    assert fields["rent"]["status"] == "yellow" and fields["rent"]["value"] == 28000
