"""IDEM Lab adapters: displayed values must equal direct SDK calls. No UI dependency needed."""

from __future__ import annotations

import threading

import pytest

from idem import AddressProcessor, Tokenizer, algorithms
from idem import similarity as sim
from idem.contracts import Address
from idem.identity import address_payload
from idem.organization import normalize_organization_name
from idem.web import adapters as A
from idem.web import adapters_algorithms as AA
from idem.web import adapters_linkage as AL
from tests.conftest import TEST_KEY


def test_address_view_equals_sdk() -> None:
    address = Address(
        address_lines=("123 North Main Street, Apartment 4B",),
        locality="Philadelphia",
        administrative_area="PA",
        postal_code="19103",
        country_code="US",
    )
    view = A.run_address(address)
    direct = AddressProcessor().validate(address)
    assert view["result"] == direct
    assert view["canonical"]["text"] == address_payload(A.LAB_NAMESPACE, direct).to_bytes().decode()
    assert {
        "component": "pre_directional",
        "value": "N",
        "source": "parsed",
        "id": "c:pre_directional",
    } in view["components"]


def test_address_not_canonicalizable_reason() -> None:
    view = A.run_address(
        Address(
            address_lines=("RR 2 Box 1",),
            locality="X",
            administrative_area="IA",
            postal_code="50010",
            country_code="US",
        )
    )
    assert view["canonical"] is None and "SUCCESS and VALID" in view["canonical_reason"]


def test_build_address_blank_is_absent() -> None:
    a = A.build_address(
        {"address_lines": "1 Main St\n\nApt 4", "locality": "", "country_code": "US"}, "lines"
    )
    assert a.address_lines == ("1 Main St", "Apt 4") and a.locality is None


def test_text_pipeline_uses_sdk() -> None:
    stages = A.run_text_pipeline(
        "Café  ﬁ", [("nfc", ""), ("nfkc", ""), ("whitespace", ""), ("tokenize", "")]
    )
    assert stages[0].output == "Café  ﬁ"
    assert stages[1].level == "lossy" and stages[1].output == "Café  fi"
    assert stages[-1].tokens == ("Café", "fi")
    with pytest.raises(ValueError, match="last step"):
        A.run_text_pipeline("x", [("tokenize", ""), ("nfc", "")])
    with pytest.raises(ValueError, match="exceeds"):
        A.run_text_pipeline("x" * (A.MAX_TEXT_CHARS + 1), [])


def test_organization_equals_sdk() -> None:
    view = A.run_organization("Acme Corporation", "abbreviate_us")
    assert view["result"] == normalize_organization_name(
        "Acme Corporation", A.OrganizationNamePolicy(legal_suffix=A.LegalSuffixPolicy.ABBREVIATE_US)
    )
    assert view["suffix_abbreviated"]


@pytest.mark.parametrize(
    ("text", "field"),
    [
        ("{", "$"),
        ("[]", "$"),
        ('{"token_type": "nope"}', "token_type"),
        ('{"token_type": "customer", "namespace": "ns"}', "customer_id"),
        ('{"token_type": "customer", "namespace": "ns", "customer_id": " x"}', "customer_id"),
        ('{"token_type": "customer", "namespace": "Bad NS", "customer_id": "x"}', "namespace"),
        ('{"token_type": "customer", "namespace": "ns", "customer_id": 5}', "customer_id"),
        ('{"token_type": "customer", "namespace": "ns", "customer_id": "x", "extra": 1}', "extra"),
        (
            '{"token_type": "address", "namespace": "ns", "address": {"country_code": "FR", "address_lines": ["1 Rue"]}}',
            "address",
        ),
    ],
)
def test_canonical_field_errors(text: str, field: str) -> None:
    view, errors = A.parse_canonical_input(text)
    assert view is None and errors[0].field == field


def test_canonical_missing_equals_null() -> None:
    base = (
        '{"token_type": "address", "namespace": "ns", "address": {"address_lines": ["1 Main St"], "locality": "X", '
        '"administrative_area": "PA", "postal_code": "19103", "country_code": "US"%s}}'
    )
    a, _ = A.parse_canonical_input(base % "")
    b, _ = A.parse_canonical_input(base % ', "sub_premise": null')
    assert a is not None and b is not None and A.compare_payloads(a, b)["equal"]


