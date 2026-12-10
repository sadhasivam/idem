"""Global, country-neutral address contracts.

Field names follow UPU S42 / ISO 19160-1 concepts rather than US terminology:

=========================  ===========================================
``premise``                house / building number (US: primary number)
``sub_premise``            unit within a premise (US: secondary unit)
``thoroughfare``           street name including type and directionals
``dependent_locality``     district / neighbourhood / urbanization
``locality``               city / town
``sub_administrative_area``county / district
``administrative_area``    state / province / region
=========================  ===========================================

Semantics:

* ``None`` means *absent*; ``""`` means *supplied but empty* and is reported as such.
* Values are kept as text: leading zeros and Unicode are preserved.
* ``address_lines`` and structured street fields may both be supplied. Providers
  merge them component by component and flag disagreements; they never silently
  override one with the other.
* ``country_code`` must be explicit or supplied by an explicit caller policy.
* ``repr`` lists which fields are present, never their values.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from idem.contracts._checks import optional_str, present_fields, str_tuple

_ADDRESS_TEXT_FIELDS = (
    "premise",
    "sub_premise",
    "thoroughfare",
    "dependent_locality",
    "locality",
    "administrative_area",
    "sub_administrative_area",
    "postal_code",
    "country_code",
    "language",
    "script",
)


@dataclass(frozen=True, slots=True, repr=False)
class Address:
    """Caller-supplied address. Immutable; validated for types only."""

    address_lines: tuple[str, ...] = ()
    premise: str | None = None
    sub_premise: str | None = None
    thoroughfare: str | None = None
    dependent_locality: str | None = None
    locality: str | None = None
    administrative_area: str | None = None
    sub_administrative_area: str | None = None
    postal_code: str | None = None
    country_code: str | None = None
    language: str | None = None
    script: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "address_lines", str_tuple("Address", "address_lines", self.address_lines)
        )
        for name in _ADDRESS_TEXT_FIELDS:
            optional_str("Address", name, getattr(self, name))

    def __repr__(self) -> str:
        present = present_fields(self, ("address_lines", *_ADDRESS_TEXT_FIELDS))
        return f"Address(present={present!r})"


class AddressType(StrEnum):
    STREET = "STREET"
    PO_BOX = "PO_BOX"
    #: Delivery lines could not be parsed into components; preserved as text.
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True, repr=False)
class StandardizedAddress:
    """Provider output. ``components`` holds country-specific parsed parts.

    For the US provider ``components`` may contain ``pre_directional``,
    ``street_name``, ``street_suffix``, ``post_directional``,
    ``unit_designator``, ``unit_identifier``, ``admin_area_category`` and
    ``zip5``/``zip4``.
    """

    country_code: str
    address_type: AddressType
    delivery_lines: tuple[str, ...] = ()
    premise: str | None = None
    thoroughfare: str | None = None
    sub_premise: str | None = None
    post_box: str | None = None
    dependent_locality: str | None = None
    locality: str | None = None
    administrative_area: str | None = None
    sub_administrative_area: str | None = None
    postal_code: str | None = None
    components: tuple[tuple[str, str], ...] = ()

    def component(self, name: str) -> str | None:
        for key, value in self.components:
            if key == name:
                return value
        return None

    def __repr__(self) -> str:
        present = present_fields(
            self,
            (
                "delivery_lines",
                "premise",
                "thoroughfare",
                "sub_premise",
                "post_box",
                "dependent_locality",
                "locality",
                "administrative_area",
                "sub_administrative_area",
                "postal_code",
            ),
        )
        return (
            f"StandardizedAddress(country_code={self.country_code!r}, "
            f"address_type={self.address_type.value!r}, present={present!r})"
        )
