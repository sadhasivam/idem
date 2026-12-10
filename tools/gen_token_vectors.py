"""Record cross-release token compatibility vectors (development tool).

    python tools/gen_token_vectors.py            # writes tests/compat/token_vectors_schema1.json

The file freezes, for canonical schema "1", the exact payload bytes and token for a synthetic
corpus covering every token type. It is written once; ``tests/compat/test_token_compat.py``
recomputes every vector with the current code. Refuses to overwrite an existing file: a change
to these values is a breaking change that needs a new canonical schema / token policy version
(record a new ``token_vectors_schema<N>.json``) instead of editing the old one.

All inputs are synthetic. The key is the public test vector bytes 0x00..0x1f, not a secret.
"""

from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path
from typing import Any

from idem import AddressProcessor, Tokenizer, __version__
from idem.address.registry import ProviderRegistry
from idem.contracts import Address
from idem.identity.canonicalizer import (
    address_payload,
    customer_payload,
    entity_address_payload,
    source_record_payload,
)
from idem.organization import normalize_organization_name

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "compat" / "token_vectors_schema1.json"
TEST_KEY = bytes(range(32))
GOLDEN_DEFAULTS = {
    "locality": "Philadelphia",
    "administrative_area": "PA",
    "postal_code": "19103",
    "country_code": "US",
}

CUSTOMERS = [
    ("stripe.customer", "C00123"),
    ("stripe.customer", "0042"),
    ("stripe.customer", "00"),
    ("stripe.customer", "é"),  # precomposed é
    ("stripe.customer", "é"),  # decomposed; NFC makes it equal to the previous vector
    ("stripe.customer", "Ünïcödé-ID"),
    ("stripe.customer", "a,1:b"),
    ("stripe.customer", "9" * 256),
    ("partner-a.customer", "C00123"),
]
SOURCE_RECORDS = [
    ("dnb.phase2", "fedex.shipper", "0042"),
    ("dnb.phase2", "fedex.recipient", "0042"),
    ("dnb.phase2", "crm", "C-001"),
    ("dnb.phase2", "a,1:b", "c"),
    ("dnb.phase2", "a", "b,1:c"),
]
ORGANIZATIONS = [
    "Acme, Inc.",
    "Société Générale S.A.",
    "O'Brien & Sons LLC",
    "  Beta   Corp  ",
    "Saint John Hardware",
]


def address_from(spec: dict[str, Any]) -> Address:
    fields = dict(spec)
    return Address(address_lines=tuple(fields.pop("address_lines", ())), **fields)


def golden_address_inputs() -> list[tuple[str, dict[str, Any]]]:
    cases = json.loads((ROOT / "tests" / "golden" / "us" / "cases.json").read_text("utf-8"))
    out = []
    for case in cases["cases"]:
        spec = {**GOLDEN_DEFAULTS, **case["input"]}
        out.append((case["id"], spec))
    return out


def vector(
    kind: str, vid: str, namespace: str, inputs: dict[str, Any], payload: Any
) -> dict[str, Any]:
    token = Tokenizer(key=TEST_KEY, key_version="compat", namespace=namespace).tokenize(payload)
    return {
        "id": vid,
        "kind": kind,
        "namespace": namespace,
        "input": inputs,
        "payload": payload.to_bytes().decode("utf-8"),
        "token": token.value,
    }


def build() -> dict[str, Any]:
    processor = AddressProcessor()
    vectors = []
    for i, (ns, cid) in enumerate(CUSTOMERS):
        vectors.append(
            vector(
                "customer", f"customer-{i:02d}", ns, {"customer_id": cid}, customer_payload(ns, cid)
            )
        )
    for i, (ns, src, rid) in enumerate(SOURCE_RECORDS):
        vectors.append(
            vector(
                "source_record",
                f"source-record-{i:02d}",
                ns,
                {"source_namespace": src, "source_record_id": rid},
                source_record_payload(ns, src, rid),
            )
        )
    tokenizable = []
    for cid, spec in golden_address_inputs():
        result = processor.validate(address_from(spec))
        if result.status.name != "SUCCESS" or result.validation_status.name != "VALID":
            continue  # only SUCCESS + VALID results are tokenizable by design
        payload = address_payload("dnb.phase2", result)
        tokenizable.append((cid, spec, result))
        vectors.append(
            vector("address", f"address-{cid}", "dnb.phase2", {"address": spec}, payload)
        )
    for i, name in enumerate(ORGANIZATIONS):
        cid, spec, result = tokenizable[i % len(tokenizable)]
        org = normalize_organization_name(name)
        vectors.append(
            vector(
                "entity_address",
                f"entity-address-{i:02d}",
                "dnb.phase2",
                {"organization_name": name, "address": spec},
                entity_address_payload("dnb.phase2", org, result),
            )
        )
    us = ProviderRegistry.default().get("US")
    return {
        "description": "Frozen cross-release token vectors for canonical schema 1. Synthetic inputs; "
        "key = bytes 0x00..0x1f (public test vector). Never edit: a difference is a "
        "breaking change requiring a new schema/policy version.",
        "canonical_schema": "1",
        "recorded_with": {
            "idem": __version__,
            "us_rules": getattr(us, "rules_version", None),
            "unicode": unicodedata.unidata_version,
        },
        "key_hex": TEST_KEY.hex(),
        "vectors": vectors,
    }


def main() -> int:
    if OUT.exists():
        print(
            f"{OUT.relative_to(ROOT)} exists; refusing to overwrite frozen vectors", file=sys.stderr
        )
        return 1
    data = build()
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(data['vectors'])} vectors to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