def test_opaque_token_equals_sdk_and_errors() -> None:
    view = A.opaque_token(TEST_KEY, "stripe.customer", "customer", "C00123")
    assert (
        view["value"]
        == Tokenizer(key=TEST_KEY, key_version="x", namespace="stripe.customer")
        .customer("C00123")
        .value
    )
    assert view["value"] == "yAr08Bxtouyz" and view["length"] == 12
    assert "error" in A.opaque_token(TEST_KEY, "stripe.customer", "customer", " C1")
    assert "Key policy" in A.opaque_token(b"short", "ns", "customer", "C1")["error"]


def test_snippets_never_contain_keys_or_identifiers() -> None:
    snippet = A.opaque_snippet("customer", "stripe.customer")
    assert TEST_KEY.hex() not in snippet and "C00123" not in snippet and "<customer-id>" in snippet
    addr = Address(address_lines=("4321 Secret Lane",), locality="Hidden", country_code="US")
    assert "Secret" not in A.address_snippet(addr, include_values=False)
    assert "Secret" in A.address_snippet(addr, include_values=True)


def test_html_escaping_and_csv_formula_protection() -> None:
    html = A.diff_html(A.char_diff("", "<script>alert(1)</script>"))
    assert "<script" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    mixed = A.diff_html(A.char_diff("<img src=x onerror=1>", "<b>"))
    assert "<img" not in mixed and "<b>" not in mixed
    csv_text = A.rows_to_csv(
        ["a"], [{"a": "=HYPERLINK(1)"}, {"a": "+1"}, {"a": "-2"}, {"a": "@x"}, {"a": "ok"}]
    )
    assert csv_text.splitlines()[1:] == ["'=HYPERLINK(1)", "'+1", "'-2", "'@x", "ok"]


def test_similarity_rows_equal_direct_calls() -> None:
    out = AA.run_similarity(
        "WALMART",
        "WALMATR",
        [("similarity.jaro_winkler", {}), ("distance.levenshtein", {}), ("distance.hamming", {})],
        "none",
    )
    rows = {r["id"]: r for r in out["rows"]}
    assert rows["similarity.jaro_winkler"]["raw"] == sim.jaro_winkler("WALMART", "WALMATR")
    assert rows["distance.levenshtein"]["raw"] == 2
    assert rows["distance.levenshtein"]["similarity"] == sim.levenshtein_similarity(
        "WALMART", "WALMATR"
    )
    assert rows["distance.hamming"]["raw"] == 2
    assert any("transposition" in n for n in out["evidence"])
    bad = AA.run_similarity("ab", "abc", [("distance.hamming", {})], "none")
    assert bad["rows"][0]["error"]


def test_similarity_params_and_normalization() -> None:
    out = AA.run_similarity("Société", "SOCIETE", [("similarity.exact", {})], "casefold_fold")
    assert out["rows"][0]["raw"] == 1.0
    p = AA.coerce_params(algorithms.describe("ngram"), {"n": 3.0, "pad": False})
    assert p == {"n": 3, "pad": False}
    with pytest.raises(ValueError, match="limited"):
        AA.run_similarity("x" * 501, "y", [], "none")


def test_phonetics_rows() -> None:
    out = AA.run_phonetics("Robert", "Rupert", [("phonetic.soundex", {})])
    assert out["rows"][0]["code_a"] == "R163" and out["rows"][0]["equal"] == "yes"
    assert any(
        "Non-ASCII" in n
        for n in AA.run_phonetics("Müller", "Muller", [("phonetic.soundex", {})])["notes"]
    )


