"""Country-neutral, lossless-by-default sanitization.

For every text field: check the raw length limit, convert to NFC, replace
control characters with spaces, remove zero-width/BOM characters, then trim and
collapse whitespace. A field that becomes empty is treated as absent and
reported. Address lines stay separate (line boundaries are preserved); empty
lines are dropped and reported. Case and punctuation are not changed here.
"""

from __future__ import annotations

import unicodedata
from dataclasses import replace

from idem.contracts.address import Address
from idem.evidence import Issue, issue
from idem.limits import InputLimits
from idem.text.normalize import (
    collapse_whitespace,
    remove_invisible_characters,
    replace_control_characters,
)

SANITIZED_FIELDS = (
    "premise",
    "sub_premise",
    "thoroughfare",
    "dependent_locality",
    "locality",
    "administrative_area",
    "sub_administrative_area",
    "postal_code",
    "country_code",
    "language",
    "script",
)


class FieldTooLong(Exception):
    """Internal signal; converted into an INPUT.FIELD_TOO_LONG issue."""

    def __init__(self, field: str):
        self.field = field


def sanitize_text(value: str, field: str, limits: InputLimits, issues: list[Issue]) -> str | None:
    if len(value) > limits.max_field_length:
        raise FieldTooLong(field)
    text = unicodedata.normalize("NFC", value)
    if text != value:
        issues.append(issue("SANITIZE.UNICODE_NORMALIZED", field))
    text, controls = replace_control_characters(text)
    if controls:
        issues.append(issue("SANITIZE.CONTROL_CHARACTER_REPLACED", field))
    text, invisible = remove_invisible_characters(text)
    if invisible:
        issues.append(issue("SANITIZE.INVISIBLE_CHARACTER_REMOVED", field))
    text = collapse_whitespace(text)
    if not text:
        issues.append(issue("SANITIZE.EMPTY_FIELD", field))
        return None
    return text


def sanitize_address(
    address: Address, limits: InputLimits
) -> tuple[Address | None, tuple[Issue, ...]]:
    """Return the sanitized address, or ``None`` when an input limit is exceeded."""
    issues: list[Issue] = []
    if len(address.address_lines) > limits.max_address_lines:
        return None, (issue("INPUT.TOO_MANY_LINES", "address_lines"),)
    try:
        lines = []
        for index, line in enumerate(address.address_lines):
            cleaned = sanitize_text(line, f"address_lines[{index}]", limits, issues)
            if cleaned is not None:
                lines.append(cleaned)
        values: dict[str, str | None] = {}
        for name in SANITIZED_FIELDS:
            raw = getattr(address, name)
            values[name] = None if raw is None else sanitize_text(raw, name, limits, issues)
    except FieldTooLong as exc:
        return None, (issue("INPUT.FIELD_TOO_LONG", exc.field),)
    return replace(address, address_lines=tuple(lines), **values), tuple(issues)


def has_content(address: Address) -> bool:
    return bool(address.address_lines) or any(
        getattr(address, name) is not None
        for name in SANITIZED_FIELDS
        if name not in ("country_code", "language", "script")
    )
