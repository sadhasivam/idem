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
  two sources; records may remain unmatched. Must-link pairs are validated up front (each
  must join the two sources, and a record may appear in at most one must-link pair) and are
  pre-assigned: their records are reserved, so the assignment never adds a second partner.
  Incompatible must-link constraints raise ``ConfigurationError``. The assignment is sparse
  and component-wise: eligible cross-source edges are split into connected components and
  each component is solved with the Hungarian algorithm on its own matrix (maximum-weight
  matching decomposes over components, so the result is the same optimum). Records without an
  eligible edge never enter a matrix. ``max_assignment_size`` caps rows + cols of any single
  component; a larger component raises ``ConfigurationError`` (the limit is never raised
  implicitly). Cost is O(sum of component_size³).

Constraints are checked when the policy is built: a cannot-link pair whose records are joined
by the transitive closure of must-link (e.g. must-link A-B, B-C with cannot-link A-C) raises
``ConfigurationError``, so must-link merging can never place a forbidden pair together.
Conflicts are reported twice: ``Resolution.conflicts`` holds identifier-free messages (they
name ``cannot_link[i]``), ``Resolution.conflict_pairs`` holds structured
:class:`ConstraintConflict` evidence with the record keys (omitted from ``repr``). Cluster
summaries index accepted edges by cluster root once; missing direct pairs = n(n-1)/2 - e.

