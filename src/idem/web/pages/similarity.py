from __future__ import annotations

from typing import Any

from nicegui import ui

from idem import algorithms
from idem.errors import ConfigurationError
from idem.web import adapters_algorithms as A
from idem.web import adapters_probabilistic as P
from idem.web.components.params import parameter_editor
from idem.web.components.widgets import (
    bar_row,
    code_panel,
    notice,
    page_header,
    panel,
    section,
    table,
)
from idem.web.session import Session

EXAMPLES = {
    "typo": ("Typo / transposition", "WALMART", "WALMATR"),
    "abbrev": ("Abbreviation", "ACME CORPORATION", "ACME CORP"),
    "reorder": ("Reordered tokens", "SMITH JOHN", "JOHN SMITH"),
    "extra": ("Extra words", "GLOBEX", "THE GLOBEX COMPANY"),
    "multilingual": ("Accents / multilingual", "Société Générale", "Societe Generale"),
    "case": ("Case only", "Initech", "INITECH"),
    "empty": ("Empty input", "ACME", ""),
}
DEFAULT_ALGOS = [
    "similarity.levenshtein",
    "similarity.damerau_levenshtein",
    "similarity.jaro",
    "similarity.jaro_winkler",
    "similarity.exact",
]


def page(session: Session) -> None:
    specs = A.comparison_specs()
    state = session.form(
        "similarity",
        {
            "a": "WALMART",
            "b": "WALMATR",
            "algos": list(DEFAULT_ALGOS),
            "params": {},
            "norm": "none",
            "values": False,
        },
    )

    def load(key: str) -> None:
        _, state["a"], state["b"] = EXAMPLES[key]
        run()

    def reset() -> None:
        session.reset_form("similarity")
        ui.navigate.reload()

    page_header(
        session,
        "similarity",
        examples={k: v[0] for k, v in EXAMPLES.items()},
        on_example=load,
        on_reset=reset,
        help_text="Each selected registry algorithm runs on the same (optionally normalized) inputs. Similarities "
        "share a 0..1 scale and are charted together; distances are listed separately. Elapsed time is "
        "the median of 5 calls on this machine.",
    )
    with panel():
        ui.label("Input A").classes("idem-panel-label")
        ui.input().bind_value(state, "a").props(f"borderless maxlength={A.MAX_INPUT}").classes(
            "w-full text-xl idem-mono"
        ).mark("sim-a")
        ui.separator().classes("my-2")
        ui.label("Input B").classes("idem-panel-label")
        ui.input().bind_value(state, "b").props(f"borderless maxlength={A.MAX_INPUT}").classes(
            "w-full text-xl idem-mono"
        ).mark("sim-b")
    with ui.row().classes("w-full gap-3 idem-stack-sm"):
        ui.select(
            {s.id: f"{s.name} ({s.category})" for s in specs}, label="Algorithms", multiple=True
        ).bind_value(state, "algos").props("outlined use-chips").classes("flex-1").mark("sim-algos")
        ui.select(A.NORMALIZATIONS, label="Normalization policy").bind_value(state, "norm").props(
            "outlined"
        ).classes("w-80")
    with ui.expansion("Parameters", icon="tune").classes("w-full"):
        params_box = ui.column().classes("w-full gap-2")

        def render_params() -> None:
            params_box.clear()
            with params_box:
                for algorithm_id in state["algos"] or []:
                    spec = algorithms.describe(algorithm_id)
                    if spec.parameters:
                        ui.label(spec.name).classes("text-sm font-medium")
                        parameter_editor(spec, state["params"].setdefault(spec.id, {}))
                if not any(algorithms.describe(i).parameters for i in state["algos"] or []):
                    ui.label("Selected algorithms have no parameters.").classes(
                        "idem-muted text-sm"
                    )

        render_params()
        ui.button("Refresh parameter list", on_click=render_params).props("flat dense no-caps")
    ui.button("Run comparison", on_click=lambda: run()).props("unelevated no-caps size=lg").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        selections = [(i, state["params"].get(i, {})) for i in state["algos"] or []]
        with out:
            if not selections:
                notice("Select at least one algorithm.", "err")
                return
            try:
                result = A.run_similarity(
                    state["a"] or "", state["b"] or "", selections, state["norm"]
                )
            except ValueError as exc:
                notice(str(exc), "err")
                return
            rows = result["rows"]
            session.record("Similarity", f"{len(rows)} algorithms", "SUCCESS")
            if state["norm"] != "none":
                ui.label(
                    f"Compared after normalization: A = {result['a']!r}, B = {result['b']!r}"
                ).classes("idem-muted text-sm idem-mono")
            section("Algorithm results")
            sims = [r for r in rows if r["category"] == "similarity" and r["error"] is None]
            for r in sims:
                bar_row(r["name"], r["similarity"], f"{r['similarity'] * 100:.2f}%")
            dists = [r for r in rows if r["category"] == "distance" and r["error"] is None]
            if dists:
                ui.label("Distances (lower = more similar; not on the similarity scale)").classes(
                    "idem-section text-sm"
                )
                for r in dists:
                    with ui.row().classes("w-full justify-between"):
                        ui.label(r["name"])
                        ui.label(
                            f"{r['raw']} {r['units']}"
                            + (
                                f"  ·  normalized similarity {r['similarity']:.4f}"
                                if r["similarity"] is not None
                                else ""
                            )
                        ).classes("idem-mono")
            for r in rows:
                if r["error"]:
                    notice(f"{r['name']}: {r['error']}", "err")
            with panel():
                with ui.tabs().classes("w-full") as tabs:
                    t_ev, t_tab, t_json, t_py = (
                        ui.tab("Evidence"),
                        ui.tab("Table"),
                        ui.tab("JSON"),
                        ui.tab("Python"),
                    )
                with ui.tab_panels(tabs, value=t_ev).classes("w-full"):
                    with ui.tab_panel(t_ev):
                        for note in result["evidence"]:
                            ui.label(note).classes(
                                "idem-muted" if "not match probabilities" in note else ""
                            )
                        overlap = A.token_overlap(result["a"], result["b"])
                        ui.label(
                            f"Tokens - common: {overlap['common']} · only A: {overlap['only_a']} · only B: "
                            f"{overlap['only_b']}"
                        ).classes("idem-mono text-xs idem-muted")
                    with ui.tab_panel(t_tab):
                        table(
                            [
                                {
                                    "id": r["id"],
                                    "name": r["name"],
                                    "category": r["category"],
                                    "raw": "error" if r["error"] else r["raw"],
                                    "similarity": None
                                    if r["similarity"] is None
                                    else round(r["similarity"], 4),
                                    "direction": r["direction"],
                                    "symmetric": "yes" if r["symmetric"] else "no",
                                    "elapsed_us": r["elapsed_us"],
                                    "params": str(r["params"]),
                                    "impl": f"{r['backend']} {r['version']}",
                                }
                                for r in rows
                            ],
                            [
                                ("name", "Algorithm"),
                                ("category", "Metric"),
                                ("raw", "Raw"),
                                ("similarity", "Similarity"),
                                ("direction", "Direction"),
                                ("symmetric", "Symmetric"),
                                ("elapsed_us", "µs (median)"),
                                ("params", "Parameters"),
                                ("impl", "Implementation"),
                            ],
                            mark="sim-table",
                            pagination=None,
                        )
                    with ui.tab_panel(t_json):
                        code_panel(A_json(result), "json")
                    with ui.tab_panel(t_py):
                        ui.switch(
                            "Include input values",
                            value=state["values"],
                            on_change=lambda e: (state.update(values=e.value), run()),
                        )
                        code_panel(
                            A.similarity_snippet(
                                selections,
                                state["norm"],
                                state["a"] if state["values"] else None,
                                state["b"] if state["values"] else None,
                            )
                        )

    tfidf_section(session)


