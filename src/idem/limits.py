"""Documented input limits. Exceeding a limit is reported, never truncated."""

from __future__ import annotations

from dataclasses import dataclass

from idem.errors import ConfigurationError


@dataclass(frozen=True, slots=True)
class InputLimits:
    #: Maximum length, in Unicode code points of the raw value, of any text field.
    max_field_length: int = 256
    #: Maximum number of entries in ``Address.address_lines``.
    max_address_lines: int = 6
    #: Maximum tokens per address-line segment examined by the bounded US parser.
    max_segment_tokens: int = 24

    def __post_init__(self) -> None:
        for name in ("max_field_length", "max_address_lines", "max_segment_tokens"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ConfigurationError(f"InputLimits.{name} must be a positive int")
