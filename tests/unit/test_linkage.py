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
    evaluate_blocking,
)
from idem.contracts import Record, RecordKey, make_records
from idem.errors import ConfigurationError, InputTypeError, InputValueError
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
    METHODS,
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


def test_candidate_limit_enforced_during_generation() -> None:
    """The limit is checked per pair, so one large block cannot allocate its full pair set first."""
    import tracemalloc

    def big(source: str) -> list[Record]:
        rows = [{"id": str(i), "zip": "1"} for i in range(600)]
        return make_records(rows, source=source, id_field="id", fields=["zip"])

    left, right = big("L"), big("R")  # one block -> 360,000 potential pairs
    gen = CandidateGenerator([ExactBlock("zip")], max_block_size=2_000, max_candidates=10)
    tracemalloc.start()
    try:
        with pytest.raises(CandidateLimitError, match="more than 10 candidates"):
            gen.generate(left, right)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 4 * 2**20  # building the full block pair set took ~43 MiB before the fix


def test_candidate_limit_boundary_counts_unique_pairs() -> None:
    rows = [{"id": str(i), "zip": "1", "name": "ACME"} for i in range(5)]
    recs = make_records(rows, source="s", id_field="id", fields=["zip", "name"])
    rules = [ExactBlock("zip"), PrefixBlock("name", 3)]  # both rules propose the same 10 pairs
    assert len(CandidateGenerator(rules, max_candidates=10).generate(recs)) == 10
    with pytest.raises(CandidateLimitError):
        CandidateGenerator(rules, max_candidates=9).generate(recs)


def test_multi_rule_union_matches_per_rule_sets() -> None:
    rows = [
        {"id": str(i), "zip": f"{i % 4}", "name": ["ACME CO", "ACME INC", "BETA", "ACMA"][i % 4]}
        for i in range(24)
    ]
    for mode in ("dedupe", "link"):
        if mode == "dedupe":
            args: tuple[list[Record], ...] = (
                make_records(rows, source="s", id_field="id", fields=["zip", "name"]),
            )
        else:
            args = (
                make_records(rows[:12], source="L", id_field="id", fields=["zip", "name"]),
                make_records(rows[12:], source="R", id_field="id", fields=["zip", "name"]),
            )
        rules = [
            ExactBlock("zip"),
            PrefixBlock("name", 3),
            InvertedIndexBlock("name"),
            SortedNeighborhood("name", 3),
        ]
        per_rule = {
            r.rule_id: {(p.left, p.right) for p in CandidateGenerator([r]).generate(*args)}
            for r in rules
        }
        cs = CandidateGenerator(rules).generate(*args)
        union = set().union(*per_rule.values())
        assert [(p.left, p.right) for p in cs] == sorted(union)
        for p in cs:
            assert p.rules == tuple(
                r.rule_id for r in rules if (p.left, p.right) in per_rule[r.rule_id]
            )
        for st in cs.stats.rules:
            others = set().union(*(v for k, v in per_rule.items() if k != st.rule_id))
            assert st.unique_pairs == len(per_rule[st.rule_id])
            assert st.exclusive_pairs == len(per_rule[st.rule_id] - others)


def test_blocking_recall() -> None:
    cs = CandidateGenerator([ExactBlock("zip")]).generate(LEFT, RIGHT)
    assert blocking_recall(cs, [(K("L", "1"), K("R", "9")), (K("L", "3"), K("R", "7"))]) == 0.5
    assert blocking_recall(cs, []) is None


