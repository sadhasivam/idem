"""Blocking, matching and resolution benchmark on synthetic two-source data (separate stages).

Usage: python benchmarks/bench_linkage.py [--sizes 2000,10000,20000] [--seed S]
                                          [--linkage-max-nodes N]

For each size N: N left records and N right records. A fixed share of right records are noisy
duplicates of left records (case, punctuation, suffix and street abbreviations, adjacent-char
typos, missing postal codes); the rest are new. Postal codes are skewed (a few very common).
Each stage is timed and memory-traced on its own, so the numbers do not include address
preparation (see bench_preparation.py for that). Results are measurements on the machine that
ran them, not guarantees. All data is synthetic.
"""

from __future__ import annotations

import argparse
import os
import platform
import random
import statistics
import time
import tracemalloc
from collections.abc import Callable
from typing import Any, TypeVar

from idem import __version__
from idem.blocking import CandidateGenerator, ExactBlock, PrefixBlock, evaluate_blocking
from idem.contracts import Record, RecordKey, make_records
from idem.matching import FieldComparison, Matcher
from idem.resolution import ResolutionPolicy, Resolver, edges_from_scores

T = TypeVar("T")
FIELDS = ["name", "street", "city", "postal_code"]
WORDS = [
    "Acme",
    "Globex",
    "Initech",
    "Umbrella",
    "Stark",
    "Wayne",
    "Wonka",
    "Tyrell",
    "Cyberdyne",
    "Soylent",
    "Hooli",
    "Vandelay",
    "Pied",
    "Piper",
    "Aperture",
    "Black",
    "Mesa",
    "Oscorp",
    "Nakatomi",
    "Massive",
    "Dynamic",
    "Gringotts",
    "Monarch",
    "Sirius",
    "Virtucon",
    "Atlas",
    "Summit",
    "Harbor",
    "Pioneer",
    "Granite",
    "Cedar",
    "Maple",
    "Silver",
    "Golden",
    "Northern",
    "Pacific",
    "Liberty",
    "Keystone",
    "Beacon",
    "Frontier",
]
KINDS = [
    "Logistics",
    "Freight",
    "Medical",
    "Foods",
    "Systems",
    "Supply",
    "Holdings",
    "Labs",
    "Industries",
    "Partners",
    "Trading",
    "Imports",
]
SUFFIX = [
    ("Incorporated", "Inc"),
    ("Corporation", "Corp"),
    ("Company", "Co"),
    ("Limited", "Ltd"),
    ("LLC", "LLC"),
]
STREETS = [
    "Main",
    "Oak",
    "Market",
    "Park",
    "Elm",
    "Lake",
    "Hill",
    "Cedar",
    "Pine",
    "Maple",
    "Washington",
    "Lincoln",
    "Jefferson",
    "Madison",
    "Franklin",
]
STREET_SUFFIX = [
    ("Street", "St"),
    ("Avenue", "Ave"),
    ("Boulevard", "Blvd"),
    ("Road", "Rd"),
    ("Drive", "Dr"),
]
CITIES = [
    "Philadelphia",
    "Boston",
    "Austin",
    "Denver",
    "Memphis",
    "Portland",
    "Columbus",
    "Phoenix",
    "Atlanta",
    "Seattle",
]
SYLLABLES = [
    "ka",
    "lo",
    "mi",
    "ra",
    "ten",
    "vo",
    "sar",
    "bel",
    "dor",
    "fin",
    "gal",
    "har",
    "jo",
    "kel",
    "lun",
    "mar",
    "nor",
    "pel",
    "quin",
    "ros",
    "sel",
    "tor",
    "ul",
    "ven",
    "wil",
    "xan",
    "yor",
    "zen",
    "ash",
    "bro",
]
DUP_SHARE = 0.4
MATERIALIZE_MAX = 1_000_000  # measure Matcher.score() (materialized, sorted) only up to this
EDGE_FLOOR = 0.75  # scores below this are not resolution edges (review band floor)


def typo(text: str, rng: random.Random) -> str:
    if len(text) < 4:
        return text
    i = rng.randrange(1, len(text) - 2)
    return text[:i] + text[i + 1] + text[i] + text[i + 2 :]


