"""Probabilistic linkage benchmark (0.4): EM fit, labelled fit, scoring and sparse similarity.

Usage: python benchmarks/bench_probabilistic.py [--vectors 10000,100000] [--tfidf-docs 20000]
                                               [--seed S] [--memory]

Each stage is timed separately on deterministic synthetic data:

* ``fit_em``       - penalized EM over N comparison vectors (3 fields, 3-4 levels each);
* ``fit_labeled``  - labelled m/u estimation over the same vectors;
* ``score``        - Fellegi–Sunter posterior for N vectors (``score_many``, materialized), and
                     ``iter_score`` (streaming, nothing retained);
* ``tfidf_cosine`` - TF-IDF cosine over N name pairs after fitting a corpus of ``--tfidf-docs``;
* ``soft_tfidf``   - soft TF-IDF over N/10 name pairs (inner Jaro–Winkler, threshold 0.9).

Timings are wall clock without tracing; ``--memory`` runs each stage again under tracemalloc to
report peak Python allocations. Results depend on the machine; report them with the environment.
All data is synthetic and generated from a seed.
"""

from __future__ import annotations

import argparse
import os
import platform
import random
import time
import tracemalloc
from collections.abc import Callable
from typing import Any

from idem import __version__
from idem.comparison import (
    MISSING_LEVEL,
    AtLeast,
    Comparator,
    ComparisonSpec,
    ComparisonVector,
    Exact,
    Level,
)
from idem.contracts.linkage import RecordKey
from idem.evaluation import LabelSet
from idem.probabilistic import EMConfig, FellegiSunterModel, fit_em, fit_labeled
from idem.similarity import TfidfModel
from idem.similarity.soft_tfidf import SoftTfidf

TRUE_M = {"name": [0.85, 0.12, 0.03], "city": [0.95, 0.05], "postal": [0.9, 0.1]}
TRUE_U = {"name": [0.02, 0.08, 0.90], "city": [0.04, 0.96], "postal": [0.03, 0.97]}
PRIOR = 0.1
WORDS = [
    "acme", "globex", "initech", "umbrella", "stark", "wayne", "wonka", "tyrell", "hooli", "vandelay",
    "pied", "piper", "aperture", "black", "mesa", "oscorp", "nakatomi", "massive", "dynamic", "monarch",
    "sirius", "virtucon", "atlas", "summit", "harbor", "pioneer", "granite", "cedar", "maple", "silver",
]  # fmt: skip
SUFFIXES = ["inc", "corp", "llc", "ltd", "co", "group"]


def comparator() -> Comparator:
    return Comparator(
        [
            ComparisonSpec(
                "name",
                (Level("exact", Exact()), Level("near", AtLeast(0.92)), Level("similar", AtLeast(0.82)), Level("other", None)),
                "similarity.jaro_winkler",
            ),
            ComparisonSpec("city", (Level("exact", Exact()), Level("other", None)), "similarity.exact"),
            ComparisonSpec("postal", (Level("exact", Exact()), Level("other", None)), "similarity.exact"),
        ]
    )  # fmt: skip


def synthetic_vectors(
    n: int, seed: int
) -> tuple[Comparator, list[ComparisonVector], list[tuple[RecordKey, RecordKey]]]:
    """Vectors drawn from known parameters (so the benchmark has a verifiable ground truth)."""
    c = comparator()
    rng = random.Random(seed)  # benchmark data only

    def draw(probs: list[float]) -> int:
        x, acc = rng.random(), 0.0
        for k, p in enumerate(probs):
            acc += p
            if x < acc:
                return k
        return len(probs) - 1

    vectors: list[ComparisonVector] = []
    truth: list[tuple[RecordKey, RecordKey]] = []
    for i in range(n):
        match = rng.random() < PRIOR
        table = TRUE_M if match else TRUE_U
        levels = tuple(spec.level_ids[draw(table[spec.name])] for spec in c.specs)
        if rng.random() < 0.02:  # a few missing values exercise the neutral missing policy
            levels = (*levels[:2], MISSING_LEVEL)
        left, right = RecordKey("crm", str(i)), RecordKey("shipments", str(i))
        vectors.append(ComparisonVector(left, right, levels, c.fingerprint))
        if match:
            truth.append((left, right))
    return c, vectors, truth


def synthetic_names(n: int, seed: int) -> list[tuple[str, str]]:
    """Names from a seeded vocabulary of several thousand pseudo-words (Zipf-like reuse)."""
    rng = random.Random(seed)  # benchmark data only
    letters = "abcdefghijklmnopqrstuvwxyz"
    vocabulary = [
        "".join(rng.choice(letters) for _ in range(rng.randint(4, 9))) for _ in range(5000)
    ]
    vocabulary += [w.lower() for w in WORDS]
    weights = [1.0 / (i + 1) ** 0.8 for i in range(len(vocabulary))]
    pairs = []
    for _ in range(n):
        words = rng.choices(vocabulary, weights=weights, k=rng.randint(2, 4))
        base = " ".join(words) + " " + rng.choice(SUFFIXES)
        if rng.random() < 0.5:
            noisy = base.upper()
        else:
            tokens = base.split()
            rng.shuffle(tokens)
            noisy = " ".join(tokens)
        pairs.append((base, noisy))
    return pairs


