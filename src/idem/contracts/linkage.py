"""Record contracts for comparison, blocking, matching and resolution (0.3).

A :class:`RecordKey` is a stable, source-qualified identifier supplied by the
caller (never a row number). Field values are ``str`` or ``None`` (missing).
``repr`` never shows field values.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType

from idem.errors import InputTypeError, InputValueError


@dataclass(frozen=True, slots=True, order=True)
class RecordKey:
    source: str
    record_id: str

    def __post_init__(self) -> None:
        for name in ("source", "record_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise InputValueError(f"RecordKey.{name} must be a non-empty str")

    def __str__(self) -> str:
        return f"{self.source}:{self.record_id}"


@dataclass(frozen=True, slots=True, repr=False)
class Record:
    key: RecordKey
    fields: Mapping[str, str | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.key, RecordKey):
            raise InputTypeError("Record.key must be a RecordKey")
        clean: dict[str, str | None] = {}
        for name, value in dict(self.fields).items():
            if not isinstance(name, str):
                raise InputTypeError("Record field names must be str")
            if value is not None and not isinstance(value, str):
                raise InputTypeError(f"Record field {name!r} must be str or None")
            clean[name] = value
        object.__setattr__(self, "fields", MappingProxyType(clean))

    def get(self, name: str) -> str | None:
        """Field value, with empty/whitespace-only strings treated as missing (``None``)."""
        value = self.fields.get(name)
        return value if value is not None and value.strip() else None

    def __repr__(self) -> str:
        return f"Record(key={self.key!s}, fields={sorted(self.fields)!r})"


@dataclass(frozen=True, slots=True, order=True)
class CandidatePair:
    """An unordered (dedupe) or left/right (link) pair plus the rules that proposed it."""

    left: RecordKey
    right: RecordKey
    rules: tuple[str, ...] = field(default=(), compare=False)


def make_records(
    rows: Iterable[Mapping[str, object]], *, source: str, id_field: str, fields: Sequence[str]
) -> list[Record]:
    """Build records from mappings. Missing/empty identifiers and duplicate ids raise
    :class:`InputValueError` (duplicates are never overwritten)."""
    out: list[Record] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        record_id = row.get(id_field)
        if not isinstance(record_id, str) or not record_id:
            raise InputValueError(f"row {index}: missing or empty identifier field {id_field!r}")
        if record_id in seen:
            raise InputValueError(f"row {index}: duplicate identifier in source {source!r}")
        seen.add(record_id)
        values: dict[str, str | None] = {}
        for name in fields:
            value = row.get(name)
            if value is not None and not isinstance(value, str):
                raise InputTypeError(f"row {index}: field {name!r} must be str or None")
            values[name] = value
        out.append(Record(RecordKey(source, record_id), values))
    return out
