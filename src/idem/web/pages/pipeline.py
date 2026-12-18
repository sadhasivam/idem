"""End-to-end demo: preparation → blocking → comparison → EM → scoring → decisions → resolution."""

from __future__ import annotations

from nicegui import run, ui

from idem.errors import ConfigurationError
from idem.web import adapters_probabilistic as P
from idem.web.components.widgets import kv_rows, notice, page_header, panel, section, table
from idem.web.pages.comparison import _state as comparison_state
from idem.web.pages.model import _comparator
from idem.web.pages.probabilistic_common import probabilistic_store
from idem.web.session import Session


def page(session: Session) -> None:
    comp = comparison_state(session)
    state = session.form(
        "pipeline",
        {
            "dataset": comp["dataset"],
            "accept": 0.9,
            "review": 0.5,
            "include_review": False,
            "method": "one_to_one",
        },
    )
    comparator = _comparator(session)

    def reset() -> None:
        session.reset_form("pipeline")
        ui.navigate.reload()

    page_header(
        session,
        "pipeline",
        on_reset=reset,
        help_text=(
            "One synthetic run through every stage with the SDK. The fitted model is the same object the "
            "Model page would produce; decisions are bound to its fingerprint. Resolution uses ACCEPT "
            "pairs only unless you include REVIEW."
        ),
    )
    if isinstance(comparator, str):
        notice(f"Comparison configuration is invalid: {comparator}", "err")
        return
    with panel(), ui.row().classes("w-full items-center gap-3"):
        ui.select(P.DATASETS, label="Synthetic dataset").bind_value(state, "dataset").props(
            "outlined dense"
        ).classes("w-96").mark("pipe-dataset")
        ui.number("Accept ≥", min=0, max=1, step=0.01).bind_value(state, "accept").props(
            "dense outlined"
        ).classes("w-32").mark("pipe-accept")
        ui.number("Review ≥", min=0, max=1, step=0.01).bind_value(state, "review").props(
            "dense outlined"
        ).classes("w-32").mark("pipe-review")
        ui.select(
            {
                "one_to_one": "One-to-one assignment",
                "single_linkage": "Single linkage",
                "connected_components": "Connected components",
            },
            label="Resolution",
        ).bind_value(state, "method").props("dense outlined").classes("w-64")
        ui.switch("Include REVIEW in resolution").bind_value(state, "include_review")
    run_btn = (
        ui.button("Run the end-to-end demo", on_click=lambda: run_demo())
        .props("unelevated no-caps")
        .classes("w-full")
        .mark("run-pipeline")
    )
    status = ui.label("").classes("idem-muted text-sm").mark("pipe-status")
    out = ui.column().classes("w-full gap-3")

    async def run_demo() -> None:
        out.clear()
        if float(state["review"]) > float(state["accept"]):
            notice("The review threshold must not exceed the accept threshold.", "err")
            return
        try:
            bundle = P.dataset(state["dataset"])
        except ConfigurationError as exc:
            notice(str(exc), "err")
            return
        run_btn.disable()
        status.text = "running in the background…"
        try:
            result = await run.io_bound(
                P.run_pipeline,
                bundle,
                comparator,
                accept=float(state["accept"]),
                review=float(state["review"]),
                include_review=bool(state["include_review"]),
                method=str(state["method"]),
            )
        except (ConfigurationError, ValueError) as exc:
            status.text = P.safe_error(exc)
            return
        finally:
            run_btn.enable()
        store = probabilistic_store(session)
        store["pipeline"] = result
        store["pipeline_dataset"] = bundle
        session.record(
            "Pipeline",
            f"{result.candidates} candidates → {len(result.selection.edges)} edges",
            "SUCCESS",
        )
        status.text = "done · the Resolution page can use this result (score source: probabilistic)"
        render(result)

    def render(result: P.PipelineResult) -> None:
        out.clear()
        with out:
            section("Stages")
            table(
                [{"id": s, "stage": s, "detail": d} for s, d in result.stages],
                [("stage", "Stage"), ("detail", "What happened")],
                mark="pipe-stages",
                pagination=None,
            )
            counts = result.selection.counts
            with panel():
                section("Decisions and review")
                kv_rows(
                    {
                        "ACCEPT": counts["ACCEPT"],
                        "REVIEW (not merged unless included)": counts["REVIEW"],
                        "REJECT": counts["REJECT"],
                        "insufficient evidence": counts["INSUFFICIENT_EVIDENCE"],
                        "score type": result.selection.score_type,
                        "model fingerprint": result.model.fingerprint,
                        "prior (scope)": f"{result.model.prior:.4f} ({result.model.prior_scope})",
                    }
                )
                if result.review_rows:
                    table(
                        result.review_rows[:200],
                        [("left", "Left"), ("right", "Right"), ("posterior", "Posterior")],
                        mark="review-queue",
                        pagination=10,
                    )
                else:
                    ui.label("No pairs in the review band at these thresholds.").classes(
                        "idem-muted text-sm"
                    )
            with panel():
                section("Resolution")
                multi = [c for c in result.resolution.clusters if c.size > 1]
                kv_rows(
                    {
                        "accepted links": len(result.resolution.accepted),
                        "multi-record clusters": len(multi),
                        "largest cluster": max((c.size for c in multi), default=0),
                        "conflicts": len(result.resolution.conflicts),
                        "end-to-end recall vs synthetic labels": P.fmt(
                            result.recall.end_to_end_recall
                        ),
                    }
                )
                table(
                    [
                        {
                            "id": str(c.id),
                            "cluster": c.id,
                            "size": c.size,
                            "members": ", ".join(m.record_id for m in c.members),
                        }
                        for c in multi[:50]
                    ],
                    [("cluster", "Cluster"), ("size", "Size"), ("members", "Members")],
                    mark="pipe-clusters",
                    pagination=10,
                )
            notice(
                "Synthetic data only. The probabilities depend on the declared prior scope (candidate population) "
                "and on the EM fit, which uses no ground truth. Labels are used only for the recall figures above.",
                "info",
            )

    existing = probabilistic_store(session).get("pipeline")
    if existing is not None:
        render(existing)