Must-link pairs are merged first; their endpoints are added to the node set and count
toward ``max_nodes``. Cannot-link pairs only forbid merges: a pair naming a record outside
the node universe (nodes, edge endpoints and must-link endpoints) cannot apply and is
reported in ``warnings``. The limit covers the whole cluster universe; the internal
union-find is strict, so no record can enter after the limit check. The
representative of a cluster is its smallest record key (policy ``min_key``). Clusters of
size ≥ 3 containing member pairs without a direct accepted edge are flagged ``transitive``.
Graph connectivity alone never proves identity; the caller owns durable identifiers and
crosswalks.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from idem.contracts.linkage import RecordKey
from idem.errors import ConfigurationError, InputTypeError, InputValueError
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
    """A scored pair. ``score`` must be a finite number in [0, 1] (validated on construction).

    NaN would otherwise slip past threshold comparisons (every comparison with NaN is false).
    """

    a: RecordKey
    b: RecordKey
    score: float

    def __post_init__(self) -> None:
        score = self.score
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise InputTypeError(f"edge score must be a number, got {type(score).__name__}")
        if not math.isfinite(score):
            raise InputValueError("edge score must be finite")
        if not 0.0 <= score <= 1.0:
            raise InputValueError("edge score must be in [0, 1]")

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
    max_assignment_size: int = 400

    def __post_init__(self) -> None:
        if self.method not in METHODS:
            raise ConfigurationError(f"method must be one of {METHODS}")
        if self.max_nodes < 1:
            raise ConfigurationError("max_nodes must be >= 1")
        if self.max_assignment_size < 2:
            raise ConfigurationError("max_assignment_size must be >= 2")
        if not 0.0 <= self.threshold <= 1.0:
            raise ConfigurationError("threshold must be in [0, 1]")
        overlap = {frozenset(p) for p in self.must_link} & {frozenset(p) for p in self.cannot_link}
        if overlap:
            raise ConfigurationError("a pair cannot be both must-link and cannot-link")
        self._check_constraints_satisfiable()

    def _check_constraints_satisfiable(self) -> None:
        """Reject cannot-link pairs that the transitive closure of must-link forces together.

        Messages name ``cannot_link`` positions only, never record identifiers.
        """
        for i, (a, b) in enumerate(self.cannot_link):
            if a == b:
                raise ConfigurationError(f"cannot_link[{i}] pairs a record with itself")
        if not self.must_link or not self.cannot_link:
            return
        closure: UnionFind[RecordKey] = UnionFind()
        for a, b in self.must_link:
            closure.union(a, b)
        bad = [i for i, (a, b) in enumerate(self.cannot_link) if closure.connected(a, b)]
        if bad:
            shown = ", ".join(f"cannot_link[{i}]" for i in bad[:10])
            more = f" and {len(bad) - 10} more" if len(bad) > 10 else ""
            raise ConfigurationError(
                f"unsatisfiable constraints: {shown}{more} joins records that must-link pairs "
                "force into the same cluster (transitively)"
            )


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
class ConstraintConflict:
    """Structured evidence: ``cannot_link[cannot_link_index]`` ended up inside cluster
    ``cluster_id`` (only ``connected_components`` can do this). Record keys are kept for
    callers and IDEM Lab but omitted from ``repr`` so logging the object does not disclose them.
    """

    cluster_id: int
    cannot_link_index: int
    a: RecordKey = field(repr=False)
    b: RecordKey = field(repr=False)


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
    conflict_pairs: list[ConstraintConflict] = field(default_factory=list)
    """Structured conflict evidence; ``conflicts`` holds identifier-free messages."""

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
        for a, b in p.must_link:
            node_set.update((a, b))
        node_list = sorted(node_set)
        if len(node_list) > p.max_nodes:
            raise ConfigurationError(f"resolution limited to {p.max_nodes} nodes")
        forced: set[frozenset[RecordKey]] = set()
        if p.method == "one_to_one":
            forced = self._validate_one_to_one_must_link(node_list)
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

        inert = [
            i for i, (a, b) in enumerate(p.cannot_link) if a not in node_set or b not in node_set
        ]
        if inert:
            shown = ", ".join(f"cannot_link[{i}]" for i in inert[:10])
            more = f" and {len(inert) - 10} more" if len(inert) > 10 else ""
            warnings.append(
                f"{shown}{more} names a record outside the node universe; constraint not applied"
            )

        uf: UnionFind[RecordKey] = UnionFind(node_list, strict=True)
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
            accepted, extra = self._one_to_one(candidates, node_list, forced, merge)
            rejected.extend(extra)

        # Index accepted edges and cannot-link violations by cluster root once: O(E + C).
        inner_by_root: dict[RecordKey, dict[frozenset[RecordKey], float]] = defaultdict(dict)
        for e in accepted:
            root = uf.find(e.a)
            if root == uf.find(e.b):
                inner_by_root[root][frozenset((e.a, e.b))] = e.score
        violations_by_root: dict[RecordKey, list[tuple[int, RecordKey, RecordKey]]] = defaultdict(
            list
        )
        seen_cannot: set[frozenset[RecordKey]] = set()
        for index, (x, y) in enumerate(p.cannot_link):
            pair = frozenset((x, y))
            if x in node_set and y in node_set and pair not in seen_cannot:
                seen_cannot.add(pair)
                root = uf.find(x)
                if root == uf.find(y):
                    violations_by_root[root].append((index, min(x, y), max(x, y)))
        clusters = []
        conflict_pairs: list[ConstraintConflict] = []
        for cid, group in enumerate(uf.groups(), start=1):
            root = uf.find(group[0])
            inner = inner_by_root.get(root, {})
            n = len(group)
            missing_direct = n * (n - 1) // 2 - len(inner)
            violations = violations_by_root.get(root, [])
            for index, x, y in violations:
                conflict_pairs.append(ConstraintConflict(cid, index, x, y))
                conflicts.append(
                    f"cluster {cid}: cannot_link[{index}] placed together by {p.method}"
                )
            transitive = n >= 3 and missing_direct > 0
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
                    min(inner.values(), default=None),
                    transitive,
                    bool(violations),
                )
            )
        return Resolution(
            p, clusters, accepted, rejected, conflicts, warnings, conflict_pairs=conflict_pairs
        )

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

    def _validate_one_to_one_must_link(self, nodes: list[RecordKey]) -> set[frozenset[RecordKey]]:
        """Check one-to-one cardinality of must-link pairs; return the forced pairs.

        Error messages name the offending ``must_link`` index, never record identifiers.
        """
        if len({k.source for k in nodes}) != 2:
            raise ConfigurationError("one_to_one requires records from exactly two sources")
        forced: set[frozenset[RecordKey]] = set()
        owner: dict[RecordKey, int] = {}
        for i, (a, b) in enumerate(self.policy.must_link):
            pair = frozenset((a, b))
            if a == b or pair in forced:
                continue
            if a.source == b.source:
                raise ConfigurationError(
                    f"one_to_one: must_link[{i}] joins two records from the same source"
                )
            for key in (a, b):
                if key in owner:
                    raise ConfigurationError(
                        f"one_to_one: must_link[{i}] reuses a record already forced by "
                        f"must_link[{owner[key]}]; a record can have at most one partner"
                    )
            owner[a] = owner[b] = i
            forced.add(pair)
        return forced

    def _one_to_one(
        self,
        candidates: list[Edge],
        nodes: list[RecordKey],
        forced: set[frozenset[RecordKey]],
        merge: Callable[[RecordKey, RecordKey], None],
    ) -> tuple[list[Edge], list[RejectedEdge]]:
        """Assign the records not reserved by must-link pairs (already merged by the caller)."""
        sources = sorted({k.source for k in nodes})
        reserved = {k for pair in forced for k in pair}
        eligible: list[tuple[RecordKey, RecordKey, Edge]] = []  # (left key, right key, edge)
        rejected: list[RejectedEdge] = []
        cannot = {frozenset(x) for x in self.policy.cannot_link}
        accepted: list[Edge] = []
        for e in candidates:
            if frozenset((e.a, e.b)) in forced:
                accepted.append(e)
                continue
            if e.a.source == e.b.source:
                rejected.append(RejectedEdge(e, "same-source edge ignored by one_to_one"))
                continue
            if e.a in reserved or e.b in reserved:
                rejected.append(RejectedEdge(e, "record already paired by a must-link pair"))
                continue
            lk, rk = (e.a, e.b) if e.a.source == sources[0] else (e.b, e.a)
            if frozenset((lk, rk)) in cannot:
                rejected.append(RejectedEdge(e, "cannot-link pair"))
                continue
            eligible.append((lk, rk, e))

        # Sparse decomposition: only records with an eligible edge, one matrix per component.
        components: UnionFind[RecordKey] = UnionFind()
        for lk, rk, _ in eligible:
            components.union(lk, rk)
        by_component: dict[RecordKey, list[tuple[RecordKey, RecordKey, Edge]]] = defaultdict(list)
        for item in eligible:
            by_component[components.find(item[0])].append(item)
        limit = self.policy.max_assignment_size
        chosen: set[tuple[RecordKey, RecordKey]] = set()
        for root in sorted(by_component):
            items = by_component[root]
            left = sorted({lk for lk, _, _ in items})
            right = sorted({rk for _, rk, _ in items})
            if len(left) + len(right) > limit:
                raise ConfigurationError(
                    f"one_to_one: a connected component has {len(left)} + {len(right)} records, "
                    f"above max_assignment_size={limit}; tighten the threshold or blocking, or "
                    "raise the limit explicitly"
                )
            li = {k: i for i, k in enumerate(left)}
            ri = {k: j for j, k in enumerate(right)}
            weights: list[list[float | None]] = [[None] * len(right) for _ in left]
            for lk, rk, e in items:
                weights[li[lk]][ri[rk]] = e.score
            for i, j, _ in assign(weights, max_size=limit):
                chosen.add((left[i], right[j]))
        for lk, rk, e in eligible:
            if (lk, rk) in chosen:
                merge(e.a, e.b)
                accepted.append(e)
            else:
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
