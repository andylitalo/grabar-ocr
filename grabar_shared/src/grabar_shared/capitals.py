"""A drop-cap line's capital: where it sits in a reading, which letter a reading gives it,
and its status (docs/phase_11_ocr_comparison.md, "Drop-cap capitals" and step 4, "the
capital check"; docs/phase_12_hosted_labeler.md, "Flagged capitals go with the body text").

Kept simple on purpose (maintainer, 2026-12-04), so the rule carries to other texts with
no tuning: no script ranges, no page-specific cases, no thresholds.

- **Position:** the capital is the line's first letter (``str.isalpha``), after any
  leading non-letters (spaces, digits, punctuation). That also covers a Vol II day
  heading, ``6. ՀԻՆԳՇԱԲԱԹ``, whose capital follows the numeral.
- **A reader's letter** is the character at that position when it is an uppercase letter
  (``str.isupper``), else None: the reader can't tell, or read something else there.
- **Status,** from plain agreement: ``typed`` (a person typed the capital and the draft
  gives the same letter: it wins over every other reader) > ``agreed`` (every reader, the
  draft included, gives the same letter) > ``flagged`` (they differ, or one gives none):
  a person decides. A typed capital the draft doesn't give (another letter, or none) is
  flagged too (maintainer, 2026-12-04): the text around it may be wrong as well (a
  capital read as ``1``, or dropped with its space), so it isn't written in silently.

Stdlib only.
"""

from __future__ import annotations

from collections.abc import Mapping

TYPED = "typed"  # the reader key of a capital a person typed (the layout review's `initial`)
DRAFT = "draft"  # the reader key of the line's draft text (the prefill)


def position(text: str) -> int | None:
    """Where the capital sits in ``text``: its first letter; None if it has none."""
    return next((i for i, c in enumerate(text) if c.isalpha()), None)


def letter(text: str | None) -> str | None:
    """The capital ``text`` gives: its first letter if uppercase, else None."""
    if not text:
        return None
    i = position(text)
    return text[i] if i is not None and text[i].isupper() else None


def put(text: str, capital: str) -> str:
    """``text`` with ``capital`` as its capital: it replaces the first letter when that is
    uppercase, and goes in front of it otherwise (a reading that lost its capital, e.g.
    an Ի cut to the stem). A text with no letter gets it at the end."""
    i = position(text)
    if i is None:
        return text + capital
    if text[i].isupper():
        return text[:i] + capital + text[i + 1 :]
    return text[:i] + capital + text[i:]


def status(letters: Mapping[str, str | None]) -> str:
    """``typed``, ``agreed`` or ``flagged`` (module docstring). A typed letter is checked
    against the draft's when ``letters`` has one (``DRAFT``)."""
    typed = letters.get(TYPED)
    if typed:
        return "typed" if letters.get(DRAFT, typed) == typed else "flagged"
    values = [v for k, v in letters.items() if k != TYPED]
    if values and None not in values and len(set(values)) == 1:
        return "agreed"
    return "flagged"
