# Threat model and security notes (0.1, updated for 0.4)

## Assets
Raw names, addresses and identifiers (PII / confidential). Token keys. Tokens (pseudonymous
identifiers that can be linked).

## Trust boundary
IDEM runs inside the caller's authorized environment. It makes **no network calls**, emits no
telemetry, downloads nothing at runtime, writes no files and does no logging. Tests check this
by static import analysis and by running the full flow with sockets disabled.

## Threats and mitigations
| Threat | Mitigation in 0.1 | Residual / caller responsibility |
|---|---|---|
| PII leaking into logs, errors, reprs | No logging. Static issue messages. Exceptions name fields only. Custom `__repr__` shows only which fields are present | Callers must not log `standardized` field values or raw inputs |
| Key disclosure | Key never in repr. Tokenizer refuses pickling. Key copied to immutable `bytes` | Key storage, rotation and access control (for example a Databricks secret scope) are the caller's job. Python cannot securely wipe memory |
| Dictionary attack on tokens (low-entropy inputs such as customer IDs or addresses) | HMAC with a ≥ 32-byte secret key; without the key, tokens cannot be recomputed | Anyone holding the key can confirm guesses. Restrict key access. Use separate keys per partner |
| Cross-partner linkage | Mandatory namespace; token type is in the payload | Use distinct namespaces **and** keys per partner. Sharing either enables linkage |
| Token collision causing a false merge | Documented probability (~1.5e-8 at 12M) | Callers must detect collisions and never merge on them |
| Canonicalization ambiguity (same token for different inputs) | Length-prefixed, fixed-arity encoding. Identifiers never trimmed | - |
| Unexpected token change after an upgrade | Versions reported on every result (sdk, provider, rules, canonical schema) | Caller keeps crosswalks and plans migrations |
| Resource exhaustion from huge inputs | Per-field length limit (256), line limit (6), parser token limit (24), checked before processing | Batch sizing is up to the caller |
| Deserializing untrusted code | No pickle or eval. Rule data is JSON shipped inside the package | - |
| Untrusted model artifacts (0.4) | `FellegiSunterModel.from_json` parses JSON only, rebuilds the comparator from declarative entries, binds custom functions and predicates only from caller mappings, and verifies the comparator and model fingerprints. The Lab import is limited to 64 KB. Frequency counts are not exported by default | A tampered artifact with a re-computed fingerprint is not detected. Treat model files like code-adjacent configuration: review them and sign or store them in a controlled location |
| Re-identification from model artifacts (0.4) | Exports contain parameters, levels, prior and a summary digest. Record values and frequency counts are absent by default; repr and errors never show values | Frequency counts (`include_frequency_values=True`) and TF-IDF vocabularies reveal names and identifiers. Export them only under the same controls as the raw data |
| Learned weights leaking labels (0.4) | Labelled estimation uses only the labels the caller provides; unlabelled pairs are never negatives by default | Labelled m/u derived from a small or non-representative sample can encode that sample's bias; check the warnings and held-out evaluation |
| Supply chain | Zero runtime dependencies | Pin build tooling. Verify wheel hashes in Artifactory |

## Not provided
Anonymization, k-anonymity, encryption, key management, access control, audit logging,
verified identity.
