"""Probabilistic linkage end to end on synthetic data (IDEM 0.4).

Pipeline: records -> blocking -> comparison levels -> EM estimation -> posterior probabilities
-> decisions bound to the model -> resolution, with labelled evaluation. Every number printed
is computed by the SDK from the synthetic records below. Nothing here is a trained or
production-calibrated model.
"""

from __future__ import annotations

import random

from idem.blocking import CandidateGenerator, ExactBlock, PrefixBlock, evaluate_blocking
from idem.comparison import MISSING_LEVEL, AtLeast, Comparator, ComparisonSpec, Exact, Level
from idem.contracts import RecordKey, make_records
from idem.evaluation import LabelSet, recall_report, sweep
from idem.matching import DecisionPolicy
from idem.probabilistic import EMConfig, FellegiSunterEngine, FellegiSunterModel, fit_em
from idem.resolution import ResolutionPolicy, Resolver, decisions_to_edges

STREETS = ["Main", "Oak", "Pine", "Maple", "Cedar", "Elm", "Walnut", "Willow", "Birch", "Spruce"]
NAMES = ["Acme", "Globex", "Initech", "Umbrella", "Stark", "Wayne", "Wonka", "Tyrell", "Hooli"]
KINDS = ["Widgets", "Logistics", "Foods", "Pharma", "Textiles", "Robotics", "Supply", "Freight"]
SUFFIXES = ["", " Inc", " LLC", " Corporation", " Ltd"]


