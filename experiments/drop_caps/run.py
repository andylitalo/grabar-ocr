"""Drop-cap lines: does the tall capital make the OCR engines misread the body text? (2026-11-26)

See README.md next to this file. Each step runs in the environment its engine needs; all
outputs go to ``runs/drop_caps/`` (git-ignored):

    uv run python experiments/drop_caps/run.py crops                          # detect, write crops
    .venv_ml/bin/python experiments/drop_caps/run.py tess                     # Tesseract hye-calfa-n
    dev/lineseg_survey/.venv-hyocr/bin/python experiments/drop_caps/run.py paddle
    uv run python experiments/drop_caps/run.py score

``crops`` finds drop caps from the ink of every verified line (no review op needed) and
writes four crops of each: ``orig`` (``crops.line_crop``, what the engines read today),
``blank`` (the capital whitened, the crop otherwise as ``orig``: as tall, as wide),
``body`` (the capital whitened and the crop cut to the body text) and ``scaled`` (the body
with the capital shrunk to the body's capital height and set in front). ``tess`` and
``paddle`` read all four with the Phase 11 settings. ``score`` prints the tables in the
README. Tesseract and Paddle are deterministic, so a rerun reproduces them.

``--list`` (every step) works instead on the lines of the drop-cap list the OCR step uses
(``data/drop_caps/<layout>.jsonl``, from ``sweep.py``; the 443 of its 444 lines read from
the ``scaled`` crop, ``common.drop_cap_entries``), each cut through
``dev/ocr_eval/drop_caps.capital`` exactly as ``export_crops --drop-caps`` cuts it, into
``runs/drop_caps/list/``. Its ``score`` compares ``orig`` and ``scaled`` by kind of line,
the heading capitals among them (Phase 11, "Drop-cap work before the book-wide run", step 2):

    uv run python experiments/drop_caps/run.py crops --list
    .venv_ml/bin/python experiments/drop_caps/run.py tess --list
    dev/lineseg_survey/.venv-hyocr/bin/python experiments/drop_caps/run.py paddle --list
    uv run python experiments/drop_caps/run.py score --list

``boxes`` compares each way of finding the capital with review's ``initial`` boxes.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))
import books  # noqa: E402

REPO = books.root()  # the chosen book's data root (books/)
OUT = REPO / "runs" / "drop_caps"
VARIANTS = ("orig", "blank", "body", "scaled")
NO_CAP = ("blank", "body")  # the crops whose readings lack the capital

# The detector and the cut live in dev/ocr_eval/drop_caps.py, which the OCR step uses; the
# names stay importable from here (sweep.py and the capital scripts use them).
from dev.ocr_eval.drop_caps import (  # noqa: E402,F401
    CAP_RATIO, GAP, INK, LEFT, MIN_AREA, PAD, blobs_of, find_cap, grow_cap, variants)


# --- crops (repo venv) -------------------------------------------------------------


def review_ops() -> dict[int, dict[str, dict]]:
    """page -> baseline line key -> that line's ``initial`` (or legacy ``grow``) op."""
    out: dict[int, dict[str, dict]] = {}
    for f in (REPO / "data/lineseg_survey/paddle-filled/reviews").glob("page_*.review.json"):
        page = int(f.name.split("_")[1].split(".")[0])
        rec = json.loads(f.read_text(encoding="utf-8"))
        for op in rec["ops"] if isinstance(rec, dict) else rec:
            if op.get("op") in ("initial", "grow"):
                out.setdefault(page, {})[op["line"]] = op
    return out


def line_op(page_ops: dict[str, dict], line: dict) -> dict | None:
    """``line``'s op from ``review_ops``: by its own key, or by a key it was derived from if
    the op's box overlaps it (a split hands its key to every part, and only the part the op
    was drawn on holds the capital: p460.069 is ``line_069``'s right-column part)."""
    if line["key"] in page_ops:
        return page_ops[line["key"]]
    x1, y1, x2, y2 = line["bbox"]
    for k in line.get("derived_from") or []:
        op = page_ops.get(k)
        b = op and op.get("box")
        if b and min(x2, b[2]) > max(x1, b[0]) and min(y2, b[3]) > max(y1, b[1]):
            return op
    return None


