from __future__ import annotations

import pytest

from idem import AddressProcessor
from idem.errors import CanonicalizationError, ConfigurationError, InputTypeError
from idem.identity import (
    TokenType,
    address_payload,
    canonical_identifier,
    customer_payload,
    entity_address_payload,
    source_record_payload,
    validate_namespace,
)
from idem.organization import normalize_organization_name
from tests.conftest import us


def test_customer_payload_exact_bytes() -> None:
    payload = customer_payload("stripe.customer", "C00123")
    assert payload.to_bytes() == b"10:idem.token,1:1,8:customer,15:stripe.customer,6:C00123,"


def test_source_record_payload_exact_bytes() -> None:
    payload = source_record_payload("dnb.phase2", "fedex.shipper", "0042")
    assert payload.to_bytes() == (
        b"10:idem.token,1:1,13:source_record,10:dnb.phase2,13:fedex.shipper,4:0042,"
    )


def test_utf8_length_is_bytes_not_code_points() -> None:
    payload = customer_payload("ns", "é")
    assert payload.to_bytes().endswith(b"2:\xc3\xa9,")


def test_address_payload_null_semantics(processor: AddressProcessor) -> None:
    result = processor.validate(us("123 North Main Street, Apartment 4B"))
    payload = address_payload("dnb.phase2", result)
    assert payload.token_type is TokenType.ADDRESS
    assert payload.to_bytes() == (
        b"10:idem.token,1:1,7:address,10:dnb.phase2,"
        b"2:US,6:STREET,3:123,9:N MAIN ST,6:APT 4B,~~12:PHILADELPHIA,2:PA,5:19103,"
    )


def test_entity_address_payload_prefixes_name(processor: AddressProcessor) -> None:
    result = processor.validate(us("1 Main St"))
    org = normalize_organization_name("Acme, Inc.")
    data = entity_address_payload("dnb.phase2", org, result).to_bytes()
    assert data.startswith(b"10:idem.token,1:1,14:entity_address,10:dnb.phase2,8:ACME INC,2:US,")


def test_no_delimiter_ambiguity() -> None:
    a = source_record_payload("ns", "a,1:b", "c").to_bytes()
    b = source_record_payload("ns", "a", "b,1:c").to_bytes()
    assert a != b


@pytest.mark.parametrize("value", ["0042", "00", "C-001", "abc DEF", "é"])
def test_identifier_preserved(value: str) -> None:
    assert canonical_identifier(value, field="x") == value


def test_identifier_nfc_applied() -> None:
    assert canonical_identifier("é", field="x") == "é"


def test_identifier_case_sensitive() -> None:
    assert (
        customer_payload("ns", "c00123").to_bytes() != customer_payload("ns", "C00123").to_bytes()
    )


@pytest.mark.parametrize("value", ["", " C1", "C1 ", "C\n1", "C\x001", "C 1", " C1"])
def test_identifier_rejected(value: str) -> None:
    with pytest.raises(CanonicalizationError) as info:
        canonical_identifier(value, field="customer_id")
    assert value.strip() == "" or value.strip() not in str(info.value)


def test_identifier_too_long() -> None:
    with pytest.raises(CanonicalizationError):
        canonical_identifier("x" * 257, field="x")


def test_identifier_must_be_str() -> None:
    with pytest.raises(InputTypeError):
        canonical_identifier(123, field="customer_id")


@pytest.mark.parametrize("ns", ["stripe.customer", "dnb.phase2", "a", "a_b-c.d"])
def test_namespace_valid(ns: str) -> None:
    assert validate_namespace(ns) == ns


@pytest.mark.parametrize("ns", ["", "Stripe", "stripe.", ".x", "a b", "x" * 129, "nsé"])
def test_namespace_invalid(ns: str) -> None:
    with pytest.raises(ConfigurationError):
        validate_namespace(ns)


def test_non_canonicalizable_address_rejected(processor: AddressProcessor) -> None:
    for address in (
        us("RR 2 Box 1"),
        us("1 Main St", postal_code="1"),
        us("1 Rue X", country_code="FR"),
    ):
        with pytest.raises(CanonicalizationError):
            address_payload("ns", processor.validate(address))


def test_standardize_only_result_not_canonicalizable(processor: AddressProcessor) -> None:
    with pytest.raises(CanonicalizationError):
        address_payload("ns", processor.standardize(us("1 Main St")))


def test_payload_repr_hides_values() -> None:
    assert "C00123" not in repr(customer_payload("ns", "C00123"))
