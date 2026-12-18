"""Top bar and collapsible left navigation."""

from __future__ import annotations

from nicegui import ui

import idem
from idem.web.navigation import GROUPS, NAV
from idem.web.session import Session

HELP_GENERAL = (
    "IDEM Lab is a local workbench for the IDEM SDK. Every result comes from a public SDK call. "
    "Screens marked PLANNED depend on SDK releases that do not exist yet and never show fake results. "
    "Nothing you type is stored, logged or sent anywhere; state lives in this browser tab only."
)


def header(session: Session, dark: ui.dark_mode, drawer: ui.left_drawer) -> None:
    with ui.header().classes("items-center justify-between px-4 py-2"):
        with ui.row().classes("items-center gap-3"):
            ui.button(icon="menu", on_click=drawer.toggle, color=None).props(
                "flat round dense aria-label='Toggle navigation'"
            ).classes("text-[var(--idem-text)]").mark("nav-toggle")
            with ui.row().classes("items-baseline gap-2"):
                ui.label("idem.").classes("idem-wordmark")
                ui.label("LAB").classes("idem-lab")
            ui.label(f"SDK v{idem.__version__}").classes("idem-tag idem-mono").mark("sdk-version")
        with ui.row().classes("items-center gap-2"):
            with (
                ui.row()
                .classes("items-center gap-2")
                .tooltip("Runs on this machine; no outbound network calls")
            ):
                ui.element("span").classes("idem-dot")
                ui.label("Local · offline").classes("idem-muted text-sm")

            def flip() -> None:
                dark.toggle()
                theme_btn.props(f"icon={'light_mode' if dark.value else 'dark_mode'}")

            theme_btn = (
                ui.button(icon="light_mode", on_click=flip, color=None)
                .props("flat round dense aria-label='Toggle light/dark theme'")
                .classes("text-[var(--idem-text)]")
                .mark("theme-toggle")
            )

            def show_help() -> None:
                text = session.forms.get("_help", {}).get("text", "")
                with ui.dialog() as dialog, ui.card().classes("max-w-xl"):
                    ui.label("Help").classes("text-lg font-semibold")
                    if text:
                        ui.label(text)
                    ui.label(HELP_GENERAL).classes("idem-muted text-sm")
                    ui.button("Close", on_click=dialog.close).props("flat no-caps")
                dialog.open()

            ui.button(icon="menu_book", on_click=lambda: ui.navigate.to("/docs"), color=None).props(
                "flat round dense aria-label='Developer docs'"
            ).tooltip("Developer docs").mark("docs-link")
            ui.button(icon="help_outline", on_click=show_help, color=None).props(
                "flat round dense aria-label='Help'"
            ).classes("text-[var(--idem-text)]").mark("help")


def sidebar(session: Session) -> ui.left_drawer:
    with (
        ui.left_drawer(value=True).props("width=220 breakpoint=900").classes("px-2 py-2") as drawer
    ):
        for group in GROUPS:
            ui.label(group).classes("idem-group")
            subgroup = ""
            for item in (n for n in NAV if n.group == group):
                if item.subgroup and item.subgroup != subgroup:
                    ui.label(item.subgroup).classes("idem-muted text-xs px-2 pt-2 pb-1")
                subgroup = item.subgroup
                classes = "idem-nav" + (" planned" if item.status == "planned" else "")
                with ui.link(target=item.path).classes(classes).mark(f"nav-{item.key}") as link:
                    ui.label(item.label)
                    if item.status == "planned":
                        ui.label("planned").classes("idem-tag")
                session.nav_links[item.key] = link
    return drawer
