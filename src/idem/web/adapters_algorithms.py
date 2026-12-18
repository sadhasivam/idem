"""Presentation adapters for the algorithm registry, similarity and phonetics (SDK 0.2).

Every value shown comes from ``idem.algorithms`` / ``idem.similarity`` / ``idem.phonetics``.
Derived evidence statements are computed only by comparing SDK outputs.
"""

from __future__ import annotations

import statistics
import time
from collections.abc import Mapping, Sequence
from typing import Any

from idem import algorithms, text
from idem.algorithms import AlgorithmSpec
from idem.errors import ConfigurationError, IdemError

MAX_INPUT = 500

NORMALIZATIONS: dict[str, str] = {
    "none": "None (compare as typed)",
    "casefold": "NFC + casefold + collapse whitespace",
    "casefold_fold": "NFC + casefold + whitespace + diacritic folding (lossy)",
    "nfkc_casefold": "NFKC + casefold + whitespace (lossy)",
}


def normalize_input(value: str, mode: str) -> str:
    if mode == "none":
        return value
    if mode == "nfkc_casefold":
        return text.collapse_whitespace(text.casefold(text.nfkc(value)))
    out = text.collapse_whitespace(text.casefold(text.nfc(value)))
    return text.fold_diacritics(out) if mode == "casefold_fold" else out


def comparison_specs() -> list[AlgorithmSpec]:
    return [*algorithms.list(category="similarity"), *algorithms.list(category="distance")]


def phonetic_specs() -> list[AlgorithmSpec]:
    return algorithms.list(category="phonetic")


def coerce_params(spec: AlgorithmSpec, raw: Mapping[str, Any]) -> dict[str, Any]:
    """Convert UI values (numbers arrive as float, blanks as None) to typed parameters."""
    out: dict[str, Any] = {}
    for p in spec.parameters:
        if p.name not in raw:
            continue
        value = raw[p.name]
        if value is None or value == "":
            if p.default is None:
                continue
            value = p.default
        if p.type == "int" and isinstance(value, float) and value.is_integer():
            value = int(value)
        out[p.name] = value
    return out


def _timed(fn: Any, a: str, b: str, repeats: int = 5) -> tuple[Any, float]:
    times = []
    result = None
    for _ in range(repeats):
        t0 = time.perf_counter_ns()
        result = fn(a, b)
        times.append(time.perf_counter_ns() - t0)
    return result, statistics.median(times) / 1000


def run_similarity(
    a: str, b: str, selections: Sequence[tuple[str, Mapping[str, Any]]], normalization: str
) -> dict[str, Any]:
    if len(a) > MAX_INPUT or len(b) > MAX_INPUT:
        raise ValueError(f"inputs are limited to {MAX_INPUT} characters in the workbench")
    na, nb = normalize_input(a, normalization), normalize_input(b, normalization)
    rows: list[dict[str, Any]] = []
    for algorithm_id, raw_params in selections:
        spec = algorithms.describe(algorithm_id)
        row: dict[str, Any] = {
            "id": spec.id,
            "name": spec.name,
            "category": spec.category,
            "family": spec.family,
            "direction": spec.direction,
            "symmetric": spec.symmetric,
            "version": spec.version,
            "backend": spec.backend,
            "units": spec.units,
        }
        try:
            configured = algorithms.create(spec.id, **coerce_params(spec, raw_params))
            value, micros = _timed(configured, na, nb)
            row.update(
                raw=value, elapsed_us=round(micros, 2), params=dict(configured.params), error=None
            )
            if spec.category == "distance":
                partner = f"similarity.{spec.short_id}"
                if partner in algorithms.REGISTRY.ids():
                    row["similarity"] = algorithms.create(partner)(na, nb)
                else:
                    row["similarity"] = None
            else:
                row["similarity"] = float(value)
        except (IdemError, ValueError, ConfigurationError) as exc:
            row.update(
                raw=None, similarity=None, elapsed_us=None, params=dict(raw_params), error=str(exc)
            )
        rows.append(row)
    return {
        "a": na,
        "b": nb,
        "normalization": normalization,
        "rows": rows,
        "evidence": evidence(na, nb),
    }


