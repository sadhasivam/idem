"""Model Builder: manual parameters, labelled estimation and EM training (bounded, cancellable)."""

from __future__ import annotations

import copy
import threading
from typing import Any

from nicegui import run, ui

from idem.comparison import Comparator
from idem.errors import ConfigurationError
from idem.probabilistic import EMResult, EMStep, FellegiSunterModel
from idem.web import adapters_probabilistic as P
from idem.web.components.widgets import (
    badge,
    kv_rows,
    notice,
    page_header,
    panel,
    section,
    table,
)
from idem.web.pages.comparison import _state as comparison_state
from idem.web.pages.probabilistic_common import dataset_cache, probabilistic_store
from idem.web.session import Session

CHART_LAYOUT = {
    "paper_bgcolor": "rgba(0,0,0,0)",
    "plot_bgcolor": "rgba(0,0,0,0)",
    "font": {"color": "#8b93a7"},
    "margin": {"l": 50, "r": 10, "t": 10, "b": 50},
}


def _state(session: Session) -> dict[str, Any]:
    return session.form(
        "model",
        {
            "m": {},
            "u": {},
            "prior": 0.05,
            "scope": "candidate_population",
            "missing": "neutral",
            "json_text": "",
            "smoothing": 1.0,
            "labelled_prior": 0.05,
            "em_smoothing": 1.0,
            "em_iter": 100,
            "tolerance": 1e-6,
            "starts": 2,
            "seed": 0,
            "initial_prior": 0.1,
            "estimate_prior": True,
            "use_manual_init": False,
            "fixed": [],
        },
    )


def _comparator(session: Session) -> Comparator | str:
    try:
        return P.build_comparator(comparison_state(session)["config"])
    except ConfigurationError as exc:
        return str(exc)


def _ensure_tables(state: dict[str, Any], comparator: Comparator) -> None:
    expected = {spec.name: set(spec.level_ids) for spec in comparator.specs}
    have = {name: set(levels) for name, levels in state["m"].items()}
    if have != expected:
        m, u = P.default_tables(comparator)
        state["m"], state["u"] = copy.deepcopy(m), copy.deepcopy(u)


def _manual_model(state: dict[str, Any], comparator: Comparator) -> FellegiSunterModel:
    return P.manual_model(
        comparator,
        state["m"],
        state["u"],
        prior=float(state["prior"]),
        prior_scope=state["scope"],
        missing=state["missing"],
    )


def _initial_from_tables(
    state: dict[str, Any], comparator: Comparator
) -> dict[str, tuple[list[float], list[float]]]:
    initial: dict[str, tuple[list[float], list[float]]] = {}
    for spec in comparator.specs:
        levels = list(spec.level_ids)
        initial[spec.name] = (
            [float(state["m"][spec.name][lv]) for lv in levels],
            [float(state["u"][spec.name][lv]) for lv in levels],
        )
    return initial


def _store_model(session: Session, model: FellegiSunterModel, source: str) -> None:
    store = probabilistic_store(session)
    store["model"] = model
    store["model_source"] = source


def page(session: Session) -> None:
    state = _state(session)
    comparator = _comparator(session)
    if isinstance(comparator, str):
        page_header(session, "model", help_text="Fix the comparison configuration first.")
        notice(f"Comparison configuration is invalid: {comparator}", "err")
        return
    _ensure_tables(state, comparator)

    def reset() -> None:
        session.reset_form("model")
        ui.navigate.reload()

    page_header(
        session,
        "model",
        on_reset=reset,
        help_text=(
            "Parameters are m = P(level | match) and u = P(level | non-match) per field, plus a prior "
            "for a stated scope. Manual values, labelled estimates and EM fits are all shown the same way. "
            "EM uses no ground truth; labelled estimates use the synthetic labels only."
        ),
    )
    notice(
        "Learned values describe the population they were fitted on. Blocking changes that population, "
        "and the prior is only as good as the scope you declare.",
        "info",
    )
    with ui.tabs().classes("w-full") as tabs:
        manual_tab = ui.tab("Manual parameters")
        labelled_tab = ui.tab("Labelled estimation")
        em_tab = ui.tab("EM")
    with ui.tab_panels(tabs, value=manual_tab).classes("w-full"):
        with ui.tab_panel(manual_tab):
            _manual_tab(session, state, comparator)
        with ui.tab_panel(labelled_tab):
            _labelled_tab(session, state, comparator)
        with ui.tab_panel(em_tab):
            _em_tab(session, state, comparator)


