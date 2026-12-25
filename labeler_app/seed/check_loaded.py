"""Check a book loaded in a labeler database against its sources, page by page
(docs/backlog/second_book.md, step 4): every page of the layout with lines is loaded with
its printed number, size, section titles, priority and image; its live lines are the
layout's, but for those an admin marked Not text (retired with no successor, counted as
``not_text``), in order, with ids carrying the book's prefix, their boxes, the group the pinned
groups file gives, the readings, prefill and prefill engine of the predictions files the
groups were made from (the corrector's with the groups' rules), and the *u* the audit
seed the book was loaded with draws (``--seed``; a dev seed needs none); its image in the
local images folder is its render, byte for byte (sha256). Nothing is compared to the bundle:
``load`` already refuses a page loaded differently from its bundle, so this checks the
bundle's writer and the load together.

Runs in the root env with ``GRABAR_BOOK`` naming the book (the Ճաշոց's: groups by
``dev.ocr_eval.gemini_engine``; another rule's groups would need their own reader)::

    GRABAR_BOOK=chashots uv run python -m labeler_app.seed.check_loaded \\
        --database-url postgresql://… --images IMAGES_DIR \\
        [--groups ../grabar-chashots/data/freezes/chashots-2026-cycle1.jsonl] \\
        [--seed ../grabar-ocr-private/books/chashots/audit/chashots-2026/cycle1/seed.json]

Prints one line per mismatch and the counts; exits 1 on any mismatch. Read only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
from collections.abc import Mapping
from pathlib import Path

import psycopg
from grabar_shared import audit, ids
from grabar_shared.text import fold
from labeler.claims import config_key
from psycopg.rows import dict_row

import books
from dev.line_review import layout, storage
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
    """The groups file, and the predictions it was made from (refused if they changed),
    the corrector's with the groups' rules (``gemini_engine.load_inputs``)."""
    header, of = gemini_engine.read(groups)
    files, preds, _ = gemini_engine.load_inputs(predictions, header["corrector"], header["engines"])
    for name, path in files.items():
        if gemini_engine._sha256(path) != header["inputs"][name]:
            raise SystemExit(f"{path} is not the file the groups were made from")
    return header, of, preds


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed_of(conn: psycopg.Connection, book: str, path: Path | None) -> str:
    """The audit seed the book was loaded with: ``dev`` for a dev load, else the seed in
    ``path``, refused unless its commitment is the one ``config`` holds."""
    row = conn.execute(
        "SELECT value FROM config WHERE key = %s", (config_key(book, "seed"),)
    ).fetchone()
    if row is None:
        raise SystemExit(f"{book} has no seed in config: not loaded")
    if row["value"] == "dev":
        return "dev"
    if path is None:
        raise SystemExit(f"{book} was loaded with a real seed: name its file with --seed")
    seed = audit.check_seed(json.loads(path.read_text(encoding="utf-8")), layout.LAYOUT_ID)
    if audit.seed_sha256(seed) != row["value"]:
        raise SystemExit(f"{path}: not the seed {book} was loaded with")
    return seed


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
    seed: str,
    layout_dir: Path | None = None,
    renders: Path | None = None,
) -> list[str]:
    """What differs between one loaded page and its sources (empty: nothing). ``renders``:
    the folder of the book's page renders (default ``storage.RENDER_DIR``)."""
    rec = layout.page_record(page, layout_dir)
    where = f"{book} p{page}"
    row = conn.execute(
        "SELECT page_number, layout, width, height, image, section_titles, priority "
        "FROM page WHERE book = %s AND page = %s",
        (book, page),
    ).fetchone()
    if row is None:
        return [f"{where}: not loaded"]
    out = []
    corrector, engines = header["corrector"], header["engines"]
    # a line an admin marked Not text left the layout on purpose (``claims.not_text``)
    not_text = {
        r["region"]
        for r in conn.execute(
            "SELECT region FROM region WHERE book = %s AND page = %s "
            "AND state = 'retired' AND successor IS NULL",
            (book, page),
        )
    }
    lines = sorted(
        (ln for ln in rec["lines"] if ids.in_book(ln["region"], book) not in not_text),
        key=lambda ln: ln["order"],
    )
    want = {
        "page_number": (rec.get("page_number") or {}).get("value"),
        "layout": layout.LAYOUT_ID,
        "width": rec["render"]["width"],
        "height": rec["render"]["height"],
        "image": f"{book}/page_{page}/render.png",
        "section_titles": rec.get("section_titles", []),
        # the lines with no corrector reading (labeler.cli._priority, one corrector)
        # as loaded (``cli._priority``): Not text later leaves it as it was
        "priority": float(sum(preds[corrector].get(ln["region"]) is None for ln in rec["lines"])),
    }
    out += [f"{where}: {k} {row[k]!r}, not {v!r}" for k, v in want.items() if row[k] != v]
    path = images / row["image"]
    render = (renders or storage.RENDER_DIR) / f"page_{page}" / "render.png"
    if not path.is_file():
        out.append(f"{where}: no image at {path}")
    elif png_size(path) != (want["width"], want["height"]):
        out.append(f"{where}: image {path} is {png_size(path)}, not the render's size")
    elif not render.is_file() or _sha256(path) != _sha256(render):
        out.append(f"{where}: image {path} is not the render {render}")
    loaded = conn.execute(
        "SELECT region, line_id, ord, boundary, bbox, grp, prefill_engine, prefill_raw, prefill, "
        "readings, capital, u_audit, u_blank, u_engine FROM region "
        "WHERE book = %s AND page = %s AND state = 'live' ORDER BY ord",
        (book, page),
    ).fetchall()
    if len(loaded) != len(lines):
        out.append(f"{where}: {len(loaded)} live lines loaded, the layout has {len(lines)}")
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
        if r["prefill_engine"] != (None if text is None else gemini_engine.NAME):
            problems.append(f"prefill engine {r['prefill_engine']}")
        shared = ids.in_book(ln["region"], book)
        u = {
            "u_audit": audit.audit_u(seed, audit.CONSENSUS_AUDIT, shared)
            if groups.get(ln["region"]) == gemini_engine.CONSENSUS else None,
            "u_blank": audit.audit_u(seed, audit.BLANK, shared),
            "u_engine": audit.audit_u(seed, audit.ENGINE, shared),
        }
        problems += [k for k, v in u.items() if r[k] != v]
        rs = r["readings"] or {}
        if rs.get("trio") != {gemini_engine.NAME: _folded(text)}:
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
    seed: Path | None = None,
    renders: Path | None = None,
) -> tuple[dict, list[str]]:
    """Counts and mismatches of ``book`` in the database against its sources; ``seed``:
    the audit seed's file, when the book was loaded with a real one."""
    header, of, preds = _sources(groups, predictions or common.BOOK_PREDICTIONS_DIR)
    value = seed_of(conn, book, seed)
    pages = [p for p in layout.pages(layout_dir) if (layout.page_record(p, layout_dir) or {}).get("lines")]
    out = []
    for page in pages:
        out += check_page(conn, book, page, of.get(page, {}), header, preds, images, value,
                          layout_dir, renders)
    extra = [
        r["page"]
        for r in conn.execute("SELECT page FROM page WHERE book = %s ORDER BY page", (book,))
        if r["page"] not in set(pages)
    ]
    out += [f"{book} p{p}: loaded, but not a page of the layout with lines" for p in extra]
    n = conn.execute(
        "SELECT count(*) FILTER (WHERE state = 'live') AS n, "
        "count(*) FILTER (WHERE state = 'retired' AND successor IS NULL) AS not_text "
        "FROM region WHERE book = %s",
        (book,),
    ).fetchone()
    counts = {"pages": len(pages), "lines": sum(len(layout.lines(p, layout_dir)) for p in pages),
              "loaded_lines": n["n"], "not_text": n["not_text"], "mismatches": len(out)}
    return counts, out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--database-url", default=os.environ.get("LABELER_DATABASE_URL"))
    ap.add_argument("--images", type=Path, required=True,
                    help="the local images folder (LABELER_IMAGES_DIR: <book>/page_<N>/render.png)")
    ap.add_argument("--groups", type=Path, default=gemini_engine.PATH)
    ap.add_argument("--seed", type=Path, help="the audit seed's file, for a book loaded with one")
    a = ap.parse_args(argv)
    if not a.database_url:
        ap.error("--database-url or LABELER_DATABASE_URL")
    if BOOK == ids.DEFAULT_BOOK:
        ap.error("set GRABAR_BOOK to the book to check (its groups come from a rule's file)")
    with psycopg.connect(a.database_url, row_factory=dict_row) as conn:
        counts, out = check(conn, a.groups, a.images, seed=a.seed)
    for line in out:
        print(line)
    print(json.dumps(counts))
    sys.exit(1 if out else 0)


if __name__ == "__main__":
    main()
