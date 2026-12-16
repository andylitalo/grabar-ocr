"""A source's layout, read from its verified-line files (``data/verified_lines/``, the
``review-2026`` layout; docs/backlog/region_keyed_data.md, "The design").

The layout owns reading order and line ids; each line names its region, whose boundary
is the polygon the viewer boxes. The edition reads the files and never writes them: the
region ids stored there are authoritative and are never recomputed here.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path


class LayoutError(ValueError):
    """A layout file is malformed."""


@dataclass(frozen=True)
class Page:
    page: int
    printed: str | None
    render_w: int
    render_h: int


@dataclass(frozen=True)
class Line:
    line_id: str
    page: int
    ord: int
    region: str
    bbox: tuple[float, float, float, float]
    boundary: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Layout:
    layout_id: str
    pages: dict[int, Page]
    lines: dict[str, Line]  # by line id, in book order (page, then reading order)
    sha256: str  # of the page files read, in page order

    def book_order(self) -> list[str]:
        return list(self.lines)


def _page_files(layout_dir: Path) -> list[Path]:
    files = sorted(layout_dir.glob("page_*.json"), key=lambda p: int(p.stem.split("_")[1]))
    if not files:
        raise LayoutError(f"{layout_dir} has no page_<N>.json files")
    return files


def load(layout_dir: Path, layout_id: str) -> Layout:
    """Every page's lines, in book order."""
    pages: dict[int, Page] = {}
    lines: dict[str, Line] = {}
    digest = hashlib.sha256()
    for f in _page_files(layout_dir):
        raw = f.read_bytes()
        digest.update(f.name.encode() + b"\0" + raw)
        rec = json.loads(raw)
        n = rec["page"]
        pn = rec.get("page_number")
        render = rec["render"]
        pages[n] = Page(n, pn["value"] if pn else None, int(render["width"]), int(render["height"]))
        for ln in sorted(rec["lines"], key=lambda ln: ln["order"]):
            lid = ln["id"]
            if lid in lines:
                raise LayoutError(f"line {lid} is on two pages")
            if not lid.startswith(f"p{n}."):
                raise LayoutError(f"line {lid} is filed under page {n}")
            lines[lid] = Line(
                line_id=lid,
                page=n,
                ord=int(ln["order"]),
                region=ln["region"],
                bbox=tuple(ln["bbox"]),
                boundary=tuple(tuple(pt) for pt in ln["boundary"]),
            )
    return Layout(layout_id, pages, lines, digest.hexdigest())