def _manual_tab(session: Session, state: dict[str, Any], comparator: Comparator) -> None:
    output = ui.column().classes("w-full gap-3")
    with panel():
        section("Parameters (edit; validated on build)")
        for spec in comparator.specs:
            ui.label(f"{spec.name} ({spec.algorithm_id})").classes("idem-mono font-medium")
            with ui.grid(columns="160px 1fr 1fr").classes("w-full gap-2 items-center"):
                ui.label("level").classes("idem-panel-label")
                ui.label("m = P(level | match)").classes("idem-panel-label")
                ui.label("u = P(level | non-match)").classes("idem-panel-label")
                for level in spec.level_ids:
                    ui.label(level).classes("idem-mono")
                    ui.number(min=0.0001, max=0.9999, step=0.001, format="%.4f").bind_value(
                        state["m"][spec.name], level
                    ).props("dense outlined").mark(f"m-{spec.name}-{level}")
                    ui.number(min=0.0001, max=0.9999, step=0.001, format="%.4f").bind_value(
                        state["u"][spec.name], level
                    ).props("dense outlined").mark(f"u-{spec.name}-{level}")
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.number("Prior p", min=0.0001, max=0.9999, step=0.001).bind_value(
                state, "prior"
            ).props("dense outlined").classes("w-40").mark("prior")
            ui.select(P.PRIOR_SCOPES, label="Prior scope").bind_value(state, "scope").props(
                "dense outlined"
            ).classes("w-96")
            ui.select(P.MISSING_MODES, label="Missing values").bind_value(state, "missing").props(
                "dense outlined"
            ).classes("w-80")
        ui.button("Build and validate model", on_click=lambda: build()).props(
            "unelevated no-caps"
        ).classes("w-full").mark("build")

    def build() -> None:
        output.clear()
        with output:
            try:
                model = _manual_model(state, comparator)
            except ConfigurationError as exc:
                notice(f"Not built: {exc}", "err")
                return
            _store_model(session, model, "manual")
            session.record("Model", "manual parameters built", "SUCCESS")
            notice(
                f"Model built and validated · {model.fingerprint} · scope {model.prior_scope}",
                "info",
            )
            for warning in model.warnings:
                notice(warning, "warn")
            table(
                P.parameter_rows(model),
                [
                    ("field", "Field"),
                    ("level", "Level"),
                    ("m", "m"),
                    ("u", "u"),
                    ("bits", "log2(m/u)"),
                ],
                mark="param-table",
                pagination=None,
            )

    with panel():
        section("Export or import (declarative JSON; no record values)")
        ui.textarea("Model JSON (paste to import)").bind_value(state, "json_text").props(
            "outlined autogrow"
        ).classes("w-full idem-mono").mark("model-json")
        with ui.row().classes("gap-2"):
            ui.button("Load pasted model", icon="upload", on_click=lambda: load()).props(
                "flat no-caps"
            ).mark("load-model")
            ui.button("Download model JSON", icon="download", on_click=lambda: export()).props(
                "flat no-caps"
            ).mark("export-model")

    def export() -> None:
        model = probabilistic_store(session).get("model")
        if model is None:
            ui.notify("Build or fit a model first", type="warning")
            return
        ui.download.content(P.model_import_text(model), "idem-model.json", "application/json")

    def load() -> None:
        output.clear()
        with output:
            try:
                model = P.model_import(state["json_text"] or "")
            except ConfigurationError as exc:
                notice(f"Import refused: {exc}", "err")
                return
            _store_model(session, model, "imported")
            notice(f"Imported and verified · {model.fingerprint}", "info")
            if [s.name for s in model.comparator.specs] != list(comparator.names):
                notice(
                    "The imported model uses its own comparison fields; the Comparison Builder is unchanged.",
                    "info",
                )
            elif model.comparator.fingerprint != comparator.fingerprint:
                notice(
                    f"The imported model uses its own comparator ({model.comparator.fingerprint}); "
                    "the Comparison Builder is unchanged.",
                    "info",
                )
            table(
                P.parameter_rows(model),
                [
                    ("field", "Field"),
                    ("level", "Level"),
                    ("m", "m"),
                    ("u", "u"),
                    ("bits", "log2(m/u)"),
                ],
                mark="param-table",
                pagination=None,
            )


