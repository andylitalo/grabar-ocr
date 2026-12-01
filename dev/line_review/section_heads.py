"""List the marked Vol I season headings beside corpus/STRUCTURE.md's Vol I table.

For the maintainer to read, not a pass/fail check (docs/backlog/book_structure.md, "Vol I
sections"): the table's rows are finer than seasons and were written from the old OCR.
Rows and headings are printed in page order. Worth a look: a heading on a page no row
covers (``no row``), and a row naming a canon with no heading within a page of it
(``no heading near``).

Each season starts at its **thematic verse**: the nearest earlier page with lines before
the heading's page, which holds only a short verse (book_structure.md, "Thematic
verses"). It's found, not marked, and printed under ``v`` before the heading. A verse page
with more than ``EPIGRAPH_MAX_LINES`` lines, or with marks of its own, is flagged
(``not a verse page?``).

    uv run python -m dev.line_review.section_heads

Each heading shows its line id and a reading of the line: the v4 correction where one
exists, else ``tess-calfa-n`` (raw OCR, for orientation only).
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import storage

STRUCTURE = storage.REPO_ROOT / "corpus" / "STRUCTURE.md"
CEILING = storage.REPO_ROOT / "data" / "ocr_predictions" / "ceiling"
READINGS = ("corr-gemini-3.1-pro-v4+rules", "tess-calfa-n")  # first one with the line wins
EPIGRAPH_MAX_LINES = 4
_PAGE = re.compile(r"(\d{3})(?:\s*[–-]\s*(\d{3}))?")


@dataclass
class Row:
    section: str
    pages_text: str
    pages: set[int]


def vol_one_rows(text: str) -> list[Row]:
    """The rows of the "Volume I — section index" table: section text, the Page(s) cell
    as written, and the pages it names (``457–458`` -> {457, 458}; ``512, 519`` -> both)."""
    start = text.index("## Volume I")
    end = text.find("\n---", start)
    rows = []
    for line in text[start:end if end >= 0 else None].splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.lstrip().startswith("|"):
            continue
        pages: set[int] = set()
        for a, b in _PAGE.findall(cells[1]):
            pages.update(range(int(a), int(b or a) + 1))
        if pages:
            rows.append(Row(cells[0].replace("**", ""), cells[1], pages))
    return rows


def marked_heads() -> list[tuple[int, str]]:
    """(page, line id) of every marked heading on a verified Vol I page, in book order."""
    out = []
    for page, status in storage.page_statuses().items():
        path = storage.verified_path(page)
        if page not in storage.VOL_I_PAGES or status != "verified" or not path.exists():
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        out += [(page, i) for i in record.get("section_heads", [])]
    return out


def page_lines(page: int) -> list[str] | None:
    """Line ids of a verified page in reading order, or None if it has no verified file."""
    path = storage.verified_path(page)
    if not path.exists():
        return None
    return [line["id"] for line in json.loads(path.read_text(encoding="utf-8"))["lines"]]


def epigraph(head_page: int, heads: list[tuple[int, str]]) -> tuple[int, list[str], bool] | None:
    """The thematic verse before a season heading on ``head_page``: (page, line ids, ok).
    The page is the nearest earlier Vol I page with lines; ``ok`` is False when it has
    more than EPIGRAPH_MAX_LINES lines or marked headings of its own."""
    marked = {p for p, _ in heads}
    for page in range(head_page - 1, storage.VOL_I_PAGES.start - 1, -1):
        ids = page_lines(page)
        if ids:
            return page, ids, len(ids) <= EPIGRAPH_MAX_LINES and page not in marked
    return None


def readings() -> list[dict[str, str]]:
    out = []
    for name in READINGS:
        path = CEILING / f"{name}.json"
        out.append(json.loads(path.read_text(encoding="utf-8")).get("lines", {})
                   if path.exists() else {})
    return out


def reading(line_id: str, sources: list[dict[str, str]]) -> str:
    return next((s[line_id] for s in sources if line_id in s), "")


def report(rows: list[Row], heads: list[tuple[int, str]],
           sources: list[dict[str, str]]) -> str:
    events = [(min(r.pages), 0, n) for n, r in enumerate(rows)]
    events += [(page, 1, n) for n, (page, _) in enumerate(heads)]
    head_pages = {p for p, _ in heads}
    covered = set().union(*(r.pages for r in rows)) if rows else set()
    out = [f"{len(heads)} season heading(s) marked on "
           f"{len(head_pages)} page(s); {len(rows)} rows in {STRUCTURE.name}'s Vol I table", ""]
    firsts = {p: i for p, i in reversed(heads)}  # first marked line on each page
    for _, kind, n in sorted(events):
        if kind == 1 and firsts.get(heads[n][0]) == heads[n][1]:
            verse = epigraph(heads[n][0], heads)
            if verse is None:
                out.append("v  (no verse page before it)")
            else:
                page, ids, ok = verse
                note = "" if ok else "   <- not a verse page?"
                text = " / ".join(reading(i, sources) for i in ids[:EPIGRAPH_MAX_LINES])
                out.append(f"v  p.{page:<11} {len(ids)} line(s)  {text}{note}")
        if kind == 0:
            r = rows[n]
            near = any(abs(p - q) <= 1 for p in r.pages for q in head_pages)
            note = "   <- no heading near" if "canon" in r.section.lower() and not near else ""
            out.append(f"  {r.pages_text:<14} {r.section}{note}")
        else:
            page, line_id = heads[n]
            note = "   <- no row" if page not in covered else ""
            text = reading(line_id, sources)
            out.append(f"§ p.{page:<12} {line_id}  {text}{note}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--structure", type=Path, default=STRUCTURE)
    args = ap.parse_args(argv)
    print(report(vol_one_rows(args.structure.read_text(encoding="utf-8")), marked_heads(),
                 readings()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
