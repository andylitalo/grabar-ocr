"""Write the crop of every sampled test line, named by its region:
runs/ocr_eval/crops/p520/<geometry>.png (``common.crop_path``).

Each pick is looked up through the layout by its line id (``layout.lines``), so the crop is
the line's current shape, the one the runners key their readings by. The crop is
``dev/line_review/crops.line_crop``: the same pixels the human transcribed. A crop already
exported is kept (a region never changes shape).

    uv run python -m dev.ocr_eval.export_crops

``--drop-caps`` writes instead the ``scaled`` crop (``drop_caps.scaled_crop``) of every
line of the drop-cap list (``common.drop_cap_entries``: all but ``common.PLAIN_RULES``),
every one in the book whatever the set, beside the plain crops: ``p520/<geometry>.scaled.png`` (``common.crop_path(region,
"scaled")``). A runner given ``--drop-caps`` reads those lines from it. The book-wide run
reads the ceiling set (every line of the book; ``ceiling export`` writes the plain crops):

    uv run python -m dev.ocr_eval.export_crops --set ceiling --drop-caps
"""

from __future__ import annotations

import argparse

from PIL import Image

from dev.line_review import crops, layout, storage
from dev.line_review import transcribe as tr

from . import common


def export_picks() -> None:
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


def export_drop_caps() -> None:
    """The ``scaled`` crop of every line of the drop-cap list, cut afresh every time (about
    7 s for the book), so a crop always comes from the current list and cut, which the
    runners' settings name (``common.drop_caps_settings``). Each is written to a temp file
    and renamed, so an interrupted export leaves no half-written crop. Stops on a line the
    layout no longer has, or whose capital no longer grows to the list's box
    (``StaleCapital``): the list is stale, so rerun the sweep rather than read a wrong
    crop."""
    import io
    import os

    from . import drop_caps

    by_page: dict[int, list[dict]] = {}
    for e in common.drop_cap_entries().values():
        by_page.setdefault(layout.page_of(e["region"]), []).append(e)
    written = same = 0
    for page, es in sorted(by_page.items()):
        rec = layout.page_record(page)
        lines = {ln["region"]: ln for ln in rec["lines"]} if rec else {}
        gone = [e["id"] for e in es if e["region"] not in lines]
        if gone:
            raise SystemExit(f"drop-cap lines not in layout {layout.LAYOUT_ID}: {gone}; "
                             "rerun the sweep (experiments/drop_caps/sweep.py)")
        render = Image.open(storage.render_path(page)).convert("L")
        for e in es:
            path = common.crop_path(e["region"], "scaled")
            buf = io.BytesIO()
            drop_caps.scaled_crop(crops.line_crop(render, lines[e["region"]]), e).save(buf, format="PNG")
            if path.exists() and path.read_bytes() == buf.getvalue():
                same += 1
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_bytes(buf.getvalue())
            os.replace(tmp, path)
            written += 1
    print(f"{written} scaled drop-cap crops written to {common.CROPS_DIR}, {same} unchanged")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    common.add_set_arg(ap)
    ap.add_argument("--drop-caps", action="store_true",
                    help="write the scaled crop of every drop-cap line of the book instead")
    a = ap.parse_args(argv)
    if a.set != "testset" and not a.drop_caps:
        ap.error("the plain crops of another set are exported by its own command "
                 "(`python -m dev.ocr_eval.ceiling export`)")
    common.use_set(a.set)
    if a.drop_caps:
        export_drop_caps()
    else:
        export_picks()


if __name__ == "__main__":
    main()
