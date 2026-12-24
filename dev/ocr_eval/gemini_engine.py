"""A book's groups by one Gemini reading and the raw engines (docs/backlog/second_book.md,
section 3, "group"): the Ճաշոց's, where one Gemini reading takes the trio's place.

**The rule** (the pilot's routing, ``experiments/chashots_pilot/README.md``, "The
book-wide run"): a line is ``consensus`` when Gemini's reading equals a raw engine's
(``typed.same`` on texts with the ``՚ի`` rule applied, ``grabar_shared.text.apostrophe_i``);
every other line is ``flagged``. So is a line no engine read (``unread``: its box changed
after the run), and a line where the corrector's answer fell back to the OCR
(``fallback``: its "reading" is an engine's, so it would agree by construction), as a
fallback line of the Տօնացոյց's trio goes to the human pass (``bookwide``, B5,
2026-12-03). The first pass skips the consensus lines but for their audit share.

**Gemini's reading** is the book-wide run's file (``CORRECTOR``, tracked in the book's
outputs manifest) with ``RULES`` applied here (``ruled``), as the Տօնացոյց's correctors'
``+rules`` readings are: that text is the labeler's prefill, as ``NAME``. Applied in
memory, so nothing pinned depends on a derived file or its time stamp. The rules:

- ``apostrophe-i``, the ``՚ի`` rule (``dev.ocr_eval.rules``'s ``apply_rules``), the
  Տօնացոյց's. The labeler applies it to the raw engines' readings itself, and the
  comparison to both sides;
- ``abbreviation-mark``, the Ճաշոց's own (``abbreviation_mark``; maintainer,
  2026-12-23): its abbreviation mark is printed as a doubled accent, which the
  pilot's typed lines write ``՛՛`` (``Ալէ՛՛``), and the readers give as ``"`` (Gemini,
  and Paddle on about half of the same lines; Tesseract reads one accent). ``"`` is no
  character the labeler allows, so it becomes ``՛՛`` in Gemini's and the raw engines'
  readings alike (``engines_ruled``), before they are compared and in the bundle.

**The file** pins the groups before any *u* is drawn, as the Տօնացոյց's freeze pins its
trio's (``bookwide.freeze``): ``data/freezes/<layout>-cycle1.jsonl`` under the book's
data root, which its audit plan names (``freeze``: path and sha256) and its seed bundle's
header names (``groups``: ``{"from": "gemini-engine", "file", "sha256", "seed_sha256"}``,
``labeler_app/seed/build.py``). A header, then one record per page with lines::

    {"format": FORMAT, "version": 1, "layout", "cycle", "rule": "gemini-engine",
     "corrector", "rules": ["apostrophe-i", "abbreviation-mark"], "engines",
     "inputs": {name: sha256}, "pages", "lines",
     "groups": {"consensus": n, "flagged": n}, "unread": n, "fallback": n}
    {"page": 101, "consensus": [region, …], "flagged": [region, …], "unread": [region, …],
     "fallback": [region, …]}

``unread`` and ``fallback`` list the flagged lines no engine read and those whose answer
fell back to the OCR. ``inputs`` are the sha256s of the raw files read. Regions are the
book's own (unprefixed), as its layout writes them. ``check`` derives the groups again
from the layout and the local predictions and compares.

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
from .rules import apply_rules
from .typed import same

FORMAT, VERSION = "grabar-ocr gemini-engine groups", 1
RULE = "gemini-engine"
CYCLE = "cycle1"
# the Ճաշոց's book-wide run (the pilot README, "The book-wide run")
CORRECTOR = "corr-gemini-4-carbon-jv4-lowres"
RULES = ("apostrophe-i", "abbreviation-mark")  # applied to its reading (``ruled``)
NAME = "carbon"  # its reading's name in the labeler's bundle (``readings``, ``engines``)
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
CONSENSUS, FLAGGED = "consensus", "flagged"
PATH = common.REPO_ROOT / "data" / "freezes" / f"{layout.LAYOUT_ID}-{CYCLE}.jsonl"


def agrees(gemini: str, engines: Iterable[str]) -> bool:
    """Gemini's reading matches an engine's: a line the first pass skips."""
    return any(same(apostrophe_i(gemini), apostrophe_i(r)) for r in engines)


def abbreviation_mark(text: str) -> str:
    """``text`` with each ``"`` written ``՛՛``: the Ճաշոց's abbreviation mark (module
    docstring). Idempotent."""
    return text.replace('"', "՛՛")


def ruled(lines: Mapping[str, str]) -> dict[str, str]:
    """The corrector's lines with ``RULES`` applied: the prefill's text."""
    return {r: abbreviation_mark(apply_rules(t)) for r, t in lines.items()}


def engines_ruled(lines: Mapping[str, str | None]) -> dict[str, str | None]:
    """A raw engine's lines with the book's own rule applied (``abbreviation-mark``); the
    ``՚ի`` rule is the labeler's, applied as it stores them."""
    return {r: None if t is None else abbreviation_mark(t) for r, t in lines.items()}


