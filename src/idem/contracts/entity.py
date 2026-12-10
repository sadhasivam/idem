"""Entity input contract.

Representative D&B use cases (all expressible with this contract):

* Known shipper: ``source_namespace``/``source_record_id`` + ``organization_name`` +
  entity (registered) address, role ``ENTITY``.
* Known shipper with shipment address: same, role ``SHIPMENT_ORIGIN``.
* Known recipient: identifier + name + received address, role ``RECEIVED``.
* Unknown recipient: source record identifier, **no** organization name, received address.

The address role is metadata; it is never part of address identity. IDEM does
not invent an organization for unknown recipients and does not treat a shared
address as evidence of shared business identity.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from idem.contracts._checks import optional_str, present_fields
from idem.contracts.address import Address
from idem.errors import InputTypeError, InputValueError


class AddressRole(StrEnum):
    ENTITY = "entity"
    SHIPMENT_ORIGIN = "shipment_origin"
    RECEIVED = "received"


@dataclass(frozen=True, slots=True, repr=False)
class EntityRecord:
    address: Address | None = None
    organization_name: str | None = None
    source_namespace: str | None = None
    source_record_id: str | None = None
    address_role: AddressRole | None = None
    correlation_id: str | None = None

    def __post_init__(self) -> None:
        if self.address is not None and not isinstance(self.address, Address):
            raise InputTypeError("EntityRecord.address must be Address or None")
        for name in ("organization_name", "source_namespace", "source_record_id", "correlation_id"):
            optional_str("EntityRecord", name, getattr(self, name))
        if self.address_role is not None and not isinstance(self.address_role, AddressRole):
            raise InputTypeError("EntityRecord.address_role must be AddressRole or None")
        if (self.source_record_id is None) != (self.source_namespace is None):
            raise InputValueError(
                "EntityRecord.source_record_id and source_namespace must be supplied together"
            )

    def __repr__(self) -> str:
        present = present_fields(
            self,
            (
                "address",
                "organization_name",
                "source_namespace",
                "source_record_id",
                "correlation_id",
            ),
        )
        role = self.address_role.value if self.address_role else None
        return f"EntityRecord(address_role={role!r}, present={present!r})"
