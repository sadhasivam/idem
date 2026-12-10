"""Targeted US parser/standardizer tests beyond the golden corpus."""

from __future__ import annotations

import pytest

from idem import AddressProcessor
from idem.address.providers.us import lexer
from idem.address.providers.us.parser import (
    parse_po_box,
    parse_premise,
    parse_street,
    parse_thoroughfare,
    parse_unit,
    special_format,
)
from idem.address.providers.us.rules import load_rules
from idem.contracts import AddressType, OperationStatus, ValidationStatus
from tests.conftest import us

RULES = load_rules()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("St.", ("ST",)),
        ("N.E.", ("NE",)),
        ("P.O. Box", ("PO", "BOX")),
        ("1.5", ("1.5",)),
        ("Apt#4", ("APT", "#", "4")),
        ("O'Hara", ("O'HARA",)),
        ("a - b", ("A", "B")),
    ],
)
def test_lexer(raw: str, expected: tuple[str, ...]) -> None:
    assert lexer.lex(raw)[0] == expected


@pytest.mark.parametrize(
    ("tokens", "text"),
    [
        (("NORTH", "MAIN", "STREET"), "N MAIN ST"),
        (("MAIN", "STREET", "SOUTHWEST"), "MAIN ST SW"),
        (("NORTH", "STREET"), "NORTH ST"),
        (("ST", "JOHN", "ST"), "ST JOHN ST"),
        (("PARK",), "PARK"),
        (("PARK", "AVENUE", "SOUTH"), "PARK AVE S"),
        (("AVENUE", "B"), "AVENUE B"),
        (("NORTH", "BROADWAY"), "N BROADWAY"),
    ],
)
def test_thoroughfare_context(tokens: tuple[str, ...], text: str) -> None:
    parsed = parse_thoroughfare(tokens, RULES)
    assert parsed is not None and parsed.text() == text


def test_unit_parsing() -> None:
    assert parse_unit(("APARTMENT", "4B"), RULES).text() == "APT 4B"  # type: ignore[union-attr]
    assert parse_unit(("#", "7"), RULES).text() == "# 7"  # type: ignore[union-attr]
    assert parse_unit(("PENTHOUSE",), RULES).text() == "PH"  # type: ignore[union-attr]
    assert parse_unit(("4B",), RULES) is None
    assert parse_unit(("APT", "4", "5"), RULES) is None


def test_distinct_units_are_distinct(processor: AddressProcessor) -> None:
    a = processor.validate(us("123 Main St Apt 4")).standardized
    b = processor.validate(us("123 Main St Apt 5")).standardized
    c = processor.validate(us("123 Main St Ste 4")).standardized
    assert a is not None and b is not None and c is not None
    assert len({a.sub_premise, b.sub_premise, c.sub_premise}) == 3


def test_components_exposed(processor: AddressProcessor) -> None:
    std = processor.validate(
        us("123 North Main Street Northwest Apt 4B", postal_code="191031234")
    ).standardized
    assert std is not None
    assert std.premise == "123"
    assert std.thoroughfare == "N MAIN ST NW"
    assert std.sub_premise == "APT 4B"
    assert std.component("pre_directional") == "N"
    assert std.component("street_name") == "MAIN"
    assert std.component("street_suffix") == "ST"
    assert std.component("post_directional") == "NW"
    assert std.component("unit_designator") == "APT"
    assert std.component("unit_identifier") == "4B"
    assert std.component("zip5") == "19103"
    assert std.component("zip4") == "1234"
    assert std.component("admin_area_category") == "state"


def test_zip_plus4_never_invented(processor: AddressProcessor) -> None:
    std = processor.validate(us("1 Main St", postal_code="19103")).standardized
    assert std is not None and std.postal_code == "19103" and std.component("zip4") is None


def test_unparsed_line_preserved_not_guessed(processor: AddressProcessor) -> None:
    result = processor.validate(us("Building Seven, Rear Lot"))
    assert result.status is OperationStatus.PARTIAL
    assert result.validation_status is ValidationStatus.AMBIGUOUS
    assert result.standardized is not None
    assert result.standardized.address_type is AddressType.UNKNOWN
    assert result.standardized.premise is None


def test_too_many_tokens_bounded(processor: AddressProcessor) -> None:
    result = processor.validate(us("1 " + " ".join(["A"] * 40) + " ST"))
    assert "US.LINE.TOO_MANY_TOKENS" in result.rule_ids
    assert result.validation_status is ValidationStatus.AMBIGUOUS


def test_city_state_zip_not_inferred(processor: AddressProcessor) -> None:
    result = processor.validate(
        us("1 Main St", locality=None, administrative_area=None, postal_code="19103")
    )
    std = result.standardized
    assert std is not None and std.locality is None and std.administrative_area is None
    assert result.validation_status is ValidationStatus.INVALID


def test_rules_tables_loaded() -> None:
    assert RULES.suffixes["STREET"] == "ST"
    assert RULES.suffixes["MDW"] == "MDW"
    assert RULES.directionals["SOUTHWEST"] == "SW"
    assert RULES.units["SUITE"] == "STE"
    assert "APT" in RULES.units_requiring_identifier
    assert "REAR" not in RULES.units_requiring_identifier
    assert RULES.states["PENNSYLVANIA"] == ("PA", "state")
    assert RULES.states["DC"] == ("DC", "federal_district")
    assert RULES.states["PR"] == ("PR", "territory")
    assert RULES.states["PW"] == ("PW", "freely_associated_state")
    assert RULES.states["AE"] == ("AE", "military")
    assert len({v for v in RULES.states.values()}) == 62


def test_parsers_return_none_for_empty_token_sequences() -> None:
    """Every segment parser is safe on an empty sequence (no IndexError), even when called directly."""
    rules = load_rules()
    assert parse_street((), rules) is None
    assert special_format(()) is None
    assert parse_unit((), rules) is None
    assert parse_thoroughfare((), rules) is None
    assert parse_premise(()) is None
    assert parse_po_box(()) is None
    assert parse_street(("123", "MAIN", "ST"), rules) is not None  # guard does not change behaviour
