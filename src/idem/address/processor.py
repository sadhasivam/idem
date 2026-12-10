"""Country-neutral address orchestration.

Each operation is independently callable and never requires a token key:

* :meth:`AddressProcessor.sanitize`    - country-neutral cleanup only.
* :meth:`AddressProcessor.normalize`   - sanitize + provider lexical normalization.
* :meth:`AddressProcessor.standardize` - sanitize + parse/standardize (validation NOT_PERFORMED).
* :meth:`AddressProcessor.validate`    - standardize + structural validation.

Verification (existence/deliverability) is never performed in 0.1.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace

from idem._version import CANONICAL_SCHEMA_VERSION, __version__
from idem.address.protocols import AddressProvider
from idem.address.registry import COUNTRY_CODE_RE, ProviderRegistry
from idem.address.sanitizer import has_content, sanitize_address
from idem.contracts.address import Address
from idem.contracts.result import (
    AddressResult,
    AddressTextResult,
    OperationStatus,
    ValidationStatus,
    Versions,
)
from idem.errors import ConfigurationError, InputTypeError
from idem.evidence import Issue, Severity, issue
from idem.limits import InputLimits


@dataclass(frozen=True, slots=True)
class _Resolved:
    address: Address | None
    provider: AddressProvider | None
    issues: tuple[Issue, ...]
    failure: OperationStatus | None


class AddressProcessor:
    """Stateless address operations backed by an explicit provider registry.

    ``default_country_code`` is an explicit caller policy applied only when an
    address has no country code; it is reported with ``ADDR.COUNTRY.DEFAULT_APPLIED``.
    Without it, a missing country is a ``FAILED`` result - US is never assumed.
    """

    __slots__ = ("_default_country", "_limits", "_registry")

    def __init__(
        self,
        registry: ProviderRegistry | None = None,
        *,
        default_country_code: str | None = None,
        limits: InputLimits | None = None,
    ) -> None:
        if registry is not None and not isinstance(registry, ProviderRegistry):
            raise ConfigurationError("registry must be a ProviderRegistry")
        if default_country_code is not None and (
            not isinstance(default_country_code, str)
            or not COUNTRY_CODE_RE.fullmatch(default_country_code)
        ):
            raise ConfigurationError("default_country_code must be an upper-case ISO alpha-2 code")
        self._registry = registry if registry is not None else ProviderRegistry.default()
        self._default_country = default_country_code
        self._limits = limits if limits is not None else InputLimits()

    @property
    def registry(self) -> ProviderRegistry:
        return self._registry

    # -- public operations -------------------------------------------------

    def sanitize(self, address: Address, *, correlation_id: str | None = None) -> AddressTextResult:
        _check_address(address)
        sanitized, issues = sanitize_address(address, self._limits)
        status = OperationStatus.SUCCESS if sanitized is not None else OperationStatus.FAILED
        return AddressTextResult(
            status, sanitized, issues, Versions(sdk=__version__), correlation_id
        )

    def normalize(
        self, address: Address, *, correlation_id: str | None = None
    ) -> AddressTextResult:
        resolved = self._resolve(address)
        if resolved.provider is None or resolved.address is None:
            return AddressTextResult(
                resolved.failure or OperationStatus.FAILED,
                None,
                resolved.issues,
                Versions(sdk=__version__),
                correlation_id,
            )
        outcome = resolved.provider.normalize(resolved.address)
        return AddressTextResult(
            OperationStatus.SUCCESS,
            outcome.address,
            resolved.issues + outcome.issues,
            self._versions(resolved.provider),
            correlation_id,
        )

    def standardize(self, address: Address, *, correlation_id: str | None = None) -> AddressResult:
        return self._run(address, correlation_id, validate=False)

    def validate(self, address: Address, *, correlation_id: str | None = None) -> AddressResult:
        """Standardize then validate structurally. Verification remains NOT_PERFORMED."""
        return self._run(address, correlation_id, validate=True)

    def validate_batch(self, addresses: Iterable[Address]) -> Iterator[AddressResult]:
        """Lazily validate addresses in input order; equivalent to calling :meth:`validate`."""
        for address in addresses:
            yield self.validate(address)

    # -- internals -----------------------------------------------------------

    def _versions(self, provider: AddressProvider | None) -> Versions:
        if provider is None:
            return Versions(sdk=__version__, canonicalization=CANONICAL_SCHEMA_VERSION)
        return Versions(
            sdk=__version__,
            provider_id=provider.provider_id,
            provider_version=provider.provider_version,
            rules_version=provider.rules_version,
            canonicalization=CANONICAL_SCHEMA_VERSION,
        )

    def _resolve(self, address: Address) -> _Resolved:
        _check_address(address)
        sanitized, issues = sanitize_address(address, self._limits)
        if sanitized is None:
            return _Resolved(None, None, issues, OperationStatus.FAILED)
        extra: list[Issue] = []
        country = sanitized.country_code
        if country is None:
            if self._default_country is None:
                return _Resolved(
                    None,
                    None,
                    (*issues, issue("ADDR.COUNTRY.MISSING", "country_code")),
                    OperationStatus.FAILED,
                )
            country = self._default_country
            extra.append(issue("ADDR.COUNTRY.DEFAULT_APPLIED", "country_code"))
        else:
            country = country.upper() if country.isascii() else country
            if not COUNTRY_CODE_RE.fullmatch(country):
                return _Resolved(
                    None,
                    None,
                    (*issues, issue("ADDR.COUNTRY.INVALID_FORMAT", "country_code")),
                    OperationStatus.FAILED,
                )
        sanitized = replace(sanitized, country_code=country)
        if not has_content(sanitized):
            return _Resolved(
                None, None, issues + tuple(extra) + (issue("ADDR.EMPTY"),), OperationStatus.FAILED
            )
        provider = self._registry.get(country)
        if provider is None:
            return _Resolved(
                sanitized,
                None,
                issues + tuple(extra) + (issue("ADDR.COUNTRY.UNSUPPORTED", "country_code"),),
                OperationStatus.UNSUPPORTED_COUNTRY,
            )
        return _Resolved(sanitized, provider, issues + tuple(extra), None)

    def _run(
        self, address: Address, correlation_id: str | None, *, validate: bool
    ) -> AddressResult:
        resolved = self._resolve(address)
        if resolved.provider is None or resolved.address is None:
            return AddressResult(
                status=resolved.failure or OperationStatus.FAILED,
                validation_status=ValidationStatus.NOT_PERFORMED,
                standardized=None,
                issues=resolved.issues,
                versions=self._versions(None),
                correlation_id=correlation_id,
            )
        outcome = resolved.provider.standardize(resolved.address)
        degraded = any(i.severity is not Severity.INFO for i in outcome.issues)
        status = OperationStatus.PARTIAL if degraded else OperationStatus.SUCCESS
        issues = resolved.issues + outcome.issues
        validation = ValidationStatus.NOT_PERFORMED
        if validate:
            checked = resolved.provider.validate(outcome.standardized, outcome.issues)
            validation = checked.status
            issues = issues + checked.issues
        return AddressResult(
            status=status,
            validation_status=validation,
            standardized=outcome.standardized,
            issues=issues,
            versions=self._versions(resolved.provider),
            correlation_id=correlation_id,
        )

    def __repr__(self) -> str:
        return (
            f"AddressProcessor(countries={self._registry.countries!r}, "
            f"default_country_code={self._default_country!r})"
        )


def _check_address(address: object) -> None:
    if not isinstance(address, Address):
        raise InputTypeError(f"expected Address, got {type(address).__name__}")
