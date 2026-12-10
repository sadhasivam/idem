"""Replace the built-in US provider with another implementation (here a trivial wrapper)."""

from __future__ import annotations

from idem import AddressProcessor, ProviderRegistry
from idem.address import NormalizationOutcome, StandardizationOutcome, ValidationOutcome
from idem.address.providers.us import UnitedStatesProvider
from idem.contracts import Address, StandardizedAddress
from idem.evidence import Issue


class InHouseProvider:
    """Delegates to the built-in provider; a real one could call a local engine."""

    country_code = "US"
    provider_id = "inhouse.us"
    provider_version = "1.0.0"

    def __init__(self) -> None:
        self._inner = UnitedStatesProvider()
        self.rules_version = "inhouse+" + self._inner.rules_version

    def normalize(self, address: Address) -> NormalizationOutcome:
        return self._inner.normalize(address)

    def standardize(self, address: Address) -> StandardizationOutcome:
        return self._inner.standardize(address)

    def validate(
        self, standardized: StandardizedAddress, issues: tuple[Issue, ...]
    ) -> ValidationOutcome:
        return self._inner.validate(standardized, issues)


processor = AddressProcessor(ProviderRegistry.default().with_provider(InHouseProvider()))
result = processor.validate(
    Address(
        address_lines=("1 Main St",),
        locality="Philadelphia",
        administrative_area="PA",
        postal_code="19103",
        country_code="US",
    )
)
print(result.versions.provider_id, result.versions.rules_version, result.validation_status.value)
