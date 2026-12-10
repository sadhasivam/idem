from __future__ import annotations

import json

from nicegui import ui

from idem import CANONICAL_SCHEMA_VERSION
from idem.web import adapters
from idem.web.components.widgets import (
    badge,
    code_panel,
    kv_rows,
    notice,
    page_header,
    panel,
    section,
    table,
)
from idem.web.session import Session

POLICIES = {
    CANONICAL_SCHEMA_VERSION: f"Token payload schema v{CANONICAL_SCHEMA_VERSION} (only supported policy)"
}


def _dump(obj: object) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)


def page(session: Session) -> None:
    examples = adapters.load_examples()["canonical"]
    first = examples["missing_vs_null"]
    state = session.form(
        "canonicalization",
        {"a": _dump(first["a"]), "b": _dump(first["b"]), "policy": CANONICAL_SCHEMA_VERSION},
    )

    def load(key: str) -> None:
        state["a"], state["b"] = _dump(examples[key]["a"]), _dump(examples[key]["b"])
        run()

    def reset() -> None:
        session.reset_form("canonicalization")
        ui.navigate.reload()

    page_header(
        session,
        "canonicalization",
        examples={k: v["label"] for k, v in examples.items()},
        on_example=load,
        on_reset=reset,
        help_text="Inputs are JSON descriptions of SDK token payloads (token_type: customer, source_record, "
        "address, entity_address). Payloads are built only with idem.identity functions. Absent and "
        "null fields both encode as '~'. Identifiers are NFC-normalized, case-sensitive and never trimmed.",
    )
    ui.select(POLICIES, label="Canonicalization policy").bind_value(state, "policy").props(
        "outlined dense"
    ).classes("min-w-[360px]")
    with ui.row().classes("w-full gap-3 idem-stack-sm"):
        for side in ("a", "b"):
            with panel().classes("flex-1"):
                ui.label(f"Input {side.upper()}").classes("idem-panel-label")
                ui.textarea().bind_value(state, side).props(
                    f"outlined autogrow maxlength={adapters.MAX_JSON_CHARS}"
                ).classes("w-full idem-mono").mark(f"canon-{side}")
    ui.button("Canonicalize and compare", on_click=lambda: run()).props(
        "unelevated no-caps"
    ).classes("w-full").mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        with out:
            views = {}
            with ui.row().classes("w-full gap-3 idem-stack-sm"):
                for side in ("a", "b"):
                    view, errors = adapters.parse_canonical_input(state[side])
                    with panel().classes("flex-1"):
                        ui.label(f"Canonical {side.upper()}").classes("idem-panel-label")
                        if errors:
                            for err in errors:
                                notice(f"{err.field}: {err.message}", "err").mark(f"error-{side}")
                            continue
                        assert view is not None
                        views[side] = view
                        kv_rows(
                            {
                                "token type": view["token_type"],
                                "namespace": view["namespace"],
                                "schema version": view["schema_version"],
                                "encoding": view["encoding"],
                                "bytes": view["length_bytes"],
                            }
                        )
                        code_panel(view["text"], "text")
                        with ui.expansion("Hex").classes("w-full"):
                            ui.label(view["hex"]).classes("idem-mono text-xs break-all")
            if len(views) == 2:
                cmp = adapters.compare_payloads(views["a"], views["b"])
                session.record(
                    "Canonicalization",
                    "compared two payloads",
                    "EQUAL" if cmp["equal"] else "DIFFERENT",
                )
                with panel():
                    with ui.row().classes("items-center gap-3"):
                        section("Comparison")
                        badge("yes" if cmp["equal"] else "no", "Canonical bytes equal")
                    ui.label(
                        "Equal canonical bytes produce equal tokens under the same key. Field order is fixed by the "
                        "schema; position 0-3 are scheme, schema version, token type and namespace."
                    ).classes("idem-muted text-sm")
                    table(
                        cmp["rows"],
                        [("position", "#"), ("a", "Field A"), ("b", "Field B"), ("same", "Same")],
                        mark="canon-diff",
                        pagination=None,
                    )
            else:
                session.record("Canonicalization", "invalid input", "FAILED")