def evidence(a: str, b: str) -> list[str]:
    """Observations derived from SDK outputs only."""
    from idem import similarity as s

    notes = []
    if a == b:
        notes.append("Inputs are identical after normalization.")
    else:
        if s.exact(a, b, case_sensitive=False) == 1.0:
            notes.append("Inputs differ only by letter case.")
        lev, osa = s.levenshtein(a, b), s.osa_distance(a, b)
        if osa < lev:
            notes.append(
                f"Adjacent character transposition detected (OSA distance {osa} < Levenshtein {lev})."
            )
        ta, tb = text.tokenize_whitespace(a), text.tokenize_whitespace(b)
        if ta and tb and sorted(ta) == sorted(tb) and ta != tb:
            notes.append("Same tokens in a different order (token sort ratio = 1.0).")
        sa, sb = set(ta), set(tb)
        if sa and sb and (sa < sb or sb < sa):
            notes.append(
                "One input's tokens are a strict subset of the other's (possible abbreviation or extra words)."
            )
        if not a or not b:
            notes.append(
                "One input is empty: similarities are 0.0 by definition; this is not evidence of a non-match."
            )
    notes.append(
        "Similarity scores are not match probabilities and do not establish entity identity."
    )
    return notes


def token_overlap(a: str, b: str) -> dict[str, list[str]]:
    sa, sb = set(text.tokenize_whitespace(a)), set(text.tokenize_whitespace(b))
    return {"common": sorted(sa & sb), "only_a": sorted(sa - sb), "only_b": sorted(sb - sa)}


def similarity_snippet(
    selections: Sequence[tuple[str, Mapping[str, Any]]],
    normalization: str,
    a: str | None,
    b: str | None,
) -> str:
    lines = ["from idem import algorithms", ""]
    lines.append(f"a, b = {a!r}, {b!r}" if a is not None else 'a, b = "<input A>", "<input B>"')
    if normalization != "none":
        lines.append(f"# normalization used in the workbench: {NORMALIZATIONS[normalization]}")
    for algorithm_id, params in selections:
        spec = algorithms.describe(algorithm_id)
        args = "".join(f", {k}={v!r}" for k, v in coerce_params(spec, params).items())
        lines.append(f"print({spec.id!r}, algorithms.create({spec.id!r}{args})(a, b))")
    return "\n".join(lines)


def _code_text(value: Any) -> str:
    """Single code, or 'primary / alternate' for tuple-valued encoders (Double Metaphone)."""
    if isinstance(value, tuple):
        primary = value[0] if value else ""
        alternate = value[1] if len(value) > 1 else ""
        if not primary and not alternate:
            return "(no letters)"
        return f"{primary or '∅'} / {alternate or '∅'}"
    return value or "(no letters)"


def _code_key(value: Any) -> tuple[str, ...]:
    """Equality key: both codes for tuples, so an alternate match alone is not reported as equal."""
    return tuple(value) if isinstance(value, tuple) else (value,)


def run_phonetics(
    a: str, b: str, selections: Sequence[tuple[str, Mapping[str, Any]]]
) -> dict[str, Any]:
    rows = []
    for algorithm_id, raw_params in selections:
        spec = algorithms.describe(algorithm_id)
        fn = algorithms.create(spec.id, **coerce_params(spec, raw_params))
        ca, cb = fn(a), fn(b)
        rows.append(
            {
                "id": spec.id,
                "name": spec.name,
                "code_a": _code_text(ca),
                "code_b": _code_text(cb),
                "equal": "yes" if _code_key(ca) and _code_key(ca) == _code_key(cb) else "no",
                "languages": ", ".join(spec.languages),
                "params": dict(fn.params),
            }
        )
    notes = [
        "Phonetic agreement is a blocking/comparison signal, not a calibrated score or proof of identity.",
        "Encoders are defined for English; only ASCII letters A-Z are encoded, other characters are ignored.",
        "Double Metaphone shows primary / alternate codes; the alternate equals the primary when there is no second pronunciation.",
    ]
    if any(not ch.isascii() and ch.isalpha() for ch in a + b):
        notes.append(
            "Non-ASCII letters were ignored by the encoders; consider diacritic folding first (lossy)."
        )
    return {"rows": rows, "notes": notes}


def spec_view(spec: AlgorithmSpec) -> dict[str, Any]:
    return {
        "id": spec.id,
        "name": spec.name,
        "version": spec.version,
        "category": spec.category,
        "family": spec.family,
        "input": spec.input_type,
        "output": spec.output_type,
        "units": spec.units,
        "range": "—"
        if spec.score_range is None
        else f"[{spec.score_range[0]}, {spec.score_range[1]}]",
        "direction": spec.direction,
        "symmetric": spec.symmetric,
        "deterministic": spec.deterministic,
        "languages": ", ".join(spec.languages),
        "unicode": spec.unicode,
        "parameters": [
            {
                "name": p.name,
                "type": p.type,
                "default": p.default,
                "min": p.minimum,
                "max": p.maximum,
                "description": p.description,
            }
            for p in spec.parameters
        ],
        "missing": spec.missing,
        "empty": spec.empty,
        "complexity": spec.complexity,
        "backend": spec.backend,
        "dependencies": ", ".join(spec.dependencies) or "none",
        "security_suitable": spec.security_suitable,
        "references": "; ".join(spec.references),
        "notes": spec.notes,
    }
