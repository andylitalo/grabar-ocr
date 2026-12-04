"""The capital check (Phase 11, "Drop-cap capitals" and drop-cap step 4): each listed
drop-cap line's capital as each reader gives it, and its status.

Decided 2026-11-26 → 2026-12-04 (maintainer; Phase 11 drop-cap step 4; Phase 12,
"Flagged capitals go with the body text"):

- **The readers are the engines,** no LLM (argon confirms none): Tesseract's capital from
  its reading of the line's plain (``orig``) crop, which keeps the capital whole (the
  committed ceiling file ``data/ocr_predictions/ceiling/tess-calfa-n.json``: every line of
  the book, run_tesseract's settings, no ``--drop-caps``), and Paddle's from its reading
  of the ``scaled`` crop (the book-wide ``paddle-calfa-tiny`` stream, read with today's
  drop-cap list and cut; the one rule-D line, p547.045, a broken Հ found only in part,
  has no ``scaled`` crop, so Paddle's letter for it comes from its plain crop too). The
  line's **draft** (the frozen ``signals-trio`` text) is a
  reader too, so a draft whose capital differs from agreeing engines goes to a person.
- **The rule** is ``grabar_shared.capitals``: the capital is the line's first letter after
  any leading non-letters, a reader's letter counts when it is uppercase, and the status
  is ``typed`` (the layout review's ``initial``, when the draft gives it too) > ``agreed``
  (every reader the same) > ``flagged`` (a typed capital the draft doesn't give included). No script ranges, page cases or thresholds.

The labeler's seed (``labeler_app/seed/build.py``) gives each listed line its ``capital``
from this file: the typed letter, or else the engines' letters, each beside the draft's
letter, taken from the seed's own prefill.

    uv run python -m dev.ocr_eval.capitals build   # data/drop_caps/capitals/review-2026.jsonl
    uv run python -m dev.ocr_eval.capitals score   # reports/phase11_capitals.md

``build`` reads the published streams through ``outputs`` (the local copy under
``runs/ocr_outputs``, or ``OCR_OUTPUTS_CACHE``; nothing is published). Free and local: no
engine or API call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from grabar_shared import capitals as caps
from grabar_shared.stats import clopper_pearson_lower, clopper_pearson_upper

from dev.line_review import layout as layouts

from . import common, outputs

FORMAT, VERSION = "grabar-ocr capitals", 1
LAYOUT = layouts.LAYOUT_ID
TESS, PADDLE = "tess-calfa-n", "paddle-calfa-tiny"
SIGNALS = "signals-trio"
READERS = (TESS, PADDLE, caps.DRAFT)
OUT = common.REPO_ROOT / "data" / "drop_caps" / "capitals" / f"{LAYOUT}.jsonl"
TESS_ORIG = common.REPO_ROOT / "data" / "ocr_predictions" / "ceiling" / f"{TESS}.json"
REPORT = common.REPO_ROOT / "reports" / "phase11_capitals.md"
ALPHA = 0.05  # the report's one-sided 95% limits


def _rel(path: Path) -> str:
    path = path.resolve()
    root = common.REPO_ROOT.resolve()
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def drop_cap_list(path: Path = common.DROP_CAPS) -> list[dict]:
    """Every line of the drop-cap list, every rule's, in list order. (Not
    ``common.drop_cap_entries``: that leaves out the rule-D line, read from its plain crop,
    whose capital is checked all the same.)"""
    rows = path.read_text(encoding="utf-8").splitlines()[1:]  # after the header
    return [json.loads(r) for r in rows if r.strip()]


def tess_orig(path: Path = TESS_ORIG) -> tuple[dict[str, str], dict]:
    """``({region: text}, source)``: Tesseract's reading of each line's plain crop."""
    rec = json.loads(path.read_text(encoding="utf-8"))
    if rec["settings"].get("drop_caps"):
        raise ValueError(f"{path}: read with --drop-caps; the capital check needs the "
                         "plain (orig) crop")
    return rec["lines"], {"crop": "orig", "file": _rel(path), "sha256": _sha256(path),
                          "settings": rec["settings"]}


def _pages_sha256(recs: Iterable[outputs.Record]) -> str:
    """One hash over the page files read: ``<path> <sha256>`` per line, sorted."""
    lines = sorted(f"{r.path} {r.sha256}" for r in recs)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def paddle_scaled(out: outputs.Outputs, pages: Sequence[int]) -> tuple[dict[str, str], dict]:
    """``({region: text}, source)``: the book-wide Paddle stream's current pages, each
    refused unless read with today's drop-cap list and cut."""
    want, table = common.drop_caps_settings(), out.settings_table()
    texts: dict[str, str] = {}
    recs = []
    for page in pages:
        rec = out.current(LAYOUT, PADDLE, page)
        if rec is None:
            raise ValueError(f"{PADDLE} p{page}: not published")
        if table.get(rec.settings, {}).get("drop_caps") != want:
            raise ValueError(f"{PADDLE} p{page}: read with other drop-cap settings than "
                             f"{want}")
        texts.update({r: t for r, t in out.read(rec)[1].items() if t is not None})
        recs.append(rec)
    return texts, {"crop": "scaled", "stream": PADDLE, "drop_caps": want,
                   "settings": sorted({r.settings for r in recs}), "pages": len(recs),
                   "pages_sha256": _pages_sha256(recs)}


