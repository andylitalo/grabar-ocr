"""Check a book loaded in a labeler database against its sources, page by page
(docs/backlog/second_book.md, step 4): every page of the layout with lines is loaded with
its printed number, size and image; its live lines are the layout's, in order, with ids
carrying the book's prefix, their boxes, the group the pinned groups file gives, and the
readings and prefill of the predictions files the groups were made from; its image is a
PNG of the render's size in the local images folder. Nothing is compared to the bundle:
``load`` already refuses a page loaded differently from its bundle, so this checks the
bundle's writer and the load together.

Runs in the root env with ``GRABAR_BOOK`` naming the book (the Ճաշոց's: groups by
``dev.ocr_eval.gemini_engine``; another rule's groups would need their own reader)::

    GRABAR_BOOK=chashots uv run python -m labeler_app.seed.check_loaded \\
        --database-url postgresql://… --images IMAGES_DIR \\
        [--groups ../grabar-chashots/data/freezes/chashots-2026-cycle1.jsonl]

Prints one line per mismatch and the counts; exits 1 on any mismatch. Read only.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from collections.abc import Mapping
from pathlib import Path

import psycopg
from grabar_shared import ids
from grabar_shared.text import fold
from psycopg.rows import dict_row

import books
from dev.line_review import layout
from dev.ocr_eval import common, gemini_engine

BOOK = books.current().id


def png_size(path: Path) -> tuple[int, int] | None:
    """A PNG's (width, height) from its header, or None if it isn't a PNG."""
    with path.open("rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def _sources(groups: Path, predictions: Path) -> tuple[dict, dict[int, dict[str, str]], dict]:
    """The groups file, and the predictions it was made from (refused if they changed)."""
    header, of = gemini_engine.read(groups)
    preds = {}
    for name, sha in header["inputs"].items():
        path = predictions / f"{name}.json"
        if gemini_engine._sha256(path) != sha:
            raise SystemExit(f"{path} is not the file the groups were made from")
        preds[name] = json.loads(path.read_text(encoding="utf-8"))["lines"]
    return header, of, preds


def _folded(text: str | None) -> str | None:
    return None if text is None else fold(text)


def check_page(
    conn: psycopg.Connection,
    book: str,
    page: int,
    groups: Mapping[str, str],
    header: dict,
    preds: Mapping[str, Mapping[str, str]],
    images: Path,
    layout_dir: Path | None = None,
) -> list[str]:
    """What differs between one loaded page and its sources (empty: nothing)."""
    rec = layout.page_record(page, layout_dir)
    where = f"{book} p{page}"
    row = conn.execute(
        "SELECT page_number, layout, width, height, image FROM page WHERE book = %s AND page = %s",
        (book, page),
    ).fetchone()
    if row is None:
        return [f"{where}: not loaded"]
    out = []
    want = {
        "page_number": (rec.get("page_number") or {}).get("value"),
        "layout": layout.LAYOUT_ID,
        "width": rec["render"]["width"],
        "height": rec["render"]["height"],
        "image": f"{book}/page_{page}/render.png",
    }
    out += [f"{where}: {k} {row[k]!r}, not {v!r}" for k, v in want.items() if row[k] != v]
    path = images / row["image"]
    if not path.is_file():
        out.append(f"{where}: no image at {path}")
    elif png_size(path) != (want["width"], want["height"]):
        out.append(f"{where}: image {path} is {png_size(path)}, not the render's size")
    lines = sorted(rec["lines"], key=lambda ln: ln["order"])
    loaded = conn.execute(
        "SELECT region, line_id, ord, boundary, bbox, grp, prefill_raw, prefill, readings, "
        "capital FROM region WHERE book = %s AND page = %s AND state = 'live' ORDER BY ord",
        (book, page),
    ).fetchall()
    if len(loaded) != len(lines):
        out.append(f"{where}: {len(loaded)} live lines loaded, the layout has {len(lines)}")
    corrector, engines = header["corrector"], header["engines"]
    for ln, r in zip(lines, loaded):
        lid = ids.in_book(ln["id"], book)
        problems = []
        if (r["region"], r["line_id"]) != (ids.in_book(ln["region"], book), lid):
            problems.append(f"ids {r['region']} {r['line_id']}")
        if not r["region"].startswith(f"{ids.prefix_of(book)}:"):
            problems.append("no book prefix")
        if r["ord"] != ln["order"]:
            problems.append(f"order {r['ord']}")
        if r["boundary"] != ln["boundary"] or r["bbox"] != ln["bbox"]:
            problems.append("box")
        if r["grp"] != groups.get(ln["region"]):
            problems.append(f"group {r['grp']}, not {groups.get(ln['region'])}")
        text = preds[corrector].get(ln["region"])
        if (r["prefill_raw"], r["prefill"]) != (text, _folded(text)):
            problems.append("prefill")
        rs = r["readings"] or {}
        if list((rs.get("trio") or {}).values()) != [_folded(text)]:
            problems.append("the corrector's reading")
        if rs.get("engines") != {e: _folded(preds[e].get(ln["region"])) for e in engines}:
            problems.append("the engines' readings")
        if r["capital"] is not None:
            problems.append("a capital (the book has no capital check)")
        if problems:
            out.append(f"{where} {lid}: " + "; ".join(problems))
    return out


def check(
    conn: psycopg.Connection,
    groups: Path,
    images: Path,
    book: str = BOOK,
    predictions: Path | None = None,
    layout_dir: Path | None = None,
) -> tuple[dict, list[str]]:
    """Counts and mismatches of ``book`` in the database against its sources."""
    header, of, preds = _sources(groups, predictions or common.BOOK_PREDICTIONS_DIR)
    pages = [p for p in layout.pages(layout_dir) if (layout.page_record(p, layout_dir) or {}).get("lines")]
    out = []
    for page in pages:
        out += check_page(conn, book, page, of.get(page, {}), header, preds, images, layout_dir)
    extra = [
        r["page"]
        for r in conn.execute("SELECT page FROM page WHERE book = %s ORDER BY page", (book,))
        if r["page"] not in set(pages)
    ]
    out += [f"{book} p{p}: loaded, but not a page of the layout with lines" for p in extra]
    n = conn.execute(
        "SELECT count(*) AS n FROM region WHERE book = %s AND state = 'live'", (book,)
    ).fetchone()["n"]
    counts = {"pages": len(pages), "lines": sum(len(layout.lines(p, layout_dir)) for p in pages),
              "loaded_lines": n, "mismatches": len(out)}
    return counts, out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--database-url", default=os.environ.get("LABELER_DATABASE_URL"))
    ap.add_argument("--images", type=Path, required=True,
                    help="the local images folder (LABELER_IMAGES_DIR: <book>/page_<N>/render.png)")
    ap.add_argument("--groups", type=Path, default=gemini_engine.PATH)
    a = ap.parse_args(argv)
    if not a.database_url:
        ap.error("--database-url or LABELER_DATABASE_URL")
    if BOOK == ids.DEFAULT_BOOK:
        ap.error("set GRABAR_BOOK to the book to check (its groups come from a rule's file)")
    with psycopg.connect(a.database_url, row_factory=dict_row) as conn:
        counts, out = check(conn, a.groups, a.images)
    for line in out:
        print(line)
    print(json.dumps(counts))
    sys.exit(1 if out else 0)


if __name__ == "__main__":
    main()
