"""IDEM Lab adapters for probabilistic linkage (SDK 0.4). No UI imports; unit-tested directly.

Every score, metric and parameter shown in the Lab is computed here by a public SDK call. Data is
synthetic: the bundled linkage fixtures, or a seeded generator in this module. UI input is validated
and bounded before any SDK call, and failures come back as text, never as tracebacks.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from idem.blocking import CandidateSet, blocking_recall
from idem.comparison import AtLeast, Comparator, ComparisonSpec, Exact, Level
from idem.contracts.linkage import Record, RecordKey, make_records
from idem.errors import ConfigurationError, IdemError
from idem.evaluation import (
    LabelSet,
    auc_roc,
    average_precision,
    brier_score,
    partition_pairs,
    pr_points,
    recall_report,
    reliability,
    roc_points,
    split_entity_disjoint,
    sweep,
)
from idem.matching import DecisionPolicy
from idem.matching.decision import Decision
from idem.probabilistic import (
    EMConfig,
    EMResult,
    EMStep,
    FellegiSunterEngine,
    FellegiSunterModel,
    FSScore,
    TermFrequency,
    fit_em,
    fit_labeled,
)
from idem.resolution import (
    DecisionEdges,
    Resolution,
    ResolutionPolicy,
    Resolver,
    decisions_to_edges,
)
from idem.similarity import TfidfModel
from idem.similarity.tfidf import tokenize
from idem.web import adapters_linkage as L

MAX_CANDIDATES_UI = 20_000
MAX_FIT_VECTORS = 20_000
MAX_EM_ITERATIONS_UI = 300
MAX_STARTS_UI = 5
MAX_JSON_BYTES = 64 * 1024
MAX_TABLE_ROWS = 300
MAX_CORPUS_LINES = 5_000
FALLBACK = "other"
COMPARED_FIELDS = ("name", "street", "city", "postal_code")
PRIOR_SCOPES = {
    "candidate_population": "Candidate population (prior conditional on blocking)",
    "all_pairs": "All record pairs (caller asserts this scope)",
}
MISSING_MODES = {
    "neutral": "Neutral (missing excluded from weights)",
    "modeled": "Modeled (own missing level with m and u)",
}
ALGORITHMS = {
    "similarity.exact": "Exact",
    "similarity.jaro_winkler": "Jaro–Winkler",
    "similarity.token_sort_ratio": "Token sort ratio",
    "similarity.levenshtein": "Levenshtein similarity",
}
DEFAULT_CONFIG: dict[str, dict[str, Any]] = {
    "name": {
        "algorithm": "similarity.jaro_winkler",
        "levels": [
            {"id": "exact", "kind": "exact", "threshold": None},
            {"id": "near", "kind": "at_least", "threshold": 0.92},
            {"id": "similar", "kind": "at_least", "threshold": 0.82},
        ],
    },
    "street": {
        "algorithm": "similarity.token_sort_ratio",
        "levels": [
            {"id": "exact", "kind": "exact", "threshold": None},
            {"id": "near", "kind": "at_least", "threshold": 0.85},
        ],
    },
    "city": {
        "algorithm": "similarity.exact",
        "levels": [{"id": "exact", "kind": "exact", "threshold": None}],
    },
    "postal_code": {
        "algorithm": "similarity.exact",
        "levels": [{"id": "exact", "kind": "exact", "threshold": None}],
    },
}


# -- datasets --------------------------------------------------------------------------------
DATASETS = {
    "linkage": "Bundled linkage fixtures (CRM vs shipments)",
    "hard": "Generated hard negatives (look-alike names, different entities)",
}


@dataclass(frozen=True, slots=True)
class Dataset:
    key: str
    label: str
    left: tuple[Record, ...]
    right: tuple[Record, ...]
    truth: tuple[tuple[RecordKey, RecordKey], ...]

    @property
    def records(self) -> dict[RecordKey, Record]:
        return {r.key: r for r in (*self.left, *self.right)}

    @property
    def keys(self) -> list[RecordKey]:
        return [r.key for r in (*self.left, *self.right)]


def _hard_rows(
    seed: int,
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[tuple[str, str]]]:
    rng = random.Random(seed)  # noqa: S311 - synthetic UI data, reproducible by seed
    families = [
        ("Acme", "Widgets"),
        ("Globex", "Logistics"),
        ("Initech", "Software"),
        ("Stark", "Industries"),
        ("Wayne", "Enterprises"),
        ("Tyrell", "Robotics"),
    ]
    places = [("Philadelphia", "PA", "19103"), ("Austin", "TX", "73301"), ("Denver", "CO", "80202")]
    left: list[dict[str, str]] = []
    right: list[dict[str, str]] = []
    truth: list[tuple[str, str]] = []
    for i in range(60):
        a, b = families[i % len(families)]
        city, state, postal = rng.choice(places)
        street = f"{rng.randint(100, 999)} {rng.choice(['Main', 'Oak', 'Pine'])} St"
        lid, rid = f"L{i:03d}", f"R{i:03d}"
        suffix = rng.choice(["", " Inc", " LLC"])
        left.append(
            {
                "id": lid,
                "name": f"{a} {b}{suffix}",
                "street": street,
                "city": city,
                "state": state,
                "postal_code": postal,
            }
        )
        name = f"{a.upper()} {b.upper()}" if rng.random() < 0.5 else f"{a} {b} Corp"
        street_r = street.replace(" St", " Street") if rng.random() < 0.4 else street
        postal_r = postal if rng.random() < 0.9 else ""
        right.append(
            {
                "id": rid,
                "name": name,
                "street": street_r,
                "city": city,
                "state": state,
                "postal_code": postal_r,
            }
        )
        truth.append((lid, rid))
    for j in range(60):  # look-alikes: same family name, different entity
        a, b = families[j % len(families)]
        city, state, postal = rng.choice(places)
        right.append(
            {
                "id": f"N{j:03d}",
                "name": f"{a} {b} Works" if j % 2 else f"{a} {b}",
                "street": f"{rng.randint(100, 999)} {rng.choice(['Elm', 'Cedar'])} Ave",
                "city": city,
                "state": state,
                "postal_code": postal if rng.random() < 0.5 else f"{rng.randint(10000, 99999)}",
            }
        )
    return left, right, truth


def dataset(key: str, *, seed: int = 4242) -> Dataset:
    if key == "linkage":
        left, right = L.build_records(L.default_mapping(), L.default_mapping())
        return Dataset(key, DATASETS[key], tuple(left), tuple(right), tuple(L.truth_pairs()))
    if key == "hard":
        left_rows, right_rows, truth_ids = _hard_rows(seed)
        fields = tuple(L.FIELDS)

        def rows(items: list[dict[str, str]]) -> list[dict[str, str | None]]:
            return [{"id": r["id"], **{f: r[f] or None for f in fields}} for r in items]

        left = make_records(rows(left_rows), source=L.LEFT_SOURCE, id_field="id", fields=fields)
        right = make_records(rows(right_rows), source=L.RIGHT_SOURCE, id_field="id", fields=fields)
        truth = tuple(
            (RecordKey(L.LEFT_SOURCE, a), RecordKey(L.RIGHT_SOURCE, b)) for a, b in truth_ids
        )
        return Dataset(key, DATASETS[key], tuple(left), tuple(right), truth)
    raise ConfigurationError(f"unknown dataset {key!r}")


def candidates_for(ds: Dataset) -> CandidateSet:
    cs = L.generate(L.DEFAULT_RULES, list(ds.left), list(ds.right))
    if len(cs.pairs) > MAX_CANDIDATES_UI:
        raise ConfigurationError(
            f"{len(cs.pairs)} candidates exceed the Lab limit of {MAX_CANDIDATES_UI}"
        )
    return cs


# -- comparison configuration -------------------------------------------------------------------
def build_comparator(config: Mapping[str, Mapping[str, Any]]) -> Comparator:
    """Validate a UI configuration and build the SDK comparator. Raises ConfigurationError."""
    specs: list[ComparisonSpec] = []
    for name, item in config.items():
        levels: list[Level] = []
        for lv in item.get("levels", []):
            kind = lv.get("kind")
            predicate: Exact | AtLeast
            if kind == "exact":
                predicate = Exact()
            elif kind == "at_least":
                try:
                    predicate = AtLeast(float(lv.get("threshold")))
                except (TypeError, ValueError):
                    raise ConfigurationError(
                        f"{name}: level {lv.get('id')!r} needs a numeric threshold"
                    ) from None
            else:
                raise ConfigurationError(f"{name}: unsupported predicate {kind!r}")
            levels.append(Level(str(lv.get("id", "")), predicate))
        levels.append(Level(FALLBACK, None))
        specs.append(
            ComparisonSpec(
                name=name, levels=tuple(levels), algorithm=str(item["algorithm"]), field=name
            )
        )
    return Comparator(specs)


def config_json(comparator: Comparator) -> str:
    """Declarative description (ids, thresholds, predicate kinds). Contains no record values."""
    return json.dumps(
        {"schema": "comparison/1", "comparisons": comparator.describe()}, indent=2, sort_keys=True
    )


def config_python(comparator: Comparator) -> str:
    """A snippet that rebuilds the comparator, generated only from validated declarative data."""
    lines = [
        "from idem.comparison import AtLeast, Comparator, ComparisonSpec, Exact, Level",
        "",
        "comparator = Comparator([",
    ]
    for spec in comparator.specs:
        lines += [
            "    ComparisonSpec(",
            f"        name={spec.name!r},",
            f"        field={spec.field!r},",
            f"        algorithm={spec.algorithm_id!r},",
            "        levels=(",
        ]
        for level in spec.levels:
            p = level.predicate
            if p is None:
                pred = "None"
            elif isinstance(p, Exact):
                pred = "Exact()"
            else:
                pred = f"AtLeast({p.threshold!r})" if isinstance(p, AtLeast) else "None"
            lines.append(f"            Level({level.id!r}, {pred}),")
        lines += ["        ),", "    ),"]
    lines.append("])")
    return "\n".join(lines)


def vector_rows(
    comparator: Comparator,
    pairs: Sequence[tuple[RecordKey, RecordKey]],
    records: Mapping[RecordKey, Record],
    selected: tuple[RecordKey, RecordKey] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, (a, b) in enumerate(pairs[:MAX_TABLE_ROWS]):
        vector = comparator.compare_pair(records[a], records[b], include_similarity=True)
        row: dict[str, Any] = {
            "id": str(index),
            "left": a.record_id,
            "right": b.record_id,
            "selected": "◆" if selected == (a, b) else "",
        }
        sims = vector.similarities or (None,) * len(comparator.names)
        for name, level, sim in zip(comparator.names, vector.levels, sims, strict=True):
            row[name] = level
            row[f"{name}_sim"] = "—" if sim is None else f"{sim:.3f}"
        rows.append(row)
    return rows


def explain_levels(comparator: Comparator, a: Record, b: Record) -> list[str]:
    """Plain-language reasons per field. Values are not echoed."""
    vector = comparator.compare_pair(a, b, include_similarity=True)
    sims = vector.similarities or (None,) * len(comparator.names)
    out = []
    for spec, level, sim in zip(comparator.specs, vector.levels, sims, strict=True):
        if level == "missing":
            out.append(f"{spec.name}: a value is missing on one side → level 'missing'")
        elif sim is None:
            out.append(f"{spec.name}: exact comparison → level {level!r}")
        else:
            out.append(f"{spec.name}: {spec.algorithm_id} = {sim:.3f} → level {level!r}")
    return out


# -- models -------------------------------------------------------------------------------------
def manual_model(
    comparator: Comparator,
    m: Mapping[str, Mapping[str, float]],
    u: Mapping[str, Mapping[str, float]],
    *,
    prior: float,
    prior_scope: str,
    missing: str,
) -> FellegiSunterModel:
    return FellegiSunterModel(
        comparator,
        m={k: dict(v) for k, v in m.items()},
        u={k: dict(v) for k, v in u.items()},
        prior=prior,
        prior_scope=prior_scope,  # type: ignore[arg-type]
        missing=missing,  # type: ignore[arg-type]
        training={"method": "manual"},
    )


def default_tables(
    comparator: Comparator,
) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, float]]]:
    """Editable starting values: m decreases and u increases across the ordered levels."""
    m: dict[str, dict[str, float]] = {}
    u: dict[str, dict[str, float]] = {}
    for spec in comparator.specs:
        levels = spec.level_ids
        n = len(levels)
        m_raw = [n - k for k in range(n)]
        u_raw = [k + 1 for k in range(n)]
        m[spec.name] = {lv: round(x / sum(m_raw), 4) for lv, x in zip(levels, m_raw, strict=True)}
        u[spec.name] = {lv: round(x / sum(u_raw), 4) for lv, x in zip(levels, u_raw, strict=True)}
    return m, u


def labelled_inputs(
    ds: Dataset,
    comparator: Comparator,
    cs: CandidateSet,
    *,
    keys: set[RecordKey] | None = None,
) -> tuple[list[Any], LabelSet]:
    """Vectors for candidate pairs (only pairs inside ``keys`` when given) and closed-world labels."""
    pairs = [p for p in cs.pairs if keys is None or (p.left in keys and p.right in keys)]
    if len(pairs) > MAX_FIT_VECTORS:
        raise ConfigurationError(
            f"{len(pairs)} vectors exceed the Lab fitting limit of {MAX_FIT_VECTORS}"
        )
    vectors = list(comparator.compare(pairs, ds.records))
    positives = [t for t in ds.truth if keys is None or (t[0] in keys and t[1] in keys)]
    if not positives:
        raise ConfigurationError("this subset has no labelled true pairs to learn from")
    return vectors, LabelSet.of(positives, closed_world=True)


def labelled_fit(
    ds: Dataset,
    comparator: Comparator,
    cs: CandidateSet,
    *,
    prior: float,
    smoothing: float,
    missing: str,
    keys: set[RecordKey] | None = None,
) -> tuple[FellegiSunterModel, tuple[str, ...]]:
    vectors, labels = labelled_inputs(ds, comparator, cs, keys=keys)
    estimate = fit_labeled(
        comparator,
        vectors,
        labels,
        prior=prior,
        prior_scope="candidate_population",
        smoothing=smoothing,
        missing=missing,  # type: ignore[arg-type]
    )
    return estimate.model, estimate.warnings


def em_fit(
    ds: Dataset,
    comparator: Comparator,
    cs: CandidateSet,
    *,
    config: EMConfig,
    prior_scope: str,
    progress: Callable[[EMStep], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    keys: set[RecordKey] | None = None,
    initial: Mapping[str, tuple[Sequence[float], Sequence[float]]] | None = None,
) -> EMResult:
    pairs = [p for p in cs.pairs if keys is None or (p.left in keys and p.right in keys)]
    if len(pairs) > MAX_FIT_VECTORS:
        raise ConfigurationError(
            f"{len(pairs)} vectors exceed the Lab fitting limit of {MAX_FIT_VECTORS}"
        )
    vectors = list(comparator.compare(pairs, ds.records))
    return fit_em(
        comparator,
        vectors,
        config=config,
        prior_scope=prior_scope,  # type: ignore[arg-type]
        on_iteration=progress,
        should_stop=should_stop,
        initial=initial,
    )


def em_config(
    *,
    smoothing: float,
    max_iterations: int,
    tolerance: float,
    starts: int,
    seed: int,
    initial_prior: float,
    estimate_prior: bool,
    missing: str,
    fixed: Sequence[str],
) -> EMConfig:
    if not 1 <= max_iterations <= MAX_EM_ITERATIONS_UI:
        raise ConfigurationError(f"iterations must be between 1 and {MAX_EM_ITERATIONS_UI}")
    if not 1 <= starts <= MAX_STARTS_UI:
        raise ConfigurationError(f"starts must be between 1 and {MAX_STARTS_UI}")
    return EMConfig(
        smoothing=smoothing,
        max_iterations=max_iterations,
        tolerance=tolerance,
        starts=starts,
        seed=seed,
        initial_prior=initial_prior,
        estimate_prior=estimate_prior,
        missing=missing,  # type: ignore[arg-type]
        fixed=frozenset(fixed),
    )


def parameter_rows(
    model: FellegiSunterModel, before: FellegiSunterModel | None = None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in model.comparator.names:
        for level, m_value in model.m(name).items():
            u_value = model.u(name)[level]
            row: dict[str, Any] = {
                "id": f"{name}:{level}",
                "field": name,
                "level": level,
                "m": f"{m_value:.4f}",
                "u": f"{u_value:.4f}",
                "bits": f"{math.log2(m_value / u_value):+.3f}",
            }
            if before is not None and name in before.comparator.names and level in before.m(name):
                row["m_before"] = f"{before.m(name)[level]:.4f}"
                row["u_before"] = f"{before.u(name)[level]:.4f}"
            rows.append(row)
    return rows


def model_import_text(model: FellegiSunterModel) -> str:
    """Declarative export (no frequency values unless the caller asks for them)."""
    return model.to_json()


def model_import(text: str) -> FellegiSunterModel:
    if len(text.encode("utf-8")) > MAX_JSON_BYTES:
        raise ConfigurationError(
            f"artifact is larger than the Lab limit of {MAX_JSON_BYTES // 1024} KB"
        )
    return FellegiSunterModel.from_json(text)


# -- scoring, inspection and evaluation ------------------------------------------------------
def score_candidates(
    model: FellegiSunterModel,
    ds: Dataset,
    cs: CandidateSet,
    *,
    keys: set[RecordKey] | None = None,
) -> list[FSScore]:
    pairs = [p for p in cs.pairs if keys is None or (p.left in keys and p.right in keys)]
    return FellegiSunterEngine(model).score(pairs, ds.records)


def weighted_score_map(
    ds: Dataset, cs: CandidateSet
) -> dict[tuple[RecordKey, RecordKey], float | None]:
    matcher = L.build_matcher(L.DEFAULT_COMPARISONS, "renormalize", 0.5)
    return {(s.left, s.right): s.score for s in matcher.score(cs, ds.records)}


def inspect_rows(score: FSScore) -> list[dict[str, Any]]:
    return [
        {
            "id": c.field,
            "field": c.field,
            "level": c.level,
            "m": "—" if c.m is None else f"{c.m:.4f}",
            "u": "—" if c.u is None else f"{c.u:.4f}",
            "baseline": f"{c.baseline_bits:+.3f}",
            "tf": "—" if c.tf_bits is None else f"{c.tf_bits:+.3f}",
            "tf_status": c.tf_status,
            "total": f"{c.total_bits:+.3f}",
        }
        for c in score.contributions
    ]


def waterfall(score: FSScore) -> dict[str, list[Any]]:
    """Waterfall in bits: prior log-odds, one step per field, then the posterior log-odds."""
    labels = ["prior odds", *[c.field for c in score.contributions], "posterior odds"]
    measures = ["absolute", *["relative"] * len(score.contributions), "total"]
    values: list[float] = [score.prior_log2_odds]
    values += [c.total_bits for c in score.contributions]
    values.append(score.posterior_log2_odds if score.posterior_log2_odds is not None else 0.0)
    return {"labels": labels, "measures": measures, "values": values}


def evaluate_split(
    ds: Dataset,
    comparator: Comparator,
    cs: CandidateSet,
    *,
    seed: int,
    fit_method: str,
    prior: float,
    smoothing: float,
    accept: float,
    review: float | None,
) -> dict[str, Any]:
    """Entity-disjoint split: fit on the train half, evaluate on the held-out half only."""
    keys = set(ds.keys)
    assignment = split_entity_disjoint(keys, ds.truth, {"train": 0.5, "test": 0.5}, seed=seed)
    train_keys, test_keys = set(assignment["train"]), set(assignment["test"])
    partition, dropped = partition_pairs([(p.left, p.right) for p in cs.pairs], assignment)
    test_pair_set = set(partition["test"])
    truth_test = [t for t in ds.truth if t[0] in test_keys and t[1] in test_keys]
    if fit_method == "labelled":
        model, fit_warnings = labelled_fit(
            ds, comparator, cs, prior=prior, smoothing=smoothing, missing="neutral", keys=train_keys
        )
    else:
        result = em_fit(
            ds,
            comparator,
            cs,
            config=EMConfig(estimate_prior=True, starts=1, seed=seed, max_iterations=100),
            prior_scope="candidate_population",
            keys=train_keys,
        )
        if result.model is None:
            raise ConfigurationError(f"EM did not produce a model ({result.status})")
        model, fit_warnings = result.model, result.warnings
    scored = [
        s
        for s in score_candidates(model, ds, cs, keys=test_keys)
        if (s.left, s.right) in test_pair_set
    ]
    policy = DecisionPolicy(
        accept=accept,
        review=review,
        score_type="fs_posterior_probability",
        reviewed_fingerprint=model.fingerprint,
    )
    labels = LabelSet.of(truth_test, closed_world=True)
    entries = [(s.score, bool(labels.label((s.left, s.right)))) for s in scored]
    decisions = {"ACCEPT": 0, "REVIEW": 0, "REJECT": 0, "INSUFFICIENT_EVIDENCE": 0}
    accepted: list[tuple[RecordKey, RecordKey]] = []
    for s in scored:
        decision = policy.decide_pair(s)
        decisions[decision.value] += 1
        if decision is Decision.ACCEPT:
            accepted.append((s.left, s.right))
    proposed = [(p.left, p.right) for p in cs.pairs if (p.left, p.right) in test_pair_set]
    return {
        "model": model,
        "fit_warnings": fit_warnings,
        "scored": scored,
        "entries": entries,
        "policy": policy,
        "decisions": decisions,
        "truth_test": len(truth_test),
        "truth_pairs": truth_test,
        "proposed": proposed,
        "test_pairs": len(test_pair_set),
        "dropped": dropped,
        "recall": recall_report(truth_test, proposed, accepted),
        "train_records": len(train_keys),
        "test_records": len(test_keys),
        "labels": labels,
        "reliability": reliability(entries),
        "brier": brier_score(entries),
        "roc": roc_points(entries),
        "pr": pr_points(entries),
        "auc": auc_roc(entries),
        "ap": average_precision(entries),
        "sweep": sweep(entries, [round(x * 0.05, 2) for x in range(1, 20)]),
    }


def fmt(value: float | None, digits: int = 3) -> str:
    return "undefined" if value is None else f"{value:.{digits}f}"


# -- pipeline and resolution ------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class PipelineResult:
    dataset: str
    candidates: int
    blocking_recall: float
    comparator: Comparator
    model: FellegiSunterModel
    em_status: str
    scores: list[FSScore]
    policy: DecisionPolicy
    selection: DecisionEdges
    review_rows: list[dict[str, Any]]
    resolution: Resolution
    recall: Any
    stages: list[tuple[str, str]] = field(default_factory=list)


def run_pipeline(
    ds: Dataset,
    comparator: Comparator,
    *,
    accept: float,
    review: float,
    include_review: bool,
    method: str,
    seed: int = 7,
    max_iterations: int = 100,
) -> PipelineResult:
    cs = candidates_for(ds)
    truth = list(ds.truth)
    recall_of_blocking = blocking_recall(cs, truth)
    result = em_fit(
        ds,
        comparator,
        cs,
        config=EMConfig(estimate_prior=True, starts=2, seed=seed, max_iterations=max_iterations),
        prior_scope="candidate_population",
    )
    if result.model is None:
        raise ConfigurationError(f"EM did not produce a model ({result.status})")
    model = result.model
    scores = FellegiSunterEngine(model).score(cs, ds.records)
    policy = DecisionPolicy(
        accept=accept,
        review=review,
        score_type="fs_posterior_probability",
        reviewed_fingerprint=model.fingerprint,
    )
    selection = decisions_to_edges(scores, policy, include_review=include_review)
    review_rows = [
        {
            "id": str(i),
            "left": s.left.record_id,
            "right": s.right.record_id,
            "posterior": fmt(s.score, 4),
        }
        for i, s in enumerate(x for x in scores if policy.decide_pair(x) is Decision.REVIEW)
    ]
    resolution = Resolver(
        ResolutionPolicy(method=method, threshold=0.0, max_assignment_size=400)  # type: ignore[arg-type]
    ).resolve(ds.keys, selection.edges)
    report = recall_report(
        truth, [(p.left, p.right) for p in cs.pairs], [(e.a, e.b) for e in selection.edges]
    )
    multi = sum(1 for c in resolution.clusters if c.size > 1)
    stages = [
        ("prepare", f"{len(ds.left)} left and {len(ds.right)} right synthetic records"),
        ("block", f"{len(cs.pairs)} candidates; blocking recall {recall_of_blocking:.3f}"),
        ("compare", f"{len(comparator.specs)} comparisons; fingerprint {comparator.fingerprint}"),
        (
            "fit",
            f"EM {result.status}, {result.iterations} iterations; prior {model.prior:.4f} (candidate scope)",
        ),
        ("score", f"posterior probability for {len(scores)} pairs; model {model.fingerprint}"),
        (
            "decide",
            f"ACCEPT {selection.counts['ACCEPT']}, REVIEW {selection.counts['REVIEW']}, "
            f"REJECT {selection.counts['REJECT']}; review excluded: {selection.review_excluded}",
        ),
        (
            "resolve",
            f"{method}: {len(resolution.accepted)} accepted links, {multi} multi-record clusters",
        ),
    ]
    return PipelineResult(
        dataset=ds.key,
        candidates=len(cs.pairs),
        blocking_recall=recall_of_blocking or 0.0,
        comparator=comparator,
        model=model,
        em_status=result.status,
        scores=scores,
        policy=policy,
        selection=selection,
        review_rows=review_rows,
        resolution=resolution,
        recall=report,
        stages=stages,
    )


def safe_error(exc: Exception) -> str:
    return str(exc) if isinstance(exc, (IdemError, ValueError)) else f"{type(exc).__name__}"


# -- TF-IDF (similarity page) ---------------------------------------------------------------------
DEFAULT_CORPUS = "\n".join(
    [
        "ACME WIDGETS CORPORATION",
        "ACME GADGETS LLC",
        "GLOBEX LOGISTICS",
        "GLOBEX CORP",
        "INITECH SOFTWARE",
        "STARK INDUSTRIES",
        "WAYNE ENTERPRISES",
        "TYRELL ROBOTICS",
    ]
)


def tfidf_fit(corpus: str, *, sublinear: bool, oov: str) -> TfidfModel:
    documents = [line for line in corpus.splitlines() if line.strip()]
    if not documents:
        raise ConfigurationError("the corpus needs at least one non-empty line")
    if len(documents) > MAX_CORPUS_LINES:
        raise ConfigurationError(f"the Lab corpus limit is {MAX_CORPUS_LINES} lines")
    return TfidfModel.fit(documents, sublinear_tf=sublinear, oov=oov)  # type: ignore[arg-type]


def tfidf_token_rows(model: TfidfModel, text: str) -> list[dict[str, Any]]:
    weights = model.vector(text)
    rows = []
    for token in tokenize(text):
        df = model.document_frequency(token)
        idf = model.idf(token)
        rows.append(
            {
                "id": token,
                "token": token,
                "in_corpus": "yes"
                if df is not None
                else "no (max idf)"
                if model.oov == "max_idf"
                else "no (ignored)",
                "df": "—" if df is None else str(df),
                "idf": "—" if idf is None else f"{idf:.4f}",
                "weight": f"{weights.get(token, 0.0):.4f}",
            }
        )
    return rows


def ensure_threshold(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigurationError("threshold must be a finite number")
    if not 0.0 <= value <= 1.0:
        raise ConfigurationError("threshold must be between 0 and 1")
    return float(value)


def resolution_source(
    result: PipelineResult,
    ds: Dataset,
    *,
    include_review: bool,
) -> tuple[dict[str, Any], list[Any], list[str]]:
    """Edges for the Resolution page from a pipeline run, through the SDK bridge only."""
    selection = decisions_to_edges(result.scores, result.policy, include_review=include_review)
    note = (
        f"Score type {selection.score_type} · model {selection.config_fingerprint} · "
        f"{'ACCEPT and REVIEW' if include_review else 'ACCEPT only'} · "
        f"REVIEW pairs excluded: {selection.review_excluded}"
    )
    source: dict[str, Any] = {"scores": [], "nodes": ds.keys, "records": ds.records, "review": None}
    return source, list(selection.edges), [note]


def soft_tfidf_view(model: TfidfModel, a: str, b: str, threshold: float) -> dict[str, Any]:
    """Soft TF-IDF score and token alignments in both directions (SDK: SoftTfidf)."""
    from idem.similarity.soft_tfidf import SoftTfidf

    soft = SoftTfidf(model, threshold=ensure_threshold(threshold))
    explanation = soft.alignments(a, b)
    rows = []
    for direction, label in (("left_to_right", "A → B"), ("right_to_left", "B → A")):
        for index, item in enumerate(explanation[direction]):
            rows.append(
                {
                    "id": f"{direction}-{index}",
                    "direction": label,
                    "source": item.source,
                    "target": item.target,
                    "inner": f"{item.inner:.4f}",
                    "contribution": f"{item.contribution:.4f}",
                }
            )
    return {
        "score": soft(a, b),
        "fingerprint": soft.fingerprint,
        "inner": soft.inner_id,
        "rows": rows,
    }


def frequency_reference(ds: Dataset, field: str, preprocess: str) -> TermFrequency:
    """Term-frequency table for one field, declared reference: the left records of this dataset."""
    return TermFrequency.from_values(
        (record.get(field) for record in ds.left),
        preprocess=preprocess,  # type: ignore[arg-type]
        smoothing=1.0,
        level="exact",
        unseen="neutral",
    )
