"""Map arbitrary source rows (mappings, dataclasses, CSV) to canonical records."""

from idem.mapping.attributes import AttributeMapping, MappedRow, map_rows
from idem.mapping.csv_adapter import read_csv

__all__ = ["AttributeMapping", "MappedRow", "map_rows", "read_csv"]
