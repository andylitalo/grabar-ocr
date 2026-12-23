"""Regions and layouts (docs/backlog/region_keyed_data.md, "The design").

- A **region** is the exact area of a page image a line was read from:
  ``p<page>/`` + the first 16 hex characters of the sha256 of the line's boundary, every
  coordinate as stored, in render pixels (``p520/5ca6df5c851878ef``). A region never
  changes and is never renamed; the same line in another shape is another region.
- The **region store** (``data/regions/page_<N>.json``) keeps the boundary of every
  region ever made, append-only, so data on a region that no layout uses any more (a
  transcription typed before a line was reshaped) can still be cropped or matched by
  overlap. Every region that data is keyed by is in it.
- A **layout** is one complete segmentation of the book. The book's (``books.toml``:
  the Տօնացոյց's ``review-2026``) is the reviewed one, ``data/verified_lines/``: it owns
  reading order and line ids, so ``p520.013`` is an attribute of a line in the layout,
  and data is keyed by region.

Stdlib only: the OCR engine venvs import it too.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import books

from . import jsonfmt

REPO_ROOT = books.root()  # the chosen book's data root (books/)
LAYOUT_ID = books.current().layout  # the chosen book's (the Տօնացոյց's: review-2026)
LAYOUT_DIR = REPO_ROOT / "data" / "verified_lines"
REGIONS_DIR = REPO_ROOT / "data" / "regions"


class RegionError(ValueError):
    """The region store would change a region it already holds."""


def geometry(boundary: list) -> str:
    """Fingerprint of a line's shape: the sha256 of its boundary, every coordinate as a
    float exactly as stored (nothing rounded away), first 16 hex characters. Depends on
    the vertex order, which the materializer fixes; if that order ever changes, version
    the region id (``p520/g2:…``).

    Computed here only, in Python, and only when a line is materialized: the ``region``
    stored in the layout and the region store is authoritative, and nothing else (the
    transcribe page's JavaScript, a GCS tool) may recompute it. Another language prints
    floats differently, and a coordinate that drifts in its last bit after a shapely
    upgrade would change the id of a line that didn't move.

    ``-0.0`` counts as ``0.0`` (``round(-0.003, 2)`` is ``-0.0``): the same shape must not
    get two ids."""
    return hashlib.sha256(json.dumps(_coords(boundary)).encode()).hexdigest()[:16]


def _coords(boundary: list) -> list[list[float]]:
    """The boundary as the region id hashes it: float pairs, ``-0.0`` as ``0.0``."""
    return [[float(x) + 0.0, float(y) + 0.0] for x, y in boundary]


def region_id(page: int, boundary: list) -> str:
    return f"p{page}/{geometry(boundary)}"


# --- the region store --------------------------------------------------------------


def _store_path(page: int, regions_dir: Path | None) -> Path:
    return (regions_dir or REGIONS_DIR) / f"page_{page}.json"


def _load_store(page: int, regions_dir: Path | None) -> dict | None:
    path = _store_path(page, regions_dir)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def regions(page: int, regions_dir: Path | None = None) -> dict[str, list]:
    """Every region of the page ever stored -> its boundary."""
    rec = _load_store(page, regions_dir)
    return rec["regions"] if rec else {}


def add_regions(page: int, render: dict, boundaries: list[list],
                regions_dir: Path | None = None) -> int:
    """Add the regions of ``boundaries`` (in ``render`` pixels) to the store; the number
    added. Append-only: a region already stored is left as it is, and a page's render
    size never changes (regions hashed in other pixels would be other regions)."""
    rec = _load_store(page, regions_dir) or {"page": page, "render": render, "regions": {}}
    if rec["render"] != render:
        raise RegionError(f"page {page}: render {render} differs from the stored {rec['render']}")
    added = 0
    for b in boundaries:
        r = region_id(page, b)
        if r in rec["regions"]:
            if _coords(rec["regions"][r]) != _coords(b):
                raise RegionError(f"{r}: another boundary with the same id")
            continue
        rec["regions"][r] = [[x, y] for x, y in b]
        added += 1
    if added:
        rec["regions"] = dict(sorted(rec["regions"].items()))
        path = _store_path(page, regions_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(jsonfmt.dumps(rec, expand=jsonfmt.REGIONS), encoding="utf-8")
        os.replace(tmp, path)
    return added


def add_layout_page(record: dict, regions_dir: Path | None = None) -> int:
    """Store the regions of one layout page record (``data/verified_lines/page_<N>.json``)."""
    return add_regions(record["page"], record["render"], [l["boundary"] for l in record["lines"]],
                       regions_dir)


# --- layouts -----------------------------------------------------------------------


def page_record(page: int, layout_dir: Path | None = None) -> dict | None:
    """One page of the layout as stored (None if the page isn't in it). ``layout_dir``
    defaults to ``LAYOUT_DIR`` as it is when called (tests point it elsewhere)."""
    path = (layout_dir or LAYOUT_DIR) / f"page_{page}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def lines(page: int, layout_dir: Path | None = None) -> list[tuple[str, str]]:
    """``[(line id, region)]`` of one page of the layout, in reading order (empty if the
    page isn't in it). The stored ``region`` is used, never recomputed."""
    rec = page_record(page, layout_dir)
    if rec is None:
        return []
    return [(l["id"], l["region"]) for l in rec["lines"]]


def pages(layout_dir: Path | None = None) -> list[int]:
    return sorted(int(p.stem.split("_")[1]) for p in (layout_dir or LAYOUT_DIR).glob("page_*.json"))


def regions_by_id(layout_dir: Path | None = None) -> dict[str, str]:
    """Every line id of the layout -> its region."""
    return {i: r for page in pages(layout_dir) for i, r in lines(page, layout_dir)}


# --- keys: regions and line ids ------------------------------------------------------

_REGION = re.compile(r"p\d+/[0-9a-f]{16}")


def is_region(key: str) -> bool:
    """``p520/5ca6df5c851878ef`` (not a line id ``p520.013`` or a baseline key
    ``p520~line_013``)."""
    return bool(_REGION.fullmatch(key))


def page_of(key: str) -> int:
    """The page of a region, a line id or a baseline key: ``p520/5ca6…``, ``p520.013``,
    ``p520~line_013`` -> 520."""
    return int(key[1:].split("/")[0].split("~")[0].split(".")[0])


def page_lines(page: int, layout_dir: Path | None = None, cache: dict | None = None) -> dict[str, str]:
    """``{line id: region}`` of one page of the layout. ``cache``: page -> that dict, shared
    across calls to read each layout page once."""
    if cache is None:
        return dict(lines(page, layout_dir))
    if page not in cache:
        cache[page] = dict(lines(page, layout_dir))
    return cache[page]


def region_of(key: str, layout_dir: Path | None = None, cache: dict | None = None) -> str | None:
    """The region data on ``key`` is stored under: a region as it is, a line id through
    the layout (``layout.lines``); None for a key the layout doesn't have (a baseline key,
    a retired id)."""
    if is_region(key):
        return key
    return page_lines(page_of(key), layout_dir, cache).get(key)


def id_of(region: str, layout_dir: Path | None = None, cache: dict | None = None) -> str | None:
    """The line id of ``region`` in the layout; None if no line of the layout has it."""
    for i, r in page_lines(page_of(region), layout_dir, cache).items():
        if r == region:
            return i
    return None