def timed(fn: Callable[[], Any], repetitions: int) -> tuple[float, Any]:
    best = float("inf")
    result: Any = None
    for _ in range(repetitions):
        start = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - start)
    return best, result


def peak_kib(fn: Callable[[], Any]) -> float:
    tracemalloc.start()
    try:
        fn()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return peak / 1024


def _bench_size(size: int, args: argparse.Namespace) -> None:
    c, vectors, truth = synthetic_vectors(size, args.seed)
    labels = LabelSet.of(truth, closed_world=True)
    cfg = EMConfig(estimate_prior=True, starts=1, seed=args.seed, max_iterations=200)
    fit_t, em = timed(
        lambda: fit_em(c, vectors, config=cfg, prior_scope="all_pairs"), args.repetitions
    )
    model: FellegiSunterModel = em.model  # type: ignore[assignment]
    mem = (
        peak_kib(lambda: fit_em(c, vectors, config=cfg, prior_scope="all_pairs"))
        if args.memory
        else None
    )
    print(
        f"| fit_em | {size:,} | {fit_t:.3f} | {size / fit_t:,.0f} vectors/s | {em.iterations} iterations, {em.status}, {em.model.training['distinct_patterns'] if em.model else '—'} distinct patterns | {'' if mem is None else f'{mem:,.0f}'} |"
    )
    lab_t, _ = timed(
        lambda: fit_labeled(c, vectors, labels, prior=PRIOR, prior_scope="all_pairs"),
        args.repetitions,
    )
    print(
        f"| fit_labeled | {size:,} | {lab_t:.3f} | {size / lab_t:,.0f} vectors/s | closed-world labels | |"
    )
    score_t, _ = timed(lambda: model.score_many(vectors), args.repetitions)
    mem = peak_kib(lambda: model.score_many(vectors)) if args.memory else None
    print(
        f"| score (materialized) | {size:,} | {score_t:.3f} | {size / score_t:,.0f} pairs/s | sorted list | {'' if mem is None else f'{mem:,.0f}'} |"
    )

    def stream() -> int:
        return sum(1 for _ in model.iter_score(vectors))

    stream_t, _ = timed(stream, args.repetitions)
    print(
        f"| score (streaming) | {size:,} | {stream_t:.3f} | {size / stream_t:,.0f} pairs/s | nothing retained | |"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectors", default="10000,50000")
    parser.add_argument("--tfidf-docs", type=int, default=20000)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--memory", action="store_true", help="also report peak memory (slower)")
    args = parser.parse_args()
    print(
        f"idem {__version__} | Python {platform.python_version()} ({platform.python_implementation()})"
    )
    print(
        f"platform: {platform.platform()} | machine: {platform.machine()} | cpus: {os.cpu_count()} | single thread"
    )
    print(
        f"seed {args.seed}; best of {args.repetitions} repetitions; memory: {'tracemalloc' if args.memory else 'not measured'}\n"
    )
    print("| stage | size | time (s) | throughput | iterations / note | peak (KiB) |")
    print("|---|---|---|---|---|---|")
    for size in (int(x) for x in args.vectors.split(",")):
        _bench_size(size, args)
    names = synthetic_names(args.tfidf_docs, args.seed)
    corpus = [a for a, _ in names] + [b for _, b in names]
    fit_t, tfidf = timed(lambda: TfidfModel.fit(corpus), 1)
    print(
        f"| tfidf fit | {len(corpus):,} docs | {fit_t:.3f} | {len(corpus) / fit_t:,.0f} docs/s | vocabulary {tfidf.vocabulary_size:,} | |"
    )
    cos_t, _ = timed(lambda: [tfidf.cosine(a, b) for a, b in names], args.repetitions)
    print(
        f"| tfidf cosine | {len(names):,} pairs | {cos_t:.3f} | {len(names) / cos_t:,.0f} pairs/s | sparse dict vectors | |"
    )
    soft = SoftTfidf(tfidf, threshold=0.9)
    sample = names[: max(1, len(names) // 10)]
    soft_t, _ = timed(lambda: [soft(a, b) for a, b in sample], args.repetitions)
    print(
        f"| soft tfidf | {len(sample):,} pairs | {soft_t:.3f} | {len(sample) / soft_t:,.0f} pairs/s | Jaro–Winkler inner, θ=0.9 | |"
    )


if __name__ == "__main__":
    main()
