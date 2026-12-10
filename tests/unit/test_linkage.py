"""Blocking, matching, evaluation and resolution."""

from __future__ import annotations

import pytest

from idem.blocking import (
    CandidateGenerator,
    CandidateLimitError,
    CompositeBlock,
    ExactBlock,
    InvertedIndexBlock,
    OversizedBlockError,
    PhoneticBlock,
    PrefixBlock,
    SortedNeighborhood,
    blocking_recall,
)
from idem.contracts import Record, RecordKey, make_records
from idem.errors import ConfigurationError, InputValueError
from idem.evaluation import confusion, threshold_curve
from idem.matching import (
    Condition,
    Decision,
    DecisionPolicy,
    DeterministicMatcher,
    DeterministicRule,
    FieldComparison,
    Matcher,
    top_k_per_left,
)
from idem.resolution import (
    Edge,
    ResolutionPolicy,
    Resolver,
    UnionFind,
    assign,
    connected_components,
)

F = ["name", "zip", "city"]
LEFT = make_records(
    [
        {"id": "1", "name": "Acme Corp", "zip": "19103", "city": "Philadelphia"},
        {"id": "2", "name": "Globex", "zip": "02108", "city": "Boston"},
        {"id": "3", "name": "Initech", "zip": None, "city": "Austin"},
    ],
    source="L",
    id_field="id",
    fields=F,
)
RIGHT = make_records(
    [
        {"id": "9", "name": "ACME Corporation", "zip": "19103", "city": "Philadelphia"},
        {"id": "8", "name": "Globex Inc", "zip": "02108", "city": "Boston"},
        {"id": "7", "name": "Umbrella", "zip": "19103", "city": "Philadelphia"},
    ],
    source="R",
    id_field="id",
    fields=F,
)
K = RecordKey


def test_records_contract() -> None:
    with pytest.raises(InputValueError):
        make_records([{"id": "1"}, {"id": "1"}], source="s", id_field="id", fields=[])
    with pytest.raises(InputValueError):
        make_records([{"id": ""}], source="s", id_field="id", fields=[])
    rec = Record(K("s", "0"), {"a": "  ", "b": "x"})
    assert rec.get("a") is None and rec.get("b") == "x"
    assert "x" not in repr(rec)


def test_exact_block_link_and_provenance() -> None:
    cs = CandidateGenerator([ExactBlock("zip"), PrefixBlock("name", 3)]).generate(LEFT, RIGHT)
    pairs = {(str(p.left), str(p.right)): p.rules for p in cs}
    assert pairs[("L:1", "R:9")] == ("exact:zip", "prefix:name:3")
    assert pairs[("L:1", "R:7")] == ("exact:zip",)
    assert cs.stats.total_possible_pairs == 9
    assert cs.stats.unique_candidates == len(cs)
    zip_stats = cs.stats.rules[0]
    assert zip_stats.records_without_key == 1  # missing zip never forms a block


def test_dedupe_canonical_pairs_no_self() -> None:
    recs = LEFT + make_records(
        [{"id": "4", "name": "Acme Co", "zip": "19103", "city": "X"}],
        source="L2",
        id_field="id",
        fields=F,
    )
    cs = CandidateGenerator([ExactBlock("zip")]).generate(recs)
    assert all(p.left < p.right for p in cs)
    assert cs.stats.mode == "dedupe"


def test_other_rules() -> None:
    assert CompositeBlock("zip", "city").keys(LEFT[2]) == frozenset()
    assert PhoneticBlock("name").keys(LEFT[0]) == frozenset({"A250"})
    assert InvertedIndexBlock("name").keys(RIGHT[0]) == frozenset({"acme", "corporation"})
    cs = CandidateGenerator([SortedNeighborhood("name", 2)]).generate(LEFT, RIGHT)
    assert all(p.left.source == "L" and p.right.source == "R" for p in cs)


