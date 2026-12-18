"""Simulated-browser UI tests (NiceGUI user simulation; no real browser)."""

from __future__ import annotations

import pytest

pytest.importorskip("nicegui")
pytest.importorskip("pytest_asyncio")

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from idem.web.app import root

pytestmark = pytest.mark.asyncio


async def test_navigation_and_version() -> None:
    import idem

    async with user_simulation(root=root) as user:
        await user.open("/")
        await user.should_see("Overview")
        await user.should_see(f"SDK v{idem.__version__}")
        await user.should_see("Local · offline")
        for path, title in (
            ("/text", "Text"),
            ("/address", "Address"),
            ("/similarity", "Similarity"),
            ("/blocking", "Blocking"),
            ("/resolution", "Resolution"),
            ("/catalog", "Catalog"),
        ):
            await user.open(path)
            await user.should_see(title)


async def test_address_run_matches_sdk() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/address")
        user.find(marker="run").click()
        await user.should_see("123 N MAIN ST APT 4B; PHILADELPHIA; PA; 19103")
        await user.should_see("NOT_PERFORMED")


async def test_similarity_reference_values() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/similarity")
        user.find(marker="run").click()
        for value in ("71.43%", "85.71%", "95.24%", "97.14%", "0.00%"):
            await user.should_see(value)
        await user.should_see(
            "Adjacent character transposition detected (OSA distance 1 < Levenshtein 2)."
        )


async def test_errors_are_shown_not_raised() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/opaque-id")
        user.find(marker="id-a").clear().type(" C00123")
        user.find(marker="run").click()
        await user.should_see("customer_id has leading or trailing whitespace")
        await user.open("/canonicalization")
        user.find(marker="canon-a").clear().type("{not json")
        user.find(marker="run").click()
        await user.should_see("$: invalid JSON at line 1, column 2")


async def test_planned_capabilities_labelled_and_catalog() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/catalog")
        table = user.find(marker="catalog-table").elements.pop()
        status = {row["name"]: row["status"] for row in table.rows}
        assert status["Jaro–Winkler"] == "implemented"
        assert (
            status["Fellegi–Sunter posterior (explicit parameters, JSON artifacts)"]
            == "implemented"
        )
        assert status["Bayesian record linkage"] == "planned"


async def test_linkage_pages_run() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/blocking")
        user.find(marker="run").click()
        await user.should_see("Reduction ratio")
        await user.open("/matching")
        user.find(marker="run").click()
        await user.should_see("Precision @ accept")
        await user.open("/resolution")
        await user.should_see("Clusters (size ≥ 2)")


async def test_session_isolation() -> None:
    async with user_simulation(root=root) as first:
        await first.open("/opaque-id")
        first.find(marker="id-a").clear().type("SESSION-ONE-ID")
        await first.should_see("SESSION-ONE-ID")
    async with user_simulation(root=root) as second:
        await second.open("/opaque-id")
        await second.should_not_see("SESSION-ONE-ID")


async def test_theme_toggle_present() -> None:
    async with user_simulation(root=root) as user:
        await user.open("/")
        user.find(marker="theme-toggle").click()
        assert user.find(ui.dark_mode).elements