def load_inputs(
    predictions: Path, corrector: str = CORRECTOR, engines: Sequence[str] = ENGINES
) -> tuple[dict[str, Path], dict[str, dict[str, str]], set[str]]:
    """The predictions files read, their lines by name (the corrector's ``ruled``, the
    engines' ``engines_ruled``), and the corrector's fallback lines."""
    files = {n: predictions / f"{n}.json" for n in (corrector, *engines)}
    absent = [str(p) for p in files.values() if not p.is_file()]
    if absent:
        raise SystemExit(f"no predictions at {', '.join(absent)}")
    raw = {n: json.loads(p.read_text(encoding="utf-8")) for n, p in files.items()}
    preds = {n: f["lines"] for n, f in raw.items()}
    preds = {n: ruled(ls) if n == corrector else engines_ruled(ls) for n, ls in preds.items()}
    return files, preds, set(raw[corrector].get("fallback", {}))


def group_of(
    region: str, preds: Mapping[str, Mapping[str, str]], fallback: set[str],
    corrector: str = CORRECTOR, engines: Sequence[str] = ENGINES,
) -> tuple[str, str | None]:
    """A line's group, and why a line is flagged when no comparison was made: ``unread``
    (no engine read it), else None. ``fallback``: the lines whose answer fell back to the
    OCR, which are flagged."""
    if not any(region in preds[n] for n in (corrector, *engines)):
        return FLAGGED, "unread"
    g = preds[corrector].get(region) or ""
    if region not in fallback and agrees(g, [preds[e].get(region) or "" for e in engines]):
        return CONSENSUS, None
    return FLAGGED, None


def page_groups(
    page: int, preds: Mapping[str, Mapping[str, str]], fallback: set[str],
    corrector: str = CORRECTOR, engines: Sequence[str] = ENGINES,
    layout_dir: Path | None = None,
) -> dict[str, list[str]]:
    """One page's record: its lines' regions by group, in reading order."""
    out: dict[str, list[str]] = {CONSENSUS: [], FLAGGED: [], "unread": [], "fallback": []}
    rec = layout.page_record(page, layout_dir)
    for ln in sorted(rec["lines"], key=lambda ln: ln["order"]):
        r = ln["region"]
        g, why = group_of(r, preds, fallback, corrector, engines)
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
    corrector: str = CORRECTOR, engines: Sequence[str] = ENGINES,
    layout_dir: Path | None = None,
) -> tuple[dict, list[dict]]:
    """The file's header and page records, from the layout and the predictions files in
    ``predictions`` (default the book-wide run's)."""
    files, preds, fallback = load_inputs(
        predictions or common.BOOK_PREDICTIONS_DIR, corrector, engines
    )
    records = []
    for page in pages:
        rec = page_groups(page, preds, fallback, corrector, engines, layout_dir)
        if rec[CONSENSUS] or rec[FLAGGED]:
            records.append({"page": page, **rec})
    header = {
        "format": FORMAT,
        "version": VERSION,
        "layout": layout.LAYOUT_ID,
        "cycle": CYCLE,
        "rule": RULE,
        "corrector": corrector,
        "rules": list(RULES),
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
    if header.get("rules") != list(RULES):
        raise SystemExit(f"{path}: made with rules {header.get('rules')}, not {list(RULES)}")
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
    tmp = a.out.with_name(a.out.name + ".tmp")  # written whole, then moved into place
    tmp.write_text(dumps(header, records), encoding="utf-8")
    tmp.replace(a.out)
    print(json.dumps({k: header[k] for k in ("pages", "lines", "groups", "unread", "fallback")}))


if __name__ == "__main__":
    main()
