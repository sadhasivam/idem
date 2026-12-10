"""Opaque token tests: known answers, format, determinism, separation, key policy."""

from __future__ import annotations

import base64
import hashlib
import hmac
import pickle
import re

import pytest

from idem import AddressProcessor, Tokenizer
from idem.errors import CanonicalizationError, ConfigurationError, KeyPolicyError
from idem.identity import TOKEN_LENGTH, customer_payload
from idem.organization import normalize_organization_name
from tests.conftest import OTHER_KEY, TEST_KEY, us

ALPHABET = re.compile(r"[A-Za-z0-9_-]{12}")


def reference_token(key: bytes, payload: bytes) -> str:
    """Independent reference: RFC 2104 HMAC-SHA-256, RFC 4648 section 5 Base64URL, 12 chars."""
    digest = hmac.new(key, payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii")[:12]


def test_hmac_primitive_rfc4231_case_2() -> None:
    """Sanity-check the standard library primitive against RFC 4231 test case 2."""
    digest = hmac.new(b"Jefe", b"what do ya want for nothing?", hashlib.sha256).hexdigest()
    assert digest == "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"


def test_customer_known_answer() -> None:
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="stripe.customer")
    payload = b"10:idem.token,1:1,8:customer,15:stripe.customer,6:C00123,"
    assert tok.customer("C00123").value == reference_token(TEST_KEY, payload)
    assert tok.customer("C00123").value == KNOWN["customer_C00123"]
    assert tok.customer("0042").value == KNOWN["customer_0042"]


def test_source_record_known_answer() -> None:
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="dnb.phase2")
    payload = b"10:idem.token,1:1,13:source_record,10:dnb.phase2,13:fedex.shipper,4:0042,"
    value = tok.source_record("fedex.shipper", "0042").value
    assert value == reference_token(TEST_KEY, payload) == KNOWN["source_record_0042"]


def test_address_known_answer(processor: AddressProcessor) -> None:
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="dnb.phase2")
    result = processor.validate(us("123 North Main Street, Apartment 4B"))
    payload = (
        b"10:idem.token,1:1,7:address,10:dnb.phase2,"
        b"2:US,6:STREET,3:123,9:N MAIN ST,6:APT 4B,~~12:PHILADELPHIA,2:PA,5:19103,"
    )
    assert (
        tok.address(result).value == reference_token(TEST_KEY, payload) == KNOWN["address_example"]
    )


def test_format(tokenizer: Tokenizer) -> None:
    for i in range(200):
        value = tokenizer.customer(f"C{i:05d}").value
        assert len(value) == TOKEN_LENGTH == 12
        assert ALPHABET.fullmatch(value)
        assert "=" not in value


def test_token_metadata(tokenizer: Tokenizer) -> None:
    token = tokenizer.customer("C1")
    assert token.token_type == "customer"
    assert token.namespace == "test.idem"
    assert token.key_version == "test-1"
    assert token.schema_version == "1"
    assert str(token) == token.value


def test_deterministic(tokenizer: Tokenizer) -> None:
    again = Tokenizer(key=TEST_KEY, key_version="test-1", namespace="test.idem")
    assert tokenizer.customer("C1") == again.customer("C1")


def test_key_separation() -> None:
    a = Tokenizer(key=TEST_KEY, key_version="1", namespace="ns").customer("C1")
    b = Tokenizer(key=OTHER_KEY, key_version="1", namespace="ns").customer("C1")
    assert a.value != b.value


def test_key_version_label_not_in_payload() -> None:
    a = Tokenizer(key=TEST_KEY, key_version="1", namespace="ns").customer("C1")
    b = Tokenizer(key=TEST_KEY, key_version="2", namespace="ns").customer("C1")
    assert a.value == b.value and a.key_version != b.key_version


def test_namespace_separation() -> None:
    a = Tokenizer(key=TEST_KEY, key_version="1", namespace="stripe.customer").customer("C1")
    b = Tokenizer(key=TEST_KEY, key_version="1", namespace="partner2.customer").customer("C1")
    assert a.value != b.value


def test_token_type_separation(tokenizer: Tokenizer) -> None:
    """Same identifier text as customer vs source record yields different tokens."""
    customer = tokenizer.customer("0042")
    record = tokenizer.source_record("0042", "0042")
    assert customer.value != record.value


