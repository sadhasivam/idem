"""Presentation adapters for blocking, matching and resolution (SDK 0.3 / 0.5 subset).

Uses the bundled synthetic datasets by default. All candidate generation, scoring,
decisions, evaluation and clustering are SDK calls.
"""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Mapping, Sequence
from importlib.resources import files
from typing import Any, cast

from idem.blocking import (
    BlockingRule,
    CandidateGenerator,
    CandidateSet,
    CompositeBlock,
    ExactBlock,
    InvertedIndexBlock,
    PhoneticBlock,
    PrefixBlock,
    SortedNeighborhood,
    blocking_recall,
    evaluate_blocking,
)
from idem.contracts import Record, RecordKey, make_records
from idem.errors import ConfigurationError, IdemError
from idem.evaluation import confusion, threshold_curve
from idem.matching import (
    MODEL_VERSION,
    Decision,
    DecisionPolicy,
    FieldComparison,
    Matcher,
    MatcherReview,
    PairScore,
    review_matcher,
)
from idem.matching.weighted import MissingPolicy
from idem.resolution import Edge, Resolution, ResolutionPolicy, Resolver
from idem.resolution.resolver import Method

LEFT_SOURCE, RIGHT_SOURCE = "crm", "shipments"
FIELDS = ("name", "street", "city", "state", "postal_code")
MAX_CANDIDATE_ROWS = 500
MAX_GRAPH_NODES = 300

RULE_TYPES: dict[str, str] = {
    "exact": "Exact (field)",
    "composite": "Composite (field + field 2)",
    "prefix": "Prefix (field, length)",
    "phonetic": "Phonetic (field, encoder)",
    "token": "Inverted index (shared token)",
    "sorted_neighborhood": "Sorted neighborhood (field, window)",
}


def _read_csv(name: str) -> list[dict[str, str]]:
    text = files("idem.web").joinpath("fixtures", name).read_text(encoding="utf-8")
    return list(csv.DictReader(text.splitlines()))


def dataset_rows() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    return _read_csv("linkage_left.csv"), _read_csv("linkage_right.csv")


def truth_pairs() -> list[tuple[RecordKey, RecordKey]]:
    return [
        (RecordKey(LEFT_SOURCE, r["left_id"]), RecordKey(RIGHT_SOURCE, r["right_id"]))
        for r in _read_csv("linkage_truth.csv")
    ]


def build_records(
    mapping_left: Mapping[str, str], mapping_right: Mapping[str, str]
) -> tuple[list[Record], list[Record]]:
    """Map dataset columns to canonical fields (mapping: canonical field -> source column)."""
    left_rows, right_rows = dataset_rows()

    def remap(
        rows: list[dict[str, str]], mapping: Mapping[str, str]
    ) -> list[dict[str, str | None]]:
        out = []
        for row in rows:
            item: dict[str, str | None] = {"id": row["id"]}
            for canonical, column in mapping.items():
                if column and column not in row:
                    raise ConfigurationError(f"column {column!r} not in dataset")
                item[canonical] = row.get(column) or None if column else None
            out.append(item)
        return out

    return (
        make_records(
            remap(left_rows, mapping_left), source=LEFT_SOURCE, id_field="id", fields=FIELDS
        ),
        make_records(
            remap(right_rows, mapping_right), source=RIGHT_SOURCE, id_field="id", fields=FIELDS
        ),
    )


def default_mapping() -> dict[str, str]:
    return {f: f for f in FIELDS}


def build_rule(spec: Mapping[str, Any]) -> BlockingRule:
    kind = spec.get("type")
    field = spec.get("field") or ""
    if kind == "exact":
        return ExactBlock(field)
    if kind == "composite":
        return CompositeBlock(field, spec.get("field2") or "")
    if kind == "prefix":
        return PrefixBlock(field, int(spec.get("length") or 3))
    if kind == "phonetic":
        return PhoneticBlock(field, spec.get("encoder") or "soundex")
    if kind == "token":
        return InvertedIndexBlock(field)
    if kind == "sorted_neighborhood":
        return SortedNeighborhood(field, int(spec.get("window") or 3))
    raise ConfigurationError(f"unknown rule type {kind!r}")


