"""List the marked Vol I season headings beside corpus/STRUCTURE.md's Vol I table.

For the maintainer to read, not a pass/fail check (docs/backlog/book_structure.md, "Vol I
sections"): the table's rows are finer than seasons and were written from the old OCR.
Rows and headings are printed in page order. Worth a look: a heading on a page no row
covers (``no row``), and a row naming a canon with no heading within a page of it
(``no heading near``).

    uv run python -m dev.line_review.section_heads

Each heading shows its line id and a reading of the line: the v4 correction where one
exists, else ``hye-calfa-n`` (raw OCR, for orientation only).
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
    for _, kind, n in sorted(events):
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
