"""Resolution (roadmap 0.5 subset): turn scored pairs into clusters under an explicit policy.

Methods (edges below ``threshold`` are rejected first):

* ``connected_components`` - union every remaining edge (unconstrained). Cannot-link pairs
  that end up together are reported as conflicts; the cluster is flagged, not split.
* ``single_linkage``       - edges processed in descending score; a merge that would join a
  cannot-link pair is refused (edge rejected with reason). Equivalent to constrained
  connected components.
* ``complete_linkage``     - agglomerative over *all* scored pairs; cluster similarity = minimum
  cross-pair score, where a pair without an edge counts as 0. Merge the best pair while
  ≥ threshold. Edges inside a final cluster are accepted even if individually below threshold.
* ``average_linkage``      - as above with the mean cross-pair score (missing pairs = 0).

Methods other than the linkage methods reject edges below ``threshold`` before clustering.
* ``one_to_one``           - maximum-weight bipartite assignment (Hungarian) between exactly
  two sources; records may remain unmatched.

Must-link pairs are merged first. The representative of a cluster is its smallest record
key (policy ``min_key``). Clusters of size ≥ 3 containing member pairs without a direct
accepted edge are flagged ``transitive``. Graph connectivity alone never proves identity;
the caller owns durable identifiers and crosswalks.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from typing import Literal

from idem.contracts.linkage import RecordKey
from idem.errors import ConfigurationError
from idem.resolution.assignment import assign
from idem.resolution.union_find import UnionFind

Method = Literal[
    "connected_components", "single_linkage", "complete_linkage", "average_linkage", "one_to_one"
]
METHODS: tuple[Method, ...] = (
    "connected_components",
    "single_linkage",
    "complete_linkage",
    "average_linkage",
    "one_to_one",
)


@dataclass(frozen=True, slots=True, order=True)
class Edge:
    a: RecordKey
    b: RecordKey
    score: float

    @staticmethod
    def of(a: RecordKey, b: RecordKey, score: float) -> Edge:
        return Edge(min(a, b), max(a, b), float(score))


@dataclass(frozen=True, slots=True)
class ResolutionPolicy:
    method: Method = "single_linkage"
    threshold: float = 0.85
    must_link: tuple[tuple[RecordKey, RecordKey], ...] = ()
    cannot_link: tuple[tuple[RecordKey, RecordKey], ...] = ()
    max_nodes: int = 5_000

    def __post_init__(self) -> None:
        if self.method not in METHODS:
            raise ConfigurationError(f"method must be one of {METHODS}")
        if not 0.0 <= self.threshold <= 1.0:
            raise ConfigurationError("threshold must be in [0, 1]")
        overlap = {frozenset(p) for p in self.must_link} & {frozenset(p) for p in self.cannot_link}
        if overlap:
            raise ConfigurationError("a pair cannot be both must-link and cannot-link")


@dataclass(frozen=True, slots=True)
class Cluster:
    id: int
    members: tuple[RecordKey, ...]
    representative: RecordKey
    accepted_edges: int
    min_edge_score: float | None
    transitive: bool
    conflict: bool

    @property
    def size(self) -> int:
        return len(self.members)


@dataclass(frozen=True, slots=True)
class RejectedEdge:
    edge: Edge
    reason: str


@dataclass
class Resolution:
    policy: ResolutionPolicy
    clusters: list[Cluster]
    accepted: list[Edge]
    rejected: list[RejectedEdge]
    conflicts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def singletons(self) -> list[RecordKey]:
        return [c.members[0] for c in self.clusters if c.size == 1]

    def cluster_of(self, key: RecordKey) -> Cluster | None:
        return next((c for c in self.clusters if key in c.members), None)


class Resolver:
    def __init__(self, policy: ResolutionPolicy | None = None) -> None:
        self.policy = policy or ResolutionPolicy()

    def resolve(self, nodes: Iterable[RecordKey], edges: Iterable[Edge]) -> Resolution:
        p = self.policy
        unique: dict[tuple[RecordKey, RecordKey], Edge] = {}
        for raw in edges:
            e = Edge.of(raw.a, raw.b, raw.score)
            if e.a == e.b:
                continue
            if (e.a, e.b) not in unique or e.score > unique[(e.a, e.b)].score:
                unique[(e.a, e.b)] = e
        all_edges = sorted(unique.values(), key=lambda e: (-e.score, e.a, e.b))
        node_set = set(nodes)
        for e in all_edges:
            node_set.update((e.a, e.b))
        node_list = sorted(node_set)
        if len(node_list) > p.max_nodes:
            raise ConfigurationError(f"resolution limited to {p.max_nodes} nodes")
        cannot = {frozenset(x) for x in p.cannot_link}
        rejected: list[RejectedEdge] = []
        accepted: list[Edge] = []
        conflicts: list[str] = []
        warnings: list[str] = []
        candidates = []
        linkage_method = p.method in ("complete_linkage", "average_linkage")
        for e in all_edges:
            if e.score < p.threshold and not linkage_method:
                rejected.append(
                    RejectedEdge(e, f"score {e.score:.3f} below threshold {p.threshold}")
                )
            else:
                candidates.append(e)

        uf: UnionFind[RecordKey] = UnionFind(node_list)
        members: dict[RecordKey, set[RecordKey]] = {k: {k} for k in node_list}

        def violates(ra: RecordKey, rb: RecordKey) -> bool:
            return any(frozenset((x, y)) in cannot for x in members[ra] for y in members[rb])

        def merge(a: RecordKey, b: RecordKey) -> None:
            ra, rb = uf.find(a), uf.find(b)
            root = uf.union(ra, rb)
            other = rb if root == ra else ra
            members[root] |= members.pop(other)

        for a, b in p.must_link:
            if not uf.connected(a, b):
                merge(a, b)

        if p.method in ("connected_components", "single_linkage"):
            for e in candidates:
                ra, rb = uf.find(e.a), uf.find(e.b)
                if ra != rb and p.method == "single_linkage" and violates(ra, rb):
                    rejected.append(RejectedEdge(e, "merge would join a cannot-link pair"))
                    continue
                if ra != rb:
                    merge(e.a, e.b)
                accepted.append(e)
        elif p.method in ("complete_linkage", "average_linkage"):
            accepted, extra = self._agglomerative(candidates, uf, members, violates, merge)
            rejected.extend(extra)
        else:
            accepted, extra = self._one_to_one(candidates, node_list, merge)
            rejected.extend(extra)

        accepted_set = {frozenset((e.a, e.b)) for e in accepted}
        clusters = []
        for cid, group in enumerate(uf.groups(), start=1):
            inner = [e for e in accepted if e.a in group and e.b in group]
            missing_direct = sum(
                1 for x, y in combinations(group, 2) if frozenset((x, y)) not in accepted_set
            )
            conflict_pairs = [
                (x, y) for x, y in combinations(group, 2) if frozenset((x, y)) in cannot
            ]
            for x, y in conflict_pairs:
                conflicts.append(
                    f"cluster {cid}: cannot-link pair {x} / {y} placed together by {p.method}"
                )
            transitive = len(group) >= 3 and missing_direct > 0
            if transitive:
                warnings.append(
                    f"cluster {cid}: {missing_direct} member pair(s) linked only transitively"
                )
            clusters.append(
                Cluster(
                    cid,
                    tuple(group),
                    group[0],
                    len(inner),
                    min((e.score for e in inner), default=None),
                    transitive,
                    bool(conflict_pairs),
                )
            )
        return Resolution(p, clusters, accepted, rejected, conflicts, warnings)

    def _agglomerative(
        self,
        candidates: list[Edge],
        uf: UnionFind[RecordKey],
        members: dict[RecordKey, set[RecordKey]],
        violates: Callable[[RecordKey, RecordKey], bool],
        merge: Callable[[RecordKey, RecordKey], None],
    ) -> tuple[list[Edge], list[RejectedEdge]]:
        p = self.policy
        score = {frozenset((e.a, e.b)): e.score for e in candidates}
        rejected: list[RejectedEdge] = []
        while True:
            pairs: dict[tuple[RecordKey, RecordKey], None] = {}
            for e in candidates:
                ra, rb = uf.find(e.a), uf.find(e.b)
                if ra != rb:
                    pairs[(min(ra, rb), max(ra, rb))] = None
            options = []
            for ra, rb in pairs:
                cross = [
                    score.get(frozenset((x, y)), 0.0) for x in members[ra] for y in members[rb]
                ]
                link = min(cross) if p.method == "complete_linkage" else sum(cross) / len(cross)
                if link >= p.threshold and not violates(ra, rb):
                    options.append((-link, ra, rb))
            if not options:
                break
            _, ra, rb = min(options)  # highest linkage; ties -> smallest cluster keys
            merge(ra, rb)
        accepted = []
        for e in candidates:
            if uf.connected(e.a, e.b):
                accepted.append(e)
            else:
                ra, rb = uf.find(e.a), uf.find(e.b)
                reason = (
                    "merge would join a cannot-link pair"
                    if violates(ra, rb)
                    else f"{p.method.replace('_', ' ')} between clusters below threshold"
                )
                rejected.append(RejectedEdge(e, reason))
        return accepted, rejected

    def _one_to_one(
        self,
        candidates: list[Edge],
        nodes: list[RecordKey],
        merge: Callable[[RecordKey, RecordKey], None],
    ) -> tuple[list[Edge], list[RejectedEdge]]:
        sources = sorted({k.source for k in nodes})
        if len(sources) != 2:
            raise ConfigurationError("one_to_one requires records from exactly two sources")
        left = [k for k in nodes if k.source == sources[0]]
        right = [k for k in nodes if k.source == sources[1]]
        li = {k: i for i, k in enumerate(left)}
        ri = {k: j for j, k in enumerate(right)}
        weights: list[list[float | None]] = [[None] * len(right) for _ in left]
        by_pair: dict[tuple[int, int], Edge] = {}
        rejected: list[RejectedEdge] = []
        cannot = {frozenset(x) for x in self.policy.cannot_link}
        for e in candidates:
            if e.a.source == e.b.source:
                rejected.append(RejectedEdge(e, "same-source edge ignored by one_to_one"))
                continue
            lk, rk = (e.a, e.b) if e.a.source == sources[0] else (e.b, e.a)
            if frozenset((lk, rk)) in cannot:
                rejected.append(RejectedEdge(e, "cannot-link pair"))
                continue
            weights[li[lk]][ri[rk]] = e.score
            by_pair[(li[lk], ri[rk])] = e
        accepted = []
        chosen = set()
        for i, j, _ in assign(weights, max_size=max(400, len(left) + len(right))):
            e = by_pair[(i, j)]
            merge(e.a, e.b)
            accepted.append(e)
            chosen.add((i, j))
        for key, e in by_pair.items():
            if key not in chosen:
                rejected.append(RejectedEdge(e, "not selected by one-to-one assignment"))
        return accepted, rejected


def edges_from_scores(scores: Sequence[object]) -> list[Edge]:
    """Convert :class:`idem.matching.PairScore` objects (scored only) to edges."""
    out = []
    for s in scores:
        value = getattr(s, "score", None)
        if value is not None:
            out.append(Edge.of(s.left, s.right, value))  # type: ignore[attr-defined]
    return out


def group_by_cluster(resolution: Resolution) -> dict[int, list[RecordKey]]:
    table: dict[int, list[RecordKey]] = defaultdict(list)
    for c in resolution.clusters:
        table[c.id].extend(c.members)
    return dict(table)