def datasets(
    n: int, seed: int
) -> tuple[list[Record], list[Record], list[tuple[RecordKey, RecordKey]]]:
    rng = random.Random(seed)
    zips = [f"{rng.randint(1000, 99999):05d}" for _ in range(max(50, n // 5))]
    weights = [1.0 / (i + 1) ** 0.6 for i in range(len(zips))]  # skewed postal codes (Zipf 0.6)

    def coined() -> str:  # diverse first words, like real organization names
        return "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 3))).capitalize()

    def entity() -> dict[str, Any]:
        long_suffix, short_suffix = rng.choice(SUFFIX)
        st_long, st_short = rng.choice(STREET_SUFFIX)
        return {
            "name": f"{coined()} {rng.choice(WORDS)} {rng.choice(KINDS)} {long_suffix}",
            "short": short_suffix,
            "long": long_suffix,
            "number": rng.randint(1, 9999),
            "street": rng.choice(STREETS),
            "st_long": st_long,
            "st_short": st_short,
            "city": rng.choice(CITIES),
            "zip": rng.choices(zips, weights)[0],
        }

    left_rows, right_rows, truth = [], [], []
    left_entities = [entity() for _ in range(n)]
    for i, e in enumerate(left_entities):
        left_rows.append(
            {
                "id": f"L{i:07d}",
                "name": e["name"],
                "street": f"{e['number']} {e['street']} {e['st_long']}",
                "city": e["city"],
                "postal_code": e["zip"],
            }
        )
    dup_sources = rng.sample(range(n), int(n * DUP_SHARE))
    for j in range(n):
        rid = f"R{j:07d}"
        if j < len(dup_sources):
            i = dup_sources[j]
            e = left_entities[i]
            name = e["name"].replace(e["long"], e["short"]) if rng.random() < 0.5 else e["name"]
            name = name.upper() if rng.random() < 0.3 else name
            name = typo(name, rng) if rng.random() < 0.3 else name
            name = name.replace(" ", ", ", 1) if rng.random() < 0.1 else name
            street_suffix = e["st_short"] if rng.random() < 0.6 else e["st_long"]
            right_rows.append(
                {
                    "id": rid,
                    "name": name,
                    "street": f"{e['number']} {e['street']} {street_suffix}",
                    "city": e["city"].upper() if rng.random() < 0.3 else e["city"],
                    "postal_code": None if rng.random() < 0.1 else e["zip"],
                }
            )
            truth.append((RecordKey("L", f"L{i:07d}"), RecordKey("R", rid)))
        else:
            e = entity()
            right_rows.append(
                {
                    "id": rid,
                    "name": e["name"],
                    "street": f"{e['number']} {e['street']} {e['st_short']}",
                    "city": e["city"],
                    "postal_code": e["zip"],
                }
            )
    left = make_records(left_rows, source="L", id_field="id", fields=FIELDS)
    right = make_records(right_rows, source="R", id_field="id", fields=FIELDS)
    return left, right, truth


def measure(fn: Callable[[], T]) -> tuple[T, float, float]:
    tracemalloc.start()
    t0 = time.perf_counter()
    try:
        value = fn()
        elapsed = time.perf_counter() - t0
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return value, elapsed, peak / 2**20


def timed(fn: Callable[[], T]) -> tuple[T, float]:
    t0 = time.perf_counter()
    value = fn()
    return value, time.perf_counter() - t0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", default="2000,10000,20000")
    parser.add_argument("--seed", type=int, default=20261210)
    parser.add_argument(
        "--linkage-max-nodes",
        type=int,
        default=4000,
        help="skip complete/average linkage above this many graph nodes",
    )
    args = parser.parse_args()
    print(
        f"idem {__version__} | Python {platform.python_version()} ({platform.python_implementation()})"
    )
    print(
        f"platform: {platform.platform()} | machine: {platform.machine()} | cpus: {os.cpu_count()} | single thread"
    )
    print(
        f"data: N left + N right records, {DUP_SHARE:.0%} of right are noisy duplicates; seed {args.seed}"
    )
    print("timings: wall clock without tracing; peak memory from a separate tracemalloc run\n")
    rules = [ExactBlock("postal_code"), PrefixBlock("name", 6, normalize="casefold")]
    matcher = Matcher(
        [
            FieldComparison("name", "jaro_winkler", 0.5),
            FieldComparison("street", "token_sort_ratio", 0.2),
            FieldComparison("city", "exact", 0.1),
            FieldComparison("postal_code", "exact", 0.2),
        ],
        missing_policy="renormalize",
    )
    for n in [int(x) for x in args.sizes.split(",")]:
        run_size(n, args.seed, args.linkage_max_nodes, rules, matcher)


def run_size(n: int, seed: int, linkage_max_nodes: int, rules: list[Any], matcher: Matcher) -> None:
    left, right, truth = datasets(n, seed)
    records = {r.key: r for r in [*left, *right]}
    gen = CandidateGenerator(
        rules, max_block_size=5_000, oversized="skip", max_candidates=20_000_000
    )
    cs, t_block = timed(lambda: gen.generate(left, right))
    _, _, m_block = measure(lambda: gen.generate(left, right))
    ev = evaluate_blocking(cs, truth)
    print(f"## N = {n:,} per side ({2 * n:,} records, {len(truth):,} labelled duplicates)")
    print(
        f"blocking   : {t_block:7.2f} s | peak {m_block:7.1f} MiB | {len(cs):,} candidates of "
        f"{cs.stats.total_possible_pairs:,} (reduction {cs.stats.reduction_ratio:.4%}) | recall "
        f"{ev.recall:.4f}, missed {ev.missed:,} | skipped blocks {len(cs.stats.skipped_blocks)}"
    )

    def stream() -> list[Any]:
        return list(matcher.iter_scores(cs, records, min_score=EDGE_FLOOR))

    kept, t_match = timed(stream)
    _, _, m_match = measure(stream)
    sample = cs.pairs[: min(2_000, len(cs.pairs))]
    lat = []
    for p in sample:
        t0 = time.perf_counter_ns()
        matcher.compare_pair(records[p.left], records[p.right])
        lat.append((time.perf_counter_ns() - t0) / 1_000)
    q = statistics.quantiles(lat, n=100)
    print(
        f"matching   : {t_match:7.2f} s | peak {m_match:7.1f} MiB | {len(cs) / t_match:,.0f} pairs/s | "
        f"compare_pair p50 {q[49]:.1f} µs, p99 {q[98]:.1f} µs | streaming iter_scores, "
        f"{len(kept):,} kept (score >= {EDGE_FLOOR})"
    )
    if len(cs) <= MATERIALIZE_MAX:
        _, _, m_mat = measure(lambda: matcher.score(cs, records))
        print(
            f"  score() materialized + sorted: peak {m_mat:7.1f} MiB "
            f"({m_mat * 2**20 / max(1, len(cs)):,.0f} B/pair)"
        )
    else:
        print(
            f"  score() materialized: not run ({len(cs):,} candidates > {MATERIALIZE_MAX:,}); "
            "use iter_scores at this size"
        )

    edges = edges_from_scores(kept)
    nodes = sorted({k for e in edges for k in (e.a, e.b)})
    print(
        f"resolution : {len(edges):,} edges with score >= {EDGE_FLOOR} over {len(nodes):,} nodes (threshold 0.85)"
    )
    cannot = tuple((p.left, p.right) for p in sample[:50] if p.left.record_id[-1] == "7")
    methods: list[tuple[str, ResolutionPolicy]] = [
        (
            "connected_components",
            ResolutionPolicy("connected_components", 0.85, max_nodes=len(nodes) + 1),
        ),
        (
            "single_linkage + 50 cannot-link",
            ResolutionPolicy("single_linkage", 0.85, cannot_link=cannot, max_nodes=len(nodes) + 1),
        ),
        (
            "one_to_one (component-wise)",
            ResolutionPolicy("one_to_one", 0.85, max_nodes=len(nodes) + 1, max_assignment_size=400),
        ),
    ]
    if len(nodes) <= linkage_max_nodes:
        methods += [
            (
                "average_linkage",
                ResolutionPolicy("average_linkage", 0.85, max_nodes=len(nodes) + 1),
            ),
            (
                "complete_linkage",
                ResolutionPolicy("complete_linkage", 0.85, max_nodes=len(nodes) + 1),
            ),
        ]
    for label, policy in methods:
        try:
            res, t_res = timed(lambda policy=policy: Resolver(policy).resolve(nodes, edges))
            _, _, m_res = measure(lambda policy=policy: Resolver(policy).resolve(nodes, edges))
        except Exception as exc:  # report limits instead of hiding them
            print(f"  {label:<34}: not run - {type(exc).__name__}: {exc}")
            continue
        multi = sum(1 for c in res.clusters if c.size > 1)
        print(
            f"  {label:<34}: {t_res:7.2f} s | peak {m_res:7.1f} MiB | {multi:,} clusters of size > 1 | "
            f"{len(res.conflicts)} conflicts, {len(res.warnings)} warnings"
        )
    if len(nodes) > linkage_max_nodes:
        print(
            f"  average/complete linkage: skipped ({len(nodes):,} nodes > --linkage-max-nodes "
            f"{linkage_max_nodes:,}; agglomerative cost grows super-quadratically)"
        )
    print()


if __name__ == "__main__":
    main()
