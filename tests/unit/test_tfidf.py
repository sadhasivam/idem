"""TF-IDF cosine (0.4): tokenizer, idf formula, OOV and empty semantics, artifacts, registry."""

from __future__ import annotations

import math

import pytest

from idem import algorithms
from idem.comparison import AtLeast, Comparator, ComparisonSpec, Level
from idem.contracts.linkage import Record, RecordKey
from idem.errors import ConfigurationError
from idem.similarity import TfidfModel
from idem.similarity.tfidf import tokenize

CORPUS = [
    "ACME WIDGETS CORP",
    "ACME GADGETS LLC",
    "GLOBEX CORPORATION",
    "INITECH",
]


@pytest.fixture(scope="module")
def model() -> TfidfModel:
    return TfidfModel.fit(CORPUS)


def test_tokenizer_casefolds_splits_punctuation_and_keeps_digits() -> None:
    assert tokenize("O'Brien & Sons, Inc.") == ("o", "brien", "sons", "inc")
    assert tokenize("  Suite 4B / 12-14  ") == ("suite", "4b", "12", "14")
    assert tokenize("Straße") == ("strasse",)  # full casefold
    assert tokenize("") == ()
    with pytest.raises(TypeError):
        tokenize(None)  # type: ignore[arg-type]


def test_idf_follows_documented_formula(model: TfidfModel) -> None:
    n = len(CORPUS)  # 4
    # "acme" appears in 2 documents: idf = ln((1+4)/(1+2)) + 1
    assert model.idf("acme") == pytest.approx(math.log(5 / 3) + 1)
    # OOV under the default max_idf policy: df = 0
    assert model.idf("zzz") == pytest.approx(math.log((1 + n) / 1) + 1)
    assert model.documents == 4 and model.vocabulary_size == 8


def test_cosine_identity_symmetry_range_and_disjoint(model: TfidfModel) -> None:
    assert model.cosine("ACME WIDGETS", "acme widgets") == pytest.approx(1.0)
    assert model.cosine("ACME WIDGETS CORP", "GLOBEX CORPORATION") < 1.0
    a, b = "ACME WIDGETS", "ACME GADGETS LLC"
    assert model.cosine(a, b) == pytest.approx(model.cosine(b, a))
    for x, y in [("acme", "acme llc"), ("x y", "y z"), ("qq", "rr")]:
        assert 0.0 <= model.cosine(x, y) <= 1.0
    assert model.cosine("GLOBEX", "ACME") == 0.0  # no shared token
    assert model.cosine("ACME", "ACME") == pytest.approx(1.0)


def test_cosine_matches_hand_computation(model: TfidfModel) -> None:
    # Two-token strings sharing "acme"; compute by hand from the documented idf.
    idf_acme = math.log(5 / 3) + 1
    idf_widgets = math.log(5 / 2) + 1  # df("widgets") = 1 -> ln(5/2)+1
    idf_gadgets = math.log(5 / 2) + 1
    left = {"acme": idf_acme, "widgets": idf_widgets}
    right = {"acme": idf_acme, "gadgets": idf_gadgets}

    def norm(vector: dict[str, float]) -> float:
        return math.sqrt(sum(x * x for x in vector.values()))

    expected = idf_acme**2 / (norm(left) * norm(right))
    assert model.cosine("acme widgets", "acme gadgets") == pytest.approx(expected)


def test_empty_and_unknown_inputs_score_zero(model: TfidfModel) -> None:
    assert model.cosine("", "") == 0.0
    assert model.cosine("!!!", "ACME") == 0.0  # punctuation only -> empty vector
    assert model.vector("") == {}


def test_oov_policies_change_scores_and_fingerprint() -> None:
    corpus = CORPUS
    max_idf = TfidfModel.fit(corpus, oov="max_idf")
    ignore = TfidfModel.fit(corpus, oov="ignore")
    assert ignore.idf("zzz") is None
    assert max_idf.fingerprint != ignore.fingerprint
    # Unseen tokens are ignored: the only shared word is out of vocabulary.
    assert ignore.cosine("zzz acme", "zzz") == 0.0
    assert max_idf.cosine("zzz acme", "zzz") > 0.0


def test_sublinear_tf_changes_weights() -> None:
    plain = TfidfModel.fit(["a a a b", "b c"])
    sub = TfidfModel.fit(["a a a b", "b c"], sublinear_tf=True)
    assert plain.vector("a a a b") != sub.vector("a a a b")
    assert plain.fingerprint != sub.fingerprint


def test_fit_and_construction_validation() -> None:
    with pytest.raises(ConfigurationError):
        TfidfModel.fit([])
    with pytest.raises(ConfigurationError):
        TfidfModel(documents=0, document_frequency={})
    with pytest.raises(ConfigurationError):
        TfidfModel(documents=2, document_frequency={"a": 3})
    with pytest.raises(ConfigurationError):
        TfidfModel(documents=2, document_frequency={"a": 1}, oov="hash")  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        TfidfModel(documents=2, document_frequency={"": 1})


def test_model_is_immutable(model: TfidfModel) -> None:
    with pytest.raises(AttributeError):
        model.foo = 1  # type: ignore[attr-defined]


def test_artifact_round_trip_and_tamper_detection(model: TfidfModel) -> None:
    data = model.to_dict(include_vocabulary=True)
    again = TfidfModel.from_dict(data)
    assert again.fingerprint == model.fingerprint
    assert again.cosine("acme widgets", "acme gadgets") == model.cosine(
        "acme widgets", "acme gadgets"
    )
    summary = model.to_dict(include_vocabulary=False)
    assert "document_frequency" not in summary
    with pytest.raises(ConfigurationError, match="no vocabulary"):
        TfidfModel.from_dict(summary)
    tampered = dict(data)
    tampered["documents"] = 99
    with pytest.raises(ConfigurationError):
        TfidfModel.from_dict(tampered)


def test_fitted_model_plugs_into_comparisons(model: TfidfModel) -> None:
    spec = ComparisonSpec(
        "name",
        (Level("near", AtLeast(0.5)), Level("other", None)),
        model.as_comparison_function(),
    )
    comparator = Comparator([spec])
    left = Record(RecordKey("a", "1"), {"name": "ACME WIDGETS CORP"})
    right = Record(RecordKey("b", "1"), {"name": "ACME WIDGETS"})
    vector = comparator.compare_pair(left, right, include_similarity=True)
    assert vector.levels == ("near",)
    assert vector.similarities is not None and 0.5 <= vector.similarities[0] <= 1.0
    other = TfidfModel.fit(["unrelated corpus"])
    assert (
        Comparator(
            [
                ComparisonSpec(
                    "name",
                    (Level("near", AtLeast(0.5)), Level("other", None)),
                    other.as_comparison_function(),
                )
            ]
        ).fingerprint
        != comparator.fingerprint
    )


def test_registry_lists_fitted_metadata_but_cannot_execute_it() -> None:
    spec = algorithms.describe("tfidf_cosine")
    assert spec.fitted and not spec.is_pairwise_similarity
    assert spec.function is None
    with pytest.raises(ConfigurationError, match="fitted model"):
        algorithms.create("tfidf_cosine")
    assert spec in algorithms.list(category="similarity")
