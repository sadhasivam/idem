"""Comparison Builder: ordered comparison levels per field, inline validation and evidence."""

from __future__ import annotations

import copy
from typing import Any

from nicegui import ui

from idem.errors import ConfigurationError
from idem.web import adapters_probabilistic as P
from idem.web.components.widgets import code_panel, notice, page_header, panel, section, table
from idem.web.pages.probabilistic_common import dataset_cache, default_pair_index, pair_options
from idem.web.session import Session


def _state(session: Session) -> dict[str, Any]:
    return session.form(
        "comparison",
        {"config": copy.deepcopy(P.DEFAULT_CONFIG), "dataset": "linkage", "pair": ""},
    )


def page(session: Session) -> None:
    state = _state(session)

    def reset() -> None:
        session.reset_form("comparison")
        ui.navigate.reload()

    page_header(
        session,
        "comparison",
        on_reset=reset,
        help_text=(
            "A comparison assigns each field pair to the first level whose predicate holds; the last "
            "level is the fallback. Missing values get their own level and are never counted as "
            "disagreement. Levels are categorical evidence, not probabilities. Thresholds are examples."
        ),
    )
    with panel(), ui.row().classes("w-full items-center gap-3"):
        ui.select(P.DATASETS, label="Synthetic dataset").bind_value(state, "dataset").props(
            "outlined dense"
        ).classes("w-96").mark("dataset").on_value_change(lambda _: _reselect())
        validity = ui.label("").classes("text-sm").mark("config-status")
    config_box = ui.column().classes("w-full gap-3")
    evidence = ui.column().classes("w-full gap-3")

    def _reselect() -> None:
        state["pair"] = ""
        render_evidence()

    def built() -> Any:
        try:
            return P.build_comparator(state["config"])
        except ConfigurationError as exc:
            return str(exc)

    def refresh() -> None:
        render_config()
        render_evidence()

    def reset_config() -> None:
        state["config"] = copy.deepcopy(P.DEFAULT_CONFIG)
        refresh()

    def render_config() -> None:
        config_box.clear()
        with config_box:
            section("Field comparisons (ordered levels)")
            for field_name, item in state["config"].items():
                with panel():
                    with ui.row().classes("w-full items-center gap-3"):
                        ui.label(field_name).classes("idem-mono font-medium min-w-[120px]")
                        ui.select(P.ALGORITHMS, label="Algorithm").bind_value(
                            item, "algorithm"
                        ).props("dense outlined").classes("w-64").on_value_change(
                            lambda _: refresh()
                        )
                    for index, lv in enumerate(item["levels"]):
                        with ui.row().classes("w-full items-center gap-2 idem-panel py-1"):
                            ui.label(f"{index + 1}.").classes("idem-muted w-6")
                            ui.input("Level id").bind_value(lv, "id").props(
                                "dense outlined"
                            ).classes("w-40")
                            ui.select(
                                {
                                    "exact": "Exact (preprocessed values equal)",
                                    "at_least": "Similarity ≥ threshold",
                                },
                                label="Predicate",
                            ).bind_value(lv, "kind").props("dense outlined").classes(
                                "w-64"
                            ).on_value_change(lambda _: refresh())
                            ui.number("Threshold", min=0.01, max=1, step=0.01).bind_value(
                                lv, "threshold"
                            ).props("dense outlined").classes("w-32").bind_visibility_from(
                                lv, "kind", value="at_least"
                            )
                            ui.space()
                            ui.button(
                                icon="close",
                                on_click=lambda i=index, it=item: (it["levels"].pop(i), refresh()),
                            ).props("flat dense round aria-label='Remove level'")
                    ui.label(
                        "Fixed: missing → level 'missing' (never a disagreement) · "
                        f"fallback → level '{P.FALLBACK}' (always last)"
                    ).classes("idem-muted text-xs idem-mono")
                    ui.button(
                        "Add level",
                        icon="add",
                        on_click=lambda it=item: (
                            it["levels"].append(
                                {
                                    "id": f"level_{len(it['levels']) + 1}",
                                    "kind": "at_least",
                                    "threshold": 0.75,
                                }
                            ),
                            refresh(),
                        ),
                    ).props("flat no-caps dense")
            ui.button("Reset configuration", icon="restart_alt", on_click=reset_config).props(
                "flat no-caps"
            )
            comparator = built()
            if isinstance(comparator, str):
                validity.text = f"Invalid: {comparator}"
                validity.classes(replace="text-sm idem-err")
            else:
                validity.text = f"Valid · {comparator.fingerprint}"
                validity.classes(replace="text-sm idem-ok")

    def render_evidence() -> None:
        evidence.clear()
        comparator = built()
        with evidence:
            if isinstance(comparator, str):
                notice(f"Fix the configuration to see evidence: {comparator}", "err")
                return
            bundle = dataset_cache(session, state["dataset"])
            options = pair_options(bundle)
            if not options:
                notice("This dataset has no candidate pairs.", "info")
                return
            if state["pair"] not in options:
                state["pair"] = default_pair_index(bundle)
            ui.select(
                {k: v[0] for k, v in options.items()}, label="Record pair (candidate)"
            ).bind_value(state, "pair").props("outlined dense").classes("w-full").mark(
                "pair-select"
            ).on_value_change(lambda _: render_evidence())
            selected = options[state["pair"]][1]
            section("Comparison vectors (first candidates; ◆ = selected pair)")
            rows = P.vector_rows(comparator, bundle.pairs, bundle.ds.records, selected=selected)
            columns: list[tuple[str, str]] = [("left", "Left"), ("right", "Right")]
            for name in comparator.names:
                columns += [(name, name), (f"{name}_sim", f"{name} similarity")]
            table(rows, [("selected", "◆"), *columns], mark="vector-table", pagination=10)
            with panel():
                section("Why this pair falls in these levels")
                left = bundle.ds.records[selected[0]]
                right = bundle.ds.records[selected[1]]
                for reason in P.explain_levels(comparator, left, right):
                    ui.label(reason).classes("idem-mono text-sm")
                ui.label(
                    "Similarities are evidence only; the level decides. A similarity is not a probability."
                ).classes("idem-muted text-xs")

    with ui.expansion("Python example and safe JSON copy", icon="code").classes("w-full"):
        comparator = built()
        if isinstance(comparator, str):
            notice("Fix the configuration to generate the example.", "err")
        else:
            section("Python")
            code_panel(P.config_python(comparator), language="python")
            section("JSON (declarative: ids, thresholds, predicate kinds; no record values)")
            code_panel(P.config_json(comparator), language="json")

    refresh()
