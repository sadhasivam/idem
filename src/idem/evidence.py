"""Evidence: stable rule identifiers and the issues they produce.

Every warning or error emitted by IDEM references a rule in :data:`RULES`.
Severity has fixed meaning for address validation:

* ``ERROR``   - a definite structural problem; validation becomes ``INVALID``.
* ``WARNING`` - ambiguity or an unsupported format that was preserved, not guessed;
  validation becomes ``AMBIGUOUS`` and the operation ``PARTIAL``.
* ``INFO``    - a transformation or note that does not reduce confidence.

Issue messages are static descriptions; they never contain input values.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType


class Severity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


@dataclass(frozen=True, slots=True)
class RuleSpec:
    rule_id: str
    severity: Severity
    description: str


@dataclass(frozen=True, slots=True)
class Issue:
    """One piece of evidence. ``field`` names the affected component, never its value."""

    rule_id: str
    severity: Severity
    field: str | None
    message: str


_I, _W, _E = Severity.INFO, Severity.WARNING, Severity.ERROR

_RULE_LIST: tuple[RuleSpec, ...] = (
    # Input limits and sanitization (country-neutral)
    RuleSpec(
        "INPUT.FIELD_TOO_LONG", _E, "Field exceeds the configured maximum length; not truncated."
    ),
    RuleSpec("INPUT.TOO_MANY_LINES", _E, "More address lines than the configured maximum."),
    RuleSpec("SANITIZE.UNICODE_NORMALIZED", _I, "Text was converted to Unicode NFC."),
    RuleSpec(
        "SANITIZE.CONTROL_CHARACTER_REPLACED", _I, "Control characters were replaced by spaces."
    ),
    RuleSpec(
        "SANITIZE.INVISIBLE_CHARACTER_REMOVED",
        _I,
        "Zero-width or byte-order-mark characters were removed.",
    ),
    RuleSpec(
        "SANITIZE.EMPTY_FIELD",
        _I,
        "Field was supplied but empty after sanitization; treated as absent.",
    ),
    # Country-neutral address handling
    RuleSpec("ADDR.EMPTY", _E, "Address contains no content beyond the country code."),
    RuleSpec(
        "ADDR.COUNTRY.MISSING",
        _E,
        "No country code supplied and no explicit default country policy.",
    ),
    RuleSpec(
        "ADDR.COUNTRY.INVALID_FORMAT",
        _E,
        "Country code is not a two-letter ISO 3166-1 alpha-2 code.",
    ),
    RuleSpec(
        "ADDR.COUNTRY.DEFAULT_APPLIED",
        _I,
        "Country code taken from the caller's explicit default policy.",
    ),
    RuleSpec("ADDR.COUNTRY.UNSUPPORTED", _E, "No address provider is registered for this country."),
    # US lexical normalization and parsing
    RuleSpec(
        "US.TEXT.PUNCTUATION_REMOVED", _I, "Safe punctuation (periods, stray dashes) was removed."
    ),
    RuleSpec(
        "US.LINE.UNRECOGNIZED",
        _W,
        "An address-line segment did not match a supported pattern; preserved.",
    ),
    RuleSpec(
        "US.LINE.TOO_MANY_TOKENS",
        _W,
        "An address-line segment exceeds the bounded parser token limit; preserved.",
    ),
    RuleSpec(
        "US.LINE.MULTIPLE_PRIMARY", _W, "More than one street or PO box component found; preserved."
    ),
    RuleSpec("US.LINE.MULTIPLE_UNITS", _W, "More than one secondary unit found; preserved."),
    RuleSpec(
        "US.LINE.PO_BOX_WITH_UNIT", _W, "A PO box was combined with a secondary unit; preserved."
    ),
    RuleSpec(
        "US.FORMAT.RURAL_ROUTE",
        _W,
        "Rural route format is not supported in this release; preserved.",
    ),
    RuleSpec(
        "US.FORMAT.HIGHWAY_CONTRACT",
        _W,
        "Highway contract route format is not supported; preserved.",
    ),
    RuleSpec(
        "US.FORMAT.GENERAL_DELIVERY", _W, "General delivery format is not supported; preserved."
    ),
    RuleSpec(
        "US.FORMAT.MILITARY", _W, "Military (APO/FPO/DPO) format is not supported; preserved."
    ),
    RuleSpec(
        "US.FORMAT.PUERTO_RICO", _W, "Puerto Rico address conventions are not supported; preserved."
    ),
    RuleSpec(
        "US.FORMAT.FREELY_ASSOCIATED_STATE",
        _W,
        "FM/MH/PW postal addresses are not supported; preserved.",
    ),
    RuleSpec(
        "US.FORMAT.INTERSECTION", _W, "Intersection-style address is not supported; preserved."
    ),
    RuleSpec(
        "US.FORMAT.CARE_OF",
        _W,
        "Care-of or attention line is not supported in address lines; preserved.",
    ),
    RuleSpec(
        "US.CONFLICT.STRUCTURED_VS_LINES",
        _W,
        "Structured field and address lines disagree; structured value kept and flagged.",
    ),
    RuleSpec(
        "US.PREMISE.INVALID_FORMAT",
        _E,
        "Premise (house number) has an unsupported format; preserved.",
    ),
    RuleSpec(
        "US.UNIT.UNRECOGNIZED",
        _W,
        "Sub-premise does not match a supported unit designator pattern; preserved.",
    ),
    RuleSpec(
        "US.UNIT.MISSING_IDENTIFIER", _E, "Unit designator requires an identifier (e.g. APT 4)."
    ),
    RuleSpec(
        "US.ADMIN.UNKNOWN",
        _E,
        "Administrative area is not a recognized USPS state or possession; preserved.",
    ),
    RuleSpec(
        "US.POSTAL.INVALID_FORMAT",
        _E,
        "Postal code is not a 5-digit ZIP or 9-digit ZIP+4; preserved.",
    ),
    RuleSpec("US.LOCALITY.INVALID", _E, "Locality contains no letters."),
    RuleSpec(
        "US.FIELD.NOT_USED",
        _I,
        "Field is not used by the US provider and is excluded from the standardized output.",
    ),
    RuleSpec(
        "US.VALIDATE.MISSING_COMPONENT",
        _E,
        "A component required for a structurally complete US address is missing.",
    ),
    # Organization names
    RuleSpec("ORG.EMPTY", _E, "Organization name is empty after normalization."),
    RuleSpec(
        "ORG.TOO_LONG",
        _E,
        "Organization name exceeds the configured maximum length; not truncated.",
    ),
    RuleSpec(
        "ORG.PUNCTUATION_REMOVED",
        _I,
        "Safe punctuation (trailing periods, initialism periods, separator commas) was removed.",
    ),
    RuleSpec(
        "ORG.LEGAL_SUFFIX_ABBREVIATED",
        _I,
        "Trailing legal form abbreviated under an explicit opt-in policy.",
    ),
    # Composed preparation
    RuleSpec(
        "PREP.NO_CONTENT", _E, "Record has no address, organization name or source identifier."
    ),
    RuleSpec(
        "PREP.ADDRESS_TOKEN_SKIPPED",
        _W,
        "Address token not generated: address is not SUCCESS and VALID.",
    ),
    RuleSpec(
        "PREP.ENTITY_ADDRESS_TOKEN_SKIPPED_NO_NAME",
        _I,
        "Entity-address token not generated: no organization name (e.g. unknown recipient).",
    ),
    RuleSpec(
        "PREP.ENTITY_ADDRESS_TOKEN_SKIPPED",
        _W,
        "Entity-address token not generated: name or address not usable.",
    ),
    RuleSpec(
        "PREP.SOURCE_RECORD_TOKEN_SKIPPED_NO_ID",
        _I,
        "Source-record token not generated: no source record identifier.",
    ),
    RuleSpec(
        "PREP.SOURCE_RECORD_TOKEN_SKIPPED",
        _W,
        "Source-record token not generated: identifier cannot be canonicalized.",
    ),
    RuleSpec(
        "PREP.DUPLICATE_SOURCE_ID",
        _W,
        "Source namespace and record identifier already seen in this batch.",
    ),
    RuleSpec(
        "PREP.RECORD_ERROR", _E, "Record raised an unexpected error; isolated from the batch."
    ),
)

RULES: Mapping[str, RuleSpec] = MappingProxyType({r.rule_id: r for r in _RULE_LIST})
assert len(RULES) == len(_RULE_LIST), "duplicate rule id"


def issue(rule_id: str, field: str | None = None) -> Issue:
    """Create an :class:`Issue` from the catalog. Unknown rule ids are a programming error."""
    spec = RULES[rule_id]
    return Issue(
        rule_id=spec.rule_id, severity=spec.severity, field=field, message=spec.description
    )


def max_severity(issues: tuple[Issue, ...] | list[Issue]) -> Severity | None:
    order = {Severity.INFO: 0, Severity.WARNING: 1, Severity.ERROR: 2}
    best: Severity | None = None
    for item in issues:
        if best is None or order[item.severity] > order[best]:
            best = item.severity
    return best
