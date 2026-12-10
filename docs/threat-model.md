# Threat model and security notes (0.1)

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
| Supply chain | Zero runtime dependencies | Pin build tooling. Verify wheel hashes in Artifactory |

## Not provided
Anonymization, k-anonymity, encryption, key management, access control, audit logging,
verified identity.
