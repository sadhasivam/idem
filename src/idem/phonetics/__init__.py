"""Phonetic encoders (0.2). English only; ASCII letters A-Z are encoded, other characters
are ignored (fold diacritics first with :func:`idem.text.fold_diacritics` if appropriate).

Phonetic agreement is a blocking/comparison signal, not a calibrated score or proof of identity.
"""

from idem.phonetics.metaphone import metaphone
from idem.phonetics.soundex import soundex

__all__ = ["metaphone", "soundex"]
