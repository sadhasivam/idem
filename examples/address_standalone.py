"""Standalone address API - no key, no tokens."""

from __future__ import annotations

from idem import AddressProcessor
from idem.contracts import Address

processor = AddressProcessor()
address = Address(
    address_lines=("123 North Main Street, Apartment 4B",),
    locality="Philadelphia",
    administrative_area="Pennsylvania",
    postal_code="19103",
    country_code="US",
)

print("sanitize   :", processor.sanitize(address).address.address_lines)  # type: ignore[union-attr]
print("normalize  :", processor.normalize(address).address.address_lines)  # type: ignore[union-attr]
result = processor.validate(address)
std = result.standardized
assert std is not None
print(
    "standardize:",
    "; ".join(
        [
            *std.delivery_lines,
            std.locality or "",
            std.administrative_area or "",
            std.postal_code or "",
        ]
    ),
)
print(
    "status     :",
    result.status.value,
    "| validation:",
    result.validation_status.value,
    "| verification:",
    result.verification_status.value,
)
print("versions   :", result.versions)
