from __future__ import annotations

from typing import Any

from nicegui import ui

from idem.web import adapters
from idem.web.components.widgets import code_panel, notice, page_header, panel, section, table
from idem.web.session import Session

DEFAULTS: dict[str, Any] = {
    "text": "Café  ACME​ Corp",
    "steps": [["nfc", ""], ["whitespace", ""]],
    "values": False,
}


def page(session: Session) -> None:
    examples = adapters.load_examples()["text"]
    state = session.form(
        "text", {k: (list(map(list, v)) if k == "steps" else v) for k, v in DEFAULTS.items()}
    )

    def load(key: str) -> None:
        state["text"] = examples[key]["text"]
        source.value = state["text"]
        run()

    def reset() -> None:
        session.reset_form("text")
        ui.navigate.reload()

    page_header(
        session,
        "text",
        examples={k: v["label"] for k, v in examples.items()},
        on_example=load,
        on_reset=reset,
        help_text="Transformations run in the listed order using idem.text functions. NFC is IDEM's default; "
        "NFKC/NFKD, casefold, strip and substitution are lossy and never applied to identity implicitly.",
    )

    with panel():
        ui.label("Input").classes("idem-panel-label")
        source = (
            ui.textarea(value=state["text"])
            .props(f"outlined autogrow maxlength={adapters.MAX_TEXT_CHARS}")
            .classes("w-full idem-mono")
            .mark("text-input")
        )
        source.bind_value(state, "text")

    steps_box = ui.column().classes("w-full gap-1")

    def render_steps() -> None:
        steps_box.clear()
        with steps_box:
            section("Transformations (ordered)")
            for index, (key, param) in enumerate(state["steps"]):
                step = adapters.TEXT_STEPS[key]
                with ui.row().classes("w-full items-center gap-2 idem-panel py-2"):
                    ui.label(f"{index + 1}.").classes("idem-mono idem-muted")
                    ui.label(step.label).classes("min-w-[200px]")
                    ui.label(step.level).classes(
                        f"idem-tag {'idem-warn' if step.level == 'lossy' else ''}"
                    )
                    if step.param_label:

                        def set_param(e: Any, i: int = index) -> None:
                            state["steps"][i][1] = e.value

                        ui.input(step.param_label, value=param, on_change=set_param).props(
                            "dense outlined"
                        ).classes("flex-1")
                    else:
                        ui.space()
                    ui.button(icon="arrow_upward", on_click=lambda i=index: move(i, -1)).props(
                        "flat dense round aria-label='Move up'"
                    )
                    ui.button(icon="arrow_downward", on_click=lambda i=index: move(i, 1)).props(
                        "flat dense round aria-label='Move down'"
                    )
                    ui.button(icon="close", on_click=lambda i=index: remove(i)).props(
                        "flat dense round aria-label='Remove step'"
                    )
            with ui.row().classes("items-center gap-2"):
                picker = (
                    ui.select(
                        {k: s.label for k, s in adapters.TEXT_STEPS.items()}, label="Add step"
                    )
                    .props("dense outlined options-dense")
                    .classes("min-w-[240px]")
                    .mark("add-step")
                )
                ui.button("Add", icon="add", on_click=lambda: add(picker.value)).props(
                    "flat no-caps"
                )

    def move(i: int, delta: int) -> None:
        j = i + delta
        if 0 <= j < len(state["steps"]):
            state["steps"][i], state["steps"][j] = state["steps"][j], state["steps"][i]
            render_steps()

    def remove(i: int) -> None:
        state["steps"].pop(i)
        render_steps()

    def add(key: str | None) -> None:
        if key:
            state["steps"].append([key, ""])
            render_steps()

    render_steps()
    ui.button("Run transformations", on_click=lambda: run()).props("unelevated no-caps").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        steps = [(k, p) for k, p in state["steps"]]
        with out:
            try:
                stages = adapters.run_text_pipeline(state["text"] or "", steps)
            except ValueError as exc:
                notice(str(exc), "err")
                session.record("Text", "pipeline rejected", "FAILED")
                return
            session.record("Text", f"{len(stages)} steps", "SUCCESS")
            lossy = [s.label for s in stages if s.level == "lossy" and s.changed]
            if lossy:
                notice(
                    "Lossy transformations changed the text: "
                    + ", ".join(lossy)
                    + ". Do not use for canonical identity."
                )
            final = stages[-1].output if stages else state["text"]
            with ui.row().classes("w-full gap-3 idem-stack-sm"):
                with panel().classes("flex-1"):
                    ui.label("Raw").classes("idem-panel-label")
                    ui.label(state["text"]).classes("idem-mono whitespace-pre-wrap break-all")
                with panel().classes("flex-1"):
                    ui.label("Transformed").classes("idem-panel-label")
                    ui.label(final).classes("idem-mono whitespace-pre-wrap break-all").mark(
                        "text-output"
                    )
            with ui.tabs().classes("w-full") as tabs:
                t_stages, t_diff, t_cp, t_json, t_py = (
                    ui.tab(n) for n in ("Stages", "Diff", "Code points", "JSON", "Python")
                )
            with ui.tab_panels(tabs, value=t_stages).classes("w-full"):
                with ui.tab_panel(t_stages):
                    table(
                        [
                            {
                                "id": str(i),
                                "n": i + 1,
                                "step": s.label,
                                "level": s.level,
                                "changed": "yes" if s.changed else "no",
                                "output": s.output,
                                "detail": s.detail,
                            }
                            for i, s in enumerate(stages)
                        ],
                        [
                            ("n", "#"),
                            ("step", "Step"),
                            ("level", "Level"),
                            ("changed", "Changed"),
                            ("output", "Output"),
                            ("detail", "Detail"),
                        ],
                        pagination=None,
                    )
                with ui.tab_panel(t_diff):
                    ui.label(
                        "Character-level diff, raw → transformed (insertions highlighted, deletions struck)."
                    ).classes("idem-muted text-sm")
                    ui.html(adapters.diff_html(adapters.char_diff(state["text"], final)))
                with ui.tab_panel(t_cp):
                    for title, value in (("Raw", state["text"]), ("Transformed", final)):
                        rows, truncated = adapters.code_points(value)
                        ui.label(
                            title
                            + (f" (first {adapters.MAX_CODE_POINTS} shown)" if truncated else "")
                        ).classes("idem-section")
                        table(
                            rows,
                            [
                                ("char", "Char"),
                                ("code", "Code point"),
                                ("name", "Name"),
                                ("category", "Cat."),
                            ],
                            pagination=12,
                        )
                with ui.tab_panel(t_json):
                    code_panel(
                        adapters.to_json(
                            [
                                {
                                    "step": s.key,
                                    "level": s.level,
                                    "output": s.output,
                                    "detail": s.detail,
                                }
                                for s in stages
                            ]
                        ),
                        "json",
                    )
                with ui.tab_panel(t_py):
                    ui.switch(
                        "Include input value in snippet",
                        value=state["values"],
                        on_change=lambda e: (state.update(values=e.value), run()),
                    )
                    code_panel(
                        adapters.text_snippet(steps, state["text"] if state["values"] else None)
                    )

    pending = session.forms.get("_pending", {}).pop("text", None)
    if pending:
        load(pending)