def test_oversized_and_limits() -> None:
    many = make_records(
        [{"id": str(i), "zip": "1"} for i in range(5)], source="s", id_field="id", fields=["zip"]
    )
    with pytest.raises(OversizedBlockError):
        CandidateGenerator([ExactBlock("zip")], max_block_size=3).generate(many)
    skipped = CandidateGenerator([ExactBlock("zip")], max_block_size=3, oversized="skip").generate(
        many
    )
    assert len(skipped) == 0 and skipped.stats.skipped_blocks[0].potential_pairs == 10
    with pytest.raises(CandidateLimitError):
        CandidateGenerator([ExactBlock("zip")], max_candidates=3).generate(many)
    with pytest.raises(ConfigurationError):
        CandidateGenerator([ExactBlock("zip"), ExactBlock("zip")])


def test_blocking_recall() -> None:
    cs = CandidateGenerator([ExactBlock("zip")]).generate(LEFT, RIGHT)
    assert blocking_recall(cs, [(K("L", "1"), K("R", "9")), (K("L", "3"), K("R", "7"))]) == 0.5
    assert blocking_recall(cs, []) is None


def test_weighted_matcher_and_missing_policies() -> None:
    comps = [FieldComparison("name", "jaro_winkler", 0.6), FieldComparison("zip", "exact", 0.4)]
    left, right = LEFT[2], RIGHT[2]  # left zip missing
    renorm = Matcher(comps).compare_pair(left, right)
    assert renorm.status == "SCORED" and renorm.effective_denominator == pytest.approx(0.6)
    penal = Matcher(comps, missing_policy="penalize").compare_pair(left, right)
    assert penal.effective_denominator == pytest.approx(1.0)
    assert (
        Matcher(comps, missing_policy="abstain").compare_pair(left, right).status
        == "INSUFFICIENT_EVIDENCE"
    )
    strict = Matcher(comps, min_weight_fraction=0.7).compare_pair(left, right)
    assert strict.score is None
    full = Matcher(comps).compare_pair(LEFT[0], RIGHT[0])
    assert sum(
        c.contribution for c in full.contributions
    ) / full.effective_denominator == pytest.approx(full.score)


def test_matcher_rejects_bad_config() -> None:
    with pytest.raises(ConfigurationError):
        FieldComparison("name", "jaro", weight=0)
    with pytest.raises(ConfigurationError):
        Matcher([FieldComparison("name", "distance.levenshtein")])
    with pytest.raises(ConfigurationError):
        Matcher([FieldComparison("name", "soundex")])
    with pytest.raises(ConfigurationError):
        Matcher([FieldComparison("name", "no_such_algo")])


def test_match_end_to_end_ordering_and_topk() -> None:
    m = Matcher(
        [FieldComparison("name", "jaro_winkler", 0.7), FieldComparison("zip", "exact", 0.3)]
    )
    result = m.match(LEFT, RIGHT, blocking=[ExactBlock("zip"), PrefixBlock("name", 3)])
    scores = [s.score for s in result.scores]
    assert scores == sorted(scores, reverse=True)
    top = top_k_per_left(result.scores, 1)
    assert len({s.left for s in top}) == len(top)


def test_deterministic_rules() -> None:
    dm = DeterministicMatcher(
        [DeterministicRule("zip+name", (Condition("zip"), Condition("name", "jaro_winkler", 0.8)))]
    )
    assert dm.evaluate(LEFT[0], RIGHT[0]).matched
    out = dm.evaluate(LEFT[2], RIGHT[2])
    assert not out.matched and "missing" in out.reasons[0]


def test_decision_policy() -> None:
    p = DecisionPolicy(accept=0.9, review=0.75)
    assert [p.decide(x) for x in (0.95, 0.8, 0.1, None)] == [
        Decision.ACCEPT,
        Decision.REVIEW,
        Decision.REJECT,
        Decision.INSUFFICIENT_EVIDENCE,
    ]
    with pytest.raises(ConfigurationError):
        DecisionPolicy(accept=0.5, review=0.8)


