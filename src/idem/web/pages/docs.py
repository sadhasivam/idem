"""Developer documentation (``/docs``): renders the bundled Markdown docs with a picker.

Markdown is rendered by NiceGUI (markdown2 + DOMPurify sanitization); Mermaid diagrams use
NiceGUI's locally bundled Mermaid. No network access.
"""

from __future__ import annotations

from nicegui import ui

from idem.web import docs_catalog as D
from idem.web.components.widgets import notice, page_header, panel
from idem.web.session import Session

MARKDOWN_EXTRAS = ["fenced-code-blocks", "tables", "mermaid", "header-ids"]


def page(session: Session, doc: str = D.DEFAULT_DOC) -> None:
    page_header(
        session,
        "docs",
        help_text="Developer documentation from the repository docs/ folder, bundled with "
        "the package. Runnable examples for each capability are in the Python tab of each workbench.",
    )
    found = D.docs_root()
    entries = D.list_docs()
    if found is None or not entries:
        notice(
            "Documentation is not available in this installation (no bundled docs and no repository checkout)."
        )
        return
    known = {e.path for e in entries}
    current = doc if doc in known else D.DEFAULT_DOC
    state = session.form("docs", {"filter": ""})

    with ui.row().classes("w-full gap-4 items-start no-wrap idem-stack-sm"):
        with ui.column().classes("w-64 shrink-0 gap-1").mark("docs-index"):
            ui.input("Filter").bind_value(state, "filter").props(
                "dense outlined clearable"
            ).classes("w-full").on_value_change(lambda: render_index())
            index_box = ui.column().classes("w-full gap-0")

            def render_index() -> None:
                index_box.clear()
                q = (state["filter"] or "").lower()
                with index_box:
                    for group in D.GROUP_ORDER:
                        items = [
                            e
                            for e in entries
                            if e.group == group and (not q or q in e.title.lower() or q in e.path)
                        ]
                        if not items:
                            continue
                        ui.label(group).classes("idem-group")
                        for e in items:
                            ui.link(e.title, f"/docs?doc={e.path}").classes(
                                "idem-nav text-sm" + (" active" if e.path == current else "")
                            ).mark(f"doc-{e.path}")

            render_index()
        with panel().classes("flex-1 min-w-0"):
            with ui.row().classes("w-full items-center gap-2"):
                ui.label(current).classes("idem-mono text-xs idem-muted")
                ui.space()
                ui.label(f"Source: {found[1]}").classes("idem-muted text-xs")
            try:
                text = D.read_doc(current)
            except (KeyError, ValueError, FileNotFoundError) as exc:
                notice(str(exc), "err")
                return
            ui.markdown(D.rewrite_links(text, current, known), extras=MARKDOWN_EXTRAS).classes(
                "w-full idem-doc"
            ).mark("doc-body")
    session.record("Docs", current, "VIEWED")
