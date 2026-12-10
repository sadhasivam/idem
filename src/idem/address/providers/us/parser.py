"""Bounded, conservative parser for US delivery-address segments.

Grammar (one comma-separated segment)::

    street  := HOUSE_NUMBER [FRACTION] [PREDIR] NAME+ [SUFFIX [POSTDIR]] [UNIT]
    unit    := DESIGNATOR [#] [ID] | # ID
    po_box  := (PO BOX | P O BOX | POST OFFICE BOX | POBOX | POB) [#] ID

Context rules (never global token replacement):

* SUFFIX is only the last name token, and only with at least one name token
  before it (``ST JOHN ST`` keeps the first ``ST``; ``123 PARK`` keeps ``PARK``).
* POSTDIR only directly after a recognized SUFFIX.
* PREDIR only as the first token and only when a non-directional name token
  follows (``NORTH ST`` and ``EAST WEST HWY`` keep their words).
* A trailing unit needs a street name before it. A designator without an
  identifier (``REAR``, or ``APT`` missing its number) is recognized only after
  a suffix or directional, so ``OCEAN FRONT`` stays a street name.
* A street name may not contain a designator that requires an identifier
  (``APT``, ``STE``, ...) unless the word is also a street suffix (``KEY``,
  ``TRLR``); such segments are preserved and flagged instead of guessed.

Anything else returns ``None`` so the caller preserves and flags the text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from idem.address.providers.us.rules import UsRules

HOUSE_NUMBER = re.compile(r"[0-9]+[A-Z]?(?:-[0-9]+[A-Z]?)?", re.ASCII)
FRACTION = re.compile(r"[0-9]+/[0-9]+", re.ASCII)
UNIT_ID = re.compile(r"[A-Z0-9]+(?:[-/][A-Z0-9]+)*", re.ASCII)
_PO_BOX = re.compile(
    r"(?:P ?O BOX|POST OFFICE BOX|POBOX|POB) (?:# )?([A-Z0-9]+(?:-[A-Z0-9]+)?)", re.ASCII
)
_MILITARY_UNIT = re.compile(r"UNIT [0-9]+ BOX [0-9]+", re.ASCII)


@dataclass(frozen=True, slots=True)
class Thoroughfare:
    pre_directional: str | None
    name: str
    suffix: str | None
    post_directional: str | None

    def text(self) -> str:
        return " ".join(
            p for p in (self.pre_directional, self.name, self.suffix, self.post_directional) if p
        )


@dataclass(frozen=True, slots=True)
class Unit:
    designator: str
    identifier: str | None

    def text(self) -> str:
        return (
            self.designator if self.identifier is None else f"{self.designator} {self.identifier}"
        )


@dataclass(frozen=True, slots=True)
class Street:
    premise: str
    thoroughfare: Thoroughfare | None
    unit: Unit | None


def parse_premise(tokens: tuple[str, ...]) -> str | None:
    if len(tokens) == 1 and HOUSE_NUMBER.fullmatch(tokens[0]):
        return tokens[0]
    if len(tokens) == 2 and HOUSE_NUMBER.fullmatch(tokens[0]) and FRACTION.fullmatch(tokens[1]):
        return f"{tokens[0]} {tokens[1]}"
    return None


def parse_po_box(tokens: tuple[str, ...]) -> str | None:
    match = _PO_BOX.fullmatch(" ".join(tokens))
    return match.group(1) if match else None


def special_format(tokens: tuple[str, ...]) -> str | None:
    """Return the rule id of an unsupported special format, if recognized."""
    if not tokens:
        return None
    joined = " ".join(tokens)
    first = tokens[0].rstrip(":")
    if first in ("C/O", "ATTN", "ATTENTION") or joined.startswith("CARE OF "):
        return "US.FORMAT.CARE_OF"
    if joined.startswith("GENERAL DELIVERY"):
        return "US.FORMAT.GENERAL_DELIVERY"
    if first in ("RR", "RFD") or joined.startswith(("RURAL ROUTE", "RURAL RTE", "R R ")):
        return "US.FORMAT.RURAL_ROUTE"
    if first in ("HC", "HCR") or joined.startswith(("HIGHWAY CONTRACT", "STAR ROUTE")):
        return "US.FORMAT.HIGHWAY_CONTRACT"
    if first in ("PSC", "CMR", "USNS", "USS") or _MILITARY_UNIT.fullmatch(joined):
        return "US.FORMAT.MILITARY"
    if any(t in ("&", "AND", "@") or "&" in t for t in tokens):
        return "US.FORMAT.INTERSECTION"
    return None


def parse_unit(tokens: tuple[str, ...], rules: UsRules) -> Unit | None:
    if not tokens:
        return None
    if tokens[0] == "#":
        if len(tokens) == 2 and UNIT_ID.fullmatch(tokens[1]):
            return Unit("#", tokens[1])
        return None
    designator = rules.units.get(tokens[0])
    if designator is None:
        return None
    rest = tokens[1:]
    if rest and rest[0] == "#":
        rest = rest[1:]
    if not rest:
        return Unit(designator, None)
    if len(rest) == 1 and UNIT_ID.fullmatch(rest[0]):
        return Unit(designator, rest[0])
    return None


def _street_ended(token: str, rules: UsRules) -> bool:
    return token in rules.suffixes or token in rules.directionals


def _split_trailing_unit(
    rest: tuple[str, ...], rules: UsRules
) -> tuple[tuple[str, ...], Unit | None]:
    n = len(rest)
    units = rules.units
    if n >= 3 and rest[-2] == "#" and UNIT_ID.fullmatch(rest[-1]):
        if n >= 4 and rest[-3] in units:
            return rest[:-3], Unit(units[rest[-3]], rest[-1])
        return rest[:-2], Unit("#", rest[-1])
    if n >= 3 and rest[-2] in units and UNIT_ID.fullmatch(rest[-1]):
        designator = units[rest[-2]]
        if designator in rules.units_requiring_identifier or _street_ended(rest[-3], rules):
            return rest[:-2], Unit(designator, rest[-1])
    if (
        n >= 3
        and rest[-1] in units
        and rest[-1] not in rules.suffixes
        and _street_ended(rest[-2], rules)
    ):
        # Covers designators without identifier (``REAR``) and designators whose
        # identifier is missing (``APT``) - the validator reports the latter.
        return rest[:-1], Unit(units[rest[-1]], None)
    return rest, None


def parse_thoroughfare(tokens: tuple[str, ...], rules: UsRules) -> Thoroughfare | None:
    toks = list(tokens)
    if not toks:
        return None
    post = suffix = pre = None
    if len(toks) >= 3 and toks[-1] in rules.directionals and toks[-2] in rules.suffixes:
        post = rules.directionals[toks.pop()]
    if len(toks) >= 2 and toks[-1] in rules.suffixes:
        suffix = rules.suffixes[toks.pop()]
    if (
        len(toks) >= 2
        and toks[0] in rules.directionals
        and any(t not in rules.directionals for t in toks[1:])
    ):
        pre = rules.directionals[toks.pop(0)]
    # Guard: an embedded unit (``APT 4`` followed by more text) or a stray '#'
    # means the segment is not a simple street; let the caller preserve it.
    for token in toks:
        if token == "#":  # noqa: S105 - not a password
            return None
        designator = rules.units.get(token)
        if designator in rules.units_requiring_identifier and token not in rules.suffixes:
            # ``APT 4`` followed by more text, or a dangling ``APT`` at the end.
            return None
    return Thoroughfare(pre, " ".join(toks), suffix, post)


def parse_street(tokens: tuple[str, ...], rules: UsRules) -> Street | None:
    if not tokens or not HOUSE_NUMBER.fullmatch(tokens[0]):
        return None
    premise = tokens[0]
    rest = tokens[1:]
    if rest and FRACTION.fullmatch(rest[0]):
        premise = f"{premise} {rest[0]}"
        rest = rest[1:]
    rest, unit = _split_trailing_unit(rest, rules)
    if not rest:
        return Street(premise, None, unit)
    thoroughfare = parse_thoroughfare(rest, rules)
    if thoroughfare is None:
        return None
    return Street(premise, thoroughfare, unit)
