"""US structural validation. Checks shape only - never existence or deliverability.

A structurally complete US address in 0.1 has:

* STREET: premise and thoroughfare; PO_BOX: box identifier;
* locality, administrative area and postal code;
* a unit identifier when the designator requires one (Pub 28 Appendix C2).

Status: any ERROR issue -> INVALID; otherwise any WARNING -> AMBIGUOUS; else VALID.
City/state/ZIP consistency is not checked (no reference data in 0.1).
"""

from __future__ import annotations

from idem.address.protocols import ValidationOutcome
from idem.address.providers.us.rules import UsRules
from idem.contracts.address import AddressType, StandardizedAddress
from idem.contracts.result import ValidationStatus
from idem.evidence import Issue, Severity, issue, max_severity


def validate(
    std: StandardizedAddress, prior: tuple[Issue, ...], rules: UsRules
) -> ValidationOutcome:
    issues: list[Issue] = []
    if std.address_type is AddressType.STREET:
        if std.premise is None:
            issues.append(issue("US.VALIDATE.MISSING_COMPONENT", "premise"))
        if std.thoroughfare is None:
            issues.append(issue("US.VALIDATE.MISSING_COMPONENT", "thoroughfare"))
    elif std.address_type is AddressType.UNKNOWN and not any(
        i.severity is Severity.WARNING for i in prior
    ):
        issues.append(issue("US.VALIDATE.MISSING_COMPONENT", "delivery_line"))
    designator = std.component("unit_designator")
    if designator in rules.units_requiring_identifier and std.component("unit_identifier") is None:
        issues.append(issue("US.UNIT.MISSING_IDENTIFIER", "sub_premise"))
    for name in ("locality", "administrative_area", "postal_code"):
        if getattr(std, name) is None:
            issues.append(issue("US.VALIDATE.MISSING_COMPONENT", name))
    worst = max_severity([*prior, *issues])
    if worst is Severity.ERROR:
        status = ValidationStatus.INVALID
    elif worst is Severity.WARNING:
        status = ValidationStatus.AMBIGUOUS
    else:
        status = ValidationStatus.VALID
    return ValidationOutcome(status, tuple(issues))
