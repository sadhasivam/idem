from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import pytest

from idem.contracts import AddressRole
from idem.errors import ConfigurationError, MappingError
from idem.mapping import AttributeMapping, map_rows, read_csv

MAPPING = AttributeMapping(
    address_lines=("addr1", "addr2"),
    locality="city",
    administrative_area="state",
    postal_code="zip",
    country_code="country",
    organization_name="name",
    source_record_id="id",
    source_namespace="fedex.shipper",
    country_code_default="US",
    address_role=AddressRole.ENTITY,
)

ROW = {
    "addr1": "1 Main St",
    "addr2": "",
    "city": "Philadelphia",
    "state": "PA",
    "zip": "01234",
    "country": "",
    "name": "Acme",
    "id": "0007",
}


def test_map_mapping_row() -> None:
    record = MAPPING.map(ROW)
    assert record.address is not None
    assert record.address.address_lines == ("1 Main St",)
    assert record.address.postal_code == "01234"
    assert record.address.country_code == "US"
    assert record.source_record_id == "0007"
    assert record.source_namespace == "fedex.shipper"
    assert record.address_role is AddressRole.ENTITY


def test_missing_name_is_valid() -> None:
    record = MAPPING.map({**ROW, "name": ""})
    assert record.organization_name is None


def test_missing_id_not_replaced_by_row_number() -> None:
    record = MAPPING.map({**ROW, "id": ""})
    assert record.source_record_id is None and record.source_namespace is None


def test_non_string_values_rejected() -> None:
    with pytest.raises(MappingError) as info:
        MAPPING.map({**ROW, "zip": 1234})
    assert info.value.field == "zip"
    assert "1234" not in str(info.value)


def test_missing_field_rejected() -> None:
    row = dict(ROW)
    del row["city"]
    with pytest.raises(MappingError):
        MAPPING.map(row)


def test_dataclass_rows() -> None:
    @dataclass
    class Src:
        addr1: str
        addr2: str | None
        city: str
        state: str
        zip: str
        country: str | None
        name: str | None
        id: str

    record = MAPPING.map(Src("1 Main St", None, "Phila", "PA", "19103", "US", None, "1"))
    assert record.address is not None and record.address.locality == "Phila"


def test_arbitrary_objects_not_inspected() -> None:
    class Obj:
        addr1 = "x"

    with pytest.raises(MappingError):
        MAPPING.map(Obj())


def test_map_rows_isolates_errors() -> None:
    out = list(map_rows([ROW, {**ROW, "zip": 5}, ROW], MAPPING))
    assert [o.index for o in out] == [0, 1, 2]
    assert out[1].record is None and out[1].error is not None
    assert out[0].record is not None and out[2].record is not None


def test_mapping_configuration_errors() -> None:
    with pytest.raises(ConfigurationError):
        AttributeMapping(source_record_id="id")
    with pytest.raises(ConfigurationError):
        AttributeMapping(locality="x", postal_code="x")


CSV = (
    "addr1,addr2,city,state,zip,country,name,id\n"
    "1 Main St,,Philadelphia,PA,01234,US,Acme,0007\n"
    "2 Main St,Apt 4,Philadelphia,PA,19103,,,0008\n"
    "3 Main St,,Philadelphia,PA,19103,US,X,9,EXTRA\n"
)


def test_csv_streaming() -> None:
    rows = list(read_csv(io.StringIO(CSV), MAPPING))
    assert len(rows) == 3
    first = rows[0].record
    assert first is not None and first.address is not None and first.address.postal_code == "01234"
    assert first.source_record_id == "0007"
    second = rows[1].record
    assert second is not None and second.organization_name is None
    assert second.address is not None and second.address.address_lines == ("2 Main St", "Apt 4")
    assert rows[2].error is not None and rows[2].record is None


def test_csv_file_path_with_bom(tmp_path: Path) -> None:
    path = tmp_path / "in.csv"
    path.write_text("﻿" + CSV, encoding="utf-8")
    assert list(read_csv(path, MAPPING))[0].record is not None


def test_csv_duplicate_header_rejected() -> None:
    with pytest.raises(ConfigurationError):
        list(
            read_csv(
                io.StringIO("id,id\n1,2\n"),
                AttributeMapping(source_record_id="id", source_namespace="s"),
            )
        )


def test_csv_missing_mapped_column_rejected() -> None:
    with pytest.raises(ConfigurationError):
        list(read_csv(io.StringIO("a\n1\n"), MAPPING))
