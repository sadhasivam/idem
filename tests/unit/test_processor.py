from __future__ import annotations

import pytest

import idem
from idem import AddressProcessor, ProviderRegistry
from idem.contracts import Address, OperationStatus, ValidationStatus
from idem.errors import ConfigurationError, InputTypeError
from idem.limits import InputLimits
from tests.conftest import us


def test_sanitize_is_country_neutral_and_keeps_case(processor: AddressProcessor) -> None:
    result = processor.sanitize(Address(address_lines=("  12  Rue\tX ",), country_code="FR"))
    assert result.status is OperationStatus.SUCCESS
    assert result.address is not None
    assert result.address.address_lines == ("12 Rue X",)
    assert result.address.country_code == "FR"


def test_sanitize_drops_empty_lines_and_reports(processor: AddressProcessor) -> None:
    result = processor.sanitize(Address(address_lines=("1 Main St", "   "), country_code="US"))
    assert result.address is not None and result.address.address_lines == ("1 Main St",)
    assert "SANITIZE.EMPTY_FIELD" in result.rule_ids


def test_normalize_does_not_abbreviate(processor: AddressProcessor) -> None:
    result = processor.normalize(us("123 North Main Street., Apt. 4"))
    assert result.address is not None
    assert result.address.address_lines == ("123 NORTH MAIN STREET, APT 4",)
    assert result.versions.provider_id == "idem.us"


def test_standardize_does_not_validate(processor: AddressProcessor) -> None:
    result = processor.standardize(us("123 Main St", postal_code=None))
    assert result.status is OperationStatus.SUCCESS
    assert result.validation_status is ValidationStatus.NOT_PERFORMED


def test_versions_reported(processor: AddressProcessor) -> None:
    result = processor.validate(us("1 Main St"))
    assert result.versions.sdk == idem.__version__
    assert result.versions.provider_id == "idem.us"
    assert result.versions.rules_version == "idem.us.pub28@2024.10-r1"
    assert result.versions.canonicalization == "1"


def test_correlation_id_echoed(processor: AddressProcessor) -> None:
    assert processor.validate(us("1 Main St"), correlation_id="c-1").correlation_id == "c-1"


def test_default_country_is_explicit_policy() -> None:
    proc = AddressProcessor(default_country_code="US")
    result = proc.validate(us("1 Main St", country_code=None))
    assert result.status is OperationStatus.SUCCESS
    assert "ADDR.COUNTRY.DEFAULT_APPLIED" in result.rule_ids


def test_default_country_must_be_valid() -> None:
    with pytest.raises(ConfigurationError):
        AddressProcessor(default_country_code="usa")


def test_field_too_long_is_not_truncated(processor: AddressProcessor) -> None:
    result = processor.validate(us("1 " + "A" * 300 + " St"))
    assert result.status is OperationStatus.FAILED
    assert result.standardized is None
    assert result.rule_ids == ("INPUT.FIELD_TOO_LONG",)


def test_too_many_lines(processor: AddressProcessor) -> None:
    result = processor.validate(us(*["x"] * 7))
    assert result.rule_ids == ("INPUT.TOO_MANY_LINES",)


def test_custom_limits() -> None:
    proc = AddressProcessor(limits=InputLimits(max_field_length=5))
    assert proc.validate(us("123 Main St")).status is OperationStatus.FAILED
    with pytest.raises(ConfigurationError):
        InputLimits(max_field_length=0)


def test_country_only_is_empty(processor: AddressProcessor) -> None:
    result = processor.validate(Address(country_code="US"))
    assert result.status is OperationStatus.FAILED
    assert "ADDR.EMPTY" in result.rule_ids


def test_non_address_rejected(processor: AddressProcessor) -> None:
    with pytest.raises(InputTypeError):
        processor.validate({"address_lines": ["x"]})  # type: ignore[arg-type]


def test_validate_batch_matches_single(processor: AddressProcessor) -> None:
    items = [us("1 Main St"), us("PO Box 1"), us("x", country_code="FR")]
    assert list(processor.validate_batch(items)) == [processor.validate(a) for a in items]


def test_registry_is_per_instance() -> None:
    empty = AddressProcessor(ProviderRegistry())
    assert empty.validate(us("1 Main St")).status is OperationStatus.UNSUPPORTED_COUNTRY
    assert AddressProcessor().validate(us("1 Main St")).status is OperationStatus.SUCCESS
