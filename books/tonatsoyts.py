"""The Տօնացոյց's rules: what the shared pipeline needs to know about this book alone.

Every book module defines the same names (``books.RULES``); ``books.rules()`` returns the
chosen book's.
"""

from __future__ import annotations

from pathlib import Path

# Printed page number = PDF page - 4 throughout (p.458 is printed 454).
PRINTED_OFFSET = 4


def printed_page(pdf: int) -> str | None:
    """The number printed on PDF page ``pdf``."""
    return str(pdf - PRINTED_OFFSET)


# The Great Paschal table (p.641): table cells, not lines. The OCR leaves it out; its text
# comes from the closed form (dev/ocr_eval/paschal_table.py).
EXCLUDED_PAGES: frozenset[int] = frozenset({641})

# The drop-cap sweep's hand-sorted lines (day headings, heading capitals); every other line
# it finds is a drop cap.
DROP_CAP_KINDS: Path | None = Path(__file__).resolve().parents[1] / "experiments" / "drop_caps" / "kinds.txt"
