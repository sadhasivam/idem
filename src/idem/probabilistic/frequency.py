"""Term-frequency adjustment for exact agreement (0.4). Probabilistic formulation, not a heuristic.

Background. A baseline Fellegi–Sunter level has ``u = P(agreement | non-match)`` averaged over
the values that agree. Agreeing on a rare value is stronger evidence than agreeing on a common
one, because two unrelated records are less likely to share it.

Model. Let the reference population contain ``N`` non-missing values with counts ``c_v`` over
``K`` observed distinct values. With additive smoothing ``s``::

    f_v = (c_v + s) / (N + s·K)        for an observed value v   (sum over v is exactly 1)
    f_u = s / (N + s·K)                for an unseen value
    F   = Σ_v f_v²                     collision probability of two random values

For exact agreement on ``v``, the value-specific non-match agreement probability is
``u_v = u_base · f_v² / F``: the share ``f_v²/F`` of the agreements that land on ``v``, scaled to
the baseline. Its weight in bits is therefore::

    log2(m / u_v) = log2(m / u_base) + log2(F / f_v²)

``log2(m / u_base)`` is the baseline contribution. ``log2(F / f_v²)`` is the frequency adjustment,
reported separately. Because ``F ≥ f_v²``, the adjustment is never negative: agreement on any value
is at least as strong as the baseline, rare values get the largest boost, and the most common
value gets the smallest. The adjustment is 0 only when one value accounts for all agreements.
Because ``Σ_v (f_v² / F)·u_v = u_base``, the baseline stays the average over agreeing values.

Interpretation of the baseline. ``u_base`` must be the agreement probability for *any* value in the
non-match population, which is what an exact-agreement level measures. Its implied value is
``F = Σ f_v²``. :meth:`~idem.probabilistic.FellegiSunterModel.warnings` reports when the two differ
by more than a factor of two, which usually means the reference population and the non-match
population are different.

Unseen values. ``unseen="neutral"`` (default) gives adjustment 0 (no frequency evidence).
``unseen="floor"`` uses ``f_u`` as the frequency, which yields the largest possible adjustment.

Limits. The reference population must be the population the non-match distribution describes.
Applying the adjustment to a different population changes the score without changing the
baseline. Frequencies derived from the candidate pairs themselves are not a non-match reference
unless the candidates are mostly non-matches. Frequencies are estimated from caller-owned data;
exported artifacts keep only a summary digest unless the caller explicitly asks for the counts.
Adjusted scores are still not calibrated probabilities unless the baseline parameters and the
frequency reference were validated together.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from idem.errors import ConfigurationError
from idem.matching.weighted import Preprocess, preprocess

Unseen = Literal["neutral", "floor"]
_LN2 = math.log(2.0)


@dataclass(frozen=True, slots=True)
class TermFrequency:
    """Smoothed frequencies of exact-agreement values for one comparison (see module docs)."""

    level: str
    preprocess: Preprocess
    smoothing: float
    unseen: Unseen
    total: int
    counts: Mapping[str, int] = field(repr=False, compare=False)
    _collision: float = field(default=0.0, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.level, str) or not self.level:
            raise ConfigurationError("TermFrequency.level must be a non-empty str")
        if self.preprocess not in ("none", "casefold", "casefold_fold_diacritics"):
            raise ConfigurationError("TermFrequency.preprocess is not a supported mode")
        if (
            isinstance(self.smoothing, bool)
            or not math.isfinite(self.smoothing)
            or self.smoothing <= 0
        ):
            raise ConfigurationError("TermFrequency.smoothing must be a finite number > 0")
        if self.unseen not in ("neutral", "floor"):
            raise ConfigurationError("TermFrequency.unseen must be 'neutral' or 'floor'")
        if self.total < 1 or not self.counts:
            raise ConfigurationError("TermFrequency needs at least one observed value")
        if sum(self.counts.values()) != self.total:
            raise ConfigurationError("TermFrequency counts do not sum to total")
        object.__setattr__(self, "counts", MappingProxyType(dict(self.counts)))
        denominator = self.denominator
        collision = sum(((c + self.smoothing) / denominator) ** 2 for c in self.counts.values())
        object.__setattr__(self, "_collision", collision)

    @classmethod
    def from_values(
        cls,
        values: Iterable[str | None],
        *,
        preprocess: Preprocess = "casefold",
        smoothing: float = 1.0,
        level: str = "exact",
        unseen: Unseen = "neutral",
    ) -> TermFrequency:
        """Count preprocessed, non-empty values. Missing and blank values are not counted."""
        counts: Counter[str] = Counter()
        for value in values:
            if value is None or not value.strip():
                continue
            counts[preprocess_value(value, preprocess)] += 1
        if not counts:
            raise ConfigurationError("no non-empty reference values to estimate frequencies from")
        return cls(
            level=level,
            preprocess=preprocess,
            smoothing=float(smoothing),
            unseen=unseen,
            total=sum(counts.values()),
            counts=dict(counts),
        )

    @property
    def distinct(self) -> int:
        return len(self.counts)

    @property
    def denominator(self) -> float:
        return self.total + self.smoothing * len(self.counts)

    @property
    def collision(self) -> float:
        """F = Σ_v f_v² over observed values."""
        return self._collision

    def frequency(self, value: str) -> float:
        """Smoothed frequency of a preprocessed value (unseen values get ``f_u``)."""
        count = self.counts.get(value, 0)
        return (count + self.smoothing) / self.denominator

    def adjustment_bits(self, value: str) -> tuple[float, str]:
        """``(log2(F / f_v²), status)`` for exact agreement on a preprocessed value.

        Status is ``observed``, ``unseen_neutral`` (adjustment 0) or ``unseen_floor``.
        """
        if value not in self.counts and self.unseen == "neutral":
            return 0.0, "unseen_neutral"
        f = self.frequency(value)
        status = "observed" if value in self.counts else "unseen_floor"
        return math.log(self.collision / (f * f)) / _LN2, status

    def summary(self) -> dict[str, object]:
        """Configuration and aggregate statistics only (no values). Safe to export."""
        return {
            "level": self.level,
            "preprocess": self.preprocess,
            "smoothing": self.smoothing,
            "unseen": self.unseen,
            "total": self.total,
            "distinct": self.distinct,
            "collision": float(f"{self.collision:.12g}"),
        }

    @property
    def digest(self) -> str:
        blob = json.dumps(self.summary(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return "tf1-" + hashlib.sha256(blob).hexdigest()[:16]


def preprocess_value(value: str, mode: Preprocess) -> str:
    return preprocess(value, mode)
