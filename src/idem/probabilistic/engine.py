"""Fellegi–Sunter as a :class:`~idem.matching.engine.MatchingEngine` (0.4).

The engine compares each candidate pair under the model's comparator and scores it. It keeps no
state between calls. Records are read, never stored.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping

from idem.contracts.linkage import CandidatePair, Record, RecordKey
from idem.errors import InputValueError
from idem.probabilistic.model import FellegiSunterModel, FSScore


class FellegiSunterEngine:
    """Scores candidate pairs with a :class:`FellegiSunterModel`."""

    __slots__ = ("_model",)
    _model: FellegiSunterModel

    def __init__(self, model: FellegiSunterModel) -> None:
        if not isinstance(model, FellegiSunterModel):
            raise InputValueError("FellegiSunterEngine needs a FellegiSunterModel")
        object.__setattr__(self, "_model", model)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("FellegiSunterEngine is immutable")

    @property
    def model(self) -> FellegiSunterModel:
        return self._model

    @property
    def fingerprint(self) -> str:
        return self._model.fingerprint

    def iter_score(
        self, candidates: Iterable[CandidatePair], records: Mapping[RecordKey, Record]
    ) -> Iterator[FSScore]:
        comparator = self._model.comparator
        for pair in candidates:
            try:
                left, right = records[pair.left], records[pair.right]
            except KeyError as exc:
                raise InputValueError(
                    f"candidate refers to unknown record {exc.args[0]!s}"
                ) from None
            vector = comparator.compare_pair(left, right)
            yield self._model.score(vector, (left, right), rules=pair.rules)

    def score(
        self, candidates: Iterable[CandidatePair], records: Mapping[RecordKey, Record]
    ) -> list[FSScore]:
        """Materialized and sorted by posterior probability (desc), then keys."""
        out = list(self.iter_score(candidates, records))
        out.sort(key=FSScore.sort_key)
        return out
