"""The Ժամագիրք Ատենի's rules (the Book of Hours, scan pp.179-452 of the 1915 volume the
Տօնացոյց is bound in): see ``books/tonatsoyts.py`` for the names.

The same scan as the Տօնացոյց, so its pages are numbered by the same scan pages; only the
class survey reads it so far (``experiments/zhamagirk_class_survey/``).
"""

from __future__ import annotations

from pathlib import Path

# The book's pages, and printed page = scan page - 4 throughout, as in the Տօնացոյց (p.200
# prints 196, p.400 396, p.450 446; p.179 is its title page, printed none).
FIRST, LAST = 179, 452
PRINTED_OFFSET = 4


def printed_page(pdf: int) -> str | None:
    """Scan page ``pdf``'s number in the book's pagination; None off the book's pages."""
    return str(pdf - PRINTED_OFFSET) if FIRST <= pdf <= LAST else None


EXCLUDED_PAGES: frozenset[int] = frozenset()
PRACTICE_PAGES: tuple[int, ...] = ()  # not in the labeler


def volume(pdf: int) -> str:
    """One volume."""
    return "zhamagirk"


DROP_CAP_KINDS: Path | None = None  # no hand-sorted lines: every line the sweep finds is a drop cap


def corrector_prompts(base: dict[str, str]) -> dict[str, tuple[str, tuple[str, bool] | None]]:
    """None: the survey reads the engines only, with no corrector."""
    return {}
