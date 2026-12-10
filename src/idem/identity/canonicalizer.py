"""Versioned canonical serialization for opaque tokens (schema version ``1``).

The authenticated payload is a sequence of fields, each encoded as::

    present:  <decimal byte length> ":" <UTF-8 bytes> ","     e.g. 5:ab cd,
    absent:   "~"

Field order: ``"idem.token"``, schema version, token type, namespace, then the
type-specific fields below (fixed count per type, so decoding is unambiguous).

=================  ==============================================================
customer           customer_id
source_record      source_namespace, source_record_id
address            country_code, address_type, premise, thoroughfare, sub_premise,
                   post_box, dependent_locality, locality, administrative_area,
                   postal_code
entity_address     organization_name, then the ten address fields
=================  ==============================================================

Identifiers: NFC only, case-sensitive, never trimmed. Empty values,
leading/trailing whitespace and control/line-separator characters are rejected.
See docs/token-spec.md.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from idem._version import CANONICAL_SCHEMA_VERSION
from idem.contracts.result import AddressResult, OrganizationNameResult
from idem.errors import CanonicalizationError, ConfigurationError, InputTypeError

SCHEME = "idem.token"
MAX_IDENTIFIER_LENGTH = 256
_NAMESPACE = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,126}[a-z0-9])?", re.ASCII)
_REJECTED_CATEGORIES = frozenset({"Cc", "Zl", "Zp"})


class TokenType(StrEnum):
    CUSTOMER = "customer"
    SOURCE_RECORD = "source_record"
    ADDRESS = "address"
    ENTITY_ADDRESS = "entity_address"


ADDRESS_FIELDS = (
    "country_code",
    "address_type",
    "premise",
    "thoroughfare",
    "sub_premise",
    "post_box",
    "dependent_locality",
    "locality",
    "administrative_area",
    "postal_code",
)


def validate_namespace(namespace: object) -> str:
    """Namespaces are lower-case ASCII ``[a-z0-9._-]``, 1-128 chars, e.g. ``stripe.customer``."""
    if not isinstance(namespace, str) or not _NAMESPACE.fullmatch(namespace):
        raise ConfigurationError(
            "namespace must be 1-128 lower-case ASCII letters, digits, '.', '_' or '-', "
            "starting and ending with a letter or digit"
        )
    return namespace


def canonical_identifier(
    value: object, *, field: str, max_length: int = MAX_IDENTIFIER_LENGTH
) -> str:
    if not isinstance(value, str):
        raise InputTypeError(f"{field} must be str, got {type(value).__name__}")
    text = unicodedata.normalize("NFC", value)
    if not text:
        raise CanonicalizationError(f"{field} is empty")
    if text != text.strip():
        raise CanonicalizationError(f"{field} has leading or trailing whitespace")
    if any(unicodedata.category(ch) in _REJECTED_CATEGORIES for ch in text):
        raise CanonicalizationError(f"{field} contains control or line-separator characters")
    if len(text) > max_length:
        raise CanonicalizationError(f"{field} exceeds {max_length} code points")
    return text


def _encode(value: str | None) -> bytes:
    if value is None:
        return b"~"
    data = value.encode("utf-8")
    return str(len(data)).encode("ascii") + b":" + data + b","


@dataclass(frozen=True, slots=True, repr=False)
class CanonicalPayload:
    token_type: TokenType
    namespace: str
    fields: tuple[str | None, ...]
    schema_version: str = CANONICAL_SCHEMA_VERSION

    def to_bytes(self) -> bytes:
        parts = (SCHEME, self.schema_version, self.token_type.value, self.namespace, *self.fields)
        return b"".join(_encode(p) for p in parts)

    def __repr__(self) -> str:
        return (
            f"CanonicalPayload(token_type={self.token_type.value!r}, namespace={self.namespace!r}, "
            f"schema_version={self.schema_version!r}, field_count={len(self.fields)})"
        )


def customer_payload(namespace: str, customer_id: str) -> CanonicalPayload:
    return CanonicalPayload(
        TokenType.CUSTOMER,
        validate_namespace(namespace),
        (canonical_identifier(customer_id, field="customer_id"),),
    )


def source_record_payload(
    namespace: str, source_namespace: str, source_record_id: str
) -> CanonicalPayload:
    return CanonicalPayload(
        TokenType.SOURCE_RECORD,
        validate_namespace(namespace),
        (
            canonical_identifier(source_namespace, field="source_namespace"),
            canonical_identifier(source_record_id, field="source_record_id"),
        ),
    )


def address_fields(result: AddressResult) -> tuple[str | None, ...]:
    if not isinstance(result, AddressResult):
        raise InputTypeError("address must be an AddressResult")
    if not result.is_canonicalizable or result.standardized is None:
        raise CanonicalizationError("address is not canonicalizable (requires SUCCESS and VALID)")
    std = result.standardized
    return tuple(
        std.address_type.value if name == "address_type" else getattr(std, name)
        for name in ADDRESS_FIELDS
    )


def address_payload(namespace: str, result: AddressResult) -> CanonicalPayload:
    return CanonicalPayload(
        TokenType.ADDRESS, validate_namespace(namespace), address_fields(result)
    )


def entity_address_payload(
    namespace: str, organization: OrganizationNameResult, result: AddressResult
) -> CanonicalPayload:
    if not isinstance(organization, OrganizationNameResult):
        raise InputTypeError("organization must be an OrganizationNameResult")
    if organization.value is None:
        raise CanonicalizationError("organization name is not usable")
    return CanonicalPayload(
        TokenType.ENTITY_ADDRESS,
        validate_namespace(namespace),
        (organization.value, *address_fields(result)),
    )
