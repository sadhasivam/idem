"""Cross-release compatibility: unchanged input must produce unchanged payload bytes and tokens.

``token_vectors_schema1.json`` was recorded once (tools/gen_token_vectors.py) and is never edited.
Every vector is recomputed here through the public API on every Python version in CI. A failure
means canonical schema "1" output changed, which is a breaking change: keep the old behaviour, or
introduce a new schema / token policy version with its own frozen vector file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from idem import AddressProcessor, Tokenizer
from idem.contracts import Address
from idem.identity.canonicalizer import (
    address_payload,
    customer_payload,
    entity_address_payload,
    source_record_payload,
)
from idem.organization import normalize_organization_name

DATA: dict[str, Any] = json.loads(
    (Path(__file__).parent / "token_vectors_schema1.json").read_text(encoding="utf-8")
)
VECTORS: list[dict[str, Any]] = DATA["vectors"]
KEY = bytes.fromhex(DATA["key_hex"])
PROCESSOR = AddressProcessor()


def _address(spec: dict[str, Any]) -> Address:
    fields = dict(spec)
    return Address(address_lines=tuple(fields.pop("address_lines", ())), **fields)


def recompute(v: dict[str, Any]) -> tuple[bytes, str]:
    ns, inp = v["namespace"], v["input"]
    tok = Tokenizer(key=KEY, key_version="compat", namespace=ns)
    kind = v["kind"]
    if kind == "customer":
        return customer_payload(ns, inp["customer_id"]).to_bytes(), tok.customer(
            inp["customer_id"]
        ).value
    if kind == "source_record":
        src, rid = inp["source_namespace"], inp["source_record_id"]
        return source_record_payload(ns, src, rid).to_bytes(), tok.source_record(src, rid).value
    result = PROCESSOR.validate(_address(inp["address"]))
    if kind == "address":
        return address_payload(ns, result).to_bytes(), tok.address(result).value
    if kind == "entity_address":
        org = normalize_organization_name(inp["organization_name"])
        return (
            entity_address_payload(ns, org, result).to_bytes(),
            tok.entity_address(org, result).value,
        )
    raise AssertionError(f"unknown vector kind {kind}")


def test_vector_file_shape() -> None:
    assert DATA["canonical_schema"] == "1"
    assert bytes(range(32)) == KEY
    ids = [v["id"] for v in VECTORS]
    assert len(ids) == len(set(ids))
    kinds = {v["kind"] for v in VECTORS}
    assert kinds == {"customer", "source_record", "address", "entity_address"}
    assert sum(v["kind"] == "address" for v in VECTORS) >= 40


@pytest.mark.parametrize("vector", VECTORS, ids=[v["id"] for v in VECTORS])
def test_unchanged_input_produces_unchanged_token_bytes(vector: dict[str, Any]) -> None:
    payload, token = recompute(vector)
    assert payload == vector["payload"].encode("utf-8"), "canonical payload bytes changed"
    assert token == vector["token"], "token changed for unchanged input"


def test_frozen_vectors_agree_with_v01_known_answers() -> None:
    by_id = {v["id"]: v for v in VECTORS}
    assert (
        by_id["customer-00"]["token"] == "yAr08Bxtouyz"
    )  # 0.1.0 KAT (tests/unit/test_tokenizer.py)
    # NFC: precomposed and decomposed forms of the same identifier share one token.
    assert by_id["customer-03"]["token"] == by_id["customer-04"]["token"]
    # Namespace separation is frozen too.
    assert by_id["customer-00"]["token"] != by_id["customer-08"]["token"]
