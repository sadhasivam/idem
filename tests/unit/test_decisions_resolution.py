"""Score-type binding, engines and the decision-to-resolution bridge (0.4)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import pytest

from idem.comparison import AtLeast, Comparator, ComparisonSpec, Exact, Level
from idem.contracts.linkage import CandidatePair, Record, RecordKey
from idem.errors import ConfigurationError, InputValueError
from idem.matching import (
    DecisionPolicy,
    FieldComparison,
    Matcher,
    MatchingEngine,
    PairScore,
)
from idem.probabilistic import FellegiSunterEngine, FellegiSunterModel
from idem.resolution import Edge, ResolutionPolicy, Resolver, decisions_to_edges


def k(source: str, rid: str) -> RecordKey:
    return RecordKey(source, rid)


def r(source: str, rid: str, **fields: str | None) -> Record:
    return Record(k(source, rid), fields)


def fs_model() -> FellegiSunterModel:
    comparator = Comparator(
        [
            ComparisonSpec(
                "name",
                (Level("exact", Exact()), Level("near", AtLeast(0.9)), Level("other", None)),
                "similarity.jaro_winkler",
            )
        ]
    )
    return FellegiSunterModel(
        comparator,
        m={"name": {"exact": 0.9, "near": 0.07, "other": 0.03}},
        u={"name": {"exact": 0.01, "near": 0.04, "other": 0.95}},
        prior=0.05,
        prior_scope="all_pairs",
    )


RECORDS = {
    k("a", "1"): r("a", "1", name="Acme Widgets"),
    k("a", "2"): r("a", "2", name="Acme Widgets"),
    k("b", "1"): r("b", "1", name="Acme Widgets"),
    k("b", "2"): r("b", "2", name="Acme Widgets Ltd"),
    k("b", "3"): r("b", "3", name="Zyx Quantum"),
}
CANDIDATES = [
    CandidatePair(k("a", "1"), k("b", "1")),
    CandidatePair(k("a", "1"), k("b", "2")),
    CandidatePair(k("a", "2"), k("b", "1")),
    CandidatePair(k("a", "2"), k("b", "3")),
]


def test_match_weight_policies_are_refused() -> None:
    with pytest.raises(ConfigurationError, match="log2 likelihood ratio"):
        DecisionPolicy(accept=3.0, score_type="fs_match_weight")
    with pytest.raises(ConfigurationError, match="unsupported"):
        DecisionPolicy(accept=0.5, score_type="made_up")


def test_policy_refuses_scores_of_another_type() -> None:
    engine = FellegiSunterEngine(fs_model())
    scores = engine.score(CANDIDATES, RECORDS)
    weighted = DecisionPolicy(accept=0.8)  # default weighted_similarity
    with pytest.raises(ConfigurationError, match="bound to"):
        weighted.decide_pair(scores[0])
    probability = DecisionPolicy(accept=0.5, score_type="fs_posterior_probability")
    assert probability.decide_pair(scores[0]) is not None


def test_policy_binds_to_model_fingerprint() -> None:
    model = fs_model()
    engine = FellegiSunterEngine(model)
    scores = engine.score(CANDIDATES, RECORDS)
    bound = DecisionPolicy(
        accept=0.5, score_type="fs_posterior_probability", reviewed_fingerprint=model.fingerprint
    )
    bound.decide_pair(scores[0])
    other = fs_model().with_frequency({})  # same parameters, same fingerprint
    assert other.fingerprint == model.fingerprint
    different = FellegiSunterModel(
        model.comparator,
        m={"name": {"exact": 0.8, "near": 0.1, "other": 0.1}},
        u={"name": {"exact": 0.01, "near": 0.04, "other": 0.95}},
        prior=0.05,
        prior_scope="all_pairs",
    )
    stale = FellegiSunterEngine(different).score(CANDIDATES, RECORDS)[0]
    with pytest.raises(ConfigurationError, match="reviewed"):
        bound.decide_pair(stale)


def test_decisions_become_edges_only_for_accepted_pairs() -> None:
    engine = FellegiSunterEngine(fs_model())
    scores = engine.score(CANDIDATES, RECORDS)
    # Exact name agreement scores about 0.83; the near match about 0.4 (REVIEW).
    policy = DecisionPolicy(accept=0.8, review=0.3, score_type="fs_posterior_probability")
    selection = decisions_to_edges(scores, policy)
    assert selection.score_type == "fs_posterior_probability"
    assert selection.config_fingerprint == engine.fingerprint
    assert set(selection.counts) == {"ACCEPT", "REVIEW", "REJECT", "INSUFFICIENT_EVIDENCE"}
    accepted = {(e.a, e.b) for e in selection.edges}
    assert (k("a", "1"), k("b", "1")) in accepted
    assert all(0.0 <= e.score <= 1.0 for e in selection.edges)
    with_review = decisions_to_edges(scores, policy, include_review=True)
    assert len(with_review.edges) == len(selection.edges) + sum(
        1 for s in scores if policy.decide_pair(s).value == "REVIEW"
    )
    assert selection.review_excluded == with_review.counts["REVIEW"]


def test_mixed_score_types_or_configurations_are_refused() -> None:
    fs_scores = FellegiSunterEngine(fs_model()).score(CANDIDATES, RECORDS)
    matcher = Matcher([FieldComparison("name", "similarity.jaro_winkler", 1.0)])
    weighted_scores = matcher.score(CANDIDATES, RECORDS)
    policy = DecisionPolicy(accept=0.5)
    with pytest.raises(ConfigurationError, match="one score type"):
        decisions_to_edges([*weighted_scores, *fs_scores], policy)


def test_weighted_matcher_is_a_matching_engine_and_feeds_resolution() -> None:
    engine: MatchingEngine = Matcher([FieldComparison("name", "similarity.jaro_winkler", 1.0)])
    scores: list[PairScore] = engine.score(CANDIDATES, RECORDS)  # type: ignore[assignment]
    selection = decisions_to_edges(scores, DecisionPolicy(accept=0.95))
    assert selection.score_type == "weighted_similarity"
    resolved = Resolver(ResolutionPolicy(method="connected_components", threshold=0.0)).resolve(
        RECORDS, selection.edges
    )
    big = max(resolved.clusters, key=lambda c: c.size)
    assert big.size == 4  # a1, a2, b1, b2 chained by accepted edges; b3 stays alone
    assert resolved.singletons == [k("b", "3")]


def test_probability_edges_flow_through_one_to_one_assignment() -> None:
    engine = FellegiSunterEngine(fs_model())
    scores = engine.score(CANDIDATES, RECORDS)
    selection = decisions_to_edges(
        scores, DecisionPolicy(accept=0.0, score_type="fs_posterior_probability")
    )
    resolution = Resolver(
        ResolutionPolicy(method="one_to_one", threshold=0.0, max_assignment_size=50)
    ).resolve(RECORDS, selection.edges)
    matched = [e for e in resolution.accepted]
    assert len({e.a for e in matched}) == len(matched)  # at most one partner per left record
    assert len({e.b for e in matched}) == len(matched)


class ThirdPartyEngine:
    """A custom engine satisfies the protocol without inheriting from IDEM."""

    @property
    def fingerprint(self) -> str:
        return "custom-1"

    def score(
        self, candidates: Iterable[CandidatePair], records: Mapping[RecordKey, Record]
    ) -> list[PairScore]:
        out = []
        for pair in candidates:
            same = records[pair.left].get("name") == records[pair.right].get("name")
            out.append(
                PairScore(
                    pair.left,
                    pair.right,
                    1.0 if same else 0.0,
                    "SCORED",
                    (),
                    1.0,
                    score_type="weighted_similarity",
                    config_fingerprint="custom-1",
                )
            )
        return out


def test_custom_engine_plugs_into_decisions_without_registration() -> None:
    engine: MatchingEngine = ThirdPartyEngine()
    scores = engine.score(CANDIDATES, RECORDS)
    selection = decisions_to_edges(scores, DecisionPolicy(accept=0.5))
    assert {(e.a, e.b) for e in selection.edges} == {
        (k("a", "1"), k("b", "1")),
        (k("a", "2"), k("b", "1")),
    }
    assert selection.config_fingerprint == "custom-1"


def test_edge_refuses_scores_outside_probability_range() -> None:
    with pytest.raises(ConfigurationError):
        DecisionPolicy(accept=1.5)
    with pytest.raises(InputValueError):
        Edge.of(k("a", "1"), k("b", "1"), 2.0)


def test_empty_selection_is_well_formed() -> None:
    empty = decisions_to_edges([], DecisionPolicy(accept=0.5))
    assert empty.edges == () and empty.score_type is None
    assert all(v == 0 for v in empty.counts.values())
