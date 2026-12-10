from __future__ import annotations

from nicegui import ui

from idem import algorithms
from idem.web import adapters
from idem.web.adapters_algorithms import spec_view
from idem.web.components.widgets import kv_rows, page_header, panel, table
from idem.web.navigation import BY_KEY
from idem.web.session import Session


def page(session: Session) -> None:
    page_header(
        session,
        "catalog",
        help_text="Registered algorithms show actual registry metadata. Other implemented "
        "capabilities (blocking, matching, resolution) show SDK introspection. Planned rows carry roadmap status only.",
    )
    caps = adapters.capabilities()
    state = session.form("catalog", {"query": "", "family": "All", "status": "All"})
    families = ["All", *sorted({c.family for c in caps})]
    with ui.row().classes("w-full gap-3 idem-stack-sm"):
        ui.input("Search").bind_value(state, "query").props("outlined dense clearable").classes(
            "flex-1"
        ).mark("catalog-search")
        ui.select(families, label="Family").bind_value(state, "family").props(
            "outlined dense"
        ).classes("min-w-[220px]")
        ui.select(["All", "implemented", "planned"], label="Status").bind_value(
            state, "status"
        ).props("outlined dense")
        ui.button("Apply", icon="filter_list", on_click=lambda: render()).props(
            "flat no-caps"
        ).mark("apply-filters")
    box = ui.column().classes("w-full gap-3")
    detail = ui.column().classes("w-full")

    def rows() -> list[dict[str, str]]:
        q = (state["query"] or "").lower()
        out = []
        for i, c in enumerate(caps):
            if state["family"] != "All" and c.family != state["family"]:
                continue
            if state["status"] != "All" and c.status != state["status"]:
                continue
            if q and q not in f"{c.name} {c.family} {c.api or ''}".lower():
                continue
            out.append(
                {
                    "id": str(i),
                    "name": c.name,
                    "family": c.family,
                    "status": c.status,
                    "release": c.release,
                    "api": c.api or "—",
                    "screen": BY_KEY[c.screen].label if c.screen else "—",
                }
            )
        return out

    def show(e: object) -> None:
        detail.clear()
        selection = getattr(e, "selection", [])
        if not selection:
            return
        cap = caps[int(selection[0]["id"])]
        with detail, panel():
            ui.label(cap.name).classes("idem-section")
            if cap.api and cap.api.startswith("idem.algorithms: "):
                view = spec_view(algorithms.describe(cap.api.split(": ", 1)[1]))
                params = view.pop("parameters")
                kv_rows(view)
                if params:
                    table(
                        [{**p, "id": p["name"]} for p in params],
                        [
                            ("name", "Parameter"),
                            ("type", "Type"),
                            ("default", "Default"),
                            ("min", "Min"),
                            ("max", "Max"),
                            ("description", "Description"),
                        ],
                        pagination=None,
                    )
            else:
                kv_rows(
                    {
                        "family": cap.family,
                        "status": cap.status,
                        "release": cap.release,
                        "API": cap.api,
                        "signature": cap.signature or None,
                        "summary": cap.summary or None,
                        "backend": cap.backend or None,
                    }
                )
            if cap.status == "planned":
                ui.label(
                    "Planned: no SDK code or registry metadata exists yet; see docs/backlog.md."
                ).classes("idem-muted text-sm")
            if cap.screen:
                ui.link(f"Open {BY_KEY[cap.screen].label} workbench", BY_KEY[cap.screen].path)

    def render() -> None:
        box.clear()
        detail.clear()
        with box:
            data = rows()
            ui.label(f"{len(data)} entries · select a row for metadata").classes(
                "idem-muted text-sm"
            )
            table(
                data,
                [
                    ("name", "Name"),
                    ("family", "Family"),
                    ("status", "Status"),
                    ("release", "Release"),
                    ("api", "SDK API"),
                    ("screen", "Workbench"),
                ],
                mark="catalog-table",
                on_select=show,
                pagination=20,
            )

    render()
