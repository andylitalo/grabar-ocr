"""Find the drop caps the detector misses, over the whole book on the final boxes (2026-12-02).

Phase 11, "Drop-cap work before the book-wide run", step 1. See SWEEP.md next to this file.

    uv run python experiments/drop_caps/sweep.py features     # every line's measurements
    uv run python experiments/drop_caps/sweep.py detect       # the rules -> the list of lines
    uv run python experiments/drop_caps/sweep.py sheets IDS NAME [--width W --cols C]

``features`` and ``sheets`` write to ``runs/drop_caps/sweep/`` (git-ignored); ``detect``
writes the list, ``data/drop_caps/<layout>.jsonl`` (``common.DROP_CAPS``, committed): each
line's region, rule, kind, its capital's box in its crop (``cap_box``) and on the page
(``cap_box_page``: the ``initial`` op's box where review drew one, else the detector's;
``cap_from`` says which). The detector is deterministic: a rerun on the same layout and
renders gives the same list. The OCR step cuts each listed line's ``scaled`` crop from it
(``dev/ocr_eval/drop_caps.py``, ``export_crops --drop-caps``).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import books  # noqa: E402
from dev.ocr_eval import common, drop_caps  # noqa: E402
import run  # noqa: E402  (blobs_of, find_cap, line_op, review_ops, too_short, LEFT)

REPO = common.REPO_ROOT  # the chosen book's data root (books/)
OUT = REPO / "runs" / "drop_caps" / "sweep"

LIST = common.DROP_CAPS
# Hand-sorted Տօնացոյց lines; every other line is a drop cap, as is every line of another book.
KINDS = Path(__file__).resolve().parent / "kinds.txt"


def rule(r: dict) -> str | None:
    """Which rule finds a drop cap on this line (``features`` record), or None. Thresholds
    were set on contact sheets of the whole book (SWEEP.md); "bands" are the line's own
    text band, "page bands" the page's median band, "page lines" its median line height.

    - A: ``run.py``'s detector: the tallest left blob >= 3 bands, box >= 1.5 page lines
      (or the line has an ``initial`` op, ``run.line_op``).
    - B: a capital grown from any of the 3 tallest left blobs >= 4 bands, the crop >= 1.6
      times the body text's rows and >= 1.4 page lines (heading capitals; Հ, whose bar
      alone is short).
    - C: crop >= 1.55 page lines, capital >= 2 bands, crop >= 1.45 times the body text,
      the capital >= 0.6 of the crop's height (smaller drop caps, Vol II day headings).
    - E: crop >= 1.55 page lines, the capital starting 60-150 px in (after the day
      heading's numeral), >= 3 page bands and >= 1.75 bands (day headings in small
      capitals, whose own band the small capitals inflate).
    - D: crop >= 1.9 page lines and the left quarter's ink >= 3 bands tall (a capital
      broken into pieces: p547.045's Հ; p459.077's Զ meets it too, but E finds it first).
    """
    if r["found"]:
        return "A"
    if not r.get("v2_box"):
        return None
    if r["v2_bands"] >= 4.0 and r["v2_ratio"] >= 1.6 and r["h_page"] >= 1.4:
        return "B"
    if r["h_page"] >= 1.55 and r["v2_bands"] >= 2.0 and r["v2_ratio"] >= 1.45 and r["v2_fill"] >= 0.6:
        return "C"
    if (r["h_page"] >= 1.55 and 60 <= r["v2_box"][0] <= 150 and r["v2_pbands"] >= 3.0
            and r["v2_bands"] >= 1.75):
        return "E"
    if r["h_page"] >= 1.9 and r["left_reach"] >= 3.0:
        return "D"
    return None


def measure(img) -> dict:
    """The measurements a missed drop cap would show: the text band, the tallest blob in
    the left quarter (in bands), and the vertical reach of all ink in the left quarter."""
    got = run.blobs_of(img)
    if got is None:
        return {"band": None}
    _, blobs, mt, mb = got
    band = mb - mt
    left = [b for b in blobs.values() if b[0] + b[2] / 2 < run.LEFT * img.width]
    tall = max((b[3] for b in left), default=0)
    reach = (max(b[1] + b[3] for b in left) - min(b[1] for b in left)) if left else 0
    below = (max(b[1] + b[3] for b in left) - mb) if left else 0
    return {"band": float(band), "top": float(mt), "base": float(mb),
            "left_tall": round(tall / band, 2), "left_reach": round(reach / band, 2),
            "left_below": round(below / band, 2), "crop_bands": round(img.height / band, 2)}


def candidates(img) -> dict:
    """The best capital grown from any of the left quarter's tallest blobs
    (``drop_caps.best_cap``): its height in bands and how much taller the crop is than the
    body text."""
    cap = drop_caps.best_cap(img)
    if cap is None:
        return {}
    x1, y1, x2, y2 = cap["cap_box"]
    r1, r2 = cap["body_rows"]
    return {"v2_seed": cap["seed"], "v2_bands": round((y2 - y1) / cap["band"], 2),
            "v2_ratio": round(img.height / (r2 - r1), 2), "v2_box": [x1, y1, x2, y2]}


def crop_origin(line: dict) -> tuple[int, int]:
    """The page (render) pixel at ``crops.line_crop(line)``'s top left corner."""
    from dev.line_review import crops

    return max(0, round(line["bbox"][0]) - crops.PAD), max(0, round(line["bbox"][1]) - crops.PAD)


