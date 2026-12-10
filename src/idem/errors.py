"""Exceptions for programmer and configuration errors.

Expected data-quality problems (bad postal codes, unsupported countries, empty
fields) are reported as result statuses and :class:`idem.evidence.Issue`
records, never as exceptions. Exception messages never contain raw input
values or secrets; they name the offending field only.
"""

from __future__ import annotations


class IdemError(Exception):
    """Base class for all exceptions raised by IDEM."""


class ConfigurationError(IdemError, ValueError):
    """Invalid SDK configuration (bad namespace, missing tokenizer, ...)."""


class KeyPolicyError(ConfigurationError):
    """A secret key does not satisfy the key policy (type or minimum length)."""


class InputTypeError(IdemError, TypeError):
    """A caller passed a value of the wrong type. IDEM never stringifies silently."""


class InputValueError(IdemError, ValueError):
    """A caller passed a structurally invalid value (e.g. inconsistent record fields)."""


class CanonicalizationError(IdemError, ValueError):
    """Input cannot be canonicalized for token generation (empty, ambiguous, invalid)."""


class MappingError(IdemError, ValueError):
    """A source row cannot be mapped to a canonical record.

    Carries the source field name and the execution-local row index; never the value.
    """

    def __init__(self, reason: str, *, field: str | None = None, row_index: int | None = None):
        self.reason = reason
        self.field = field
        self.row_index = row_index
        location = []
        if row_index is not None:
            location.append(f"row {row_index}")
        if field is not None:
            location.append(f"field {field!r}")
        prefix = f"{', '.join(location)}: " if location else ""
        super().__init__(f"{prefix}{reason}")
