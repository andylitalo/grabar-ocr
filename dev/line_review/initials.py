"""Attach drop capitals to their lines, so a fresh review starts with them in place.

A drop capital stands two or three lines tall at a column's left edge. Paddle never boxes
it with its line: the capital is left outside every box, or in a box of its own, or in
thin slivers of the lines beside it. A line crop then holds only a sliver of the capital,
and the line loses its first letter (the Ճաշոց pilot: 5 of 7 lines marked "Bad crop",
2026-12-21). Review attaches a capital with the ``initial`` op (``materialize``); this
module proposes those ops, like ``unclip`` for clipped letters.

On the page's ink (Otsu, as ``unclip``):

- **A capital** is a blob ``CAP_H`` to ``CAP_MAX`` line heights tall (the median line
  box's height; a column rule is taller) and at least ``CAP_W`` wide. Strokes of the same capital
  that came apart (a blob at least ``STROKE`` of the seed's height overlapping its rows,
  within ``JOIN`` line heights of it) join it.
- **Its line** is the topmost line that shares at least ``SHARE`` of its height with the
  capital's rows and runs on to the right of it (past the capital by ``RUNS_ON`` line
  heights), starting no further right than ``NEAR`` line heights after it: the
  capital opens that line. A line is placed by its own letters outside the capital, not
  by its box: Paddle sometimes boxes the capital with the line below the one it opens,
  and that box reaches up over the first line (p.610 of the pilot). A capital with no such line (an ornament, a tall mark in the
  margin) is left alone, and so is one already attached: more than ``OWNED`` of its ink
  in the line it opens.
- **Boxes of the capital alone** (at least ``ALONE`` of the box's area inside the capital's
  box) are deleted first: the ``initial`` op would otherwise carve them down to a sliver.

The ``initial`` op takes the capital's box plus ``MARGIN`` px into the line and carves it
out of every other line. Its letter is left blank: the engines read it from the line's
``scaled`` crop (``dev/ocr_eval/drop_caps.py``). ``storage.new_review`` keeps only the ops
that materialize (an ``initial`` that would cut another line in two is refused there).
"""

from __future__ import annotations

import statistics

import cv2
import numpy as np
from shapely.geometry import box as shapely_box

from .unclip import _Page, _shape

CAP_H = 1.8      # line heights: the capital's least height (a letter with ascender and
                 # descender is about 1.3)
CAP_MAX = 4.5    # line heights: its greatest height (a column rule runs the page)
CAP_W = 0.5      # line heights: its least width (a vertical rule is thinner)
OWNED = 0.7      # share of the capital's ink in one box: already attached
STROKE = 0.6     # share of the seed's height: a stroke of the same capital
JOIN = 0.3       # line heights between the seed and a stroke that joins it
SHARE = 0.5      # share of a line's height inside the capital's rows
RUNS_ON = 1.0    # line heights the line runs on past the capital
NEAR = 1.0       # line heights: the line starts no further right than this after it
ALONE = 0.6      # share of a box's area inside the capital's box: a box of the capital
MARGIN = 2       # px around the capital (the anti-aliased edge, as in unclip)


