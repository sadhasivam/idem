"""Unsupported countries are reported explicitly; US rules are never applied."""

from __future__ import annotations

from idem import AddressProcessor
from idem.contracts import Address

result = AddressProcessor().validate(
    Address(
        address_lines=("10 Downing Street",),
        locality="London",
        postal_code="SW1A 2AA",
        country_code="GB",
    )
)
print(result.status.value, result.validation_status.value, result.standardized, result.rule_ids)

missing = AddressProcessor().validate(Address(address_lines=("1 Main St",), locality="X"))
print(missing.status.value, missing.rule_ids)
