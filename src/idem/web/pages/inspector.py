"""Match Inspector: one candidate pair, its levels, bits and posterior, beside weighted similarity."""

from __future__ import annotations

from typing import Any

from nicegui import ui

from idem.errors import ConfigurationError
from idem.probabilistic import FellegiSunterModel
from idem.web import adapters_probabilistic as P
from idem.web.components.widgets import kv_rows, notice, page_header, panel, section, table
from idem.web.pages.comparison import _state as comparison_state
from idem.web.pages.model import _comparator
from idem.web.pages.probabilistic_common import (
    dataset_cache,
    default_pair_index,
    pair_options,
    probabilistic_store,
)
from idem.web.session import Session

CHART_LAYOUT = {
    "paper_bgcolor": "rgba(0,0,0,0)",
    "plot_bgcolor": "rgba(0,0,0,0)",
    "font": {"color": "#8b93a7"},
    "margin": {"l": 60, "r": 10, "t": 10, "b": 60},
}


def page(session: Session) -> None:
    comp = comparison_state(session)
    state = session.form("inspector", {"pair": "", "dataset": comp["dataset"], "frequency": False})
    comparator = _comparator(session)

    def reset() -> None:
        session.reset_form("inspector")
        ui.navigate.reload()

    page_header(
        session,
        "inspector",
        on_reset=reset,
        help_text=(
            "Three different things are shown side by side and labelled separately: similarity (evidence "
            "in [0, 1]), match weight (log2 likelihood ratio, in bits) and posterior probability (only as "
            "good as the prior scope and parameters)."
        ),
    )
    store = probabilistic_store(session)
    if store.get("model") is None and isinstance(comparator, str):
        notice(f"Comparison configuration is invalid: {comparator}", "err")
        return

    banner = ui.column().classes("w-full gap-2")

    def clear_model() -> None:
        store.pop("model", None)
        store.pop("model_source", None)
        render_banner()
        render()

    def render_banner() -> None:
        banner.clear()
        selected: FellegiSunterModel | None = store.get("model")
        with banner:
            if selected is None:
                notice(
                    "No model selected in this session. The Inspector fits a labelled default model on the chosen "
                    "dataset (prior 0.05, candidate scope). Select a fitted model on the Model page to use it instead.",
                    "info",
                )
                return
            with (
                ui.element("div").classes("idem-notice info"),
                ui.row().classes("w-full items-center justify-between gap-2"),
            ):
                ui.label(
                    f"Using the model selected for this session · {selected.fingerprint} · "
                    f"{store.get('model_source', '')}"
                )
                ui.button("Clear selected model", on_click=clear_model).props(
                    "flat dense no-caps"
                ).mark("clear-model")
            if isinstance(comparator, str):
                notice(
                    f"Comparison configuration is invalid ({comparator}); scoring with the selected "
                    f"model's comparator ({selected.comparator.fingerprint}).",
                    "warn",
                )
            elif selected.comparator.fingerprint != comparator.fingerprint:
                notice(
                    f"The selected model uses comparator {selected.comparator.fingerprint}, which differs "
                    f"from the current Comparison Builder ({comparator.fingerprint}). Scoring with the "
                    "model's comparator; build or fit a new model on the Model page or clear the selected "
                    "model to use the current Comparison Builder.",
                    "warn",
                )

    render_banner()

    def _reselect() -> None:
        state["pair"] = ""
        render()

    with panel(), ui.row().classes("w-full items-center gap-3"):
        ui.select(P.DATASETS, label="Synthetic dataset").bind_value(state, "dataset").props(
            "outlined dense"
        ).classes("w-96").mark("inspector-dataset").on_value_change(lambda _: _reselect())
        ui.switch(
            "Term-frequency adjustment on city (reference: left records of this dataset)"
        ).bind_value(state, "frequency").mark("tf-switch").on_value_change(lambda _: render())
    body = ui.column().classes("w-full gap-3")

    def metric(title: str, value: Any, note: str, mark: str) -> None:
        with ui.column().classes("gap-0"):
            ui.label(title).classes("idem-panel-label")
            if value is None:
                text = "—"
            elif mark == "posterior":
                text = f"{value:.4f}"
            else:
                text = f"{value:+.3f}"
            ui.label(text).classes("text-2xl font-semibold idem-mono").mark(f"insp-{mark}")
            ui.label(note).classes("idem-muted text-xs")

    def render() -> None:
        body.clear()
        with body:
            fitted: FellegiSunterModel | None = store.get("model")
            if fitted is None and isinstance(comparator, str):
                notice(f"Comparison configuration is invalid: {comparator}", "err")
                return
            try:
                bundle = dataset_cache(session, state["dataset"])
            except ConfigurationError as exc:
                notice(str(exc), "err")
                return
            options = pair_options(bundle)
            if not options:
                notice("This dataset has no candidate pairs.", "info")
                return
            if state["pair"] not in options:
                state["pair"] = default_pair_index(bundle)
            ui.select({k: v[0] for k, v in options.items()}, label="Candidate pair").bind_value(
                state, "pair"
            ).props("outlined dense").classes("w-full").mark("pair").on_value_change(
                lambda _: render()
            )
            key = options[state["pair"]][1]
            if fitted is None:
                assert not isinstance(comparator, str)
                try:
                    fitted, fit_warnings = P.labelled_fit(
                        bundle.ds,
                        comparator,
                        bundle.cs,
                        prior=0.05,
                        smoothing=1.0,
                        missing="neutral",
                    )
                except ConfigurationError as exc:
                    notice(f"Default fit not possible on this dataset: {exc}", "err")
                    return
                for warning in fit_warnings[:2]:
                    notice(warning, "warn")
            active_comparator = fitted.comparator
            left, right = bundle.ds.records[key[0]], bundle.ds.records[key[1]]
            try:
                vector = active_comparator.compare_pair(left, right, include_similarity=True)
                scored_model = fitted
                if state["frequency"]:
                    try:
                        spec = active_comparator.specs[active_comparator.names.index("city")]
                        scored_model = fitted.with_frequency(
                            {"city": P.frequency_reference(bundle.ds, "city", spec.preprocess)}
                        )
                    except (ConfigurationError, ValueError) as exc:
                        notice(f"Frequency adjustment not applied: {exc}", "warn")
                score = scored_model.score(vector, (left, right))
            except ConfigurationError as exc:
                notice(f"Scoring failed: {exc}", "err")
                return
            weighted = P.weighted_score_map(bundle.ds, bundle.cs).get(key)
            is_true = key in set(bundle.ds.truth)
            with panel():
                section("Probabilistic (Fellegi–Sunter)")
                with ui.row().classes("w-full gap-6 items-center"):
                    metric(
                        "Posterior probability",
                        score.score,
                        "fs_posterior_probability",
                        "posterior",
                    )
                    metric(
                        "Match weight (bits)",
                        score.match_weight,
                        "fs_match_weight · not a probability",
                        "weight",
                    )
                    metric(
                        "Prior log2 odds",
                        score.prior_log2_odds,
                        f"scope {scored_model.prior_scope}",
                        "prior",
                    )
                kv_rows(
                    {
                        "model fingerprint": scored_model.fingerprint,
                        "comparator fingerprint": active_comparator.fingerprint,
                        "status": score.status,
                        "synthetic label": "match" if is_true else "non-match",
                    }
                )
                ui.label(
                    "The posterior is a probability only under the stated prior scope and parameters, and "
                    "only as calibrated as those were validated. The label is synthetic."
                ).classes("idem-muted text-xs")
            with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
                with panel().classes("flex-1"):
                    section("Waterfall (bits)")
                    wf = P.waterfall(score)
                    ui.plotly(
                        {
                            "data": [
                                {
                                    "type": "waterfall",
                                    "orientation": "v",
                                    "x": wf["labels"],
                                    "measure": wf["measures"],
                                    "y": wf["values"],
                                    "connector": {"line": {"color": "#8b93a7"}},
                                    "increasing": {"marker": {"color": "#22c55e"}},
                                    "decreasing": {"marker": {"color": "#ef4444"}},
                                    "totals": {"marker": {"color": "#4f74e3"}},
                                }
                            ],
                            "layout": {
                                **CHART_LAYOUT,
                                "height": 320,
                                "yaxis": {"title": "log2 odds / bits"},
                            },
                            "config": {"displayModeBar": False},
                        }
                    ).classes("w-full").mark("waterfall")
                with panel().classes("flex-1"):
                    section("Per-field evidence")
                    table(
                        P.inspect_rows(score),
                        [
                            ("field", "Field"),
                            ("level", "Level"),
                            ("m", "m"),
                            ("u", "u"),
                            ("baseline", "Baseline bits"),
                            ("tf", "Frequency bits"),
                            ("tf_status", "Frequency"),
                            ("total", "Total bits"),
                        ],
                        mark="contrib-table",
                        pagination=None,
                    )
                    ui.label(
                        "Frequency adjustment is off unless the switch above is on. When on, it appears "
                        "as a separate column, and the scored model has a different fingerprint."
                    ).classes("idem-muted text-xs")
            with panel():
                section("Side by side (not interchangeable)")
                table(
                    [
                        {
                            "id": "w",
                            "system": "Weighted similarity (idem.matching)",
                            "value": "—" if weighted is None else f"{weighted:.4f}",
                            "meaning": "weighted average of field similarities in [0, 1]; not a probability",
                        },
                        {
                            "id": "p",
                            "system": "Fellegi–Sunter posterior",
                            "value": "—" if score.score is None else f"{score.score:.4f}",
                            "meaning": "probability under the stated prior scope and parameters",
                        },
                    ],
                    [("system", "Scoring"), ("value", "Value"), ("meaning", "What it means")],
                    mark="side-by-side",
                    pagination=None,
                )

    render()
