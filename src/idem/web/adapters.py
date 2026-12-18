"""Thin presentation adapters between IDEM Lab and the public SDK API.

Pure Python, no UI imports, so every function here is unit-testable and its
output can be compared with direct SDK calls. Nothing in this module implements
normalization, matching or tokenization logic: it calls the SDK and reshapes
results for display. ``char_diff`` (difflib opcodes) is used only to highlight
changes visually; it never produces scores.
"""

from __future__ import annotations

import csv
import dataclasses
import difflib
import html
import inspect
import io
import json
import os
import platform
import random
import re
import statistics
import threading
import time
import tracemalloc
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

import idem
from idem import algorithms
from idem import text as idem_text
from idem.address.processor import AddressProcessor
from idem.blocking import (
    CandidateGenerator,
    CompositeBlock,
    ExactBlock,
    InvertedIndexBlock,
    PhoneticBlock,
    PrefixBlock,
    SortedNeighborhood,
)
from idem.comparison import Comparator
from idem.contracts import Address, EntityRecord
from idem.errors import CanonicalizationError, ConfigurationError, InputTypeError, KeyPolicyError
from idem.evaluation import split_entity_disjoint, sweep
from idem.identity import (
    MIN_KEY_BYTES,
    TOKEN_LENGTH,
    CanonicalPayload,
    Tokenizer,
    TokenType,
    address_payload,
    customer_payload,
    entity_address_payload,
    source_record_payload,
)
from idem.matching import DeterministicMatcher, Matcher
from idem.organization import LegalSuffixPolicy, OrganizationNamePolicy, normalize_organization_name
from idem.preparation import EntityPreparer, PreparationPolicy
from idem.probabilistic import FellegiSunterModel, TermFrequency, fit_em, fit_labeled
from idem.resolution import Resolver, UnionFind, assign, connected_components, decisions_to_edges

# ---------------------------------------------------------------------------
# Limits enforced by the web layer (in addition to SDK input limits)
# ---------------------------------------------------------------------------
MAX_TEXT_CHARS = 2_000
MAX_JSON_CHARS = 10_000
MAX_CODE_POINTS = 120
BENCH_MAX_RECORDS = 20_000
BENCH_MAX_REPETITIONS = 5
BENCH_TIMEOUT_S = 120.0
LAB_NAMESPACE = "idem.lab"
LAB_KEY_VERSION = "lab-session"


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------
def to_jsonable(obj: Any) -> Any:
    """Convert SDK contracts (frozen dataclasses, enums, tuples) to JSON-safe data."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, bytes):
        return obj.hex()
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, Mapping):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (frozenset, set)):
        return sorted(to_jsonable(v) for v in obj)
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    raise TypeError(f"cannot serialize {type(obj).__name__}")


def to_json(obj: Any) -> str:
    return json.dumps(to_jsonable(obj), indent=2, ensure_ascii=False)


def issue_rows(issues: Sequence[Any]) -> list[dict[str, str]]:
    return [
        {
            "id": str(i),
            "rule_id": x.rule_id,
            "severity": x.severity.value,
            "field": x.field or "",
            "message": x.message,
        }
        for i, x in enumerate(issues)
    ]


def code_points(text: str, limit: int = MAX_CODE_POINTS) -> tuple[list[dict[str, str]], bool]:
    rows = []
    for index, ch in enumerate(text[:limit]):
        rows.append(
            {
                "id": str(index),
                "char": ch if unicodedata.category(ch)[0] not in "CZ" else "·",
                "code": f"U+{ord(ch):04X}",
                "name": unicodedata.name(ch, "<unnamed>"),
                "category": unicodedata.category(ch),
            }
        )
    return rows, len(text) > limit


def char_diff(before: str, after: str) -> list[tuple[Literal["equal", "insert", "delete"], str]]:
    """Visual diff segments (difflib opcodes). Presentation only - never a score."""
    out: list[tuple[Literal["equal", "insert", "delete"], str]] = []
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            out.append(("equal", before[i1:i2]))
        else:
            if i2 > i1:
                out.append(("delete", before[i1:i2]))
            if j2 > j1:
                out.append(("insert", after[j1:j2]))
    return out


def diff_html(segments: Sequence[tuple[str, str]]) -> str:
    """Render diff segments as escaped HTML (untrusted text is always escaped)."""
    parts = []
    for tag, chunk in segments:
        safe = html.escape(chunk)
        if tag == "insert":
            parts.append(f"<ins>{safe}</ins>")
        elif tag == "delete":
            parts.append(f"<del>{safe}</del>")
        else:
            parts.append(safe)
    return f'<div class="idem-diff">{"".join(parts) or "&nbsp;"}</div>'


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: Any) -> str:
    """Neutralize spreadsheet formula injection in exported cells."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def rows_to_csv(columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([csv_safe(c) for c in columns])
    for row in rows:
        writer.writerow([csv_safe(row.get(c)) for c in columns])
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Text normalization
# ---------------------------------------------------------------------------
Level = Literal["lossless", "normalizing", "lossy"]


@dataclass(frozen=True, slots=True)
class TextStep:
    key: str
    label: str
    call: str
    level: Level
    description: str
    param_label: str | None = None
    terminal: bool = False


