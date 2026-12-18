from __future__ import annotations

from typing import Any

from nicegui import ui

from idem.errors import ConfigurationError
from idem.resolution import METHODS
from idem.web import adapters_linkage as L
from idem.web import adapters_probabilistic as P
from idem.web.components.widgets import kv_rows, notice, page_header, panel, section, table
from idem.web.pages.linkage_common import metric_tiles
from idem.web.pages.probabilistic_common import probabilistic_store
from idem.web.session import Session

METHOD_LABELS = {
    "single_linkage": "Single linkage (constrained, respects cannot-link)",
    "connected_components": "Connected components (unconstrained; reports conflicts)",
    "complete_linkage": "Complete linkage (agglomerative)",
    "average_linkage": "Average linkage (agglomerative)",
    "one_to_one": "One-to-one assignment (Hungarian)",
}
assert set(METHOD_LABELS) == set(METHODS)


def page(session: Session) -> None:
    state = session.form(
        "resolution",
        {"method": "single_linkage", "threshold": 0.9, "cannot": "", "must": "", "search": "",
         "source": "weighted", "include_review": False},
    )  # fmt: skip

    def reset() -> None:
        session.reset_form("resolution")
        ui.navigate.reload()

    page_header(
        session,
        "resolution",
        on_reset=reset,
        help_text="Clusters come from idem.resolution under the selected policy. Connectivity alone is not proof of "
        "identity; the policy decides. Representative = smallest record key. The caller owns durable IDs.",
    )
    source = session.forms.get("_match")
    if source:
        notice(
            f"Using the latest Matching results from this session ({len(source['scores'])} scored pairs).",
            "info",
        )
    else:
        notice(
            "No Matching run in this session yet - using the default synthetic matching configuration.",
            "info",
        )
    with panel():
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.select(
                {
                    "weighted": "Weighted similarity (Matching page)",
                    "probabilistic": "Probabilistic: posterior probability (End-to-end demo)",
                },
                label="Score source",
            ).bind_value(state, "source").props("outlined dense").classes("w-96").mark(
                "score-source"
            )
            ui.switch("Include REVIEW pairs").bind_value(
                state, "include_review"
            ).bind_visibility_from(state, "source", value="probabilistic")
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.select(METHOD_LABELS, label="Algorithm / policy").bind_value(state, "method").props(
                "outlined dense"
            ).classes("w-96")
            ui.number("Link threshold", min=0, max=1, step=0.01).bind_value(
                state, "threshold"
            ).props("outlined dense").classes("w-40")
        with ui.row().classes("w-full gap-3 idem-stack-sm"):
            ui.textarea("Cannot-link pairs (one 'ID_A, ID_B' per line)").bind_value(
                state, "cannot"
            ).props("outlined autogrow").classes("flex-1 idem-mono").mark("cannot-link")
            ui.textarea("Must-link pairs (one 'ID_A, ID_B' per line)").bind_value(
                state, "must"
            ).props("outlined autogrow").classes("flex-1 idem-mono")
    ui.button("Resolve", on_click=lambda: run()).props("unelevated no-caps").classes("w-full").mark(
        "run"
    )
    out = ui.column().classes("w-full gap-3")

    def data() -> dict[str, Any]:
        if session.forms.get("_match"):
            return session.forms["_match"]
        m = L.run_matching(
            L.DEFAULT_COMPARISONS,
            missing_policy="renormalize",
            min_weight_fraction=0.5,
            rule_specs=L.DEFAULT_RULES,
            accept=0.9,
            review=0.75,
        )
        return {
            "scores": m["scores"],
            "nodes": m["nodes"],
            "records": m["records"],
            "accept": 0.9,
            "review": 0.75,
        }

    def run() -> None:
        out.clear()
        with out:
            prob = state["source"] == "probabilistic"
            try:
                if prob:
                    store = probabilistic_store(session)
                    result = store.get("pipeline")
                    dataset = store.get("pipeline_dataset")
                    if result is None or dataset is None:
                        raise ConfigurationError(
                            "Run the end-to-end demo first (Pipeline page), or choose weighted similarity."
                        )
                    src, edges, notes = P.resolution_source(
                        result, dataset, include_review=bool(state["include_review"])
                    )
                    for note in notes:
                        notice(note, "info")
                else:
                    src, edges = data(), None
                r = L.run_resolution(
                    src["scores"],
                    src["nodes"],
                    src["records"],
                    method=state["method"],
                    # Probability edges are already filtered by the decision policy.
                    threshold=0.0 if prob else float(state["threshold"]),
                    review=src.get("review"),
                    cannot_link=state["cannot"] or "",
                    must_link=state["must"] or "",
                    edges=edges,
                )
            except Exception as exc:
                notice(L.safe_error(exc), "err")
                session.record("Resolution", "configuration rejected", "FAILED")
                return
            res = r["resolution"]
            multi = [c for c in res.clusters if c.size > 1]
            session.record("Resolution", f"{len(multi)} clusters ({state['method']})", "SUCCESS")
            metric_tiles(
                [
                    (
                        "Clusters (size ≥ 2)",
                        str(len(multi)),
                        f"largest {max((c.size for c in multi), default=0)}",
                    ),
                    ("Unresolved records", str(len(res.singletons)), "singletons"),
                    (
                        "Accepted / rejected links",
                        f"{len(res.accepted)} / {len(res.rejected)}",
                        "edges",
                    ),
                    (
                        "Conflicts / warnings",
                        f"{len(res.conflicts)} / {len(res.warnings)}",
                        "cannot-link, transitive",
                    ),
                ]
            )
            if r["conflict_rows"]:
                notice(
                    f"{len(r['conflict_rows'])} cannot-link pair(s) placed in the same cluster "
                    "(connected components does not enforce cannot-link; it reports it).",
                    "err",
                )
                table(
                    r["conflict_rows"],
                    [
                        ("cluster", "Cluster"),
                        ("constraint", "Constraint"),
                        ("a", "Record A"),
                        ("a_name", "Name A"),
                        ("b", "Record B"),
                        ("b_name", "Name B"),
                    ],
                    mark="conflict-table",
                    pagination=None,
                )
            for w in res.warnings[:10]:
                notice(f"Transitive merge: {w}" if "transitively" in w else w)
            g = r["graph"]
            with panel():
                with ui.row().classes("w-full items-center gap-3"):
                    section("Graph")
                    ui.space()
                    ui.input("Find record id").bind_value(state, "search").props(
                        "dense outlined clearable"
                    ).classes("w-56")
                    ui.button("Find", on_click=lambda: find()).props("flat dense no-caps")
                ui.label(
                    "● crm  ■ shipments · colour = cluster (grey = unresolved) · solid = accepted · amber dashed = "
                    "review band · grey dashed = rejected · red border = conflict"
                ).classes("idem-muted text-xs")
                if g["truncated"]:
                    notice(
                        f"Rendering {L.MAX_GRAPH_NODES} of {g['total_nodes']} linked records (display limit). "
                        "The table below lists every cluster.",
                        "info",
                    )
                drawer = ui.column().classes("w-full")
                chart = ui.echart(
                    L.echart_options(g), on_point_click=lambda e: show(e.data)
                ).classes("w-full h-[520px]")

                def find() -> None:
                    target = (state["search"] or "").strip()
                    node = next((n for n in g["nodes"] if n["name"] == target), None)
                    if node is None:
                        ui.notify("Record not in the rendered graph", type="warning")
                        return
                    chart.run_chart_method(
                        "dispatchAction", {"type": "highlight", "seriesIndex": 0, "name": target}
                    )
                    show(node)

                def show(item: Any) -> None:
                    drawer.clear()
                    if not isinstance(item, dict) or "cluster" not in item:
                        return
                    cluster = next(c for c in res.clusters if c.id == item["cluster"])
                    with drawer, panel():
                        ui.label(f"Record {item['name']} · cluster {cluster.id}").classes(
                            "idem-section idem-mono"
                        )
                        kv_rows(
                            {
                                "members": ", ".join(m.record_id for m in cluster.members),
                                "representative (min key)": cluster.representative.record_id,
                                "accepted internal links": cluster.accepted_edges,
                                "weakest internal link": cluster.min_edge_score,
                                "transitive": cluster.transitive,
                                "conflict": cluster.conflict,
                            }
                        )
                        edges = [
                            e
                            for e in res.accepted
                            if e.a.record_id == item["name"] or e.b.record_id == item["name"]
                        ]
                        rej = [
                            x
                            for x in res.rejected
                            if item["name"] in (x.edge.a.record_id, x.edge.b.record_id)
                        ]
                        table(
                            [
                                {
                                    "id": f"a{i}",
                                    "other": (
                                        e.b if e.a.record_id == item["name"] else e.a
                                    ).record_id,
                                    "score": round(e.score, 3),
                                    "status": "accepted",
                                    "reason": "",
                                }
                                for i, e in enumerate(edges)
                            ]
                            + [
                                {
                                    "id": f"r{i}",
                                    "other": (
                                        x.edge.b if x.edge.a.record_id == item["name"] else x.edge.a
                                    ).record_id,
                                    "score": round(x.edge.score, 3),
                                    "status": "rejected",
                                    "reason": x.reason,
                                }
                                for i, x in enumerate(rej)
                            ],
                            [
                                ("other", "Linked record"),
                                ("score", "Score"),
                                ("status", "Status"),
                                ("reason", "Reason"),
                            ],
                            pagination=8,
                        )

            section("Clusters (table view)")
            table(
                r["clusters"],
                [
                    ("cluster", "Cluster"),
                    ("size", "Size"),
                    ("representative", "Representative"),
                    ("members", "Members"),
                    ("names", "Names"),
                    ("min_edge", "Weakest link"),
                    ("flags", "Flags"),
                ],
                mark="cluster-table",
                pagination=15,
            )
            with ui.expansion(f"Rejected links ({len(res.rejected)})").classes("w-full"):
                table(
                    [
                        {
                            "id": str(i),
                            "a": x.edge.a.record_id,
                            "b": x.edge.b.record_id,
                            "score": round(x.edge.score, 3),
                            "reason": x.reason,
                        }
                        for i, x in enumerate(res.rejected)
                    ],
                    [("a", "A"), ("b", "B"), ("score", "Score"), ("reason", "Reason")],
                    pagination=10,
                )

    run()
