"""US standardization: merge address lines and structured fields into components.

Interaction of ``address_lines`` and structured street fields: each component
(premise, thoroughfare, sub_premise, post box) is taken from whichever source
supplies it. When both supply it and the standardized values differ, the
structured value is kept and ``US.CONFLICT.STRUCTURED_VS_LINES`` is emitted
(WARNING -> AMBIGUOUS). Nothing is silently overridden.

Locality, administrative area and postal code are read from structured fields
only; city/state/ZIP text inside ``address_lines`` is not parsed in 0.1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from idem.address.protocols import StandardizationOutcome
from idem.address.providers.us import lexer
from idem.address.providers.us.parser import (
    Street,
    Thoroughfare,
    Unit,
    parse_po_box,
    parse_premise,
    parse_street,
    parse_thoroughfare,
    parse_unit,
    special_format,
)
from idem.address.providers.us.rules import UsRules
from idem.contracts.address import Address, AddressType, StandardizedAddress
from idem.evidence import Issue, issue
from idem.limits import InputLimits

_ZIP = re.compile(r"([0-9]{5})(?:[- ]?([0-9]{4}))?", re.ASCII)


@dataclass
class _LineParse:
    premise: str | None = None
    thoroughfare: Thoroughfare | None = None
    unit: Unit | None = None
    post_box: str | None = None
    parsed: bool = True
    issues: list[Issue] = field(default_factory=list)


def _parse_lines(lines: tuple[str, ...], rules: UsRules, limits: InputLimits) -> _LineParse:
    result = _LineParse()
    boxes: list[str] = []
    streets: list[Street] = []
    units: list[Unit] = []
    for index, line in enumerate(lines):
        name = f"address_lines[{index}]"
        for tokens, removed in lexer.segments(line):
            if removed:
                result.issues.append(issue("US.TEXT.PUNCTUATION_REMOVED", name))
            if not tokens:
                continue
            if len(tokens) > limits.max_segment_tokens:
                result.issues.append(issue("US.LINE.TOO_MANY_TOKENS", name))
                result.parsed = False
                continue
            special = special_format(tokens)
            if special is not None:
                result.issues.append(issue(special, name))
                result.parsed = False
                continue
            box = parse_po_box(tokens)
            if box is not None:
                boxes.append(box)
                continue
            unit = parse_unit(tokens, rules)
            if unit is not None:
                units.append(unit)
                continue
            street = parse_street(tokens, rules)
            if street is not None:
                streets.append(street)
                if street.unit is not None:
                    units.append(street.unit)
                continue
            result.issues.append(issue("US.LINE.UNRECOGNIZED", name))
            result.parsed = False
    if len(boxes) + len(streets) > 1:
        result.issues.append(issue("US.LINE.MULTIPLE_PRIMARY", "address_lines"))
        result.parsed = False
    if len(units) > 1:
        result.issues.append(issue("US.LINE.MULTIPLE_UNITS", "address_lines"))
        result.parsed = False
    if boxes and units:
        result.issues.append(issue("US.LINE.PO_BOX_WITH_UNIT", "address_lines"))
        result.parsed = False
    if not result.parsed:
        return result
    if boxes:
        result.post_box = boxes[0]
    if streets:
        result.premise = streets[0].premise
        result.thoroughfare = streets[0].thoroughfare
    result.unit = units[0] if units else None
    return result


def _norm(value: str, name: str, issues: list[Issue]) -> str:
    text, removed = lexer.normalize_text(value)
    if removed:
        issues.append(issue("US.TEXT.PUNCTUATION_REMOVED", name))
    return text


def _merge(
    name: str, structured: str | None, from_lines: str | None, issues: list[Issue]
) -> str | None:
    if structured is not None and from_lines is not None and structured != from_lines:
        issues.append(issue("US.CONFLICT.STRUCTURED_VS_LINES", name))
    return structured if structured is not None else from_lines


def standardize_admin(value: str, rules: UsRules, issues: list[Issue]) -> tuple[str, str | None]:
    key = _norm(value, "administrative_area", issues)
    found = rules.states.get(key)
    if found is None:
        issues.append(issue("US.ADMIN.UNKNOWN", "administrative_area"))
        return key, None
    return found


def standardize(address: Address, rules: UsRules, limits: InputLimits) -> StandardizationOutcome:
    issues: list[Issue] = []
    components: list[tuple[str, str]] = []

    admin_code: str | None = None
    category: str | None = None
    if address.administrative_area is not None:
        admin_code, category = standardize_admin(address.administrative_area, rules, issues)
        if category is not None:
            components.append(("admin_area_category", category))

    locality = None
    if address.locality is not None:
        locality = _norm(address.locality, "locality", issues)
        if not any(ch.isalpha() for ch in locality):
            issues.append(issue("US.LOCALITY.INVALID", "locality"))

    postal = None
    zip_parts: list[tuple[str, str]] = []
    if address.postal_code is not None:
        match = _ZIP.fullmatch(address.postal_code)
        if match is None:
            issues.append(issue("US.POSTAL.INVALID_FORMAT", "postal_code"))
            postal = address.postal_code
        else:
            postal = (
                match.group(1) if match.group(2) is None else f"{match.group(1)}-{match.group(2)}"
            )
            zip_parts.append(("zip5", match.group(1)))
            if match.group(2) is not None:
                zip_parts.append(("zip4", match.group(2)))

    for unused in ("dependent_locality", "sub_administrative_area"):
        if getattr(address, unused) is not None:
            issues.append(issue("US.FIELD.NOT_USED", unused))

    special = None
    if admin_code == "PR":
        special = "US.FORMAT.PUERTO_RICO"
    elif category == "military":
        special = "US.FORMAT.MILITARY"
    elif category == "freely_associated_state":
        special = "US.FORMAT.FREELY_ASSOCIATED_STATE"

    normalized_lines = []
    for _index, line in enumerate(address.address_lines):
        text, _ = lexer.normalize_line(line)
        if text:
            normalized_lines.append(text)

    if special is not None:
        issues.append(issue(special, "administrative_area"))
        preserved = [*normalized_lines]
        street_text = " ".join(
            _norm(v, n, issues)
            for n, v in (
                ("premise", address.premise),
                ("thoroughfare", address.thoroughfare),
                ("sub_premise", address.sub_premise),
            )
            if v is not None
        )
        if street_text:
            preserved.append(street_text)
        std = StandardizedAddress(
            country_code="US",
            address_type=AddressType.UNKNOWN,
            delivery_lines=tuple(preserved),
            locality=locality,
            administrative_area=admin_code,
            postal_code=postal,
            components=tuple(components + zip_parts),
        )
        return StandardizationOutcome(std, tuple(issues))

    lines = (
        _parse_lines(address.address_lines, rules, limits)
        if address.address_lines
        else _LineParse()
    )
    issues.extend(lines.issues)

    # Structured street fields.
    s_premise = s_thoroughfare = s_unit = None
    s_premise_text = s_thoroughfare_text = s_unit_text = None
    if address.premise is not None:
        tokens, removed = lexer.lex(address.premise)
        if removed:
            issues.append(issue("US.TEXT.PUNCTUATION_REMOVED", "premise"))
        s_premise = parse_premise(tokens)
        if s_premise is None:
            issues.append(issue("US.PREMISE.INVALID_FORMAT", "premise"))
            s_premise_text = " ".join(tokens)
    if address.thoroughfare is not None:
        tokens, removed = lexer.lex(address.thoroughfare.replace(",", " "))
        if removed:
            issues.append(issue("US.TEXT.PUNCTUATION_REMOVED", "thoroughfare"))
        s_thoroughfare = parse_thoroughfare(tokens, rules) if tokens else None
        if s_thoroughfare is None:
            issues.append(issue("US.LINE.UNRECOGNIZED", "thoroughfare"))
            s_thoroughfare_text = " ".join(tokens)
    if address.sub_premise is not None:
        tokens, removed = lexer.lex(address.sub_premise.replace(",", " "))
        if removed:
            issues.append(issue("US.TEXT.PUNCTUATION_REMOVED", "sub_premise"))
        s_unit = parse_unit(tokens, rules)
        if s_unit is None:
            issues.append(issue("US.UNIT.UNRECOGNIZED", "sub_premise"))
            s_unit_text = " ".join(tokens)

    premise = _merge("premise", s_premise or s_premise_text, lines.premise, issues)
    chosen_thoroughfare = (
        s_thoroughfare
        if s_thoroughfare is not None
        else (None if s_thoroughfare_text is not None else lines.thoroughfare)
    )
    thoroughfare = _merge(
        "thoroughfare",
        s_thoroughfare.text() if s_thoroughfare else s_thoroughfare_text,
        lines.thoroughfare.text() if lines.thoroughfare else None,
        issues,
    )
    chosen_unit = (
        s_unit if s_unit is not None else (None if s_unit_text is not None else lines.unit)
    )
    sub_premise = _merge(
        "sub_premise",
        s_unit.text() if s_unit else s_unit_text,
        lines.unit.text() if lines.unit else None,
        issues,
    )
    post_box = lines.post_box

    if chosen_thoroughfare is not None:
        for key, value in (
            ("pre_directional", chosen_thoroughfare.pre_directional),
            ("street_name", chosen_thoroughfare.name),
            ("street_suffix", chosen_thoroughfare.suffix),
            ("post_directional", chosen_thoroughfare.post_directional),
        ):
            if value is not None:
                components.append((key, value))
    if chosen_unit is not None:
        components.append(("unit_designator", chosen_unit.designator))
        if chosen_unit.identifier is not None:
            components.append(("unit_identifier", chosen_unit.identifier))

    has_street = premise is not None or thoroughfare is not None
    if not lines.parsed:
        address_type = AddressType.UNKNOWN
        delivery = tuple(normalized_lines)
    elif post_box is not None and (has_street or sub_premise is not None):
        issues.append(issue("US.LINE.MULTIPLE_PRIMARY", "address_lines"))
        address_type = AddressType.UNKNOWN
        delivery = tuple(normalized_lines)
    elif post_box is not None:
        address_type = AddressType.PO_BOX
        delivery = (f"PO BOX {post_box}",)
    elif has_street:
        address_type = AddressType.STREET
        delivery = (" ".join(p for p in (premise, thoroughfare, sub_premise) if p),)
    else:
        address_type = AddressType.UNKNOWN
        delivery = (sub_premise,) if sub_premise else ()

    std = StandardizedAddress(
        country_code="US",
        address_type=address_type,
        delivery_lines=delivery,
        premise=premise,
        thoroughfare=thoroughfare,
        sub_premise=sub_premise,
        post_box=post_box,
        locality=locality,
        administrative_area=admin_code,
        postal_code=postal,
        components=tuple(components + zip_parts),
    )
    return StandardizationOutcome(std, tuple(issues))