def test_leading_zeros_matter(tokenizer: Tokenizer) -> None:
    assert tokenizer.customer("0042").value != tokenizer.customer("42").value


def test_rejects_ambiguous_identifiers(tokenizer: Tokenizer) -> None:
    for bad in ("", " C1", "C1 "):
        with pytest.raises(CanonicalizationError):
            tokenizer.customer(bad)


@pytest.mark.parametrize("key", [b"", b"x" * 31, bytearray(16)])
def test_short_keys_rejected(key: bytes) -> None:
    with pytest.raises(KeyPolicyError):
        Tokenizer(key=key, key_version="1", namespace="ns")


def test_text_key_rejected() -> None:
    with pytest.raises(KeyPolicyError):
        Tokenizer(key="x" * 64, key_version="1", namespace="ns")  # type: ignore[arg-type]


def test_bytearray_key_copied() -> None:
    key = bytearray(TEST_KEY)
    tok = Tokenizer(key=key, key_version="1", namespace="ns")
    before = tok.customer("C1").value
    key[0] ^= 0xFF
    assert tok.customer("C1").value == before


@pytest.mark.parametrize("version", ["", "a b", "x" * 65, None])
def test_key_version_validated(version: object) -> None:
    with pytest.raises(ConfigurationError):
        Tokenizer(key=TEST_KEY, key_version=version, namespace="ns")  # type: ignore[arg-type]


def test_payload_namespace_must_match(tokenizer: Tokenizer) -> None:
    with pytest.raises(ConfigurationError):
        tokenizer.tokenize(customer_payload("other.ns", "C1"))


def test_repr_and_pickle_do_not_expose_key(tokenizer: Tokenizer) -> None:
    assert TEST_KEY.hex() not in repr(tokenizer)
    assert repr(TEST_KEY) not in repr(tokenizer)
    with pytest.raises(TypeError):
        pickle.dumps(tokenizer)


def test_customer_token_needs_no_address_processing(monkeypatch: pytest.MonkeyPatch) -> None:
    import idem.address.processor as processor_module

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("address processing must not run")

    monkeypatch.setattr(processor_module.AddressProcessor, "validate", boom)
    Tokenizer(key=TEST_KEY, key_version="1", namespace="stripe.customer").customer("C1")


def test_entity_address_differs_from_address(
    processor: AddressProcessor, tokenizer: Tokenizer
) -> None:
    result = processor.validate(us("1 Main St"))
    org = normalize_organization_name("Acme")
    assert tokenizer.entity_address(org, result).value != tokenizer.address(result).value


def test_shared_address_different_names(processor: AddressProcessor, tokenizer: Tokenizer) -> None:
    result = processor.validate(us("1 Main St"))
    a = tokenizer.entity_address(normalize_organization_name("Acme"), result)
    b = tokenizer.entity_address(normalize_organization_name("Globex"), result)
    assert a.value != b.value


def test_equivalent_representations_same_token(
    processor: AddressProcessor, tokenizer: Tokenizer
) -> None:
    a = processor.validate(
        us("123 North Main Street, Apartment 4B", administrative_area="Pennsylvania")
    )
    b = processor.validate(us("123 N. Main St.", "Apt 4B", administrative_area="pa"))
    c = processor.validate(us(premise="123", thoroughfare="N Main St", sub_premise="APT 4B"))
    assert tokenizer.address(a) == tokenizer.address(b) == tokenizer.address(c)


def test_unit_difference_changes_token(processor: AddressProcessor, tokenizer: Tokenizer) -> None:
    a = processor.validate(us("123 Main St Apt 4"))
    b = processor.validate(us("123 Main St Apt 5"))
    assert tokenizer.address(a) != tokenizer.address(b)


# Known-answer vectors (TEST_KEY = bytes 0x00..0x1f), computed with reference_token()
# over the hand-written payloads above. Changing any value is a breaking change to
# canonical schema version 1 and requires a new token policy version.
KNOWN = {
    "customer_C00123": "yAr08Bxtouyz",
    "customer_0042": "P_4FZnuPvtmG",
    "source_record_0042": "gw8XigLeECQ_",
    "address_example": "IIhbzdGQLjfb",
}
