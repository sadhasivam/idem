"""Probabilistic linkage (0.4): Fellegi–Sunter scoring, labelled and EM estimation, frequency
adjustment. Scores are posterior probabilities only under the stated prior scope and parameters;
see ``docs/probabilistic.md`` and ADR-0009."""

from idem.probabilistic.engine import FellegiSunterEngine
from idem.probabilistic.estimation import (
    MAX_ITERATIONS_LIMIT,
    MAX_STARTS,
    EMConfig,
    EMResult,
    EMStatus,
    EMStep,
    LabeledEstimate,
    StartSummary,
    fit_em,
    fit_labeled,
)
from idem.probabilistic.frequency import TermFrequency
from idem.probabilistic.model import (
    MODEL_VERSION,
    SCHEMA,
    SCORE_TYPE,
    WEIGHT_TYPE,
    FellegiSunterModel,
    FSContribution,
    FSScore,
    check_population,
    population_fingerprint,
    posterior_from_log2_odds,
)

__all__ = [
    "MAX_ITERATIONS_LIMIT",
    "MAX_STARTS",
    "MODEL_VERSION",
    "SCHEMA",
    "SCORE_TYPE",
    "WEIGHT_TYPE",
    "EMConfig",
    "EMResult",
    "EMStatus",
    "EMStep",
    "FSContribution",
    "FSScore",
    "FellegiSunterEngine",
    "FellegiSunterModel",
    "LabeledEstimate",
    "StartSummary",
    "TermFrequency",
    "check_population",
    "fit_em",
    "fit_labeled",
    "population_fingerprint",
    "posterior_from_log2_odds",
]
