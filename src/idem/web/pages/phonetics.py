from __future__ import annotations

from nicegui import ui

from idem import algorithms
from idem.web import adapters_algorithms as A
from idem.web.components.params import parameter_editor
from idem.web.components.widgets import badge, notice, page_header, panel, table
from idem.web.session import Session

EXAMPLES = {
    "robert": ("Robert / Rupert", "Robert", "Rupert"),
    "smith": ("Smith / Smyth", "Smith", "Smyth"),
    "catherine": ("Catherine / Kathryn", "Catherine", "Kathryn"),
    "accent": ("Accented input", "Müller", "Muller"),
    "different": ("Different names", "Acme", "Globex"),
}


def page(session: Session) -> None:
    specs = A.phonetic_specs()
    state = session.form(
        "phonetics",
        {"a": "Robert", "b": "Rupert", "lang": "en", "algos": [s.id for s in specs], "params": {}},
    )

    def load(key: str) -> None:
        _, state["a"], state["b"] = EXAMPLES[key]
        run()

    def reset() -> None:
        session.reset_form("phonetics")
        ui.navigate.reload()

    page_header(
        session,
        "phonetics",
        examples={k: v[0] for k, v in EXAMPLES.items()},
        on_example=load,
        on_reset=reset,
        help_text="Encoders come from idem.phonetics via the registry. Only English is supported in this release.",
    )
    with panel(), ui.row().classes("w-full gap-3 idem-stack-sm"):
        ui.input("Name A").bind_value(state, "a").props("outlined").classes(
            "flex-1 idem-mono"
        ).mark("ph-a")
        ui.input("Name B").bind_value(state, "b").props("outlined").classes(
            "flex-1 idem-mono"
        ).mark("ph-b")
        ui.select({"en": "English (only supported language)"}, label="Language").bind_value(
            state, "lang"
        ).props("outlined")
    ui.select({s.id: s.name for s in specs}, label="Encoders", multiple=True).bind_value(
        state, "algos"
    ).props("outlined use-chips").classes("w-full")
    with ui.expansion("Parameters", icon="tune").classes("w-full"):
        for spec in specs:
            if spec.parameters:
                ui.label(spec.name).classes("text-sm font-medium")
                parameter_editor(spec, state["params"].setdefault(spec.id, {}))
    ui.button("Encode names", on_click=lambda: run()).props("unelevated no-caps").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        with out:
            selections = [(i, state["params"].get(i, {})) for i in state["algos"] or []]
            if not selections:
                notice("Select at least one encoder.", "err")
                return
            result = A.run_phonetics(state["a"] or "", state["b"] or "", selections)
            session.record("Phonetics", f"{len(selections)} encoders", "SUCCESS")
            for row in result["rows"]:
                with panel(), ui.row().classes("w-full items-center gap-6"):
                    ui.label(row["name"]).classes("min-w-[180px] font-medium")
                    ui.label(row["code_a"]).classes("idem-mono text-xl").mark(f"code-a-{row['id']}")
                    ui.label(row["code_b"]).classes("idem-mono text-xl")
                    ui.space()
                    badge(row["equal"], "Codes equal")
            table(
                [{**r, "params": str(r["params"])} for r in result["rows"]],
                [
                    ("name", "Encoder"),
                    ("code_a", "Code A"),
                    ("code_b", "Code B"),
                    ("equal", "Equal"),
                    ("languages", "Languages"),
                    ("params", "Parameters"),
                ],
                pagination=None,
            )
            for note in result["notes"]:
                notice(note, "info")
            ui.label(
                f"Alternate codes: not produced by {', '.join(algorithms.describe(i).name for i, _ in selections)} "
                "(Daitch–Mokotoff and the other planned encoders are not implemented yet)."
            ).classes("idem-muted text-sm")