def too_short(line: dict, op: dict | None, median_h: float) -> bool:
    """Whether the crops step skips ``line``: no op, and a box under 1.5 page lines."""
    return op is None and line["bbox"][3] - line["bbox"][1] < 1.5 * median_h


def cmd_crops() -> None:
    from PIL import Image

    from dev.line_review import crops, storage

    ops = review_ops()
    for v in VARIANTS:
        (OUT / v).mkdir(parents=True, exist_ok=True)
    found, missed, scanned = [], [], 0
    for path in sorted((REPO / "data/verified_lines").glob("page_*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        if not rec["lines"]:
            continue
        render = Image.open(storage.render_path(rec["page"])).convert("L")
        page_ops = ops.get(rec["page"], {})
        median_h = statistics.median(ln["bbox"][3] - ln["bbox"][1] for ln in rec["lines"])
        for line in rec["lines"]:
            scanned += 1
            op = line_op(page_ops, line)
            if too_short(line, op, median_h):
                continue
            img = crops.line_crop(render, line)
            cap = find_cap(img)
            if cap is None:
                if op is not None:
                    missed.append(line["id"])
                continue
            blank, body, scaled = variants(img, cap)
            for v, im in zip(VARIANTS, (img, blank, body, scaled)):
                im.save(OUT / v / f"{line['id']}.png")
            x1, y1, x2, y2 = cap["cap_box"]
            found.append({"id": line["id"], "op": op is not None,
                          "initial": line.get("initial"), "cap_box": [x1, y1, x2, y2],
                          "cap_bands": round((y2 - y1) / cap["band"], 2),
                          "crop_h": img.height, "body_h": body.height})
    (OUT / "lines.json").write_text(json.dumps({"found": found, "op_not_found": missed},
                                               ensure_ascii=False, indent=1))
    print(f"{scanned} lines; {len(found)} drop caps found ({sum(f['op'] for f in found)} with an "
          f"initial op, {sum(not f['op'] for f in found)} without); initial ops not found: {missed}")


CAPS = ("list", "op", "widened")  # --cap: how the capital's pixels are found


def with_pieces(lab, cap: dict, labels) -> dict:
    """``cap`` with the blobs ``labels`` of the label image ``lab`` (``blobs_of``) moved from
    the body to the capital: masks, box and the body's rows recomputed. Unchanged if that
    would leave no body."""
    import numpy as np

    add = np.isin(lab, list(labels))
    cap_mask = cap["cap_mask"] | add
    body_mask = cap["body_mask"] & ~add
    if not body_mask.any():
        return cap
    rows = np.nonzero(body_mask.any(axis=1))[0]
    ys, xs = np.nonzero(cap_mask)
    return {**cap, "cap_mask": cap_mask, "body_mask": body_mask,
            "cap_box": (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1),
            "body_rows": (int(rows.min()), int(rows.max()) + 1)}


# The op cut (``op_cap``, tried 2026-12-04, measured and not adopted): where review drew an
# ``initial`` box, the capital also takes every blob that box holds at least half of; on a
# day heading only blobs from the grown capital's left edge on, since its box can hold the
# `6.` before the capital. It took the body's first letter on 11 of the 52 lines it changed.
def op_cap(img, cap: dict, box, day_heading: bool = False) -> dict:
    """``cap`` with the blobs review's ``initial`` box (``box``, crop pixels) holds at least
    half of (see the comment above)."""
    import numpy as np

    lab, blobs, _, _ = blobs_of(img)
    x1, y1, x2, y2 = (int(v) for v in box)
    inside = np.zeros(lab.shape, bool)
    inside[max(0, y1):max(0, y2), max(0, x1):max(0, x2)] = True
    caps = {int(i) for i in np.unique(lab[cap["cap_mask"]])} - {0}
    left = cap["cap_box"][0] if day_heading else -1
    added = {i for i in blobs if i not in caps and blobs[i][0] + blobs[i][2] / 2 >= left
             and (inside & (lab == i)).sum() >= 0.5 * (lab == i).sum()}
    return with_pieces(lab, cap, added) if added else cap


def crop_op_box(page_ops: dict[str, dict], line: dict) -> list[int] | None:
    """``line``'s ``initial`` op box (``line_op``) in its crop's (``crops.line_crop``)
    pixels, or None."""
    try:
        from sweep import crop_origin  # run.py run as a script: this directory is on the path
    except ImportError:
        from experiments.drop_caps.sweep import crop_origin

    op = line_op(page_ops, line)
    if not op or not op.get("box"):
        return None
    x0, y0 = crop_origin(line)
    b = [int(v) for v in op["box"]]
    return [b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0]


# Widening (``widen_cap``, tried 2026-12-04 and not adopted): a capital grown from its
# tallest stroke can leave out a piece the grow rule doesn't take, because it sits in the
# text band beside the stem (Ի's bowl, Ե's middle stroke). A blob is taken in if it starts
# within WIDEN_GAP of the capital's width past its right edge, overlaps its rows, and is
# either off the text band or at least WIDEN_AREA times the line's median blob in ink (a
# bold capital stroke, not a letter).
WIDEN_GAP = 0.75
WIDEN_AREA = 2.0


def widen_cap(img, cap: dict, gap: float = WIDEN_GAP, area: float = WIDEN_AREA) -> dict:
    """``cap`` widened by the pieces beside it the grow rule left out (see ``WIDEN_GAP``)."""
    import numpy as np

    from dev.ocr_eval import drop_caps

    lab, blobs, mt, mb = drop_caps.blobs_of(img)
    band = mb - mt
    ink = {i: int((lab == i).sum()) for i in blobs}
    med = statistics.median(ink.values())
    caps = {int(i) for i in np.unique(lab[cap["cap_mask"]])} - {0}
    cw = max((blobs[i][2] for i in caps if i in blobs), default=0)
    added: set[int] = set()
    changed = True
    while changed:
        changed = False
        ys, xs = np.nonzero(cap["cap_mask"] | np.isin(lab, list(added)))
        cx1, cx2, cy1, cy2 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        for i, (x, y, w, h) in blobs.items():
            if i in caps or i in added or x < cx1 or x > cx2 + gap * cw:
                continue
            off_band = not (mt - 0.3 * band <= y + h / 2 <= mb + 0.3 * band)
            if y < cy2 and y + h > cy1 and (off_band or ink[i] >= area * med):
                added.add(i)
                changed = True
    return with_pieces(lab, cap, added) if added else cap


def cmd_list_crops(how: str = "list") -> None:
    """The four crops of every line of the drop-cap list. ``how``: ``list``, the capital as
    the OCR step cuts it (``drop_caps.capital``, which refuses a stale entry); ``op``, with
    the pieces review's ``initial`` box holds (``op_cap``); ``widened``, with the pieces
    beside it the grow rule left out (``widen_cap``). The last two were tried 2026-12-04
    and not adopted."""
    from PIL import Image

    from dev.line_review import crops, layout, storage
    from dev.ocr_eval import common, drop_caps

    for v in VARIANTS:
        (OUT / v).mkdir(parents=True, exist_ok=True)
    entries = common.drop_cap_entries()
    ops = review_ops()
    rows = []
    for page in sorted({layout.page_of(r) for r in entries}):
        render = Image.open(storage.render_path(page)).convert("L")
        for line in layout.page_record(page)["lines"]:
            e = entries.get(line["region"])
            if e is None:
                continue
            img = crops.line_crop(render, line)
            cap = drop_caps.capital(img, e)
            box = crop_op_box(ops.get(page, {}), line) if how == "op" else None
            if box:
                cap = op_cap(img, cap, box, day_heading=e["kind"] == "day_heading")
            if how == "widened":
                cap = widen_cap(img, cap)
            blank, body, scaled = variants(img, cap)
            for v, im in zip(VARIANTS, (img, blank, body, scaled)):
                im.save(OUT / v / f"{line['id']}.png")
            rows.append({"id": line["id"], "kind": e["kind"], "rule": e["rule"],
                         "initial": e["initial"], "crop_h": img.height, "body_h": body.height,
                         "cap_box": list(cap["cap_box"]), "cap_from": e["cap_from"]})
    (OUT / "lines.json").write_text(json.dumps({"found": rows}, ensure_ascii=False, indent=1))
    print(f"{len(rows)} of {len(entries)} listed lines cut into {OUT}")


# --- engines (their own venvs) -----------------------------------------------------


def cmd_tess() -> None:
    from concurrent.futures import ThreadPoolExecutor

    from PIL import Image

    sys.path.insert(0, str(CODE / "ml_vision" / "scripts"))
    from predict_lines_tesseract import recognize  # Phase 11's settings via run_tesseract

    jobs = [(v, p) for v in VARIANTS for p in sorted((OUT / v).glob("*.png"))]
    out: dict[str, dict[str, str]] = {v: {} for v in VARIANTS}
    with ThreadPoolExecutor(8) as ex:
        for (v, p), text in zip(jobs, ex.map(
                lambda j: recognize(Image.open(j[1]), 13, "hye-calfa-n", whitelist=True), jobs)):
            out[v][p.stem] = text
    (OUT / "tess-calfa-n.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("tess-calfa-n:", {v: len(x) for v, x in out.items()})


def cmd_paddle() -> None:
    from armenian_ocr import models
    from armenian_ocr.recognition.paddle import _rec_model_name_from_dir
    from paddleocr import TextRecognition

    rec_dir = models.get_paddle_rec_dir()  # as dev/ocr_eval/run_paddle.py
    model = TextRecognition(model_dir=str(rec_dir), model_name=_rec_model_name_from_dir(str(rec_dir)))
    out: dict[str, dict[str, str]] = {v: {} for v in VARIANTS}
    for v in VARIANTS:
        for p in sorted((OUT / v).glob("*.png")):
            (res,) = model.predict(str(p))
            out[v][p.stem] = res["rec_text"].strip()
    (OUT / "paddle-calfa-tiny.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("paddle-calfa-tiny:", {v: len(x) for v, x in out.items()})


# --- score (repo venv) -------------------------------------------------------------


def cmd_score() -> None:
    from dev.ocr_eval import ceiling, common
    from dev.ocr_eval.score import edits, normalize

    common.use_set("ceiling")
    found = {f["id"]: f for f in json.loads((OUT / "lines.json").read_text())["found"]}
    t = json.loads((OUT / "tess-calfa-n.json").read_text())
    p = json.loads((OUT / "paddle-calfa-tiny.json").read_text())
    n = lambda s: normalize(s, spaces=False)  # noqa: E731  (the scorer's normalization)

    def disagree(keys, v, cut=0):
        """Share of lines read differently, and edits as a share of Tesseract's characters;
        ``cut`` drops that many leading characters from both readings first."""
        a = {k: n(t[v][k])[cut:] for k in keys}
        b = {k: n(p[v][k])[cut:] for k in keys}
        chars = sum(edits(a[k], b[k]) for k in keys)
        total = sum(max(len(a[k]), 1) for k in keys)
        lines = sum(a[k] != b[k] for k in keys)
        return f"{100 * lines / len(keys):5.1f}% | {100 * chars / total:5.1f}%"

    # The comparison lines are read from the committed ceiling predictions, not re-run.
    # They're keyed by region: read them by line id, through the layout.
    cache: dict = {}
    T, P = (common.by_id(common.load_predictions(e)["lines"], cache)
            for e in ("tess-calfa-n", "paddle-calfa-tiny"))
    others = [k for k in T if k not in found]
    o_chars = sum(edits(n(T[k]), n(P[k])) for k in others) / sum(max(len(n(T[k])), 1) for k in others)
    print(f"other lines (n={len(others)}): {100 * sum(n(T[k]) != n(P[k]) for k in others) / len(others):.1f}% "
          f"of lines, {100 * o_chars:.1f}% of characters")
    same = [k for k in found if n(T[k]) == n(t["orig"][k]) and n(P[k]) == n(p["orig"][k])]
    print(f"orig re-run = committed ceiling reading: Tesseract "
          f"{sum(n(T[k]) == n(t['orig'][k]) for k in found)}, Paddle "
          f"{sum(n(P[k]) == n(p['orig'][k]) for k in found)}, both {len(same)} of {len(found)}")

    groups = {"all": list(found), "with an initial op": [k for k in found if found[k]["op"]],
              "without": [k for k in found if not found[k]["op"]]}
    for g, keys in groups.items():
        print(f"\n{g} (n={len(keys)}) | lines | characters")
        for v in VARIANTS:
            print(f"  {v:6s} | {disagree(keys, v)}")
    # blank and body readings lack the capital; for a like-for-like row, drop the first
    # character of the orig and scaled readings too (the capital, when it was read as one).
    print("\nall, the capital left out of every reading | lines | characters")
    for v in VARIANTS:
        print(f"  {v:6s} | {disagree(list(found), v, cut=0 if v in NO_CAP else 1)}")

    # How much the capital enlarges the crop: orig crop height over body crop height.
    keys = sorted(found, key=lambda k: found[k]["crop_h"] / found[k]["body_h"])
    print("\nby crop height / body crop height (quarters) | orig chars | blank | body")
    for i in range(4):
        q = keys[i * len(keys) // 4:(i + 1) * len(keys) // 4]
        lo, hi = (found[q[j]]["crop_h"] / found[q[j]]["body_h"] for j in (0, -1))
        print(f"  {lo:.2f}-{hi:.2f} (n={len(q)}) | " + " | ".join(
            disagree(q, v).split("|")[1].strip() for v in ("orig", "blank", "body")))
    for g in ("with an initial op", "without"):
        print(f"  median ratio, {g}: "
              f"{statistics.median(found[k]['crop_h'] / found[k]['body_h'] for k in groups[g]):.2f}")
    print(f"  median capital height in text bands: with op "
          f"{statistics.median(found[k]['cap_bands'] for k in groups['with an initial op']):.2f}, "
          f"without {statistics.median(found[k]['cap_bands'] for k in groups['without']):.2f}")

    v4 = common.by_id(common.load_predictions("corr-gemini-3.1-pro-v4+rules")["lines"], cache)
    keys = [k for k in found if k in v4]
    print(f"\nCER against v4's corrected text ({len(keys)} lines; blank and body against v4 "
          f"without its first letter) | the capital left out of every reading and of v4")
    for v in VARIANTS:
        ref = (lambda k: n(v4[k])[1:]) if v in NO_CAP else (lambda k: n(v4[k]))
        row = [100 * sum(edits(ref(k), n(R[v][k])) for k in keys) / sum(len(ref(k)) for k in keys)
               for R in (t, p)]
        cut = 0 if v in NO_CAP else 1
        bare = [100 * sum(edits(n(v4[k])[1:], n(R[v][k])[cut:]) for k in keys)
                / sum(len(n(v4[k])[1:]) for k in keys) for R in (t, p)]
        print(f"  {v:6s} | Tesseract {row[0]:4.1f}% | Paddle {row[1]:4.1f}% "
              f"| Tesseract {bare[0]:4.1f}% | Paddle {bare[1]:4.1f}%")
    fallback = [k for k in keys if n(v4[k]) == n(P[k]) and n(P[k]) != n(T[k])
                and k in ("p483.003", "p508.011", "p510.054", "p520.023")]
    print(f"  fallback lines where v4's text is Paddle's orig reading: {fallback}")

    typed = [k for k in found if found[k]["initial"]]
    print(f"\nfirst letter = the typed initial ({len(typed)} lines)")
    for v in ("orig", "scaled"):
        print(f"  {v:6s} | Tesseract {sum(n(t[v][k])[:1] == n(found[k]['initial']) for k in typed)} "
              f"| Paddle {sum(n(p[v][k])[:1] == n(found[k]['initial']) for k in typed)}")

    print("\ntyped ceiling lines (edits from the typed line; blank and body lack the capital)")
    for k in found:
        if (ref := ceiling.reference(k)) is not None:
            print(f"  {k}: " + " | ".join(f"{v} T{edits(n(ref), n(t[v][k]))} P{edits(n(ref), n(p[v][k]))}"
                                          for v in VARIANTS))


PAST = 8  # px: a capital box this far past the op box's right edge has taken body text


def cmd_boxes() -> None:
    """How well each way of finding the capital matches review's ``initial`` boxes, on the
    listed lines that have one: the lines where review's box is still at least 1.4 times
    as wide or 1.3 times as tall as the capital found (cut in part), and the lines where
    the capital found reaches more than ``PAST`` px past review's box on the right (body
    text taken in). For today's capital (``drop_caps.capital``), the op cut (``op_cap``)
    and the widened mask at each setting tried. Lists today's lines past review's box."""
    from PIL import Image

    from dev.line_review import crops, layout, storage
    from dev.ocr_eval import common, drop_caps

    entries = common.drop_cap_entries()
    ops = review_ops()
    caps: dict[str, list] = {}
    for page in sorted({layout.page_of(r) for r in entries}):
        render = None
        for line in layout.page_record(page)["lines"]:
            e = entries.get(line["region"])
            box = e and crop_op_box(ops.get(page, {}), line)
            if not box:
                continue
            render = render or Image.open(storage.render_path(page)).convert("L")
            img = crops.line_crop(render, line)
            g = drop_caps.capital(img, e)
            caps[e["id"]] = [box, ("today", g["cap_box"]),
                             ("op cut", op_cap(img, g, box, e["kind"] == "day_heading")["cap_box"])] + [
                (f"widened {gap} {area}", widen_cap(img, g, gap, area)["cap_box"])
                for gap in (0.5, 0.75) for area in (2.0, 2.5, 3.0)]
    print(f"{len(caps)} listed lines with an op box | cut in part | past the op box")
    for k, (name, _) in enumerate(next(iter(caps.values()))[1:], 1):
        partial = past = 0
        for op, *found in caps.values():
            x1, y1, x2, y2 = found[k - 1][1]
            partial += (op[2] - op[0] >= 1.4 * (x2 - x1)) or (op[3] - op[1] >= 1.3 * (y2 - y1))
            past += x2 > op[2] + PAST
        print(f"  {name:<18} | {partial:3d} | {past:3d}")
    past = {i: c[1][1][2] - c[0][2] for i, c in caps.items() if c[1][1][2] > c[0][2] + PAST}
    print("today's capital past review's box (px):",
          ", ".join(f"{i} {d}" for i, d in sorted(past.items())))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval of the share ``k`` of ``n``."""
    if not n:
        return (0.0, 1.0)
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return (max(0.0, c - h), min(1.0, c + h))


def cmd_list_score() -> None:
    """``orig`` against ``scaled`` on the listed lines, by kind: the engines' disagreement
    (all of the line, and with the capital left out), each engine against v4 + rule where it
    corrected the line, the typed ceiling lines, and the first letter against the typed
    initial."""
    from dev.ocr_eval import ceiling, common
    from dev.ocr_eval.score import edits, normalize

    common.use_set("ceiling")
    rows = {f["id"]: f for f in json.loads((OUT / "lines.json").read_text())["found"]}
    t = json.loads((OUT / "tess-calfa-n.json").read_text())
    p = json.loads((OUT / "paddle-calfa-tiny.json").read_text())
    n = lambda s: normalize(s, spaces=False)  # noqa: E731  (the scorer's normalization)
    cache: dict = {}
    T, P = (common.by_id(common.load_predictions(e)["lines"], cache)
            for e in ("tess-calfa-n", "paddle-calfa-tiny"))
    v4 = common.by_id(common.load_predictions("corr-gemini-3.1-pro-v4+rules")["lines"], cache)
    same = [k for k in rows if k in T and n(T[k]) == n(t["orig"][k]) and n(P[k]) == n(p["orig"][k])]
    print(f"orig re-run = committed ceiling readings, both engines: {len(same)} of {len(rows)}")

    def disagree(keys, v, cut=0):
        a = {k: n(t[v][k])[cut:] for k in keys}
        b = {k: n(p[v][k])[cut:] for k in keys}
        lines = sum(a[k] != b[k] for k in keys)
        lo, hi = wilson(lines, len(keys))
        chars = sum(edits(a[k], b[k]) for k in keys) / max(1, sum(max(len(a[k]), 1) for k in keys))
        return (f"{lines}/{len(keys)} = {100 * lines / len(keys):5.1f}% "
                f"({100 * lo:.1f}-{100 * hi:.1f}) | {100 * chars:4.1f}%")

    groups = {kd: [k for k in rows if rows[k]["kind"] == kd]
              for kd in ("heading_capital", "day_heading", "drop_cap")}
    groups["all"] = list(rows)
    for g, keys in groups.items():
        print(f"\n{g} (n={len(keys)}): engines disagree | lines (95% CI) | characters")
        for v in ("orig", "scaled"):
            print(f"  {v:6s} | {disagree(keys, v)}")
        if g != "day_heading":  # a day heading's capital isn't its first character
            for v in ("orig", "scaled"):
                print(f"  {v:6s}, capital left out | {disagree(keys, v, cut=1)}")
        ck = [k for k in keys if k in v4]
        if ck:
            print(f"  against v4 + rule ({len(ck)} lines corrected) | Tesseract | Paddle")
            for v in ("orig", "scaled"):
                r = [100 * sum(edits(n(v4[k]), n(R[v][k])) for k in ck) / sum(len(n(v4[k])) for k in ck)
                     for R in (t, p)]
                print(f"    {v:6s} | {r[0]:4.1f}% | {r[1]:4.1f}%")
        typed = [k for k in keys if rows[k]["initial"]]
        if typed and g != "day_heading":
            print(f"  first letter = the typed initial ({len(typed)} lines) | Tesseract | Paddle")
            for v in ("orig", "scaled"):
                print(f"    {v:6s} | {sum(n(t[v][k])[:1] == n(rows[k]['initial']) for k in typed)} "
                      f"| {sum(n(p[v][k])[:1] == n(rows[k]['initial']) for k in typed)}")
        refs = {k: r for k in keys if (r := ceiling.reference(k)) is not None}
        if refs:
            print(f"  typed ceiling lines ({len(refs)}): edits from the typed line | Tesseract | Paddle")
            for v in ("orig", "scaled"):
                print(f"    {v:6s} | {sum(edits(n(refs[k]), n(t[v][k])) for k in refs)} "
                      f"| {sum(edits(n(refs[k]), n(p[v][k])) for k in refs)} "
                      f"(of {sum(len(n(r)) for r in refs.values())} characters)")
    print("\nheading capitals, line by line (Tesseract ‖ Paddle):")
    for k in groups["heading_capital"]:
        print(f"  {k} orig:   {t['orig'][k]} ‖ {p['orig'][k]}\n  {' ' * len(k)} scaled: "
              f"{t['scaled'][k]} ‖ {p['scaled'][k]}")


def main() -> None:
    global OUT
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["crops", "tess", "paddle", "score", "boxes"])
    ap.add_argument("--list", action="store_true",
                    help="the drop-cap list's lines (runs/drop_caps/list/), cut as the OCR step cuts them")
    ap.add_argument("--cap", choices=CAPS, default="list",
                    help="with --list: the capital as the OCR step cuts it (list), with the "
                         "pieces review's box holds (op), or widened (runs/drop_caps/list-<cap>/)")
    a = ap.parse_args()
    if a.step == "boxes":
        cmd_boxes()
        return
    if a.list:
        OUT = OUT / ("list" if a.cap == "list" else f"list-{a.cap}")
        {"crops": lambda: cmd_list_crops(a.cap), "tess": cmd_tess, "paddle": cmd_paddle,
         "score": cmd_list_score}[a.step]()
    else:
        {"crops": cmd_crops, "tess": cmd_tess, "paddle": cmd_paddle, "score": cmd_score}[a.step]()


if __name__ == "__main__":
    main()
