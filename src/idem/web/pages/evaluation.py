"""Evaluation & Threshold Simulator: entity-disjoint held-out evaluation with live decision sliders."""

from __future__ import annotations

from typing import Any

from nicegui import run, ui

from idem.errors import ConfigurationError
from idem.evaluation import recall_report, sweep
from idem.matching import DecisionPolicy
from idem.matching.decision import Decision
from idem.web import adapters_probabilistic as P
from idem.web.components.widgets import kv_rows, notice, page_header, panel, section, table
from idem.web.pages.comparison import _state as comparison_state
from idem.web.pages.model import _comparator
from idem.web.pages.probabilistic_common import dataset_cache
from idem.web.session import Session

CHART_LAYOUT = {
    "paper_bgcolor": "rgba(0,0,0,0)",
    "plot_bgcolor": "rgba(0,0,0,0)",
    "font": {"color": "#8b93a7"},
    "margin": {"l": 50, "r": 10, "t": 10, "b": 50},
}


def page(session: Session) -> None:
    comp = comparison_state(session)
    state = session.form(
        "evaluation",
        {
            "dataset": comp["dataset"],
            "seed": 11,
            "fit": "labelled",
            "prior": 0.05,
            "smoothing": 1.0,
            "accept": 0.8,
            "review": 0.4,
        },
    )
    comparator = _comparator(session)

    def reset() -> None:
        session.reset_form("evaluation")
        session.cache.pop("evaluation", None)
        ui.navigate.reload()

    page_header(
        session,
        "evaluation",
        on_reset=reset,
        help_text=(
            "The split is entity-disjoint: records linked by a labelled match stay on one side. The model is "
            "fitted on the training half and scored on the held-out half only. Undefined metrics are shown "
            "as undefined, not zero."
        ),
    )
    notice(
        "Synthetic labels only. Results describe these datasets and this split, not production accuracy. "
        "Pairs outside the held-out split are excluded, and blocking misses count against end-to-end recall.",
        "info",
    )
    if isinstance(comparator, str):
        notice(f"Comparison configuration is invalid: {comparator}", "err")
        return
    with panel(), ui.row().classes("w-full items-center gap-3"):
        ui.select(P.DATASETS, label="Synthetic labelled dataset").bind_value(
            state, "dataset"
        ).props("outlined dense").classes("w-96").mark("eval-dataset")
        ui.select(
            {"labelled": "Labelled estimation (train half)", "em": "EM (train half, unsupervised)"},
            label="Fit",
        ).bind_value(state, "fit").props("outlined dense").classes("w-80")
        ui.number("Split seed", min=0, max=99_999, step=1).bind_value(state, "seed").props(
            "dense outlined"
        ).classes("w-36")
        ui.number("Prior p (train)", min=0.0001, max=0.9999, step=0.001).bind_value(
            state, "prior"
        ).props("dense outlined").classes("w-40")
    run_btn = (
        ui.button("Split, fit and evaluate held-out pairs", on_click=lambda: run_eval())
        .props("unelevated no-caps")
        .classes("w-full")
        .mark("run-eval")
    )
    status = ui.label("").classes("idem-muted text-sm")
    result_box = ui.column().classes("w-full gap-3")

    async def run_eval() -> None:
        result_box.clear()
        try:
            bundle = dataset_cache(session, state["dataset"])
        except ConfigurationError as exc:
            notice(str(exc), "err")
            return
        run_btn.disable()
        status.text = "splitting, fitting and scoring in the background…"
        try:
            ev = await run.io_bound(
                P.evaluate_split,
                bundle.ds,
                comparator,
                bundle.cs,
                seed=int(state["seed"]),
                fit_method=state["fit"],
                prior=float(state["prior"]),
                smoothing=float(state["smoothing"]),
                accept=float(state["accept"]),
                review=float(state["review"]),
            )
        except (ConfigurationError, ValueError) as exc:
            status.text = P.safe_error(exc)
            return
        finally:
            run_btn.enable()
        session.cache["evaluation"] = ev
        session.record("Evaluation", f"{ev['test_pairs']} held-out pairs", "SUCCESS")
        status.text = f"held-out pairs: {ev['test_pairs']} · model {ev['model'].fingerprint}"
        render(ev)

    def render(ev: dict[str, Any]) -> None:
        result_box.clear()
        with result_box:
            with panel():
                section("Split and labels")
                kv_rows(
                    {
                        "train records": ev["train_records"],
                        "held-out records": ev["test_records"],
                        "labelled true pairs in held-out split": ev["truth_test"],
                        "candidate pairs in held-out split": ev["test_pairs"],
                        "candidate pairs crossing the split (dropped)": ev["dropped"],
                        "class balance (held-out candidates)": f"{ev['truth_test']} match / "
                        f"{max(0, ev['test_pairs'] - ev['truth_test'])} non-match (synthetic, closed world)",
                        "model fingerprint": ev["model"].fingerprint,
                        "prior scope": ev["model"].prior_scope,
                    }
                )
                for w in ev["fit_warnings"][:4]:
                    notice(w, "warn")
            with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
                with panel().classes("flex-1"):
                    section("Threshold simulator (live)")
                    ui.slider(min=0, max=1, step=0.01).bind_value(state, "accept").props(
                        "label-always"
                    ).mark("accept-slider").on_value_change(lambda _: live.refresh())
                    ui.label("ACCEPT ≥ accept threshold").classes("idem-muted text-xs")
                    ui.slider(min=0, max=1, step=0.01).bind_value(state, "review").props(
                        "label-always"
                    ).mark("review-slider").on_value_change(lambda _: live.refresh())
                    ui.label("REVIEW ≥ review threshold (review ≤ accept)").classes(
                        "idem-muted text-xs"
                    )
                with panel().classes("flex-1"):
                    section("Calibration (held-out)")
                    kv_rows(
                        {
                            "Brier score": "undefined"
                            if ev["brier"][0] is None
                            else f"{ev['brier'][0]:.4f}",
                            "scored pairs": ev["brier"][1],
                            "expected calibration error": "undefined"
                            if ev["reliability"].expected_calibration_error is None
                            else f"{ev['reliability'].expected_calibration_error:.4f}",
                            "ROC AUC": P.fmt(ev["auc"]),
                            "average precision (PR)": P.fmt(ev["ap"]),
                        }
                    )

            @ui.refreshable
            def live() -> None:
                live_section(ev)

            live()
            with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
                with panel().classes("flex-1"):
                    section("Precision–recall (held-out)")
                    ui.plotly(
                        {
                            "data": [
                                {
                                    "type": "scatter",
                                    "mode": "lines+markers",
                                    "name": "PR",
                                    "x": [r for r, _ in ev["pr"]],
                                    "y": [p if p is not None else None for _, p in ev["pr"]],
                                }
                            ],
                            "layout": {
                                **CHART_LAYOUT,
                                "height": 280,
                                "xaxis": {"title": "recall", "range": [0, 1]},
                                "yaxis": {"title": "precision", "range": [0, 1.05]},
                            },
                            "config": {"displayModeBar": False},
                        }
                    ).classes("w-full").mark("pr-plot")
                with panel().classes("flex-1"):
                    section("ROC (held-out)")
                    ui.plotly(
                        {
                            "data": [
                                {
                                    "type": "scatter",
                                    "mode": "lines+markers",
                                    "name": "ROC",
                                    "x": [x for x, _ in ev["roc"]],
                                    "y": [y for _, y in ev["roc"]],
                                },
                                {
                                    "type": "scatter",
                                    "mode": "lines",
                                    "name": "chance",
                                    "x": [0, 1],
                                    "y": [0, 1],
                                    "line": {"dash": "dot", "color": "#8b93a7"},
                                },
                            ],
                            "layout": {
                                **CHART_LAYOUT,
                                "height": 280,
                                "xaxis": {"title": "FPR", "range": [0, 1]},
                                "yaxis": {"title": "TPR", "range": [0, 1.05]},
                            },
                            "config": {"displayModeBar": False},
                        }
                    ).classes("w-full").mark("roc-plot")
            with panel():
                section("Reliability diagram (probabilities in bins; empty bins are blank)")
                bins = [b for b in ev["reliability"].bins]
                ui.plotly(
                    {
                        "data": [
                            {
                                "type": "bar",
                                "name": "observed match rate",
                                "x": [round((b.lower + b.upper) / 2, 3) for b in bins],
                                "y": [b.observed_rate for b in bins],
                                "width": 0.08,
                                "marker": {"color": "#4f74e3"},
                            },
                            {
                                "type": "scatter",
                                "mode": "lines+markers",
                                "name": "mean predicted",
                                "x": [round((b.lower + b.upper) / 2, 3) for b in bins],
                                "y": [b.mean_predicted for b in bins],
                                "line": {"color": "#f59e0b"},
                            },
                            {
                                "type": "scatter",
                                "mode": "lines",
                                "name": "perfect calibration",
                                "x": [0, 1],
                                "y": [0, 1],
                                "line": {"dash": "dot", "color": "#8b93a7"},
                            },
                        ],
                        "layout": {
                            **CHART_LAYOUT,
                            "height": 280,
                            "xaxis": {"title": "predicted probability", "range": [0, 1]},
                            "yaxis": {"title": "observed rate", "range": [0, 1.05]},
                        },
                        "config": {"displayModeBar": False},
                    }
                ).classes("w-full").mark("reliability-plot")

    def live_section(ev: dict[str, Any]) -> None:
        accept = float(state["accept"])
        review = float(state["review"])
        if review > accept:
            notice("The review threshold must not exceed the accept threshold.", "err")
            return
        policy = DecisionPolicy(
            accept=accept,
            review=review,
            score_type="fs_posterior_probability",
            reviewed_fingerprint=ev["model"].fingerprint,
        )
        counts = {"ACCEPT": 0, "REVIEW": 0, "REJECT": 0, "INSUFFICIENT_EVIDENCE": 0}
        accepted: list[Any] = []
        for s in ev["scored"]:
            d = policy.decide_pair(s)
            counts[d.value] += 1
            if d is Decision.ACCEPT:
                accepted.append((s.left, s.right))
        point = sweep(ev["entries"], [accept])[0]
        tp, fp, fn, tn = point.tp, point.fp, point.fn, point.tn
        report = ev["recall"]
        with panel():
            section(f"Decisions at accept ≥ {accept:.2f} and review ≥ {review:.2f}")
            with ui.row().classes("w-full gap-6 items-center"):
                for label, value in (
                    ("ACCEPT", counts["ACCEPT"]),
                    ("REVIEW", counts["REVIEW"]),
                    ("REJECT", counts["REJECT"]),
                    ("abstained (insufficient)", counts["INSUFFICIENT_EVIDENCE"]),
                ):
                    with ui.column().classes("gap-0"):
                        ui.label(label).classes("idem-panel-label")
                        ui.label(str(value)).classes("text-2xl font-semibold idem-mono")
            table(
                [
                    {"id": "p", "": "Predicted ACCEPT", "match": tp, "non-match": fp},
                    {"id": "n", "": "Not accepted", "match": fn, "non-match": tn},
                ],
                [("", ""), ("match", "Synthetic match"), ("non-match", "Synthetic non-match")],
                mark="confusion",
                pagination=None,
            )
            rows = [
                ("Precision", f"TP / (TP + FP) = {tp} / {tp + fp}", point.precision),
                ("Recall (labelled held-out)", f"TP / (TP + FN) = {tp} / {tp + fn}", point.recall),
                ("Specificity", f"TN / (TN + FP) = {tn} / {tn + fp}", point.specificity),
                (
                    "False-positive rate",
                    f"FP / (FP + TN) = {fp} / {fp + tn}",
                    point.false_positive_rate,
                ),
                ("F1", "2PR / (P + R)", point.f1),
            ]
            table(
                [
                    {"id": str(i), "metric": m, "denominator": d, "value": P.fmt(v)}
                    for i, (m, d, v) in enumerate(rows)
                ],
                [("metric", "Metric"), ("denominator", "Denominator"), ("value", "Value")],
                mark="metrics",
                pagination=None,
            )
        with panel():
            section("Recall: three different numbers")
            kv_rows(
                {
                    "candidate (blocking) recall": P.fmt(report.candidate_recall),
                    "conditional scoring recall (candidates)": P.fmt(
                        report.conditional_scoring_recall
                    ),
                    "end-to-end recall (includes blocking misses)": P.fmt(
                        recall_report(ev["truth_pairs"], ev["proposed"], accepted).end_to_end_recall
                    ),
                    "labelled pairs blocking never proposed": report.positives
                    - report.in_candidates,
                }
            )
            ui.label(
                "Pairs the policy did not accept count against end-to-end recall. A REVIEW band is not "
                "an accept, so it is excluded here."
            ).classes("idem-muted text-xs")
        with panel():
            section("Score-band counts against synthetic labels")
            table(
                [
                    {"id": "a", "band": "ACCEPT", "count": counts["ACCEPT"]},
                    {"id": "r", "band": "REVIEW", "count": counts["REVIEW"]},
                    {"id": "x", "band": "REJECT", "count": counts["REJECT"]},
                    {"id": "i", "band": "abstained", "count": counts["INSUFFICIENT_EVIDENCE"]},
                ],
                [("band", "Band"), ("count", "Pairs")],
                pagination=None,
            )

    existing = session.cache.get("evaluation")
    if existing is not None:
        status.text = (
            f"held-out pairs: {existing['test_pairs']} · model {existing['model'].fingerprint}"
        )
        render(existing)
