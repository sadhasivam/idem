"""Soft TF-IDF (0.4, P1): TF-IDF weights with fuzzy token alignment. Definition ``soft-tfidf1``.

Reference. Cohen, Ravikumar & Fienberg (2003), "A comparison of string distance metrics for
name-matching tasks". Their definition lets each token of S match its best token in T, so two
tokens of S can match the same token of T. That many-to-one form can exceed 1 (for example two
identical tokens of weight 0.707 each matching one token of weight 1 give 1.414). IDEM uses the
**one-to-one** variant below so the score stays in [0, 1]:

* ``CLOSE(S, T)``: pairs (w, v) with w in tokens(S), v in tokens(T) and
  ``inner(w, v) >= threshold``. ``inner`` is a registered token similarity (default
  ``similarity.jaro_winkler``).
* Alignment: pairs are taken in decreasing ``inner`` order (ties: w, then v, lexicographically)
  and each token is used at most once on each side (greedy one-to-one).
* Directional score: ``Σ over aligned (w, v) of V_S(w) · V_T(v) · inner(w, v)``, where V are the
  L2-normalized TF-IDF vectors of :class:`~idem.similarity.TfidfModel`.
* Symmetric score (default): mean of the two directions, so it is symmetric by construction.

Range. Aligned tokens are distinct, so by Cauchy–Schwarz the sum is at most ||V_S|| · ||V_T|| = 1,
and ``inner <= 1``; the score lies in [0, 1]. Greedy alignment can be below the maximum-weight
alignment; it is deterministic and documented, not optimal.

Empty vectors (no shared or known tokens) score 0.0, as for TF-IDF cosine.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from idem.algorithms import REGISTRY, ConfiguredAlgorithm
from idem.errors import ConfigurationError, InputTypeError
from idem.similarity.tfidf import TfidfModel

SOFT_MODEL_VERSION = "soft-tfidf1"


@dataclass(frozen=True, slots=True)
class TokenAlignment:
    """One aligned token pair in a direction. ``contribution`` is V_S(w)·V_T(v)·inner(w, v)."""

    source: str
    target: str
    inner: float
    contribution: float


class SoftTfidf:
    """Soft TF-IDF over a fitted :class:`TfidfModel`. Immutable."""

    __slots__ = (
        "_fingerprint",
        "_inner",
        "_inner_id",
        "_inner_params",
        "_inner_version",
        "_model",
        "_symmetric",
        "_threshold",
    )
    _fingerprint: str
    _inner: ConfiguredAlgorithm
    _inner_id: str
    _inner_params: dict[str, Any]
    _inner_version: str
    _model: TfidfModel
    _symmetric: bool
    _threshold: float

    def __init__(
        self,
        model: TfidfModel,
        *,
        inner: str = "similarity.jaro_winkler",
        inner_params: Mapping[str, Any] | None = None,
        threshold: float = 0.9,
        symmetric: bool = True,
    ) -> None:
        if not isinstance(model, TfidfModel):
            raise InputTypeError("SoftTfidf needs a fitted TfidfModel")
        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, (int, float))
            or not math.isfinite(threshold)
        ):
            raise ConfigurationError("threshold must be a finite number")
        if not 0.0 < float(threshold) <= 1.0:
            raise ConfigurationError("threshold must be in (0, 1]")
        try:
            configured: ConfiguredAlgorithm = REGISTRY.create(inner, **dict(inner_params or {}))
        except KeyError as exc:
            raise ConfigurationError(str(exc)) from None
        if not configured.spec.is_pairwise_similarity:
            raise ConfigurationError(f"{configured.spec.id} is not a [0, 1] token similarity")
        object.__setattr__(self, "_model", model)
        object.__setattr__(self, "_inner", configured)
        object.__setattr__(self, "_inner_id", configured.spec.id)
        object.__setattr__(self, "_inner_version", configured.spec.version)
        object.__setattr__(self, "_inner_params", dict(configured.params))
        object.__setattr__(self, "_threshold", float(threshold))
        object.__setattr__(self, "_symmetric", bool(symmetric))
        blob = json.dumps(
            {
                "model_version": SOFT_MODEL_VERSION,
                "tfidf": model.fingerprint,
                "inner": self._inner_id,
                "inner_version": self._inner_version,
                "inner_params": {k: repr(v) for k, v in sorted(self._inner_params.items())},
                "threshold": self._threshold,
                "symmetric": self._symmetric,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        object.__setattr__(
            self, "_fingerprint", "softtfidf1-" + hashlib.sha256(blob).hexdigest()[:16]
        )

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("SoftTfidf is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("SoftTfidf is immutable")

    def __repr__(self) -> str:
        return f"SoftTfidf(fingerprint={self._fingerprint!r}, threshold={self._threshold})"

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def inner_id(self) -> str:
        return self._inner_id

    def _inner_sim(self, a: str, b: str) -> float:
        return float(self._inner(a, b))

    def directional(self, source: str, target: str) -> tuple[float, tuple[TokenAlignment, ...]]:
        """Score and alignment from ``source`` tokens to ``target`` tokens (not symmetric)."""
        vs = self._model.vector(source)
        vt = self._model.vector(target)
        if not vs or not vt:
            return 0.0, ()
        candidates: list[tuple[float, str, str]] = []
        for w in sorted(vs):
            for v in sorted(vt):
                sim = self._inner_sim(w, v)
                if sim >= self._threshold:
                    candidates.append((sim, w, v))
        candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
        used_source: set[str] = set()
        used_target: set[str] = set()
        total = 0.0
        alignments: list[TokenAlignment] = []
        for sim, w, v in candidates:
            if w in used_source or v in used_target:
                continue
            used_source.add(w)
            used_target.add(v)
            contribution = vs[w] * vt[v] * sim
            total += contribution
            alignments.append(TokenAlignment(w, v, sim, contribution))
        return min(1.0, max(0.0, total)), tuple(alignments)

    def __call__(self, left: str, right: str) -> float:
        if not isinstance(left, str) or not isinstance(right, str):
            raise InputTypeError("soft TF-IDF inputs must be str")
        forward, _ = self.directional(left, right)
        if not self._symmetric:
            return forward
        backward, _ = self.directional(right, left)
        return min(1.0, max(0.0, (forward + backward) / 2.0))

    def alignments(self, left: str, right: str) -> dict[str, tuple[TokenAlignment, ...]]:
        """Token alignments in both directions, for explanation."""
        return {
            "left_to_right": self.directional(left, right)[1],
            "right_to_left": self.directional(right, left)[1],
        }

    def as_comparison_function(self) -> Any:
        from idem.comparison import CustomFunction

        return CustomFunction("soft_tfidf", self._fingerprint, self.__call__)


def soft_tfidf_callable(model: TfidfModel, **kwargs: Any) -> Callable[[str, str], float]:
    return SoftTfidf(model, **kwargs)
