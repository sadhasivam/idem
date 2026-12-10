from __future__ import annotations

import pytest

from idem.contracts import Address, EntityRecord
from idem.errors import InputTypeError, InputValueError
from idem.evidence import RULES, Severity


def test_address_requires_strings() -> None:
    with pytest.raises(InputTypeError):
        Address(postal_code=19103)  # type: ignore[arg-type]
    with pytest.raises(InputTypeError):
        Address(address_lines="1 Main St")  # type: ignore[arg-type]
    with pytest.raises(InputTypeError):
        Address(address_lines=("1 Main St", 5))  # type: ignore[arg-type]


def test_address_lines_list_converted_to_tuple() -> None:
    address = Address(address_lines=["a", "b"])  # type: ignore[arg-type]
    assert address.address_lines == ("a", "b")
    hash(address)


def test_absent_vs_empty_preserved() -> None:
    assert Address(locality=None).locality is None
    assert Address(locality="").locality == ""


def test_entity_record_identifier_pairing() -> None:
    with pytest.raises(InputValueError):
        EntityRecord(source_record_id="1")
    with pytest.raises(InputValueError):
        EntityRecord(source_namespace="s")
    with pytest.raises(InputTypeError):
        EntityRecord(source_namespace="s", source_record_id=1)  # type: ignore[arg-type]


def test_rule_catalog_well_formed() -> None:
    for rule_id, spec in RULES.items():
        assert rule_id == spec.rule_id
        assert isinstance(spec.severity, Severity)
        assert spec.description and spec.description.endswith(".")
