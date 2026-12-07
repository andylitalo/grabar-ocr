"""The Great Paschal table (p.641): its text from the closed form, and the engines checked on it.

Plan and findings: docs/phase_9_line_segmentation_review.md, the p.641 note. The book-wide
run leaves p.641 out (``ceiling.EXCLUDED_PAGES``): its 582 lines are table cells, and 560 of
them follow from the year (``grabar_shared.paschal``), so its text is written here instead
of read and corrected.

    uv run python -m dev.ocr_eval.paschal_table write           # (re)write the data file
    uv run python -m dev.ocr_eval.paschal_table pending [--drafts]
    uv run python -m dev.ocr_eval.paschal_table type p641.002 "…"

**The table** (p.640 explains it): 28 rows of 19 years, 1909-2440. Each row opens with its
first year, in Arabic digits, and the cell in column ``col`` (0-18) is that year + ``col``;
each cell holds the year's taregir, one letter or a leap pair. Above the columns, a header
row gives each column's veradir (epact), an Armenian numeral; above that, two title lines;
down the left edge, a rotated label. The lines are read row by row (the layout's ``order``
op), and ``build`` checks that the reading order gives that shape.

**The data file**, ``data/paschal_table/page_641.jsonl``: a header row, then one record per
line of the layout, in reading order: ``id``, ``region``, ``kind`` (``title``,
``side_label``, ``header``, ``year``, ``cell``), ``row`` and ``col`` (0-based; null where
the kind has none), ``year`` (a ``year`` or ``cell`` line's), ``text`` and ``source``:
``closed-form`` (every ``year`` and ``cell`` line), ``typed`` (a title, side label or
header line typed from the scan with ``type``) or ``pending`` (not typed yet, ``text``
null). ``write`` keeps the typed lines of the file as they are, so the file is always
``build`` of itself (``tests/test_ocr_eval_paschal_table.py``).

**The engines** read p.641 through their own runners, pointed at scratch folders under
``runs/paschal/`` (``run``; the runners' ``--set`` has no set for one page), and
``compare`` scores their readings against the file:

    uv run python -m dev.ocr_eval.paschal_table export
    PYTHONPATH=. .venv_ml/bin/python -m dev.ocr_eval.paschal_table run run_tesseract --model hye-calfa-n --drop-caps
    PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.paschal_table run run_paddle --drop-caps
    uv run python -m dev.ocr_eval.paschal_table compare [--sheet runs/paschal/disputed.png]

``run`` imports only the stdlib and the runner, so it works in the engine venvs.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path

from dev.line_review import jsonfmt, layout

from . import common

PAGE = 641
FIRST_YEAR, ROWS, COLS = 1909, 28, 19
DATA = common.REPO_ROOT / "data" / "paschal_table" / f"page_{PAGE}.jsonl"
SCRATCH = common.REPO_ROOT / "runs" / "paschal"
CROPS, PREDICTIONS = SCRATCH / "crops", SCRATCH / "predictions"
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
GENERATED = ("year", "cell")  # the kinds the closed form writes; the others are typed
FIELDS = ("id", "region", "kind", "row", "col", "year", "text", "source")
ABOUT = ("The Great Paschal table, p.641 (dev/ocr_eval/paschal_table.py). One record per "
         "line of the layout, in reading order. year and cell lines come from the closed "
         "form (grabar_shared.paschal); title, side_label and header lines are typed from "
         "the scan (source typed), or pending (text null) until they are.")


def _shown(path: Path) -> str:
    """``path`` from the repo root when it is inside it."""
    return str(path.relative_to(common.REPO_ROOT)) if path.is_relative_to(common.REPO_ROOT) else str(path)


class TableShape(ValueError):
    """The layout's lines of p.641 don't read as the table's shape."""


def year_of(row: int, col: int) -> int:
    return FIRST_YEAR + COLS * row + col


def _record(line: dict, kind: str, row: int | None = None, col: int | None = None,
            year: int | None = None, text: str | None = None) -> dict:
    return {"id": line["id"], "region": line["region"], "kind": kind, "row": row, "col": col,
            "year": year, "text": text, "source": "closed-form" if text is not None else "pending"}


