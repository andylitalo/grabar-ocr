"""The taregir (year letter) of a year, in closed form: what the Great Paschal table on
p.641 prints for it (docs/phase_9_line_segmentation_review.md, the p.641 note).

**The letter codes the Julian Easter date.** The book's Vol II has one section per letter,
and each section's Easter falls on its own date: Ա on March 22, Բ on March 23, and so on
one day a letter, to Փ on April 25 (``ALPHABET``; the sections' marks and Easter dates,
pp.557-638, are listed in ``armenian-lectionary/docs/sources/second_volume_index.csv`` and
checked against the review's marks in ``docs/backlog/book_structure.md``). The Easter date
of a year is the Julian computus (Meeus, *Astronomical Algorithms*, "Julian Easter").

**A leap year has two letters**, the one after its Easter letter first: ``ԵԴ`` for a leap
year whose Easter is Դ's. The first serves from January 6 to the end of February, the
second from March (Vol II preface, §Third). The letter after Փ is Ք, the 36th section,
which exists only for this (``ՔՓ``). Leap years are Julian: every fourth year, 2100
included.

The table (p.641) gives 532 years, 1909-2440, and p.640 says it starts over at 2441: Julian
Easter repeats every 532 years (``CYCLE``), the 19-year lunar cycle times the 28-year solar
one. p.640's worked examples are 1909 Ը, 1910 Ռ, 1927 Յ and 1928 ԽԼ.

The same closed form was derived independently in ``armenian-lectionary``
(``docs/sources/great_paschal_cycle_index.md``, ``dev/paschal_index.py``) and checked there
on a human transcription of the table's 1909-2079. That transcription differs from it only
in the leap pairs of 1956 and 2040, read ԻՑ for ՒՑ (in this type Ւ is Ի with a tail; a fix is
proposed in andylitalo/armenian-lectionary#68).

The table's header row, the veradir (epact) of each column, has no closed form here: the
book prints two of its 19 values off the Julian epact sequence, so it is typed as printed.

Stdlib only.
"""

from __future__ import annotations

import datetime

# Ա..Փ: the 35 Easter dates, March 22 (Ա) to April 25 (Փ); Ք only leads a leap pair.
ALPHABET = "ԱԲԳԴԵԶԷԸԹԺԻԼԽԾԿՀՁՂՃՄՅՆՇՈՉՊՋՌՍՎՏՐՑՒՓՔ"
EASTER_LETTERS = ALPHABET[:35]
CYCLE = 532  # years: 19 (lunar) x 28 (solar)


def julian_easter(year: int) -> tuple[int, int]:
    """Easter of ``year`` in the Julian calendar, as (month, day) of that calendar."""
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    f = d + e + 114
    return f // 31, f % 31 + 1


def easter_letter(year: int) -> str:
    """The letter of ``year``'s Julian Easter date: Ա for March 22 ... Փ for April 25."""
    month, day = julian_easter(year)
    k = (datetime.date(2001, month, day) - datetime.date(2001, 3, 22)).days
    return EASTER_LETTERS[k]


def is_leap(year: int) -> bool:
    """A Julian leap year."""
    return year % 4 == 0


def taregir(year: int) -> str:
    """The taregir of ``year`` as the table prints it: its Easter letter, or in a leap year
    the next letter of ``ALPHABET`` and then the Easter letter (``ԹԸ``; ``ՔՓ``)."""
    letter = easter_letter(year)
    if not is_leap(year):
        return letter
    return ALPHABET[ALPHABET.index(letter) + 1] + letter
