"""Labelled estimation and penalized EM (0.4): recovery, monotonicity, orientation, guards."""

from __future__ import annotations

import itertools
import random

import pytest

from idem.comparison import AtLeast, Comparator, ComparisonSpec, ComparisonVector, Exact, Level
from idem.contracts.linkage import RecordKey
from idem.errors import ConfigurationError
from idem.evaluation import LabelSet
from idem.probabilistic import EMConfig, fit_em, fit_labeled


def comparator() -> Comparator:
    return Comparator(
        [
            ComparisonSpec(
                "name",
                (Level("exact", Exact()), Level("near", AtLeast(0.9)), Level("other", None)),
                "similarity.jaro_winkler",
            ),
            ComparisonSpec(
                "city", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
            ),
            ComparisonSpec(
                "zip", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
            ),
        ]
    )


TRUE_M = {"name": [0.85, 0.12, 0.03], "city": [0.95, 0.05], "zip": [0.9, 0.1]}
TRUE_U = {"name": [0.02, 0.08, 0.90], "city": [0.04, 0.96], "zip": [0.03, 0.97]}


def synthetic(n: int, prior: float, seed: int = 7, c: Comparator | None = None):  # type: ignore[no-untyped-def]
    c = c or comparator()
    rng = random.Random(seed)  # test data only
    vectors: list[ComparisonVector] = []
    truth: list[tuple[RecordKey, RecordKey]] = []

    def draw(probs: list[float]) -> int:
        x, acc = rng.random(), 0.0
        for k, p in enumerate(probs):
            acc += p
            if x < acc:
                return k
        return len(probs) - 1

    for i in range(n):
        match = rng.random() < prior
        table = TRUE_M if match else TRUE_U
        levels = tuple(spec.level_ids[draw(table[spec.name])] for spec in c.specs)
        a, b = RecordKey("a", str(i)), RecordKey("b", str(i))
        vectors.append(ComparisonVector(a, b, levels, c.fingerprint))
        if match:
            truth.append((a, b))
    return c, vectors, truth


@pytest.fixture(scope="module")
def data():  # type: ignore[no-untyped-def]
    return synthetic(20_000, prior=0.1)


def test_labelled_estimates_match_hand_computation() -> None:
    c = Comparator(
        [
            ComparisonSpec(
                "city", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
            )
        ]
    )
    keys = [(RecordKey("a", str(i)), RecordKey("b", str(i))) for i in range(10)]
    levels = ["exact"] * 4 + ["other"] * 1 + ["missing"] * 1  # matches
    levels += ["other"] * 3 + ["exact"] * 1  # non-matches
    vectors = [
        ComparisonVector(a, b, (lv,), c.fingerprint)
        for (a, b), lv in zip(keys, levels, strict=True)
    ]
    labels = LabelSet.of(keys[:6], keys[6:], closed_world=False)
    estimate = fit_labeled(c, vectors, labels, prior=0.1, prior_scope="all_pairs", smoothing=1.0)
    # Matches (labelled): exact 4, other 1, missing 1 -> non-missing n=5 with K=2:
    assert estimate.model.m("city")["exact"] == pytest.approx((4 + 1) / (5 + 2))
    assert estimate.model.m("city")["other"] == pytest.approx((1 + 1) / (5 + 2))
    # Non-matches: other 3, exact 1 (n=4): u
    assert estimate.model.u("city")["exact"] == pytest.approx((1 + 1) / (4 + 2))
    assert estimate.matches == 6 and estimate.non_matches == 4 and estimate.unlabelled == 0


def test_labelled_estimation_guards_and_unlabelled_handling() -> None:
    c, vectors, truth = synthetic(200, prior=0.2, seed=3)
    with pytest.raises(ConfigurationError):
        fit_labeled(
            c, vectors, LabelSet.of(truth), prior=0.1, prior_scope="all_pairs"
        )  # no negatives
    partial = LabelSet.of(truth[:10], [(RecordKey("a", "199"), RecordKey("b", "199"))])
    result = fit_labeled(c, vectors, partial, prior=0.1, prior_scope="all_pairs")
    assert result.unlabelled == len(vectors) - 11
    assert any("unlabelled" in w for w in result.warnings)
    closed = fit_labeled(
        c, vectors, LabelSet.of(truth[:10], closed_world=True), prior=0.1, prior_scope="all_pairs"
    )
    assert closed.non_matches == len(vectors) - 10
    assert any("closed world" in w for w in closed.warnings)
    with pytest.raises(ConfigurationError):
        fit_labeled(c, vectors, partial, prior=0.1, prior_scope="all_pairs", smoothing=0.0)


