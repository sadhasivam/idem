from __future__ import annotations

from typing import Any

from nicegui import ui

from idem import algorithms
from idem.web import adapters_linkage as L
from idem.web.adapters import rows_to_csv
from idem.web.components.widgets import badge, kv_rows, notice, page_header, panel, section, table
from idem.web.pages.linkage_common import (
    CHART_LAYOUT,
    dataset_preview,
    linkage_state,
    mapping_editor,
    metric_tiles,
    rule_editor,
)
from idem.web.session import Session

MISSING = {
    "renormalize": "Renormalize (skip missing fields)",
    "penalize": "Penalize (missing = 0)",
    "abstain": "Abstain (any missing → insufficient evidence)",
}


def comparisons_editor(state: dict[str, Any]) -> None:
    sims = {
        s.id: s.name for s in algorithms.list(category="similarity") if s.is_pairwise_similarity
    }
    box = ui.column().classes("w-full gap-1")

    def render() -> None:
        box.clear()
        with box:
            ui.label("Field comparisons (weighted similarity)").classes("idem-section")
            for i, comp in enumerate(state["comparisons"]):
                with ui.row().classes("w-full items-center gap-2 idem-panel py-2"):
                    ui.select(list(L.FIELDS), label="Field").bind_value(comp, "field").props(
                        "dense outlined"
                    ).classes("w-40")
                    ui.select(sims, label="Algorithm").bind_value(comp, "algorithm").props(
                        "dense outlined"
                    ).classes("w-72")
                    ui.number("Weight", min=0.01, max=100, step=0.05).bind_value(
                        comp, "weight"
                    ).props("dense outlined").classes("w-28")
                    ui.space()
                    ui.button(
                        icon="close", on_click=lambda i=i: (state["comparisons"].pop(i), render())
                    ).props("flat dense round aria-label='Remove comparison'")
            ui.button(
                "Add comparison",
                icon="add",
                on_click=lambda: (
                    state["comparisons"].append(
                        {"field": "city", "algorithm": "similarity.exact", "weight": 0.1}
                    ),
                    render(),
                ),
            ).props("flat no-caps")

    render()