def frozen(out: outputs.Outputs, pages: Sequence[int]) -> tuple[dict[str, dict], dict]:
    """``({region: signals row}, source)``: the frozen ``signals-trio`` rows (the draft is
    the row's ``text``), from the pages the freeze pins."""
    path = out.manifest_path.parent / "freezes" / f"{LAYOUT}-cycle1.json"
    rec = json.loads(path.read_text(encoding="utf-8"))
    by_file = {(r.path, r.sha256): r for r in out.records() if r.engine == SIGNALS}
    rows: dict[str, dict] = {}
    for page in pages:
        f = rec["signals"]["files"].get(str(page))
        if f is None:
            raise ValueError(f"p{page} is not in the freeze {path}")
        rows.update(out.read_rows(by_file[(f["path"], f["sha256"])])[1])
    return rows, {"stream": SIGNALS, "freeze": _rel(path), "freeze_sha256": _sha256(path)}


def capital_row(entry: Mapping, readings: Mapping[str, str | None]) -> dict:
    """One line of the file: the list entry's ids and typed letter, each reader's letter
    (``readings``: reader → text), and the status."""
    letters = {r: caps.letter(readings.get(r)) for r in READERS}
    typed = entry.get("initial") or None
    return {
        "region": entry["region"],
        "id": entry["id"],
        "kind": entry["kind"],
        "typed": typed,
        "letters": letters,
        "status": caps.status({**letters, caps.TYPED: typed}),
    }


def build(out: outputs.Outputs | None = None, path: Path = OUT) -> Counter:
    """Write the capitals file; the count of each status."""
    out = out or outputs.Outputs.from_env()
    entries = drop_cap_list()
    pages = sorted({layouts.page_of(e["region"]) for e in entries})
    tess, tess_src = tess_orig()
    paddle, paddle_src = paddle_scaled(out, pages)
    signals, signals_src = frozen(out, pages)
    rows = [
        capital_row(e, {TESS: tess.get(e["region"]), PADDLE: paddle.get(e["region"]),
                        caps.DRAFT: (signals.get(e["region"]) or {}).get("text")})
        for e in entries
    ]
    header = {
        "format": FORMAT,
        "version": VERSION,
        "layout": LAYOUT,
        "about": "Each drop-cap line's capital as each reader gives it (dev/ocr_eval/"
        "capitals.py; grabar_shared.capitals): the line's first letter after any leading "
        "non-letters, counted when uppercase. status: typed (a person typed it) > agreed "
        "(every reader the same) > flagged.",
        "list": {"file": _rel(common.DROP_CAPS), "sha256": _sha256(common.DROP_CAPS)},
        "readers": {TESS: tess_src, PADDLE: paddle_src, caps.DRAFT: signals_src},
        "lines": len(rows),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *rows]),
                   encoding="utf-8")
    os.replace(tmp, path)
    return Counter(r["status"] for r in rows)


