"""Built-in United States address provider (USPS Publication 28 conventions).

Not CASS-certified and not an address verification service.
"""

from __future__ import annotations

from dataclasses import replace

from idem.address.protocols import NormalizationOutcome, StandardizationOutcome, ValidationOutcome
from idem.address.providers.us import lexer, standardizer, validator
from idem.address.providers.us.rules import UsRules, load_rules
from idem.contracts.address import Address, StandardizedAddress
from idem.evidence import Issue, issue
from idem.limits import InputLimits

_TEXT_FIELDS = (
    "premise",
    "sub_premise",
    "thoroughfare",
    "dependent_locality",
    "locality",
    "administrative_area",
    "sub_administrative_area",
)


class UnitedStatesProvider:
    """Conservative US provider. Stateless after construction; safe to share."""

    __slots__ = ("_limits", "_rules")

    country_code = "US"
    provider_id = "idem.us"
    provider_version = "0.1.0"

    def __init__(self, limits: InputLimits | None = None) -> None:
        self._rules: UsRules = load_rules()
        self._limits = limits if limits is not None else InputLimits()

    @property
    def rules_version(self) -> str:
        return f"{self._rules.rules_id}@{self._rules.rules_version}"

    def normalize(self, address: Address) -> NormalizationOutcome:
        issues: list[Issue] = []
        lines = []
        for index, line in enumerate(address.address_lines):
            text, removed = lexer.normalize_line(line)
            if removed:
                issues.append(issue("US.TEXT.PUNCTUATION_REMOVED", f"address_lines[{index}]"))
            if text:
                lines.append(text)
        values: dict[str, str | None] = {}
        for name in _TEXT_FIELDS:
            raw = getattr(address, name)
            if raw is None:
                values[name] = None
                continue
            text, removed = lexer.normalize_text(raw)
            if removed:
                issues.append(issue("US.TEXT.PUNCTUATION_REMOVED", name))
            values[name] = text or None
        return NormalizationOutcome(
            replace(address, address_lines=tuple(lines), **values), tuple(issues)
        )

    def standardize(self, address: Address) -> StandardizationOutcome:
        return standardizer.standardize(address, self._rules, self._limits)

    def validate(
        self, standardized: StandardizedAddress, issues: tuple[Issue, ...]
    ) -> ValidationOutcome:
        return validator.validate(standardized, issues, self._rules)

    def __repr__(self) -> str:
        return f"UnitedStatesProvider(rules_version={self.rules_version!r})"


__all__ = ["UnitedStatesProvider"]
