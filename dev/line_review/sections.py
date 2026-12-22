"""Assign every verified line its volume and section, and check the page -> section map.

docs/backlog/book_structure.md, "Assigning lines to sections". The book is walked in
reading order (page, then each page's ``order``). A section runs from its opening line to
the line before the next opening. Openings come from three places:

- **Named sections** (``NAMED``): the Vol I front matter, the Vol II preface, the Great
  Paschal table and the colophon. Each opens at the first line of its first page. Their
  pages are written down here from book_structure.md "Volumes", not inferred.
- **Vol II taregir letters**: the review's ``section_titles`` marks. A letter's section opens
  at the first line after the mark in reading order, found by geometry (the mark is a box,
  not a line). Ա is the exception: «ԳԻՐ ՏԱՐՒՈՅՆ» ("Letter of the year"), printed above it
  on p.557, heads the laydown, and the preface ends on p.556, so Ա opens at the one line
  above its mark, p.557's first (``OPENS_AT_PAGE_TOP``). The mark is still checked.
- **Vol I season headings**: the ``section_heads`` marks. A season opens at its thematic
  verse, the nearest earlier page with lines (``section_heads.epigraph``). A verse page
  that doesn't look like one (more than four lines, or marks of its own) is refused, and
  so is a heading that isn't the first line of its page.

A section's id is the region id of its first line. Its natural key, where one exists now,
is the taregir letter or the named section's key; Vol I seasons get theirs from the
corrected text later (book_structure.md, "Ids").

    uv run python -m dev.line_review.sections            # check the committed map; print the gate
    uv run python -m dev.line_review.sections --write    # rewrite the committed map

The check fails if the committed CSV differs from the walk, if any line in pp.453-643
lacks exactly one section, or if the Vol II letters disagree with armenian-lectionary's
``second_volume_index.csv``. It then prints the Vol I list for the maintainer to read
against ``corpus/STRUCTURE.md`` (not pass/fail).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

import books

from . import section_heads, storage

BOOK_PAGES = range(453, 644)
MAP_PATH = storage.REPO_ROOT / "data" / "sections" / "sections.csv"
INDEX_PATH = (books.CODE_ROOT.parent / "armenian-lectionary" / "docs" / "sources"
              / "second_volume_index.csv")

# Volume of each page (book_structure.md, "Volumes"). p.552 is blank, so it has no lines.
VOLUMES = (("I", range(453, 552)), ("II", range(552, 640)), ("back_matter", range(640, 644)))
VOL_II_LETTER_PAGES = range(557, 639)
VOL_II_LAST_PAGE = 639  # Ք runs pp.638-639

# (key, first page): each opens at the first line of its page.
NAMED = (
    ("vol1_front_matter", 453),  # title page, dedication (p.455 is blank)
    ("vol2_preface", 553),       # Vol II title page and preface §First-§Seventh
    ("paschal_table", 640),      # the explanation (p.640) and the table (p.641)
    ("colophon", 642),           # the colophon and the note on the Vol II lists
)
OPENS_AT_PAGE_TOP = {"Ա"}

FIELDS = ("section", "volume", "key", "opened_by", "first_page", "last_page",
          "first_line", "last_line", "lines")


class SectionError(ValueError):
    """The marks or pages can't be turned into sections as the plan describes."""


@dataclass(frozen=True)
class Line:
    page: int
    order: int
    id: str
    region: str
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True)
class Opening:
    line: Line
    volume: str
    key: str
    opened_by: str  # named | taregir | season


@dataclass
class Section:
    opening: Opening
    lines: list[Line]

    def row(self) -> dict[str, str]:
        o = self.opening
        return {"section": o.line.region, "volume": o.volume, "key": o.key,
                "opened_by": o.opened_by, "first_page": str(self.lines[0].page),
                "last_page": str(self.lines[-1].page), "first_line": self.lines[0].id,
                "last_line": self.lines[-1].id, "lines": str(len(self.lines))}


def volume_of(page: int) -> str:
    for name, pages in VOLUMES:
        if page in pages:
            return name
    raise SectionError(f"p.{page} is outside the book (pp.{BOOK_PAGES.start}-"
                       f"{BOOK_PAGES.stop - 1})")


def load_pages(pages: range = BOOK_PAGES) -> dict[int, dict]:
    """The verified record of every page, keyed by page. A missing file is an error: a
    page's lines can't be assigned unless it was verified (a blank page has an empty list)."""
    out = {}
    for page in pages:
        path = storage.verified_path(page)
        if not path.exists():
            raise SectionError(f"p.{page} has no verified file ({path})")
        out[page] = json.loads(path.read_text(encoding="utf-8"))
    return out


def page_lines(record: dict) -> list[Line]:
    lines = sorted(record["lines"], key=lambda ln: ln["order"])
    return [Line(record["page"], ln["order"], ln["id"], ln["region"], tuple(ln["bbox"]))
            for ln in lines]