def test_evaluation() -> None:
    a, b, c = K("L", "1"), K("R", "9"), K("R", "7")
    conf = confusion([(a, b), (a, c)], [(a, b)], universe=5)
    assert (conf.true_positive, conf.false_positive, conf.false_negative, conf.true_negative) == (
        1,
        1,
        0,
        3,
    )
    assert conf.precision == 0.5 and conf.recall == 1.0
    curve = threshold_curve([((a, b), 0.9), ((a, c), 0.5)], [(a, b)], [0.4, 0.8])
    assert [p.precision for p in curve] == [0.5, 1.0]


def test_union_find_deterministic() -> None:
    uf = UnionFind([3, 1, 2])
    uf.union(3, 2)
    assert uf.find(3) == 2 and uf.groups() == [[1], [2, 3]]
    assert connected_components([1, 2, 3, 4], [(4, 3)]) == [[1], [2], [3, 4]]


def test_resolution_cannot_link_and_transitive_warning() -> None:
    a, b, c = K("s", "a"), K("s", "b"), K("s", "c")
    edges = [Edge.of(a, b, 0.95), Edge.of(b, c, 0.9)]
    cc = Resolver(ResolutionPolicy("connected_components", 0.8, cannot_link=((a, c),))).resolve(
        [a, b, c], edges
    )
    assert cc.clusters[0].size == 3 and cc.conflicts and cc.clusters[0].transitive
    sl = Resolver(ResolutionPolicy("single_linkage", 0.8, cannot_link=((a, c),))).resolve(
        [a, b, c], edges
    )
    assert sorted(c_.size for c_ in sl.clusters) == [1, 2] and not sl.conflicts
    assert any("cannot-link" in r.reason for r in sl.rejected)


def test_complete_vs_average_linkage() -> None:
    a, b, c = K("s", "a"), K("s", "b"), K("s", "c")
    edges = [Edge.of(a, b, 0.95), Edge.of(b, c, 0.9), Edge.of(a, c, 0.85)]
    comp = Resolver(ResolutionPolicy("complete_linkage", 0.86)).resolve([a, b, c], edges)
    avg = Resolver(ResolutionPolicy("average_linkage", 0.86)).resolve([a, b, c], edges)
    assert sorted(x.size for x in comp.clusters) == [1, 2]
    assert [x.size for x in avg.clusters] == [3]


def test_hungarian_assignment() -> None:
    assert assign([[0.9, 0.8], [0.85, None]]) == [(0, 1, 0.8), (1, 0, 0.85)]
    assert assign([[None]]) == []
    assert assign([[4, 1, 3], [2, 0, 5], [3, 2, 2]]) == [(0, 0, 4.0), (1, 2, 5.0), (2, 1, 2.0)]
    l1, l2, r1, r2 = K("L", "1"), K("L", "2"), K("R", "1"), K("R", "2")
    res = Resolver(ResolutionPolicy("one_to_one", 0.5)).resolve(
        [l1, l2, r1, r2], [Edge.of(l1, r1, 0.9), Edge.of(l1, r2, 0.8), Edge.of(l2, r1, 0.85)]
    )
    assert {tuple(c.members) for c in res.clusters} == {(l1, r2), (l2, r1)}


def test_shared_address_does_not_force_merge() -> None:
    """Same address, different names: the weighted score must not reach ACCEPT (it may need review)."""
    recs = make_records(
        [
            {"id": "1", "name": "Acme", "zip": "19103", "city": "X"},
            {"id": "2", "name": "Umbrella", "zip": "19103", "city": "X"},
        ],
        source="s",
        id_field="id",
        fields=F,
    )
    m = Matcher(
        [
            FieldComparison("name", "jaro_winkler", 0.6),
            FieldComparison("zip", "exact", 0.2),
            FieldComparison("city", "exact", 0.2),
        ]
    )
    score = m.compare_pair(recs[0], recs[1]).score
    assert score is not None and DecisionPolicy(0.9, 0.75).decide(score) is not Decision.ACCEPT
