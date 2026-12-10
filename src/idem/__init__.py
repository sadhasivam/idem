"""IDEM - Entity Resolution & Identity SDK. Different representations. Same identity.

0.1 scope: address preparation (US provider), conservative organization-name
normalization, and keyed 12-character opaque tokens. Matching, blocking and
resolution are not implemented in this release.
"""

from idem._version import CANONICAL_SCHEMA_VERSION, __version__
from idem.address.processor import AddressProcessor
from idem.address.registry import ProviderRegistry
from idem.identity.tokenizer import Tokenizer
from idem.preparation import DuplicatePolicy, EntityPreparer, PreparationPolicy

__all__ = [
    "CANONICAL_SCHEMA_VERSION",
    "AddressProcessor",
    "DuplicatePolicy",
    "EntityPreparer",
    "PreparationPolicy",
    "ProviderRegistry",
    "Tokenizer",
    "__version__",
]