DEFAULT_RULES: list[dict[str, Any]] = [
    {"type": "exact", "field": "postal_code"},
    {"type": "prefix", "field": "name", "length": 4},
    {"type": "phonetic", "field": "name", "encoder": "soundex"},
]


def generate(
    rule_specs: Sequence[Mapping[str, Any]],
    left: list[Record],
    right: list[Record],
    *,
    max_block_size: int = 200,
    oversized: str = "skip",
) -> CandidateSet:
    rules = [build_rule(s) for s in rule_specs]
    return CandidateGenerator(
        rules,
        max_block_size=max_block_size,
        oversized=oversized,  # type: ignore[arg-type]
        max_candidates=50_000,
    ).generate(left, right)


def run_blocking(
    rule_specs: Sequence[Mapping[str, Any]],
    mapping_left: Mapping[str, str],
    mapping_right: Mapping[str, str],
    *,
    max_block_size: int = 200,
    oversized: str = "skip",
) -> dict[str, Any]:
    left, right = build_records(mapping_left, mapping_right)
    cs = generate(rule_specs, left, right, max_block_size=max_block_size, oversized=oversized)
    truth = truth_pairs()
    truth_set = set(truth)
    by_key = {r.key: r for r in [*left, *right]}
    rows = []
    for i, p in enumerate(cs.pairs[:MAX_CANDIDATE_ROWS]):
        rows.append(
            {
                "id": str(i),
                "left": p.left.record_id,
                "right": p.right.record_id,
                "left_name": by_key[p.left].get("name") or "",
                "right_name": by_key[p.right].get("name") or "",
                "rules": ", ".join(p.rules),
                "true_match": "yes" if (p.left, p.right) in truth_set else "",
            }
        )
    missing = {
        f: (sum(1 for r in left if r.get(f) is None), sum(1 for r in right if r.get(f) is None))
        for f in FIELDS
    }
    rules = [build_rule(spec) for spec in rule_specs]
    evaluation = evaluate_blocking(cs, truth, rules=rules, records=[*left, *right])
    missed_rows = [
        {
            "id": str(i),
            "left": a.record_id,
            "right": b.record_id,
            "left_name": by_key[a].get("name") or "",
            "right_name": by_key[b].get("name") or "",
            "why": "; ".join(
                f"{rid}: {why}" for rid, why in evaluation.missed_reasons.get((a, b), {}).items()
            ),
        }
        for i, (a, b) in enumerate(evaluation.missed_pairs)
    ]
    return {
        "stats": cs.stats,
        "candidates": cs,
        "rows": rows,
        "truncated": len(cs.pairs) > MAX_CANDIDATE_ROWS,
        "recall": evaluation.recall,
        "evaluation": evaluation,
        "missed_rows": missed_rows,
        "true_pairs": len(truth),
        "missing": missing,
        "rule_rows": [
            {
                "id": s.rule_id,
                "rule": s.rule_id,
                "blocks": s.blocks,
                "pairs": s.pairs_generated,
                "unique": s.unique_pairs,
                "exclusive": s.exclusive_pairs,
                "true_found": round(evaluation.rule_recall.get(s.rule_id) or 0.0, 3),
                "true_only": evaluation.rule_exclusive_true.get(s.rule_id, 0),
                "no_key": s.records_without_key,
                "largest": s.largest_block,
            }
            for s in cs.stats.rules
        ],
        "histograms": {s.rule_id: s.histogram() for s in cs.stats.rules},
    }