def page(session: Session) -> None:
    state = linkage_state(session)
    known = session.form(
        "matching_pair",
        {"mode": "dataset", **{f"l_{f}": "" for f in L.FIELDS}, **{f"r_{f}": "" for f in L.FIELDS}},
    )
    known.update(
        {
            k: v
            for k, v in {
                "l_name": known["l_name"] or "Acme Widgets Corporation",
                "r_name": known["r_name"] or "ACME WIDGETS CORP",
                "l_postal_code": known["l_postal_code"] or "19103",
                "r_postal_code": known["r_postal_code"] or "19103",
            }.items()
        }
    )

    def reset() -> None:
        session.reset_form("linkage")
        session.reset_form("matching_pair")
        ui.navigate.reload()

    page_header(
        session,
        "matching",
        on_reset=reset,
        help_text="Scores are weighted similarities from idem.matching (model weighted-similarity/1). They are not "
        "match weights or calibrated probabilities. Thresholds are your policy; the defaults are "
        "illustrative, not trained.",
    )
    ui.toggle({"dataset": "Cross-dataset linkage", "pair": "Known pair (no blocking)"}).bind_value(
        known, "mode"
    ).props("no-caps").mark("match-mode")
    comparisons_editor(state)
    with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
        ui.select(MISSING, label="Missing-value policy").bind_value(state, "missing_policy").props(
            "dense outlined"
        ).classes("w-80")
        ui.number("Min weight fraction", min=0, max=1, step=0.05).bind_value(
            state, "min_weight_fraction"
        ).props("dense outlined").classes("w-44")
        ui.number("Accept ≥", min=0, max=1, step=0.01).bind_value(state, "accept").props(
            "dense outlined"
        ).classes("w-32")
        ui.number("Review ≥", min=0, max=1, step=0.01).bind_value(state, "review").props(
            "dense outlined"
        ).classes("w-32")
        ui.select(
            {"weighted": "Weighted similarity (idem)"}, value="weighted", label="Scoring engine"
        ).props("dense outlined").classes("w-64").tooltip(
            "Optional Splink/RapidFuzz engines are not installed or supported in this build."
        )
    pair_box = ui.column().classes("w-full")
    with pair_box, panel(), ui.grid(columns="140px 1fr 1fr").classes("w-full gap-2 items-center"):
        ui.label("Field").classes("idem-panel-label")
        ui.label("Record A").classes("idem-panel-label")
        ui.label("Record B").classes("idem-panel-label")
        for f in L.FIELDS:
            ui.label(f).classes("idem-mono")
            ui.input().bind_value(known, f"l_{f}").props("dense outlined").classes("idem-mono")
            ui.input().bind_value(known, f"r_{f}").props("dense outlined").classes("idem-mono")
    pair_box.bind_visibility_from(known, "mode", value="pair")
    data_box = ui.column().classes("w-full")
    with data_box:
        dataset_preview()
        mapping_editor(state)
        rule_editor(state)
    data_box.bind_visibility_from(known, "mode", value="dataset")
    ui.button("Run matching", on_click=lambda: run()).props("unelevated no-caps").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def config_ok() -> bool:
        total = sum(float(c.get("weight") or 0) for c in state["comparisons"])
        if not state["comparisons"] or total <= 0:
            ui.notify("Add at least one comparison with a positive weight.", type="negative")
            return False
        return True

    def run() -> None:
        out.clear()
        if not config_ok():
            return
        with out:
            try:
                if known["mode"] == "pair":
                    run_pair()
                else:
                    run_dataset()
            except Exception as exc:
                notice(L.safe_error(exc), "err")
                session.record("Matching", "configuration rejected", "FAILED")

    def run_pair() -> None:
        score = L.compare_known_pair(
            {f: known[f"l_{f}"] for f in L.FIELDS},
            {f: known[f"r_{f}"] for f in L.FIELDS},
            state["comparisons"],
            state["missing_policy"],
            float(state["min_weight_fraction"]),
        )
        from idem.matching import DecisionPolicy

        decision = DecisionPolicy(float(state["accept"]), float(state["review"])).decide(
            score.score
        )
        session.record("Matching", "known pair", decision.value)
        with panel(), ui.row().classes("items-center gap-6"):
            ui.label("—" if score.score is None else f"{score.score:.4f}").classes(
                "text-3xl idem-mono"
            ).mark("pair-score")
            badge(decision.value, "Decision")
            ui.label(
                f"{score.score_type} · {score.model_version} · denominator {score.effective_denominator:g}"
            ).classes("idem-muted text-xs idem-mono")
        table(
            L.contribution_rows(score),
            [
                ("field", "Field"),
                ("algorithm", "Algorithm"),
                ("weight", "Weight"),
                ("similarity", "Similarity"),
                ("contribution", "w × s"),
                ("missing", "Missing"),
            ],
            mark="contrib-table",
            pagination=None,
        )

    def run_dataset() -> None:
        review = float(state["review"]) if state["review"] is not None else None
        m = L.run_matching(
            state["comparisons"],
            missing_policy=state["missing_policy"],
            min_weight_fraction=float(state["min_weight_fraction"]),
            rule_specs=state["rules"],
            accept=float(state["accept"]),
            review=review,
            mapping_left=state["map_left"],
            mapping_right=state["map_right"],
        )
        session.forms["_match"] = {
            "scores": m["scores"],
            "nodes": m["nodes"],
            "records": m["records"],
            "accept": float(state["accept"]),
            "review": review,
        }
        session.record("Matching", f"{m['candidates']} candidates scored", "SUCCESS")
        c = m["confusion"]
        metric_tiles(
            [
                ("Candidates scored", str(m["candidates"]), "from blocking rules"),
                (
                    "ACCEPT / REVIEW / REJECT",
                    f"{m['decisions'].get('ACCEPT', 0)} / {m['decisions'].get('REVIEW', 0)} / "
                    f"{m['decisions'].get('REJECT', 0)}",
                    f"insufficient: {m['decisions'].get('INSUFFICIENT_EVIDENCE', 0)}",
                ),
                (
                    "Precision @ accept",
                    "—" if c.precision is None else f"{c.precision:.3f}",
                    "labelled synthetic pairs",
                ),
                (
                    "Recall @ accept",
                    "—" if c.recall is None else f"{c.recall:.3f}",
                    f"F1 {'—' if c.f1 is None else f'{c.f1:.3f}'} · blocking recall {m['blocking_recall']:.2%}",
                ),
            ]
        )
        notice(
            "Illustrative configuration: weights and thresholds are not trained or calibrated. Metrics are computed on "
            "the bundled synthetic labels only.",
            "info",
        )
        with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
            with panel().classes("flex-1"):
                section("Score distribution")
                scores = [r["score"] for r in m["rows"] if r["score"] is not None]
                truth = [
                    r["score"] for r in m["rows"] if r["score"] is not None and r["true_match"]
                ]
                ui.plotly(
                    {
                        "data": [
                            {
                                "type": "histogram",
                                "x": scores,
                                "name": "all candidates",
                                "xbins": {"size": 0.05},
                                "marker": {"color": "#8b93a7"},
                                "opacity": 0.6,
                            },
                            {
                                "type": "histogram",
                                "x": truth,
                                "name": "labelled matches",
                                "xbins": {"size": 0.05},
                                "marker": {"color": "#4f74e3"},
                                "opacity": 0.8,
                            },
                        ],
                        "layout": {
                            **CHART_LAYOUT,
                            "height": 300,
                            "barmode": "overlay",
                            "legend": {"orientation": "h"},
                            "xaxis": {"title": "weighted similarity", "range": [0, 1]},
                            "shapes": [
                                {
                                    "type": "line",
                                    "x0": state["accept"],
                                    "x1": state["accept"],
                                    "y0": 0,
                                    "y1": 1,
                                    "yref": "paper",
                                    "line": {"color": "#22c55e", "dash": "dot"},
                                },
                                {
                                    "type": "line",
                                    "x0": review or 0,
                                    "x1": review or 0,
                                    "y0": 0,
                                    "y1": 1,
                                    "yref": "paper",
                                    "line": {"color": "#f59e0b", "dash": "dot"},
                                },
                            ],
                        },
                        "config": {"displayModeBar": False},
                    }
                ).classes("w-full")
            with panel().classes("flex-1"):
                section("Threshold impact (labelled data)")
                curve = m["curve"]
                ui.plotly(
                    {
                        "data": [
                            {
                                "type": "scatter",
                                "mode": "lines+markers",
                                "name": "precision",
                                "x": [p.threshold for p in curve],
                                "y": [p.precision for p in curve],
                            },
                            {
                                "type": "scatter",
                                "mode": "lines+markers",
                                "name": "recall",
                                "x": [p.threshold for p in curve],
                                "y": [p.recall for p in curve],
                            },
                            {
                                "type": "scatter",
                                "mode": "lines+markers",
                                "name": "F1",
                                "x": [p.threshold for p in curve],
                                "y": [p.f1 for p in curve],
                            },
                        ],
                        "layout": {
                            **CHART_LAYOUT,
                            "height": 300,
                            "legend": {"orientation": "h"},
                            "xaxis": {"title": "accept threshold"},
                            "yaxis": {"range": [0, 1.05]},
                        },
                        "config": {"displayModeBar": False},
                    }
                ).classes("w-full")
        with panel():
            section("Confusion matrix @ accept threshold")
            table(
                [
                    {
                        "id": "p",
                        "": "Predicted match (ACCEPT)",
                        "labelled match": c.true_positive,
                        "labelled non-match": c.false_positive,
                    },
                    {
                        "id": "n",
                        "": "Not accepted",
                        "labelled match": c.false_negative,
                        "labelled non-match": c.true_negative
                        if c.true_negative is not None
                        else "—",
                    },
                ],
                [
                    ("", ""),
                    ("labelled match", "Labelled match"),
                    ("labelled non-match", "Labelled non-match"),
                ],
                pagination=None,
            )
            ui.label(
                "Labelled matches missed by blocking never reach scoring and are not counted as false negatives here; "
                "see blocking recall."
            ).classes("idem-muted text-xs")
        rv = m["review"]
        with panel():
            section("Configuration review (labelled data)")
            ui.label(
                f"Reviewed configuration fingerprint {rv.fingerprint} - bind a DecisionPolicy with "
                "reviewed_fingerprint= so scores from any other weights or missing policy are refused. "
                f"{rv.labelled_pairs} labelled pairs, {rv.labelled_in_candidates} reached scoring, "
                f"{rv.missed_by_blocking} missed by blocking."
            ).classes("idem-muted text-xs").mark("review-fingerprint")
            table(
                m["review_policy_rows"],
                [
                    ("policy", "Missing policy"),
                    ("insufficient", "Insufficient evidence"),
                    ("threshold", "Best-F1 threshold"),
                    ("precision", "Precision"),
                    ("recall", "Recall"),
                    ("f1", "F1"),
                ],
                mark="review-policy-table",
                pagination=None,
            )
            table(
                m["review_field_rows"],
                [
                    ("field", "Field"),
                    ("weight", "Weight"),
                    ("missing_matches", "Missing in matches"),
                    ("sim_matches", "Mean sim (matches)"),
                    ("sim_non_matches", "Mean sim (non-matches)"),
                    ("separation", "Separation"),
                    ("f1_without", "Best F1 without field"),
                ],
                mark="review-field-table",
                pagination=None,
            )
            for w in rv.warnings:
                notice(w, "warn" if not w.startswith("in-sample") else "info")
        section("Results (select a row for evidence)")
        detail = ui.column().classes("w-full")
        scores_by_rank = m["scores"]

        def show(e: Any) -> None:
            detail.clear()
            if not e.selection:
                return
            s = scores_by_rank[int(e.selection[0]["id"])]
            with detail, panel():
                ui.label(f"{s.left} ↔ {s.right}").classes("idem-section idem-mono")
                kv_rows(
                    {
                        "score": None if s.score is None else round(s.score, 4),
                        "status": s.status,
                        "score type": s.score_type,
                        "model version": s.model_version,
                        "effective denominator": s.effective_denominator,
                        "candidate rules": ", ".join(s.rules),
                    }
                )
                table(
                    L.contribution_rows(s),
                    [
                        ("field", "Field"),
                        ("algorithm", "Algorithm"),
                        ("weight", "Weight"),
                        ("similarity", "Similarity"),
                        ("contribution", "w × s"),
                        ("missing", "Missing"),
                    ],
                    pagination=None,
                )
                lrec, rrec = m["records"][s.left], m["records"][s.right]
                table(
                    [
                        {
                            "id": f,
                            "field": f,
                            "left": lrec.get(f) or "∅",
                            "right": rrec.get(f) or "∅",
                        }
                        for f in L.FIELDS
                    ],
                    [("field", "Field"), ("left", "Left value"), ("right", "Right value")],
                    pagination=None,
                )

        table(
            m["rows"],
            [
                ("rank", "#"),
                ("left", "Left"),
                ("left_name", "Left name"),
                ("right", "Right"),
                ("right_name", "Right name"),
                ("score", "Score"),
                ("decision", "Decision"),
                ("true_match", "Labelled"),
                ("rules", "Rules"),
            ],
            mark="match-table",
            on_select=show,
            pagination=15,
        )
        csv_text = rows_to_csv(
            ["rank", "left", "right", "score", "score_type", "decision", "true_match", "rules"],
            m["rows"],
        )
        with ui.row().classes("gap-2"):
            ui.button(
                "Download results CSV",
                icon="download",
                on_click=lambda: ui.download.content(csv_text, "idem-matches.csv", "text/csv"),
            ).props("flat no-caps")
            ui.button(
                "Open in Resolution", icon="hub", on_click=lambda: ui.navigate.to("/resolution")
            ).props("flat no-caps")
