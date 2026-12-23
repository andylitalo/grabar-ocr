"""Write the Ճաշոց's machine draft: one Markdown file per PDF page, lines in reading order,
into the private ``grabar-chashots``' ``draft/``: what other agents read while no labeler
serves the book. Gemini's reading, with the ``՚ի`` rule (the labeler's prefill), in the
labeler's groups (``dev.ocr_eval.gemini_engine``): a consensus line is plain, a flagged
one is marked ⚑ with the engines' readings below it.

    GRABAR_BOOK=chashots PYTHONPATH=. <main checkout>/.venv/bin/python \
        experiments/chashots_pilot/make_draft.py ../grabar-chashots/draft
"""

from __future__ import annotations

import sys
from pathlib import Path

import books
from dev.line_review import layout
from dev.ocr_eval import common
from dev.ocr_eval.gemini_engine import CORRECTOR, ENGINES, load_inputs, page_groups

INDENT = "&nbsp;" * 4


def heading(page: int) -> str:
    rules = books.rules()
    printed = rules.printed_page(page)
    part = next((n for n, (a, b, _) in enumerate(rules.PARTS, 1) if a <= page <= b), None)
    where = f" · printed p.{printed}, part {part}" if printed else " · unnumbered (blank)"
    return f"# Ճաշոց Գիրք — PDF page {page}{where}"


def page_text(page: int, preds: dict[str, dict], fallback: set[str],
              counts: dict[str, int]) -> str:
    lines = sorted(layout.page_record(page)["lines"], key=lambda ln: ln["order"])
    groups = page_groups(page, preds, fallback)
    flagged, unread = set(groups["flagged"]), set(groups["unread"])
    body = [heading(page), ""]
    if not lines:
        body.append("_(blank page)_")
    for ln in lines:
        region, lid = ln["region"], ln["id"]
        counts["lines"] += 1
        if region in unread:
            counts["unread"] += 1
            body.append(f"`{lid}` ⚑ _(not read yet: the line's box changed after the run)_  ")
            continue
        g = preds[CORRECTOR].get(region) or ""
        if region not in flagged:
            body.append(f"`{lid}` {g}  ")
            continue
        engines = [preds[e].get(region) or "" for e in ENGINES]
        counts["flagged"] += 1
        body.append(f"`{lid}` ⚑ {g}  ")
        body.append(f"{INDENT}↳ tess: {engines[0]} · paddle: {engines[1]}  ")
    return "\n".join(body) + "\n"


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    _, preds, fallback = load_inputs(common.BOOK_PREDICTIONS_DIR)
    counts = {"lines": 0, "flagged": 0, "unread": 0}
    pages = layout.pages()
    for page in pages:
        text = page_text(page, preds, fallback, counts)
        (out / f"page_{page:04d}.md").write_text(text, encoding="utf-8")
    print(f"{counts['lines']} lines, {counts['flagged']} flagged ⚑, {counts['unread']} not read, "
          f"{len(pages)} pages -> {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
