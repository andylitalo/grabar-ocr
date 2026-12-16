"""What the maintainer looks at for step 3's gate (Phase 13, "Gate", joins; maintainer,
2026-12-16, C6): every unconfirmed line-end hyphen, ruled in one sitting
(``candidates``), then a seeded sample of the confirmed joins and of the line ends left
unjoined (``draw``), and a few pages of paragraph breaks to look over (``draw_pages``).
"""

from __future__ import annotations

import random
from collections import Counter

from . import joins
from .build import Edition

CONTEXT = 25  # reading characters shown either side of a sampled line end


def _breaks(ed: Edition) -> list[joins.Break]:
    return [b for r in ed.readings.values() for b in joins.breaks(list(r.lines), ed.release.text)[0]]


def candidates(ed: Edition, vocab: Counter) -> tuple[list[dict], Counter]:
    """The line-end hyphens not confirmed and not ruled, in book order, each with its
    group and (for ``schwa``) the proposed reading; and the count of every group."""
    rows: list[dict] = []
    groups: Counter = Counter()
    for b in _breaks(ed):
        g, proposed = joins.classify(b, vocab, ed.rulings)
        groups[g] += 1
        if g in ("confirmed", "ruled"):
            continue
        rows.append({"n": len(rows) + 1, "group": g, "line": b.line, "next": b.next,
                     "quoted": b.quoted, "proposed": proposed,
                     "pages": sorted({ed.layout.lines[b.line].page, ed.layout.lines[b.next].page})})
    return rows, groups


def _excerpt(ed: Edition, line_id: str) -> str:
    """The reading around the end of ``line_id``, a paragraph break shown as ``⏎``."""
    for r in ed.readings.values():
        for s in r.segments:
            if s.line_id == line_id and s.op in ("join", "break"):
                a, b = max(0, s.r_start - CONTEXT), s.r_end + CONTEXT
                return r.text[a:b].replace("\n", " ⏎ ")
    return ""


def draw(ed: Edition, vocab: Counter, seed: int, n_joins: int, n_ends: int) -> tuple[list[dict], dict]:
    """A seeded uniform sample of the joins applied by default whose word is confirmed,
    and of the line ends left unjoined within units (a ``break`` after a line without a
    hyphen)."""
    confirmed = []
    for b in _breaks(ed):
        g, _ = joins.classify(b, vocab, ed.rulings)
        if g == "confirmed":
            confirmed.append((b.line, b.next))
    ends = []
    unconfirmed = 0
    for r in ed.readings.values():
        for p, n in zip(r.lines, r.lines[1:]):
            if not ed.release.text(p).endswith(joins.HYPHEN):
                ends.append((p, n))
    for b in _breaks(ed):
        if joins.classify(b, vocab, ed.rulings)[0] not in ("confirmed", "ruled"):
            unconfirmed += 1
    rng = random.Random(seed)
    pick_j = rng.sample(confirmed, min(n_joins, len(confirmed)))
    pick_e = rng.sample(ends, min(n_ends, len(ends)))
    items = []
    for kind, picks in (("join", pick_j), ("unjoined", pick_e)):
        for p, n in picks:
            items.append({"n": len(items) + 1, "kind": kind, "line": p, "next": n,
                          "reading": _excerpt(ed, p)})
    meta = {
        "seed": seed,
        "joins": {"population": len(confirmed), "drawn": len(pick_j)},
        "unjoined": {"population": len(ends), "drawn": len(pick_e)},
        "unconfirmed_unruled": unconfirmed,
    }
    return items, meta


def draw_pages(ed: Edition, seed: int, k: int) -> list[int]:
    pages = sorted({ed.layout.lines[lid].page for r in ed.readings.values() for lid in r.lines})
    return sorted(random.Random(seed).sample(pages, min(k, len(pages))))
