"""Privacy and offline guarantees."""

from __future__ import annotations

import ast
import logging
import socket
from pathlib import Path

import pytest

import idem
from idem import EntityPreparer, PreparationPolicy, Tokenizer
from idem.contracts import EntityRecord
from idem.errors import CanonicalizationError, MappingError
from idem.identity import TokenType
from idem.mapping import AttributeMapping
from tests.conftest import TEST_KEY, us

SRC = Path(idem.__file__).parent
SECRET_NAME = "Zyxwvut Synthetic Holdings"
SECRET_LINE = "4321 Qwertyuiop Lane"
FORBIDDEN_IMPORTS = {
    "socket",
    "ssl",
    "http",
    "urllib",
    "requests",
    "httpx",
    "aiohttp",
    "ftplib",
    "smtplib",
    "pyspark",
    "databricks",
    "pandas",
    "numpy",
    "boto3",
    "botocore",
    "google",
    "azure",
    "subprocess",
    "logging",
    "pickle",
    "random",
}


def _core_files() -> list[Path]:
    """Core SDK sources. ``idem.web`` is an optional consumer with its own dependencies."""
    return [p for p in SRC.rglob("*.py") if "web" not in p.relative_to(SRC).parts]


def _imports() -> set[str]:
    names: set[str] = set()
    for path in _core_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split(".")[0])
    return names


def test_core_has_no_network_compute_or_logging_imports() -> None:
    assert not (_imports() & FORBIDDEN_IMPORTS)


def test_core_never_imports_web_layer() -> None:
    import subprocess
    import sys as _sys

    for path in _core_files():
        assert "idem.web" not in path.read_text(encoding="utf-8"), path
    code = (
        "import idem, idem.similarity, idem.blocking, idem.matching, idem.resolution, idem.algorithms, sys; "
        "assert 'nicegui' not in sys.modules and 'idem.web' not in sys.modules and 'plotly' not in sys.modules"
    )
    subprocess.run([_sys.executable, "-c", code], check=True)  # noqa: S603


def test_core_imports_only_stdlib_and_idem() -> None:
    import sys

    allowed = set(sys.stdlib_module_names) | {"idem"}
    assert _imports() <= allowed


def _record() -> EntityRecord:
    return EntityRecord(
        address=us(SECRET_LINE),
        organization_name=SECRET_NAME,
        source_namespace="fedex.shipper",
        source_record_id="SECRETID42",
        correlation_id="corr",
    )


def test_full_flow_with_network_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    def deny(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="dnb.phase2")
    policy = PreparationPolicy(tokens=frozenset(TokenType) - {TokenType.CUSTOMER})
    result = EntityPreparer(tokenizer=tok, policy=policy).prepare(_record())
    assert len(result.tokens) == 3
    tok.customer("C1")


def test_repr_never_contains_raw_values() -> None:
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="dnb.phase2")
    policy = PreparationPolicy(tokens=frozenset(TokenType) - {TokenType.CUSTOMER})
    preparer = EntityPreparer(tokenizer=tok, policy=policy)
    record = _record()
    result = preparer.prepare(record)
    assert result.address is not None and result.address.standardized is not None
    texts = [
        repr(record),
        repr(record.address),
        repr(result),
        repr(result.address),
        repr(result.address.standardized),
        repr(result.organization_name),
        repr(preparer),
        repr(tok),
        str(result.issues),
        str(result.address.issues),
    ]
    for text in texts:
        for secret in (
            SECRET_NAME,
            SECRET_NAME.upper(),
            "QWERTYUIOP",
            "Qwertyuiop",
            "SECRETID42",
            TEST_KEY.hex(),
        ):
            assert secret not in text, (secret, text)


def test_exceptions_never_contain_raw_values() -> None:
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="ns")
    with pytest.raises(CanonicalizationError) as info:
        tok.customer(" SECRETID42")
    assert "SECRETID42" not in str(info.value)
    with pytest.raises(MappingError) as minfo:
        AttributeMapping(locality="city").map({"city": 1234567})
    assert "1234567" not in str(minfo.value)


def test_no_log_records_emitted(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    tok = Tokenizer(key=TEST_KEY, key_version="1", namespace="dnb.phase2")
    EntityPreparer(
        tokenizer=tok, policy=PreparationPolicy(tokens=frozenset({TokenType.ADDRESS}))
    ).prepare(_record())
    assert caplog.records == []


def test_rule_data_is_packaged() -> None:
    rules = SRC / "address" / "providers" / "us" / "rules"
    for name in (
        "manifest.json",
        "states.json",
        "directionals.json",
        "street_suffixes.json",
        "unit_designators.json",
    ):
        assert (rules / name).is_file()
    assert (SRC / "py.typed").is_file()
