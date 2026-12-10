"""Composed entity preparation: address + organization name + optional tokens.

Use this only when several operations are wanted together; every step is also
available on its own (:class:`~idem.address.AddressProcessor`,
:func:`~idem.organization.normalize_organization_name`,
:class:`~idem.identity.Tokenizer`).

Overall status of a :class:`~idem.contracts.PreparedEntity`:

* ``FAILED``  - the record produced no usable output.
* ``PARTIAL`` - some output, but at least one WARNING/ERROR issue (address not
  SUCCESS/VALID, name unusable, requested token skipped).
* ``SUCCESS`` - all supplied parts processed and all applicable tokens produced.
  Informational skips (e.g. no entity-address token for an unknown recipient
  without a name) do not degrade the status.

Batch semantics (:meth:`EntityPreparer.prepare_batch`): lazy, input order
preserved, one result per input record, results identical to :meth:`prepare`.
With ``fail_fast=False`` an unexpected per-record exception becomes a
``FAILED`` result carrying ``PREP.RECORD_ERROR`` (exception type only, no message).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum

from idem.address.processor import AddressProcessor
from idem.contracts.entity import EntityRecord
from idem.contracts.result import (
    AddressResult,
    OperationStatus,
    OrganizationNameResult,
    PreparedEntity,
    Token,
)
from idem.errors import CanonicalizationError, ConfigurationError, InputTypeError
from idem.evidence import Issue, Severity, issue
from idem.identity.canonicalizer import TokenType
from idem.identity.tokenizer import Tokenizer
from idem.organization.normalizer import OrganizationNamePolicy, normalize_organization_name

_PREPARATION_TOKENS = frozenset(
    {TokenType.SOURCE_RECORD, TokenType.ADDRESS, TokenType.ENTITY_ADDRESS}
)


class DuplicatePolicy(StrEnum):
    #: Do not track identifiers (constant memory).
    IGNORE = "ignore"
    #: Track (source_namespace, source_record_id); flag repeats with a WARNING.
    FLAG = "flag"
    #: Track identifiers; repeats become FAILED results.
    REJECT = "reject"


@dataclass(frozen=True, slots=True)
class PreparationPolicy:
    #: Token purposes to generate. Customer tokens are standalone (use ``Tokenizer.customer``).
    tokens: frozenset[TokenType] = field(default_factory=frozenset)
    organization: OrganizationNamePolicy = field(default_factory=OrganizationNamePolicy)

    def __post_init__(self) -> None:
        tokens = frozenset(self.tokens)
        if any(not isinstance(t, TokenType) for t in tokens):
            raise ConfigurationError("tokens must contain TokenType values")
        if not tokens <= _PREPARATION_TOKENS:
            raise ConfigurationError(
                "EntityPreparer supports source_record, address and entity_address tokens; "
                "use Tokenizer.customer for customer tokens"
            )
        object.__setattr__(self, "tokens", tokens)


class EntityPreparer:
    __slots__ = ("_policy", "_processor", "_tokenizer")

    def __init__(
        self,
        *,
        processor: AddressProcessor | None = None,
        tokenizer: Tokenizer | None = None,
        policy: PreparationPolicy | None = None,
    ) -> None:
        self._processor = processor if processor is not None else AddressProcessor()
        self._policy = policy if policy is not None else PreparationPolicy()
        if self._policy.tokens and tokenizer is None:
            raise ConfigurationError("policy requests tokens but no tokenizer was supplied")
        if tokenizer is not None and not isinstance(tokenizer, Tokenizer):
            raise ConfigurationError("tokenizer must be a Tokenizer")
        self._tokenizer = tokenizer

    # Individual operations -------------------------------------------------

    def prepare_address(self, record: EntityRecord) -> AddressResult | None:
        if record.address is None:
            return None
        return self._processor.validate(record.address, correlation_id=record.correlation_id)

    def prepare_organization_name(self, record: EntityRecord) -> OrganizationNameResult | None:
        if record.organization_name is None:
            return None
        return normalize_organization_name(record.organization_name, self._policy.organization)

    # Composed ----------------------------------------------------------------

    def prepare(self, record: EntityRecord) -> PreparedEntity:
        if not isinstance(record, EntityRecord):
            raise InputTypeError(f"expected EntityRecord, got {type(record).__name__}")
        issues: list[Issue] = []
        if (
            record.address is None
            and record.organization_name is None
            and record.source_record_id is None
        ):
            return self._result(
                record, OperationStatus.FAILED, None, None, (), [issue("PREP.NO_CONTENT")]
            )
        address = self.prepare_address(record)
        organization = self.prepare_organization_name(record)
        tokens = self._tokens(record, address, organization, issues)

        produced = (
            bool(tokens)
            or (address is not None and address.standardized is not None)
            or (organization is not None and organization.value is not None)
        )
        degraded = any(i.severity is not Severity.INFO for i in issues)
        degraded = degraded or (
            address is not None and address.status is not OperationStatus.SUCCESS
        )
        degraded = degraded or (
            organization is not None and organization.status is not OperationStatus.SUCCESS
        )
        if not produced:
            status = OperationStatus.FAILED
        elif degraded:
            status = OperationStatus.PARTIAL
        else:
            status = OperationStatus.SUCCESS
        return self._result(record, status, address, organization, tuple(tokens), issues)

    def prepare_batch(
        self,
        records: Iterable[EntityRecord],
        *,
        fail_fast: bool = False,
        duplicates: DuplicatePolicy = DuplicatePolicy.IGNORE,
    ) -> Iterator[PreparedEntity]:
        """Lazily prepare records in input order.

        Memory is constant for ``DuplicatePolicy.IGNORE``; ``FLAG``/``REJECT`` keep
        one entry per distinct source identifier seen.
        """
        seen: set[tuple[str, str]] = set()
        for record in records:
            try:
                key = None
                if (
                    duplicates is not DuplicatePolicy.IGNORE
                    and isinstance(record, EntityRecord)
                    and record.source_namespace is not None
                    and record.source_record_id is not None
                ):
                    key = (record.source_namespace, record.source_record_id)
                if key is not None and key in seen:
                    if duplicates is DuplicatePolicy.REJECT:
                        yield self._result(
                            record,
                            OperationStatus.FAILED,
                            None,
                            None,
                            (),
                            [issue("PREP.DUPLICATE_SOURCE_ID")],
                        )
                        continue
                    result = self.prepare(record)
                    yield self._with_issue(result, issue("PREP.DUPLICATE_SOURCE_ID"))
                    continue
                if key is not None:
                    seen.add(key)
                yield self.prepare(record)
            except Exception as exc:
                if fail_fast:
                    raise
                error = Issue(
                    rule_id="PREP.RECORD_ERROR",
                    severity=Severity.ERROR,
                    field=None,
                    message=f"{issue('PREP.RECORD_ERROR').message} ({type(exc).__name__})",
                )
                correlation = record.correlation_id if isinstance(record, EntityRecord) else None
                yield PreparedEntity(
                    OperationStatus.FAILED, None, None, (), (error,), correlation_id=correlation
                )

    # Internals -------------------------------------------------------------

    def _tokens(
        self,
        record: EntityRecord,
        address: AddressResult | None,
        organization: OrganizationNameResult | None,
        issues: list[Issue],
    ) -> list[Token]:
        tokenizer = self._tokenizer
        wanted = self._policy.tokens
        tokens: list[Token] = []
        if tokenizer is None:
            return tokens
        if TokenType.SOURCE_RECORD in wanted:
            if record.source_record_id is None or record.source_namespace is None:
                issues.append(issue("PREP.SOURCE_RECORD_TOKEN_SKIPPED_NO_ID", "source_record_id"))
            else:
                try:
                    tokens.append(
                        tokenizer.source_record(record.source_namespace, record.source_record_id)
                    )
                except CanonicalizationError:
                    issues.append(issue("PREP.SOURCE_RECORD_TOKEN_SKIPPED", "source_record_id"))
        address_ok = address is not None and address.is_canonicalizable
        if TokenType.ADDRESS in wanted and address is not None:
            if address_ok:
                tokens.append(tokenizer.address(address))
            else:
                issues.append(issue("PREP.ADDRESS_TOKEN_SKIPPED", "address"))
        if TokenType.ENTITY_ADDRESS in wanted and address is not None:
            if organization is None:
                issues.append(
                    issue("PREP.ENTITY_ADDRESS_TOKEN_SKIPPED_NO_NAME", "organization_name")
                )
            elif organization.value is None or not address_ok:
                issues.append(issue("PREP.ENTITY_ADDRESS_TOKEN_SKIPPED", "organization_name"))
            else:
                assert address is not None
                tokens.append(tokenizer.entity_address(organization, address))
        return tokens

    @staticmethod
    def _result(
        record: EntityRecord,
        status: OperationStatus,
        address: AddressResult | None,
        organization: OrganizationNameResult | None,
        tokens: tuple[Token, ...],
        issues: list[Issue],
    ) -> PreparedEntity:
        return PreparedEntity(
            status=status,
            address=address,
            organization_name=organization,
            tokens=tokens,
            issues=tuple(issues),
            source_namespace=record.source_namespace,
            source_record_id=record.source_record_id,
            address_role=record.address_role,
            correlation_id=record.correlation_id,
        )

    @staticmethod
    def _with_issue(result: PreparedEntity, extra: Issue) -> PreparedEntity:
        status = (
            result.status if result.status is OperationStatus.FAILED else OperationStatus.PARTIAL
        )
        return PreparedEntity(
            status=status,
            address=result.address,
            organization_name=result.organization_name,
            tokens=result.tokens,
            issues=(*result.issues, extra),
            source_namespace=result.source_namespace,
            source_record_id=result.source_record_id,
            address_role=result.address_role,
            correlation_id=result.correlation_id,
        )

    def __repr__(self) -> str:
        tokens = sorted(t.value for t in self._policy.tokens)
        return f"EntityPreparer(tokens={tokens!r}, tokenizer={self._tokenizer!r})"
