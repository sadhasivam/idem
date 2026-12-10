"""Typed attribute mapping from source fields to :class:`~idem.contracts.EntityRecord`.

Rules:

* Supported rows: ``collections.abc.Mapping`` and dataclass instances (read via
  declared fields only - arbitrary objects are not inspected with ``vars``).
* Values must be ``str`` or ``None``. Other types raise :class:`MappingError`;
  IDEM never stringifies (``1234`` vs ``"01234"`` would lose leading zeros).
* A mapped field missing from a row raises :class:`MappingError`.
* With ``empty_as_missing`` (default, suited to CSV) ``""`` becomes absent.
* ``source_namespace`` and ``country_code_default`` are literal values chosen by
  the caller, not source fields. Missing source identifiers are never replaced
  by row numbers; ``MappedRow.index`` is execution-local lineage only.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass

from idem.contracts.address import Address
from idem.contracts.entity import AddressRole, EntityRecord
from idem.errors import ConfigurationError, IdemError, MappingError

_ADDRESS_FIELDS = (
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


@dataclass(frozen=True, slots=True)
class AttributeMapping:
    """Each attribute names the *source* field that feeds the canonical field."""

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
    organization_name: str | None = None
    source_record_id: str | None = None
    correlation_id: str | None = None
    #: Literal source namespace (e.g. ``"fedex.shipper"``), required with ``source_record_id``.
    source_namespace: str | None = None
    #: Literal country applied only when the row has no country value (explicit policy).
    country_code_default: str | None = None
    address_role: AddressRole | None = None
    empty_as_missing: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "address_lines", tuple(self.address_lines))
        if (self.source_record_id is None) != (self.source_namespace is None):
            raise ConfigurationError(
                "source_record_id and source_namespace must be configured together"
            )
        names = self.source_fields()
        if len(names) != len(set(names)):
            raise ConfigurationError("a source field may be mapped to only one canonical field")

    def source_fields(self) -> tuple[str, ...]:
        names: list[str] = list(self.address_lines)
        for name in (*_ADDRESS_FIELDS, "organization_name", "source_record_id", "correlation_id"):
            value = getattr(self, name)
            if value is not None:
                names.append(value)
        return tuple(names)

    def map(self, row: object, *, row_index: int | None = None) -> EntityRecord:
        get = _getter(row, row_index)

        def value(source: str | None) -> str | None:
            if source is None:
                return None
            raw = get(source)
            if raw is None:
                return None
            if not isinstance(raw, str):
                raise MappingError(
                    f"unsupported value type {type(raw).__name__}; expected str or None",
                    field=source,
                    row_index=row_index,
                )
            if self.empty_as_missing and raw == "":
                return None
            return raw

        lines = tuple(v for v in (value(s) for s in self.address_lines) if v is not None)
        address_values = {name: value(getattr(self, name)) for name in _ADDRESS_FIELDS}
        if address_values["country_code"] is None and self.country_code_default is not None:
            has_address = bool(lines) or any(
                v is not None
                for k, v in address_values.items()
                if k not in ("country_code", "language", "script")
            )
            if has_address:
                address_values["country_code"] = self.country_code_default
        address = None
        if lines or any(v is not None for v in address_values.values()):
            address = Address(address_lines=lines, **address_values)
        record_id = value(self.source_record_id)
        try:
            return EntityRecord(
                address=address,
                organization_name=value(self.organization_name),
                source_namespace=self.source_namespace if record_id is not None else None,
                source_record_id=record_id,
                address_role=self.address_role,
                correlation_id=value(self.correlation_id),
            )
        except IdemError as exc:
            raise MappingError(str(exc), row_index=row_index) from None


def _getter(row: object, row_index: int | None) -> Callable[[str], object]:
    if isinstance(row, Mapping):

        def get_mapping(name: str) -> object:
            if name not in row:
                raise MappingError("source field missing from row", field=name, row_index=row_index)
            return row[name]

        return get_mapping
    if dataclasses.is_dataclass(row) and not isinstance(row, type):
        declared = {f.name for f in dataclasses.fields(row)}

        def get_dataclass(name: str) -> object:
            if name not in declared:
                raise MappingError(
                    "source field missing from dataclass", field=name, row_index=row_index
                )
            return getattr(row, name)

        return get_dataclass
    raise MappingError(f"unsupported row type {type(row).__name__}", row_index=row_index)


@dataclass(frozen=True, slots=True)
class MappedRow:
    """Outcome for one source row: exactly one of ``record`` / ``error`` is set."""

    index: int
    record: EntityRecord | None
    error: MappingError | None


def map_rows(
    rows: Iterable[object], mapping: AttributeMapping, *, start: int = 0
) -> Iterator[MappedRow]:
    """Lazily map rows in order, isolating per-row mapping errors."""
    for index, row in enumerate(rows, start=start):
        try:
            yield MappedRow(index, mapping.map(row, row_index=index), None)
        except MappingError as exc:
            yield MappedRow(index, None, exc)
