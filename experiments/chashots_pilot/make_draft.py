"""Write the Ճաշոց's machine draft: one Markdown file per PDF page, lines in reading order,
into the private ``grabar-chashots``' ``draft/``: what other agents read while no labeler
serves the book. A line where Gemini matches an engine is plain; any other is flagged ⚑
with the engines' readings below it (the routing of the book-wide run).

    GRABAR_BOOK=chashots PYTHONPATH=. <main checkout>/.venv/bin/python \
        experiments/chashots_pilot/make_draft.py ../grabar-chashots/draft
"""

from __future__ import annotations

import sys
from pathlib import Path

from grabar_shared.text import apostrophe_i

import books
from dev.line_review import layout
from dev.ocr_eval import common
from dev.ocr_eval.typed import same

CORRECTOR = "corr-gemini-4-carbon-jv4-lowres"
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
INDENT = "&nbsp;" * 4


def heading(page: int) -> str:
    rules = books.rules()
    printed = rules.printed_page(page)
    part = next((n for n, (a, b, _) in enumerate(rules.PARTS, 1) if a <= page <= b), None)
    where = f" · printed p.{printed}, part {part}" if printed else " · unnumbered (blank)"
    return f"# Ճաշոց Գիրք — PDF page {page}{where}"


def skipped(gemini: str, readings: list[str]) -> bool:
    """Gemini's reading matches an engine's: the line the first pass skips."""
    return any(same(apostrophe_i(gemini), apostrophe_i(r)) for r in readings)


def page_text(page: int, preds: dict[str, dict], needs_review: set[str],
              counts: dict[str, int]) -> str:
    lines = sorted(layout.page_record(page)["lines"], key=lambda ln: ln["order"])
    body = [heading(page), ""]
    if not lines:
        body.append("_(blank page)_")
    for ln in lines:
        region, lid = ln["region"], ln["id"]
        counts["lines"] += 1
        if not any(region in p for p in preds.values()):
            counts["unread"] += 1
            body.append(f"`{lid}` ⚑ _(not read yet: the line's box changed after the run)_  ")
            continue
        g = preds[CORRECTOR].get(region) or ""
        engines = [preds[e].get(region) or "" for e in ENGINES]
        if region not in needs_review and skipped(g, engines):
            body.append(f"`{lid}` {g}  ")
            continue
        counts["flagged"] += 1
        body.append(f"`{lid}` ⚑ {g}  ")
        body.append(f"{INDENT}↳ tess: {engines[0]} · paddle: {engines[1]}  ")
    return "\n".join(body) + "\n"


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    common.use_set(common.BOOK)
    raw = {n: common.load_predictions(n) for n in (CORRECTOR, *ENGINES)}
    preds = {n: f["lines"] for n, f in raw.items()}
    needs_review = set(raw[CORRECTOR].get("needs_review", []))
    counts = {"lines": 0, "flagged": 0, "unread": 0}
    pages = layout.pages()
    for page in pages:
        text = page_text(page, preds, needs_review, counts)
        (out / f"page_{page:04d}.md").write_text(text, encoding="utf-8")
    print(f"{counts['lines']} lines, {counts['flagged']} flagged ⚑, {counts['unread']} not read, "
          f"{len(pages)} pages -> {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
