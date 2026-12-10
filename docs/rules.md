# Rule catalog

Generated from `idem.evidence.RULES` (idem 0.1.0). Severity drives validation status: ERROR → INVALID, WARNING → AMBIGUOUS.

| Rule ID | Severity | Description |
|---|---|---|
| `INPUT.FIELD_TOO_LONG` | ERROR | Field exceeds the configured maximum length; not truncated. |
| `INPUT.TOO_MANY_LINES` | ERROR | More address lines than the configured maximum. |
| `SANITIZE.UNICODE_NORMALIZED` | INFO | Text was converted to Unicode NFC. |
| `SANITIZE.CONTROL_CHARACTER_REPLACED` | INFO | Control characters were replaced by spaces. |
| `SANITIZE.INVISIBLE_CHARACTER_REMOVED` | INFO | Zero-width or byte-order-mark characters were removed. |
| `SANITIZE.EMPTY_FIELD` | INFO | Field was supplied but empty after sanitization; treated as absent. |
| `ADDR.EMPTY` | ERROR | Address contains no content beyond the country code. |
| `ADDR.COUNTRY.MISSING` | ERROR | No country code supplied and no explicit default country policy. |
| `ADDR.COUNTRY.INVALID_FORMAT` | ERROR | Country code is not a two-letter ISO 3166-1 alpha-2 code. |
| `ADDR.COUNTRY.DEFAULT_APPLIED` | INFO | Country code taken from the caller's explicit default policy. |
| `ADDR.COUNTRY.UNSUPPORTED` | ERROR | No address provider is registered for this country. |
| `US.TEXT.PUNCTUATION_REMOVED` | INFO | Safe punctuation (periods, stray dashes) was removed. |
| `US.LINE.UNRECOGNIZED` | WARNING | An address-line segment did not match a supported pattern; preserved. |
| `US.LINE.TOO_MANY_TOKENS` | WARNING | An address-line segment exceeds the bounded parser token limit; preserved. |
| `US.LINE.MULTIPLE_PRIMARY` | WARNING | More than one street or PO box component found; preserved. |
| `US.LINE.MULTIPLE_UNITS` | WARNING | More than one secondary unit found; preserved. |
| `US.LINE.PO_BOX_WITH_UNIT` | WARNING | A PO box was combined with a secondary unit; preserved. |
| `US.FORMAT.RURAL_ROUTE` | WARNING | Rural route format is not supported in this release; preserved. |
| `US.FORMAT.HIGHWAY_CONTRACT` | WARNING | Highway contract route format is not supported; preserved. |
| `US.FORMAT.GENERAL_DELIVERY` | WARNING | General delivery format is not supported; preserved. |
| `US.FORMAT.MILITARY` | WARNING | Military (APO/FPO/DPO) format is not supported; preserved. |
| `US.FORMAT.PUERTO_RICO` | WARNING | Puerto Rico address conventions are not supported; preserved. |
| `US.FORMAT.FREELY_ASSOCIATED_STATE` | WARNING | FM/MH/PW postal addresses are not supported; preserved. |
| `US.FORMAT.INTERSECTION` | WARNING | Intersection-style address is not supported; preserved. |
| `US.FORMAT.CARE_OF` | WARNING | Care-of or attention line is not supported in address lines; preserved. |
| `US.CONFLICT.STRUCTURED_VS_LINES` | WARNING | Structured field and address lines disagree; structured value kept and flagged. |
| `US.PREMISE.INVALID_FORMAT` | ERROR | Premise (house number) has an unsupported format; preserved. |
| `US.UNIT.UNRECOGNIZED` | WARNING | Sub-premise does not match a supported unit designator pattern; preserved. |
| `US.UNIT.MISSING_IDENTIFIER` | ERROR | Unit designator requires an identifier (e.g. APT 4). |
| `US.ADMIN.UNKNOWN` | ERROR | Administrative area is not a recognized USPS state or possession; preserved. |
| `US.POSTAL.INVALID_FORMAT` | ERROR | Postal code is not a 5-digit ZIP or 9-digit ZIP+4; preserved. |
| `US.LOCALITY.INVALID` | ERROR | Locality contains no letters. |
| `US.FIELD.NOT_USED` | INFO | Field is not used by the US provider and is excluded from the standardized output. |
| `US.VALIDATE.MISSING_COMPONENT` | ERROR | A component required for a structurally complete US address is missing. |
| `ORG.EMPTY` | ERROR | Organization name is empty after normalization. |
| `ORG.TOO_LONG` | ERROR | Organization name exceeds the configured maximum length; not truncated. |
| `ORG.PUNCTUATION_REMOVED` | INFO | Safe punctuation (trailing periods, initialism periods, separator commas) was removed. |
| `ORG.LEGAL_SUFFIX_ABBREVIATED` | INFO | Trailing legal form abbreviated under an explicit opt-in policy. |
| `PREP.NO_CONTENT` | ERROR | Record has no address, organization name or source identifier. |
| `PREP.ADDRESS_TOKEN_SKIPPED` | WARNING | Address token not generated: address is not SUCCESS and VALID. |
| `PREP.ENTITY_ADDRESS_TOKEN_SKIPPED_NO_NAME` | INFO | Entity-address token not generated: no organization name (e.g. unknown recipient). |
| `PREP.ENTITY_ADDRESS_TOKEN_SKIPPED` | WARNING | Entity-address token not generated: name or address not usable. |
| `PREP.SOURCE_RECORD_TOKEN_SKIPPED_NO_ID` | INFO | Source-record token not generated: no source record identifier. |
| `PREP.SOURCE_RECORD_TOKEN_SKIPPED` | WARNING | Source-record token not generated: identifier cannot be canonicalized. |
| `PREP.DUPLICATE_SOURCE_ID` | WARNING | Source namespace and record identifier already seen in this batch. |
| `PREP.RECORD_ERROR` | ERROR | Record raised an unexpected error; isolated from the batch. |
