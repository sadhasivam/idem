"""Provider contract: replacement via a test double, unsupported countries."""

from __future__ import annotations

from dataclasses import replace

import pytest

from idem import AddressProcessor, ProviderRegistry
from idem.address import NormalizationOutcome, StandardizationOutcome, ValidationOutcome
from idem.address.providers.us import UnitedStatesProvider
from idem.contracts import (
    Address,
    AddressType,
    OperationStatus,
    StandardizedAddress,
    ValidationStatus,
)
from idem.errors import ConfigurationError
from idem.evidence import Issue
from tests.conftest import us


class FakeProvider:
    """Test double standing in for an in-house or commercial engine."""

    def __init__(self, country_code: str = "US") -> None:
        self.country_code = country_code
        self.provider_id = "test.fake"
        self.provider_version = "9.9.9"
        self.rules_version = "fake-rules"
        self.seen: list[Address] = []

    def normalize(self, address: Address) -> NormalizationOutcome:
        return NormalizationOutcome(address)

    def standardize(self, address: Address) -> StandardizationOutcome:
        self.seen.append(address)
        return StandardizationOutcome(
            StandardizedAddress(
                country_code=self.country_code,
                address_type=AddressType.STREET,
                delivery_lines=("FAKE",),
                premise="1",
                thoroughfare="FAKE",
                locality="FAKE",
                administrative_area="FA",
                postal_code="00000",
            )
        )

    def validate(
        self, standardized: StandardizedAddress, issues: tuple[Issue, ...]
    ) -> ValidationOutcome:
        return ValidationOutcome(ValidationStatus.VALID)


def test_us_provider_replaced_by_double() -> None:
    fake = FakeProvider()
    proc = AddressProcessor(ProviderRegistry.default().with_provider(fake))
    result = proc.validate(us(" 1  Main St "))
    assert result.standardized is not None and result.standardized.delivery_lines == ("FAKE",)
    assert result.versions.provider_id == "test.fake"
    assert result.versions.rules_version == "fake-rules"
    # Providers receive sanitized input with the resolved country.
    assert fake.seen[0].address_lines == ("1 Main St",)
    assert fake.seen[0].country_code == "US"


def test_additional_country_provider() -> None:
    proc = AddressProcessor(ProviderRegistry.default().with_provider(FakeProvider("CA")))
    assert proc.registry.countries == ("CA", "US")
    assert proc.validate(us("1 Main St", country_code="CA")).status is OperationStatus.SUCCESS


def test_default_registry_untouched_by_replacement() -> None:
    ProviderRegistry.default().with_provider(FakeProvider())
    assert AddressProcessor().validate(us("1 Main St")).versions.provider_id == "idem.us"


def test_registry_rejects_bad_providers() -> None:
    with pytest.raises(ConfigurationError):
        ProviderRegistry([FakeProvider("us")])
    with pytest.raises(ConfigurationError):
        ProviderRegistry([FakeProvider(), FakeProvider()])


def test_without_removes_country() -> None:
    proc = AddressProcessor(ProviderRegistry.default().without("US"))
    assert proc.validate(us("1 Main St")).status is OperationStatus.UNSUPPORTED_COUNTRY


@pytest.mark.parametrize("country", ["CA", "GB", "DE", "FR", "MX", "PR", "JP", "ZZ"])
def test_non_us_inputs_never_get_us_rules(country: str) -> None:
    result = AddressProcessor().validate(
        Address(
            address_lines=("123 North Main Street Apartment 4",),
            locality="X",
            postal_code="12345",
            country_code=country,
        )
    )
    assert result.status is OperationStatus.UNSUPPORTED_COUNTRY
    assert result.standardized is None
    assert result.validation_status is ValidationStatus.NOT_PERFORMED
    assert result.versions.provider_id is None


def test_us_provider_satisfies_contract_shape() -> None:
    provider = UnitedStatesProvider()
    sanitized = replace(us("1 Main St"), country_code="US")
    outcome = provider.standardize(sanitized)
    assert outcome.standardized.country_code == "US"
    assert provider.validate(outcome.standardized, outcome.issues).status is ValidationStatus.VALID
    assert provider.normalize(sanitized).address.address_lines == ("1 MAIN ST",)