def synthetic(
    seed: int = 20261216, entities: int = 300
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[tuple[str, str]]]:
    rng = random.Random(seed)  # noqa: S311 - synthetic example data, not security material
    left, right, truth = [], [], []
    for i in range(entities):
        name = f"{rng.choice(NAMES)} {rng.choice(KINDS)}"
        street = f"{rng.randint(10, 999)} {rng.choice(STREETS)} St"
        postal = f"{rng.randint(10000, 19999)}"
        left.append(
            {
                "id": f"L{i:04d}",
                "name": name + rng.choice(SUFFIXES),
                "street": street,
                "postal_code": postal,
            }
        )
    for j, source in enumerate(left):
        if rng.random() < 0.7:  # a noisy copy of an existing entity
            name = source["name"].upper() if rng.random() < 0.4 else source["name"]
            name = name.replace(" Corporation", " Corp")
            if rng.random() < 0.2 and len(name) > 6:  # adjacent-character typo
                cut = rng.randrange(1, len(name) - 2)
                name = name[:cut] + name[cut + 1] + name[cut] + name[cut + 2 :]
            street = (
                source["street"].replace(" St", " Street")
                if rng.random() < 0.3
                else source["street"]
            )
            postal = source["postal_code"] if rng.random() < 0.9 else ""
            right.append({"id": f"R{j:04d}", "name": name, "street": street, "postal_code": postal})
            truth.append((source["id"], f"R{j:04d}"))
    for k in range(len(right) // 2):  # records about entities that exist on one side only
        name = f"{rng.choice(NAMES)} {rng.choice(KINDS)}{rng.choice(SUFFIXES)}"
        right.append(
            {
                "id": f"X{k:04d}",
                "name": name,
                "street": f"{rng.randint(10, 999)} {rng.choice(STREETS)} Ave",
                "postal_code": f"{rng.randint(10000, 19999)}",
            }
        )
    return left, right, truth


def main() -> None:
    left_rows, right_rows, truth_ids = synthetic()
    fields = ("name", "street", "postal_code")
    left = make_records(left_rows, source="crm", id_field="id", fields=fields)
    right = make_records(right_rows, source="shipments", id_field="id", fields=fields)
    records = {r.key: r for r in [*left, *right]}
    truth = [(RecordKey("crm", a), RecordKey("shipments", b)) for a, b in truth_ids]
    print(f"records: {len(left)} left, {len(right)} right; labelled true pairs: {len(truth)}")

    # 1. Blocking (candidate generation) and its measured recall.
    rules = [ExactBlock("postal_code"), PrefixBlock("name", 4)]
    candidates = CandidateGenerator(rules, max_block_size=200, oversized="skip").generate(
        left, right
    )
    blocking = evaluate_blocking(candidates, truth, rules=rules, records=[*left, *right])
    print(f"candidates: {len(candidates)}; blocking recall: {blocking.recall:.3f}")

    # 2. Comparison levels: ordered, categorical, missing kept separate.
    comparator = Comparator(
        [
            ComparisonSpec(
                "name",
                (
                    Level("exact", Exact()),
                    Level("near", AtLeast(0.92)),
                    Level("similar", AtLeast(0.82)),
                    Level("other", None),
                ),
                "similarity.jaro_winkler",
            ),
            ComparisonSpec(
                "street", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
            ),
            ComparisonSpec(
                "postal_code", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
            ),
        ]
    )
    vectors = list(comparator.compare(candidates, records))
    missing = sum(1 for v in vectors if MISSING_LEVEL in v.levels)
    print(f"comparison vectors: {len(vectors)} ({missing} with a missing field)")

    # 3. Unsupervised EM. The prior is estimated from candidate pairs, so its scope says so.
    result = fit_em(
        comparator,
        vectors,
        config=EMConfig(estimate_prior=True, starts=3, seed=7, max_iterations=200),
        prior_scope="candidate_population",
    )
    model = result.model
    assert model is not None, result.status
    print(
        f"EM: {result.status} after {result.iterations} iterations; prior (candidate scope) = {model.prior:.4f}"
    )
    for name in comparator.names:
        m = ", ".join(f"{lv} {p:.3f}" for lv, p in model.m(name).items())
        u = ", ".join(f"{lv} {p:.3f}" for lv, p in model.u(name).items())
        print(f"  {name}: m[{m}]  u[{u}]")
    for warning in result.warnings[:2]:
        print(f"  warning: {warning}")

    # 4. Posterior probabilities, decisions bound to this model, and the review band.
    engine = FellegiSunterEngine(model)
    scores = engine.score(candidates, records)
    policy = DecisionPolicy(
        accept=0.9,
        review=0.5,
        score_type="fs_posterior_probability",
        reviewed_fingerprint=model.fingerprint,
    )
    selection = decisions_to_edges(scores, policy, include_review=False)
    print(
        f"decisions: {selection.counts}; review pairs excluded from resolution: {selection.review_excluded}"
    )

    # 5. Labelled evaluation of the scored candidates (closed-world negatives declared).
    labels = LabelSet.of(truth, closed_world=True)
    entries = []
    for s in scores:
        label = labels.label((s.left, s.right))
        if label is not None:
            entries.append((s.score, label))
    for point in sweep(entries, [0.5, 0.9]):
        p = "undefined" if point.precision is None else f"{point.precision:.3f}"
        r = "undefined" if point.recall is None else f"{point.recall:.3f}"
        print(
            f"threshold {point.threshold:.2f}: precision {p}, recall {r} (tp {point.tp}, fp {point.fp}, fn {point.fn})"
        )
    accepted = [(e.a, e.b) for e in selection.edges]
    proposed = [(c.left, c.right) for c in candidates.pairs]
    report = recall_report(truth, proposed, accepted)
    print(
        f"recall: candidate {report.candidate_recall:.3f}, conditional scoring {report.conditional_scoring_recall:.3f}, "
        f"end-to-end {report.end_to_end_recall:.3f}"
    )

    # 6. Resolution: one-to-one assignment over the accepted probability edges only.
    resolution = Resolver(
        ResolutionPolicy(method="one_to_one", threshold=0.0, max_assignment_size=400)
    ).resolve(records, selection.edges)
    linked = sum(1 for c in resolution.clusters if c.size == 2)
    print(
        f"resolution (one_to_one): {len(resolution.accepted)} links, {linked} two-record clusters, {len(resolution.conflicts)} conflicts"
    )

    # 7. A manual, fully specified model (no fitting) scores the same pair without any training data.
    manual = FellegiSunterModel(
        comparator,
        m={
            "name": {"exact": 0.85, "near": 0.1, "similar": 0.03, "other": 0.02},
            "street": {"exact": 0.6, "other": 0.4},
            "postal_code": {"exact": 0.9, "other": 0.1},
        },
        u={
            "name": {"exact": 0.01, "near": 0.02, "similar": 0.07, "other": 0.9},
            "street": {"exact": 0.02, "other": 0.98},
            "postal_code": {"exact": 0.03, "other": 0.97},
        },
        prior=0.05,
        prior_scope="all_pairs",
    )
    first = candidates.pairs[0]
    vector = comparator.compare_pair(records[first.left], records[first.right])
    manual_score = manual.score(vector, (records[first.left], records[first.right]))
    print(
        f"manual model, first candidate: posterior {manual_score.score:.4f} (weight {manual_score.match_weight:.3f} bits; not fitted)"
    )


if __name__ == "__main__":
    main()
