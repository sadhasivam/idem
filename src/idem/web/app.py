"""IDEM Lab application: shell, routing and server start-up."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

from idem.web import REMOTE_REFUSED, RemoteBindRefused, is_loopback, theme
from idem.web.components import shell
from idem.web.pages import (
    address,
    benchmarks,
    blocking,
    canonicalization,
    catalog,
    comparison,
    docs,
    evaluation,
    inspector,
    matching,
    model,
    opaque_id,
    organization,
    overview,
    phonetics,
    pipeline,
    resolution,
    similarity,
    text,
)
from idem.web.session import Session

ASSETS = Path(__file__).parent / "assets"
NARROW_BREAKPOINT = 900  # px; keep in sync with the drawer breakpoint prop

ROUTES = {
    "/": overview.page,
    "/text": text.page,
    "/address": address.page,
    "/organization": organization.page,
    "/canonicalization": canonicalization.page,
    "/opaque-id": opaque_id.page,
    "/similarity": similarity.page,
    "/phonetics": phonetics.page,
    "/catalog": catalog.page,
    "/blocking": blocking.page,
    "/matching": matching.page,
    "/resolution": resolution.page,
    "/pipeline": pipeline.page,
    "/comparison": comparison.page,
    "/model": model.page,
    "/inspector": inspector.page,
    "/evaluation": evaluation.page,
    "/benchmarks": benchmarks.page,
    "/docs": docs.page,
}


def root() -> None:
    """Built once per browser tab; the Session lives exactly as long as the tab's connection."""
    session = Session()
    ui.context.client.on_delete(session.close)
    theme.apply()
    dark = ui.dark_mode(True)
    holder: dict[str, ui.left_drawer] = {}
    shell.header(session, dark, _DrawerProxy(holder))  # type: ignore[arg-type]
    drawer = shell.sidebar(session)
    holder["drawer"] = drawer

    async def collapse_on_narrow_screens() -> None:
        await ui.context.client.connected()
        width = await ui.run_javascript("window.innerWidth")
        if isinstance(width, (int, float)) and width < NARROW_BREAKPOINT:
            drawer.value = False

    ui.timer(0, collapse_on_narrow_screens, once=True)
    with ui.column().classes("idem-content"):
        ui.sub_pages(ROUTES, data={"session": session})


class _DrawerProxy:
    """Lets the header toggle the drawer that is created after it."""

    def __init__(self, holder: dict[str, ui.left_drawer]) -> None:
        self._holder = holder

    def toggle(self) -> None:
        self._holder["drawer"].toggle()


def run_app(
    host: str = "127.0.0.1", port: int = 8080, *, show: bool = False, allow_remote: bool = False
) -> None:
    """Start the server. Non-loopback hosts need ``allow_remote=True`` (no authentication)."""
    if not is_loopback(host) and not allow_remote:
        raise RemoteBindRefused(REMOTE_REFUSED)
    ui.run(
        root,
        host=host,
        port=port,
        title="IDEM Lab",
        favicon=ASSETS / "favicon.svg",
        dark=True,
        reload=False,
        show=show,
        show_welcome_message=True,
    )
