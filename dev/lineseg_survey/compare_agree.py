"""Compare the paddle-filled fill at two Surya agreement thresholds, page by page.

For every page with hyocr-paddle, kraken and Surya geometry, compute the kept fills
(non-text filter on) at ``--base`` and at ``--alt`` and list the fills that only one
threshold keeps. No reviews exist for most pages, so the difference is for checking by
eye: ``--crops DIR`` writes one PNG per differing fill (red box, Paddle lines in blue).

    .venv/bin/python dev/lineseg_survey/compare_agree.py --base 0.4 --alt 0.3 \
        --pages 453-643 --crops dev/lineseg_survey/overlays/agree_0.3

Blank pages (``data/pages/blank/``) are reported separately: any fill there is noise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import ensemble  # noqa: E402

BLANK_DIR = common.REPO_ROOT / "data" / "pages" / "blank"


def kept_fills(page: int, agree: float, covered: float) -> dict[str, dict]:
    kept, _ = ensemble.split_nontext(page, ensemble.proposals(page, agree, covered))
    return {a["id"]: a for a in kept}


def write_crop(page: int, fill: dict, out_dir: Path, tag: str) -> None:
    from PIL import Image, ImageDraw

    im = Image.open(common.render_path(page)).convert("RGB")
    draw = ImageDraw.Draw(im)
    for line in ensemble.lines("hyocr-paddle", page):
        draw.rectangle(line["bbox"], outline=(0, 90, 255), width=3)
    draw.rectangle(fill["bbox"], outline=(230, 0, 0), width=5)
    x1, y1, x2, y2 = (int(v) for v in fill["bbox"])
    crop = im.crop((max(0, x1 - 250), max(0, y1 - 120),
                    min(im.width, x2 + 250), min(im.height, y2 + 120)))
    out_dir.mkdir(parents=True, exist_ok=True)
    crop.save(out_dir / f"{tag}_p{page}_{fill['id']}_agree{fill['agree_iou']}.png")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=float, default=0.4, help="current threshold")
    ap.add_argument("--alt", type=float, default=0.3, help="threshold to compare")
    ap.add_argument("--covered", type=float, default=0.3)
    ap.add_argument("--pages", default="453-643")
    ap.add_argument("--crops", type=Path, help="write a PNG per differing fill here")
    args = ap.parse_args()

    blank = {int(p.stem.split("_")[1]) for p in BLANK_DIR.glob("page_*.json")}
    n_pages = tot_base = tot_alt = 0
    only_alt: list[tuple[int, dict]] = []
    only_base: list[tuple[int, dict]] = []
    for page in common.parse_pages(args.pages):
        if page in common.TABLE_PAGES:
            continue
        if not all((common.tool_data_dir(t, page) / "segmentation.json").exists()
                   for t in ("hyocr-paddle", "kraken", "surya")):
            continue
        n_pages += 1
        base = kept_fills(page, args.base, args.covered)
        alt = kept_fills(page, args.alt, args.covered)
        tot_base += len(base)
        tot_alt += len(alt)
        only_alt += [(page, alt[i]) for i in alt.keys() - base.keys()]
        only_base += [(page, base[i]) for i in base.keys() - alt.keys()]

    print(f"{n_pages} pages; kept fills: agree>={args.base} {tot_base}, "
          f"agree>={args.alt} {tot_alt}")
    for label, diff in ((f"only at {args.alt}", only_alt), (f"only at {args.base}", only_base)):
        print(f"\n{label}: {len(diff)}")
        for page, f in sorted(diff, key=lambda pf: (pf[0], pf[1]["id"])):
            print(f"  p.{page} {f['id']} agree={f['agree_iou']} "
                  f"bbox={[round(v) for v in f['bbox']]}"
                  + (" [blank page]" if page in blank else ""))
            if args.crops:
                write_crop(page, f, args.crops, "alt" if diff is only_alt else "base")


if __name__ == "__main__":
    main()