def A_json(result: dict[str, Any]) -> str:
    from idem.web.adapters import to_json

    return to_json({k: v for k, v in result.items()})


def tfidf_section(session: Session) -> None:
    """TF-IDF cosine over a fitted corpus (SDK: idem.similarity.TfidfModel)."""
    state = session.form(
        "tfidf",
        {
            "corpus": P.DEFAULT_CORPUS,
            "sublinear": False,
            "oov": "max_idf",
            "a": "ACME WIDGETS",
            "b": "ACME GADGETS",
            "threshold": 0.9,
        },
    )
    out = ui.column().classes("w-full gap-3")

    def fit_and_show() -> None:
        out.clear()
        with out:
            try:
                model = P.tfidf_fit(
                    state["corpus"] or "", sublinear=bool(state["sublinear"]), oov=state["oov"]
                )
            except ConfigurationError as exc:
                notice(str(exc), "err")
                return
            session.cache["tfidf"] = model
            cosine = model.cosine(state["a"] or "", state["b"] or "")
            with panel():
                section("Cosine")
                ui.label("—" if cosine == 0.0 and not state["a"] else f"{cosine:.4f}").classes(
                    "text-3xl idem-mono"
                ).mark("tfidf-cosine")
                ui.label(
                    f"{model.fingerprint} · {model.documents} documents · vocabulary {model.vocabulary_size}"
                ).classes("idem-muted text-xs idem-mono")
                ui.label(
                    "Empty or punctuation-only inputs score 0.0 (no shared evidence). Cosine is a similarity, "
                    "not a match probability."
                ).classes("idem-muted text-xs")
            soft = P.soft_tfidf_view(
                model, state["a"] or "", state["b"] or "", float(state["threshold"])
            )
            with panel():
                section("Soft TF-IDF (fuzzy token alignment, one-to-one per direction)")
                ui.label(f"{soft['score']:.4f}").classes("text-2xl idem-mono").mark("soft-score")
                ui.label(
                    f"{soft['fingerprint']} · inner token similarity {soft['inner']} · threshold "
                    f"{float(state['threshold']):.2f}"
                ).classes("idem-muted text-xs idem-mono")
                table(
                    soft["rows"],
                    [
                        ("direction", "Direction"),
                        ("source", "Token"),
                        ("target", "Aligned to"),
                        ("inner", "Token similarity"),
                        ("contribution", "Contribution"),
                    ],
                    mark="soft-alignments",
                    pagination=None,
                )
            with ui.row().classes("w-full gap-3 idem-stack-sm items-stretch"):
                for label, text in (
                    ("Token weights · A", state["a"]),
                    ("Token weights · B", state["b"]),
                ):
                    with panel().classes("flex-1"):
                        section(label)
                        table(
                            P.tfidf_token_rows(model, text or ""),
                            [
                                ("token", "Token"),
                                ("in_corpus", "In corpus"),
                                ("df", "Document frequency"),
                                ("idf", "idf"),
                                ("weight", "Normalized weight"),
                            ],
                            mark="tfidf-tokens",
                            pagination=None,
                        )

    with panel():
        section("TF-IDF cosine (fitted corpus)")
        ui.textarea("Corpus: one document per line (fit on these lines)").bind_value(
            state, "corpus"
        ).props("outlined autogrow").classes("w-full idem-mono").mark("tfidf-corpus")
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.switch("Sublinear tf (1 + log count)").bind_value(state, "sublinear")
            ui.select(
                {
                    "max_idf": "Unseen tokens: maximum idf (rare)",
                    "ignore": "Unseen tokens: ignored",
                },
                label="Out-of-vocabulary policy",
            ).bind_value(state, "oov").props("outlined dense").classes("w-80")
        with ui.row().classes("w-full gap-3 items-center idem-stack-sm"):
            ui.number("Soft threshold", min=0.01, max=1, step=0.01).bind_value(
                state, "threshold"
            ).props("dense outlined").classes("w-40")
            ui.input("Value A").bind_value(state, "a").props("outlined dense").classes(
                "flex-1 idem-mono"
            )
            ui.input("Value B").bind_value(state, "b").props("outlined dense").classes(
                "flex-1 idem-mono"
            )
        ui.button("Fit corpus and compare", icon="calculate", on_click=fit_and_show).props(
            "unelevated no-caps"
        ).classes("w-full").mark("tfidf-run")
    fit_and_show()
