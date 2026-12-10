# Benchmarks

Harness: `benchmarks/bench_preparation.py` (synthetic data, seed 20261210). Re-run on your
target hardware; these numbers are not guarantees.

## 2026-12-10 - developer workstation
* idem 0.1.0, CPython 3.14.10, macOS 27.2.1 arm64, 14 logical CPUs, single thread.
* 50,000 records: 35,018 street, 7,515 PO box, 4,895 rural route (preserved/flagged), 2,572
  unsupported country (FR). 35,040 have an organization name.

| Operation | Throughput | p50 | p99 |
|---|---|---|---|
| `AddressProcessor.validate` | 41,865 rec/s | 23.7 µs | 35.2 µs |
| `Tokenizer.customer` | 284,508 rec/s | 3.3 µs | 4.5 µs |
| `EntityPreparer.prepare` (3 token types) | 20,917 rec/s | 49.2 µs | 71.1 µs |

Streaming `prepare_batch` over a generator: about 11 KiB peak traced (tracemalloc) memory for
50,000 records. Memory does not grow with batch size when `DuplicatePolicy.IGNORE` is used.

Extrapolation such as "12M records ≈ 10 single-core minutes" is arithmetic, not a measurement.
Measure on the target cluster.
