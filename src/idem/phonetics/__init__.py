"""Phonetic encoders (0.2, 0.4). English rules, ASCII letters A–Z; other characters are ignored
(fold diacritics first with :func:`idem.text.fold_diacritics` if that is appropriate).

Double Metaphone returns ``(primary, alternate)``; the alternate equals the primary when the word
has no distinct second pronunciation. Phonetic agreement is a blocking or comparison signal, not a
calibrated score or proof of identity.
"""

from idem.phonetics.double_metaphone import double_metaphone
from idem.phonetics.metaphone import metaphone
from idem.phonetics.nysiis import nysiis
from idem.phonetics.soundex import soundex

__all__ = ["double_metaphone", "metaphone", "nysiis", "soundex"]
