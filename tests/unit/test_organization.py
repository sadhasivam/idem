from __future__ import annotations

import pytest

from idem.contracts import OperationStatus
from idem.errors import ConfigurationError, InputTypeError
from idem.organization import (
    LegalSuffixPolicy,
    OrganizationNamePolicy,
    OrganizationNormalizer,
    normalize_organization_name,
)

ABBREVIATE = OrganizationNamePolicy(legal_suffix=LegalSuffixPolicy.ABBREVIATE_US)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Acme   Widgets, Inc. ", "ACME WIDGETS INC"),
        ("A.B.C. Logistics", "ABC LOGISTICS"),
        ("Johnson & Johnson", "JOHNSON & JOHNSON"),
        ("Johnson and Johnson", "JOHNSON AND JOHNSON"),
        ("Yahoo.com Services", "YAHOO.COM SERVICES"),
        ("O'Brien-Smith Ltd.", "O'BRIEN-SMITH LTD"),
        ("Café Ñandú", "CAFÉ ÑANDÚ"),
        ("Acme Corporation", "ACME CORPORATION"),
        ("The Acme Company", "THE ACME COMPANY"),
    ],
)
def test_default_is_conservative(raw: str, expected: str) -> None:
    result = normalize_organization_name(raw)
    assert result.status is OperationStatus.SUCCESS
    assert result.value == expected
    assert result.policy == "org-1/preserve"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Acme Corporation", "ACME CORP"),
        ("Acme Incorporated", "ACME INC"),
        ("Acme Limited Liability Company", "ACME LLC"),
        ("Acme L.L.C.", "ACME LLC"),
        ("Acme Company", "ACME CO"),
        ("Company", "COMPANY"),
        ("Corporation Service Partners", "CORPORATION SERVICE PARTNERS"),
    ],
)
def test_legal_suffix_opt_in_trailing_only(raw: str, expected: str) -> None:
    assert normalize_organization_name(raw, ABBREVIATE).value == expected


def test_identity_terms_not_removed() -> None:
    assert normalize_organization_name("Acme Holdings Group Inc").value == "ACME HOLDINGS GROUP INC"


def test_nfd_input_normalized() -> None:
    result = normalize_organization_name("Café")
    assert result.value == "CAFÉ"
    assert "SANITIZE.UNICODE_NORMALIZED" in result.rule_ids


def test_empty_and_too_long() -> None:
    assert normalize_organization_name(" .,  ").status is OperationStatus.FAILED
    assert normalize_organization_name(" .,  ").rule_ids[-1] == "ORG.EMPTY"
    long = normalize_organization_name("A" * 300)
    assert long.status is OperationStatus.FAILED and long.rule_ids == ("ORG.TOO_LONG",)


def test_type_and_policy_errors() -> None:
    with pytest.raises(InputTypeError):
        normalize_organization_name(123)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        OrganizationNamePolicy(legal_suffix="abbreviate_us")  # type: ignore[arg-type]


def test_configured_object_equivalent() -> None:
    normalizer = OrganizationNormalizer(ABBREVIATE)
    assert normalizer.normalize("Acme Corporation") == normalize_organization_name(
        "Acme Corporation", ABBREVIATE
    )
