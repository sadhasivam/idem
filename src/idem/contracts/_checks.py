"""Shared type checks for contract dataclasses. Messages name fields, never values."""

from __future__ import annotations

from collections.abc import Sequence

from idem.errors import InputTypeError


def optional_str(owner: str, name: str, value: object) -> None:
    if value is not None and not isinstance(value, str):
        raise InputTypeError(f"{owner}.{name} must be str or None, got {type(value).__name__}")


def str_tuple(owner: str, name: str, value: object) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise InputTypeError(f"{owner}.{name} must be a tuple or list of str")
    items = tuple(value)
    for index, item in enumerate(items):
        if not isinstance(item, str):
            raise InputTypeError(f"{owner}.{name}[{index}] must be str, got {type(item).__name__}")
    return items


def present_fields(obj: object, names: tuple[str, ...]) -> tuple[str, ...]:
    out = []
    for name in names:
        value = getattr(obj, name)
        if value is not None and value != ():
            out.append(name)
    return tuple(out)
