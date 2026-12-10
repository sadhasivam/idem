"""Deterministic property tests for resolution constraints (seeded random graphs, no Hypothesis).

Every case is reproducible from its seed. Properties are only those the methods guarantee.
"""

from __future__ import annotations

import random
from itertools import combinations, pairwise

import pytest

from idem.contracts import RecordKey
from idem.errors import ConfigurationError
from idem.resolution import METHODS, Edge, ResolutionPolicy, Resolver
from idem.resolution.union_find import UnionFind

K = RecordKey
SEEDS = range(40)
THRESHOLD = 0.7


def graph(
    seed: int, n: int = 12, density: float = 0.3, sources: tuple[str, ...] = ("s",)
) -> tuple[list[RecordKey], list[Edge]]:
    rng = random.Random(seed)
    nodes = [K(sources[i % len(sources)], f"{i:02d}") for i in range(n)]
    edges = [
        Edge.of(a, b, round(rng.uniform(0.4, 1.0), 4))
        for a, b in combinations(nodes, 2)
        if rng.random() < density and (len(sources) == 1 or a.source != b.source)
    ]
    return nodes, edges


def consistent_constraints(
    seed: int, nodes: list[RecordKey], n_must: int = 2, n_cannot: int = 3
) -> tuple[tuple[tuple[RecordKey, RecordKey], ...], tuple[tuple[RecordKey, RecordKey], ...]]:
    rng = random.Random(seed * 7919)
    must = tuple(tuple(rng.sample(nodes, 2)) for _ in range(n_must))
    closure: UnionFind[RecordKey] = UnionFind(nodes)
    for a, b in must:
        closure.union(a, b)
    cannot: list[tuple[RecordKey, RecordKey]] = []
    while len(cannot) < n_cannot:
        a, b = rng.sample(nodes, 2)
        if not closure.connected(a, b) and {a, b} not in [set(p) for p in cannot]:
            cannot.append((a, b))
    return must, tuple(cannot)  # type: ignore[return-value]


def signature(res: object) -> tuple[object, ...]:
    r = res  # Resolution
    return (
        [c.members for c in r.clusters],  # type: ignore[attr-defined]
        sorted((e.a, e.b) for e in r.accepted),  # type: ignore[attr-defined]
        sorted((x.edge.a, x.edge.b, x.reason) for x in r.rejected),  # type: ignore[attr-defined]
    )


GENERAL = [m for m in METHODS if m != "one_to_one"]


@pytest.mark.parametrize("method", GENERAL)
@pytest.mark.parametrize("seed", SEEDS)
def test_partition_determinism_and_constraints(method: str, seed: int) -> None:
    nodes, edges = graph(seed)
    must, cannot = consistent_constraints(seed, nodes)
    policy = ResolutionPolicy(method, THRESHOLD, must_link=must, cannot_link=cannot)  # type: ignore[arg-type]
    res = Resolver(policy).resolve(nodes, edges)

    # Partition: every node in exactly one cluster; representative = smallest member.
    members = [k for c in res.clusters for k in c.members]
    assert sorted(members) == sorted(nodes) and len(members) == len(set(members))
    assert all(c.representative == min(c.members) for c in res.clusters)

    # Determinism under input permutation.
    rng = random.Random(seed + 1)
    shuffled_nodes, shuffled_edges = nodes[:], edges[:]
    rng.shuffle(shuffled_nodes)
    rng.shuffle(shuffled_edges)
    again = Resolver(policy).resolve(shuffled_nodes, shuffled_edges)
    assert signature(again) == signature(res)

    # Must-link is always honoured.
    for a, b in must:
        assert res.cluster_of(a) is res.cluster_of(b)

    # Cannot-link: never together, except connected_components, which reports every violation.
    together = [(a, b) for a, b in cannot if res.cluster_of(a) is res.cluster_of(b)]
    if method == "connected_components":
        assert len(res.conflicts) == len(together)
        for a, _ in together:
            cluster = res.cluster_of(a)
            assert cluster is not None and cluster.conflict
    else:
        assert together == [] and res.conflicts == []

    # Transitive flag: size >= 3 and at least one member pair without a direct accepted edge.
    accepted = {frozenset((e.a, e.b)) for e in res.accepted}
    for c in res.clusters:
        missing = any(frozenset(p) not in accepted for p in combinations(c.members, 2))
        assert c.transitive == (c.size >= 3 and missing)