def page_box(line: dict, box: list[int]) -> list[int]:
    """``box``, in ``line``'s crop (``crops.line_crop``) pixels, in page (render) pixels."""
    x0, y0 = crop_origin(line)
    return [box[0] + x0, box[1] + y0, box[2] + x0, box[3] + y0]


def cmd_features() -> None:
    from PIL import Image

    from dev.line_review import crops, layout, storage

    ops = run.review_ops()
    out = []
    for page in layout.pages():
        rec = layout.page_record(page)
        if not rec["lines"]:
            continue
        render = Image.open(storage.render_path(page)).convert("L")
        page_ops = ops.get(page, {})
        median_h = statistics.median(ln["bbox"][3] - ln["bbox"][1] for ln in rec["lines"])
        for line in rec["lines"]:
            op = run.line_op(page_ops, line)
            img = crops.line_crop(render, line)
            cap = run.find_cap(img)
            m = measure(img)
            out.append({"id": line["id"], "region": line["region"], "page": page,
                        "op": op is not None, "initial": line.get("initial"),
                        "h": img.height, "w": img.width, "h_page": round(img.height / median_h, 2),
                        # what run.py's crops step finds
                        "found": cap is not None and not run.too_short(line, op, median_h),
                        "cap_box": list(cap["cap_box"]) if cap else None, **m, **candidates(img)})
    # The page's text band (median of its lines' bands): a yardstick a heading in small
    # capitals doesn't inflate, as it does its own band.
    page_band: dict[int, float] = {}
    for r in out:
        if r.get("band"):
            page_band.setdefault(r["page"], []).append(r["band"])  # type: ignore[arg-type]
    page_band = {p: statistics.median(b) for p, b in page_band.items()}  # type: ignore[misc]
    for r in out:
        r["page_band"] = page_band.get(r["page"])
        if r.get("v2_box") and r["page_band"]:
            r["v2_pbands"] = round((r["v2_box"][3] - r["v2_box"][1]) / r["page_band"], 2)
            r["v2_fill"] = round((r["v2_box"][3] - r["v2_box"][1]) / r["h"], 2)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "features.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out))
    print(f"{len(out)} lines; found {sum(r['found'] for r in out)}")