TEXT_STEPS: dict[str, TextStep] = {
    s.key: s
    for s in (
        TextStep("nfc", "Unicode NFC", "nfc", "lossless", "Canonical composition (IDEM default)."),
        TextStep("nfd", "Unicode NFD", "nfd", "lossless", "Canonical decomposition."),
        TextStep(
            "nfkc",
            "Unicode NFKC",
            "nfkc",
            "lossy",
            "Compatibility composition: folds ligatures, superscripts, full-width forms.",
        ),
        TextStep("nfkd", "Unicode NFKD", "nfkd", "lossy", "Compatibility decomposition."),
        TextStep(
            "casefold", "Casefold", "casefold", "lossy", "Unicode full case folding (e.g. ß → ss)."
        ),
        TextStep(
            "whitespace",
            "Collapse whitespace",
            "collapse_whitespace",
            "normalizing",
            "Trim and collapse Unicode whitespace.",
        ),
        TextStep(
            "control",
            "Replace control characters",
            "replace_control_characters",
            "normalizing",
            "Category Cc → space.",
        ),
        TextStep(
            "invisible",
            "Remove invisible characters",
            "remove_invisible_characters",
            "normalizing",
            "Remove ZWSP, word joiner, BOM (ZWJ/ZWNJ kept).",
        ),
        TextStep(
            "strip",
            "Strip characters",
            "strip_characters",
            "lossy",
            "Remove every listed character.",
            "Characters to remove",
        ),
        TextStep(
            "substitute",
            "Token substitution",
            "substitute_tokens",
            "lossy",
            "Whole-token dictionary substitution on whitespace tokens.",
            "Pairs FROM=TO; FROM2=TO2",
        ),
        TextStep(
            "tokenize",
            "Whitespace tokenization",
            "tokenize_whitespace",
            "normalizing",
            "Split on Unicode whitespace (terminal step).",
            None,
            True,
        ),
    )
}


@dataclass(frozen=True, slots=True)
class TextStage:
    key: str
    label: str
    level: Level
    output: str
    changed: bool
    detail: str
    tokens: tuple[str, ...] | None = None


def parse_substitutions(spec: str) -> dict[str, str]:
    table: dict[str, str] = {}
    for part in spec.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError("substitutions must look like FROM=TO; FROM2=TO2")
        src, dst = (x.strip() for x in part.split("=", 1))
        if not src:
            raise ValueError("substitution source token is empty")
        table[src] = dst
    return table


def run_text_pipeline(text: str, steps: Sequence[tuple[str, str]]) -> list[TextStage]:
    """Apply SDK text functions in order. ``steps`` is ``[(step_key, param), ...]``."""
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"input exceeds {MAX_TEXT_CHARS} characters")
    stages: list[TextStage] = []
    current = text
    for index, (key, param) in enumerate(steps):
        step = TEXT_STEPS.get(key)
        if step is None:
            raise ValueError(f"unknown step {key!r}")
        if step.terminal and index != len(steps) - 1:
            raise ValueError("tokenization must be the last step")
        detail = ""
        tokens = None
        if key == "control":
            out, count = idem_text.replace_control_characters(current)
            detail = f"{count} replaced"
        elif key == "invisible":
            out, count = idem_text.remove_invisible_characters(current)
            detail = f"{count} removed"
        elif key == "strip":
            out = idem_text.strip_characters(current, param)
        elif key == "substitute":
            table = parse_substitutions(param)
            tokens_in = idem_text.tokenize_whitespace(current)
            out = " ".join(idem_text.substitute_tokens(tokens_in, table))
            detail = "applied to whitespace tokens, re-joined with single spaces"
        elif key == "tokenize":
            tokens = idem_text.tokenize_whitespace(current)
            out = " | ".join(tokens)
            detail = f"{len(tokens)} tokens"
        else:
            out = getattr(idem_text, step.call)(current)
        stages.append(TextStage(key, step.label, step.level, out, out != current, detail, tokens))
        if tokens is None:
            current = out
    return stages


def text_snippet(steps: Sequence[tuple[str, str]], text: str | None) -> str:
    lines = [
        "from idem import text",
        "",
        f"value = {text!r}" if text is not None else 'value = "<your text>"',
    ]
    for key, param in steps:
        step = TEXT_STEPS[key]
        if key in ("control", "invisible"):
            lines.append(f"value, _count = text.{step.call}(value)")
        elif key == "strip":
            lines.append(f"value = text.strip_characters(value, {param!r})")
        elif key == "substitute":
            lines.append(
                f"value = ' '.join(text.substitute_tokens(text.tokenize_whitespace(value), {parse_substitutions(param)!r}))"
            )
        elif key == "tokenize":
            lines.append("tokens = text.tokenize_whitespace(value)")
        else:
            lines.append(f"value = text.{step.call}(value)")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Address
# ---------------------------------------------------------------------------
ADDRESS_FORM_FIELDS = (
    ("premise", "Premise (house number)"),
    ("sub_premise", "Sub-premise (unit)"),
    ("thoroughfare", "Thoroughfare (street)"),
    ("locality", "Locality (city)"),
    ("administrative_area", "Administrative area (state)"),
    ("postal_code", "Postal code"),
    ("country_code", "Country (ISO alpha-2)"),
)


