"""Build the pilot's own repo root for the Ճաշոց Գիրք: a copy of this checkout's code
with its own empty data/, so the Տօնացոյց tools run unchanged on another book.

Every tool finds its data from ``Path(__file__).resolve().parents[N]`` (one book, one
repo). Copying the code, not symlinking it, makes that root the pilot's: page 101 there
is the Ճաշոց's PDF page 101, and nothing reads or writes this checkout's data/.

    .venv/bin/python experiments/chashots_pilot/setup_root.py \
        --pdf "../resources/Ճաշոց Գիրք.pdf" --main ../grabar-ocr

Writes ``runs/chashots_pilot/root/`` (gitignored). Refuses an existing root: make a new
one with ``--root`` rather than mixing two copies of the code.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import fitz  # PyMuPDF

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
# Ten PDF pages across both paginations (part 2 restarts at printed p.1 on PDF p.428):
# body columns, drop caps, small-print rubrics, part 2's engraved opening page.
PAGES = (13, 101, 180, 260, 340, 428, 520, 610, 701, 790)
SKIP = shutil.ignore_patterns("__pycache__", ".venv*", "venv-*", "vendor", "data", "*.pyc")


def copy_code(root: Path, main: Path, code: Path = REPO) -> None:
    for d in ("dev", "grabar_shared", "data_prep", "labeling_ui"):  # tesseract's imports
        shutil.copytree(code / d, root / d, ignore=SKIP)
    shutil.copytree(code / "ml_vision" / "scripts", root / "ml_vision" / "scripts", ignore=SKIP)
    # The drop-cap sweep lists the lines the engines read from a scaled crop. Its kinds.txt
    # sorts the Տօնացոյց's lines by hand: here every listed line is a drop cap.
    sweep = root / "experiments" / "drop_caps"
    shutil.copytree(code / "experiments" / "drop_caps", sweep, ignore=SKIP)
    kinds = sweep / "kinds.txt"
    kinds.write_text("".join(ln for ln in kinds.read_text(encoding="utf-8").splitlines(True)
                             if ln.startswith("#")), encoding="utf-8")
    (root / "data" / "drop_caps").mkdir(parents=True)
    # Gitignored inputs, taken from the main checkout as they are.
    shutil.copytree(main / "ml_vision" / "tessdata", root / "ml_vision" / "tessdata")
    (root / ".env").symlink_to((main / ".env").resolve())
    (root / "reports").mkdir()  # the corrector logs its usage there


def add_prompts(root: Path) -> None:
    """Add the pilot's prompts to the copied corrector (its settings id records the text)."""
    path = root / "dev" / "ocr_eval" / "correct.py"
    src = path.read_text(encoding="utf-8")
    anchor = "NO_READINGS = {"
    if src.count(anchor) != 1:
        raise SystemExit(f"{path}: expected one {anchor!r}")
    extra = (HERE / "prompts.py").read_text(encoding="utf-8")
    path.write_text(src.replace(anchor, extra + "\n" + anchor, 1), encoding="utf-8")


def cut_pages(root: Path, pdf: Path, pages: tuple[int, ...]) -> None:
    out = root / "data" / "pages"
    out.mkdir(parents=True, exist_ok=True)
    src = fitz.open(pdf)
    for p in pages:
        one = fitz.open()
        one.insert_pdf(src, from_page=p - 1, to_page=p - 1)
        one.save(out / f"{p}.pdf")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pdf", type=Path, required=True)
    ap.add_argument("--main", type=Path, required=True, help="the main checkout (tessdata, .env)")
    ap.add_argument("--root", type=Path, default=REPO / "runs" / "chashots_pilot" / "root")
    ap.add_argument("--pages", default=",".join(map(str, PAGES)),
                    help="comma-separated PDF pages, or FIRST-LAST")
    ap.add_argument("--code", type=Path, default=REPO,
                    help="the checkout whose code is copied (default this one)")
    args = ap.parse_args()
    if args.root.exists():
        raise SystemExit(f"{args.root} exists: pass another --root")
    args.root.mkdir(parents=True)
    copy_code(args.root, args.main, args.code)
    add_prompts(args.root)
    if "-" in args.pages:
        first, last = map(int, args.pages.split("-"))
        pages = tuple(range(first, last + 1))
    else:
        pages = tuple(int(p) for p in args.pages.split(","))
    cut_pages(args.root, args.pdf, pages)
    print(f"root ready: {args.root}")


if __name__ == "__main__":
    main()
