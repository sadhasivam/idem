from __future__ import annotations

from typing import Any

from nicegui import ui

from idem.address.processor import AddressProcessor
from idem.errors import IdemError
from idem.web import adapters
from idem.web.components.widgets import (
    badge,
    code_panel,
    copy_button,
    evidence_table,
    kv_rows,
    notice,
    page_header,
    panel,
    section,
    table,
)
from idem.web.session import Session

FIELDS = ("address_lines", *(name for name, _ in adapters.ADDRESS_FORM_FIELDS))
DEFAULTS: dict[str, Any] = {"mode": "lines", "values": False, **{k: "" for k in FIELDS}}
DEFAULTS.update(
    address_lines="123 North Main Street, Apartment 4B",
    locality="Philadelphia",
    administrative_area="Pennsylvania",
    postal_code="19103",
    country_code="US",
)
MODES = {"lines": "Address lines", "structured": "Structured fields", "both": "Lines + structured"}


def page(session: Session) -> None:
    examples = adapters.load_examples()["address"]
    state = session.form("address", DEFAULTS)
    processor = AddressProcessor()
    countries = processor.registry.countries

    def load(key: str) -> None:
        ex = examples[key]
        for k in FIELDS:
            state[k] = ex.get(k, "")
        state["mode"] = ex.get("mode", "lines")
        render_form()
        run()

    def reset() -> None:
        session.reset_form("address")
        ui.navigate.reload()

    page_header(
        session,
        "address",
        examples={k: v["label"] for k, v in examples.items()},
        on_example=load,
        on_reset=reset,
        help_text="Structural validation checks shape only. Verification (existence, deliverability, ZIP+4 "
        "lookup) is never performed by IDEM 0.1 and is always reported as NOT_PERFORMED.",
    )
    with ui.row().classes("items-center gap-2"):
        ui.label("Implemented providers:").classes("idem-muted text-sm")
        for code in countries:
            ui.label(code).classes("idem-tag idem-ok")
        ui.label("Any other ISO code returns UNSUPPORTED_COUNTRY (no US rules applied).").classes(
            "idem-muted text-sm"
        )

    form_box = ui.column().classes("w-full")

    def render_form() -> None:
        form_box.clear()
        with form_box, panel():
            ui.toggle(
                MODES,
                value=state["mode"],
                on_change=lambda e: (state.update(mode=e.value), render_form()),
            ).props("no-caps dense").mark("address-mode")
            with ui.grid(columns="repeat(auto-fit, minmax(240px, 1fr))").classes(
                "w-full gap-3 mt-2"
            ):
                if state["mode"] in ("lines", "both"):
                    ui.textarea("Address lines (one per line)").bind_value(
                        state, "address_lines"
                    ).props("outlined autogrow").classes("idem-mono col-span-full").mark(
                        "address_lines"
                    )
                for name, label in adapters.ADDRESS_FORM_FIELDS:
                    if (
                        name in ("premise", "sub_premise", "thoroughfare")
                        and state["mode"] == "lines"
                    ):
                        continue
                    ui.input(label).bind_value(state, name).props("outlined dense").classes(
                        "idem-mono"
                    ).mark(name)
            ui.label("Blank fields are treated as absent.").classes("idem-muted text-xs")

    render_form()
    ui.button("Process address", on_click=lambda: run()).props("unelevated no-caps").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        with out:
            try:
                address = adapters.build_address(state, state["mode"])
            except IdemError as exc:
                notice(str(exc), "err")
                return
            view = adapters.run_address(address, processor)
            result = view["result"]
            session.record("Address", f"{len(view['issues'])} issues", result.status.value)
            with panel(), ui.row().classes("w-full items-center gap-6"):
                badge(result.status.value, "Operation")
                badge(result.validation_status.value, "Structural validation")
                badge(result.verification_status.value, "Postal verification")
                ui.space()
                ui.label(
                    f"provider {result.versions.provider_id or '—'} · rules {result.versions.rules_version or '—'}"
                ).classes("idem-muted text-xs idem-mono")
            if result.validation_status.value == "VALID":
                notice(
                    "Structurally valid. This does not mean the address exists or is deliverable - no reference "
                    "provider is configured, so verification was not performed.",
                    "info",
                )
            std = view["standardized"]
            if std:
                with panel():
                    ui.label("Standardized delivery").classes("idem-panel-label")
                    line = "; ".join(
                        [
                            *std["delivery_lines"],
                            std["locality"] or "",
                            std["administrative_area"] or "",
                            std["postal_code"] or "",
                        ]
                    )
                    with ui.row().classes("w-full items-center"):
                        ui.label(line).classes("text-lg idem-mono").mark("standardized-line")
                        ui.space()
                        copy_button(lambda: line)
            with ui.tabs().classes("w-full") as tabs:
                names = (
                    "Components",
                    "Evidence",
                    "Raw",
                    "Sanitized",
                    "Normalized",
                    "Standardized",
                    "Canonical",
                    "JSON",
                    "Python",
                )
                tab = {n: ui.tab(n) for n in names}
            with ui.tab_panels(tabs, value=tab["Components"]).classes("w-full"):
                with ui.tab_panel(tab["Components"]):
                    if view["components"]:
                        table(
                            view["components"],
                            [("component", "Component"), ("value", "Value"), ("source", "Source")],
                            mark="components",
                            pagination=None,
                        )
                    else:
                        ui.label("No standardized output.").classes("idem-muted")
                with ui.tab_panel(tab["Evidence"]):
                    evidence_table(view["issues"])
                for key, title in (
                    ("raw", "Raw"),
                    ("sanitized", "Sanitized"),
                    ("normalized", "Normalized"),
                    ("standardized", "Standardized"),
                ):
                    with ui.tab_panel(tab[title]):
                        if view[key] is None:
                            ui.label("Not produced for this input (see Evidence).").classes(
                                "idem-muted"
                            )
                        else:
                            code_panel(adapters.to_json(view[key]), "json")
                with ui.tab_panel(tab["Canonical"]):
                    canonical = view["canonical"]
                    if canonical is None:
                        notice(view["canonical_reason"])
                    else:
                        ui.label(
                            f"Canonical payload for an address token (namespace '{adapters.LAB_NAMESPACE}', "
                            "schema 1). This is the exact byte string the tokenizer authenticates."
                        ).classes("idem-muted text-sm")
                        kv_rows(
                            {
                                "encoding": canonical["encoding"],
                                "bytes": canonical["length_bytes"],
                                "schema version": canonical["schema_version"],
                            }
                        )
                        code_panel(canonical["text"], "text")
                with ui.tab_panel(tab["JSON"]):
                    code_panel(adapters.to_json(result), "json")
                with ui.tab_panel(tab["Python"]):
                    ui.switch(
                        "Include input values in snippet",
                        value=state["values"],
                        on_change=lambda e: (state.update(values=e.value), run()),
                    )
                    code_panel(adapters.address_snippet(address, state["values"]))
            section("Export")
            ui.button(
                "Download result JSON",
                icon="download",
                on_click=lambda: ui.download.content(
                    adapters.to_json(result), "idem-address-result.json", "application/json"
                ),
            ).props("flat no-caps")

    pending = session.forms.get("_pending", {}).pop("address", None)
    if pending:
        load(pending)
