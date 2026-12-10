from __future__ import annotations

from collections import Counter

from nicegui import ui

import idem
from idem.web import adapters
from idem.web.components.widgets import badge, page_header, panel, section, table
from idem.web.navigation import NAV
from idem.web.session import Session


def page(session: Session) -> None:
    page_header(
        session,
        "overview",
        help_text="Counts below come from SDK introspection and the documented roadmap.",
    )
    caps = adapters.capabilities()
    implemented = [c for c in caps if c.status == "implemented"]
    planned = [c for c in caps if c.status == "planned"]

    with ui.row().classes("w-full gap-3 idem-stack-sm"):
        for title, value, note in (
            ("SDK version", idem.__version__, "installed idem-er"),
            ("Implemented capabilities", str(len(implemented)), "callable SDK functions"),
            ("Planned algorithms", str(len(planned)), "no code yet - roadmap 0.2 to 0.6"),
            (
                "Address providers",
                ", ".join(r["country"] for r in adapters.providers()),
                "registered by default",
            ),
        ):
            with panel().classes("flex-1 min-w-[180px]"):
                ui.label(title).classes("idem-panel-label")
                ui.label(value).classes("text-2xl font-semibold idem-mono").mark(f"stat-{title}")
                ui.label(note).classes("idem-muted text-sm")

    with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
        with panel().classes("flex-1"):
            section("Capabilities by family")
            fams = sorted({c.family for c in caps})
            impl = Counter(c.family for c in implemented)
            plan = Counter(c.family for c in planned)
            fig = {
                "data": [
                    {
                        "type": "bar",
                        "orientation": "h",
                        "y": fams,
                        "x": [impl[f] for f in fams],
                        "name": "Implemented",
                        "marker": {"color": "#4f74e3"},
                    },
                    {
                        "type": "bar",
                        "orientation": "h",
                        "y": fams,
                        "x": [plan[f] for f in fams],
                        "name": "Planned",
                        "marker": {"color": "#8b93a7"},
                    },
                ],
                "layout": {
                    "barmode": "stack",
                    "height": 360,
                    "margin": {"l": 170, "r": 10, "t": 10, "b": 30},
                    "paper_bgcolor": "rgba(0,0,0,0)",
                    "plot_bgcolor": "rgba(0,0,0,0)",
                    "font": {"color": "#8b93a7"},
                    "legend": {"orientation": "h", "y": -0.12},
                    "xaxis": {"gridcolor": "rgba(139,147,167,0.25)", "dtick": 1},
                },
                "config": {"displayModeBar": False},
            }
            ui.plotly(fig).classes("w-full")
            with ui.expansion("Table view").classes("w-full"):
                table(
                    [
                        {"id": f, "family": f, "implemented": impl[f], "planned": plan[f]}
                        for f in fams
                    ],
                    [("family", "Family"), ("implemented", "Implemented"), ("planned", "Planned")],
                    pagination=None,
                )
        with panel().classes("flex-1"):
            section("Screen readiness")
            for item in NAV:
                with ui.row().classes("w-full justify-between items-center"):
                    ui.link(item.label, item.path).classes("text-[var(--idem-text)]")
                    with ui.row().classes("items-center gap-2"):
                        ui.label(f"SDK {item.sdk_release}").classes("idem-muted text-xs idem-mono")
                        badge(item.status)

    with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
        with panel().classes("flex-1"):
            section("Synthetic examples")
            ui.label("Load a synthetic example into a workbench.").classes("idem-muted text-sm")

            def go(page_key: str, path: str, example: str) -> None:
                session.forms.setdefault("_pending", {})[page_key] = example
                ui.navigate.to(path)

            with ui.row().classes("gap-2 mt-2"):
                ui.button(
                    "Address: directionals",
                    on_click=lambda: go("address", "/address", "directionals"),
                ).props("outline no-caps")
                ui.button(
                    "Address: unsupported country",
                    on_click=lambda: go("address", "/address", "unsupported_country"),
                ).props("outline no-caps")
                ui.button(
                    "Canonical: missing vs null",
                    on_click=lambda: go("canonicalization", "/canonicalization", "missing_vs_null"),
                ).props("outline no-caps")
                ui.button("Matching examples (planned 0.3)").props("outline no-caps disable")
        with panel().classes("flex-1"):
            section("Recent runs in this session")
            rows = [
                {"id": str(i), "at": r.at, "page": r.page, "summary": r.summary, "status": r.status}
                for i, r in enumerate(session.history)
            ]
            if rows:
                table(
                    rows,
                    [
                        ("at", "Time"),
                        ("page", "Screen"),
                        ("summary", "Summary"),
                        ("status", "Status"),
                    ],
                    pagination=8,
                )
            else:
                ui.label("No runs yet. Runs are kept in memory for this tab only.").classes(
                    "idem-muted"
                )
