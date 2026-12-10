"""Composed preparation: D&B use cases, batch semantics, token policies."""

from __future__ import annotations

import pytest

from idem import DuplicatePolicy, EntityPreparer, PreparationPolicy, Tokenizer
from idem.contracts import AddressRole, EntityRecord, OperationStatus
from idem.errors import ConfigurationError, InputTypeError
from idem.identity import TokenType
from tests.conftest import TEST_KEY, us

ALL = frozenset({TokenType.SOURCE_RECORD, TokenType.ADDRESS, TokenType.ENTITY_ADDRESS})


@pytest.fixture
def preparer() -> EntityPreparer:
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="dnb.phase2")
    return EntityPreparer(tokenizer=tok, policy=PreparationPolicy(tokens=ALL))


def shipper(
    role: AddressRole = AddressRole.ENTITY, line: str = "500 Market Street Suite 200"
) -> EntityRecord:
    return EntityRecord(
        address=us(line),
        organization_name="Acme Widgets, Inc.",
        source_namespace="fedex.shipper",
        source_record_id="000123",
        address_role=role,
        correlation_id="run-1:7",
    )


def test_known_shipper_entity_address(preparer: EntityPreparer) -> None:
    result = preparer.prepare(shipper())
    assert result.status is OperationStatus.SUCCESS
    assert {t.token_type for t in result.tokens} == {"source_record", "address", "entity_address"}
    assert (
        result.organization_name is not None
        and result.organization_name.value == "ACME WIDGETS INC"
    )
    assert (
        result.address is not None and result.address.verification_status.value == "NOT_PERFORMED"
    )
    assert result.source_record_id == "000123"
    assert result.correlation_id == "run-1:7"
    assert result.address_role is AddressRole.ENTITY


def test_role_is_not_part_of_identity(preparer: EntityPreparer) -> None:
    a = preparer.prepare(shipper(AddressRole.ENTITY))
    b = preparer.prepare(shipper(AddressRole.SHIPMENT_ORIGIN))
    assert a.tokens == b.tokens


def test_known_shipper_shipment_address_differs(preparer: EntityPreparer) -> None:
    a = preparer.prepare(shipper(AddressRole.ENTITY))
    b = preparer.prepare(shipper(AddressRole.SHIPMENT_ORIGIN, line="9 Dock Rd"))
    assert a.token("source_record") == b.token("source_record")
    assert a.token("address") != b.token("address")


def test_known_recipient(preparer: EntityPreparer) -> None:
    record = EntityRecord(
        address=us(
            "77 Harbor Rd", locality="Portland", administrative_area="ME", postal_code="04101"
        ),
        organization_name="Globex Corporation",
        source_namespace="fedex.recipient",
        source_record_id="R-9",
        address_role=AddressRole.RECEIVED,
    )
    assert preparer.prepare(record).status is OperationStatus.SUCCESS


def test_unknown_recipient_no_invented_organization(preparer: EntityPreparer) -> None:
    record = EntityRecord(
        address=us(
            "77 Harbor Rd", locality="Portland", administrative_area="ME", postal_code="04101"
        ),
        source_namespace="fedex.shipment",
        source_record_id="S-0001",
        address_role=AddressRole.RECEIVED,
    )
    result = preparer.prepare(record)
    assert result.status is OperationStatus.SUCCESS
    assert result.organization_name is None
    assert result.token("entity_address") is None
    assert result.token("address") is not None and result.token("source_record") is not None
    assert "PREP.ENTITY_ADDRESS_TOKEN_SKIPPED_NO_NAME" in result.rule_ids


def test_shared_address_does_not_merge_organizations(preparer: EntityPreparer) -> None:
    a = preparer.prepare(shipper())
    other = EntityRecord(
        address=us("500 Market Street Suite 200"),
        organization_name="Initech LLC",
        source_namespace="fedex.shipper",
        source_record_id="000999",
    )
    b = preparer.prepare(other)
    assert a.token("address") == b.token("address")
    assert a.token("entity_address") != b.token("entity_address")