def test_evaluate_blocking_reports_recall_and_missed_matches() -> None:
    rules = [ExactBlock("zip"), PrefixBlock("name", 4), SortedNeighborhood("city", 2)]
    many = make_records(
        [{"id": str(i), "name": f"Z{i}", "zip": "11111", "city": None} for i in range(4)],
        source="R",
        id_field="id",
        fields=F,
    )
    right = [*RIGHT, *many]
    left = [
        *LEFT,
        make_records(
            [{"id": "4", "name": "Q", "zip": "11111", "city": None}],
            source="L",
            id_field="id",
            fields=F,
        )[0],
    ]
    cs = CandidateGenerator(rules, max_block_size=4, oversized="skip").generate(left, right)
    truth = [
        (K("L", "1"), K("R", "9")),  # same zip and name prefix: found
        (K("L", "3"), K("R", "7")),  # left zip missing, different name, city window
        (K("L", "4"), K("R", "0")),  # shared zip block 11111 has 5 records > 4: skipped
    ]
    ev = evaluate_blocking(cs, truth, rules=rules, records=[*left, *right])
    assert (ev.labelled_pairs, ev.found, ev.missed) == (3, 1, 2)
    assert ev.recall == 1 / 3
    assert ev.pair_quality == 1 / ev.candidates
    assert ev.reduction_ratio == cs.stats.reduction_ratio and ev.skipped_blocks == 1
    assert ev.missed_pairs == ((K("L", "3"), K("R", "7")), (K("L", "4"), K("R", "0")))
    assert ev.rule_recall["exact:zip"] == 1 / 3 and ev.rule_recall["prefix:name:4"] == 1 / 3
    assert sum(ev.rule_exclusive_true.values()) == 0  # the one found pair came from two rules
    r37 = ev.missed_reasons[(K("L", "3"), K("R", "7"))]
    assert r37["exact:zip"] == "missing key (left)"
    assert r37["prefix:name:4"] == "different block keys"
    assert r37["sorted_neighborhood:city:2"] == "outside the sort window"
    r40 = ev.missed_reasons[(K("L", "4"), K("R", "0"))]
    assert r40["exact:zip"] == "shared block skipped as oversized"
    assert r40["sorted_neighborhood:city:2"] == "missing key (both)"
    assert "RecordKey" not in repr(ev) and "record_id" not in repr(ev)  # no keys in repr
    assert evaluate_blocking(cs, []).recall is None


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
    strict = UnionFind([1, 2], strict=True)
    with pytest.raises(KeyError) as err:
        strict.find(99)
    assert "99" not in str(err.value)
    with pytest.raises(KeyError):
        strict.union(1, 99)
    with pytest.raises(KeyError):
        strict.add(99)
    assert len(strict) == 2 and 99 not in strict


def test_node_limit_covers_constraint_records() -> None:
    a, b, c = K("s", "a"), K("s", "b"), K("s", "c")
    with pytest.raises(ConfigurationError, match="limited to 2 nodes"):
        Resolver(ResolutionPolicy(max_nodes=2, must_link=((b, c),))).resolve([a], [])
    for method in METHODS:
        if method == "one_to_one":
            continue
        res = Resolver(ResolutionPolicy(method, max_nodes=1, cannot_link=((b, c),))).resolve(
            [a], []
        )
        assert [x.members for x in res.clusters] == [(a,)]
        assert sum(x.size for x in res.clusters) <= 1
        assert res.warnings == [
            "cannot_link[0] names a record outside the node universe; constraint not applied"
        ]
    # A cannot-link between declared records is applied and produces no warning.
    res = Resolver(ResolutionPolicy(cannot_link=((a, b),))).resolve([a, b], [Edge.of(a, b, 0.99)])
    assert [x.size for x in res.clusters] == [1, 1] and not res.warnings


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


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), 1.5, -0.5])
def test_edge_rejects_invalid_scores(bad: float) -> None:
    a, b = K("s", "a"), K("s", "b")
    with pytest.raises(InputValueError):
        Edge.of(a, b, bad)
    with pytest.raises(InputValueError):
        Edge(a, b, bad)  # direct construction enforces the same contract


def test_edge_score_type_and_bounds() -> None:
    a, b = K("s", "a"), K("s", "b")
    assert Edge.of(a, b, 0).score == 0.0 and Edge.of(a, b, 1).score == 1.0
    for bad in ("0.9", None, True):
        with pytest.raises(InputTypeError):
            Edge(a, b, bad)  # type: ignore[arg-type]