def _labelled_tab(session: Session, state: dict[str, Any], comparator: Comparator) -> None:
    comp = comparison_state(session)
    output = ui.column().classes("w-full gap-3")
    with panel():
        section("Labelled estimation (synthetic labels; closed world within candidates)")
        ui.label(
            f"Dataset: {P.DATASETS[comp['dataset']]} (change it on the Comparison page)"
        ).classes("idem-muted text-sm")
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.number("Pseudocount α", min=0.01, max=50, step=0.1).bind_value(
                state, "smoothing"
            ).props("dense outlined").classes("w-44").mark("lab-smoothing")
            ui.number(
                "Prior p (scope: candidate population)", min=0.0001, max=0.9999, step=0.001
            ).bind_value(state, "labelled_prior").props("dense outlined").classes("w-72")
            ui.select(P.MISSING_MODES, label="Missing values").bind_value(state, "missing").props(
                "dense outlined"
            ).classes("w-80")
        ui.button("Estimate m and u from labels", on_click=lambda: fit()).props(
            "unelevated no-caps"
        ).classes("w-full").mark("fit-labelled")

    def fit() -> None:
        output.clear()
        with output:
            bundle = dataset_cache(session, comp["dataset"])
            try:
                before = _manual_model(state, comparator)
            except ConfigurationError:
                before = None
            try:
                model, warnings = P.labelled_fit(
                    bundle.ds,
                    comparator,
                    bundle.cs,
                    prior=float(state["labelled_prior"]),
                    smoothing=float(state["smoothing"]),
                    missing=state["missing"],
                )
            except ConfigurationError as exc:
                notice(f"Not fitted: {exc}", "err")
                return
            _store_model(session, model, "labelled")
            session.record("Model", "labelled estimation", "SUCCESS")
            notice(f"Fitted on labelled candidates · {model.fingerprint}", "info")
            for w in warnings:
                notice(w, "warn")
            table(
                P.parameter_rows(model, before),
                [
                    ("field", "Field"),
                    ("level", "Level"),
                    ("m", "m"),
                    ("u", "u"),
                    ("m_before", "m before"),
                    ("u_before", "u before"),
                    ("bits", "log2(m/u)"),
                ],
                mark="labelled-table",
                pagination=None,
            )


def _em_tab(session: Session, state: dict[str, Any], comparator: Comparator) -> None:
    comp = comparison_state(session)
    bundle_key = comp["dataset"]
    shared: dict[str, Any] = {"steps": [], "message": ""}
    progress = ui.linear_progress(value=0, show_value=False).classes("w-full")
    status = ui.label("").classes("idem-muted text-sm").mark("em-status")
    results = ui.column().classes("w-full gap-3")

    def tick() -> None:
        total = max(1, int(state["em_iter"]) * max(1, int(state["starts"])))
        progress.value = min(1.0, len(shared["steps"]) / total)
        status.text = shared["message"] or (
            f"iteration {len(shared['steps'])} of up to {total} across starts"
            if shared["steps"]
            else ""
        )

    ui.timer(0.25, tick)
    with panel():
        section("EM settings (bounded: ≤ 300 iterations, ≤ 5 starts)")
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.number("Max iterations", min=1, max=P.MAX_EM_ITERATIONS_UI, step=1).bind_value(
                state, "em_iter"
            ).props("dense outlined").classes("w-40").mark("em-iter")
            ui.number("Tolerance", min=1e-9, max=0.1, step=1e-6, format="%.1e").bind_value(
                state, "tolerance"
            ).props("dense outlined").classes("w-40")
            ui.number("Starts", min=1, max=P.MAX_STARTS_UI, step=1).bind_value(
                state, "starts"
            ).props("dense outlined").classes("w-32").mark("em-starts")
            ui.number("Seed", min=0, max=2**31, step=1).bind_value(state, "seed").props(
                "dense outlined"
            ).classes("w-32")
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.number("Pseudocount α", min=0.01, max=50, step=0.1).bind_value(
                state, "em_smoothing"
            ).props("dense outlined").classes("w-40")
            ui.number("Initial prior", min=0.0001, max=0.9999, step=0.01).bind_value(
                state, "initial_prior"
            ).props("dense outlined").classes("w-40")
            ui.switch("Estimate prior (candidate scope)").bind_value(state, "estimate_prior")
            ui.switch("Start from manual tables").bind_value(state, "use_manual_init")
        ui.select(
            {name: name for name in comparator.names} | {"prior": "prior"},
            label="Fixed (not updated)",
            multiple=True,
        ).bind_value(state, "fixed").props("outlined use-chips dense").classes("w-full")
        ui.select(P.PRIOR_SCOPES, label="Prior scope").bind_value(state, "scope").props(
            "dense outlined"
        ).classes("w-96")
    with ui.row().classes("w-full gap-2"):
        run_btn = (
            ui.button("Run EM", on_click=lambda: start())
            .props("unelevated no-caps")
            .classes("flex-1")
            .mark("run-em")
        )
        cancel_btn = (
            ui.button("Cancel", on_click=lambda: cancel())
            .props("outline no-caps")
            .mark("cancel-em")
        )
        cancel_btn.disable()

    def cancel() -> None:
        if session.cancel_event is not None:
            session.cancel_event.set()

    def _progress(step: EMStep) -> None:
        shared["steps"].append(step)

    async def start() -> None:
        results.clear()
        try:
            initial = None
            if state["use_manual_init"]:
                _ensure_tables(state, comparator)
                initial = _initial_from_tables(state, comparator)
            config = P.em_config(
                smoothing=float(state["em_smoothing"]),
                max_iterations=int(state["em_iter"]),
                tolerance=float(state["tolerance"]),
                starts=int(state["starts"]),
                seed=int(state["seed"]),
                initial_prior=float(state["initial_prior"]),
                estimate_prior=bool(state["estimate_prior"]),
                missing=state["missing"],
                fixed=list(state["fixed"] or []),
            )
            bundle = dataset_cache(session, bundle_key)
        except (ConfigurationError, TypeError, ValueError) as exc:
            ui.notify(str(exc), type="negative")
            return
        session.cancel_event = threading.Event()
        shared["steps"] = []
        shared["message"] = "running in the background; the page stays responsive"
        run_btn.disable()
        cancel_btn.enable()
        event = session.cancel_event

        def stop() -> bool:
            return event.is_set() or session.closed

        try:
            result: EMResult = await run.io_bound(
                P.em_fit,
                bundle.ds,
                comparator,
                bundle.cs,
                config=config,
                prior_scope=state["scope"],
                progress=_progress,
                should_stop=stop,
                initial=initial,
            )
        except (ConfigurationError, ValueError) as exc:
            shared["message"] = P.safe_error(exc)
            return
        finally:
            run_btn.enable()
            cancel_btn.disable()
        shared["message"] = f"finished: {result.status}"
        session.record("Model", f"EM {result.status}", result.status)
        _render_em(session, state, comparator, result, results)


