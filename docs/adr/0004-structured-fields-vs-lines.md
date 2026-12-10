# ADR-0004: Merging structured fields and address lines

* Status: Accepted (2026-12-10)

## Decision
For each delivery component (premise, thoroughfare, sub-premise, PO box), the US provider takes
the value from whichever source supplies it. If both supply it and the *standardized* values
differ, the structured value is kept and `US.CONFLICT.STRUCTURED_VS_LINES` is raised (WARNING →
AMBIGUOUS, which blocks tokenization). Locality, administrative area and postal code come only
from structured fields. City/state/ZIP text found in `address_lines` is not parsed; it shows up
as an unrecognized segment.

## Rationale
Taking the union is predictable, conflicts are visible rather than silently resolved, and
equivalent representations (`"123 N Main St"` vs `premise="123", thoroughfare="North Main Street"`)
agree after standardization, so they do not conflict.
