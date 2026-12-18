"""Comparison levels and vectors (0.4): ordering, missing semantics, validation, fingerprints."""

from __future__ import annotations

import pytest

from idem.comparison import (
    MISSING_LEVEL,
    AtLeast,
    Between,
    Comparator,
    ComparisonSpec,
    Custom,
    CustomFunction,
    Exact,
    Level,
)
from idem.contracts.linkage import Record, RecordKey
from idem.errors import ConfigurationError


def name_spec(**overrides: object) -> ComparisonSpec:
    kwargs: dict[str, object] = {
        "name": "name",
        "levels": (
            Level("exact", Exact()),
            Level("near", AtLeast(0.92)),
            Level("similar", AtLeast(0.82)),
            Level("other", None),
        ),
        "algorithm": "similarity.jaro_winkler",
    }
    kwargs.update(overrides)
    return ComparisonSpec(**kwargs)  # type: ignore[arg-type]


def rec(source: str, rid: str, **fields: str | None) -> Record:
    return Record(RecordKey(source, rid), fields)


def test_levels_are_first_match_wins_and_fallback_is_exhaustive() -> None:
    spec = name_spec()
    assert spec.level_of("ACME CORP", "acme corp")[0] == "exact"  # casefold equal
    level, value = spec.level_of("Acme Corp", "ACME CORPORATION")
    assert level in {"near", "similar"}
    assert value is not None and 0.82 <= value < 1.0
    assert spec.level_of("Zebra", "Quantum")[0] == "other"


def test_missing_is_explicit_not_disagreement() -> None:
    c = Comparator([name_spec()])
    vec = c.compare_pair(rec("a", "1", name="Acme"), rec("b", "2", name=None))
    assert vec.levels == (MISSING_LEVEL,)
    blank = c.compare_pair(rec("a", "1", name="Acme"), rec("b", "3", name="   "))
    assert blank.levels == (MISSING_LEVEL,)


def test_similarity_evidence_only_when_requested() -> None:
    c = Comparator([name_spec()])
    left, right = rec("a", "1", name="Acme Corp"), rec("b", "2", name="Acme Corporation")
    plain = c.compare_pair(left, right)
    assert plain.similarities is None
    detailed = c.compare_pair(left, right, include_similarity=True)
    assert detailed.similarities is not None and 0.0 <= detailed.similarities[0] <= 1.0


@pytest.mark.parametrize(
    "levels",
    [
        (Level("exact", Exact()),),  # too few levels
        (Level("a", AtLeast(0.9)), Level("b", AtLeast(0.95)), Level("c", None)),  # not descending
        (Level("a", AtLeast(0.9)), Level("b", AtLeast(0.9)), Level("c", None)),  # equal
        (Level("a", AtLeast(0.9)), Level("b", None), Level("c", AtLeast(0.5))),  # fallback mid
        (Level("a", AtLeast(0.9)), Level("b", AtLeast(0.5))),  # no fallback
        (Level("a", None), Level("a", None)),  # duplicate ids
    ],
)
def test_invalid_level_orders_are_rejected(levels: tuple[Level, ...]) -> None:
    with pytest.raises(ConfigurationError):
        ComparisonSpec(name="name", levels=levels, algorithm="similarity.jaro_winkler")


def test_reserved_missing_level_id_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="reserved"):
        Level("missing", None)


def test_thresholds_and_ranges_are_validated() -> None:
    with pytest.raises(ConfigurationError):
        AtLeast(0.0)
    with pytest.raises(ConfigurationError):
        AtLeast(float("nan"))
    with pytest.raises(ConfigurationError):
        Between(3, 2)
    with pytest.raises(ConfigurationError):
        Between(0, None)
    with pytest.raises(ConfigurationError):
        Level("Bad-Id", None)


def test_distance_algorithm_supports_between_only() -> None:
    dist = ComparisonSpec(
        name="street",
        levels=(
            Level("same", Between(0, 1)),
            Level("close", Between(1, 3)),
            Level("far", None),
        ),
        algorithm="distance.levenshtein",
    )
    level, value = dist.level_of("MAIN ST", "MAIN STR")
    assert value == 1.0 and level == "close"  # one edit: distance 1 falls in [1, 3)
    with pytest.raises(ConfigurationError):
        ComparisonSpec(
            name="street",
            levels=(Level("x", AtLeast(0.5)), Level("y", None)),
            algorithm="distance.levenshtein",
        )


