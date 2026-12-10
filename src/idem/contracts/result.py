"""Result contracts and status semantics.

Operation status (what the operation achieved):

* ``SUCCESS`` - every supplied component was processed by a supported rule.
* ``PARTIAL`` - an output was produced, but some components were preserved
  unprocessed (unsupported format, unrecognized text, invalid value) or an
  optional output was skipped. Issues explain which.
* ``FAILED`` - no usable output (empty input, input limit exceeded, missing country).
* ``UNSUPPORTED_COUNTRY`` - no provider is registered for the country. No US
  rules are applied.

Validation status (structural checks only, never existence):
``VALID``, ``INVALID`` (any ERROR issue), ``AMBIGUOUS`` (any WARNING issue, no
ERROR) or ``NOT_PERFORMED``.

Verification status is always ``NOT_PERFORMED`` in 0.1: IDEM does not check
that an address exists or is deliverable.

There are no confidence scores.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from idem.contracts.address import Address, StandardizedAddress
from idem.contracts.entity import AddressRole
from idem.evidence import Issue


class OperationStatus(StrEnum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    UNSUPPORTED_COUNTRY = "UNSUPPORTED_COUNTRY"


class ValidationStatus(StrEnum):
    VALID = "VALID"
    INVALID = "INVALID"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_PERFORMED = "NOT_PERFORMED"


class VerificationStatus(StrEnum):
    NOT_PERFORMED = "NOT_PERFORMED"


@dataclass(frozen=True, slots=True)
class Versions:
    sdk: str
    provider_id: str | None = None
    provider_version: str | None = None
    rules_version: str | None = None
    canonicalization: str | None = None


def _rule_ids(issues: tuple[Issue, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(i.rule_id for i in issues))


@dataclass(frozen=True, slots=True, repr=False)
class AddressTextResult:
    """Result of ``sanitize`` or ``normalize``: an :class:`Address` of the same shape."""

    status: OperationStatus
    address: Address | None
    issues: tuple[Issue, ...]
    versions: Versions
    correlation_id: str | None = None

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return _rule_ids(self.issues)

    def __repr__(self) -> str:
        return f"AddressTextResult(status={self.status.value!r}, rule_ids={self.rule_ids!r})"


@dataclass(frozen=True, slots=True, repr=False)
class AddressResult:
    status: OperationStatus
    validation_status: ValidationStatus
    standardized: StandardizedAddress | None
    issues: tuple[Issue, ...]
    versions: Versions
    verification_status: VerificationStatus = VerificationStatus.NOT_PERFORMED
    correlation_id: str | None = None

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return _rule_ids(self.issues)

    @property
    def is_canonicalizable(self) -> bool:
        """True only for ``SUCCESS`` + ``VALID``: the precondition for address tokens."""
        return (
            self.status is OperationStatus.SUCCESS
            and self.validation_status is ValidationStatus.VALID
            and self.standardized is not None
        )

    def __repr__(self) -> str:
        return (
            f"AddressResult(status={self.status.value!r}, "
            f"validation_status={self.validation_status.value!r}, "
            f"verification_status={self.verification_status.value!r}, rule_ids={self.rule_ids!r})"
        )


@dataclass(frozen=True, slots=True, repr=False)
class OrganizationNameResult:
    status: OperationStatus
    value: str | None
    issues: tuple[Issue, ...]
    normalizer_version: str
    policy: str

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return _rule_ids(self.issues)

    def __repr__(self) -> str:
        return (
            f"OrganizationNameResult(status={self.status.value!r}, policy={self.policy!r}, "
            f"rule_ids={self.rule_ids!r})"
        )


@dataclass(frozen=True, slots=True)
class Token:
    """A pseudonymous opaque token. ``str(token)`` returns the 12-character value.

    Store ``key_version``, ``namespace``, ``token_type`` and ``schema_version`` in
    caller-owned metadata; they are not embedded in the value.
    """

    value: str
    token_type: str
    namespace: str
    key_version: str
    schema_version: str

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True, repr=False)
class PreparedEntity:
    status: OperationStatus
    address: AddressResult | None
    organization_name: OrganizationNameResult | None
    tokens: tuple[Token, ...]
    issues: tuple[Issue, ...]
    source_namespace: str | None = None
    source_record_id: str | None = None
    address_role: AddressRole | None = None
    correlation_id: str | None = None

    def token(self, token_type: str) -> Token | None:
        for item in self.tokens:
            if item.token_type == token_type:
                return item
        return None

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return _rule_ids(self.issues)

    def __repr__(self) -> str:
        return (
            f"PreparedEntity(status={self.status.value!r}, "
            f"tokens={tuple(t.token_type for t in self.tokens)!r}, rule_ids={self.rule_ids!r})"
        )