def test_blocking_and_matching_against_fixtures() -> None:
    r = AL.run_blocking(AL.DEFAULT_RULES, AL.default_mapping(), AL.default_mapping())
    s = r["stats"]
    assert s.total_possible_pairs == 40 * 55 and 0 < s.unique_candidates < s.total_possible_pairs
    assert r["recall"] == 1.0 and r["evaluation"].missed == 0 and r["missed_rows"] == []
    narrow = AL.run_blocking(AL.DEFAULT_RULES[:1], AL.default_mapping(), AL.default_mapping())
    ev = narrow["evaluation"]
    assert ev.missed == len(narrow["missed_rows"]) > 0
    assert ev.found + ev.missed == ev.labelled_pairs == 33
    assert all(row["why"] for row in narrow["missed_rows"])
    m = AL.run_matching(
        AL.DEFAULT_COMPARISONS,
        missing_policy="renormalize",
        min_weight_fraction=0.5,
        rule_specs=AL.DEFAULT_RULES,
        accept=0.9,
        review=0.75,
    )
    assert m["candidates"] == s.unique_candidates
    rv = m["review"]
    assert (
        rv.fingerprint == AL.build_matcher(AL.DEFAULT_COMPARISONS, "renormalize", 0.5).fingerprint
    )
    assert rv.labelled_pairs == 33 and rv.missed_by_blocking == 0
    assert [r["id"] for r in m["review_policy_rows"]] == ["renormalize", "penalize", "abstain"]
    assert [r["field"] for r in m["review_field_rows"]] == [
        c["field"] for c in AL.DEFAULT_COMPARISONS
    ]
    assert all(sp.config_fingerprint == rv.fingerprint for sp in m["scores"])
    assert m["confusion"].precision is not None and 0 < m["confusion"].recall <= 1
    with pytest.raises(Exception, match="weight"):
        AL.run_matching(
            [{"field": "name", "algorithm": "similarity.jaro", "weight": 0}],
            missing_policy="renormalize",
            min_weight_fraction=0.5,
            rule_specs=AL.DEFAULT_RULES,
            accept=0.9,
            review=0.75,
        )


def test_resolution_and_pair_parsing() -> None:
    m = AL.run_matching(
        AL.DEFAULT_COMPARISONS,
        missing_policy="renormalize",
        min_weight_fraction=0.5,
        rule_specs=AL.DEFAULT_RULES,
        accept=0.9,
        review=0.75,
    )
    r = AL.run_resolution(
        m["scores"], m["nodes"], m["records"], method="single_linkage", threshold=0.9, review=0.75
    )
    assert r["clusters"] and len(r["graph"]["nodes"]) <= AL.MAX_GRAPH_NODES
    with pytest.raises(Exception, match="unknown"):
        AL.parse_pairs("C0001, NOPE", m["nodes"])
    first = r["clusters"][0]["members"].split(", ")
    blocked = AL.run_resolution(
        m["scores"],
        m["nodes"],
        m["records"],
        method="single_linkage",
        threshold=0.9,
        review=0.75,
        cannot_link=f"{first[0]}, {first[1]}",
    )
    assert (
        blocked["resolution"]
        .cluster_of(next(k for k in m["nodes"] if k.record_id == first[0]))
        .size
        == 1
    )
    assert blocked["conflict_rows"] == []
    flagged = AL.run_resolution(
        m["scores"],
        m["nodes"],
        m["records"],
        method="connected_components",
        threshold=0.9,
        review=0.75,
        cannot_link=f"{first[0]}, {first[1]}",
    )
    rows = flagged["conflict_rows"]
    assert len(rows) == 1 and {rows[0]["a"], rows[0]["b"]} == {first[0], first[1]}
    assert rows[0]["constraint"] == "cannot_link[0]"
    assert all(first[0] not in msg for msg in flagged["resolution"].conflicts)


def test_capabilities_reflect_registry() -> None:
    caps = A.capabilities()
    implemented = {c.api for c in caps if c.status == "implemented"}
    assert all(f"idem.algorithms: {s.id}" in implemented for s in algorithms.list())
    assert not any(c.name == "Jaro–Winkler" and c.status == "planned" for c in caps)


def test_benchmark_bounds_and_cancel() -> None:
    with pytest.raises(ValueError, match="records"):
        A.BenchmarkConfig(("address.validate",), records=5).validate()
    with pytest.raises(ValueError, match="unknown"):
        A.BenchmarkConfig(("nope",)).validate()
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(A.BenchmarkCancelled):
        A.run_benchmark(
            A.BenchmarkConfig(("identity.customer",), records=10, repetitions=1),
            lambda p, m: None,
            cancel,
        )
    rows = A.benchmark_rows(
        A.run_benchmark(
            A.BenchmarkConfig(("identity.customer",), records=50, repetitions=1),
            lambda p, m: None,
            threading.Event(),
        )
    )
    assert rows[0]["records"] == 50 and rows[0]["throughput"] > 0
