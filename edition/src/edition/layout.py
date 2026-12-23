"""A source's layout, read from its verified-line files (``data/verified_lines/``, the
``review-2026`` layout; docs/backlog/region_keyed_data.md, "The design").

The layout owns reading order and line ids; each line names its region, whose boundary
is the polygon the viewer boxes. A line is a ``title`` when the page's ``section_heads``
lists it (Vol I's season headings), else ``body``; the layout marks no other kinds. A
page's ``retired`` map gives each retired line id its successors (Phase 9's
``superseded_by``; an empty list is a line deleted outright).

The region store (``data/regions/page_<N>.json``) holds every region ever stored, and
gives the boundary of a region a release moved a line to (a labeler's bad-crop fix).

The edition reads these files and never writes them: the region ids stored there are
authoritative and are never recomputed here.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from grabar_shared import ids

PAGE_KEYS = ("page", "render", "lines", "retired")
LINE_KEYS = ("id", "order", "region", "bbox", "boundary")


class LayoutError(ValueError):
    """A layout file is malformed."""


@dataclass(frozen=True)
class Page:
    page: int
    printed: str | None
    render_w: int
    render_h: int


KINDS = ("body", "title")


@dataclass(frozen=True)
class Line:
    line_id: str
    page: int
    ord: int
    region: str
    bbox: tuple[float, float, float, float]
    boundary: tuple[tuple[float, float], ...]
    kind: str = "body"
    initial: bool = False  # opens with a drop capital (the layout's `initial`)


@dataclass(frozen=True)
class Layout:
    layout_id: str
    pages: dict[int, Page]
    lines: dict[str, Line]  # by line id, in book order (page, then reading order)
    sha256: str  # of the page files read, in page order
    retired: dict[str, tuple[str, ...]] = field(default_factory=dict)  # old id -> successors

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
    retired: dict[str, tuple[str, ...]] = {}
    digest = hashlib.sha256()
    for f in _page_files(layout_dir):
        raw = f.read_bytes()
        digest.update(f.name.encode() + b"\0" + raw)
        rec = json.loads(raw)
        missing = [k for k in PAGE_KEYS if k not in rec]
        if missing:
            raise LayoutError(f"{f.name} lacks {', '.join(missing)}")
        n = rec["page"]
        if f.name != f"page_{n}.json":
            raise LayoutError(f"{f.name} holds page {n}")
        pn = rec.get("page_number")
        render = rec["render"]
        pages[n] = Page(n, pn["value"] if pn else None, int(render["width"]), int(render["height"]))
        heads = set(rec.get("section_heads", []))
        for ln in sorted(rec["lines"], key=lambda ln: ln["order"]):
            missing = [k for k in LINE_KEYS if k not in ln]
            if missing:
                raise LayoutError(f"{f.name}: a line lacks {', '.join(missing)}")
            lid = ln["id"]
            if lid in lines:
                raise LayoutError(f"line {lid} is on two pages")
            if not ids.is_line(lid) or ids.parse_line(lid).page != n:
                raise LayoutError(f"line {lid} is filed under page {n}")
            lines[lid] = Line(
                line_id=lid,
                page=n,
                ord=int(ln["order"]),
                region=ln["region"],
                bbox=tuple(ln["bbox"]),
                boundary=tuple(tuple(pt) for pt in ln["boundary"]),
                kind="title" if lid in heads else "body",
                initial=bool(ln.get("initial")),
            )
        unknown = heads - {ln["id"] for ln in rec["lines"]}
        if unknown:
            raise LayoutError(f"{f.name}: section_heads names lines not on the page: {sorted(unknown)}")
        for old, r in rec["retired"].items():
            retired[old] = tuple(r.get("superseded_by", []))
    return Layout(layout_id, pages, lines, digest.hexdigest(), retired)


def lineage(lay: Layout) -> list[tuple[str, str, str]]:
    """``(old id, new id, relation)`` for each retired line with successors: ``split``
    when it has several, ``merge`` when its successor has several predecessors, else
    ``replace``. A line retired with no successor (deleted) gives no row."""
    preds: dict[str, int] = {}
    for succ in lay.retired.values():
        for new in succ:
            preds[new] = preds.get(new, 0) + 1
    rows = []
    for old, succ in lay.retired.items():
        for new in succ:
            rel = "split" if len(succ) > 1 else "merge" if preds[new] > 1 else "replace"
            rows.append((old, new, rel))
    return rows


def bbox_of(boundary: tuple[tuple[float, float], ...]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in boundary]
    ys = [p[1] for p in boundary]
    return (min(xs), min(ys), max(xs), max(ys))


class RegionStore:
    """The append-only region store, one ``page_<N>.json`` per page (``{page, render,
    regions: {region id: boundary}}``), read a page at a time when asked."""

    def __init__(self, regions_dir: Path) -> None:
        self.dir = regions_dir
        self._pages: dict[int, dict[str, list]] = {}

    def boundary(self, region_id: str) -> tuple[tuple[float, float], ...] | None:
        page = ids.parse_region(region_id).page
        if page not in self._pages:
            f = self.dir / f"page_{page}.json"
            self._pages[page] = (
                json.loads(f.read_text(encoding="utf-8"))["regions"] if f.exists() else {}
            )
        b = self._pages[page].get(region_id)
        return tuple(tuple(pt) for pt in b) if b else None