def _render_em(
    session: Session,
    state: dict[str, Any],
    comparator: Comparator,
    result: EMResult,
    box: ui.column,
) -> None:
    with box:
        with panel():
            badge(result.status, "EM status")
            kv_rows(
                {
                    "iterations": result.iterations,
                    "log likelihood (unpenalized, natural log)": None
                    if result.log_likelihood is None
                    else round(result.log_likelihood, 3),
                    "penalized objective": None
                    if result.penalized_objective is None
                    else round(result.penalized_objective, 3),
                    "vectors": result.vectors,
                    "components swapped (label switching)": result.oriented,
                    "model fingerprint": None if result.model is None else result.model.fingerprint,
                }
            )
        if result.history:
            steps = list(result.history)
            ui.plotly(
                {
                    "data": [
                        {
                            "type": "scatter",
                            "mode": "lines+markers",
                            "name": "penalized objective",
                            "x": [s.iteration for s in steps],
                            "y": [s.penalized_objective for s in steps],
                        },
                        {
                            "type": "scatter",
                            "mode": "lines",
                            "name": "log likelihood",
                            "x": [s.iteration for s in steps],
                            "y": [s.log_likelihood for s in steps],
                            "yaxis": "y2",
                        },
                    ],
                    "layout": {
                        **CHART_LAYOUT,
                        "height": 260,
                        "legend": {"orientation": "h"},
                        "xaxis": {"title": "iteration"},
                        "yaxis": {"title": "penalized"},
                        "yaxis2": {"title": "log likelihood", "overlaying": "y", "side": "right"},
                    },
                    "config": {"displayModeBar": False},
                }
            ).classes("w-full").mark("em-chart")
        table(
            [
                {
                    "id": str(s.start),
                    "start": s.start,
                    "init": s.initialization,
                    "iterations": s.iterations,
                    "status": s.status,
                    "objective": "—"
                    if s.penalized_objective is None
                    else f"{s.penalized_objective:.3f}",
                }
                for s in result.starts
            ],
            [
                ("start", "Start"),
                ("init", "Initialization"),
                ("iterations", "Iterations"),
                ("status", "Status"),
                ("objective", "Penalized objective"),
            ],
            mark="em-starts-table",
            pagination=None,
        )
        for w in result.warnings:
            notice(w, "warn" if not w.startswith("EM uses") else "info")
        if result.model is None:
            return
        before = None
        try:
            before = _manual_model(state, comparator)
        except ConfigurationError:
            before = None
        table(
            P.parameter_rows(result.model, before),
            [
                ("field", "Field"),
                ("level", "Level"),
                ("m", "m"),
                ("u", "u"),
                ("m_before", "m before"),
                ("u_before", "u before"),
                ("bits", "log2(m/u)"),
            ],
            mark="em-table",
            pagination=None,
        )
        ui.button(
            "Use this fitted model in Inspector, Evaluation and Pipeline",
            icon="check",
            on_click=lambda: (
                _store_model(session, result.model, "em"),
                ui.notify("Model selected for this session"),
            ),
        ).props("flat no-caps").mark("use-em-model")