def _capitals(page: _Page, height: float) -> list[list[int]]:
    """The capitals' boxes ``[x1, y1, x2, y2]``: tall blobs, with their strokes."""
    st = page.stats
    x, y, w, h = (st[:, k] for k in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP,
                                     cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
    seeds = [b for b in range(1, page.n)
             if CAP_H * height <= h[b] <= CAP_MAX * height and w[b] >= CAP_W * height]
    out = []
    for b in sorted(seeds, key=lambda b: -h[b]):
        x1, y1, x2, y2 = x[b], y[b], x[b] + w[b], y[b] + h[b]
        if any(c[0] <= x1 and x2 <= c[2] and c[1] <= y1 and y2 <= c[3] for c in out):
            continue  # a stroke of a capital already found
        gap = JOIN * height
        for o in range(1, page.n):
            if o == b or h[o] < STROKE * h[b]:
                continue
            ox1, oy1, ox2, oy2 = x[o], y[o], x[o] + w[o], y[o] + h[o]
            rows = min(y2, oy2) - max(y1, oy1)
            if rows > 0.5 * h[o] and ox1 <= x2 + gap and ox2 >= x1 - gap:
                x1, y1, x2, y2 = min(x1, ox1), min(y1, oy1), max(x2, ox2), max(y2, oy2)
        out.append([int(x1), int(y1), int(x2), int(y2)])
    return out


def _inside(page: _Page, cap: list[int]) -> np.ndarray:
    """Bool per blob: wholly inside the capital's box."""
    x1, y1, x2, y2 = cap
    st = page.stats
    inside = ((st[:, cv2.CC_STAT_LEFT] >= x1) & (st[:, cv2.CC_STAT_TOP] >= y1)
              & (st[:, cv2.CC_STAT_LEFT] + st[:, cv2.CC_STAT_WIDTH] <= x2)
              & (st[:, cv2.CC_STAT_TOP] + st[:, cv2.CC_STAT_HEIGHT] <= y2))
    inside[0] = False
    return inside


def _opens(page: _Page, cap: list[int], polys: list, height: float) -> int | None:
    """The index of the line the capital opens, or None. A line is placed by its own
    letters outside the capital (the median top and bottom of the blobs mostly in its
    box), not by its box, which may take in the capital or reach over a neighbour."""
    x1, y1, x2, y2 = cap
    st = page.stats
    top, bottom = st[:, cv2.CC_STAT_TOP], st[:, cv2.CC_STAT_TOP] + st[:, cv2.CC_STAT_HEIGHT]
    mine = (page.counts >= 0.5 * page.area) & ~_inside(page, cap)
    best, best_top = None, None
    for i, poly in enumerate(polys):
        own = np.nonzero(mine[i])[0]
        if not len(own):
            continue
        ly1, ly2 = float(np.median(top[own])), float(np.median(bottom[own]))
        lx1, _, lx2, _ = poly.difference(shapely_box(x1, y1, x2, y2)).bounds
        rows = min(y2, ly2) - max(y1, ly1)
        if (rows >= SHARE * (ly2 - ly1) and lx2 >= x2 + RUNS_ON * height
                and lx1 <= x2 + NEAR * height and (best_top is None or ly1 < best_top)):
            best, best_top = i, ly1
    return best


def _ink_in(page: _Page, cap: list[int], i: int) -> float:
    """The share of the capital's ink (the blobs inside its box) in line ``i``'s box."""
    inside = _inside(page, cap)
    total = page.area[inside].sum()
    return float(page.counts[i][inside].sum() / total) if total else 0.0


def auto_ops(lines: list[dict], gray: np.ndarray) -> list[list[dict]]:
    """The ops a fresh review starts with for its drop capitals (``"auto": true``), one
    group per capital: each box of the capital alone deleted, then the capital attached
    to the line it opens. A group is kept or refused whole (``storage``)."""
    if not lines:
        return []
    polys = [_shape(line["boundary"]) for line in lines]
    height = statistics.median(p.bounds[3] - p.bounds[1] for p in polys)
    page = _Page(polys, gray)
    groups: list[list[dict]] = []
    deleted: set[str] = set()
    for cap in _capitals(page, height):
        t = _opens(page, cap, polys, height)
        if t is None or _ink_in(page, cap, t) > OWNED:
            continue
        x1, y1, x2, y2 = cap
        capbox = shapely_box(x1 - MARGIN, y1 - MARGIN, x2 + MARGIN, y2 + MARGIN)
        ops: list[dict] = []
        for i, (line, poly) in enumerate(zip(lines, polys)):
            if (i != t and line["key"] not in deleted and poly.area > 0
                    and poly.intersection(capbox).area >= ALONE * poly.area):
                ops.append({"op": "delete", "line": line["key"], "auto": True})
                deleted.add(line["key"])
        ops.append({"op": "initial", "line": lines[t]["key"], "letter": "",
                    "box": [x1 - MARGIN, y1 - MARGIN, x2 + MARGIN, y2 + MARGIN], "auto": True})
        groups.append(ops)
    return groups
