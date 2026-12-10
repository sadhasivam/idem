"""Parameter controls generated from registry metadata (bool, int, float, enum, str)."""

from __future__ import annotations

from typing import Any

from nicegui import ui

from idem.algorithms import AlgorithmSpec


def parameter_editor(spec: AlgorithmSpec, values: dict[str, Any]) -> None:
    """Render one control per parameter, bound to ``values`` (pre-filled with defaults)."""
    if not spec.parameters:
        ui.label("No parameters.").classes("idem-muted text-xs")
        return
    with ui.row().classes("w-full gap-3 items-center"):
        for p in spec.parameters:
            values.setdefault(p.name, p.default)
            label = f"{p.name}" + (
                f" [{p.minimum}..{p.maximum}]"
                if p.minimum is not None or p.maximum is not None
                else ""
            )
            if p.type == "bool":
                ui.switch(p.name).bind_value(values, p.name).tooltip(p.description)
            elif p.type in ("int", "float"):
                ui.number(
                    label,
                    min=p.minimum,
                    max=p.maximum,
                    step=1 if p.type == "int" else 0.01,
                    format="%d" if p.type == "int" else None,
                ).bind_value(values, p.name).props("dense outlined clearable").classes(
                    "w-44"
                ).tooltip(p.description)
            elif p.type == "enum":
                ui.select(list(p.choices), label=p.name).bind_value(values, p.name).props(
                    "dense outlined"
                ).classes("w-44").tooltip(p.description)
            else:
                ui.input(p.name).bind_value(values, p.name).props("dense outlined").classes(
                    "w-44"
                ).tooltip(p.description)