def line_after_mark(lines: list[Line], box: list[float], page: int, letter: str) -> Line:
    """The first line in reading order below the mark. Every line before it in reading
    order must end above the mark's top, and every line from it on must start below the
    mark's bottom: a letter mark spans the page's width, so reading order and height must
    agree about which lines come after it."""
    _, top, _, bottom = box
    below = [ln for ln in lines if ln.bbox[1] >= bottom]
    if not below:
        raise SectionError(f"p.{page} {letter}: no line below the mark")
    first = min(below, key=lambda ln: ln.order)
    for ln in lines:
        after = ln.order >= first.order
        if (after and ln.bbox[1] < bottom) or (not after and ln.bbox[3] > top):
            raise SectionError(f"p.{page} {letter}: line {ln.id} straddles the mark in "
                               f"reading order")
    return first


def openings(records: dict[int, dict]) -> list[Opening]:
    lines = {page: page_lines(rec) for page, rec in records.items()}
    found: list[Opening] = []

    for key, page in NAMED:
        if not lines.get(page):
            raise SectionError(f"named section {key} starts on p.{page}, which has no lines")
        found.append(Opening(lines[page][0], volume_of(page), key, "named"))

    for page, rec in records.items():
        for mark in rec.get("section_titles") or []:
            letter = mark["letter"]
            if page not in VOL_II_LETTER_PAGES:
                raise SectionError(f"taregir mark {letter} on p.{page}, outside "
                                   f"pp.{VOL_II_LETTER_PAGES.start}-"
                                   f"{VOL_II_LETTER_PAGES.stop - 1}")
            line = line_after_mark(lines[page], mark["box"], page, letter)
            if letter in OPENS_AT_PAGE_TOP:
                above = [ln for ln in lines[page] if ln.order < line.order]
                if len(above) != 1:
                    raise SectionError(f"p.{page} {letter}: opens at its heading above the "
                                       f"mark, but {len(above)} lines are above it, not 1")
                line = above[0]
            found.append(Opening(line, "II", letter, "taregir"))

    heads = [(page, i) for page, rec in records.items() for i in rec.get("section_heads") or []]
    for page in sorted({p for p, _ in heads}):
        if page not in storage.VOL_I_PAGES:
            raise SectionError(f"season heading on p.{page}, outside Vol I")
        if lines[page][0].id not in {i for p, i in heads if p == page}:
            raise SectionError(f"p.{page}: the page's first line {lines[page][0].id} isn't "
                               f"a season heading, so the lines above the heading would "
                               f"fall before its verse")
        verse = section_heads.epigraph(page, heads)
        if verse is None:
            raise SectionError(f"p.{page}: no verse page before the season heading")
        vpage, _, ok = verse
        if not ok:
            raise SectionError(f"p.{page}: the verse page p.{vpage} has more than "
                               f"{section_heads.EPIGRAPH_MAX_LINES} lines or marks of its own")
        found.append(Opening(lines[vpage][0], "I", "", "season"))

    found.sort(key=lambda o: (o.line.page, o.line.order))
    for a, b in zip(found, found[1:]):
        if a.line.id == b.line.id:
            raise SectionError(f"{a.line.id} opens both {a.key or a.opened_by} and "
                               f"{b.key or b.opened_by}")
    return found


def assign(records: dict[int, dict]) -> list[Section]:
    """The book's sections in reading order, each with its lines. Every line of every
    record falls in exactly one; a line before the first opening, or a section whose lines
    leave its volume, is an error."""
    opens = {o.line.id: o for o in openings(records)}
    sections: list[Section] = []
    for page in sorted(records):
        for line in page_lines(records[page]):
            if line.id in opens:
                sections.append(Section(opens[line.id], []))
            elif not sections:
                raise SectionError(f"{line.id} comes before the first section opens")
            sections[-1].lines.append(line)
    for s in sections:
        stray = [ln.id for ln in s.lines if volume_of(ln.page) != s.opening.volume]
        if stray:
            raise SectionError(f"section {s.opening.key or s.opening.line.region} "
                               f"(Vol {s.opening.volume}) runs onto {stray[0]} in "
                               f"{volume_of(int(stray[0][1:4]))}")
    return sections


def line_sections(sections: list[Section]) -> dict[str, tuple[str, str]]:
    """line id -> (volume, section id), for every assigned line."""
    return {ln.id: (s.opening.volume, s.opening.line.region)
            for s in sections for ln in s.lines}


