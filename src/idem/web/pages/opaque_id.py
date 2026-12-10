from __future__ import annotations

from nicegui import ui

from idem.identity import MIN_KEY_BYTES, TOKEN_LENGTH
from idem.web import adapters
from idem.web.components.widgets import (
    badge,
    code_panel,
    copy_button,
    kv_rows,
    notice,
    page_header,
    panel,
    section,
)
from idem.web.session import Session

TYPES = {"customer": "customer", "source_record": "source_record"}


def page(session: Session) -> None:
    state = session.form(
        "opaque",
        {
            "namespace": "stripe.customer",
            "token_type": "customer",
            "a": "C00123",
            "b": "C00123",
            "source_namespace": "fedex.shipper",
        },
    )

    def reset() -> None:
        session.reset_form("opaque")
        ui.navigate.reload()

    page_header(
        session,
        "opaque",
        on_reset=reset,
        help_text="HMAC-SHA-256 over the SDK canonical payload, URL-safe Base64, first 12 characters. The key is "
        "a synthetic 32-byte value generated in memory for this tab; it is never shown, exported or stored.",
    )
    notice(
        "Synthetic session key only. Never paste production keys or real customer identifiers into this workbench."
    )
    with panel():
        with ui.row().classes("w-full items-center gap-3"):
            ui.label(
                f"Session test key: {MIN_KEY_BYTES} random bytes (generation #{session.key_generation or 1})"
            ).classes("idem-mono text-sm").mark("key-info")
            ui.space()

            def regen() -> None:
                session.regenerate_key()
                ui.notify("New session key generated; tokens will change.", position="bottom-right")
                ui.navigate.reload()

            ui.button("Regenerate key", icon="autorenew", on_click=regen).props("flat no-caps")
        with ui.grid(columns="repeat(auto-fit, minmax(220px, 1fr))").classes("w-full gap-3 mt-2"):
            ui.input("Namespace").bind_value(state, "namespace").props("outlined dense").classes(
                "idem-mono"
            ).mark("namespace")
            ui.select(TYPES, label="Token type").bind_value(state, "token_type").props(
                "outlined dense"
            )
            ui.input("Source namespace (source_record only)").bind_value(
                state, "source_namespace"
            ).props("outlined dense").classes("idem-mono")
        with ui.grid(columns="repeat(auto-fit, minmax(260px, 1fr))").classes("w-full gap-3 mt-2"):
            ui.input("Identifier A").bind_value(state, "a").props("outlined").classes(
                "idem-mono"
            ).mark("id-a")
            ui.input("Identifier B (determinism check)").bind_value(state, "b").props(
                "outlined"
            ).classes("idem-mono").mark("id-b")
    ui.button("Generate tokens", on_click=lambda: run()).props("unelevated no-caps").classes(
        "w-full"
    ).mark("run")
    out = ui.column().classes("w-full gap-3")

    def run() -> None:
        out.clear()
        key = session.test_key()
        with out:
            results = {}
            with ui.row().classes("w-full gap-3 idem-stack-sm"):
                for side in ("a", "b"):
                    res = adapters.opaque_token(
                        key,
                        state["namespace"],
                        state["token_type"],
                        state[side],
                        state["source_namespace"],
                    )
                    results[side] = res
                    with panel().classes("flex-1"):
                        ui.label(f"Token {side.upper()}").classes("idem-panel-label")
                        if "error" in res:
                            notice(res["error"], "err").mark(f"token-error-{side}")
                            continue
                        with ui.row().classes("w-full items-center"):
                            ui.label(res["value"]).classes("text-2xl idem-mono").mark(
                                f"token-{side}"
                            )
                            ui.space()
                            copy_button(lambda v=res["value"]: v)
                        kv_rows(
                            {
                                "length": f"{res['length']} (expected {TOKEN_LENGTH})",
                                "alphabet": "Base64URL A-Z a-z 0-9 - _"
                                if res["alphabet_ok"]
                                else "unexpected",
                                "token type": res["token_type"],
                                "namespace": res["namespace"],
                                "schema version": res["schema_version"],
                                "key version label": res["key_version"],
                            }
                        )
            ok = all("error" not in r for r in results.values())
            session.record(
                "Opaque ID", f"{state['token_type']} tokens", "SUCCESS" if ok else "FAILED"
            )
            if ok:
                same = results["a"]["value"] == results["b"]["value"]
                with panel(), ui.row().classes("items-center gap-3"):
                    badge("yes" if same else "no", "Tokens equal")
                    ui.label(
                        "Same canonical input + same key + same namespace ⇒ same token. Any difference "
                        "(case, leading zeros, Unicode form after NFC) ⇒ different token."
                    ).classes("idem-muted text-sm")
            with panel():
                section("Properties and risks")
                for n in (1_000_000, 12_000_000, 100_000_000):
                    ui.label(
                        f"≈ {adapters.collision_probability(n):.1e} probability of at least one collision among "
                        f"{n:,} distinct inputs (72-bit birthday bound, assumes uniform output)."
                    ).classes("text-sm")
                ui.label(
                    "Tokens are pseudonymous, not anonymous: anyone holding the key can recompute a token from a "
                    "guessed identifier. They are not verified identities, not proof of a match, and not "
                    "guaranteed unique - detect collisions where uniqueness matters and never merge on one."
                ).classes("idem-muted text-sm")
            section("Python")
            code_panel(adapters.opaque_snippet(state["token_type"], state["namespace"]))
