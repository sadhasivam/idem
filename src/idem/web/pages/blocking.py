from __future__ import annotations

from nicegui import ui

from idem.web import adapters_linkage as L
from idem.web.adapters import rows_to_csv
from idem.web.components.widgets import notice, page_header, panel, section, table
from idem.web.pages.linkage_common import (
    CHART_LAYOUT,
    dataset_preview,
    linkage_state,
    mapping_editor,
    metric_tiles,
    rule_editor,
)
from idem.web.session import Session


def page(session: Session) -> None:
    state = linkage_state(session)
    opts = session.form("blocking", {"max_block": 200, "oversized": "skip"})

    def reset() -> None:
        session.reset_form("linkage")
        session.reset_form("blocking")
        ui.navigate.reload()

    page_header(
        session,
        "blocking",
        on_reset=reset,
        help_text="Rules come from idem.blocking. Missing values never form blocks. Oversized blocks are either an "
        "error or skipped and reported - never dropped silently. Recall uses the labelled synthetic pairs.",
    )
    dataset_preview()
    mapping_editor(state)
    rule_editor(state)
    with ui.row().classes("gap-3 items-center"):
        ui.number("Max block size (records)", min=2, max=5000).bind_value(opts, "max_block").props(
            "dense outlined"
        ).classes("w-56")
        ui.select(
            {"skip": "Skip and report oversized blocks", "error": "Fail on oversized blocks"},
            label="Oversized policy",
        ).bind_value(opts, "oversized").props("dense outlined").classes("w-72")
    ui.button("Generate candidates", on_click=lambda: run()).props("unelevated no-caps").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        with out:
            try:
                r = L.run_blocking(
                    state["rules"],
                    state["map_left"],
                    state["map_right"],
                    max_block_size=int(opts["max_block"] or 200),
                    oversized=opts["oversized"],
                )
            except Exception as exc:
                notice(L.safe_error(exc), "err")
                session.record("Blocking", "configuration rejected", "FAILED")
                return
            s = r["stats"]
            session.record("Blocking", f"{s.unique_candidates} candidates", "SUCCESS")
            metric_tiles(
                [
                    (
                        "Possible pairs",
                        f"{s.total_possible_pairs:,}",
                        f"{s.left_records} × {s.right_records} ({s.mode})",
                    ),
                    (
                        "Unique candidates",
                        f"{s.unique_candidates:,}",
                        "after union and de-duplication",
                    ),
                    ("Reduction ratio", f"{s.reduction_ratio:.2%}", "1 − candidates / possible"),
                    (
                        "Blocking recall",
                        "—" if r["recall"] is None else f"{r['recall']:.2%}",
                        f"of {r['true_pairs']} labelled true pairs",
                    ),
                    (
                        "Missed matches",
                        f"{r['evaluation'].missed}",
                        "labelled pairs never proposed: unrecoverable downstream",
                    ),
                    (
                        "Pair quality",
                        "—"
                        if r["evaluation"].pair_quality is None
                        else f"{r['evaluation'].pair_quality:.2%}",
                        "true pairs found / candidates",
                    ),
                ]
            )
            for sk in s.skipped_blocks:
                notice(
                    f"Oversized block skipped under {sk.rule_id}: {sk.records} records, {sk.potential_pairs} potential "
                    "pairs not generated (reported, not silent)."
                )
            gaps = [f"{f} ({lm}/{rm})" for f, (lm, rm) in r["missing"].items() if lm or rm]
            if gaps:
                notice(
                    "Missing values (left/right) - these records cannot be blocked on these fields: "
                    + ", ".join(gaps),
                    "info",
                )
            with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
                with panel().classes("flex-1"):
                    section("Per-rule contribution")
                    ids = [x["rule"] for x in r["rule_rows"]]
                    ui.plotly(
                        {
                            "data": [
                                {
                                    "type": "bar",
                                    "name": "unique pairs",
                                    "x": ids,
                                    "y": [x["unique"] for x in r["rule_rows"]],
                                    "marker": {"color": "#4f74e3"},
                                },
                                {
                                    "type": "bar",
                                    "name": "found only by this rule",
                                    "x": ids,
                                    "y": [x["exclusive"] for x in r["rule_rows"]],
                                    "marker": {"color": "#14b8a6"},
                                },
                            ],
                            "layout": {
                                **CHART_LAYOUT,
                                "height": 300,
                                "barmode": "group",
                                "legend": {"orientation": "h"},
                            },
                            "config": {"displayModeBar": False},
                        }
                    ).classes("w-full")
                with panel().classes("flex-1"):
                    section("Block size distribution (records per block)")
                    ui.plotly(
                        {
                            "data": [
                                {
                                    "type": "bar",
                                    "name": rule,
                                    "x": [b for b, _ in hist],
                                    "y": [c for _, c in hist],
                                }
                                for rule, hist in r["histograms"].items()
                            ],
                            "layout": {
                                **CHART_LAYOUT,
                                "height": 300,
                                "barmode": "group",
                                "legend": {"orientation": "h"},
                            },
                            "config": {"displayModeBar": False},
                        }
                    ).classes("w-full")
            table(
                r["rule_rows"],
                [
                    ("rule", "Rule"),
                    ("blocks", "Blocks"),
                    ("pairs", "Pairs generated"),
                    ("unique", "Unique pairs"),
                    ("exclusive", "Exclusive"),
                    ("true_found", "Recall (this rule)"),
                    ("true_only", "True pairs only this rule"),
                    ("no_key", "Records w/o key"),
                    ("largest", "Largest block"),
                ],
                mark="rule-table",
                pagination=None,
            )
            section(f"Missed labelled matches ({len(r['missed_rows'])})")
            if r["missed_rows"]:
                table(
                    r["missed_rows"],
                    [
                        ("left", "Left"),
                        ("left_name", "Left name"),
                        ("right", "Right"),
                        ("right_name", "Right name"),
                        ("why", "Why each rule missed it"),
                    ],
                    mark="missed-table",
                )
            else:
                notice("Every labelled true pair was proposed by at least one rule.", "info")
            section("Candidates")
            if r["truncated"]:
                notice(
                    f"Showing the first {L.MAX_CANDIDATE_ROWS} of {s.unique_candidates} candidates (display limit only).",
                    "info",
                )
            table(
                r["rows"],
                [
                    ("left", "Left"),
                    ("left_name", "Left name"),
                    ("right", "Right"),
                    ("right_name", "Right name"),
                    ("rules", "Rules (provenance)"),
                    ("true_match", "Labelled match"),
                ],
                mark="cand-table",
            )
            csv_text = rows_to_csv(
                ["left", "left_name", "right", "right_name", "rules", "true_match"], r["rows"]
            )
            ui.button(
                "Download candidates CSV",
                icon="download",
                on_click=lambda: ui.download.content(csv_text, "idem-candidates.csv", "text/csv"),
            ).props("flat no-caps")
