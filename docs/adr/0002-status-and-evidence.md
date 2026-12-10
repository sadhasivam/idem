# ADR-0002: Status semantics driven by issue severity

* Status: Accepted (2026-12-10)

## Decision
* Each issue references a rule in `idem.evidence.RULES`, which has a fixed severity.
* Validation status follows mechanically from severity: ERROR → INVALID, WARNING → AMBIGUOUS,
  otherwise VALID.
* Operation status is PARTIAL whenever standardization emitted a WARNING or ERROR (something
  was preserved instead of processed).
* There are no confidence scores. Verification is always NOT_PERFORMED.
* Issue messages are static catalog text and never contain input values.

## Consequences
* Severity is part of the contract: changing a rule's severity is a behaviour change and must
  be recorded in the CHANGELOG.
* `docs/rules.md` lists every rule. A test keeps it in sync with the code.
