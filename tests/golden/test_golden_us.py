"""Golden regression corpus for the US provider (tests/golden/us/cases.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from idem import AddressProcessor
from idem.contracts import Address

CASES: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "us" / "cases.json").read_text(encoding="utf-8")
)["cases"]

DEFAULTS = {
    "locality": "Philadelphia",
    "administrative_area": "PA",
    "postal_code": "19103",
    "country_code": "US",
}


def build(spec: dict[str, Any]) -> Address:
    fields = {**DEFAULTS, **spec}
    lines = tuple(fields.pop("address_lines", ()))
    return Address(address_lines=lines, **fields)


@pytest.fixture(scope="module")
def proc() -> AddressProcessor:
    return AddressProcessor()


def test_case_ids_unique() -> None:
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_golden(case: dict[str, Any], proc: AddressProcessor) -> None:
    result = proc.validate(build(case["input"]))
    expect = case["expect"]
    if "status" in expect:
        assert result.status.value == expect["status"]
    if "validation" in expect:
        assert result.validation_status.value == expect["validation"]
    assert result.verification_status.value == "NOT_PERFORMED"
    std = result.standardized
    if "type" in expect:
        assert std is not None and std.address_type.value == expect["type"]
    if "delivery_lines" in expect:
        assert std is not None and list(std.delivery_lines) == expect["delivery_lines"]
    for name in ("locality", "administrative_area", "postal_code"):
        if name in expect:
            assert std is not None and getattr(std, name) == expect[name]
    for rule in expect.get("rules", []):
        assert rule in result.rule_ids


SUCCESS_CASES = [c for c in CASES if c["expect"].get("status", "SUCCESS") == "SUCCESS"]


@pytest.mark.parametrize("case", SUCCESS_CASES, ids=[c["id"] for c in SUCCESS_CASES])
def test_idempotent(case: dict[str, Any], proc: AddressProcessor) -> None:
    """Standardizing a standardized address yields the same standardized address."""
    first = proc.validate(build(case["input"]))
    if first.standardized is None or first.status.value != "SUCCESS":
        pytest.skip("not a successful standardization")
    std = first.standardized
    again = proc.validate(
        Address(
            address_lines=std.delivery_lines,
            locality=std.locality,
            administrative_area=std.administrative_area,
            postal_code=std.postal_code,
            country_code=std.country_code,
        )
    )
    assert again.standardized == std
    assert again.validation_status == first.validation_status