def test_ambiguous_address_skips_address_tokens(preparer: EntityPreparer) -> None:
    record = EntityRecord(
        address=us("RR 2 Box 5"),
        organization_name="Acme",
        source_namespace="s",
        source_record_id="1",
    )
    result = preparer.prepare(record)
    assert result.status is OperationStatus.PARTIAL
    assert result.token("address") is None and result.token("entity_address") is None
    assert result.token("source_record") is not None
    assert "PREP.ADDRESS_TOKEN_SKIPPED" in result.rule_ids


def test_unsupported_country_record(preparer: EntityPreparer) -> None:
    record = EntityRecord(
        address=us("1 Rue X", country_code="FR", administrative_area=None),
        source_namespace="s",
        source_record_id="1",
    )
    result = preparer.prepare(record)
    assert (
        result.address is not None and result.address.status is OperationStatus.UNSUPPORTED_COUNTRY
    )
    assert result.status is OperationStatus.PARTIAL
    assert result.token("source_record") is not None


def test_empty_record_failed(preparer: EntityPreparer) -> None:
    result = preparer.prepare(EntityRecord())
    assert result.status is OperationStatus.FAILED and result.rule_ids == ("PREP.NO_CONTENT",)


def test_bad_source_identifier_reported(preparer: EntityPreparer) -> None:
    result = preparer.prepare(
        EntityRecord(organization_name="Acme", source_namespace="s", source_record_id=" 1")
    )
    assert "PREP.SOURCE_RECORD_TOKEN_SKIPPED" in result.rule_ids
    assert result.status is OperationStatus.PARTIAL


def test_no_tokens_without_policy() -> None:
    result = EntityPreparer().prepare(shipper())
    assert result.tokens == () and result.status is OperationStatus.SUCCESS


def test_configuration_errors() -> None:
    with pytest.raises(ConfigurationError):
        EntityPreparer(policy=PreparationPolicy(tokens=frozenset({TokenType.ADDRESS})))
    with pytest.raises(ConfigurationError):
        PreparationPolicy(tokens=frozenset({TokenType.CUSTOMER}))


def test_batch_equivalent_and_ordered(preparer: EntityPreparer) -> None:
    records = [shipper(), EntityRecord(), shipper(line="RR 1 Box 2")]
    assert list(preparer.prepare_batch(records)) == [preparer.prepare(r) for r in records]


def test_batch_is_lazy(preparer: EntityPreparer) -> None:
    def gen():  # type: ignore[no-untyped-def]
        yield shipper()
        raise AssertionError("consumed too far")

    iterator = preparer.prepare_batch(gen())
    assert next(iterator).status is OperationStatus.SUCCESS


def test_batch_isolates_errors(preparer: EntityPreparer) -> None:
    results = list(preparer.prepare_batch([shipper(), "not a record", shipper()]))  # type: ignore[list-item]
    assert [r.status for r in results] == [
        OperationStatus.SUCCESS,
        OperationStatus.FAILED,
        OperationStatus.SUCCESS,
    ]
    assert results[1].rule_ids == ("PREP.RECORD_ERROR",)
    assert "InputTypeError" in results[1].issues[0].message


def test_batch_fail_fast(preparer: EntityPreparer) -> None:
    with pytest.raises(InputTypeError):
        list(preparer.prepare_batch([shipper(), "bad"], fail_fast=True))  # type: ignore[list-item]


def test_duplicate_policies(preparer: EntityPreparer) -> None:
    records = [shipper(), shipper()]
    ignored = list(preparer.prepare_batch(records))
    assert all(r.status is OperationStatus.SUCCESS for r in ignored)
    flagged = list(preparer.prepare_batch(records, duplicates=DuplicatePolicy.FLAG))
    assert (
        flagged[1].status is OperationStatus.PARTIAL
        and "PREP.DUPLICATE_SOURCE_ID" in flagged[1].rule_ids
    )
    assert flagged[1].tokens == flagged[0].tokens
    rejected = list(preparer.prepare_batch(records, duplicates=DuplicatePolicy.REJECT))
    assert rejected[1].status is OperationStatus.FAILED and rejected[1].tokens == ()


def test_zero_identifier_is_not_missing(preparer: EntityPreparer) -> None:
    result = preparer.prepare(
        EntityRecord(organization_name="A", source_namespace="s", source_record_id="0")
    )
    assert result.token("source_record") is not None