@pytest.mark.parametrize("seed", SEEDS)
def test_linkage_criteria_hold_without_must_link(seed: int) -> None:
    nodes, edges = graph(seed, density=0.5)
    score = {frozenset((e.a, e.b)): e.score for e in edges}
    complete = Resolver(ResolutionPolicy("complete_linkage", THRESHOLD)).resolve(nodes, edges)
    for c in complete.clusters:
        for a, b in combinations(c.members, 2):
            assert score.get(frozenset((a, b)), 0.0) >= THRESHOLD
    average = Resolver(ResolutionPolicy("average_linkage", THRESHOLD)).resolve(nodes, edges)
    for c in average.clusters:
        if c.size > 1:
            pairs = [score.get(frozenset(p), 0.0) for p in combinations(c.members, 2)]
            assert sum(pairs) / len(pairs) >= THRESHOLD - 1e-12


@pytest.mark.parametrize("seed", SEEDS)
def test_single_linkage_refines_as_threshold_rises(seed: int) -> None:
    nodes, edges = graph(seed, density=0.4)
    low = Resolver(ResolutionPolicy("single_linkage", 0.6)).resolve(nodes, edges)
    high = Resolver(ResolutionPolicy("single_linkage", 0.8)).resolve(nodes, edges)
    for c in high.clusters:
        parent = low.cluster_of(c.members[0])
        assert parent is not None and set(c.members) <= set(parent.members)
    # Unconstrained single linkage equals connected components over edges >= threshold.
    cc = Resolver(ResolutionPolicy("connected_components", 0.8)).resolve(nodes, edges)
    assert [c.members for c in cc.clusters] == [c.members for c in high.clusters]


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("seed", SEEDS)
def test_transitively_contradictory_constraints_always_rejected(method: str, seed: int) -> None:
    rng = random.Random(seed)
    nodes = [K("L" if i % 2 == 0 else "R", f"{i:02d}") for i in range(10)]
    chain = rng.sample(nodes, rng.randint(3, 6))
    must = tuple(pairwise(chain))
    a, b = chain[0], chain[-1]
    cannot = ((b, a),) if rng.random() < 0.5 else ((a, b),)
    with pytest.raises(ConfigurationError, match="unsatisfiable"):
        ResolutionPolicy(method, THRESHOLD, must_link=must, cannot_link=cannot)  # type: ignore[arg-type]


@pytest.mark.parametrize("seed", SEEDS)
def test_one_to_one_cardinality_constraints_and_determinism(seed: int) -> None:
    nodes, edges = graph(seed, n=14, density=0.4, sources=("L", "R"))
    rng = random.Random(seed * 31)
    left = [k for k in nodes if k.source == "L"]
    right = [k for k in nodes if k.source == "R"]
    must = ((left[0], right[0]),) if rng.random() < 0.5 else ()
    cannot = tuple((rng.choice(left[1:]), rng.choice(right[1:])) for _ in range(2))
    policy = ResolutionPolicy("one_to_one", THRESHOLD, must_link=must, cannot_link=cannot)
    res = Resolver(policy).resolve(nodes, edges)
    for c in res.clusters:
        assert sum(k.source == "L" for k in c.members) <= 1
        assert sum(k.source == "R" for k in c.members) <= 1
    for a, b in must:
        assert res.cluster_of(a) is res.cluster_of(b)
    for a, b in cannot:
        assert res.cluster_of(a) is not res.cluster_of(b)
    forced = {frozenset(p) for p in must}
    assert all(e.score >= THRESHOLD for e in res.accepted if frozenset((e.a, e.b)) not in forced)
    shuffled = edges[:]
    rng.shuffle(shuffled)
    assert signature(Resolver(policy).resolve(nodes[::-1], shuffled)) == signature(res)
