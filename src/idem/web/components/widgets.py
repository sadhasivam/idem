"""Shared widgets: page header, panels, badges, tables, JSON/code panels, notices.

Untrusted text is rendered with ``ui.label`` (text content, escaped) or through
``ui.html`` only after ``html.escape`` in the adapters (and NiceGUI's DOMPurify).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from nicegui import ui

from idem.web.navigation import BY_KEY
from idem.web.session import Session

STATUS_CLASS = {
    "SUCCESS": "idem-ok",
    "VALID": "idem-ok",
    "implemented": "idem-ok",
    "yes": "idem-ok",
    "PARTIAL": "idem-warn",
    "AMBIGUOUS": "idem-warn",
    "planned": "idem-planned-c",
    "NOT_PERFORMED": "idem-planned-c",
    "FAILED": "idem-err",
    "INVALID": "idem-err",
    "UNSUPPORTED_COUNTRY": "idem-err",
    "no": "idem-err",
    "unavailable": "idem-err",
}


def set_active(session: Session, key: str) -> None:
    session.active = key
    for nav_key, link in session.nav_links.items():
        link.classes(
            add="active" if nav_key == key else "", remove="active" if nav_key != key else ""
        )


def page_header(
    session: Session,
    key: str,
    *,
    examples: Mapping[str, str] | None = None,
    on_example: Callable[[str], None] | None = None,
    on_reset: Callable[[], None] | None = None,
    help_text: str = "",
) -> None:
    set_active(session, key)
    item = BY_KEY[key]
    session.forms.setdefault("_help", {})["text"] = help_text or item.purpose
    with ui.row().classes("w-full items-start justify-between gap-2 idem-stack-sm"):
        with ui.column().classes("gap-1"):
            ui.label(item.label if key != "overview" else "Overview").classes("idem-title")
            ui.label(item.purpose).classes("idem-purpose")
        with ui.row().classes("items-center gap-2"):
            if examples and on_example:
                ui.select(
                    dict(examples),
                    label="Load example",
                    on_change=lambda e: e.value and on_example(e.value),
                ).props("dense outlined options-dense").classes("min-w-[220px]").mark(
                    "example-select"
                )
            if on_reset:
                ui.button("Reset", icon="restart_alt", on_click=on_reset).props(
                    "flat no-caps"
                ).mark("reset")


def badge(text: str, label: str | None = None) -> None:
    with ui.row().classes("items-center gap-1"):
        if label:
            ui.label(label).classes("idem-muted text-sm")
        ui.label(text).classes(f"idem-badge {STATUS_CLASS.get(text, '')}")


def notice(text: str, kind: str = "warn") -> ui.element:
    with ui.element("div").classes(f"idem-notice {'' if kind == 'warn' else kind}") as box:
        ui.label(text)
    return box


def panel() -> ui.element:
    return ui.element("div").classes("idem-panel")


def section(text: str) -> None:
    ui.label(text).classes("idem-section")


def copy_button(get_text: Callable[[], str], label: str = "Copy") -> None:
    def do() -> None:
        ui.clipboard.write(get_text())
        ui.notify("Copied", position="bottom-right", timeout=1200)

    ui.button(label, icon="content_copy", on_click=do).props("flat dense no-caps size=sm")


def code_panel(code: str, language: str = "python") -> None:
    with ui.column().classes("w-full gap-1"):
        with ui.row().classes("w-full justify-end"):
            copy_button(lambda: code)
        ui.code(code, language=language).classes("w-full")


def table(
    rows: Sequence[dict[str, Any]],
    columns: Sequence[tuple[str, str]],
    *,
    mark: str | None = None,
    on_select: Callable[[Any], None] | None = None,
    pagination: int | None = 15,
) -> ui.table:
    cols = [
        {"name": k, "label": label, "field": k, "align": "left", "sortable": True}
        for k, label in columns
    ]
    t = (
        ui.table(
            rows=list(rows),
            columns=cols,
            row_key="id",
            pagination=pagination,
            selection="single" if on_select else None,
            on_select=on_select,
        )
        .classes("w-full")
        .props("flat dense")
    )
    if mark:
        t.mark(mark)
    return t


def evidence_table(rows: Sequence[dict[str, str]]) -> None:
    if not rows:
        ui.label("No issues raised.").classes("idem-muted")
        return
    table(
        rows,
        [("severity", "Severity"), ("rule_id", "Rule"), ("field", "Field"), ("message", "Meaning")],
        mark="evidence",
    )


def kv_rows(data: Mapping[str, Any]) -> None:
    with ui.grid(columns="minmax(140px,max-content) 1fr").classes("w-full gap-x-6 gap-y-1"):
        for k, v in data.items():
            ui.label(k).classes("idem-muted text-sm")
            ui.label("—" if v is None else str(v)).classes("idem-mono text-sm break-all")


def bar_row(label: str, value: float, text: str) -> None:
    """Horizontal bar for values already on a 0..1 scale (used only for comparable metrics)."""
    with ui.column().classes("w-full gap-1"):
        with ui.row().classes("w-full justify-between"):
            ui.label(label)
            ui.label(text).classes("idem-mono")
        with ui.element("div").classes("idem-bar-track"):
            ui.element("div").classes("idem-bar-fill").style(
                f"width:{max(0.0, min(1.0, value)) * 100:.2f}%"
            )