def cmd_detect() -> None:
    """Apply ``rule`` to every line; write the list; print counts and the engines'
    disagreement (committed book-wide readings of today's crop) on the lines found."""
    from dev.line_review import layout
    from dev.ocr_eval.score import edits, normalize

    feats = [json.loads(x) for x in (OUT / "features.jsonl").read_text().splitlines()]
    found = [(r, rule(r)) for r in feats if rule(r)]
    hand = (dict(x.split() for x in KINDS.read_text().splitlines() if x.strip() and not x.startswith("#"))
            if books.current().id == books.DEFAULT else {})
    kind = {r["id"]: hand.get(r["id"], "drop_cap") for r, _ in found}
    stale = set(hand) - set(kind)
    if stale:
        sys.exit(f"{KINDS.name} names lines not in the list: {sorted(stale)}")
    head = {"about": "Drop-cap lines of the layout, found from the ink "
                     "(experiments/drop_caps/sweep.py detect; SWEEP.md). cap_box is in the "
                     "line's crop (crops.line_crop) pixels, as the detector grew it; rule D's "
                     "boxes are partial. cap_box_page is in page (render) pixels: the initial "
                     "op's box where review drew one (cap_from: op), else cap_box "
                     "(cap_from: detector). kind: drop_cap, day_heading or heading_capital "
                     "(kinds.txt).",
            "layout": layout.LAYOUT_ID, "lines": len(found)}
    ops, lines, cap = run.review_ops(), {}, {}
    for r, k in found:
        if r["page"] not in lines:
            lines[r["page"]] = {ln["region"]: ln for ln in layout.page_record(r["page"])["lines"]}
        line = lines[r["page"]][r["region"]]
        op = run.line_op(ops.get(r["page"], {}), line)
        box = r["cap_box"] if k == "A" else r["v2_box"]
        cap[r["id"]] = (box, [int(v) for v in op["box"]] if op else page_box(line, box),
                        "op" if op else "detector")
    rows = [{"id": r["id"], "region": r["region"], "rule": k,
             "kind": kind[r["id"]], "cap_box": cap[r["id"]][0],
             "cap_box_page": cap[r["id"]][1], "cap_from": cap[r["id"]][2],
             "initial": r["initial"]} for r, k in found]
    LIST.parent.mkdir(parents=True, exist_ok=True)
    LIST.write_text(json.dumps(head, ensure_ascii=False) + "\n"
                    + "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows))
    by = {k: sum(1 for _, x in found if x == k) for k in "ABCED"}
    print(f"{len(feats)} lines; {len(found)} drop-cap lines {by} -> {LIST.relative_to(REPO)}")
    typed = [r for r in feats if r["initial"]]
    print(f"typed initials: {len(typed)}, found {sum(1 for r in typed if rule(r))}; missed "
          f"{[(r['id'], r['initial']) for r in typed if not rule(r)]}")

    preds = REPO / "data/ocr_predictions/ceiling"
    if not all((preds / f"{e}.json").exists() for e in ("tess-calfa-n", "paddle-calfa-tiny")):
        print(f"no engine readings in {preds}: the comparison below is skipped")
        return
    # They're keyed by region: read them by line id, through the layout.
    cache: dict = {}
    T, P = (common.by_id(json.loads((preds / f"{e}.json").read_text())["lines"], cache)
            for e in ("tess-calfa-n", "paddle-calfa-tiny"))
    n = lambda x: normalize(x, spaces=False)  # noqa: E731

    def disagree(ids: list[str]) -> str:
        ids = [i for i in ids if i in T and i in P]
        ch = sum(edits(n(T[i]), n(P[i])) for i in ids) / max(1, sum(max(len(n(T[i])), 1) for i in ids))
        ln = sum(n(T[i]) != n(P[i]) for i in ids) / max(1, len(ids))
        return f"n={len(ids)}: {100 * ln:.1f}% of lines, {100 * ch:.1f}% of characters"

    ids = {r["id"] for r, _ in found}
    print("engines disagree, today's crop:")
    print(f"  {'rule A (run.py)':<22}", disagree([r["id"] for r, k in found if k == "A"]))
    for kd in ("drop_cap", "day_heading", "heading_capital"):
        print(f"  {'new ' + kd:<22}", disagree([r["id"] for r, k in found
                                               if k != "A" and kind[r["id"]] == kd]))
    print(f"  {'other lines':<22}", disagree([r["id"] for r in feats if r["id"] not in ids]))
    print("  in all:", {kd: sum(1 for k in kind.values() if k == kd)
                       for kd in ("drop_cap", "day_heading", "heading_capital")})


def cmd_sheets(ids_file: Path, name: str, width: int = 700, cols: int = 1) -> None:
    """A contact sheet of the listed lines' crops, labelled, for checking by eye."""
    from PIL import Image, ImageDraw

    from dev.line_review import crops, layout, storage

    ids = [x.split()[0] for x in ids_file.read_text().splitlines() if x.strip() and not x.startswith("#")]
    by_page: dict[int, list[str]] = {}
    for i in ids:
        by_page.setdefault(int(i[1:].split(".")[0]), []).append(i)
    tiles = []
    for page, pids in sorted(by_page.items()):
        rec = layout.page_record(page)
        render = Image.open(storage.render_path(page)).convert("L")
        lines = {ln["id"]: ln for ln in rec["lines"]}
        for i in pids:
            img = crops.line_crop(render, lines[i])
            img = img.crop((0, 0, min(img.width, width), img.height))
            tiles.append((i, img))
    OUT.mkdir(parents=True, exist_ok=True)
    per = 30 * cols
    for s in range(0, len(tiles), per):
        chunk = tiles[s:s + per]
        rows = [chunk[k:k + cols] for k in range(0, len(chunk), cols)]
        H = sum(max(t.height for _, t in row) + 22 for row in rows)
        sheet = Image.new("L", ((width + 20) * cols, H), 255)
        d, y = ImageDraw.Draw(sheet), 0
        for row in rows:
            for c, (i, t) in enumerate(row):
                x = c * (width + 20)
                d.text((x + 4, y + 4), i, fill=0)
                sheet.paste(t, (x + 10, y + 20))
            y += max(t.height for _, t in row) + 22
        sheet.save(OUT / f"{name}_{s // per:02d}.png")
    print(f"{len(tiles)} lines on {(len(tiles) + per - 1) // per} sheets: {OUT}/{name}_*.png")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    sub.add_parser("features")
    sub.add_parser("detect")
    s = sub.add_parser("sheets")
    s.add_argument("ids", type=Path)
    s.add_argument("name")
    s.add_argument("--width", type=int, default=700, help="px of each crop shown, from its left")
    s.add_argument("--cols", type=int, default=1)
    a = ap.parse_args()
    if a.step == "features":
        cmd_features()
    elif a.step == "detect":
        cmd_detect()
    else:
        cmd_sheets(a.ids, a.name, a.width, a.cols)


if __name__ == "__main__":
    main()
