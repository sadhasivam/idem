from __future__ import annotations

import threading
from typing import Any

from nicegui import run, ui

from idem.web import adapters
from idem.web.components.widgets import (
    code_panel,
    kv_rows,
    notice,
    page_header,
    panel,
    section,
    table,
)
from idem.web.session import Session

COLUMNS = [
    ("operation", "Operation"),
    ("records", "Records"),
    ("median_us", "Median µs (warm)"),
    ("p95_us", "p95 µs (warm)"),
    ("throughput", "Throughput rec/s (warm median)"),
    ("cold_throughput", "Cold rec/s"),
    ("peak_kib", "Peak KiB"),
]


def page(session: Session) -> None:
    state = session.form(
        "benchmarks",
        {
            "operations": list(adapters.BENCH_OPERATIONS)[:3],
            "records": 2000,
            "repetitions": 3,
            "warmup": True,
            "memory": False,
            "rows": None,
        },
    )
    page_header(
        session,
        "benchmarks",
        help_text="Synthetic records, single thread, measured on this machine. 'Cold' is "
        "the first pass of this job; process-wide caches (e.g. rule tables) may already be loaded. Results are "
        "measurements, not guarantees.",
    )
    with panel():
        ui.select(adapters.BENCH_OPERATIONS, label="Operations", multiple=True).bind_value(
            state, "operations"
        ).props("outlined use-chips").classes("w-full").mark("bench-ops")
        with ui.row().classes("w-full gap-3 idem-stack-sm items-center"):
            ui.number(
                f"Records (10-{adapters.BENCH_MAX_RECORDS})",
                min=10,
                max=adapters.BENCH_MAX_RECORDS,
                step=100,
            ).bind_value(state, "records").props("outlined dense").mark("bench-records")
            ui.number(
                f"Repetitions (1-{adapters.BENCH_MAX_REPETITIONS})",
                min=1,
                max=adapters.BENCH_MAX_REPETITIONS,
            ).bind_value(state, "repetitions").props("outlined dense")
            ui.switch("Warm-up pass").bind_value(state, "warmup")
            ui.switch("Measure memory (tracemalloc, slower)").bind_value(state, "memory")
    with ui.row().classes("w-full gap-2"):
        run_btn = (
            ui.button("Run benchmark", on_click=lambda: start())
            .props("unelevated no-caps")
            .classes("flex-1")
            .mark("run")
        )
        cancel_btn = (
            ui.button("Cancel", on_click=lambda: cancel()).props("outline no-caps").mark("cancel")
        )
        cancel_btn.disable()
    progress = ui.linear_progress(value=0, show_value=False).classes("w-full")
    status = ui.label("").classes("idem-muted text-sm")
    out = ui.column().classes("w-full gap-3")
    shared: dict[str, Any] = {"p": 0.0, "msg": ""}

    def tick() -> None:
        progress.value = shared["p"]
        status.text = shared["msg"]

    ui.timer(0.25, tick)

    def cancel() -> None:
        if session.cancel_event is not None:
            session.cancel_event.set()

    async def start() -> None:
        try:
            config = adapters.BenchmarkConfig(
                tuple(state["operations"] or ()),
                int(state["records"] or 0),
                int(state["repetitions"] or 0),
                bool(state["warmup"]),
                bool(state["memory"]),
            )
            config.validate()
        except (ValueError, TypeError) as exc:
            ui.notify(str(exc), type="negative")
            return
        session.cancel_event = threading.Event()
        run_btn.disable()
        cancel_btn.enable()
        out.clear()

        def report(p: float, msg: str) -> None:
            shared.update(p=p, msg=msg)

        try:
            results = await run.io_bound(
                adapters.run_benchmark, config, report, session.cancel_event
            )
        except adapters.BenchmarkCancelled as exc:
            shared.update(msg=f"Stopped: {exc}. Partial results discarded.")
            session.record("Benchmarks", str(exc), "CANCELLED")
            return
        except RuntimeError as exc:
            shared.update(msg=str(exc))
            return
        finally:
            run_btn.enable()
            cancel_btn.disable()
        state["rows"] = adapters.benchmark_rows(results)
        session.record(
            "Benchmarks", f"{len(results)} operations × {config.records} records", "SUCCESS"
        )
        render(state["rows"])

    def render(rows: list[dict[str, Any]]) -> None:
        out.clear()
        with out:
            section("Results")
            table(rows, COLUMNS, mark="bench-table", pagination=None)
            fig = {
                "data": [
                    {
                        "type": "bar",
                        "x": [r["operation"] for r in rows],
                        "y": [r["throughput"] for r in rows],
                        "name": "warm",
                        "marker": {"color": "#4f74e3"},
                    },
                    {
                        "type": "bar",
                        "x": [r["operation"] for r in rows],
                        "y": [r["cold_throughput"] for r in rows],
                        "name": "cold",
                        "marker": {"color": "#8b93a7"},
                    },
                ],
                "layout": {
                    "height": 320,
                    "barmode": "group",
                    "margin": {"l": 60, "r": 10, "t": 10, "b": 80},
                    "paper_bgcolor": "rgba(0,0,0,0)",
                    "plot_bgcolor": "rgba(0,0,0,0)",
                    "font": {"color": "#8b93a7"},
                    "yaxis": {"title": "records / second", "gridcolor": "rgba(139,147,167,0.25)"},
                },
                "config": {"displayModeBar": False},
            }
            ui.plotly(fig).classes("w-full")
            with panel():
                section("Environment")
                kv_rows(adapters.environment())
            csv_text = adapters.rows_to_csv([c for c, _ in COLUMNS], rows)
            ui.button(
                "Download CSV",
                icon="download",
                on_click=lambda: ui.download.content(csv_text, "idem-benchmark.csv", "text/csv"),
            ).props("flat no-caps")
            with ui.expansion("Reproduce from the command line").classes("w-full"):
                code_panel("python benchmarks/bench_preparation.py --records 50000", "bash")
            notice(
                "Operations have different semantics; compare runs of the same operation across environments, "
                "not operations against each other.",
                "info",
            )

    if state["rows"]:
        render(state["rows"])
