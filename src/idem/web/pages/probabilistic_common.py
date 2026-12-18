"""Shared state for the probabilistic linkage screens: session-only datasets, pairs and models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from idem.blocking import CandidateSet
from idem.contracts.linkage import RecordKey
from idem.web import adapters_probabilistic as P
from idem.web.session import Session

PAIR_LIMIT = 300


@dataclass(frozen=True, slots=True)
class Bundle:
    ds: P.Dataset
    cs: CandidateSet
    pairs: tuple[tuple[RecordKey, RecordKey], ...]


def probabilistic_store(session: Session) -> dict[str, Any]:
    """Per-tab store for the latest model, pipeline result and similar session objects."""
    store: dict[str, Any] = session.cache.setdefault("probabilistic", {})
    return store


def dataset_cache(session: Session, key: str) -> Bundle:
    store = session.cache.setdefault("datasets", {})
    if key not in store:
        ds = P.dataset(key)
        cs = P.candidates_for(ds)
        store[key] = Bundle(ds, cs, tuple((p.left, p.right) for p in cs.pairs))
    bundle: Bundle = store[key]
    return bundle


def pair_options(bundle: Bundle) -> dict[str, tuple[str, tuple[RecordKey, RecordKey]]]:
    """Select options: index -> (label, pair). Labels show the synthetic truth, not a prediction."""
    truth = set(bundle.ds.truth)
    out: dict[str, tuple[str, tuple[RecordKey, RecordKey]]] = {}
    for index, pair in enumerate(bundle.pairs[:PAIR_LIMIT]):
        tag = "labelled match" if pair in truth else "labelled non-match"
        out[str(index)] = (f"{pair[0].record_id} ↔ {pair[1].record_id} · {tag}", pair)
    return out


def default_pair_index(bundle: Bundle) -> str:
    truth = set(bundle.ds.truth)
    for index, pair in enumerate(bundle.pairs[:PAIR_LIMIT]):
        if pair in truth:
            return str(index)
    return "0"
