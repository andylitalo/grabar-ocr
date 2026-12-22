"""Cut a book's PDF into one PDF per page, under the chosen book's root: the input every
layout step reads (``data/pages/<N>.pdf``, N = PDF page).

    GRABAR_BOOK=chashots uv run python -m data_prep.cut_book_pages \
        --pdf "../resources/Ճաշոց Գիրք.pdf" --pages 7-824

A page already cut is left as it is, so a run can widen its range. Page numbers are the
PDF's, counted from 1; ``--pages`` takes ``FIRST-LAST`` or a comma list.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import fitz  # PyMuPDF

import books


def parse_pages(spec: str) -> list[int]:
    if "-" in spec:
        first, last = map(int, spec.split("-"))
        return list(range(first, last + 1))
    return [int(p) for p in spec.split(",")]


def cut(pdf: Path, pages: list[int], out: Path) -> int:
    """Write each of ``pages`` of ``pdf`` to ``out/<N>.pdf``; the number written."""
    src = fitz.open(pdf)
    bad = [p for p in pages if not 1 <= p <= src.page_count]
    if bad:
        raise SystemExit(f"{pdf.name} has {src.page_count} pages: no {bad[:5]}")
    out.mkdir(parents=True, exist_ok=True)
    written = 0
    for p in pages:
        path = out / f"{p}.pdf"
        if path.exists():
            continue
        one = fitz.open()
        one.insert_pdf(src, from_page=p - 1, to_page=p - 1)
        one.save(path)
        written += 1
    return written


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pdf", type=Path, required=True)
    ap.add_argument("--pages", required=True, help="FIRST-LAST, or comma-separated PDF pages")
    a = ap.parse_args(argv)
    out = books.root() / "data" / "pages"
    n = cut(a.pdf, parse_pages(a.pages), out)
    print(f"{books.current().id}: {n} pages cut into {out}")


if __name__ == "__main__":
    main()