def test_em_recovers_identifiable_parameters(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    result = fit_em(
        c,
        vectors,
        config=EMConfig(estimate_prior=True, starts=3, seed=1, max_iterations=300),
        prior_scope="candidate_population",
    )
    assert result.status == "CONVERGED"
    model = result.model
    assert model is not None
    assert model.prior == pytest.approx(0.1, abs=0.02)
    assert model.m("name")["exact"] == pytest.approx(0.85, abs=0.03)
    assert model.u("name")["other"] == pytest.approx(0.90, abs=0.03)
    assert model.m("zip")["exact"] == pytest.approx(0.9, abs=0.03)
    assert result.oriented is False
    assert any("candidate pairs" in w for w in result.warnings)
    assert any("no ground truth" in w for w in result.warnings)


def test_penalized_objective_is_monotone(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    result = fit_em(
        c, vectors, config=EMConfig(estimate_prior=True, max_iterations=60), prior_scope="all_pairs"
    )
    objective = [step.penalized_objective for step in result.history]
    assert len(objective) >= 3
    assert all(later >= earlier - 1e-7 for earlier, later in itertools.pairwise(objective))


def test_fit_is_deterministic_for_a_seed_and_invariant_to_order(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    a = fit_em(c, vectors, config=EMConfig(estimate_prior=True, starts=1), prior_scope="all_pairs")
    b = fit_em(c, vectors, config=EMConfig(estimate_prior=True, starts=1), prior_scope="all_pairs")
    assert a.model is not None and b.model is not None
    assert a.model.fingerprint == b.model.fingerprint
    shuffled = list(vectors)
    random.Random(11).shuffle(shuffled)  # test-only permutation
    s = fit_em(c, shuffled, config=EMConfig(estimate_prior=True, starts=1), prior_scope="all_pairs")
    assert s.model is not None
    assert s.model.prior == pytest.approx(a.model.prior, abs=1e-9)
    for name in c.names:
        for level, value in a.model.m(name).items():
            assert s.model.m(name)[level] == pytest.approx(value, abs=1e-9)


def test_multi_start_reports_every_start(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    result = fit_em(
        c, vectors, config=EMConfig(starts=3, seed=5, max_iterations=80), prior_scope="all_pairs"
    )
    assert [s.initialization for s in result.starts] == ["default", "perturbed", "perturbed"]
    assert result.model is not None
    assert result.model.training["starts"] == 3


def test_reversed_initialization_is_oriented_back(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    reversed_init = {
        "name": ([0.03, 0.12, 0.85], [0.90, 0.08, 0.02]),
        "city": ([0.05, 0.95], [0.96, 0.04]),
        "zip": ([0.1, 0.9], [0.97, 0.03]),
    }
    result = fit_em(
        c,
        vectors,
        config=EMConfig(estimate_prior=True, max_iterations=300),
        prior_scope="all_pairs",
        initial=reversed_init,
    )
    assert result.model is not None
    assert result.oriented is True
    assert result.model.m("name")["exact"] > result.model.u("name")["exact"]
    assert result.model.prior == pytest.approx(0.1, abs=0.03)
    assert any("swapped" in w for w in result.warnings)


def test_fixed_parameters_do_not_move(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    initial = {
        "name": ([0.7, 0.2, 0.1], [0.05, 0.15, 0.8]),
        "city": ([0.6, 0.4], [0.1, 0.9]),
        "zip": ([0.5, 0.5], [0.2, 0.8]),
    }
    result = fit_em(
        c,
        vectors,
        config=EMConfig(fixed=frozenset({"zip", "prior"}), initial_prior=0.15, max_iterations=50),
        prior_scope="all_pairs",
        initial=initial,
    )
    assert result.model is not None
    assert result.model.m("zip") == {"exact": 0.5, "other": 0.5}
    assert result.model.u("zip") == {"exact": 0.2, "other": 0.8}
    assert result.model.prior == pytest.approx(0.15)
    assert any("not swapped" in w or "fixed" in w for w in result.warnings)


def test_fixed_name_must_exist() -> None:
    c, vectors, _ = synthetic(50, prior=0.1)
    with pytest.raises(ConfigurationError, match="unknown"):
        fit_em(c, vectors, config=EMConfig(fixed=frozenset({"nope"})), prior_scope="all_pairs")


def test_cancellation_returns_no_model(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 2

    result = fit_em(
        c, vectors, config=EMConfig(max_iterations=50), prior_scope="all_pairs", should_stop=stop
    )
    assert result.status == "CANCELLED"
    assert result.model is None
    assert len(result.history) == 2


def test_iteration_cap_is_reported(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    result = fit_em(c, vectors, config=EMConfig(max_iterations=1), prior_scope="all_pairs")
    assert result.status == "MAX_ITERATIONS"
    assert result.iterations == 1
    assert result.model is not None
    assert any("did not converge" in w for w in result.warnings)


def test_all_missing_field_is_flagged_not_estimated(data) -> None:  # type: ignore[no-untyped-def]
    from idem.comparison import MISSING_LEVEL

    c, vectors, _ = data
    blank = [
        ComparisonVector(v.left, v.right, (v.levels[0], v.levels[1], MISSING_LEVEL), c.fingerprint)
        for v in vectors[:2000]
    ]
    result = fit_em(c, blank, config=EMConfig(), prior_scope="all_pairs")
    assert result.model is not None
    assert any(w.startswith("zip: no non-missing") for w in result.warnings)
    assert any("fewer than three" in w for w in result.warnings)


def test_empty_and_invalid_configurations_are_rejected() -> None:
    c = comparator()
    with pytest.raises(ConfigurationError, match="no comparison vectors"):
        fit_em(c, [], config=EMConfig(), prior_scope="all_pairs")
    with pytest.raises(ConfigurationError):
        EMConfig(smoothing=0.0)
    with pytest.raises(ConfigurationError):
        EMConfig(max_iterations=10_001)
    with pytest.raises(ConfigurationError):
        EMConfig(starts=21)
    with pytest.raises(ConfigurationError):
        EMConfig(tolerance=0.0)
    with pytest.raises(ConfigurationError):
        EMConfig(initial_prior=1.0)
    with pytest.raises(ConfigurationError):
        EMConfig(seed=-1)
    with pytest.raises(ConfigurationError):
        EMConfig(missing="guess")  # type: ignore[arg-type]
    _, vectors, _ = synthetic(20, prior=0.1)
    with pytest.raises(ConfigurationError, match="prior_scope"):
        fit_em(c, vectors, config=EMConfig(), prior_scope="global")  # type: ignore[arg-type]


def test_initial_tables_are_validated(data) -> None:  # type: ignore[no-untyped-def]
    c, vectors, _ = data
    bad = {
        "name": ([0.5, 0.5], [0.5, 0.5]),
        "city": ([0.5, 0.5], [0.5, 0.5]),
        "zip": ([0.5, 0.5], [0.5, 0.5]),
    }
    with pytest.raises(ConfigurationError, match="wrong number of levels"):
        fit_em(c, vectors, config=EMConfig(), prior_scope="all_pairs", initial=bad)
    incomplete = {"name": ([0.5, 0.3, 0.2], [0.5, 0.3, 0.2])}
    with pytest.raises(ConfigurationError, match="cover every comparison"):
        fit_em(c, vectors, config=EMConfig(), prior_scope="all_pairs", initial=incomplete)


def test_modeled_missing_adds_a_level_to_every_table() -> None:
    from idem.comparison import MISSING_LEVEL

    c = comparator()
    vectors = [
        ComparisonVector(
            RecordKey("a", str(i)),
            RecordKey("b", str(i)),
            ("exact", "exact", MISSING_LEVEL),
            c.fingerprint,
        )
        for i in range(40)
    ] + [
        ComparisonVector(
            RecordKey("a", f"x{i}"),
            RecordKey("b", f"x{i}"),
            ("other", "other", "exact"),
            c.fingerprint,
        )
        for i in range(40)
    ]
    result = fit_em(c, vectors, config=EMConfig(missing="modeled"), prior_scope="all_pairs")
    assert result.model is not None
    assert MISSING_LEVEL in result.model.m("zip")
    assert result.model.missing == "modeled"