def test_conflicts_are_structured_and_identifier_free() -> None:
    a, b, c = K("s", "alpha"), K("s", "bravo"), K("s", "charlie")
    edges = [Edge.of(a, b, 0.95), Edge.of(b, c, 0.9)]
    policy = ResolutionPolicy(
        "connected_components", 0.8, cannot_link=((a, c), (c, a), (a, K("s", "zulu")))
    )
    res = Resolver(policy).resolve([a, b, c], edges)
    assert res.conflicts == ["cluster 1: cannot_link[0] placed together by connected_components"]
    [evidence] = res.conflict_pairs
    assert (evidence.cluster_id, evidence.cannot_link_index, evidence.a, evidence.b) == (1, 0, a, c)
    for text in [*res.conflicts, *res.warnings, repr(evidence)]:
        assert "alpha" not in text and "charlie" not in text
    cluster = res.clusters[0]
    assert cluster.conflict and cluster.accepted_edges == 2 and cluster.min_edge_score == 0.9
    assert res.warnings == [
        "cannot_link[2] names a record outside the node universe; constraint not applied",
        "cluster 1: 1 member pair(s) linked only transitively",
    ]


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


def test_one_to_one_must_link_reserves_records() -> None:
    """A must-link pair is pre-assigned; the assignment must not give either record a second partner."""
    l1, l2, r1, r2 = K("L", "1"), K("L", "2"), K("R", "1"), K("R", "2")
    policy = ResolutionPolicy("one_to_one", 0.5, must_link=((l1, r1),))
    res = Resolver(policy).resolve([l1, l2, r1, r2], [Edge.of(l1, r2, 0.9), Edge.of(l2, r2, 0.6)])
    assert {tuple(c.members) for c in res.clusters} == {(l1, r1), (l2, r2)}
    assert all(sum(k.source == "L" for k in c.members) <= 1 for c in res.clusters)
    assert all(sum(k.source == "R" for k in c.members) <= 1 for c in res.clusters)
    reasons = {(r.edge.a, r.edge.b): r.reason for r in res.rejected}
    assert reasons[(l1, r2)] == "record already paired by a must-link pair"
    # A must-link edge that was scored is reported as accepted, not re-assigned.
    res2 = Resolver(policy).resolve([l1, r1, r2], [Edge.of(l1, r1, 0.7), Edge.of(l1, r2, 0.95)])
    assert {tuple(c.members) for c in res2.clusters} == {(l1, r1), (r2,)}
    assert Edge.of(l1, r1, 0.7) in res2.accepted


def test_one_to_one_rejects_incompatible_must_link() -> None:
    l1, l2, r1, r2 = K("L", "1"), K("L", "2"), K("R", "1"), K("R", "2")
    nodes = [l1, l2, r1, r2]
    with pytest.raises(ConfigurationError, match=r"must_link\[1\] reuses a record"):
        Resolver(ResolutionPolicy("one_to_one", must_link=((l1, r1), (l1, r2)))).resolve(nodes, [])
    with pytest.raises(ConfigurationError, match=r"must_link\[1\] reuses a record"):
        Resolver(ResolutionPolicy("one_to_one", must_link=((l1, r1), (r1, l2)))).resolve(nodes, [])
    with pytest.raises(ConfigurationError, match="same source") as err:
        Resolver(ResolutionPolicy("one_to_one", must_link=((l1, l2),))).resolve(nodes, [])
    assert "L" not in str(err.value).replace("one_to_one", "")  # no record identifiers leaked
    # Repeating the same pair (either orientation) is not a conflict.
    ok = Resolver(ResolutionPolicy("one_to_one", must_link=((l1, r1), (r1, l1)))).resolve(nodes, [])
    assert {tuple(c.members) for c in ok.clusters} == {(l1, r1), (l2,), (r2,)}
    # Other methods keep many-to-many semantics for must-link.
    multi = ResolutionPolicy("single_linkage", must_link=((l1, r1), (l1, r2)))
    assert [c.size for c in Resolver(multi).resolve(nodes, []).clusters] == [3, 1]


