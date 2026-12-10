from __future__ import annotations

from nicegui import ui

from idem.web import adapters
from idem.web.components.widgets import (
    badge,
    code_panel,
    evidence_table,
    notice,
    page_header,
    panel,
)
from idem.web.session import Session


def page(session: Session) -> None:
    examples = adapters.load_examples()["organization"]
    state = session.form(
        "organization", {"name": "Acme Widgets, Inc.", "policy": "preserve", "values": False}
    )

    def load(key: str) -> None:
        state["name"] = examples[key]["name"]
        run()

    def reset() -> None:
        session.reset_form("organization")
        ui.navigate.reload()

    page_header(
        session,
        "organization",
        examples={k: v["label"] for k, v in examples.items()},
        on_example=load,
        on_reset=reset,
        help_text="Normalization is conservative: no words are removed and '&' is not equated with 'AND'. "
        "Legal-suffix abbreviation is an explicit US-English opt-in. Normalized equality is not proof of identity.",
    )
    with panel():
        with ui.row().classes("w-full gap-3 idem-stack-sm"):
            ui.input("Organization name").bind_value(state, "name").props("outlined").classes(
                "flex-1 idem-mono"
            ).mark("org-name")
            ui.select(adapters.ORG_POLICIES, label="Legal suffix policy").bind_value(
                state, "policy"
            ).props("outlined").classes("min-w-[300px]").mark("org-policy")
        ui.label(
            "Country/language: US-English rules only in SDK 0.1. A matching representation is planned (0.2+)."
        ).classes("idem-muted text-xs")
    ui.button("Normalize", on_click=lambda: run()).props("unelevated no-caps").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        with out:
            view = adapters.run_organization(state["name"] or "", state["policy"])
            result = view["result"]
            session.record("Organization", f"policy {state['policy']}", result.status.value)
            with panel(), ui.row().classes("w-full items-center gap-6"):
                badge(result.status.value, "Status")
                ui.label(
                    f"normalizer {result.normalizer_version} · policy {result.policy}"
                ).classes("idem-muted text-xs idem-mono")
            with ui.row().classes("w-full gap-3 idem-stack-sm"):
                with panel().classes("flex-1"):
                    ui.label("Original").classes("idem-panel-label")
                    ui.label(state["name"]).classes("idem-mono text-lg break-all")
                with panel().classes("flex-1"):
                    ui.label("Normalized").classes("idem-panel-label")
                    ui.label(result.value or "— (not usable)").classes(
                        "idem-mono text-lg break-all"
                    ).mark("org-output")
            with panel():
                ui.label("Before → after").classes("idem-panel-label")
                ui.html(adapters.diff_html(view["diff"]))
            if view["suffix_abbreviated"]:
                notice(
                    "A trailing legal form was abbreviated by the opt-in policy. This changes the representation, "
                    "not the identity; two names that become equal are not proven to be the same organization."
                )
            with ui.tabs().classes("w-full") as tabs:
                t_ev, t_json, t_py = ui.tab("Evidence"), ui.tab("JSON"), ui.tab("Python")
            with ui.tab_panels(tabs, value=t_ev).classes("w-full"):
                with ui.tab_panel(t_ev):
                    evidence_table(view["issues"])
                with ui.tab_panel(t_json):
                    code_panel(adapters.to_json(result), "json")
                with ui.tab_panel(t_py):
                    ui.switch(
                        "Include input value in snippet",
                        value=state["values"],
                        on_change=lambda e: (state.update(values=e.value), run()),
                    )
                    code_panel(
                        adapters.organization_snippet(
                            state["name"], state["policy"], state["values"]
                        )
                    )
