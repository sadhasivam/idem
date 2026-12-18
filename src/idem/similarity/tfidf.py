"""TF-IDF cosine similarity with a fitted, versioned corpus model (0.4).

Definitions (model version ``tfidf1``; document frequencies from the corpus you fit on):

* Tokenizer ``casefold-alnum-whitespace/1``: NFC, casefold, every punctuation, symbol, separator
  and control character becomes a space, then split on whitespace. ``O'Brien`` becomes two
  tokens. Tokens are Unicode code-point strings, not graphemes.
* Term frequency: raw count (``sublinear_tf=True`` uses ``1 + log(count)``).
* Inverse document frequency: ``idf(t) = log((1 + N) / (1 + df_t)) + 1`` where ``N`` is the number
  of fitted documents (including empty ones) and ``df_t`` the number of documents containing ``t``.
* Out-of-vocabulary tokens: ``oov="max_idf"`` (default) uses ``df = 0``, the largest idf, so an
  unseen token counts as rare; ``oov="ignore"`` drops it. The choice is part of the fingerprint.
* Vectors are L2-normalized sparse dicts. Cosine is their dot product, so it is symmetric and lies
  in [0, 1] (all weights are non-negative).
* Empty vectors (no tokens, or every token ignored) score 0.0. That is "no shared evidence", a
  deliberate departure from the 1.0 convention of other IDEM similarities, because two blank
  values should not look like agreement.

The model is immutable. Its fingerprint covers the tokenizer, parameters and document
frequencies, so any change to the corpus changes every score that depends on it. Exports contain
the vocabulary only when the caller asks for it, because corpus tokens are usually raw field
values.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any, Literal

from idem.errors import ConfigurationError, InputTypeError
from idem.similarity._common import MAX_LENGTH

TOKENIZER_ID = "casefold-alnum-whitespace/1"
MODEL_SCHEMA = "idem.tfidf/1"
OOV = Literal["max_idf", "ignore"]
_OOV_MODES: tuple[str, ...] = ("max_idf", "ignore")
_SEPARATOR_CATEGORIES = frozenset("PSZC")


def tokenize(text: str) -> tuple[str, ...]:
    """Tokens per the ``casefold-alnum-whitespace/1`` definition."""
    if not isinstance(text, str):
        raise InputTypeError("TF-IDF input must be str")
    if len(text) > MAX_LENGTH:
        raise ValueError(f"inputs longer than {MAX_LENGTH} code points are not supported")
    value = unicodedata.normalize("NFC", text).casefold()
    chars = [" " if unicodedata.category(ch)[0] in _SEPARATOR_CATEGORIES else ch for ch in value]
    return tuple("".join(chars).split())


class TfidfModel:
    """Fitted corpus statistics. Build with :meth:`fit` or :meth:`from_dict`."""

    __slots__ = ("_df", "_documents", "_fingerprint", "_oov", "_sublinear")
    _df: Mapping[str, int]
    _documents: int
    _fingerprint: str
    _oov: OOV
    _sublinear: bool

    def __init__(
        self,
        *,
        documents: int,
        document_frequency: Mapping[str, int],
        sublinear_tf: bool = False,
        oov: OOV = "max_idf",
    ) -> None:
        if isinstance(documents, bool) or not isinstance(documents, int) or documents < 1:
            raise ConfigurationError("documents must be a positive int")
        if oov not in _OOV_MODES:
            raise ConfigurationError(f"oov must be one of {list(_OOV_MODES)}")
        table: dict[str, int] = {}
        for token, df in document_frequency.items():
            if not token or not isinstance(df, int) or isinstance(df, bool):
                raise ConfigurationError("document frequencies must map tokens to ints")
            if not 1 <= df <= documents:
                raise ConfigurationError("document frequency must be between 1 and documents")
            table[token] = df
        set_ = object.__setattr__
        set_(self, "_documents", documents)
        set_(self, "_df", MappingProxyType(table))
        set_(self, "_sublinear", bool(sublinear_tf))
        set_(self, "_oov", oov)
        set_(self, "_fingerprint", self._compute_fingerprint())

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("TfidfModel is immutable; fit a new model")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("TfidfModel is immutable; fit a new model")

    def __repr__(self) -> str:
        return f"TfidfModel(fingerprint={self._fingerprint!r}, documents={self._documents})"

    @classmethod
    def fit(
        cls,
        documents: Iterable[str],
        *,
        sublinear_tf: bool = False,
        oov: OOV = "max_idf",
    ) -> TfidfModel:
        counts: Counter[str] = Counter()
        n = 0
        for text in documents:
            n += 1
            counts.update(set(tokenize(text)))
        if n == 0:
            raise ConfigurationError("TF-IDF needs at least one document")
        return cls(documents=n, document_frequency=dict(counts), sublinear_tf=sublinear_tf, oov=oov)

    @property
    def documents(self) -> int:
        return self._documents

    @property
    def vocabulary_size(self) -> int:
        return len(self._df)

    @property
    def sublinear_tf(self) -> bool:
        return self._sublinear

    @property
    def oov(self) -> OOV:
        return self._oov

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    def document_frequency(self, token: str) -> int | None:
        """Number of fitted documents containing ``token``; ``None`` if out of vocabulary."""
        return self._df.get(token)

    def idf(self, token: str) -> float | None:
        """Inverse document frequency; ``None`` for an ignored out-of-vocabulary token."""
        df = self._df.get(token)
        if df is None:
            if self._oov == "ignore":
                return None
            df = 0
        return math.log((1 + self._documents) / (1 + df)) + 1.0

    def vector(self, text: str) -> dict[str, float]:
        """L2-normalized TF-IDF vector (sparse). Empty dict when no token contributes."""
        weights: dict[str, float] = {}
        for token, count in Counter(tokenize(text)).items():
            idf = self.idf(token)
            if idf is None:
                continue
            tf = 1.0 + math.log(count) if self._sublinear else float(count)
            weights[token] = tf * idf
        norm = math.sqrt(sum(w * w for w in weights.values()))
        if norm == 0.0:
            return {}
        return {token: w / norm for token, w in weights.items()}

    def cosine(self, left: str, right: str) -> float:
        a, b = self.vector(left), self.vector(right)
        if not a or not b:
            return 0.0
        if len(a) > len(b):
            a, b = b, a
        dot = sum(w * b[t] for t, w in a.items() if t in b)
        # Both vectors are unit length, so dot is in [0, 1] up to rounding; clamp the rounding only.
        return min(1.0, max(0.0, dot))

    def as_comparison_function(self) -> Any:
        """A :class:`~idem.comparison.CustomFunction` for use in a ComparisonSpec. Its version is
        this model's fingerprint, so comparisons built on different corpora never share a
        fingerprint."""
        from idem.comparison import CustomFunction

        return CustomFunction("tfidf_cosine", self._fingerprint, self.cosine)

    def _compute_fingerprint(self) -> str:
        payload = {
            "schema": MODEL_SCHEMA,
            "tokenizer": TOKENIZER_ID,
            "documents": self._documents,
            "sublinear_tf": self._sublinear,
            "oov": self._oov,
            "document_frequency": sorted(self._df.items()),
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return "tfidf1-" + hashlib.sha256(blob).hexdigest()[:16]

    def to_dict(self, *, include_vocabulary: bool) -> dict[str, Any]:
        """Versioned export. Without the vocabulary the model cannot be rebuilt; the summary is
        still useful for auditing which corpus a score came from."""
        data: dict[str, Any] = {
            "schema": MODEL_SCHEMA,
            "tokenizer": TOKENIZER_ID,
            "documents": self._documents,
            "sublinear_tf": self._sublinear,
            "oov": self._oov,
            "vocabulary_size": len(self._df),
            "fingerprint": self._fingerprint,
        }
        if include_vocabulary:
            data["document_frequency"] = {k: self._df[k] for k in sorted(self._df)}
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TfidfModel:
        if data.get("schema") != MODEL_SCHEMA or data.get("tokenizer") != TOKENIZER_ID:
            raise ConfigurationError("unsupported TF-IDF schema or tokenizer")
        if "document_frequency" not in data:
            raise ConfigurationError(
                "TF-IDF artifact has no vocabulary; export it with the vocabulary"
            )
        model = cls(
            documents=int(data["documents"]),
            document_frequency={str(k): int(v) for k, v in data["document_frequency"].items()},
            sublinear_tf=bool(data["sublinear_tf"]),
            oov=data["oov"],
        )
        if model.fingerprint != data.get("fingerprint"):
            raise ConfigurationError("TF-IDF fingerprint mismatch: artifact was modified")
        return model
