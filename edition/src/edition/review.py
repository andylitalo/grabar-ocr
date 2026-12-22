"""What the maintainer looks at for step 3's gate (Phase 13, "Gate", joins; maintainer,
2026-12-16, C6): every unconfirmed line-end hyphen, ruled in one sitting
(``candidates``), then a seeded sample of the confirmed joins and of the line ends left
unjoined (``draw``), and a few pages of paragraph breaks to look over (``draw_pages``).
``gate`` scores the sample's answers once they are committed.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from math import comb
from pathlib import Path

from . import joins
from .build import Edition

CONTEXT = 25  # reading characters shown either side of a sampled line end
ANSWERS = "grabar-edition join gate answers"
SAMPLE = "grabar-edition join sample"
ALPHA = 0.05


class GateError(ValueError):
    """The answers don't belong to this sample."""


def _classified(ed: Edition, vocab: Counter) -> list[tuple[joins.Break, str, str | None]]:
    """Every line-end hyphen within a unit, in book order, with its group and proposal."""
    out = []
    for r in ed.readings.values():
        for b in joins.breaks(list(r.lines), ed.release.text)[0]:
            out.append((b, *joins.classify(b, vocab, ed.rulings)))
    return out


def candidates(ed: Edition, vocab: Counter) -> tuple[list[dict], Counter]:
    """The line-end hyphens not confirmed and not ruled, in book order, each with its
    group, the proposed reading (``schwa``) and the ids a ruling on it takes; and the
    count of every group."""
    rows: list[dict] = []
    groups: Counter = Counter()
    for b, g, proposed in _classified(ed, vocab):
        groups[g] += 1
        if g in ("confirmed", "ruled"):
            continue
        rows.append({"n": len(rows) + 1, "group": g, "line": b.line, "next": b.next,
                     "quoted": b.quoted, "proposed": proposed,
                     # a form ruling needs a word on both sides of the hyphen
                     "form_id": f"f:{joins.fold(b.quoted)}" if b.right else None,
                     "token_id": f"t:{b.line}",
                     "pages": sorted({ed.layout.lines[b.line].page, ed.layout.lines[b.next].page})})
    return rows, groups


def _excerpt(ed: Edition) -> dict[str, str]:
    """For each line, the reading around its end, a paragraph break shown as ``⏎``."""
    out = {}
    for r in ed.readings.values():
        for s in r.segments:
            if s.op in ("join", "break"):
                a, b = max(0, s.r_start - CONTEXT), s.r_end + CONTEXT
                out[s.line_id] = r.text[a:b].replace("\n", " ⏎ ")
    return out


def draw(ed: Edition, vocab: Counter, seed: int, n_joins: int, n_ends: int) -> tuple[list[dict], dict]:
    """A seeded uniform sample of the joins applied by default whose word is confirmed,
    and of the line ends left unjoined within units (a line without a hyphen and the
    line after it)."""
    confirmed, unconfirmed = [], 0
    for b, g, _ in _classified(ed, vocab):
        if g == "confirmed":
            confirmed.append((b.line, b.next))
        elif g != "ruled":
            unconfirmed += 1
    ends = [(p, n) for r in ed.readings.values() for p, n in zip(r.lines, r.lines[1:])
            if not ed.release.text(p).endswith(joins.HYPHEN)]
    rng = random.Random(seed)
    pick_j = rng.sample(confirmed, min(n_joins, len(confirmed)))
    pick_e = rng.sample(ends, min(n_ends, len(ends)))
    around = _excerpt(ed)
    items = []
    for kind, picks in (("join", pick_j), ("unjoined", pick_e)):
        for p, n in picks:
            items.append({"n": len(items) + 1, "kind": kind, "line": p, "next": n,
                          "reading": around.get(p, "")})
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


def upper_bound(population: int, n: int, k: int, alpha: float = ALPHA) -> int:
    """The most bad items a population can hold while a uniform sample of ``n`` still
    shows ``k`` or fewer with probability ``alpha`` or more (exact, hypergeometric)."""
    def p_at_most(bad: int) -> float:
        return sum(comb(bad, i) * comb(population - bad, n - i)
                   for i in range(k + 1)) / comb(population, n)

    bad = k
    while bad < population and p_at_most(bad + 1) >= alpha:
        bad += 1
    return bad


def gate(answers: Path, sample: dict) -> dict:
    """Score committed answers against a fresh draw (``sample``: ``draw``'s meta with its
    ``items``, ``release``, ``inputs`` and ``vocab``). The gate passes when every
    unconfirmed join is ruled (C6) and every item is answered, none wrong or unsure."""
    rows = [json.loads(x) for x in answers.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not rows or rows[0].get("format") != ANSWERS:
        raise GateError(f"{answers} is not a {ANSWERS} file")
    head, got = rows[0], rows[1:]
    for k in ("seed", "release", "inputs", "vocab", "joins", "unjoined"):
        if head.get(k) != sample.get(k):
            raise GateError(f"{answers}: {k} is {head.get(k)!r}, the draw's is {sample.get(k)!r}")
    key = ("n", "kind", "line", "next")
    if [tuple(x.get(k) for k in key) for x in got] != [tuple(x[k] for k in key) for x in sample["items"]]:
        raise GateError(f"{answers}: the items aren't this draw's")
    unruled = sample["unconfirmed_unruled"]
    out: dict = {"pass": unruled == 0, "unconfirmed_unruled": unruled}
    for kind, pool in (("join", "joins"), ("unjoined", "unjoined")):
        its = [x for x in got if x["kind"] == kind]
        tally = Counter(x.get("answer") or "unanswered" for x in its)
        population = sample[pool]["population"]
        out[pool] = {
            "drawn": len(its), "population": population, "answers": dict(sorted(tally.items())),
            "wrong": [x["line"] for x in its if x.get("answer") == "wrong"],
            "upper_bound": upper_bound(population, len(its), tally["wrong"]),
        }
        if tally["wrong"] or tally["unsure"] or tally["unanswered"]:
            out["pass"] = False
    return out
