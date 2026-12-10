"""Conservative organization-name normalization (normalizer version ``org-1``).

Default behaviour (``LegalSuffixPolicy.PRESERVE``):

1. NFC; control characters -> space; zero-width/BOM removed.
2. Upper case (Unicode case mapping, no transliteration or accent stripping).
3. Safe punctuation only: separator commas (``ACME, INC`` -> ``ACME INC``),
   trailing periods (``CORP.`` -> ``CORP``) and periods in letter initialisms
   (``A.B.C.`` -> ``ABC``). Ampersands, hyphens, apostrophes, slashes and
   periods inside tokens (``YAHOO.COM``) are preserved.
4. Whitespace trimmed and collapsed.

No words are removed and ``&`` is not equated with ``AND``. Legal-form
abbreviation is available only by explicit opt-in (``ABBREVIATE_US``) and only
for the trailing tokens of the name.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from idem.contracts.result import OperationStatus, OrganizationNameResult
from idem.errors import ConfigurationError, InputTypeError
from idem.evidence import Issue, issue
from idem.text.normalize import (
    collapse_whitespace,
    remove_invisible_characters,
    replace_control_characters,
)

NORMALIZER_VERSION = "org-1"

_INITIALISM = re.compile(r"[^\W\d_](?:\.[^\W\d_])+\.?")

#: Trailing legal forms (US English) for ``ABBREVIATE_US``; longest match first.
_US_LEGAL_FORMS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("LIMITED", "LIABILITY", "COMPANY"), "LLC"),
    (("LIMITED", "LIABILITY", "PARTNERSHIP"), "LLP"),
    (("L", "L", "C"), "LLC"),
    (("L", "L", "P"), "LLP"),
    (("INCORPORATED",), "INC"),
    (("CORPORATION",), "CORP"),
    (("COMPANY",), "CO"),
    (("LIMITED",), "LTD"),
)


class LegalSuffixPolicy(StrEnum):
    PRESERVE = "preserve"
    ABBREVIATE_US = "abbreviate_us"


@dataclass(frozen=True, slots=True)
class OrganizationNamePolicy:
    legal_suffix: LegalSuffixPolicy = LegalSuffixPolicy.PRESERVE
    max_length: int = 256

    def __post_init__(self) -> None:
        if not isinstance(self.legal_suffix, LegalSuffixPolicy):
            raise ConfigurationError("legal_suffix must be a LegalSuffixPolicy")
        if (
            not isinstance(self.max_length, int)
            or isinstance(self.max_length, bool)
            or self.max_length < 1
        ):
            raise ConfigurationError("max_length must be a positive int")

    @property
    def name(self) -> str:
        return f"{NORMALIZER_VERSION}/{self.legal_suffix.value}"


def _punctuation(tokens: list[str]) -> tuple[list[str], bool]:
    removed = False
    out = []
    for token in tokens:
        new = token.replace(".", "") if _INITIALISM.fullmatch(token) else token
        new = new.rstrip(".")
        if new != token:
            removed = True
        if new:
            out.append(new)
    return out, removed


def _abbreviate(tokens: list[str]) -> tuple[list[str], bool]:
    for pattern, abbreviation in _US_LEGAL_FORMS:
        size = len(pattern)
        if len(tokens) > size and tuple(tokens[-size:]) == pattern:
            return [*tokens[:-size], abbreviation], True
    return tokens, False


def normalize_organization_name(
    name: str, policy: OrganizationNamePolicy | None = None
) -> OrganizationNameResult:
    policy = policy if policy is not None else OrganizationNamePolicy()
    if not isinstance(name, str):
        raise InputTypeError(f"organization name must be str, got {type(name).__name__}")
    issues: list[Issue] = []

    def failed(rule: str) -> OrganizationNameResult:
        return OrganizationNameResult(
            OperationStatus.FAILED,
            None,
            (*issues, issue(rule, "organization_name")),
            NORMALIZER_VERSION,
            policy.name,
        )

    if len(name) > policy.max_length:
        return failed("ORG.TOO_LONG")
    text = unicodedata.normalize("NFC", name)
    if text != name:
        issues.append(issue("SANITIZE.UNICODE_NORMALIZED", "organization_name"))
    text, controls = replace_control_characters(text)
    if controls:
        issues.append(issue("SANITIZE.CONTROL_CHARACTER_REPLACED", "organization_name"))
    text, invisible = remove_invisible_characters(text)
    if invisible:
        issues.append(issue("SANITIZE.INVISIBLE_CHARACTER_REMOVED", "organization_name"))
    text = collapse_whitespace(text).upper()
    # Separator commas: a comma followed by whitespace or at the end of the name.
    separated = re.sub(r",(?=\s|$)", " ", text)
    tokens, removed = _punctuation(separated.split())
    if removed or separated != text:
        issues.append(issue("ORG.PUNCTUATION_REMOVED", "organization_name"))
    if not tokens:
        return failed("ORG.EMPTY")
    if policy.legal_suffix is LegalSuffixPolicy.ABBREVIATE_US:
        tokens, changed = _abbreviate(tokens)
        if changed:
            issues.append(issue("ORG.LEGAL_SUFFIX_ABBREVIATED", "organization_name"))
    return OrganizationNameResult(
        OperationStatus.SUCCESS, " ".join(tokens), tuple(issues), NORMALIZER_VERSION, policy.name
    )


class OrganizationNormalizer:
    """Configured-object form of :func:`normalize_organization_name`."""

    __slots__ = ("_policy",)

    def __init__(self, policy: OrganizationNamePolicy | None = None) -> None:
        self._policy = policy if policy is not None else OrganizationNamePolicy()

    @property
    def policy(self) -> OrganizationNamePolicy:
        return self._policy

    def normalize(self, name: str) -> OrganizationNameResult:
        return normalize_organization_name(name, self._policy)

    def __repr__(self) -> str:
        return f"OrganizationNormalizer(policy={self._policy.name!r})"
