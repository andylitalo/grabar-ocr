"""The reader's public page images (Phase 13, D4; step 4): each page's render as WebP,
at the widths ``bundle.image_files`` names (1100 px and the render's own), quality 75.

``python -m edition images OUT --renders DIR`` writes ``OUT/<source>/p<page>-<w>.webp``
for every page of the layout, and ``OUT/images.jsonl``: a header (the source, the
layout, the quality, the code commit), then a row per page with the render's sha256 and
each file's width, height, bytes and sha256. Uploading them to the public bucket is the
maintainer's (AGENTS.md, "Data storage": publish from the main checkout).

A render whose size isn't the layout's is refused: the boxes are in the render's pixels.
A page without a render is listed in the header's ``missing`` and written without.
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

from .bundle import image_files, staged
from .layout import Layout

QUALITY = 75
FORMAT = "grabar-edition images"
VERSION = 1


class ImageError(ValueError):
    """A render doesn't match its layout."""


def render_path(renders: Path, page: int) -> Path:
    return renders / f"page_{page}" / "render.png"


def encode(png: Path, width: int, height: int) -> bytes:
    """``png`` as WebP at ``width`` × ``height`` (Lanczos when smaller)."""
    from PIL import Image  # only this command needs Pillow

    with Image.open(png) as im:
        im = im.convert("RGB")
        if im.size != (width, height):
            im = im.resize((width, height), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=QUALITY, method=6)
    return buf.getvalue()


def write(lay: Layout, source_id: str, renders: Path, out: Path,
          code_commit: str | None, pages: list[int] | None = None) -> dict:
    """Write the images of ``pages`` (default: every page of the layout) into ``out``, a
    new or empty folder. Returns the header written."""
    from PIL import Image

    chosen = [p for p in lay.pages.values() if pages is None or p.page in pages]
    rows: list[dict] = []
    missing: list[int] = []
    with staged(out) as tmp:
        for p in chosen:
            png = render_path(renders, p.page)
            if not png.exists():
                missing.append(p.page)
                continue
            with Image.open(png) as im:
                if im.size != (p.render_w, p.render_h):
                    raise ImageError(f"page {p.page}: the render is {im.size[0]}×{im.size[1]}, "
                                     f"the layout's {p.render_w}×{p.render_h}")
            files = []
            for w, h, rel in image_files(source_id, p.page, p.render_w, p.render_h):
                data = encode(png, w, h)
                dest = tmp / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                files.append({"path": rel, "width": w, "height": h, "bytes": len(data),
                              "sha256": hashlib.sha256(data).hexdigest()})
            rows.append({"page": p.page,
                         "render_sha256": hashlib.sha256(png.read_bytes()).hexdigest(),
                         "files": files})
        header = {"format": FORMAT, "version": VERSION, "source": source_id,
                  "layout": lay.layout_id, "quality": QUALITY, "code_commit": code_commit,
                  "pages": len(rows), "missing": missing,
                  "bytes": sum(f["bytes"] for r in rows for f in r["files"])}
        (tmp / "images.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
                    for r in [header, *rows]), encoding="utf-8")
    return header
