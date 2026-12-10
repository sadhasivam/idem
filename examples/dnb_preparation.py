"""D&B Phase 2 style composed preparation from a synthetic CSV."""

from __future__ import annotations

import csv
from pathlib import Path

from _key import example_key

from idem import EntityPreparer, PreparationPolicy, Tokenizer
from idem.contracts import AddressRole
from idem.identity import TokenType
from idem.mapping import AttributeMapping, read_csv

DATA = Path(__file__).parent / "data" / "synthetic_dnb_records.csv"
ROLES = {
    "shipper": ("fedex.shipper", AddressRole.ENTITY),
    "shipper_shipment": ("fedex.shipper", AddressRole.SHIPMENT_ORIGIN),
    "recipient": ("fedex.recipient", AddressRole.RECEIVED),
    "unknown_recipient": ("fedex.shipment", AddressRole.RECEIVED),
}


def mapping_for(record_type: str) -> AttributeMapping:
    namespace, role = ROLES[record_type]
    return AttributeMapping(
        address_lines=("street1", "street2"),
        locality="city",
        administrative_area="state",
        postal_code="zip",
        country_code="country",
        organization_name="company",
        source_record_id="record_id",
        source_namespace=namespace,
        address_role=role,
    )


key, key_version = example_key()
preparer = EntityPreparer(
    tokenizer=Tokenizer(key=key, key_version=key_version, namespace="dnb.phase2"),
    policy=PreparationPolicy(
        tokens=frozenset({TokenType.SOURCE_RECORD, TokenType.ADDRESS, TokenType.ENTITY_ADDRESS})
    ),
)

with DATA.open(encoding="utf-8", newline="") as handle:
    types = [row["record_type"] for row in csv.DictReader(handle)]

for record_type in sorted(set(types), key=types.index):
    rows = [
        m
        for m, t in zip(read_csv(DATA, mapping_for(record_type)), types, strict=True)
        if t == record_type
    ]
    records = [m.record for m in rows if m.record is not None]
    for prepared in preparer.prepare_batch(records):
        tokens = {t.token_type: t.value for t in prepared.tokens}
        address_status = prepared.address.status.value if prepared.address else None
        print(
            f"{record_type:18} id={prepared.source_record_id:7} status={prepared.status.value:8} "
            f"address={address_status} tokens={tokens} rules={list(prepared.rule_ids)}"
        )
