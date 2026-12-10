"""Shared fixtures. All data is synthetic. TEST_KEY is a public test vector, not a secret."""

from __future__ import annotations

import pytest

from idem import AddressProcessor, Tokenizer
from idem.contracts import Address

TEST_KEY = bytes(range(32))
OTHER_KEY = bytes(range(1, 33))


def us(*lines: str, **fields: str | None) -> Address:
    base: dict[str, str | None] = {
        "locality": "Philadelphia",
        "administrative_area": "PA",
        "postal_code": "19103",
        "country_code": "US",
    }
    base.update(fields)
    return Address(address_lines=lines, **base)


@pytest.fixture
def processor() -> AddressProcessor:
    return AddressProcessor()


@pytest.fixture
def tokenizer() -> Tokenizer:
    return Tokenizer(key=TEST_KEY, key_version="test-1", namespace="test.idem")
