"""Write the Ճաշոց's machine draft: one Markdown file per PDF page, lines in reading order,
into the book's ``draft/``: what other agents read while no labeler serves the book.
Gemini's reading, with the ``՚ի`` rule (the labeler's prefill), each line after its id; a
line no engine read yet says so.

By default the draft shows no line groups, as the book's public folder must before its
final release (docs/backlog/multi_book_repo.md, R1): no ``⚑`` and no engines' readings,
from which anyone could recompute the groups. So a line whose corrector answer fell back
to an engine's reading (the run's ``fallback``) prints ``_(no machine reading)_`` in place
of its text, as a line no engine read yet prints why it has none (maintainer, 2026-12-27). ``--groups`` writes the draft in the
labeler's groups (``dev.ocr_eval.gemini_engine``), for its final release or for reading
outside the public folder: a consensus line plain, a flagged one marked ⚑ with the
engines' readings below it. Every other line's text is the same in both.

    GRABAR_BOOK=chashots PYTHONPATH=. <main checkout>/.venv/bin/python \
        experiments/chashots_pilot/make_draft.py <the book's root>/draft [--groups]

It reads the layout and the book-wide run's predictions (``runs/bookwide/predictions/``,
gitignored) from the book's root, or wherever ``GRABAR_BOOK_ROOT`` points.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import books
from dev.line_review import layout
from dev.ocr_eval import common
from dev.ocr_eval.gemini_engine import CORRECTOR, ENGINES, load_inputs, page_groups

INDENT = "&nbsp;" * 4
NO_READING = "_(no machine reading)_"  # a fallback line, without --groups


def heading(page: int) -> str:
    rules = books.rules()
    printed = rules.printed_page(page)
    part = next((n for n, (a, b, _) in enumerate(rules.PARTS, 1) if a <= page <= b), None)
    where = f" · printed p.{printed}, part {part}" if printed else " · unnumbered (blank)"
    return f"# Ճաշոց Գիրք — PDF page {page}{where}"


def page_text(page: int, preds: dict[str, dict], fallback: set[str],
              counts: dict[str, int], groups: bool = False) -> str:
    """One page's draft; with ``groups``, its flagged lines marked ⚑ with the engines'
    readings below them, else its fallback lines with no text (``NO_READING``)."""
    lines = sorted(layout.page_record(page)["lines"], key=lambda ln: ln["order"])
    by_group = page_groups(page, preds, fallback)
    flagged, unread = set(by_group["flagged"]), set(by_group["unread"])
    flag = "⚑ " if groups else ""
    body = [heading(page), ""]
    if not lines:
        body.append("_(blank page)_")
    for ln in lines:
        region, lid = ln["region"], ln["id"]
        counts["lines"] += 1
        if region in unread:
            counts["unread"] += 1
            body.append(f"`{lid}` {flag}_(not read yet: the line's box changed after the run)_  ")
            continue
        if not groups and region in fallback:  # its text is an engine's reading
            counts["no_reading"] = counts.get("no_reading", 0) + 1
            body.append(f"`{lid}` {NO_READING}  ")
            continue
        g = preds[CORRECTOR].get(region) or ""
        if not groups or region not in flagged:
            body.append(f"`{lid}` {g}  ")
            continue
        engines = [preds[e].get(region) or "" for e in ENGINES]
        counts["flagged"] += 1
        body.append(f"`{lid}` ⚑ {g}  ")
        body.append(f"{INDENT}↳ tess: {engines[0]} · paddle: {engines[1]}  ")
    return "\n".join(body) + "\n"


def main(out: Path, groups: bool = False) -> None:
    if not layout.pages():  # first: a root not here yet has no predictions either
        raise SystemExit(f"no layout under {books.root()}: set GRABAR_BOOK_ROOT to the book's data")
    _, preds, fallback = load_inputs(common.BOOK_PREDICTIONS_DIR)
    out.mkdir(parents=True, exist_ok=True)
    counts = {"lines": 0, "flagged": 0, "unread": 0, "no_reading": 0}
    pages = layout.pages()
    for page in pages:
        text = page_text(page, preds, fallback, counts, groups)
        (out / f"page_{page:04d}.md").write_text(text, encoding="utf-8")
    flagged = (f"{counts['flagged']} flagged ⚑, " if groups else
               f"no groups shown, {counts['no_reading']} fallback lines with no machine reading, ")
    print(f"{counts['lines']} lines, {flagged}{counts['unread']} not read, "
          f"{len(pages)} pages -> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", type=Path, help="the draft's folder (<the book's root>/draft)")
    ap.add_argument("--groups", action="store_true",
                    help="mark flagged lines ⚑ with the engines' readings (not before the "
                         "book's final release in its public folder)")
    args = ap.parse_args()
    main(args.out, args.groups)
