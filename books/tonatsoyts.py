"""The Տօնացոյց's rules: what the shared pipeline needs to know about this book alone.

Every book module defines the same names (``books.RULES``); ``books.rules()`` returns the
chosen book's.
"""

from __future__ import annotations

from pathlib import Path

import books

# Printed page number = PDF page - 4 throughout (p.458 is printed 454).
PRINTED_OFFSET = 4


def printed_page(pdf: int) -> str | None:
    """PDF page ``pdf``'s number in the book's pagination (whether it is printed on the page
    is ``page_number.detect``'s to find)."""
    return str(pdf - PRINTED_OFFSET)


# The Great Paschal table (p.641): table cells, not lines. The OCR leaves it out; its text
# comes from the closed form (dev/ocr_eval/paschal_table.py).
EXCLUDED_PAGES: frozenset[int] = frozenset({641})

# The practice pages whose keys are typed blank, every line (the transcribe page's
# ``practice`` task; maintainer: p497 2026-11-17, p610 2026-12-07): Vol I, 64 lines;
# Vol II, 72 lines. Later practice pages are promoted from pages reviewed in the labeler
# (``labeler.cli promote-practice``), so they aren't listed here.
PRACTICE_PAGES: tuple[int, ...] = (497, 610)


def volume(pdf: int) -> str:
    """The volume PDF page ``pdf`` is in, as the transcribe page's strata name it
    (``vol1-body``): Vol I is PDF 453-551, Vol II 553-643 (corpus/STRUCTURE.md); any other
    page counts as Vol II, as the test set's strata always have."""
    return "vol1" if 453 <= pdf <= 551 else "vol2"

# The drop-cap sweep's hand-sorted lines (day headings, heading capitals); every other line
# it finds is a drop cap.
# Hand-made line ids in the code repo for now; with the Տօնացոյց's data (multi_book_repo.md,
# step 4) it moves to that book's root.
DROP_CAP_KINDS: Path | None = books.CODE_ROOT / "experiments" / "drop_caps" / "kinds.txt"


def corrector_prompts(base: dict[str, str]) -> dict[str, tuple[str, tuple[str, bool] | None]]:
    """The corrector's prompts for this book alone, beside ``correct.PROMPTS``: version ->
    (system prompt, the image setting of ``correct.WITH_IMAGES`` or None). ``base`` holds
    the shared pieces (``SYSTEM``, ``LINE_IMAGES``, ``ALL_LINE_IMAGES``). None here: the
    Տօնացոյց's prompts (v2-v5, ``v4-all``, ``image-only``) are ``correct.py``'s own,
    written before a second book, and they stay there (multi_book_repo.md, step 3)."""
    return {}