def shape(lines: list[dict]) -> list[dict]:
    """The page's lines (in reading order) as table records, the closed form's text on the
    ``year`` and ``cell`` lines. Raises ``TableShape`` if the lines don't fit the table: a
    row out of left-to-right order, or spread over more than a row's height."""
    from grabar_shared.paschal import taregir

    if len(lines) != 3 + COLS + ROWS * (1 + COLS):
        raise TableShape(f"p.{PAGE} has {len(lines)} lines, not the table's "
                         f"{3 + COLS + ROWS * (1 + COLS)}")
    out = [_record(lines[0], "side_label"),
           _record(lines[1], "title"), _record(lines[2], "title")]
    header = lines[3:3 + COLS]
    rows = [lines[3 + COLS + r * (1 + COLS):3 + COLS + (r + 1) * (1 + COLS)] for r in range(ROWS)]
    for r, row in enumerate([header] + rows):
        xs = [line["bbox"][0] for line in row]
        mids = [(line["bbox"][1] + line["bbox"][3]) / 2 for line in row]
        if xs != sorted(xs) or max(mids) - min(mids) > 60:
            raise TableShape(f"p.{PAGE}: {'the header' if r == 0 else f'row {r - 1}'} "
                             f"({row[0]['id']}…) isn't one row read left to right")
    if not all(line["bbox"][2] < rows[0][1]["bbox"][0] for line in (r[0] for r in rows)):
        raise TableShape(f"p.{PAGE}: a row's first line isn't its year label")
    out += [_record(line, "header", col=c) for c, line in enumerate(header)]
    for r, row in enumerate(rows):
        out.append(_record(row[0], "year", row=r, year=year_of(r, 0), text=str(year_of(r, 0))))
        out += [_record(line, "cell", row=r, col=c, year=year_of(r, c), text=taregir(year_of(r, c)))
                for c, line in enumerate(row[1:])]
    return out


def load(path: Path | None = None) -> list[dict]:
    """The data file's records (``DATA`` by default; without its header row); [] if there
    is none yet."""
    path = DATA if path is None else path
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()[1:] if x.strip()]


def build(typed: list[dict] | None = None) -> str:
    """The data file: ``shape`` of the layout's p.641, with the typed lines of ``typed``
    (records as ``load`` gives them; default the file's own). Refuses a typed record that
    isn't a typed kind or whose line changed region."""
    lines = sorted(layout.page_record(PAGE)["lines"], key=lambda line: line["order"])
    rows = shape(lines)
    old = {r["id"]: r for r in (load() if typed is None else typed) if r["source"] == "typed"}
    for rec in rows:
        t = old.pop(rec["id"], None)
        if t is None:
            continue
        if rec["kind"] in GENERATED or t["region"] != rec["region"]:
            raise ValueError(f"{rec['id']}: typed, but it is a {rec['kind']} line of region "
                             f"{rec['region']} now (typed on {t['region']})")
        rec["text"], rec["source"] = t["text"], "typed"
    if old:
        raise ValueError(f"typed lines no longer on p.{PAGE}: {', '.join(sorted(old))}")
    header = {"about": ABOUT, "page": PAGE, "layout": layout.LAYOUT_ID, "lines": len(rows),
              "pending": sum(r["source"] == "pending" for r in rows)}
    return jsonfmt.jsonl([header] + [{k: r[k] for k in FIELDS} for r in rows])


def write(text: str | None = None) -> None:
    """Write ``text`` (default ``build()``) to ``DATA``, atomically."""
    from dev.line_review.storage import write_atomic

    text = build() if text is None else text
    write_atomic(DATA, text)
    header = json.loads(text.splitlines()[0])
    print(f"{_shown(DATA)}: {header['lines']} lines, "
          f"{header['pending']} pending")


