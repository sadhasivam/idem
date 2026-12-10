# ADR-0001: Algorithm-first library, 0.1 scope, zero runtime dependencies

* Status: Accepted (2026-12-10)

## Context
IDEM must serve D&B Phase 2 (address and entity preparation, tokens) and Stripe (standalone
customer tokens). It must stay compute-agnostic, offline and installable from an internal
Artifactory as a wheel.

## Decision
* One distribution (`idem-er`), one import namespace (`idem`), `src/` layout, hatchling build
  backend (build-time only), and **no runtime dependencies**.
* Each operation can be called directly. `EntityPreparer` composes them but is optional.
* 0.1 ships: text primitives, US address preparation, organization normalization, identity
  tokens, mapping/CSV adapters. Nothing from 0.2+ exists as code. No placeholder modules.
* Python ≥ 3.11 (`StrEnum`). Tested on 3.11, 3.12 and 3.14.

## Consequences
* Pure Python performance (see `docs/benchmarks.md`). Rust is deferred until profiling justifies it.
* The algorithm registry arrives in 0.2 together with the first comparators. The 0.1 text
  functions are plain functions in `idem.text`.