def build_address(form: Mapping[str, Any], mode: str) -> Address:
    """Build an :class:`Address` from form values. Blank fields are treated as absent."""

    def val(name: str) -> str | None:
        raw = form.get(name)
        if raw is None:
            return None
        if not isinstance(raw, str):
            raise InputTypeError(f"{name} must be text")
        return raw if raw != "" else None

    lines: tuple[str, ...] = ()
    if mode in ("lines", "both"):
        raw_lines = form.get("address_lines") or ""
        if not isinstance(raw_lines, str):
            raise InputTypeError("address_lines must be text")
        lines = tuple(line for line in raw_lines.splitlines() if line != "")
    structured = mode in ("structured", "both")
    return Address(
        address_lines=lines,
        premise=val("premise") if structured else None,
        sub_premise=val("sub_premise") if structured else None,
        thoroughfare=val("thoroughfare") if structured else None,
        locality=val("locality"),
        administrative_area=val("administrative_area"),
        postal_code=val("postal_code"),
        country_code=val("country_code"),
    )


def decode_payload(data: bytes) -> list[str | None]:
    """Split a canonical payload (docs/token-spec.md) into its fields for display."""
    fields: list[str | None] = []
    i = 0
    while i < len(data):
        if data[i : i + 1] == b"~":
            fields.append(None)
            i += 1
            continue
        colon = data.index(b":", i)
        length = int(data[i:colon])
        start = colon + 1
        fields.append(data[start : start + length].decode("utf-8"))
        if data[start + length : start + length + 1] != b",":
            raise ValueError("malformed payload")
        i = start + length + 1
    return fields


def payload_view(payload: CanonicalPayload) -> dict[str, Any]:
    data = payload.to_bytes()
    return {
        "token_type": payload.token_type.value,
        "namespace": payload.namespace,
        "schema_version": payload.schema_version,
        "encoding": "UTF-8, length-prefixed fields; absent = ~",
        "text": data.decode("utf-8"),
        "hex": data.hex(" "),
        "length_bytes": len(data),
        "fields": decode_payload(data),
    }


def run_address(address: Address, processor: AddressProcessor | None = None) -> dict[str, Any]:
    proc = processor or AddressProcessor()
    sanitized = proc.sanitize(address)
    normalized = proc.normalize(address)
    result = proc.validate(address)
    canonical: dict[str, Any] | None = None
    reason = None
    if result.is_canonicalizable:
        canonical = payload_view(address_payload(LAB_NAMESPACE, result))
    else:
        reason = (
            f"Not canonicalizable: operation {result.status.value}, validation "
            f"{result.validation_status.value}. Address tokens require SUCCESS and VALID."
        )
    std = result.standardized
    components: list[dict[str, str]] = []
    if std is not None:
        for name in (
            "address_type",
            "premise",
            "thoroughfare",
            "sub_premise",
            "post_box",
            "locality",
            "administrative_area",
            "postal_code",
            "country_code",
        ):
            value = getattr(std, name)
            if name == "address_type":
                value = std.address_type.value
            if value is not None:
                components.append(
                    {"id": name, "component": name, "value": value, "source": "standardized"}
                )
        for key, value in std.components:
            components.append(
                {"id": f"c:{key}", "component": key, "value": value, "source": "parsed"}
            )
    return {
        "result": result,
        "raw": to_jsonable(address),
        "sanitized": to_jsonable(sanitized.address) if sanitized.address else None,
        "sanitize_status": sanitized.status.value,
        "normalized": to_jsonable(normalized.address) if normalized.address else None,
        "standardized": to_jsonable(std) if std else None,
        "components": components,
        "issues": issue_rows(result.issues),
        "canonical": canonical,
        "canonical_reason": reason,
    }


def address_snippet(address: Address, include_values: bool) -> str:
    def lit(v: Any, placeholder: str) -> str:
        return repr(v) if include_values else repr(placeholder)

    args = []
    if address.address_lines:
        if include_values:
            args.append(f"    address_lines={address.address_lines!r},")
        else:
            args.append(
                "    address_lines=("
                + ", ".join(repr(f"<line {i + 1}>") for i in range(len(address.address_lines)))
                + ",),"
            )
    for name, _label in ADDRESS_FORM_FIELDS:
        value = getattr(address, name)
        if value is not None:
            shown = repr(value) if name == "country_code" else lit(value, f"<{name}>")
            args.append(f"    {name}={shown},")
    return "\n".join(
        [
            "from idem import AddressProcessor",
            "from idem.contracts import Address",
            "",
            "address = Address(",
            *args,
            ")",
            "result = AddressProcessor().validate(address)",
            "print(result.status, result.validation_status, result.verification_status)",
            "print(result.standardized.delivery_lines if result.standardized else None)",
        ]
    )


# ---------------------------------------------------------------------------
# Organization
# ---------------------------------------------------------------------------
ORG_POLICIES = {
    LegalSuffixPolicy.PRESERVE.value: "Preserve legal suffixes (default)",
    LegalSuffixPolicy.ABBREVIATE_US.value: "Abbreviate trailing US legal forms (opt-in)",
}


