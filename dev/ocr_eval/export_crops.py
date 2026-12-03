"""Write the crop of every sampled test line, named by its region:
runs/ocr_eval/crops/p520/<geometry>.png (``common.crop_path``).

Each pick is looked up through the layout by its line id (``layout.lines``), so the crop is
the line's current shape, the one the runners key their readings by. The crop is
``dev/line_review/crops.line_crop``: the same pixels the human transcribed. A crop already
exported is kept (a region never changes shape).

    uv run python -m dev.ocr_eval.export_crops
"""

from __future__ import annotations

from PIL import Image

from dev.line_review import crops, layout, storage
from dev.line_review import transcribe as tr

from . import common


def main() -> None:
    picks = tr.load_sample()["picks"]
    by_page: dict[int, list[str]] = {}
    for p in picks:
        by_page.setdefault(p["page"], []).append(p["id"])
    written = kept = 0
    missing: list[str] = []
    for page, ids in sorted(by_page.items()):
        rec = layout.page_record(page)
        lines = {ln["id"]: ln for ln in rec["lines"]} if rec else {}
        render = None
        for lid in ids:
            line = lines.get(lid)
            if line is None:
                missing.append(lid)
                continue
            path = common.crop_path(line["region"])
            if path.exists():
                kept += 1
                continue
            render = render or Image.open(storage.render_path(page)).convert("L")
            path.parent.mkdir(parents=True, exist_ok=True)
            crops.line_crop(render, line).save(path)
            written += 1
    print(f"{written} crops written to {common.CROPS_DIR}, {kept} already there"
          + (f"; {len(missing)} picks not in layout {layout.LAYOUT_ID}: {', '.join(missing[:5])}"
             if missing else ""))


if __name__ == "__main__":
    main()
