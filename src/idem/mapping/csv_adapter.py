"""Streaming CSV adapter (standard library ``csv``). Constant memory per row."""

from __future__ import annotations

import csv
import os
from collections.abc import Iterator
from typing import IO

from idem.errors import ConfigurationError, MappingError
from idem.mapping.attributes import AttributeMapping, MappedRow

_EXTRA = "\x00idem_extra_columns"


def read_csv(
    source: str | os.PathLike[str] | IO[str],
    mapping: AttributeMapping,
    *,
    encoding: str = "utf-8-sig",
    delimiter: str = ",",
) -> Iterator[MappedRow]:
    """Yield one :class:`MappedRow` per data row (index 0 = first data row).

    Raises :class:`ConfigurationError` before yielding if the header has duplicate
    column names or lacks a mapped column. Rows with more values than the header
    produce a per-row :class:`MappingError`; rows with fewer values map the missing
    columns as absent.
    """
    if isinstance(source, (str, os.PathLike)):
        with open(source, encoding=encoding, newline="") as handle:
            yield from _read(handle, mapping, delimiter)
    else:
        yield from _read(source, mapping, delimiter)


def _read(handle: IO[str], mapping: AttributeMapping, delimiter: str) -> Iterator[MappedRow]:
    reader = csv.DictReader(handle, delimiter=delimiter, restkey=_EXTRA, restval=None)
    header = reader.fieldnames or []
    if len(header) != len(set(header)):
        raise ConfigurationError("CSV header contains duplicate column names")
    missing = [name for name in mapping.source_fields() if name not in header]
    if missing:
        raise ConfigurationError(f"CSV header lacks mapped columns: {sorted(missing)!r}")
    for index, row in enumerate(reader):
        if _EXTRA in row:
            yield MappedRow(
                index, None, MappingError("row has more values than the header", row_index=index)
            )
            continue
        try:
            yield MappedRow(index, mapping.map(row, row_index=index), None)
        except MappingError as exc:
            yield MappedRow(index, None, exc)