def read(path: Path = OUT) -> tuple[dict, list[dict]]:
    """``(header, rows)`` of a capitals file."""
    header, *rows = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if (header.get("format"), header.get("version")) != (FORMAT, VERSION):
        raise ValueError(f"{path}: not a {FORMAT} v{VERSION} file")
    return header, rows


def _pct(k: int, n: int) -> str:
    return f"{k}/{n} ({100 * k / n:.1f}%)" if n else "0/0"


def _upper(k: int, n: int) -> str:
    return f"{100 * clopper_pearson_upper(k, n, ALPHA):.1f}%" if n else "–"


def _lower(k: int, n: int) -> str:
    return f"{100 * clopper_pearson_lower(k, n, ALPHA):.1f}%" if n else "–"


def score(rows: Sequence[Mapping], groups: Mapping[str, str], entries: Mapping[str, Mapping],
          header: Mapping, drafts: Mapping[str, str | None] | None = None) -> str:
    """The report (markdown): statuses by kind and by group (aggregates only: a line's
    group stays private), and on the typed capitals each reader's accuracy, the agreed
    capitals' errors with a one-sided 95% upper bound, the draft's wrong capitals the
    check flags (with the draft's opening, from ``drafts``: region → draft text), the
    capitals every reader contradicts, and the misses by typed letter with the capital's
    box (the box check: measured, not acted on)."""
    drafts = drafts or {}
    out = ["# Phase 11 — the capital check (drop-cap step 4)", "",
           "Generated by `uv run python -m dev.ocr_eval.capitals score` from "
           f"`{_rel(OUT)}` (list sha256 `{header['list']['sha256'][:12]}`). The rule: "
           "`grabar_shared.capitals`. Readers: Tesseract on the plain crop, Paddle on the "
           "`scaled` crop (on its plain crop for the one rule-D line, p547.045), and the "
           "frozen draft (the trio). One-sided 95% limits (Clopper–Pearson).", ""]
    st = Counter(r["status"] for r in rows)
    out += ["## Statuses", "", "| | typed | agreed | flagged | lines |", "|---|--:|--:|--:|--:|"]

    def line(label: str, rs: Sequence[Mapping]) -> None:
        c = Counter(r["status"] for r in rs)
        out.append(f"| {label} | {c['typed']} | {c['agreed']} | {c['flagged']} | {len(rs)} |")

    line("all", rows)
    for kind in sorted({r["kind"] for r in rows}):
        line(f"kind `{kind}`", [r for r in rows if r["kind"] == kind])
    for g in ("consensus", "flagged"):
        line(f"frozen group `{g}`", [r for r in rows if groups.get(r["region"]) == g])
    moved = sum(1 for r in rows if r["status"] == "flagged"
                and groups.get(r["region"]) == "consensus")
    out += ["", f"{st['flagged']} capitals go to a person with their line. {moved} of them "
            "are on frozen-consensus lines, which the labeler's `load` makes flagged "
            "(Phase 12, \"Flagged capitals go with the body text\").", ""]

    typed = [r for r in rows if r["typed"]]
    n = len(typed)
    out += ["## On the typed capitals", "",
            f"{n} lines have a typed capital (the layout review's `initial`). Each reader's "
            "letter against it:", "", "| reader | right | no letter |", "|---|--:|--:|"]
    for reader in READERS:
        right = sum(r["letters"][reader] == r["typed"] for r in typed)
        none = sum(r["letters"][reader] is None for r in typed)
        out.append(f"| `{reader}` | {_pct(right, n)} | {none} |")
    agreed = [r for r in typed if caps.status(r["letters"]) == "agreed"]
    wrong = [r for r in agreed if r["letters"][TESS] != r["typed"]]
    draft_wrong = [r for r in typed if r["letters"][caps.DRAFT] != r["typed"]]
    caught = [r for r in draft_wrong if caps.status(r["letters"]) == "flagged"]
    flagged = [r for r in typed if caps.status(r["letters"]) == "flagged"]
    contradicted = [r for r in typed if all(
        r["letters"][x] is not None and r["letters"][x] != r["typed"] for x in READERS)]
    out += [
        "",
        "Without the typed letter, the check would have:",
        f"- **agreed** on {len(agreed)}, wrong on {len(wrong)} "
        f"(95% upper bound {_upper(len(wrong), len(agreed))})"
        + ("".join(f"; `{r['id']}`" for r in wrong)) + ";",
        f"- **flagged** {len(flagged)}. The draft's capital is wrong on {len(draft_wrong)} "
        f"typed lines, and the check flags {_pct(len(caught), len(draft_wrong))} of them "
        f"(recall; 95% lower bound {_lower(len(caught), len(draft_wrong))}); so "
        f"{len(caught)} of the {len(flagged)} flags are on a wrong draft capital: "
        + (", ".join(f"`{r['id']}` (typed {r['typed']}; the draft opens "
                     f"`{(drafts.get(r['region']) or '')[:12]}…`, so its capital is "
                     f"{r['letters'][caps.DRAFT] or 'none'} by the rule)"
                     for r in draft_wrong) or "none") + ".",
        "",
        "Typed capitals every reader contradicts (a check for typos): "
        + (", ".join(f"`{r['id']}` (typed {r['typed']}; "
                     + ", ".join(f"{x} {r['letters'][x]}" for x in READERS) + ")"
                     for r in contradicted) or "none") + ".",
        "",
        "## The box check (measured, not acted on)",
        "",
        "Misses by typed letter. Paddle reads the `scaled` crop, whose capital is the grown "
        "box (`cap_box`); Tesseract reads the plain crop, so the box doesn't reach it.",
        "",
        "| typed | lines | Tesseract wrong | Paddle wrong | draft wrong |",
        "|---|--:|--:|--:|--:|",
    ]
    for letter, rs in sorted(Counter(r["typed"] for r in typed).items(), key=lambda x: -x[1]):
        group = [r for r in typed if r["typed"] == letter]
        miss = {x: sum(r["letters"][x] != letter for r in group) for x in READERS}
        if any(miss.values()):
            out.append(f"| {letter} | {rs} | {miss[TESS]} | {miss[PADDLE]} | "
                       f"{miss[caps.DRAFT]} |")

    def ratio(r: Mapping) -> float | None:
        e = entries[r["region"]]
        if e.get("cap_from") != "op":
            return None
        det, op = e["cap_box"], e["cap_box_page"]
        return (det[2] - det[0]) / (op[2] - op[0])

    for name, cond in (("right", True), ("wrong", False)):
        rs = [x for x in (ratio(r) for r in typed if (r["letters"][PADDLE] == r["typed"]) == cond)
              if x is not None]
        if rs:
            out.append("")
            out.append(f"Lines with a review box where Paddle is {name}: {len(rs)}; the "
                       "grown box's width ÷ the review box's, median "
                       f"{statistics.median(rs):.2f} (range {min(rs):.2f}–{max(rs):.2f}).")
    out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=("build", "score"))
    a = ap.parse_args(argv)
    out = outputs.Outputs.from_env()
    if a.command == "build":
        counts = build(out)
        print(f"{_rel(OUT)}: {dict(counts)}")
        return
    header, rows = read()
    pages = sorted({layouts.page_of(r["region"]) for r in rows})
    signals, _ = frozen(out, pages)
    groups = {r: row.get("group") for r, row in signals.items()}
    drafts = {r: row.get("text") for r, row in signals.items()}
    entries = {e["region"]: e for e in drop_cap_list()}
    REPORT.write_text(score(rows, groups, entries, header, drafts), encoding="utf-8")
    print(f"wrote {_rel(REPORT)}")


if __name__ == "__main__":
    main()
