"""Optional differential check against Splink (development only; MIT-licensed reference).

Both systems get the same comparison levels (exact / other, with missing values neutral), the same
m and u, and the same prior. Splink's ``match_weight`` already includes the prior (it is the
posterior log-odds in bits), so it is compared with IDEM's ``posterior_log2_odds``. Pairs where every
field is missing are excluded: IDEM reports INSUFFICIENT_EVIDENCE there, while Splink returns the
prior alone (a documented difference). Skipped unless ``splink`` and ``pandas`` are installed.

    uv pip install --python <venv> splink==5.0.0 pandas
    <venv>/bin/python -m pytest tests/differential -q
"""

from __future__ import annotations

import math

import pytest

pd = pytest.importorskip("pandas")
splink = pytest.importorskip("splink")

from idem.comparison import Comparator, ComparisonSpec, Exact, Level  # noqa: E402
from idem.contracts.linkage import Record, RecordKey  # noqa: E402
from idem.probabilistic import FellegiSunterModel  # noqa: E402

M = {"name": {"exact": 0.92, "other": 0.08}, "city": {"exact": 0.96, "other": 0.04}}
U = {"name": {"exact": 0.02, "other": 0.98}, "city": {"exact": 0.05, "other": 0.95}}
PRIOR = 0.02


def _frames():  # type: ignore[no-untyped-def]
    left = pd.DataFrame(
        [
            {"unique_id": 1, "name": "acme widgets", "city": "philadelphia"},
            {"unique_id": 2, "name": "globex", "city": "austin"},
            {"unique_id": 3, "name": None, "city": "denver"},
            {"unique_id": 4, "name": "initech", "city": None},
        ]
    )
    right = pd.DataFrame(
        [
            {"unique_id": 11, "name": "acme widgets", "city": "philadelphia"},
            {"unique_id": 12, "name": "acme widgets", "city": "boston"},
            {"unique_id": 13, "name": "globex", "city": "austin"},
            {"unique_id": 14, "name": "stark", "city": "philadelphia"},
            {"unique_id": 15, "name": "initech", "city": None},
            {"unique_id": 16, "name": None, "city": "denver"},
        ]
    )
    return left, right


def _splink_predictions(left, right):  # type: ignore[no-untyped-def]
    from splink import DuckDBAPI, Linker, SettingsCreator

    def field(name: str) -> dict:  # type: ignore[type-arg]
        return {
            "output_column_name": name,
            "comparison_levels": [
                {
                    "sql_condition": f'"{name}_l" IS NULL OR "{name}_r" IS NULL',
                    "is_null_level": True,
                    "label_for_charts": "null",
                },
                {
                    "sql_condition": f'"{name}_l" = "{name}_r"',
                    "label_for_charts": "exact",
                    "m_probability": M[name]["exact"],
                    "u_probability": U[name]["exact"],
                },
                {
                    "sql_condition": "ELSE",
                    "label_for_charts": "other",
                    "m_probability": M[name]["other"],
                    "u_probability": U[name]["other"],
                },
            ],
        }

    settings = SettingsCreator(
        link_type="link_only",
        comparisons=[field("name"), field("city")],
        blocking_rules_to_generate_predictions=["1=1"],
        probability_two_random_records_match=PRIOR,
        retain_intermediate_calculation_columns=False,
    )
    db = DuckDBAPI()
    linker = Linker([db.register(left), db.register(right)], settings)
    return linker.inference.predict(threshold_match_weight=-1000).as_pandas_dataframe()


def _idem_scores(left, right):  # type: ignore[no-untyped-def]
    comparator = Comparator(
        [
            ComparisonSpec(
                "name", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
            ),
            ComparisonSpec(
                "city", (Level("exact", Exact()), Level("other", None)), "similarity.exact"
            ),
        ]
    )
    model = FellegiSunterModel(comparator, m=M, u=U, prior=PRIOR, prior_scope="all_pairs")

    def record(source: str, row) -> Record:  # type: ignore[no-untyped-def]
        values = {
            k: (v if isinstance(v, str) else None)
            for k, v in (("name", row.name), ("city", row.city))
        }
        return Record(RecordKey(source, str(row.unique_id)), values)

    out = {}
    for lrow in left.itertuples():
        for rrow in right.itertuples():
            lr, rr = record("left", lrow), record("right", rrow)
            score = model.score(comparator.compare_pair(lr, rr), (lr, rr))
            out[(int(lrow.unique_id), int(rrow.unique_id))] = score
    return out


def test_fellegi_sunter_matches_splink_on_identical_parameters() -> None:
    left, right = _frames()
    predictions = _splink_predictions(left, right)
    ours = _idem_scores(left, right)
    compared = 0
    for row in predictions.itertuples():
        key = (int(row.unique_id_l), int(row.unique_id_r))
        score = ours[key]
        if score.status != "SCORED":
            continue
        compared += 1
        assert math.isclose(row.match_weight, score.posterior_log2_odds, abs_tol=1e-9), key
        assert math.isclose(row.match_probability, score.score, abs_tol=1e-12), key
    assert compared == 22
