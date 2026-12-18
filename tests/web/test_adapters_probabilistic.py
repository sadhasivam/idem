"""IDEM Lab probabilistic adapters: displayed values equal direct SDK calls; inputs are bounded."""

from __future__ import annotations

import json
import math

import pytest

from idem.errors import ConfigurationError
from idem.evaluation import recall_report
from idem.probabilistic import FellegiSunterModel
from idem.web import adapters_probabilistic as P


@pytest.fixture(scope="module")
def linkage():  # type: ignore[no-untyped-def]
    ds = P.dataset("linkage")
    comparator = P.build_comparator(P.DEFAULT_CONFIG)
    return ds, comparator


def test_default_configuration_builds_and_round_trips_through_python_snippet(linkage) -> None:  # type: ignore[no-untyped-def]
    _, comparator = linkage
    namespace: dict[str, object] = {}
    exec(P.config_python(comparator), namespace)  # noqa: S102 - generated from validated config only
    rebuilt = namespace["comparator"]
    assert rebuilt.fingerprint == comparator.fingerprint  # type: ignore[attr-defined]


def test_invalid_configurations_are_reported_as_text() -> None:
    bad_threshold = {
        "name": {
            "algorithm": "similarity.jaro_winkler",
            "levels": [{"id": "near", "kind": "at_least", "threshold": None}],
        }
    }
    with pytest.raises(ConfigurationError, match="numeric threshold"):
        P.build_comparator(bad_threshold)
    descending = {
        "name": {
            "algorithm": "similarity.jaro_winkler",
            "levels": [
                {"id": "a", "kind": "at_least", "threshold": 0.5},
                {"id": "b", "kind": "at_least", "threshold": 0.9},
            ],
        }
    }
    with pytest.raises(ConfigurationError, match="strictly decrease"):
        P.build_comparator(descending)
    unknown = {"name": {"algorithm": "similarity.nope", "levels": []}}
    with pytest.raises(ConfigurationError):
        P.build_comparator(unknown)


def test_vector_rows_and_explanations_equal_sdk_levels(linkage) -> None:  # type: ignore[no-untyped-def]
    ds, comparator = linkage
    cs = P.candidates_for(ds)
    pair = (cs.pairs[0].left, cs.pairs[0].right)
    rows = P.vector_rows(comparator, [pair], ds.records, selected=pair)
    vector = comparator.compare_pair(
        ds.records[pair[0]], ds.records[pair[1]], include_similarity=True
    )
    for name, level in zip(comparator.names, vector.levels, strict=True):
        assert rows[0][name] == level
    assert rows[0]["selected"] == "◆"
    reasons = P.explain_levels(comparator, ds.records[pair[0]], ds.records[pair[1]])
    assert len(reasons) == len(comparator.specs)
    assert all(
        ds.records[pair[0]].get("name") not in r for r in reasons if ds.records[pair[0]].get("name")
    )


def test_manual_model_and_scores_equal_direct_sdk_scores(linkage) -> None:  # type: ignore[no-untyped-def]
    ds, comparator = linkage
    m, u = P.default_tables(comparator)
    model = P.manual_model(comparator, m, u, prior=0.05, prior_scope="all_pairs", missing="neutral")
    cs = P.candidates_for(ds)
    scores = P.score_candidates(model, ds, cs)
    first = scores[0]
    direct = model.score(
        comparator.compare_pair(ds.records[first.left], ds.records[first.right]),
        (ds.records[first.left], ds.records[first.right]),
    )
    assert first.score == pytest.approx(direct.score)
    assert [r["total"] for r in P.inspect_rows(first)] == [
        f"{c.total_bits:+.3f}" for c in first.contributions
    ]
    wf = P.waterfall(first)
    assert wf["labels"][0] == "prior odds" and wf["labels"][-1] == "posterior odds"
    assert wf["values"][-1] == pytest.approx(first.posterior_log2_odds)