def type_line(line_id: str, text: str, force: bool = False) -> None:
    """Record ``text`` as the typed reading of ``line_id`` (a title, side label or header
    line) and rewrite the file. A line typed already is refused unless ``force``."""
    rows = load() or [json.loads(x) for x in build().splitlines()[1:]]
    rec = next((r for r in rows if r["id"] == line_id), None)
    if rec is None:
        sys.exit(f"{line_id} is not a line of p.{PAGE}")
    if rec["kind"] in GENERATED:
        sys.exit(f"{line_id} is a {rec['kind']} line: the closed form writes it")
    if rec["source"] != "pending" and not force:
        sys.exit(f"{line_id} is typed already ({rec['text']!r}): give --force to replace it")
    text = unicodedata.normalize("NFC", text).strip()
    if not text:
        sys.exit("give the line's text")
    rec["text"], rec["source"] = text, "typed"
    write(build(rows))


def readings(preds: Path = PREDICTIONS) -> dict[str, dict[str, str]]:
    """``{engine: {region: text}}`` of the engines' predictions files in ``preds``."""
    out = {}
    for e in ENGINES:
        path = preds / f"{e}.json"
        out[e] = json.loads(path.read_text(encoding="utf-8")).get("lines", {}) if path.exists() else {}
    return out


def pending(drafts: bool, preds: Path = PREDICTIONS) -> None:
    rows = load()
    if not rows:
        sys.exit(f"no {_shown(DATA)}: run `write` first")
    engines = readings(preds) if drafts else {}
    for r in rows:
        if r["source"] != "pending":
            continue
        where = f"col {r['col']}" if r["col"] is not None else ""
        extra = "".join(f"  {e}: {engines[e].get(r['region'])!r}" for e in engines)
        print(f"{r['id']}  {r['kind']} {where}{extra}")


def norm(s: str | None) -> str:
    """A reading as the comparison sees it: letters and digits only (no spaces, no strokes
    the cell rules leave), in capitals (``և`` becomes ``ԵՒ``)."""
    s = unicodedata.normalize("NFC", s or "")
    return "".join(ch for ch in s if ch.isalnum()).upper()


def compare(preds: Path = PREDICTIONS, sheet: Path | None = None) -> dict:
    """Each engine's readings against the file's text, per kind: lines read right, the
    error rate and its one-sided 95% upper limit (Clopper-Pearson), the lines both engines
    read alike, those they agree on wrongly, those neither reads right, and the cells'
    confusions. Pending lines aren't scored."""
    from grabar_shared.stats import clopper_pearson_upper

    rows = load()
    if not rows:
        sys.exit(f"no {_shown(DATA)}: run `write` first")
    got = readings(preds)
    missing = [e for e in ENGINES if not got[e]]
    if missing:
        sys.exit(f"no readings of {', '.join(missing)} in {preds}: run them first (`run`)")
    a, b = ENGINES
    summary: dict = {}
    disputed = []
    for kind in ("cell", "year", "header", "title", "side_label"):
        group = [r for r in rows if r["kind"] == kind and r["source"] != "pending"]
        if not group:
            summary[kind] = {"n": 0, "pending": sum(r["kind"] == kind for r in rows)}
            continue
        n = len(group)
        s: dict = {"n": n}
        for e in ENGINES:
            right = sum(norm(got[e].get(r["region"])) == norm(r["text"]) for r in group)
            s[e] = {"right": right, "error_rate": round(1 - right / n, 4),
                    "error_upper95": round(clopper_pearson_upper(n - right, n, 0.05), 4)}
        alike = [r for r in group if norm(got[a].get(r["region"])) == norm(got[b].get(r["region"]))]
        s["engines_agree"] = len(alike)
        s["agree_but_wrong"] = [[r["id"], r["text"], got[a].get(r["region"])] for r in alike
                                if norm(got[a].get(r["region"])) != norm(r["text"])]
        neither = [r for r in group
                   if all(norm(got[e].get(r["region"])) != norm(r["text"]) for e in ENGINES)]
        s["neither_right"] = [[r["id"], r["text"]] + [got[e].get(r["region"]) for e in ENGINES]
                              for r in neither]
        disputed += neither
        summary[kind] = s
    cells = [r for r in rows if r["kind"] == "cell"]
    summary["cell_confusions"] = {
        e: Counter(f"{r['text']}->{norm(got[e].get(r['region'])) or '(none)'}" for r in cells
                   if norm(got[e].get(r["region"])) != norm(r["text"])).most_common()
        for e in ENGINES}
    if sheet is not None:
        contact_sheet(disputed, sheet)
    return summary