def to_csv(sections: list[Section]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(s.row() for s in sections)
    return buf.getvalue()


# ---- the gate ---------------------------------------------------------------------------

def coverage_problems(records: dict[int, dict], sections: list[Section]) -> list[str]:
    """Every line in the records is in exactly one section."""
    seen: dict[str, int] = {}
    for s in sections:
        for ln in s.lines:
            seen[ln.id] = seen.get(ln.id, 0) + 1
    out = [f"{i} is in {n} sections" for i, n in seen.items() if n != 1]
    out += [f"{ln['id']} has no section" for rec in records.values()
            for ln in rec["lines"] if ln["id"] not in seen]
    return out


def read_index(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def vol_two_problems(sections: list[Section], index: list[dict[str, str]]) -> list[str]:
    """The taregir sections against second_volume_index.csv: the same letters in the same
    order, one section each, each opening on the index's page; Ք ends on p.639."""
    taregir = [s for s in sections if s.opening.opened_by == "taregir"]
    got = [(s.opening.key, s.lines[0].page) for s in taregir]
    want = [(r["taregir"], int(r["page"])) for r in index]
    out = []
    if [k for k, _ in got] != [k for k, _ in want]:
        out.append(f"letters differ: sections {''.join(k for k, _ in got)}, "
                   f"index {''.join(k for k, _ in want)}")
    out += [f"{k}: section opens on p.{p}, index gives p.{q}"
            for (k, p), (j, q) in zip(got, want) if k == j and p != q]
    if taregir and taregir[-1].lines[-1].page != VOL_II_LAST_PAGE:
        out.append(f"{taregir[-1].opening.key} ends on p.{taregir[-1].lines[-1].page}, "
                   f"not p.{VOL_II_LAST_PAGE}")
    return out


_CYCLE = re.compile(r"(\d)\s*\.?\s*$")


def cycle_notes(sections: list[Section], index: list[dict[str, str]],
                sources: list[dict[str, str]]) -> list[str]:
    """Orientation only: the cycle number in each section's opening line, read by raw OCR,
    beside the index's. Not part of the gate (the text isn't corrected yet)."""
    want = {r["taregir"]: r["cycle"] for r in index}
    out = []
    for s in sections:
        if s.opening.opened_by != "taregir":
            continue
        text = next((section_heads.reading(ln.id, sources) for ln in s.lines
                     if "ՀՌՈՎՄԱՅ" in section_heads.reading(ln.id, sources)), "")
        m = _CYCLE.search(text)
        got = m.group(1) if m else "?"
        if got != want.get(s.opening.key):
            out.append(f"{s.opening.key}: OCR reads cycle {got!r} ({text!r}), index "
                       f"{want.get(s.opening.key)}")
    return out


def vol_one_list(sections: list[Section], records: dict[int, dict],
                 rows: list[section_heads.Row], sources: list[dict[str, str]]) -> str:
    """Each Vol I section with its pages, first line and heading, and the STRUCTURE.md rows
    whose first page falls inside it."""
    out = []
    for s in sections:
        if s.opening.volume != "I":
            continue
        first, last = s.lines[0].page, s.lines[-1].page
        name = s.opening.key or "season"
        out.append(f"§ {name:<18} pp.{first}-{last}  {len(s.lines):>5} lines  "
                   f"{s.opening.line.region}")
        out.append(f"    first line {s.lines[0].id}: {section_heads.reading(s.lines[0].id, sources)}")
        heads = [i for p in range(first, last + 1)
                 for i in records[p].get("section_heads") or []]
        if heads:
            text = " / ".join(section_heads.reading(i, sources) for i in heads)
            out.append(f"    heading {', '.join(heads)}: {text}")
        for r in rows:
            if first <= min(r.pages) <= last:
                out.append(f"    | {r.pages_text:<12} {r.section}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--write", action="store_true", help="rewrite the committed map")
    ap.add_argument("--map", type=Path, default=MAP_PATH)
    ap.add_argument("--index", type=Path, default=INDEX_PATH,
                    help="armenian-lectionary's second_volume_index.csv")
    ap.add_argument("--structure", type=Path, default=section_heads.STRUCTURE)
    args = ap.parse_args(argv)

    records = load_pages()
    sections = assign(records)
    text = to_csv(sections)
    if args.write:
        args.map.parent.mkdir(parents=True, exist_ok=True)
        args.map.write_text(text, encoding="utf-8")
        print(f"wrote {args.map} ({len(sections)} sections)")

    problems = coverage_problems(records, sections)
    if not args.map.exists() or args.map.read_text(encoding="utf-8") != text:
        problems.append(f"{args.map} is missing or stale: rerun with --write")
    if not args.index.exists():
        problems.append(f"no index at {args.index}: pass --index")
        index = []
    else:
        index = read_index(args.index)
        problems += vol_two_problems(sections, index)

    total = sum(len(rec["lines"]) for rec in records.values())
    by_vol: dict[str, int] = {}
    for s in sections:
        by_vol[s.opening.volume] = by_vol.get(s.opening.volume, 0) + 1
    print(f"{total} lines on pp.{BOOK_PAGES.start}-{BOOK_PAGES.stop - 1} in "
          f"{len(sections)} sections ({', '.join(f'{v}: {n}' for v, n in by_vol.items())})")
    sources = section_heads.readings()
    for note in cycle_notes(sections, index, sources) if index else []:
        print(f"  note: {note}")
    print()
    print(vol_one_list(sections, records,
                       section_heads.vol_one_rows(args.structure.read_text(encoding="utf-8")),
                       sources))
    print()
    if problems:
        print("GATE FAILS:")
        print("\n".join(f"  {p}" for p in problems))
        return 1
    print(f"gate: every line in exactly one section; Vol II agrees with {args.index.name} "
          f"({len(index)} letters)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
