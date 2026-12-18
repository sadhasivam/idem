"""Estimation of Fellegi–Sunter parameters (0.4): labelled m/u and penalized EM.

Labelled estimation. ``m_jl = (c_jl^match + α) / (n_j^match + α·K_j)`` and the same for ``u`` from
non-matches, where ``K_j`` is the number of table levels for field ``j`` and ``α > 0`` is the
pseudocount. Only labelled vectors are used. Unlabelled pairs are excluded, never treated as
non-matches, unless the caller declares a closed world.

EM (two-component mixture over comparison vectors, conditional independence).
E-step: responsibilities ``r_i = P(match | levels_i)``. M-step: ``m`` and ``u`` from responsibility-
weighted counts with the same pseudocount ``α``. The M-step is the MAP update under a Dirichlet
(α+1) prior on each level distribution, so the **penalized objective**
``LL + α·Σ_j Σ_k (log m_jk + log u_jk)`` is non-decreasing; the unpenalized log likelihood is
reported alongside it. Convergence is ``|Δ penalized objective| < tolerance``.

Vectors with identical level patterns are aggregated before iterating. This is exact (both steps
depend only on pattern counts) and makes the cost depend on the number of distinct patterns, not
the number of pairs.

Limits. EM uses no ground truth. A converged likelihood can have several local maxima, can
swap the two components, and is only as good as the population and blocking that produced the
vectors. The result therefore carries warnings, multi-start summaries and an orientation check.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from idem.comparison import MISSING_LEVEL, Comparator, ComparisonVector
from idem.errors import ConfigurationError
from idem.evaluation import LabelSet
from idem.probabilistic.model import (
    MISSING_MODES,
    PRIOR_SCOPES,
    FellegiSunterModel,
    MissingMode,
    PriorScope,
    _check_prior,
    _validate_table,
    population_fingerprint,
)

EMStatus = Literal["CONVERGED", "MAX_ITERATIONS", "CANCELLED", "DEGENERATE"]
MAX_ITERATIONS_LIMIT = 10_000
MAX_STARTS = 20
MIN_LABELLED_MATCHES = 30
_ALPHA_FLOOR = 0.0


@dataclass(frozen=True, slots=True)
class EMConfig:
    """EM settings. ``fixed`` lists comparison names and/or ``"prior"`` that are not updated."""

    smoothing: float = 1.0
    max_iterations: int = 100
    tolerance: float = 1e-6
    starts: int = 1
    seed: int = 0
    initial_prior: float = 0.1
    estimate_prior: bool = False
    missing: MissingMode = "neutral"
    fixed: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if isinstance(self.smoothing, bool) or not math.isfinite(self.smoothing):
            raise ConfigurationError("smoothing must be a finite number")
        if self.smoothing <= _ALPHA_FLOOR:
            raise ConfigurationError("smoothing (pseudocount) must be > 0")
        if isinstance(self.max_iterations, bool) or not isinstance(self.max_iterations, int):
            raise ConfigurationError("max_iterations must be an int")
        if not 1 <= self.max_iterations <= MAX_ITERATIONS_LIMIT:
            raise ConfigurationError(f"max_iterations must be between 1 and {MAX_ITERATIONS_LIMIT}")
        if isinstance(self.tolerance, bool) or not math.isfinite(self.tolerance):
            raise ConfigurationError("tolerance must be a finite number")
        if not 0.0 < self.tolerance < 1.0:
            raise ConfigurationError("tolerance must be in (0, 1)")
        if isinstance(self.starts, bool) or not isinstance(self.starts, int):
            raise ConfigurationError("starts must be an int")
        if not 1 <= self.starts <= MAX_STARTS:
            raise ConfigurationError(f"starts must be between 1 and {MAX_STARTS}")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0:
            raise ConfigurationError("seed must be a non-negative int")
        _check_prior(self.initial_prior, "initial_prior")
        if not isinstance(self.estimate_prior, bool):
            raise ConfigurationError("estimate_prior must be a bool")
        if self.missing not in MISSING_MODES:
            raise ConfigurationError("missing must be 'neutral' or 'modeled'")
        object.__setattr__(self, "fixed", frozenset(self.fixed))


@dataclass(frozen=True, slots=True)
class EMStep:
    iteration: int
    log_likelihood: float
    penalized_objective: float
    prior: float


@dataclass(frozen=True, slots=True)
class StartSummary:
    start: int
    initialization: str
    iterations: int
    status: EMStatus
    penalized_objective: float | None
    log_likelihood: float | None
    oriented: bool


@dataclass(frozen=True, slots=True)
class EMResult:
    """Outcome of :func:`fit_em`. ``model`` is ``None`` unless the fit converged or hit the cap."""

    model: FellegiSunterModel | None
    status: EMStatus
    iterations: int
    log_likelihood: float | None
    penalized_objective: float | None
    history: tuple[EMStep, ...]
    starts: tuple[StartSummary, ...]
    oriented: bool
    warnings: tuple[str, ...]
    vectors: int


@dataclass(frozen=True, slots=True)
class LabeledEstimate:
    model: FellegiSunterModel
    matches: int
    non_matches: int
    unlabelled: int
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Encoded:
    patterns: tuple[tuple[tuple[int, ...], float], ...]  # (level indices, multiplicity)
    rows: tuple[tuple[int, ...], ...]  # per vector (same order as input)
    sizes: tuple[int, ...]  # table size K_j per field (levels + missing if modeled)
    levels: tuple[int, ...]  # non-missing level count L_j per field
    level_names: tuple[tuple[str, ...], ...]
    names: tuple[str, ...]
    population: str


def _encode(
    comparator: Comparator, vectors: Sequence[ComparisonVector], missing: MissingMode
) -> _Encoded:
    if not vectors:
        raise ConfigurationError("no comparison vectors to estimate from")
    specs = comparator.specs
    modeled = missing == "modeled"
    index = [{lid: k for k, lid in enumerate(spec.level_ids)} for spec in specs]
    levels = tuple(len(spec.level_ids) for spec in specs)
    names_per_field = tuple(
        spec.level_ids + ((MISSING_LEVEL,) if modeled else ()) for spec in specs
    )
    sizes = tuple(len(n) for n in names_per_field)
    rows: list[tuple[int, ...]] = []
    for vector in vectors:
        if vector.comparator != comparator.fingerprint:
            raise ConfigurationError("vectors were produced by a different comparator")
        if len(vector.levels) != len(specs):
            raise ConfigurationError("vector length does not match the comparator")
        row = []
        for j, lvl in enumerate(vector.levels):
            if lvl == MISSING_LEVEL:
                row.append(levels[j] if modeled else -1)
            else:
                try:
                    row.append(index[j][lvl])
                except KeyError:
                    raise ConfigurationError(
                        f"{specs[j].name}: vector contains an unknown level"
                    ) from None
        rows.append(tuple(row))
    counts = Counter(rows)
    patterns = tuple((pattern, float(n)) for pattern, n in sorted(counts.items()))
    population = population_fingerprint((v.left, v.right) for v in vectors)
    return _Encoded(
        patterns,
        tuple(rows),
        sizes,
        levels,
        names_per_field,
        tuple(spec.name for spec in specs),
        population,
    )


def _normalize(raw: Sequence[float]) -> list[float]:
    total = sum(raw)
    return [x / total for x in raw]


def _default_tables(enc: _Encoded) -> tuple[list[list[float]], list[list[float]]]:
    """Deterministic start: higher-index levels are less likely under matches (m decreasing)."""
    m: list[list[float]] = []
    u: list[list[float]] = []
    for j, n_levels in enumerate(enc.levels):
        extra = enc.sizes[j] - n_levels
        m.append(_normalize([float(n_levels - k) for k in range(n_levels)] + [1.0] * extra))
        u.append(_normalize([float(k + 1) for k in range(n_levels)] + [1.0] * extra))
    return m, u


def _penalty(alpha: float, m: Sequence[Sequence[float]], u: Sequence[Sequence[float]]) -> float:
    return alpha * sum(
        math.log(x) + math.log(y)
        for mt, ut in zip(m, u, strict=True)
        for x, y in zip(mt, ut, strict=True)
    )


def _e_step(
    enc: _Encoded, m: Sequence[Sequence[float]], u: Sequence[Sequence[float]], p: float
) -> tuple[float, dict[tuple[int, ...], float]]:
    """Log likelihood (sum over pairs) and the match responsibility per distinct pattern."""
    lm = [[math.log(x) for x in table] for table in m]
    lu = [[math.log(x) for x in table] for table in u]
    lp, lq = math.log(p), math.log1p(-p)
    total = 0.0
    resp: dict[tuple[int, ...], float] = {}
    for pattern, weight in enc.patterns:
        a, b = lp, lq
        for j, k in enumerate(pattern):
            if k >= 0:
                a += lm[j][k]
                b += lu[j][k]
        top = max(a, b)
        log_mix = top + math.log(math.exp(a - top) + math.exp(b - top))
        total += weight * log_mix
        resp[pattern] = math.exp(a - log_mix)
    return total, resp


def _m_step(
    enc: _Encoded,
    resp: Mapping[tuple[int, ...], float],
    m: list[list[float]],
    u: list[list[float]],
    p: float,
    *,
    alpha: float,
    fixed: frozenset[str],
    estimate_prior: bool,
) -> tuple[list[list[float]], list[list[float]], float]:
    n_total = sum(weight for _, weight in enc.patterns)
    new_m = [list(t) for t in m]
    new_u = [list(t) for t in u]
    for j, name in enumerate(enc.names):
        if name in fixed:
            continue
        size = enc.sizes[j]
        cm = [0.0] * size
        cu = [0.0] * size
        for pattern, weight in enc.patterns:
            k = pattern[j]
            if k < 0:
                continue
            r = resp[pattern]
            cm[k] += weight * r
            cu[k] += weight * (1.0 - r)
        sm, su = sum(cm), sum(cu)
        if sm + su <= 0.0:
            continue  # field never observed: keep its current values
        new_m[j] = [(c + alpha) / (sm + alpha * size) for c in cm]
        new_u[j] = [(c + alpha) / (su + alpha * size) for c in cu]
    new_p = p
    if estimate_prior and "prior" not in fixed:
        new_p = sum(weight * resp[pattern] for pattern, weight in enc.patterns) / n_total
    return new_m, new_u, new_p


def _valid_tables(tables: Sequence[Sequence[float]]) -> bool:
    return all(math.isfinite(x) and 0.0 < x < 1.0 for table in tables for x in table)


@dataclass(frozen=True, slots=True)
class _Run:
    m: list[list[float]]
    u: list[list[float]]
    p: float
    status: EMStatus
    iterations: int
    history: tuple[EMStep, ...]
    log_likelihood: float | None
    penalized_objective: float | None
    oriented: bool
    orientation_suggested: bool


def _orientation_evidence(
    enc: _Encoded, m: Sequence[Sequence[float]], u: Sequence[Sequence[float]]
) -> float:
    """Positive when matches sit at better (lower-index) levels than non-matches, on average."""
    evidence = 0.0
    for j, levels in enumerate(enc.levels):
        if levels < 2:
            continue
        mass_m = sum(m[j][:levels])
        mass_u = sum(u[j][:levels])
        mean_m = sum(k * m[j][k] for k in range(levels)) / mass_m
        mean_u = sum(k * u[j][k] for k in range(levels)) / mass_u
        evidence += mean_u - mean_m
    return evidence


def _run_start(
    enc: _Encoded,
    config: EMConfig,
    m0: list[list[float]],
    u0: list[list[float]],
    p0: float,
    should_stop: Callable[[], bool] | None,
    on_iteration: Callable[[EMStep], None] | None,
) -> _Run:
    alpha = config.smoothing
    fixed = config.fixed
    m, u, p = m0, u0, p0
    history: list[EMStep] = []
    previous: float | None = None
    status: EMStatus = "MAX_ITERATIONS"
    iterations = 0
    for iteration in range(1, config.max_iterations + 1):
        if should_stop is not None and should_stop():
            return _Run(m, u, p, "CANCELLED", iterations, tuple(history), None, None, False, False)
        ll, resp = _e_step(enc, m, u, p)
        po = ll + _penalty(alpha, m, u)
        step = EMStep(iteration, ll, po, p)
        history.append(step)
        iterations = iteration
        if on_iteration is not None:
            on_iteration(step)
        if previous is not None and abs(po - previous) < config.tolerance:
            status = "CONVERGED"
            break
        previous = po
        new_m, new_u, new_p = _m_step(
            enc,
            resp,
            m,
            u,
            p,
            alpha=alpha,
            fixed=fixed,
            estimate_prior=config.estimate_prior,
        )
        if not _valid_tables(new_m) or not _valid_tables(new_u) or not 0.0 < new_p < 1.0:
            return _Run(m, u, p, "DEGENERATE", iterations, tuple(history), ll, po, False, False)
        m, u, p = new_m, new_u, new_p
    final_ll, _ = _e_step(enc, m, u, p)
    final_po = final_ll + _penalty(alpha, m, u)
    oriented = False
    if _orientation_evidence(enc, m, u) < 0:
        # Swapping components is only sound when both tables and the prior are free: the prior
        # belongs to the match component, so it must follow the swap.
        if not fixed and config.estimate_prior:
            m, u, p = u, m, 1.0 - p
            oriented = True
        else:
            return _Run(
                m, u, p, status, iterations, tuple(history), final_ll, final_po, False, True
            )
    return _Run(m, u, p, status, iterations, tuple(history), final_ll, final_po, oriented, False)


def _initial(
    enc: _Encoded,
    config: EMConfig,
    start: int,
    explicit: Mapping[str, tuple[Sequence[float], Sequence[float]]] | None,
) -> tuple[list[list[float]], list[list[float]], float, str]:
    if start == 0 and explicit is not None:
        m = [list(explicit[name][0]) for name in enc.names]
        u = [list(explicit[name][1]) for name in enc.names]
        return m, u, config.initial_prior, "explicit"
    m, u = _default_tables(enc)
    p0 = config.initial_prior
    if start == 0:
        return m, u, p0, "default"
    # Seeded, non-cryptographic RNG: only perturbs EM starting points (never security material).
    # Reproducible, counter-based draws (SHA-256 of seed, start and position). Only perturbs EM
    # starting points; this is not a random generator and never touches security material.
    draws = iter(range(10**9))

    def factor() -> float:
        digest = hashlib.sha256(f"idem-em|{config.seed}|{start}|{next(draws)}".encode()).digest()
        return 0.7 + 0.6 * (int.from_bytes(digest[:8], "big") / 2**64)

    m = [_normalize([x * factor() for x in table]) for table in m]
    u = [_normalize([x * factor() for x in table]) for table in u]
    unit = (
        int.from_bytes(
            hashlib.sha256(f"idem-em|prior|{config.seed}|{start}".encode()).digest()[:8], "big"
        )
        / 2**64
    )
    p_start = min(0.5, max(0.01, config.initial_prior * (0.5 + 1.5 * unit)))
    return m, u, p_start, "perturbed"


def _check_fixed(comparator: Comparator, fixed: frozenset[str]) -> None:
    allowed = set(comparator.names) | {"prior"}
    unknown = set(fixed) - allowed
    if unknown:
        raise ConfigurationError("fixed refers to unknown comparisons or 'prior'")


def _em_warnings(
    enc: _Encoded,
    config: EMConfig,
    best: _Run,
    starts: Sequence[StartSummary],
    scope: PriorScope,
) -> tuple[str, ...]:
    out: list[str] = []
    observed = [0.0] * len(enc.names)
    for pattern, weight in enc.patterns:
        for j, k in enumerate(pattern):
            if k >= 0:
                observed[j] += weight
    for j, name in enumerate(enc.names):
        if observed[j] == 0:
            out.append(f"{name}: no non-missing comparisons; parameters keep their initial values")
            continue
        counts = [0.0] * enc.sizes[j]
        for pattern, weight in enc.patterns:
            k = pattern[j]
            if k >= 0:
                counts[k] += weight
        unseen = sum(1 for c in counts if c == 0)
        if unseen:
            out.append(
                f"{name}: {unseen} level(s) never observed; their values come from the "
                "smoothing pseudocount alone"
            )
    if sum(1 for x in observed if x > 0) < 3:
        out.append(
            "fewer than three comparison fields with observations: the two-class model is "
            "weakly identified"
        )
    if best.status == "MAX_ITERATIONS":
        out.append(
            f"EM did not converge within {config.max_iterations} iterations "
            f"(tolerance {config.tolerance:g}); the last iterate is reported"
        )
    if config.estimate_prior and scope == "candidate_population":
        out.append(
            "the prior was estimated from candidate pairs: it describes the blocked population, "
            "not all record pairs"
        )
    if config.estimate_prior and not (0.01 <= best.p <= 0.99):
        out.append(f"estimated prior is extreme (p = {best.p:.4g}); check blocking and labels")
    if not config.estimate_prior:
        out.append(f"prior fixed by the caller (scope {scope}); it was not estimated")
    if best.oriented:
        out.append(
            "components were swapped after fitting: matches had the worse (higher-index) levels "
            "on average, so the labels were reversed"
        )
    elif best.orientation_suggested:
        out.append(
            "the components look reversed (matches at worse levels on average), but they were not "
            "swapped because parameters or the prior are fixed; review the fit"
        )
    objectives = [s.penalized_objective for s in starts if s.penalized_objective is not None]
    if len(starts) > 1 and len(objectives) > 1:
        spread = max(objectives) - min(objectives)
        if spread > 1e-4 * max(1.0, abs(max(objectives))):
            out.append(
                f"{len(starts)} starts reached different objectives; the best was kept. The "
                "likelihood may have several local maxima"
            )
    out.append(
        "EM uses no ground truth: a converged likelihood does not establish that the components "
        "are matches and non-matches"
    )
    return tuple(out)


def _validate_initial(
    enc: _Encoded, initial: Mapping[str, tuple[Sequence[float], Sequence[float]]]
) -> None:
    if set(initial) != set(enc.names):
        raise ConfigurationError("initial parameters must cover every comparison exactly")
    for j, name in enumerate(enc.names):
        levels = enc.level_names[j]
        for label, table in zip(("m", "u"), initial[name], strict=True):
            if len(table) != len(levels):
                raise ConfigurationError(f"{name}: initial {label} has the wrong number of levels")
            _validate_table(name, label, dict(zip(levels, table, strict=True)), set(levels))


def fit_em(
    comparator: Comparator,
    vectors: Sequence[ComparisonVector],
    *,
    config: EMConfig,
    prior_scope: PriorScope,
    min_compared_fields: int = 1,
    initial: Mapping[str, tuple[Sequence[float], Sequence[float]]] | None = None,
    should_stop: Callable[[], bool] | None = None,
    on_iteration: Callable[[EMStep], None] | None = None,
) -> EMResult:
    """Fit by penalized EM with deterministic, seeded multi-start.

    ``initial`` maps each comparison name to ``(m, u)`` in table order (levels, then ``missing``
    when ``config.missing == "modeled"``). Start 0 uses it; other starts are seeded perturbations.
    ``should_stop`` is polled before every iteration. Nothing global is touched.
    """
    if prior_scope not in PRIOR_SCOPES:
        raise ConfigurationError(f"prior_scope must be one of {list(PRIOR_SCOPES)}")
    _check_fixed(comparator, config.fixed)
    enc = _encode(comparator, vectors, config.missing)
    if initial is not None:
        _validate_initial(enc, initial)
    runs: list[tuple[int, _Run]] = []
    summaries: list[StartSummary] = []
    for start in range(config.starts):
        m0, u0, p0, init_kind = _initial(enc, config, start, initial)
        run = _run_start(enc, config, m0, u0, p0, should_stop, on_iteration)
        summaries.append(
            StartSummary(
                start,
                init_kind,
                run.iterations,
                run.status,
                run.penalized_objective,
                run.log_likelihood,
                run.oriented,
            )
        )
        runs.append((start, run))
        if run.status == "CANCELLED":
            break
    last = runs[-1][1]
    if any(run.status == "CANCELLED" for _, run in runs):
        return EMResult(
            None, "CANCELLED", last.iterations, last.log_likelihood, last.penalized_objective,
            last.history, tuple(summaries), False,
            ("fit cancelled before completion; no model was produced",), len(vectors),
        )  # fmt: skip
    usable = [
        (start, run)
        for start, run in runs
        if run.status in ("CONVERGED", "MAX_ITERATIONS") and run.penalized_objective is not None
    ]
    if not usable:
        return EMResult(
            None, "DEGENERATE", last.iterations, last.log_likelihood, last.penalized_objective,
            last.history, tuple(summaries), False,
            ("EM reached degenerate parameters in every start; no model was produced",),
            len(vectors),
        )  # fmt: skip
    best_start, best = max(usable, key=lambda item: (item[1].penalized_objective or 0.0, -item[0]))
    if best.penalized_objective is None:  # pragma: no cover - filtered above
        raise ConfigurationError("internal: no objective for the selected start")
    m_named = {
        name: dict(zip(enc.level_names[j], best.m[j], strict=True))
        for j, name in enumerate(enc.names)
    }
    u_named = {
        name: dict(zip(enc.level_names[j], best.u[j], strict=True))
        for j, name in enumerate(enc.names)
    }
    training: dict[str, object] = {
        "method": "em",
        "vectors": len(vectors),
        "distinct_patterns": len(enc.patterns),
        "status": best.status,
        "iterations": best.iterations,
        "log_likelihood": best.log_likelihood,
        "penalized_objective": best.penalized_objective,
        "smoothing": config.smoothing,
        "tolerance": config.tolerance,
        "max_iterations": config.max_iterations,
        "starts": config.starts,
        "seed": config.seed,
        "selected_start": best_start,
        "estimate_prior": config.estimate_prior,
        "fixed": sorted(config.fixed),
        "oriented": best.oriented,
        "population": enc.population,
    }
    model: FellegiSunterModel | None = FellegiSunterModel(
        comparator,
        m=m_named,
        u=u_named,
        prior=best.p,
        prior_scope=prior_scope,
        missing=config.missing,
        min_compared_fields=min_compared_fields,
        training=training,
    )
    warnings = list(_em_warnings(enc, config, best, summaries, prior_scope))
    unset = sorted(
        name
        for name in config.fixed
        if name != "prior" and (initial is None or name not in initial)
    )
    if unset:
        warnings.insert(
            0,
            "fixed comparisons without explicit initial values keep the default starting point: "
            + ", ".join(unset),
        )
    return EMResult(
        model,
        best.status,
        best.iterations,
        best.log_likelihood,
        best.penalized_objective,
        best.history,
        tuple(summaries),
        best.oriented,
        tuple(warnings),
        len(vectors),
    )


def fit_labeled(
    comparator: Comparator,
    vectors: Sequence[ComparisonVector],
    labels: LabelSet,
    *,
    prior: float,
    prior_scope: PriorScope,
    smoothing: float = 1.0,
    missing: MissingMode = "neutral",
    min_compared_fields: int = 1,
) -> LabeledEstimate:
    """Supervised m/u estimation from labelled vectors with pseudocount ``smoothing``."""
    if isinstance(smoothing, bool) or not math.isfinite(smoothing) or smoothing <= 0:
        raise ConfigurationError("smoothing (pseudocount) must be a finite number > 0")
    if prior_scope not in PRIOR_SCOPES:
        raise ConfigurationError(f"prior_scope must be one of {list(PRIOR_SCOPES)}")
    _check_prior(prior)
    enc = _encode(comparator, vectors, missing)
    match_rows: list[tuple[int, ...]] = []
    non_rows: list[tuple[int, ...]] = []
    unlabelled = 0
    for vector, row in zip(vectors, enc.rows, strict=True):
        label = labels.label((vector.left, vector.right))
        if label is None:
            unlabelled += 1
        elif label:
            match_rows.append(row)
        else:
            non_rows.append(row)
    if not match_rows or not non_rows:
        raise ConfigurationError(
            "labelled estimation needs at least one labelled match and one labelled non-match"
        )
    warnings: list[str] = []
    if len(match_rows) < MIN_LABELLED_MATCHES:
        warnings.append(
            f"only {len(match_rows)} labelled matches (< {MIN_LABELLED_MATCHES}); estimates are "
            "weakly supported"
        )
    if labels.closed_world:
        warnings.append("closed world: every unlabelled vector was treated as a non-match")
    if unlabelled:
        warnings.append(f"{unlabelled} unlabelled vector(s) were excluded from estimation")
    m_tables: dict[str, dict[str, float]] = {}
    u_tables: dict[str, dict[str, float]] = {}
    for j, name in enumerate(enc.names):
        size = enc.sizes[j]
        cm = [0.0] * size
        cu = [0.0] * size
        for row in match_rows:
            if row[j] >= 0:
                cm[row[j]] += 1.0
        for row in non_rows:
            if row[j] >= 0:
                cu[row[j]] += 1.0
        sm, su = sum(cm), sum(cu)
        if sm == 0 or su == 0:
            warnings.append(
                f"{name}: no labelled {'matches' if sm == 0 else 'non-matches'} with a "
                "non-missing comparison; estimates come from smoothing alone"
            )
        m_tables[name] = {
            lid: (cm[k] + smoothing) / (sm + smoothing * size)
            for k, lid in enumerate(enc.level_names[j])
        }
        u_tables[name] = {
            lid: (cu[k] + smoothing) / (su + smoothing * size)
            for k, lid in enumerate(enc.level_names[j])
        }
    training: dict[str, object] = {
        "method": "labeled",
        "matches": len(match_rows),
        "non_matches": len(non_rows),
        "unlabelled": unlabelled,
        "smoothing": smoothing,
        "closed_world": labels.closed_world,
        "population": enc.population,
    }
    model = FellegiSunterModel(
        comparator,
        m=m_tables,
        u=u_tables,
        prior=prior,
        prior_scope=prior_scope,
        missing=missing,
        min_compared_fields=min_compared_fields,
        training=training,
    )
    return LabeledEstimate(model, len(match_rows), len(non_rows), unlabelled, tuple(warnings))