def test_transitively_contradictory_constraints_rejected() -> None:
    a, b, c, d = K("s", "a"), K("s", "b"), K("s", "c"), K("s", "d")
    with pytest.raises(ConfigurationError, match="both must-link and cannot-link"):
        ResolutionPolicy(must_link=((a, b),), cannot_link=((b, a),))
    for method in METHODS:
        with pytest.raises(ConfigurationError, match=r"unsatisfiable.*cannot_link\[1\]") as err:
            ResolutionPolicy(method, must_link=((a, b), (c, b)), cannot_link=((a, d), (c, a)))
        assert "'a'" not in str(err.value) and "'c'" not in str(err.value)
    # Longer chain, either pair orientation.
    with pytest.raises(ConfigurationError, match="unsatisfiable"):
        ResolutionPolicy(must_link=((a, b), (c, d), (b, c)), cannot_link=((d, a),))
    with pytest.raises(ConfigurationError, match="with itself"):
        ResolutionPolicy(cannot_link=((a, a),))
    # Consistent constraints still resolve; the forbidden pair is kept apart.
    ok = ResolutionPolicy(
        "connected_components", 0.8, must_link=((a, b),), cannot_link=((a, c), (b, d))
    )
    res = Resolver(ok).resolve([a, b, c, d], [])
    assert [c_.members for c_ in res.clusters] == [(a, b), (c,), (d,)]
    assert not res.conflicts


def test_must_link_endpoint_outside_nodes_is_added() -> None:
    a, b = K("s", "a"), K("s", "b")
    res = Resolver(ResolutionPolicy("single_linkage", must_link=((a, b),))).resolve([a], [])
    assert [c.members for c in res.clusters] == [(a, b)]


def test_one_to_one_componentwise_equals_dense_optimum() -> None:
    import random

    rng = random.Random(7)
    for _ in range(30):
        left = [K("L", str(i)) for i in range(rng.randint(1, 9))]
        right = [K("R", str(j)) for j in range(rng.randint(1, 9))]
        weights: list[list[float | None]] = [
            [round(rng.uniform(0.5, 1.0), 6) if rng.random() < 0.3 else None for _ in right]
            for _ in left
        ]
        edges = [
            Edge.of(lk, rk, w)
            for lk, row in zip(left, weights, strict=True)
            for rk, w in zip(right, row, strict=True)
            if w is not None
        ]
        dense_total = sum(w for _, _, w in assign(weights))
        res = Resolver(ResolutionPolicy("one_to_one", 0.5)).resolve(left + right, edges)
        assert abs(sum(e.score for e in res.accepted) - dense_total) < 1e-9
        for c in res.clusters:
            assert sum(k.source == "L" for k in c.members) <= 1
            assert sum(k.source == "R" for k in c.members) <= 1


def test_one_to_one_assignment_limit_is_explicit_and_per_component() -> None:
    # 1,000 disjoint pairs = 2,000 records: far above the per-component limit in total, but
    # every component is 1 + 1, so it runs (the old dense matrix would have been 1,000 x 1,000).
    n = 1_000
    left = [K("L", f"{i:04d}") for i in range(n)]
    right = [K("R", f"{i:04d}") for i in range(n)]
    edges = [Edge.of(a, b, 0.9) for a, b in zip(left, right, strict=True)]
    res = Resolver(ResolutionPolicy("one_to_one", 0.5, max_assignment_size=4)).resolve(
        left + right, edges
    )
    assert len(res.accepted) == n and all(c.size == 2 for c in res.clusters)
    # One component of 3 + 3 records exceeds a limit of 5: rejected, never silently raised.
    star = [K("L", "a"), K("L", "b"), K("L", "c")]
    targets = [K("R", "x"), K("R", "y"), K("R", "z")]
    dense = [Edge.of(a, b, 0.8) for a in star for b in targets]
    policy = ResolutionPolicy("one_to_one", 0.5, max_assignment_size=5)
    with pytest.raises(ConfigurationError, match=r"3 \+ 3 records, above max_assignment_size=5"):
        Resolver(policy).resolve(star + targets, dense)
    assert (
        len(
            Resolver(ResolutionPolicy("one_to_one", 0.5, max_assignment_size=6))
            .resolve(star + targets, dense)
            .accepted
        )
        == 3
    )
    # Records without an eligible edge never count toward the limit.
    lonely = [K("L", f"z{i}") for i in range(50)]
    res = Resolver(ResolutionPolicy("one_to_one", 0.5, max_assignment_size=2)).resolve(
        [*lonely, K("L", "a"), K("R", "x")], [Edge.of(K("L", "a"), K("R", "x"), 0.9)]
    )
    assert len(res.accepted) == 1
    for bad in (0, 1):
        with pytest.raises(ConfigurationError, match="max_assignment_size"):
            ResolutionPolicy("one_to_one", max_assignment_size=bad)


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
