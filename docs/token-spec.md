# Token specification - canonical schema version 1

## Algorithm
```
digest = HMAC-SHA-256(key, payload_bytes)            # RFC 2104, Python hmac/hashlib
token  = base64.urlsafe_b64encode(digest)[:12]       # RFC 4648 section 5 alphabet, ASCII
```
* 12 characters = 72 bits. Case-sensitive. Alphabet `A-Z a-z 0-9 - _`. No padding or prefix.
* `key`: caller-supplied `bytes`, at least 32 bytes. `key_version`: caller label
  `[A-Za-z0-9._-]{1,64}`, returned on `Token` but **not** authenticated.

## Payload encoding
The payload is a concatenation of fields:

| Value | Encoding |
|---|---|
| present string `s` | `len(utf8(s))` in ASCII decimal, then `:`, then `utf8(s)`, then `,` |
| absent (`None`) | `~` (a single byte; it cannot be confused with a length, which always starts with a digit) |

Field sequence: `"idem.token"`, schema version `"1"`, token type, namespace, then:

| Token type | Type-specific fields (in order) |
|---|---|
| `customer` | customer_id |
| `source_record` | source_namespace, source_record_id |
| `address` | country_code, address_type, premise, thoroughfare, sub_premise, post_box, dependent_locality, locality, administrative_area, postal_code |
| `entity_address` | organization_name (normalized, `org-1`), then the 10 address fields |

Each type has a fixed number of fields, so the encoding is prefix-free and can be decoded
without ambiguity.

### Examples (exact bytes)
```
customer, ns=stripe.customer, id=C00123:
10:idem.token,1:1,8:customer,15:stripe.customer,6:C00123,

address, ns=dnb.phase2, "123 North Main Street, Apartment 4B", Philadelphia, PA 19103, US:
10:idem.token,1:1,7:address,10:dnb.phase2,2:US,6:STREET,3:123,9:N MAIN ST,6:APT 4B,~~12:PHILADELPHIA,2:PA,5:19103,
```

### Known-answer vectors (key = bytes 0x00..0x1f)
| Payload | Token |
|---|---|
| customer `C00123`, `stripe.customer` | `yAr08Bxtouyz` |
| customer `0042`, `stripe.customer` | `P_4FZnuPvtmG` |
| source_record `fedex.shipper`/`0042`, `dnb.phase2` | `gw8XigLeECQ_` |
| address example above, `dnb.phase2` | `IIhbzdGQLjfb` |

These are verified in `tests/unit/test_tokenizer.py` against an independent reference
computation.

### Cross-release compatibility vectors
`tests/compat/token_vectors_schema1.json` freezes 65 vectors: exact canonical payload bytes and
token for every token type, including the 46 tokenizable golden US addresses, NFC-equivalent
identifiers, delimiter-like characters and 256-character identifiers. They were recorded once
with `tools/gen_token_vectors.py` (idem 0.3.0, US rules `idem.us.pub28@2024.10-r1`; the first
vector equals the 0.1.0 KAT above). The generator refuses to overwrite the file.
`tests/compat/test_token_compat.py` recomputes every vector on each supported Python version.
A failure is a breaking change to schema `1`: keep the old behaviour, or introduce a new schema
or policy version with its own frozen file.

## Input rules
* **Namespace**: `[a-z0-9]([a-z0-9._-]{0,126}[a-z0-9])?`. Mandatory, no default.
* **Identifiers** (customer_id, source_namespace, source_record_id): must be `str`. NFC
  normalization is applied. Case-sensitive. Rejected if empty, if they have leading or trailing
  whitespace, if they contain Cc/Zl/Zp characters, or if longer than 256 code points.
  Leading zeros are significant (`0042` ≠ `42`).
* **Address**: only an `AddressResult` with `SUCCESS` + `VALID`. Field values are the
  standardized values.
* **Entity address**: an `OrganizationNameResult` with a value, plus a canonicalizable address.

## What changes a token
Key, namespace, token type, schema version, any canonical field value. That includes changes to
US rule tables or organization normalization that alter standardized output. The key-version
*label* does not change tokens.

## Properties and limits
Tokens are pseudonymous: they are **not** anonymous, **not** verified identities, and **not**
proof of a match. Anyone holding the key and a candidate input can recompute a token. Assuming
uniform output, P(any collision among 12M distinct inputs) ≈ n²/2^73 ≈ 1.5e-8. Callers must
detect collisions where uniqueness is required and must never merge records because their
tokens collide. Exchanging only tokens does not let a partner match addresses unless both sides
agree on a compatible linkage protocol (same key, namespace and canonical rules).
Future formats or algorithms need a new schema or policy version.
