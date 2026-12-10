# US provider behaviour (`idem.us` 0.1.0, rules `idem.us.pub28@2024.10-r1`)

## Pipeline
1. **Sanitize** (country-neutral): length limits, NFC, control characters → space,
   zero-width/BOM removed, whitespace collapsed, empty → absent.
2. **Lex**: Unicode upper case; `#` becomes its own token; trailing periods and initialism
   periods are removed (`ST.`→`ST`, `N.E.`→`NE`, `P.O.`→`PO`); tokens made only of dashes are
   dropped. Commas split segments. Hyphens, slashes, apostrophes and `&` are kept.
3. **Classify each segment**: special format (rural route, highway contract, general delivery,
   military, intersection, care-of) → preserved and flagged. PO box. Unit. Street. Otherwise
   unrecognized → preserved and flagged.
4. **Parse street** (bounded, ≤ 24 tokens per segment):
   `HOUSE_NUMBER [FRACTION] [PREDIR] NAME+ [SUFFIX [POSTDIR]] [UNIT]`.
5. **Merge** with structured fields (ADR-0004). Standardize state, ZIP and city.
6. **Validate** structure.

## Context rules
| Rule | Example |
|---|---|
| Suffix only in the last position, with a name token before it | `ST JOHN ST` → `ST JOHN ST`, `123 PARK` → `123 PARK`, `AVENUE OF THE AMERICAS` unchanged |
| Post-directional only directly after a recognized suffix | `MAIN ST NORTHWEST` → `MAIN ST NW`, `MAIN NORTH` unchanged |
| Pre-directional only when followed by a non-directional name token | `NORTH MAIN ST` → `N MAIN ST`, `NORTH ST` and `EAST WEST HWY` unchanged |
| Units: keep the identifier, never equate designators | `APT 4` ≠ `APT 5` ≠ `STE 4` ≠ `UNIT 4`; `#4B` → `# 4B`; `APT #4` → `APT 4` |
| Designators without an identifier only after a suffix or directional | `MAIN ST REAR` → unit REAR; `OCEAN FRONT` is a street name |
| A designator inside the street name → preserved and flagged | `123 MAIN APT`, `123 SUITE ST` → AMBIGUOUS |
| PO box forms | `PO BOX`, `P O BOX`, `P.O. BOX`, `POST OFFICE BOX`, `POBOX`, `POB` → `PO BOX n` |
| ZIP | `[0-9]{5}` or `[0-9]{9}` / `5-4` / `5 4` (ASCII digits only) → `NNNNN` or `NNNNN-NNNN`. Text is kept as text; +4 is never invented |
| State | USPS code or full name, case and periods ignored → code. Category recorded (state, federal_district, territory, freely_associated_state, military) |
| City | Upper-cased, periods removed, no abbreviation (`ST. LOUIS` → `ST LOUIS`; `SAINT` is not changed to `ST`) |

## Structural validity (VALID requires all of these)
STREET: premise + thoroughfare. PO_BOX: box number. Locality, state and ZIP present and
well-formed. A unit identifier is present when the designator requires one (Pub 28 C2).
No WARNING or ERROR issues.

## Preserved and flagged (not implemented in 0.1)
Rural routes, highway contracts, general delivery, military APO/FPO/DPO, Puerto Rico
(urbanizations), FM/MH/PW, intersections, care-of/attention lines, city/state/ZIP inside
`address_lines`, written-out numbers (`ONE MAIN ST`), Wisconsin/Utah grid addresses, multiple
units, `5TH FLOOR`-style trailing units.

## Known limitations
* No verification, deliverability check, ZIP+4 lookup, or city/state/ZIP consistency check.
* No ordinal standardization (`FIRST` vs `1ST` stay distinct). No `SAINT`↔`ST`. No Spanish
  street-type handling (`CALLE` is a name token).
* Apostrophes are kept (`O'HARE` ≠ `OHARE`), which can cause false distinctions.
* `str.upper()` uses full case mapping (`ß` → `SS`).
* Edge cases: a trailing `DESIGNATOR ID` is always read as a unit, so `FISHERMANS PIER 39` →
  street `FISHERMANS` + unit `PIER 39`. `WEST END AVE` → `W END AVE`.
* Pub 28 spells the unit word "HANGER" (sic). Only the published spelling and `HNGR` are
  recognized.
