"""Keyed opaque tokens: HMAC-SHA-256 -> URL-safe Base64 -> first 12 characters.

* 12 Base64URL characters = 72 bits; case-sensitive alphabet ``A-Z a-z 0-9 - _``;
  no padding, no prefix.
* The caller supplies the secret key (>= 32 bytes) and its version label.
  IDEM never stores, logs, derives or fetches keys.
* Tokens are pseudonymous: not anonymous, not verified identities, not proof
  of a match, and not guaranteed unique. Callers must detect collisions where
  uniqueness is required and must never merge records on a token collision.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re

from idem.contracts.result import AddressResult, OrganizationNameResult, Token
from idem.errors import ConfigurationError, KeyPolicyError
from idem.identity.canonicalizer import (
    CanonicalPayload,
    address_payload,
    customer_payload,
    entity_address_payload,
    source_record_payload,
    validate_namespace,
)

MIN_KEY_BYTES = 32
TOKEN_LENGTH = 12
_KEY_VERSION = re.compile(r"[A-Za-z0-9._-]{1,64}", re.ASCII)


def encode_token(digest: bytes) -> str:
    return base64.urlsafe_b64encode(digest)[:TOKEN_LENGTH].decode("ascii")


class Tokenizer:
    """Generates tokens for one namespace with one key.

    Separate partners and purposes by namespace (and preferably by key).
    ``repr`` never shows the key.
    """

    __slots__ = ("_key", "_key_version", "_namespace")

    def __init__(self, *, key: bytes, key_version: str, namespace: str) -> None:
        if not isinstance(key, (bytes, bytearray)):
            raise KeyPolicyError("key must be bytes (encode text keys explicitly)")
        if len(key) < MIN_KEY_BYTES:
            raise KeyPolicyError(f"key must be at least {MIN_KEY_BYTES} bytes")
        if not isinstance(key_version, str) or not _KEY_VERSION.fullmatch(key_version):
            raise ConfigurationError(
                "key_version must be 1-64 ASCII letters, digits, '.', '_' or '-'"
            )
        self._key = bytes(key)
        self._key_version = key_version
        self._namespace = validate_namespace(namespace)

    @property
    def namespace(self) -> str:
        return self._namespace

    @property
    def key_version(self) -> str:
        return self._key_version

    def tokenize(self, payload: CanonicalPayload) -> Token:
        if not isinstance(payload, CanonicalPayload):
            raise ConfigurationError("payload must be a CanonicalPayload")
        if payload.namespace != self._namespace:
            raise ConfigurationError("payload namespace does not match the tokenizer namespace")
        digest = hmac.new(self._key, payload.to_bytes(), hashlib.sha256).digest()
        return Token(
            value=encode_token(digest),
            token_type=payload.token_type.value,
            namespace=self._namespace,
            key_version=self._key_version,
            schema_version=payload.schema_version,
        )

    def customer(self, customer_id: str) -> Token:
        """Standalone customer token; no address processing involved."""
        return self.tokenize(customer_payload(self._namespace, customer_id))

    def source_record(self, source_namespace: str, source_record_id: str) -> Token:
        return self.tokenize(
            source_record_payload(self._namespace, source_namespace, source_record_id)
        )

    def address(self, result: AddressResult) -> Token:
        """Requires a SUCCESS + VALID :class:`AddressResult`."""
        return self.tokenize(address_payload(self._namespace, result))

    def entity_address(self, organization: OrganizationNameResult, address: AddressResult) -> Token:
        return self.tokenize(entity_address_payload(self._namespace, organization, address))

    def __repr__(self) -> str:
        return f"Tokenizer(namespace={self._namespace!r}, key_version={self._key_version!r})"

    def __reduce__(self) -> str | tuple[object, ...]:
        raise TypeError(
            "Tokenizer holds a secret key and cannot be pickled; construct it where it is used"
        )