def run_organization(name: str, policy_value: str) -> dict[str, Any]:
    policy = OrganizationNamePolicy(legal_suffix=LegalSuffixPolicy(policy_value))
    result = normalize_organization_name(name, policy)
    return {
        "result": result,
        "diff": char_diff(name, result.value or ""),
        "issues": issue_rows(result.issues),
        "suffix_abbreviated": "ORG.LEGAL_SUFFIX_ABBREVIATED" in result.rule_ids,
    }


def organization_snippet(name: str, policy_value: str, include_values: bool) -> str:
    shown = repr(name) if include_values else repr("<organization name>")
    return "\n".join(
        [
            "from idem.organization import LegalSuffixPolicy, OrganizationNamePolicy, normalize_organization_name",
            "",
            f"policy = OrganizationNamePolicy(legal_suffix=LegalSuffixPolicy({policy_value!r}))",
            f"result = normalize_organization_name({shown}, policy)",
            "print(result.status, result.value, result.rule_ids)",
        ]
    )


# ---------------------------------------------------------------------------
# Canonicalization
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class FieldError:
    field: str
    message: str


_ADDRESS_JSON_KEYS = {
    "address_lines",
    "premise",
    "sub_premise",
    "thoroughfare",
    "dependent_locality",
    "locality",
    "administrative_area",
    "sub_administrative_area",
    "postal_code",
    "country_code",
}
_TOP_KEYS = {
    "customer": {"token_type", "namespace", "customer_id"},
    "source_record": {"token_type", "namespace", "source_namespace", "source_record_id"},
    "address": {"token_type", "namespace", "address"},
    "entity_address": {"token_type", "namespace", "organization_name", "address"},
}


def _address_from_json(value: Any, errors: list[FieldError]) -> Address | None:
    if not isinstance(value, dict):
        errors.append(FieldError("address", "must be a JSON object"))
        return None
    unknown = sorted(set(value) - _ADDRESS_JSON_KEYS)
    for key in unknown:
        errors.append(FieldError(f"address.{key}", "unknown field"))
    lines = value.get("address_lines", [])
    if lines is None:
        lines = []
    if not isinstance(lines, list) or any(not isinstance(x, str) for x in lines):
        errors.append(FieldError("address.address_lines", "must be a list of strings"))
        lines = []
    kwargs: dict[str, str | None] = {}
    for key in _ADDRESS_JSON_KEYS - {"address_lines"}:
        item = value.get(key)
        if item is not None and not isinstance(item, str):
            errors.append(FieldError(f"address.{key}", "must be a string or null"))
            item = None
        kwargs[key] = item
    if errors:
        return None
    return Address(address_lines=tuple(lines), **kwargs)


def parse_canonical_input(
    text: str, processor: AddressProcessor | None = None
) -> tuple[dict[str, Any] | None, list[FieldError]]:
    """Parse a JSON description of a token payload and build it with SDK functions."""
    if len(text) > MAX_JSON_CHARS:
        return None, [FieldError("$", f"input exceeds {MAX_JSON_CHARS} characters")]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, [FieldError("$", f"invalid JSON at line {exc.lineno}, column {exc.colno}")]
    if not isinstance(data, dict):
        return None, [FieldError("$", "must be a JSON object")]
    token_type = data.get("token_type")
    if token_type not in _TOP_KEYS:
        return None, [FieldError("token_type", f"must be one of {sorted(_TOP_KEYS)}")]
    errors = [FieldError(k, "unknown field") for k in sorted(set(data) - _TOP_KEYS[token_type])]
    errors += [FieldError(k, "required") for k in sorted(_TOP_KEYS[token_type] - set(data))]
    for key in _TOP_KEYS[token_type] - {"address"}:
        if key in data and not isinstance(data[key], str):
            errors.append(FieldError(key, "must be a string"))
    if errors:
        return None, errors
    namespace = data["namespace"]
    try:
        if token_type == "customer":
            payload = customer_payload(namespace, data["customer_id"])
            extra: dict[str, Any] = {}
        elif token_type == "source_record":
            payload = source_record_payload(
                namespace, data["source_namespace"], data["source_record_id"]
            )
            extra = {}
        else:
            address = _address_from_json(data["address"], errors)
            if address is None:
                return None, errors
            result = (processor or AddressProcessor()).validate(address)
            extra = {
                "address_status": result.status.value,
                "validation_status": result.validation_status.value,
                "address_rule_ids": list(result.rule_ids),
            }
            if not result.is_canonicalizable:
                return None, [
                    FieldError(
                        "address",
                        f"not canonicalizable (operation {result.status.value}, "
                        f"validation {result.validation_status.value}; rules: "
                        f"{', '.join(result.rule_ids) or 'none'})",
                    )
                ]
            if token_type == "address":
                payload = address_payload(namespace, result)
            else:
                org = normalize_organization_name(data["organization_name"])
                if org.value is None:
                    return None, [
                        FieldError("organization_name", f"not usable ({', '.join(org.rule_ids)})")
                    ]
                payload = entity_address_payload(namespace, org, result)
                extra["organization_normalized"] = org.value
    except ConfigurationError as exc:
        return None, [FieldError("namespace", str(exc))]
    except (CanonicalizationError, InputTypeError) as exc:
        field_name = str(exc).split(" ", 1)[0]
        return None, [FieldError(field_name, str(exc))]
    view = payload_view(payload)
    view.update(extra)
    return view, []