DEFAULT_COMPARISONS: list[dict[str, Any]] = [
    {"field": "name", "algorithm": "similarity.jaro_winkler", "weight": 0.5},
    {"field": "street", "algorithm": "similarity.token_sort_ratio", "weight": 0.2},
    {"field": "city", "algorithm": "similarity.exact", "weight": 0.1},
    {"field": "postal_code", "algorithm": "similarity.exact", "weight": 0.2},
]


def build_matcher(
    comparisons: Sequence[Mapping[str, Any]], missing_policy: str, min_weight_fraction: float
) -> Matcher:
    return Matcher(
        [FieldComparison(c["field"], c["algorithm"], float(c["weight"])) for c in comparisons],
        missing_policy=cast(MissingPolicy, missing_policy),
        min_weight_fraction=min_weight_fraction,
    )


def contribution_rows(score: PairScore) -> list[dict[str, Any]]:
    return [
        {
            "id": c.field,
            "field": c.field,
            "algorithm": c.algorithm,
            "weight": c.weight,
            "similarity": None if c.similarity is None else round(c.similarity, 4),
            "contribution": round(c.contribution, 4),
            "missing": c.missing or "",
        }
        for c in score.contributions
    ]


def run_matching(
    comparisons: Sequence[Mapping[str, Any]],
    *,
    missing_policy: str,
    min_weight_fraction: float,
    rule_specs: Sequence[Mapping[str, Any]],
    accept: float,
    review: float | None,
    mapping_left: Mapping[str, str] | None = None,
    mapping_right: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    matcher = build_matcher(comparisons, missing_policy, min_weight_fraction)
    policy = DecisionPolicy(accept=accept, review=review)
    left, right = build_records(
        mapping_left or default_mapping(), mapping_right or default_mapping()
    )
    cs = generate(rule_specs, left, right)
    records = {r.key: r for r in [*left, *right]}
    scores = matcher.score(cs, records)
    truth = truth_pairs()
    truth_set = set(truth)
    rows = []
    for rank, s in enumerate(scores, start=1):
        rows.append(
            {
                "id": str(rank - 1),
                "rank": rank,
                "left": s.left.record_id,
                "right": s.right.record_id,
                "left_name": records[s.left].get("name") or "",
                "right_name": records[s.right].get("name") or "",
                "score": None if s.score is None else round(s.score, 4),
                "score_type": s.score_type,
                "decision": policy.decide(s.score).value,
                "rules": ", ".join(s.rules),
                "true_match": "yes" if (s.left, s.right) in truth_set else "",
            }
        )
    accepted = [(s.left, s.right) for s in scores if policy.decide(s.score) is Decision.ACCEPT]
    conf = confusion(accepted, truth, universe=len(scores))
    curve = threshold_curve(
        [((s.left, s.right), s.score) for s in scores],
        truth,
        [round(x * 0.05, 2) for x in range(6, 21)],
    )
    review_result = review_matcher(matcher, cs, records, truth)
    return {
        "scores": scores,
        "rows": rows,
        "records": records,
        "candidates": len(cs),
        "policy": policy,
        "decisions": dict(Counter(r["decision"] for r in rows)),
        "confusion": conf,
        "blocking_recall": blocking_recall(cs, truth),
        "curve": curve,
        "model_version": MODEL_VERSION,
        "nodes": sorted(records),
        "true_pairs": len(truth),
        "review": review_result,
        "review_policy_rows": review_policy_rows(review_result),
        "review_field_rows": review_field_rows(review_result),
    }


def _fmt(value: float | None, digits: int = 3) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def review_policy_rows(review: MatcherReview) -> list[dict[str, Any]]:
    rows = []
    for p in review.policies:
        best = p.best
        rows.append(
            {
                "id": p.missing_policy,
                "policy": p.missing_policy
                + (" (configured)" if p.missing_policy == review.missing_policy else ""),
                "insufficient": p.insufficient,
                "threshold": _fmt(best.threshold if best else None, 2),
                "precision": _fmt(best.precision if best else None),
                "recall": _fmt(best.recall if best else None),
                "f1": _fmt(best.f1 if best else None),
            }
        )
    return rows


def review_field_rows(review: MatcherReview) -> list[dict[str, Any]]:
    return [
        {
            "id": f.field,
            "field": f.field,
            "weight": f.weight,
            "missing_matches": "—"
            if f.missing_in_matches is None
            else f"{f.missing_in_matches:.0%}",
            "sim_matches": _fmt(f.mean_similarity_matches),
            "sim_non_matches": _fmt(f.mean_similarity_non_matches),
            "separation": _fmt(f.separation),
            "f1_without": _fmt(f.best_f1_without),
        }
        for f in review.fields
    ]


def compare_known_pair(
    left: Mapping[str, str],
    right: Mapping[str, str],
    comparisons: Sequence[Mapping[str, Any]],
    missing_policy: str,
    min_weight_fraction: float,
) -> PairScore:
    matcher = build_matcher(comparisons, missing_policy, min_weight_fraction)
    lrec = Record(RecordKey("left", "A"), {f: (left.get(f) or None) for f in FIELDS})
    rrec = Record(RecordKey("right", "B"), {f: (right.get(f) or None) for f in FIELDS})
    return matcher.compare_pair(lrec, rrec)


def parse_pairs(textarea: str, nodes: Sequence[RecordKey]) -> list[tuple[RecordKey, RecordKey]]:
    """Parse 'ID_A, ID_B' lines into record keys (IDs must be unique across sources)."""
    by_id: dict[str, list[RecordKey]] = {}
    for key in nodes:
        by_id.setdefault(key.record_id, []).append(key)
    out = []
    for number, line in enumerate(textarea.splitlines(), start=1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.replace(";", ",").split(",") if p.strip()]
        if len(parts) != 2:
            raise ConfigurationError(f"line {number}: expected 'ID_A, ID_B'")
        keys = []
        for part in parts:
            found = by_id.get(part, [])
            if len(found) != 1:
                raise ConfigurationError(f"line {number}: unknown or ambiguous record id {part!r}")
            keys.append(found[0])
        out.append((keys[0], keys[1]))
    return out


CLUSTER_COLORS = [
    "#4f74e3",
    "#14b8a6",
    "#f59e0b",
    "#a855f7",
    "#ef4444",
    "#22c55e",
    "#ec4899",
    "#0ea5e9",
    "#eab308",
    "#8b5cf6",
    "#f97316",
    "#10b981",
]


def run_resolution(
    scores: Sequence[PairScore],
    nodes: Sequence[RecordKey],
    records: Mapping[RecordKey, Record],
    *,
    method: str,
    threshold: float,
    review: float | None,
    cannot_link: str = "",
    must_link: str = "",
    edges: Sequence[Edge] | None = None,
) -> dict[str, Any]:
    """Resolve scored pairs. Pass ``edges`` (from ``decisions_to_edges``) to resolve decisions instead
    of raw weighted scores; ``scores`` is then ignored."""
    policy = ResolutionPolicy(
        method=cast(Method, method),
        threshold=threshold,
        cannot_link=tuple(parse_pairs(cannot_link, nodes)),
        must_link=tuple(parse_pairs(must_link, nodes)),
    )
    if edges is None:
        edges = [Edge.of(s.left, s.right, s.score) for s in scores if s.score is not None]
    resolution = Resolver(policy).resolve(nodes, edges)
    return {
        "resolution": resolution,
        "conflict_rows": [
            {
                "id": str(i),
                "cluster": c.cluster_id,
                "constraint": f"cannot_link[{c.cannot_link_index}]",
                "a": c.a.record_id,
                "a_name": records[c.a].get("name") or "" if c.a in records else "",
                "b": c.b.record_id,
                "b_name": records[c.b].get("name") or "" if c.b in records else "",
            }
            for i, c in enumerate(resolution.conflict_pairs)
        ],
        "graph": graph(resolution, records, review),
        "clusters": cluster_rows(resolution, records),
    }


def cluster_rows(
    resolution: Resolution, records: Mapping[RecordKey, Record]
) -> list[dict[str, Any]]:
    rows = []
    for c in resolution.clusters:
        if c.size < 2:
            continue
        rows.append(
            {
                "id": str(c.id),
                "cluster": c.id,
                "size": c.size,
                "representative": c.representative.record_id,
                "members": ", ".join(m.record_id for m in c.members),
                "names": " | ".join(
                    sorted({records[m].get("name") or "" for m in c.members if m in records})
                ),
                "min_edge": None if c.min_edge_score is None else round(c.min_edge_score, 3),
                "flags": ", ".join(
                    f for f, on in (("transitive", c.transitive), ("conflict", c.conflict)) if on
                ),
            }
        )
    return rows


def graph(
    resolution: Resolution, records: Mapping[RecordKey, Record], review: float | None
) -> dict[str, Any]:
    """ECharts graph options. Only records that appear in an edge are drawn (bounded)."""
    involved: list[RecordKey] = []
    seen = set()
    for e in [*resolution.accepted, *(r.edge for r in resolution.rejected)]:
        for k in (e.a, e.b):
            if k not in seen:
                seen.add(k)
                involved.append(k)
    truncated = len(involved) > MAX_GRAPH_NODES
    shown = set(sorted(involved)[:MAX_GRAPH_NODES])
    cluster_of = {m: c for c in resolution.clusters for m in c.members}
    nodes = []
    for key in sorted(shown):
        c = cluster_of[key]
        color = CLUSTER_COLORS[(c.id - 1) % len(CLUSTER_COLORS)] if c.size > 1 else "#8b93a7"
        nodes.append(
            {
                "id": str(key),
                "name": key.record_id,
                "value": records[key].get("name") if key in records else "",
                "symbolSize": 16 if c.size > 1 else 10,
                "symbol": "circle" if key.source == LEFT_SOURCE else "rect",
                "itemStyle": {
                    "color": color,
                    "borderColor": "#ef4444" if c.conflict else color,
                    "borderWidth": 2,
                },
                "cluster": c.id,
            }
        )
    links = []
    for e in resolution.accepted:
        if e.a in shown and e.b in shown:
            links.append(
                {
                    "source": str(e.a),
                    "target": str(e.b),
                    "value": round(e.score, 3),
                    "lineStyle": {"type": "solid", "width": 2, "color": "#4f74e3", "opacity": 0.9},
                }
            )
    for r in resolution.rejected:
        e = r.edge
        if e.a in shown and e.b in shown:
            in_review = review is not None and e.score >= review
            links.append(
                {
                    "source": str(e.a),
                    "target": str(e.b),
                    "value": round(e.score, 3),
                    "lineStyle": {
                        "type": "dashed",
                        "width": 1.5 if in_review else 1,
                        "color": "#f59e0b" if in_review else "#8b93a7",
                        "opacity": 0.9 if in_review else 0.35,
                    },
                }
            )
    return {"nodes": nodes, "links": links, "truncated": truncated, "total_nodes": len(involved)}


def echart_options(g: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "tooltip": {"formatter": "{b}: {c}"},
        "series": [
            {
                "type": "graph",
                "layout": "force",
                "roam": True,
                "draggable": True,
                "force": {"repulsion": 90, "edgeLength": [30, 80], "gravity": 0.08},
                "label": {"show": True, "position": "right", "fontSize": 10, "color": "#8b93a7"},
                "emphasis": {"focus": "adjacency"},
                "data": g["nodes"],
                "links": g["links"],
            }
        ],
    }


def safe_error(exc: Exception) -> str:
    return str(exc) if isinstance(exc, (IdemError, ValueError)) else f"{type(exc).__name__}"
