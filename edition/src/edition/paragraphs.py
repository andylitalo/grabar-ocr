"""Paragraph breaks from line geometry (Phase 13, step 3; maintainer, 2026-12-16, C5).

The print is justified: a line inside a paragraph runs to its column's right edge, and a
paragraph's last line stops short (Vol I centres it). So a ``break`` of ``"\\n"``
follows a line that stops short of its column by ``SHORT`` of the column's width or
more. On ``machine-draft-1`` the 3,550 lines ending in ``֊`` that have a column, all
inside paragraphs, stop up to 32 px short (3.9%, p473.052; the only one past 2.5%), 99%
of them within 14 px (1.7%); 2.5% of a column (about 810 px) is 20 px.

A few paragraph ends don't stop short, so these also break (``rule_id``):

- ``para:short``: the line stops short of its column;
- ``para:title``: either line is a heading (the layout's ``section_heads``);
- ``para:wide``: either line spans both columns, or has no column to measure against;
- ``para:initial``: the next line opens with a drop capital;
- ``para:entry``: the next line starts a Vol II dated entry (``24․ Եշ․ …``) at the
  column's left edge, after an indented line or a line ending in ``։`` (a one-line entry
  that runs to the edge);
- ``para:heading``: the next line is centred, ends without punctuation (a month name)
  and the line before ends in ``։``.

A line ending in ``֊`` never ends a paragraph (``joins`` decides what follows it).

Columns come from the layout alone, so a new release doesn't move them: on each page a
line is in the left or right column by its centre, or spans both when wider than
``WIDE`` of the page's text block. A page with fewer than three lines in either column
is one column. A column's edges are the 10th percentile of its lines' left edges and the
75th percentile of their right edges (within 8 px of the right edge measured from the
hyphenated lines alone). A page of fewer than three lines (the two-line epigraphs of
pp.482, 496, 502, 514, 530) is one column as wide as its widest line, so its lines run
on.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from .layout import Layout

SHORT = 0.025  # of the column's width: a line this far short of the right edge ends a paragraph
INDENT = 0.05  # of the column's width: an indented or centred line
WIDE = 0.6  # of the page's text block: a line spanning both columns
MIN_LINES = 3  # lines a column needs before its edges are measured
RULES = ("para:short", "para:title", "para:wide", "para:initial", "para:entry", "para:heading")
_ENTRY = re.compile(r"\d+․")
_END_PUNCT = ("։", "․", ",")


@dataclass(frozen=True)
class Column:
    left: float
    right: float

    @property
    def width(self) -> float:
        return self.right - self.left


def _pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[int(q * (len(xs) - 1))]


def measure(lay: Layout) -> dict[str, tuple[str, Column | None]]:
    """Each layout line's side of its page and its column. The side is ``l`` or ``r``
    (the left or right column), ``w`` (spans both) or ``s`` (a page of one column); the
    column is None when the line spans both or its column can't be measured."""
    by_page: dict[int, list[str]] = {}
    for lid, ln in lay.lines.items():
        by_page.setdefault(ln.page, []).append(lid)
    out: dict[str, tuple[str, Column | None]] = {}
    for lids in by_page.values():
        boxes = {lid: lay.lines[lid].bbox for lid in lids}
        lo = min(b[0] for b in boxes.values())
        hi = max(b[2] for b in boxes.values())
        if len(lids) < MIN_LINES:  # an epigraph page: its lines are one short paragraph
            out.update(dict.fromkeys(lids, ("s", Column(lo, hi))))
            continue
        side: dict[str, str] = {}
        for lid, (x0, _, x1, _) in boxes.items():
            if x1 - x0 > WIDE * (hi - lo):
                side[lid] = "w"
            else:
                side[lid] = "l" if (x0 + x1) / 2 < (lo + hi) / 2 else "r"
        counts = {s: sum(1 for v in side.values() if v == s) for s in ("l", "r")}
        if min(counts.values()) < MIN_LINES:
            side = dict.fromkeys(lids, "s")
        groups: dict[str, list[str]] = {}
        for lid, s in side.items():
            groups.setdefault(s, []).append(lid)
        for s, members in groups.items():
            if s == "w" or len(members) < MIN_LINES:
                out.update(dict.fromkeys(members, (s, None)))
                continue
            col = Column(_pct([boxes[m][0] for m in members], 0.10),
                         _pct([boxes[m][2] for m in members], 0.75))
            out.update(dict.fromkeys(members, (s, col)))
    return out


def columns(lay: Layout) -> dict[str, Column | None]:
    """Each layout line's column, or None when it spans both or can't be measured."""
    return {lid: col for lid, (_, col) in measure(lay).items()}


def sides(lay: Layout) -> dict[str, str]:
    """Each layout line's side of its page (``measure``): what the reader's printed view
    marks as a change of column."""
    return {lid: side for lid, (side, _) in measure(lay).items()}


def rule(lay: Layout, cols: dict[str, Column | None], text_of: Callable[[str], str],
         p: str, n: str) -> str | None:
    """The rule that ends a paragraph between consecutive lines ``p`` and ``n``, or None."""
    tp, tn = text_of(p), text_of(n)
    if tp.endswith("֊"):
        return None
    lp, ln_ = lay.lines[p], lay.lines[n]
    if lp.kind == "title" or ln_.kind == "title":
        return "para:title"
    cp, cn = cols[p], cols[n]
    if cp is None or cn is None:
        return "para:wide"
    p_indent = (lp.bbox[0] - cp.left) / cp.width
    p_short = (cp.right - lp.bbox[2]) / cp.width
    n_indent = (ln_.bbox[0] - cn.left) / cn.width
    n_short = (cn.right - ln_.bbox[2]) / cn.width
    if p_short >= SHORT:
        return "para:short"
    if ln_.initial:
        return "para:initial"
    if n_indent < INDENT and _ENTRY.match(tn) and (p_indent >= INDENT or tp.endswith("։")):
        return "para:entry"
    if n_indent >= INDENT and n_short >= INDENT and not tn.endswith(_END_PUNCT) and tp.endswith("։"):
        return "para:heading"
    return None