def test_unknown_or_fitted_algorithms_are_refused() -> None:
    with pytest.raises(ConfigurationError):
        ComparisonSpec(
            name="name", levels=(Level("a", None), Level("b", None)), algorithm="similarity.nope"
        )
    with pytest.raises(ConfigurationError):
        ComparisonSpec(
            name="name",
            levels=(Level("a", AtLeast(0.5)), Level("b", None)),
            algorithm="similarity.tfidf_cosine",
        )


def test_algorithm_output_contract_is_enforced() -> None:
    bad = CustomFunction("broken", "1.0.0", lambda a, b: 1.5)
    spec = ComparisonSpec(
        name="name", levels=(Level("a", AtLeast(0.5)), Level("b", None)), algorithm=bad
    )
    with pytest.raises(ConfigurationError, match="outside"):
        spec.level_of("x", "y")


def test_custom_predicate_and_function_work_in_memory() -> None:
    spec = ComparisonSpec(
        name="name",
        levels=(
            Level("initials", Custom("initials", lambda a, b, v: a[:1] == b[:1])),
            Level("other", None),
        ),
        algorithm=CustomFunction(
            "first_char", "1.0.0", lambda a, b: 1.0 if a[:1] == b[:1] else 0.0
        ),
    )
    assert spec.level_of("Alice", "Anna")[0] == "initials"
    assert spec.level_of("Alice", "Bob")[0] == "other"


def test_fingerprint_changes_with_configuration_and_is_stable() -> None:
    a = Comparator([name_spec()])
    b = Comparator([name_spec()])
    assert a.fingerprint == b.fingerprint
    changed = Comparator([name_spec(levels=(Level("exact", Exact()), Level("other", None)))])
    assert changed.fingerprint != a.fingerprint
    different_params = Comparator(
        [name_spec(algorithm="similarity.jaro_winkler", params={"prefix_weight": 0.2})]
    )
    assert different_params.fingerprint != a.fingerprint


def test_description_round_trip_rebuilds_identical_spec() -> None:
    spec = name_spec(params={"prefix_weight": 0.1})
    rebuilt = ComparisonSpec.from_description(spec.describe())
    assert rebuilt.describe() == spec.describe()
    assert Comparator([rebuilt]).fingerprint == Comparator([spec]).fingerprint


def test_custom_items_must_be_supplied_when_rebuilding() -> None:
    fn = CustomFunction("first_char", "1.0.0", lambda a, b: 1.0 if a[:1] == b[:1] else 0.0)
    spec = ComparisonSpec(
        name="name",
        levels=(Level("initials", Custom("initials", lambda a, b, v: v == 1.0)), Level("o", None)),
        algorithm=fn,
    )
    with pytest.raises(ConfigurationError, match="must be supplied"):
        ComparisonSpec.from_description(spec.describe())
    rebuilt = ComparisonSpec.from_description(
        spec.describe(),
        functions={"first_char": fn},
        predicates={"initials": lambda a, b, v: v == 1.0},
    )
    assert rebuilt.describe()["algorithm"] == spec.describe()["algorithm"]


def test_comparator_streams_candidates_and_flags_unknown_records() -> None:
    from idem.contracts.linkage import CandidatePair

    c = Comparator([name_spec()])
    records = {
        RecordKey("a", "1"): rec("a", "1", name="Acme"),
        RecordKey("b", "2"): rec("b", "2", name="Acme"),
    }
    pairs = [CandidatePair(RecordKey("a", "1"), RecordKey("b", "2"))]
    vectors = list(c.compare(pairs, records))
    assert len(vectors) == 1 and vectors[0].levels == ("exact",)
    with pytest.raises(ConfigurationError, match="unknown record"):
        list(c.compare([CandidatePair(RecordKey("a", "1"), RecordKey("b", "9"))], records))


def test_vectors_never_expose_raw_values_in_repr() -> None:
    c = Comparator([name_spec()])
    vec = c.compare_pair(rec("a", "1", name="Zyxwvut Synthetic"), rec("b", "2", name="Zyxwvut"))
    assert "Zyxwvut" not in repr(vec)
