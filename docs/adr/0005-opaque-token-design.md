# ADR-0005: Opaque tokens - HMAC-SHA-256, 12-char Base64URL, versioned canonical payload

* Status: Accepted (2026-12-10). The encoding is a proposed default, not a partner contract.

## Decision
* `token = base64url(HMAC-SHA-256(key, canonical_payload))[:12]` (72 bits, case-sensitive,
  alphabet `A-Za-z0-9-_`, no padding or prefix). Only the standard library `hmac` and `hashlib`
  are used.
* The payload is length-prefixed and unambiguous (docs/token-spec.md). It authenticates the
  scheme, schema version `1`, token type, namespace and type-specific fields.
* The key version is **not** in the payload: the key itself provides separation, and relabeling
  a key must not change tokens. Callers store `key_version` in their own metadata.
* Purposes: `customer`, `source_record`, `address`, `entity_address`. The namespace is
  mandatory (no default), so partner scopes are separate unless the caller deliberately shares
  a namespace.
* Key policy (confirmed by the product owner on 2026-12-10): keys must be `bytes`, at least 32
  bytes long. Text keys are rejected to force an explicit encoding.
* Identifier policy (confirmed 2026-12-10): NFC only, case-sensitive, never trimmed. Leading or
  trailing whitespace, empty values and control or line-separator characters are rejected.
  Limit: 256 code points.
* `Tokenizer` refuses to be pickled, so the key is not accidentally shipped inside Spark
  closures. Construct it where it is used (for example inside `mapPartitions`).
* Address canonical fields: country, address type, premise, thoroughfare, sub-premise, PO box,
  dependent locality, locality, administrative area, postal code (as standardized, **including
  ZIP+4 when supplied**). Delivery lines and sub-administrative area are excluded.

## Consequences
* Changing the key, namespace, canonical rules or rule tables can change tokens. The caller
  owns crosswalks and migration.
* Including ZIP+4 favours false distinctions over false equivalences: the same address with and
  without +4 produces different tokens. See the open question in the README.
* Collision probability for 12M distinct inputs is about 1.5e-8 (birthday bound, 2^72), not
  zero. Callers must detect collisions where uniqueness is required.
