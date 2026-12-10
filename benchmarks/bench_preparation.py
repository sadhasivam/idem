"""Throughput/latency/memory benchmark on synthetic records.

Usage: python benchmarks/bench_preparation.py [--records N] [--seed S]

Reports hardware, Python version and dataset composition. Results are
measurements on the machine that ran them, not guarantees.
"""

from __future__ import annotations

import argparse
import os
import platform
import random
import statistics
import time
import tracemalloc
from collections import Counter
from collections.abc import Iterator

from idem import AddressProcessor, EntityPreparer, PreparationPolicy, Tokenizer, __version__
from idem.contracts import Address, EntityRecord
from idem.identity import TokenType

STREETS = [
    "Main",
    "Oak",
    "Market",
    "Saint John",
    "Park",
    "Elm",
    "Harbor",
    "Washington",
    "Lake",
    "Hill",
]
SUFFIXES = ["Street", "St", "Avenue", "Ave.", "Boulevard", "Road", "Rd", "Lane", "Court", "Drive"]
DIRS = ["", "", "", "North ", "S ", "East "]
UNITS = ["", "", "", " Apt 4B", " Suite 200", " #12", " Unit 7"]
STATES = [
    ("Philadelphia", "PA", "19103"),
    ("Boston", "MA", "02108"),
    ("Portland", "ME", "04101"),
    ("Austin", "TX", "78701"),
]


def synthetic(n: int, seed: int) -> Iterator[tuple[str, EntityRecord]]:
    rng = random.Random(seed)
    for i in range(n):
        city, state, zip5 = rng.choice(STATES)
        roll = rng.random()
        if roll < 0.70:
            kind = "street"
            line = f"{rng.randint(1, 9999)} {rng.choice(DIRS)}{rng.choice(STREETS)} {rng.choice(SUFFIXES)}{rng.choice(UNITS)}"
        elif roll < 0.85:
            kind = "po_box"
            line = f"P.O. Box {rng.randint(1, 99999)}"
        elif roll < 0.95:
            kind = "rural_route"
            line = f"RR {rng.randint(1, 9)} Box {rng.randint(1, 999)}"
        else:
            kind = "unsupported_country"
            line = "1 Rue de Rivoli"
        country = "FR" if kind == "unsupported_country" else "US"
        name = None if rng.random() < 0.3 else f"Synthetic Co {i % 5000}, Inc."
        yield (
            kind,
            EntityRecord(
                address=Address(
                    address_lines=(line,),
                    locality=city,
                    administrative_area=state,
                    postal_code=zip5,
                    country_code=country,
                ),
                organization_name=name,
                source_namespace="bench.source",
                source_record_id=f"{i:09d}",
            ),
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", type=int, default=50_000)
    parser.add_argument("--seed", type=int, default=20261210)
    args = parser.parse_args()

    data = list(synthetic(args.records, args.seed))
    composition = Counter(kind for kind, _ in data)
    records = [r for _, r in data]
    addresses = [r.address for r in records if r.address is not None]

    print(
        f"idem {__version__} | Python {platform.python_version()} ({platform.python_implementation()})"
    )
    print(
        f"platform: {platform.platform()} | machine: {platform.machine()} | cpus: {os.cpu_count()}"
    )
    print(
        f"records: {len(records)} seed={args.seed} composition={dict(composition)} named={sum(1 for r in records if r.organization_name)}"
    )

    processor = AddressProcessor()
    tok = Tokenizer(key=bytes(range(32)), key_version="bench", namespace="bench.idem")
    preparer = EntityPreparer(
        processor=processor,
        tokenizer=tok,
        policy=PreparationPolicy(
            tokens=frozenset({TokenType.SOURCE_RECORD, TokenType.ADDRESS, TokenType.ENTITY_ADDRESS})
        ),
    )

    def run(label: str, fn, items) -> None:  # type: ignore[no-untyped-def]
        latencies = []
        start = time.perf_counter()
        for item in items:
            t0 = time.perf_counter_ns()
            fn(item)
            latencies.append(time.perf_counter_ns() - t0)
        elapsed = time.perf_counter() - start
        q = statistics.quantiles(latencies, n=100)
        print(
            f"{label:28} {len(items) / elapsed:>10,.0f} rec/s | p50 {q[49] / 1000:7.1f} us | p99 {q[98] / 1000:7.1f} us"
        )

    run("address validate", processor.validate, addresses)
    run("customer token", tok.customer, [r.source_record_id for r in records])
    run("prepare (3 token types)", preparer.prepare, records)

    tracemalloc.start()
    count = 0
    for _ in preparer.prepare_batch(r for _, r in synthetic(args.records, args.seed)):
        count += 1
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(
        f"streaming prepare_batch peak traced memory: {peak / 1024:,.0f} KiB over {count} records (generator input)"
    )


if __name__ == "__main__":
    main()