def compare_payloads(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    fa, fb = a["fields"], b["fields"]
    rows = []
    for index in range(max(len(fa), len(fb))):
        va = fa[index] if index < len(fa) else "(missing)"
        vb = fb[index] if index < len(fb) else "(missing)"
        rows.append(
            {
                "id": str(index),
                "position": index,
                "a": "~ (absent)" if va is None else va,
                "b": "~ (absent)" if vb is None else vb,
                "same": "yes" if va == vb else "no",
            }
        )
    return {"equal": a["text"] == b["text"], "rows": rows}


# ---------------------------------------------------------------------------
# Opaque identifiers
# ---------------------------------------------------------------------------
TOKEN_ALPHABET = re.compile(r"[A-Za-z0-9_-]+")


def opaque_token(
    key: bytes, namespace: str, token_type: str, identifier: str, source_namespace: str = ""
) -> dict[str, Any]:
    """Generate one token with the SDK Tokenizer. Errors are returned, never raised."""
    try:
        tokenizer = Tokenizer(key=key, key_version=LAB_KEY_VERSION, namespace=namespace)
        if token_type == TokenType.CUSTOMER.value:
            token = tokenizer.customer(identifier)
        elif token_type == TokenType.SOURCE_RECORD.value:
            token = tokenizer.source_record(source_namespace, identifier)
        else:
            return {
                "error": "Only customer and source_record tokens take a plain identifier here; "
                "use the Address workbench for address tokens."
            }
    except KeyPolicyError as exc:
        return {"error": f"Key policy: {exc}"}
    except (ConfigurationError, CanonicalizationError, InputTypeError) as exc:
        return {"error": str(exc)}
    return {
        "value": token.value,
        "length": len(token.value),
        "alphabet_ok": bool(TOKEN_ALPHABET.fullmatch(token.value)),
        "token_type": token.token_type,
        "namespace": token.namespace,
        "key_version": token.key_version,
        "schema_version": token.schema_version,
    }


def opaque_snippet(token_type: str, namespace: str) -> str:
    call = (
        'tokenizer.customer("<customer-id>")'
        if token_type == "customer"
        else 'tokenizer.source_record("<source-namespace>", "<source-record-id>")'
    )
    return "\n".join(
        [
            "from idem import Tokenizer",
            "",
            "# Supply your own key bytes (>= 32) from an approved secret store. Never hard-code keys.",
            f'tokenizer = Tokenizer(key=key_bytes, key_version="<key-version>", namespace={namespace!r})',
            f"token = {call}",
            "print(token.value, token.key_version)",
        ]
    )


def collision_probability(n: int, bits: int = TOKEN_LENGTH * 6) -> float:
    """Birthday-bound approximation n^2 / 2^(bits+1); display only."""
    return min(1.0, n * n / float(2 ** (bits + 1)))


# ---------------------------------------------------------------------------
# Capabilities and catalog
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Capability:
    family: str
    name: str
    status: Literal["implemented", "planned", "unavailable"]
    release: str
    screen: str | None
    api: str | None = None
    signature: str = ""
    summary: str = ""
    backend: str = ""


_IMPLEMENTED: tuple[tuple[str, str, str, Callable[..., Any] | None, str | None, str], ...] = (
    (
        "Text",
        "Control characters",
        "idem.text.replace_control_characters",
        getattr(idem_text, "replace_control_characters", None),
        "text",
        "python",
    ),
    (
        "Text",
        "Invisible characters",
        "idem.text.remove_invisible_characters",
        getattr(idem_text, "remove_invisible_characters", None),
        "text",
        "python",
    ),
    (
        "Text",
        "Character strip",
        "idem.text.strip_characters",
        getattr(idem_text, "strip_characters", None),
        "text",
        "python",
    ),
    (
        "Text",
        "Dictionary substitution",
        "idem.text.substitute_tokens",
        getattr(idem_text, "substitute_tokens", None),
        "text",
        "python",
    ),
    (
        "Text",
        "Token n-grams",
        "idem.text.token_ngrams",
        getattr(idem_text, "token_ngrams", None),
        "text",
        "python",
    ),
    (
        "Address",
        "Address processing",
        "idem.AddressProcessor.validate",
        AddressProcessor.validate,
        "address",
        "python",
    ),
    (
        "Organization",
        "Organization-name normalization",
        "idem.organization.normalize_organization_name",
        normalize_organization_name,
        "organization",
        "python",
    ),
    (
        "Identity",
        "Canonical token payload (schema 1)",
        "idem.identity.customer_payload",
        customer_payload,
        "canonicalization",
        "python",
    ),
    (
        "Identity",
        "HMAC-SHA-256 12-char Base64URL token",
        "idem.Tokenizer",
        Tokenizer,
        "opaque",
        "stdlib hmac/hashlib",
    ),
    (
        "Preparation",
        "Composed entity preparation",
        "idem.EntityPreparer.prepare",
        EntityPreparer.prepare,
        None,
        "python",
    ),
    ("Blocking", "Exact block", "idem.blocking.ExactBlock", ExactBlock, "blocking", "python"),
    (
        "Blocking",
        "Composite block",
        "idem.blocking.CompositeBlock",
        CompositeBlock,
        "blocking",
        "python",
    ),
    ("Blocking", "Prefix block", "idem.blocking.PrefixBlock", PrefixBlock, "blocking", "python"),
    (
        "Blocking",
        "Phonetic block",
        "idem.blocking.PhoneticBlock",
        PhoneticBlock,
        "blocking",
        "python",
    ),
    (
        "Blocking",
        "Multi-pass (rule union)",
        "idem.blocking.CandidateGenerator",
        CandidateGenerator,
        "blocking",
        "python",
    ),
    (
        "Blocking",
        "Sorted neighborhood",
        "idem.blocking.SortedNeighborhood",
        SortedNeighborhood,
        "blocking",
        "python",
    ),
    (
        "Blocking",
        "Inverted index",
        "idem.blocking.InvertedIndexBlock",
        InvertedIndexBlock,
        "blocking",
        "python",
    ),
    (
        "Matching",
        "Deterministic rules",
        "idem.matching.DeterministicMatcher",
        DeterministicMatcher,
        "matching",
        "python",
    ),
    ("Matching", "Weighted similarity", "idem.matching.Matcher", Matcher, "matching", "python"),
    ("Resolution", "Union-Find", "idem.resolution.UnionFind", UnionFind, "resolution", "python"),
    (
        "Resolution",
        "Connected components",
        "idem.resolution.connected_components",
        connected_components,
        "resolution",
        "python",
    ),
    (
        "Resolution",
        "Single linkage (constrained)",
        "idem.resolution.Resolver",
        Resolver,
        "resolution",
        "python",
    ),
    (
        "Resolution",
        "Complete linkage",
        "idem.resolution.Resolver",
        Resolver,
        "resolution",
        "python",
    ),
    ("Resolution", "Average linkage", "idem.resolution.Resolver", Resolver, "resolution", "python"),
    (
        "Resolution",
        "Hungarian assignment",
        "idem.resolution.assign",
        assign,
        "resolution",
        "python",
    ),
    (
        "Comparison",
        "Comparison levels and vectors (ordered, missing kept separate)",
        "idem.comparison.Comparator",
        Comparator,
        "comparison",
        "python",
    ),
    (
        "Probabilistic",
        "Fellegi–Sunter posterior (explicit parameters, JSON artifacts)",
        "idem.probabilistic.FellegiSunterModel",
        FellegiSunterModel,
        "model",
        "python",
    ),
    (
        "Probabilistic",
        "Labelled m/u estimation (pseudocount smoothing)",
        "idem.probabilistic.fit_labeled",
        fit_labeled,
        "model",
        "python",
    ),
    (
        "Probabilistic",
        "Penalized EM (seeded multi-start, convergence status)",
        "idem.probabilistic.fit_em",
        fit_em,
        "model",
        "python",
    ),
    (
        "Probabilistic",
        "Term-frequency adjustment (exact agreement only)",
        "idem.probabilistic.TermFrequency",
        TermFrequency,
        "model",
        "python",
    ),
    (
        "Evaluation",
        "Threshold sweep, ROC/PR, Brier, reliability, recall split",
        "idem.evaluation.sweep",
        sweep,
        "evaluation",
        "python",
    ),
    (
        "Evaluation",
        "Entity-disjoint split",
        "idem.evaluation.split_entity_disjoint",
        split_entity_disjoint,
        "evaluation",
        "python",
    ),
    (
        "Resolution",
        "Decisions to edges (score type and fingerprint checked)",
        "idem.resolution.decisions_to_edges",
        decisions_to_edges,
        "resolution",
        "python",
    ),
)

_REGISTRY_SCREENS = {
    "similarity": "similarity",
    "distance": "similarity",
    "phonetic": "phonetics",
    "text": "text",
}
_FAMILY_LABELS = {
    "character": "Character comparison",
    "token": "Token/vector comparison",
    "phonetic": "Phonetics",
    "text": "Text",
}

#: Planned catalog (docs/roadmap-matrix.md). No code exists for these in the SDK.
PLANNED: tuple[tuple[str, str, str, str | None], ...] = tuple(
    (fam, name, rel, screen)
    for fam, rel, screen, names in (
        ("Text", "0.4", "text", ["Script-aware transliteration"]),
        ("Retrieval signatures", "0.4", None, ["SimHash", "MinHash"]),
        ("Sequence alignment", "0.4", "similarity", ["Needleman–Wunsch", "Smith–Waterman"]),
        (
            "Advanced comparison",
            "0.4",
            "similarity",
            ["Weighted ratio"],
        ),
        (
            "Phonetics",
            "0.4",
            "phonetics",
            [
                "Refined Soundex",
                "Match Rating Approach",
                "Daitch–Mokotoff Soundex",
                "Cologne Phonetics",
            ],
        ),
        (
            "Approximate blocking",
            "0.4",
            "blocking",
            ["Canopy clustering", "Locality-sensitive hashing", "MinHash LSH"],
        ),
        (
            "Statistical matching",
            "0.4",
            "matching",
            [
                "Bayesian record linkage",
                "Logistic regression",
                "Decision trees",
            ],
        ),
        ("Advanced matching", "0.6", "matching", ["Gradient boosting"]),
        (
            "Resolution",
            "0.5",
            "resolution",
            [
                "Hierarchical clustering (dendrogram output)",
                "Maximum weight matching (general graphs)",
            ],
        ),
        ("Resolution", "0.6", "resolution", ["DBSCAN"]),
    )
    for name in names
)


_V01_IDS = {
    "text.nfc",
    "text.nfd",
    "text.nfkc",
    "text.nfkd",
    "text.casefold",
    "text.collapse_whitespace",
    "text.tokenize_whitespace",
}


def _signature(obj: Callable[..., Any] | None) -> str:
    if obj is None:
        return ""
    try:
        return str(inspect.signature(obj))
    except (TypeError, ValueError):
        return ""


def _summary(obj: Any) -> str:
    doc = inspect.getdoc(obj) or ""
    return doc.strip().splitlines()[0] if doc.strip() else ""


def capabilities() -> list[Capability]:
    caps: list[Capability] = []
    for spec in algorithms.list():
        caps.append(
            Capability(
                _FAMILY_LABELS.get(spec.family, spec.family),
                spec.name,
                "implemented",
                "0.2" if spec.id not in _V01_IDS else "0.1",
                _REGISTRY_SCREENS.get(spec.category),
                f"idem.algorithms: {spec.id}",
                _signature(spec.function),
                spec.notes or _summary(spec.function),
                spec.backend,
            )
        )
    for family, name, api, obj, screen, backend in _IMPLEMENTED:
        status: Literal["implemented", "unavailable"] = (
            "implemented" if obj is not None else "unavailable"
        )
        release = (
            "0.1"
            if family in ("Text", "Address", "Organization", "Identity", "Preparation")
            else ("0.3" if family in ("Blocking", "Matching") else "0.5 (subset)")
        )
        if name == "Token n-grams":
            release = "0.2"
        caps.append(
            Capability(
                family, name, status, release, screen, api, _signature(obj), _summary(obj), backend
            )
        )
    for family, name, release, screen in PLANNED:
        caps.append(Capability(family, name, "planned", release, screen))
    return caps


def providers() -> list[dict[str, str]]:
    proc = AddressProcessor()
    rows = []
    for code in proc.registry.countries:
        provider = proc.registry.get(code)
        assert provider is not None
        rows.append(
            {
                "id": code,
                "country": code,
                "provider": provider.provider_id,
                "version": provider.provider_version,
                "rules": provider.rules_version,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Benchmarks (thin runner over public SDK calls)
# ---------------------------------------------------------------------------
BENCH_OPERATIONS: dict[str, str] = {
    "address.validate": "AddressProcessor.validate",
    "organization.normalize": "normalize_organization_name",
    "identity.customer": "Tokenizer.customer",
    "preparation.prepare": "EntityPreparer.prepare (3 token types)",
}


class BenchmarkCancelled(Exception):
    pass


@dataclass(frozen=True, slots=True)
class BenchmarkConfig:
    operations: tuple[str, ...]
    records: int = 2_000
    repetitions: int = 3
    warmup: bool = True
    measure_memory: bool = False
    seed: int = 20261210

    def validate(self) -> None:
        if not self.operations:
            raise ValueError("select at least one operation")
        unknown = [op for op in self.operations if op not in BENCH_OPERATIONS]
        if unknown:
            raise ValueError(f"unknown operations: {unknown}")
        if not 10 <= self.records <= BENCH_MAX_RECORDS:
            raise ValueError(f"records must be between 10 and {BENCH_MAX_RECORDS}")
        if not 1 <= self.repetitions <= BENCH_MAX_REPETITIONS:
            raise ValueError(f"repetitions must be between 1 and {BENCH_MAX_REPETITIONS}")


@dataclass
class OperationResult:
    operation: str
    label: str
    records: int
    runs: list[dict[str, Any]] = field(default_factory=list)
    median_us: float = 0.0
    p95_us: float = 0.0
    throughput: float = 0.0
    peak_kib: float | None = None


_STREETS = ["Main", "Oak", "Market", "Saint John", "Park", "Elm", "Harbor", "Lake"]
_SUFFIXES = ["Street", "St", "Avenue", "Ave.", "Road", "Lane", "Court", "Drive"]
_PLACES = [("Philadelphia", "PA", "19103"), ("Boston", "MA", "02108"), ("Portland", "ME", "04101")]


def synthetic_records(n: int, seed: int) -> list[EntityRecord]:
    rng = random.Random(seed)  # noqa: S311 - synthetic test data
    out = []
    for i in range(n):
        city, state, zip5 = rng.choice(_PLACES)
        line = (
            f"{rng.randint(1, 9999)} {rng.choice(_STREETS)} {rng.choice(_SUFFIXES)}"
            if rng.random() < 0.8
            else f"PO Box {rng.randint(1, 9999)}"
        )
        out.append(
            EntityRecord(
                address=Address(
                    address_lines=(line,),
                    locality=city,
                    administrative_area=state,
                    postal_code=zip5,
                    country_code="US",
                ),
                organization_name=None if rng.random() < 0.3 else f"Synthetic Co {i % 500}, Inc.",
                source_namespace="lab.bench",
                source_record_id=f"{i:08d}",
            )
        )
    return out


def environment() -> dict[str, str]:
    try:
        import nicegui

        ui_version = nicegui.__version__
    except ImportError:
        ui_version = "not installed"
    return {
        "idem": idem.__version__,
        "python": f"{platform.python_version()} ({platform.python_implementation()})",
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpus": str(os.cpu_count()),
        "nicegui": ui_version,
    }


_BENCH_SLOT = threading.BoundedSemaphore(1)


def run_benchmark(
    config: BenchmarkConfig,
    progress: Callable[[float, str], None],
    cancel: threading.Event,
) -> list[OperationResult]:
    """Run a bounded benchmark. One job at a time per process; cancellable."""
    config.validate()
    if not _BENCH_SLOT.acquire(blocking=False):
        raise RuntimeError("another benchmark is running; try again shortly")
    try:
        return _run(config, progress, cancel)
    finally:
        _BENCH_SLOT.release()


def _run(
    config: BenchmarkConfig, progress: Callable[[float, str], None], cancel: threading.Event
) -> list[OperationResult]:
    records = synthetic_records(config.records, config.seed)
    processor = AddressProcessor()
    tokenizer = Tokenizer(key=os.urandom(MIN_KEY_BYTES), key_version="bench", namespace="lab.bench")
    preparer = EntityPreparer(
        processor=processor,
        tokenizer=tokenizer,
        policy=PreparationPolicy(
            tokens=frozenset({TokenType.SOURCE_RECORD, TokenType.ADDRESS, TokenType.ENTITY_ADDRESS})
        ),
    )
    names = [r.organization_name or "Synthetic Co" for r in records]
    addresses = [r.address for r in records if r.address is not None]
    ids = [r.source_record_id or "0" for r in records]
    work: dict[str, tuple[Callable[[Any], Any], Sequence[Any]]] = {
        "address.validate": (processor.validate, addresses),
        "organization.normalize": (normalize_organization_name, names),
        "identity.customer": (tokenizer.customer, ids),
        "preparation.prepare": (preparer.prepare, records),
    }
    passes_per_op = 1 + (1 if config.warmup else 0) + config.repetitions
    total = len(config.operations) * passes_per_op
    done = 0
    deadline = time.monotonic() + BENCH_TIMEOUT_S
    results = []
    for op in config.operations:
        fn, items = work[op]
        result = OperationResult(op, BENCH_OPERATIONS[op], len(items))
        warm_latencies: list[int] = []
        plan = ["cold"] + (["warmup"] if config.warmup else []) + ["warm"] * config.repetitions
        for kind in plan:
            progress(done / total, f"{op}: {kind}")
            latencies = []
            if config.measure_memory and kind == "warm" and result.peak_kib is None:
                tracemalloc.start()
            start = time.perf_counter()
            for index, item in enumerate(items):
                if index % 256 == 0 and (cancel.is_set() or time.monotonic() > deadline):
                    if tracemalloc.is_tracing():
                        tracemalloc.stop()
                    raise BenchmarkCancelled(
                        "cancelled" if cancel.is_set() else "time limit reached"
                    )
                t0 = time.perf_counter_ns()
                fn(item)
                latencies.append(time.perf_counter_ns() - t0)
            elapsed = time.perf_counter() - start
            if tracemalloc.is_tracing():
                result.peak_kib = tracemalloc.get_traced_memory()[1] / 1024
                tracemalloc.stop()
            done += 1
            if kind == "warmup":
                continue
            result.runs.append(
                {
                    "kind": kind,
                    "elapsed_s": round(elapsed, 4),
                    "throughput": round(len(items) / elapsed, 1) if elapsed else 0.0,
                    "median_us": round(statistics.median(latencies) / 1000, 2),
                }
            )
            if kind == "warm":
                warm_latencies.extend(latencies)
        basis = warm_latencies or latencies
        result.median_us = round(statistics.median(basis) / 1000, 2)
        result.p95_us = (
            round(statistics.quantiles(basis, n=100)[94] / 1000, 2)
            if len(basis) >= 2
            else result.median_us
        )
        warm_runs = [r for r in result.runs if r["kind"] == "warm"] or result.runs
        result.throughput = round(statistics.median(r["throughput"] for r in warm_runs), 1)
        results.append(result)
    progress(1.0, "done")
    return results


def benchmark_rows(results: Sequence[OperationResult]) -> list[dict[str, Any]]:
    rows = []
    for r in results:
        cold = next((x for x in r.runs if x["kind"] == "cold"), None)
        rows.append(
            {
                "id": r.operation,
                "operation": r.label,
                "records": r.records,
                "median_us": r.median_us,
                "p95_us": r.p95_us,
                "throughput": r.throughput,
                "cold_throughput": cold["throughput"] if cold else None,
                "peak_kib": round(r.peak_kib, 1) if r.peak_kib is not None else None,
            }
        )
    return rows


def load_examples() -> dict[str, Any]:
    """Synthetic fixtures bundled with the web module."""
    from importlib.resources import files

    data: dict[str, Any] = json.loads(
        files("idem.web").joinpath("fixtures", "examples.json").read_text(encoding="utf-8")
    )
    return data
