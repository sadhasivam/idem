"""IDEM Lab probabilistic pages in a simulated browser (no real browser, no network)."""

from __future__ import annotations

import pytest

pytest.importorskip("nicegui")
pytest.importorskip("pytest_asyncio")

from nicegui.testing.user_simulation import user_simulation

from idem.web.app import root

pytestmark = pytest.mark.asyncio


async def test_probabilistic_section_is_in_linkage_navigation() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/")
        await user.should_see("Probabilistic matching")
        for marker in (
            "nav-pipeline",
            "nav-comparison",
            "nav-model",
            "nav-inspector",
            "nav-evaluation",
        ):
            user.find(marker=marker)


async def test_comparison_builder_validates_and_explains() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/comparison")
        await user.should_see("Valid ·")
        await user.should_see("Why this pair falls in these levels")
        await user.should_see("Python")


async def test_model_manual_build_and_labelled_fit() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/model")
        user.find(marker="build").click()
        await user.should_see("Model built and validated")
        user.find(marker="fit-labelled").click()
        await user.should_see("Fitted on labelled candidates")


async def test_em_runs_in_background_and_reports_status() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/model")
        user.find(marker="run-em").click()
        await user.should_see("CONVERGED")
        await user.should_see("penalized objective")


async def test_inspector_separates_similarity_weight_and_probability() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/inspector")
        await user.should_see("Posterior probability")
        await user.should_see("Match weight (bits)")
        await user.should_see("Side by side (not interchangeable)")


async def test_evaluation_reports_held_out_split_and_undefined_metrics() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/evaluation")
        user.find(marker="run-eval").click()
        await user.should_see("held-out pairs:")
        await user.should_see("Threshold simulator (live)")
        await user.should_see("end-to-end recall")


async def test_pipeline_runs_every_stage_on_synthetic_data() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/pipeline")
        user.find(marker="run-pipeline").click()
        await user.should_see("Stages")
        await user.should_see("Decisions and review")
        await user.should_see("fs1-")


async def test_similarity_page_has_tfidf_corpus_section() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/similarity")
        await user.should_see("TF-IDF cosine (fitted corpus)")
        user.find(marker="tfidf-run").click()
        await user.should_see("tfidf1-")


async def test_resolution_offers_probability_source_and_refuses_without_run() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/resolution")
        await user.should_see("Score source")
        await user.should_see("Clusters (size ≥ 2)")


async def test_models_and_results_are_session_scoped() -> None:
    async with user_simulation(root=root) as first:
        await first.open("/model")
        first.find(marker="build").click()
        await first.should_see("Model built and validated")
        await first.open("/pipeline")
        first.find(marker="run-pipeline").click()
        await first.should_see("Decisions and review")
    async with user_simulation(root=root) as second:
        await second.open("/inspector")
        await second.should_see("No model selected in this session")
        await second.open("/resolution")
        await second.should_see(
            "Score source"
        )  # defaults to the weighted workflow in a new session
        await second.should_not_see("Model built and validated")


async def test_weighted_resolution_flow_is_unchanged_by_the_probability_source() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/resolution")
        await user.should_see("Clusters (size ≥ 2)")
        user.find(marker="run").click()
        await user.should_see("Clusters (size ≥ 2)")


async def test_inspector_handles_selected_model_after_comparison_change() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/model")
        user.find(marker="build").click()
        await user.should_see("Model built and validated")
        user.find(marker="nav-comparison").click()
        await user.should_see("Field comparisons (ordered levels)")
        user.find("Add level").click()
        await user.should_see("Valid ·")
        user.find(marker="nav-inspector").click()
        await user.should_see("Posterior probability")
        await user.should_see("differs from the current Comparison Builder")
        user.find(marker="clear-model").click()
        await user.should_see("No model selected in this session")
        await user.should_see("Posterior probability")


async def test_inspector_scores_imported_model_with_its_own_comparator() -> None:
    from idem.comparison import Comparator, ComparisonSpec, Exact, Level
    from idem.probabilistic import FellegiSunterModel
    from idem.web import adapters_probabilistic as P

    spec = ComparisonSpec(
        "name", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
    )
    comp = Comparator([spec])
    custom_model = FellegiSunterModel(
        comp,
        m={"name": {"exact": 0.9, "other": 0.1}},
        u={"name": {"exact": 0.05, "other": 0.95}},
        prior=0.05,
        prior_scope="all_pairs",
    )
    payload = P.model_import_text(custom_model)

    async with user_simulation(root=root) as user:
        await user.open("/model")
        textarea = user.find(marker="model-json").elements.pop()
        textarea.value = payload
        user.find(marker="load-model").click()
        await user.should_see("Imported and verified")
        await user.should_see("uses its own comparison fields")
        user.find(marker="nav-inspector").click()
        await user.should_see("Posterior probability")
        await user.should_see(custom_model.fingerprint)
        await user.should_see(comp.fingerprint)
        user.find(marker="tf-switch").click()
        await user.should_see("Frequency adjustment not applied")


async def test_inspector_switches_dataset_and_resets_pair() -> None:
    from nicegui import ui

    async with user_simulation(root=root) as user:
        await user.open("/inspector")
        await user.should_see("Posterior probability")
        select = user.find(marker="inspector-dataset").elements.pop()
        assert isinstance(select, ui.select)
        select.set_value("hard")
        await user.should_see("L000 ↔ R000")

