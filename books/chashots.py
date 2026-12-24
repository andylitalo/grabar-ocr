"""The Ճաշոց Գիրք's rules (Jerusalem, 1967): see ``books/tonatsoyts.py`` for the names."""

from __future__ import annotations

from pathlib import Path

import books

# Two paginations, read from the running headers (2026-12-22: PDF 8, 9, 13, 101, 428-431,
# 500 and 824; checked in review on 150, 250, 350, 423, 424, 550, 650, 750 and 823). Part 1
# is PDF 7-424, numbered 1-418 (p.7, its opening, prints no number); PDF 425-426 are blank;
# part 2 restarts at 1 on PDF 427 (an engraved opening, no number printed) and runs to PDF
# 824, printed 398. The parts' ranges are the registry's (books/books.toml, `parts`), the
# one copy; each is numbered from 1 on its first page.
PARTS = tuple(  # first PDF page, last, PDF - printed
    (first, last, first - 1) for first, last, _ in books.registry()["chashots"].parts
)


def printed_page(pdf: int) -> str | None:
    """PDF page ``pdf``'s number in its pagination (an opening counts, though it prints
    none: whether a number is printed is ``page_number.detect``'s to find); None off both
    parts (the blank pages). The number alone: which part it is in is the book's structure."""
    for first, last, offset in PARTS:
        if first <= pdf <= last:
            return str(pdf - offset)
    return None


EXCLUDED_PAGES: frozenset[int] = frozenset()
# The practice pages, typed blank (maintainer, 2026-12-22): one page of each part, from
# the pilot's pages (part 1 p.101, printed 95; part 2 p.520, printed 94). Their pilot
# lines, already typed blank, count toward the keys (maintainer, 2026-12-22).
PRACTICE_PAGES: tuple[int, ...] = (101, 520)


def volume(pdf: int) -> str:
    """The part PDF page ``pdf`` is in (``part1``, ``part2``): before part 2's first page
    it is part 1."""
    return "part1" if pdf < PARTS[1][0] else "part2"


DROP_CAP_KINDS: Path | None = None  # no hand-sorted lines: every line the sweep finds is a drop cap

# The corrector's prompts for this book (the pilot, 2026-12-21; the book-wide run used jv4).
# v4 and v4-all name the Տօնացոյց and list its errors (tone and weekday codes), so these
# ask with the same rules and image instructions, this book's own description, and only
# the conventions seen on its pages. Same structure, so a result compares.
_TONATSOYTS = (
    "printed in Bolorgir script, from a 1915 Jerusalem edition of the Tonatsuyts (a liturgical "
    "calendar and lectionary)"
)
DESCRIPTION = (
    "printed in a slanted Armenian book type, from a 1967 Jerusalem edition of the Chashots "
    "(the lectionary: the Scripture readings of the Divine Liturgy through the year, with "
    "short rubrics and headings)"
)
_NOTES = (
    "\n\nCONVENTIONS OF THIS BOOK. Fix these even where both readings agree, but only when the "
    "result is a correct Grabar word or the book's standard form. The goal is correct Grabar "
    "exactly as printed, never modern spelling.\n"
    "1. Most of the text is Scripture; the readings are introduced by short headings that name "
    "the book and give a citation such as `Գլ. Ա. 23.` (chapter as a letter-numeral, verse in "
    "digits). Keep citations exactly as printed.\n"
    "2. The text has no Latin letters: a Latin letter is always a misread Armenian one.\n"
    "3. The preposition ի standing alone is printed with an apostrophe before it: ՚ի. One OCR "
    "reading often drops it (ի → ՚ի) or writes it as ' (keep the apostrophe as given)."
)
# jv5 = jv4 + this book's errors, as the engines make them on the pilot's pages. Letters
# only (the base rules leave punctuation and marks alone). Drawn from the pilot's pages, so
# its A/B was scored on lines that informed it: read its gain as an upper bound.
_ERRORS = (
    "\n4. Look-alike letters of this type that the OCR confuses: ղ/զ, դ/գ, ա/տ/ս, բ/ք. Decide "
    "each from the image and from the word: the result must be a correct Grabar word.\n"
    "5. A doubled letter is printed as two letters: keep both where the image shows them.\n"
    "6. Transcribe what is printed, even where it differs from the Bible text you know."
)


def corrector_prompts(base: dict[str, str]) -> dict[str, tuple[str, tuple[str, bool] | None]]:
    """The corrector's prompts for this book alone (see ``books/tonatsoyts.py``)."""
    if base["SYSTEM"].count(_TONATSOYTS) != 1:
        raise ValueError("correct.SYSTEM's description of the Tonatsuyts changed")
    system = base["SYSTEM"].replace(_TONATSOYTS, DESCRIPTION) + _NOTES
    return {
        "jv3": (system, None),  # no images: the cheapest arm
        "jv4": (system + base["LINE_IMAGES"], ("line", False)),
        "jv4-all": (system + base["ALL_LINE_IMAGES"], ("line", True)),
        "jv5": (system + _ERRORS + base["LINE_IMAGES"], ("line", False)),
    }