def test_manual_tables_are_validated_before_use(linkage) -> None:  # type: ignore[no-untyped-def]
    _, comparator = linkage
    m, u = P.default_tables(comparator)
    broken = {k: dict(v) for k, v in m.items()}
    first_field = comparator.names[0]
    broken[first_field] = {lv: 0.3 for lv in broken[first_field]}
    with pytest.raises(ConfigurationError, match="sum to 1"):
        P.manual_model(
            comparator, broken, u, prior=0.05, prior_scope="all_pairs", missing="neutral"
        )
    with pytest.raises(ConfigurationError):
        P.manual_model(comparator, m, u, prior=1.0, prior_scope="all_pairs", missing="neutral")


def test_em_bounds_are_enforced_before_any_fit() -> None:
    with pytest.raises(ConfigurationError, match="iterations"):
        P.em_config(
            smoothing=1.0,
            max_iterations=10_000,
            tolerance=1e-6,
            starts=1,
            seed=0,
            initial_prior=0.1,
            estimate_prior=False,
            missing="neutral",
            fixed=[],
        )
    with pytest.raises(ConfigurationError, match="starts"):
        P.em_config(
            smoothing=1.0,
            max_iterations=10,
            tolerance=1e-6,
            starts=99,
            seed=0,
            initial_prior=0.1,
            estimate_prior=False,
            missing="neutral",
            fixed=[],
        )


def test_model_import_rejects_oversized_and_tampered_artifacts(linkage) -> None:  # type: ignore[no-untyped-def]
    _, comparator = linkage
    m, u = P.default_tables(comparator)
    model = P.manual_model(comparator, m, u, prior=0.05, prior_scope="all_pairs", missing="neutral")
    text = P.model_import_text(model)
    assert P.model_import(text).fingerprint == model.fingerprint
    with pytest.raises(ConfigurationError, match="Lab limit"):
        P.model_import(" " * (P.MAX_JSON_BYTES + 1))
    tampered = json.loads(text)
    tampered["prior"] = 0.5
    with pytest.raises(ConfigurationError, match="fingerprint"):
        P.model_import(json.dumps(tampered))


def test_exports_contain_no_record_values(linkage) -> None:  # type: ignore[no-untyped-def]
    ds, comparator = linkage
    m, u = P.default_tables(comparator)
    model = P.manual_model(comparator, m, u, prior=0.05, prior_scope="all_pairs", missing="neutral")
    exported = P.model_import_text(model) + P.config_json(comparator) + P.config_python(comparator)
    for record in ds.left[:5]:
        name = record.get("name")
        assert name is None or name not in exported


def test_labelled_estimation_declares_closed_world(linkage) -> None:  # type: ignore[no-untyped-def]
    ds, comparator = linkage
    cs = P.candidates_for(ds)
    model, warnings = P.labelled_fit(
        ds, comparator, cs, prior=0.05, smoothing=1.0, missing="neutral"
    )
    assert isinstance(model, FellegiSunterModel)
    assert model.training["matches"] == len(ds.truth)  # 33 labelled matches, all within candidates
    assert any("closed world" in w for w in warnings)


def test_pipeline_is_deterministic_and_reports_scope(linkage) -> None:  # type: ignore[no-untyped-def]
    ds, comparator = linkage
    first = P.run_pipeline(
        ds, comparator, accept=0.9, review=0.5, include_review=False, method="one_to_one"
    )
    second = P.run_pipeline(
        ds, comparator, accept=0.9, review=0.5, include_review=False, method="one_to_one"
    )
    assert first.model.fingerprint == second.model.fingerprint
    assert first.selection.counts == second.selection.counts
    assert first.model.prior_scope == "candidate_population"
    assert first.recall.end_to_end_recall is not None
    stage_names = [name for name, _ in first.stages]
    assert stage_names == ["prepare", "block", "compare", "fit", "score", "decide", "resolve"]


def test_pipeline_resolution_source_refuses_review_by_default(linkage) -> None:  # type: ignore[no-untyped-def]
    ds, comparator = linkage
    result = P.run_pipeline(
        ds, comparator, accept=0.9, review=0.2, include_review=False, method="connected_components"
    )
    source, edges, notes = P.resolution_source(result, ds, include_review=False)
    assert all(e.score >= 0.9 for e in edges)
    assert "ACCEPT only" in notes[0] and result.model.fingerprint in notes[0]
    assert source["nodes"] == ds.keys


