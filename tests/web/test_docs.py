"""Developer docs page: catalog, path safety, link rewriting, rendering."""

from __future__ import annotations

import pytest

from idem.web import docs_catalog as D


def test_catalog_lists_docs_grouped() -> None:
    entries = D.list_docs()
    paths = {e.path for e in entries}
    assert {
        "architecture.md",
        "token-spec.md",
        "adr/0005-opaque-token-design.md",
        "web.md",
    } <= paths
    assert entries[0].path == D.DEFAULT_DOC
    assert all(e.group in D.GROUP_ORDER for e in entries)
    assert next(e for e in entries if e.path.startswith("adr/")).group == "Decisions"
    assert not any("screenshot" in p for p in paths)
    assert "`" not in next(e for e in entries if e.path == "web.md").title


@pytest.mark.parametrize(
    "bad", ["../pyproject.toml", "/etc/passwd", "adr/../../README.md", "nope.md", ""]
)
def test_read_doc_rejects_unknown_paths(bad: str) -> None:
    with pytest.raises(KeyError):
        D.read_doc(bad)


def test_read_doc() -> None:
    assert D.read_doc("architecture.md").startswith("# IDEM architecture")


def test_rewrite_links() -> None:
    known = {"architecture.md", "adr/0005-opaque-token-design.md", "token-spec.md"}
    md = "[a](adr/0005-opaque-token-design.md#x) [b](https://h/x.md) [c](missing.md) [d](../docs/token-spec.md)"
    out = D.rewrite_links(md, "architecture.md", known)
    assert "](/docs?doc=adr/0005-opaque-token-design.md#x)" in out
    assert "](https://h/x.md)" in out and "](missing.md)" in out
    assert "](/docs?doc=token-spec.md)" in out
    assert "](/docs?doc=architecture.md)" in D.rewrite_links(
        "[up](../architecture.md)", "adr/0001-x.md", known
    )


def test_docs_page_renders() -> None:
    pytest.importorskip("nicegui")
    pytest.importorskip("pytest_asyncio")
    import asyncio

    from nicegui import ui
    from nicegui.testing.user_simulation import user_simulation

    from idem.web.app import root

    async def scenario() -> None:
        async with user_simulation(root=root) as user:
            await user.open("/docs?doc=adr/0005-opaque-token-design.md")
            await user.should_see("Decisions")
            body = user.find(marker="doc-body").elements.pop()
            assert isinstance(body, ui.markdown) and body.content.startswith("# ADR-0005")
            assert "mermaid" in body.extras
            await user.open("/docs?doc=../pyproject.toml")
            body = user.find(marker="doc-body").elements.pop()
            assert body.content.startswith("# IDEM architecture")

    asyncio.run(scenario())
