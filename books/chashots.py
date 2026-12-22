"""The Ճաշոց Գիրք's rules (Jerusalem, 1967): see ``books/tonatsoyts.py`` for the names."""

from __future__ import annotations

from pathlib import Path

# Two paginations, read from the running headers (2026-12-22: PDF 8, 9, 13, 101, 428-431,
# 500 and 824; checked in review on 150, 250, 350, 423, 424, 550, 650, 750 and 823). Part 1
# is PDF 7-424, numbered 1-418 (p.7, its opening, prints no number); PDF 425-426 are blank;
# part 2 restarts at 1 on PDF 427 (an engraved opening, no number printed) and runs to PDF
# 824, printed 398.
PARTS = ((7, 424, 6), (427, 824, 426))  # first PDF page, last, PDF - printed


def printed_page(pdf: int) -> str | None:
    """PDF page ``pdf``'s number in its pagination (an opening counts, though it prints
    none: whether a number is printed is ``page_number.detect``'s to find); None off both
    parts (the blank pages). The number alone: which part it is in is the book's structure."""
    for first, last, offset in PARTS:
        if first <= pdf <= last:
            return str(pdf - offset)
    return None


EXCLUDED_PAGES: frozenset[int] = frozenset()
DROP_CAP_KINDS: Path | None = None  # no hand-sorted lines: every line the sweep finds is a drop cap