def test_evaluation_split_is_entity_disjoint_and_reports_three_recalls() -> None:
    ds = P.dataset("hard")
    comparator = P.build_comparator(P.DEFAULT_CONFIG)
    cs = P.candidates_for(ds)
    ev = P.evaluate_split(
        ds,
        comparator,
        cs,
        seed=5,
        fit_method="labelled",
        prior=0.05,
        smoothing=1.0,
        accept=0.8,
        review=0.4,
    )
    assert ev["train_records"] + ev["test_records"] == len(ds.keys)
    assert sum(ev["decisions"].values()) == ev["test_pairs"]
    report = recall_report(ev["truth_pairs"], ev["proposed"], [])
    assert report.end_to_end_recall == 0.0
    recalls = [
        ev["recall"].candidate_recall,
        ev["recall"].conditional_scoring_recall,
        ev["recall"].end_to_end_recall,
    ]
    assert all(r is None or 0.0 <= r <= 1.0 for r in recalls)
    assert ev["brier"][0] is None or 0.0 <= ev["brier"][0] <= 1.0
    assert math.isfinite(ev["recall"].candidate_recall or 0.0)


def test_hard_dataset_is_reproducible_and_has_lookalikes() -> None:
    first = P.dataset("hard")
    second = P.dataset("hard")
    assert [r.key for r in first.right] == [r.key for r in second.right]
    lookalikes = [r for r in first.right if r.key.record_id.startswith("N")]
    assert len(lookalikes) == 60


def test_tfidf_adapter_reports_document_frequency_and_empty_inputs() -> None:
    model = P.tfidf_fit(P.DEFAULT_CORPUS, sublinear=False, oov="max_idf")
    rows = P.tfidf_token_rows(model, "ACME WIDGETS ZZZ")
    by_token = {r["token"]: r for r in rows}
    assert by_token["acme"]["df"] == "2"
    assert by_token["zzz"]["df"] == "—"
    assert model.cosine("", "") == 0.0
    with pytest.raises(ConfigurationError):
        P.tfidf_fit("   \n  ", sublinear=False, oov="max_idf")
    with pytest.raises(ConfigurationError):
        P.tfidf_fit("\n".join(["x"] * (P.MAX_CORPUS_LINES + 1)), sublinear=False, oov="max_idf")


def test_threshold_and_error_helpers() -> None:
    assert P.ensure_threshold(0.5) == 0.5
    with pytest.raises(ConfigurationError):
        P.ensure_threshold(float("nan"))
    with pytest.raises(ConfigurationError):
        P.ensure_threshold(2)
    assert P.safe_error(KeyError("secret")) == "KeyError"
    assert P.fmt(None) == "undefined"


def test_frequency_reference_is_the_left_records_and_changes_the_scored_model(linkage) -> None:  # type: ignore[no-untyped-def]
    ds, comparator = linkage
    tf = P.frequency_reference(
        ds, "city", comparator.specs[comparator.names.index("city")].preprocess
    )
    assert tf.total == len(ds.left) - sum(1 for r in ds.left if not r.get("city"))
    m, u = P.default_tables(comparator)
    base = P.manual_model(comparator, m, u, prior=0.05, prior_scope="all_pairs", missing="neutral")
    adjusted = base.with_frequency({"city": tf})
    assert adjusted.fingerprint != base.fingerprint
    cs = P.candidates_for(ds)
    key = next(
        (p.left, p.right)
        for p in cs.pairs
        if ds.records[p.left].get("city")
        and ds.records[p.left].get("city") == ds.records[p.right].get("city")
    )
    left, right = ds.records[key[0]], ds.records[key[1]]
    scored = adjusted.score(comparator.compare_pair(left, right), (left, right))
    city = next(c for c in scored.contributions if c.field == "city")
    assert city.tf_status in {"observed", "unseen_neutral"}
    assert city.total_bits == pytest.approx(city.baseline_bits + (city.tf_bits or 0.0))