def contact_sheet(rows: list[dict], path: Path, size: int = 150, per_row: int = 8) -> None:
    """The scan of each of ``rows``, numbered in order, for checking them by eye."""
    from PIL import Image, ImageDraw

    from dev.line_review import storage

    boxes = {line["id"]: line["bbox"] for line in layout.page_record(PAGE)["lines"]}
    page = Image.open(storage.render_path(PAGE)).convert("L")
    out = Image.new("L", (per_row * size, max(1, -(-len(rows) // per_row)) * (size + 20)), 255)
    draw = ImageDraw.Draw(out)
    for i, r in enumerate(rows):
        x0, y0, x1, y1 = (int(v) for v in boxes[r["id"]])
        tile = page.crop((x0 - 8, y0 - 8, x1 + 8, y1 + 8))
        tile.thumbnail((size - 10, size - 10))
        x, y = (i % per_row) * size, (i // per_row) * (size + 20)
        out.paste(tile, (x + 5, y + 20))
        draw.text((x + 5, y + 3), f"{i} {r['id']}", fill=0)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)
    print(f"{path}: {len(rows)} lines", file=sys.stderr)


def export(crops: Path = CROPS) -> None:
    """A crop of every line of p.641 (``crops.line_crop``, as ``ceiling export`` cuts them)."""
    from PIL import Image

    from dev.line_review import crops as line_crops
    from dev.line_review import storage

    common.CROPS_DIR = crops
    render = Image.open(storage.render_path(PAGE)).convert("L")
    lines = layout.page_record(PAGE)["lines"]
    for line in lines:
        path = common.crop_path(line["region"])
        path.parent.mkdir(parents=True, exist_ok=True)
        line_crops.line_crop(render, line).save(path)
    print(f"{len(lines)} crops in {crops}")


def run(module: str, args: list[str], crops: Path = CROPS, preds: Path = PREDICTIONS) -> None:
    """Run the engine runner ``dev.ocr_eval.<module>`` with ``args``, its crops read from
    ``crops`` and its predictions written to ``preds`` whatever its ``--set``."""
    mod = importlib.import_module(f"{__package__}.{module}")

    def use_set(_name: str) -> None:
        common.CROPS_DIR, common.PREDICTIONS_DIR = crops, preds

    mod.use_set = use_set
    sys.argv = [module, *args]
    mod.main()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("write", help="(re)write the data file, keeping its typed lines")
    p = sub.add_parser("pending", help="the lines still to type")
    p.add_argument("--drafts", action="store_true", help="with the engines' readings beside them")
    p = sub.add_parser("type", help="record a title, side label or header line's text")
    p.add_argument("id")
    p.add_argument("text")
    p.add_argument("--force", action="store_true", help="replace a line typed already")
    sub.add_parser("export", help=f"cut the crops into {CROPS.relative_to(common.REPO_ROOT)}")
    p = sub.add_parser("run", help="run an engine runner on the crops (engine venv)")
    p.add_argument("module", choices=("run_tesseract", "run_paddle"))
    p = sub.add_parser("compare", help="score the engines' readings against the file")
    p.add_argument("--preds", type=Path, default=PREDICTIONS)
    p.add_argument("--sheet", type=Path, help="write the lines neither engine reads right here")
    a, rest = ap.parse_known_args(argv)
    if rest and a.cmd != "run":
        ap.error(f"unrecognized arguments: {' '.join(rest)}")
    if a.cmd == "write":
        write()
    elif a.cmd == "pending":
        pending(a.drafts)
    elif a.cmd == "type":
        type_line(a.id, a.text, a.force)
    elif a.cmd == "export":
        export()
    elif a.cmd == "run":
        run(a.module, rest)
    else:
        print(json.dumps(compare(a.preds, a.sheet), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
