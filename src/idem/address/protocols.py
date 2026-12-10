"""Provider protocol. Any object with this shape can be registered for a country.

Providers receive an address that has already been sanitized and whose
``country_code`` equals the provider's ``country_code``. They must be
deterministic, side-effect free, offline, and must not raise for expected
data-quality problems (report issues instead).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from idem.contracts.address import Address, StandardizedAddress
from idem.contracts.result import ValidationStatus
from idem.evidence import Issue


@dataclass(frozen=True, slots=True)
class NormalizationOutcome:
    address: Address
    issues: tuple[Issue, ...] = ()


@dataclass(frozen=True, slots=True)
class StandardizationOutcome:
    standardized: StandardizedAddress
    issues: tuple[Issue, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidationOutcome:
    status: ValidationStatus
    issues: tuple[Issue, ...] = ()


class AddressProvider(Protocol):
    @property
    def country_code(self) -> str: ...

    @property
    def provider_id(self) -> str: ...

    @property
    def provider_version(self) -> str: ...

    @property
    def rules_version(self) -> str: ...

    def normalize(self, address: Address) -> NormalizationOutcome:
        """Lexical normalization (case, safe punctuation) without parsing or abbreviation."""
        ...

    def standardize(self, address: Address) -> StandardizationOutcome:
        """Parse and standardize. WARNING/ERROR issues mean some text was preserved."""
        ...

    def validate(
        self, standardized: StandardizedAddress, issues: tuple[Issue, ...]
    ) -> ValidationOutcome:
        """Structural validation of a standardized address and its standardization issues."""
        ...
