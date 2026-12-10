from __future__ import annotations

from idem.errors import InputTypeError

#: Inputs longer than this (code points) are rejected by quadratic algorithms.
MAX_LENGTH = 10_000


def check_pair(a: object, b: object, *, limit: int = MAX_LENGTH) -> None:
    """Both inputs must be ``str``.

    ``None`` is never treated as a match; callers handle missing values.
    """
    if not isinstance(a, str) or not isinstance(b, str):
        raise InputTypeError(
            f"similarity inputs must be str, got {type(a).__name__} and {type(b).__name__}"
        )
    if len(a) > limit or len(b) > limit:
        raise ValueError(f"inputs longer than {limit} code points are not supported")


def normalized_similarity(distance: int, a: str, b: str) -> float:
    """``1 - distance / max(len(a), len(b))``; both empty -> 1.0."""
    longest = max(len(a), len(b))
    return 1.0 if longest == 0 else 1.0 - distance / longest
