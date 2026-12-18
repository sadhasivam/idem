"""Blocking rules. A keyed rule maps each record to a set of blocking keys; records sharing
a key become candidates. Missing or empty values produce no keys (never a block of nulls).

Key normalization is explicit: ``normalize="casefold"`` (default) applies NFC, casefold
and whitespace collapse; ``"none"`` uses the raw value.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

from idem.contracts.linkage import Record
from idem.errors import ConfigurationError
from idem.phonetics import double_metaphone, metaphone, nysiis, soundex
from idem.text.normalize import collapse_whitespace

Normalize = Literal["casefold", "none"]


def _norm(value: str | None, mode: Normalize) -> str | None:
    if value is None:
        return None
    if mode == "casefold":
        value = collapse_whitespace(unicodedata.normalize("NFC", value).casefold())
    return value or None


def _check_field(name: object) -> str:
    if not isinstance(name, str) or not name:
        raise ConfigurationError("blocking field must be a non-empty str")
    return name


@dataclass(frozen=True, slots=True)
class ExactBlock:
    field: str
    normalize: Normalize = "casefold"

    def __post_init__(self) -> None:
        _check_field(self.field)

    @property
    def rule_id(self) -> str:
        return f"exact:{self.field}"

    def keys(self, record: Record) -> frozenset[str]:
        value = _norm(record.get(self.field), self.normalize)
        return frozenset({value}) if value else frozenset()


@dataclass(frozen=True, slots=True)
class CompositeBlock:
    """All listed fields must be present; the key is their tuple."""

    fields: tuple[str, ...]
    normalize: Normalize = "casefold"

    def __init__(self, *fields: str, normalize: Normalize = "casefold") -> None:
        if len(fields) < 2:
            raise ConfigurationError("CompositeBlock needs at least two fields")
        object.__setattr__(self, "fields", tuple(_check_field(f) for f in fields))
        object.__setattr__(self, "normalize", normalize)

    @property
    def rule_id(self) -> str:
        return "composite:" + "+".join(self.fields)

    def keys(self, record: Record) -> frozenset[str]:
        parts = [_norm(record.get(f), self.normalize) for f in self.fields]
        if any(p is None for p in parts):
            return frozenset()
        return frozenset({"\x1f".join(p for p in parts if p is not None)})


@dataclass(frozen=True, slots=True)
class PrefixBlock:
    """First ``length`` code points of the normalized value (shorter values use the whole value)."""

    field: str
    length: int = 3
    normalize: Normalize = "casefold"

    def __post_init__(self) -> None:
        _check_field(self.field)
        if not isinstance(self.length, int) or self.length < 1:
            raise ConfigurationError("PrefixBlock.length must be a positive int")

    @property
    def rule_id(self) -> str:
        return f"prefix:{self.field}:{self.length}"

    def keys(self, record: Record) -> frozenset[str]:
        value = _norm(record.get(self.field), self.normalize)
        return frozenset({value[: self.length]}) if value else frozenset()


PHONETIC_ENCODERS: tuple[str, ...] = ("soundex", "metaphone", "nysiis", "double_metaphone")


@dataclass(frozen=True, slots=True)
class PhoneticBlock:
    """Phonetic code of the first token (English encoders; ASCII letters only)."""

    field: str
    encoder: Literal["soundex", "metaphone", "nysiis", "double_metaphone"] = "soundex"

    def __post_init__(self) -> None:
        _check_field(self.field)
        if self.encoder not in PHONETIC_ENCODERS:
            raise ConfigurationError(f"PhoneticBlock.encoder must be one of {PHONETIC_ENCODERS}")

    @property
    def rule_id(self) -> str:
        return f"phonetic:{self.field}:{self.encoder}"

    def keys(self, record: Record) -> frozenset[str]:
        value = record.get(self.field)
        if value is None:
            return frozenset()
        first = value.split()[0]
        if self.encoder == "soundex":
            code = soundex(first)
        elif self.encoder == "metaphone":
            code = metaphone(first)
        elif self.encoder == "nysiis":
            code = nysiis(first)
        else:  # double_metaphone: the primary code; the alternate is not used as a key
            code = double_metaphone(first)[0]
        return frozenset({code}) if code else frozenset()


@dataclass(frozen=True, slots=True)
class InvertedIndexBlock:
    """Every whitespace token of the normalized value is a key (records sharing any token)."""

    field: str
    normalize: Normalize = "casefold"
    min_token_length: int = 2

    def __post_init__(self) -> None:
        _check_field(self.field)

    @property
    def rule_id(self) -> str:
        return f"token:{self.field}"

    def keys(self, record: Record) -> frozenset[str]:
        value = _norm(record.get(self.field), self.normalize)
        if not value:
            return frozenset()
        return frozenset(t for t in value.split() if len(t) >= self.min_token_length)


@dataclass(frozen=True, slots=True)
class SortedNeighborhood:
    """Sort records by the normalized key; pair each record with the next ``window - 1``.

    Ties are ordered by (source, record id). Records with a missing key are excluded.
    """

    field: str
    window: int = 3
    normalize: Normalize = "casefold"

    def __post_init__(self) -> None:
        _check_field(self.field)
        if not isinstance(self.window, int) or self.window < 2:
            raise ConfigurationError("SortedNeighborhood.window must be an int >= 2")

    @property
    def rule_id(self) -> str:
        return f"sorted_neighborhood:{self.field}:{self.window}"

    def sort_key(self, record: Record) -> str | None:
        return _norm(record.get(self.field), self.normalize)


KeyedRule = ExactBlock | CompositeBlock | PrefixBlock | PhoneticBlock | InvertedIndexBlock
BlockingRule = KeyedRule | SortedNeighborhood
