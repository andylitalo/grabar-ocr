"""Regions and layouts (docs/backlog/region_keyed_data.md, "The design").

- A **region** is the exact area of a page image a line was read from:
  ``p<page>/`` + the first 16 hex characters of the sha256 of the line's boundary,
  rounded to whole render pixels (``p520/5ca6df5c851878ef``). A region never changes
  and is never renamed; the same line in another shape is another region.
- A **layout** is one complete segmentation of the book. ``review-2026`` is the reviewed
  one, ``data/verified_lines/``: it owns reading order and line ids, so ``p520.013`` is
  an attribute of a line in the layout, and data is keyed by region.

Stdlib only: the OCR engine venvs import it too.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LAYOUT_ID = "review-2026"
LAYOUT_DIR = REPO_ROOT / "data" / "verified_lines"


def geometry(boundary: list) -> str:
    """Fingerprint of a line's shape: the sha256 of its boundary rounded to whole pixels,
    first 16 hex characters. Depends on the vertex order, which the materializer fixes;
    if that order ever changes, version the region id (``p520/g2:…``).

    Computed here only, in Python, and only when a line is materialized: the ``region``
    stored in the layout is authoritative, and nothing else (the transcribe page's
    JavaScript, a GCS tool) may recompute it. Another language's rounding differs on
    ``.5`` (Python rounds half to even), and a float that drifts in its last bit after
    a shapely upgrade could change the id of a line that didn't move."""
    pts = [[round(x), round(y)] for x, y in boundary]
    return hashlib.sha256(json.dumps(pts).encode()).hexdigest()[:16]


def region_id(page: int, boundary: list) -> str:
    return f"p{page}/{geometry(boundary)}"


def _load(page: int, layout_dir: Path) -> dict | None:
    path = layout_dir / f"page_{page}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def lines(page: int, layout_dir: Path = LAYOUT_DIR) -> list[tuple[str, str]]:
    """``[(line id, region)]`` of one page of the layout, in reading order (empty if the
    page isn't in it). A line without a stored ``region`` gets it from its boundary."""
    rec = _load(page, layout_dir)
    if rec is None:
        return []
    return [(l["id"], l.get("region") or region_id(rec["page"], l["boundary"]))
            for l in rec["lines"]]


def pages(layout_dir: Path = LAYOUT_DIR) -> list[int]:
    return sorted(int(p.stem.split("_")[1]) for p in layout_dir.glob("page_*.json"))


def regions_by_id(layout_dir: Path = LAYOUT_DIR) -> dict[str, str]:
    """Every line id of the layout -> its region."""
    return {i: r for page in pages(layout_dir) for i, r in lines(page, layout_dir)}
