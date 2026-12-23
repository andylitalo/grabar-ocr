"""A book's groups by one Gemini reading and the raw engines (docs/backlog/second_book.md,
section 3, "group"): the Ճաշոց's, where one Gemini reading takes the trio's place.

**The rule** (the pilot's routing, ``experiments/chashots_pilot/README.md``, "The
book-wide run"): a line is ``consensus`` when Gemini's reading equals a raw engine's
(``typed.same`` on texts with the ``՚ի`` rule applied, ``grabar_shared.text.apostrophe_i``)
and the corrector didn't ask for review (``needs_review``); every other line is
``flagged``. So is a line no engine read (``unread``: its box changed after the run), and
a line where the corrector's answer fell back to the OCR (``fallback``: its "reading" is
an engine's, so it would agree by construction), as a fallback line of the Տօնացոյց's
trio goes to the human pass (``bookwide``, B5, 2026-12-03). The first pass skips the
consensus lines but for their audit share. Gemini's reading is read with the ``՚ի`` rule
applied (``RULED``, written by ``dev.ocr_eval.rules``), as the Տօնացոյց's correctors'
``+rules`` readings are: it is the labeler's prefill.

**The file** pins the groups before any *u* is drawn, as the Տօնացոյց's freeze pins its
trio's (``bookwide.freeze``): ``data/freezes/<layout>-cycle1.jsonl`` under the book's
data root, which its audit plan names (``freeze``: path and sha256) and its seed bundle's
header names (``groups``: ``{"from": "gemini-engine", "file", "sha256", "seed_sha256"}``,
``labeler_app/seed/build.py``). A header, then one record per page with lines::

    {"format": FORMAT, "version": 1, "layout", "cycle", "rule": "gemini-engine",
     "corrector", "engines", "inputs": {name: sha256}, "pages", "lines",
     "groups": {"consensus": n, "flagged": n}, "unread": n, "fallback": n}
    {"page": 101, "consensus": [region, …], "flagged": [region, …], "unread": [region, …],
     "fallback": [region, …]}

``unread`` and ``fallback`` list the flagged lines no engine read and those whose answer
fell back to the OCR. Regions are the book's own
(unprefixed), as its layout writes them. ``check`` derives the groups again from the
layout and the local predictions and compares.

    GRABAR_BOOK=chashots uv run python -m dev.ocr_eval.rules --set book \
        corr-gemini-4-carbon-jv4-lowres                         # RULED, once
    GRABAR_BOOK=chashots uv run python -m dev.ocr_eval.gemini_engine write
    GRABAR_BOOK=chashots uv run python -m dev.ocr_eval.gemini_engine check

Free and local: it reads the predictions under ``runs/bookwide/predictions/``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from grabar_shared.text import apostrophe_i

from dev.line_review import layout

from . import common
from .typed import same

FORMAT, VERSION = "grabar-ocr gemini-engine groups", 1
RULE = "gemini-engine"
CYCLE = "cycle1"
# the Ճաշոց's book-wide run (the pilot README, "The book-wide run")
CORRECTOR = "corr-gemini-4-carbon-jv4-lowres"
RULED = CORRECTOR + "+rules"  # its reading with the ՚ի rule: the prefill
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
CONSENSUS, FLAGGED = "consensus", "flagged"
PATH = common.REPO_ROOT / "data" / "freezes" / f"{layout.LAYOUT_ID}-{CYCLE}.jsonl"


def agrees(gemini: str, engines: Iterable[str]) -> bool:
    """Gemini's reading matches an engine's: a line the first pass skips."""
    return any(same(apostrophe_i(gemini), apostrophe_i(r)) for r in engines)


def group_of(
    region: str, preds: Mapping[str, Mapping[str, str]], held: set[str],
    corrector: str = RULED, engines: Sequence[str] = ENGINES,
) -> tuple[str, str | None]:
    """A line's group, and why a line is flagged when no comparison was made: ``unread``
    (no engine read it), else None. ``held``: the lines the corrector asked review for or
    fell back on, which are flagged."""
    if not any(region in preds[n] for n in (corrector, *engines)):
        return FLAGGED, "unread"
    g = preds[corrector].get(region) or ""
    if region not in held and agrees(g, [preds[e].get(region) or "" for e in engines]):
        return CONSENSUS, None
    return FLAGGED, None


def page_groups(
    page: int, preds: Mapping[str, Mapping[str, str]], needs_review: set[str],
    fallback: set[str], corrector: str = RULED, engines: Sequence[str] = ENGINES,
    layout_dir: Path | None = None,
) -> dict[str, list[str]]:
    """One page's record: its lines' regions by group, in reading order."""
    out: dict[str, list[str]] = {CONSENSUS: [], FLAGGED: [], "unread": [], "fallback": []}
    rec = layout.page_record(page, layout_dir)
    for ln in sorted(rec["lines"], key=lambda ln: ln["order"]):
        r = ln["region"]
        g, why = group_of(r, preds, needs_review | fallback, corrector, engines)
        out[g].append(r)
        if why == "unread":
            out["unread"].append(r)
        elif r in fallback:
            out["fallback"].append(r)
    return out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def derive(
    pages: Sequence[int], predictions: Path | None = None,
    corrector: str = RULED, engines: Sequence[str] = ENGINES,
    layout_dir: Path | None = None,
) -> tuple[dict, list[dict]]:
    """The file's header and page records, from the layout and the predictions files in
    ``predictions`` (default the book-wide run's)."""
    predictions = predictions or common.BOOK_PREDICTIONS_DIR
    files = {n: predictions / f"{n}.json" for n in (corrector, *engines)}
    absent = [str(p) for p in files.values() if not p.is_file()]
    if absent:
        raise SystemExit(f"no predictions at {', '.join(absent)}")
    raw = {n: json.loads(p.read_text(encoding="utf-8")) for n, p in files.items()}
    preds = {n: f["lines"] for n, f in raw.items()}
    needs_review = set(raw[corrector].get("needs_review", []))
    fallback = set(raw[corrector].get("fallback", {}))
    records = []
    for page in pages:
        rec = page_groups(page, preds, needs_review, fallback, corrector, engines, layout_dir)
        if rec[CONSENSUS] or rec[FLAGGED]:
            records.append({"page": page, **rec})
    header = {
        "format": FORMAT,
        "version": VERSION,
        "layout": layout.LAYOUT_ID,
        "cycle": CYCLE,
        "rule": RULE,
        "corrector": corrector,
        "engines": list(engines),
        "inputs": {n: _sha256(p) for n, p in files.items()},
        "pages": len(records),
        "lines": sum(len(r[CONSENSUS]) + len(r[FLAGGED]) for r in records),
        "groups": {g: sum(len(r[g]) for r in records) for g in (CONSENSUS, FLAGGED)},
        "unread": sum(len(r["unread"]) for r in records),
        "fallback": sum(len(r["fallback"]) for r in records),
    }
    return header, records


def dumps(header: dict, records: Sequence[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *records])


def read(path: Path = PATH) -> tuple[dict, dict[int, dict[str, str]]]:
    """The file's header, and each page's groups by region. SystemExit for a file of
    another format or layout."""
    header, *records = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if header.get("format") != FORMAT or header.get("version") != VERSION:
        raise SystemExit(f"{path}: not a {FORMAT} v{VERSION}")
    if header.get("layout") != layout.LAYOUT_ID:
        raise SystemExit(f"{path}: groups of layout {header.get('layout')}, not {layout.LAYOUT_ID}")
    return header, {
        r["page"]: {reg: g for g in (CONSENSUS, FLAGGED) for reg in r[g]} for r in records
    }


def check(
    path: Path = PATH, predictions: Path | None = None, layout_dir: Path | None = None
) -> list[str]:
    """What differs between the file and the groups derived again now (empty: none)."""
    if not path.is_file():
        return [f"no groups file at {path}"]
    header, _ = read(path)
    want_header, want = derive(
        layout.pages(layout_dir), predictions, header["corrector"], header["engines"], layout_dir
    )
    have = path.read_text(encoding="utf-8")
    if have == dumps(want_header, want):
        return []
    out = [f"{k}: {header.get(k)} in the file, {v} now"
           for k, v in want_header.items() if header.get(k) != v]
    return out or ["the page records differ from the groups derived now"]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("write", "check"))
    ap.add_argument("--out", type=Path, default=PATH, help=f"the groups file (default {PATH})")
    ap.add_argument("--predictions", type=Path, help="the predictions folder (default the "
                    "book-wide run's)")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        problems = check(a.out, a.predictions)
        if problems:
            raise SystemExit(f"{a.out}: " + "; ".join(problems))
        print(f"{a.out}: the groups derive again unchanged")
        return
    if a.out.exists():
        raise SystemExit(f"{a.out} exists: the groups are pinned (check them with `check`)")
    header, records = derive(layout.pages(), a.predictions)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(dumps(header, records), encoding="utf-8")
    print(json.dumps({k: header[k] for k in ("pages", "lines", "groups", "unread", "fallback")}))


if __name__ == "__main__":
    main()
