"""Build a seed bundle: the pages of the layout with each line's prefill, for
``labeler.cli load`` (docs/phase_12_hosted_labeler.md, "Seed and export").

Runs in the root env: it reads the layout through ``dev/line_review/layout.py`` (the
stored ``region`` is authoritative, never recomputed) and the readings from
region-keyed predictions files (``{"lines": {region: text}}``). Slice 1 builds from the
committed ceiling files; the book-wide outputs will come through
``dev/ocr_eval/outputs.py``. Nothing here reads ``grabar-ocr-private``.

**Groups** (Phase 12, "Progressive review"): each line is ``consensus`` or ``flagged``,
read from the book-wide run's frozen ``signals-trio`` (``bookwide freeze``: the pinned
signals file of each page, checked against the manifest). Until the run is frozen,
``--dev-groups`` stands in for local runs: a line is ``consensus`` when every reading
given agrees (``consensus.agreed``, the ``՚ի`` rule's comparison), with no routing rules.
It is labeled in the bundle, and needs ``LABELER_AUTH=dev`` here and in ``load``.

The prefill is the majority reading of the correctors given (compared folded), else the
first corrector's (argon's; maintainer, 2026-12-03), else none (the line is typed
blank). Every reading is kept in the bundle, the raw engines' too (``--raw``: by default
the ceiling's ``tess-calfa-n`` and ``paddle-calfa-tiny``), for the pick screen; groups
and prefills come from the correctors only.

**Capitals** (Phase 11 drop-cap step 4; Phase 12, "Flagged capitals go with the body
text"): each line of the capital check's file (``--capitals``, by default
``data/drop_caps/capitals/review-2026.jsonl``, ``dev/ocr_eval/capitals.py``) gets
``capital: {pos, letters}``: ``pos`` is where the capital sits in the prefill
(``grabar_shared.capitals.position``), ``letters`` the typed letter and the prefill's own
(``{"typed": "Ա", "draft": "Ա"}``: when they match it wins, and ``load`` puts it into
the other readings; when they don't, the line is flagged), or else the engines' letters
and the prefill's own (``draft``). The labeler derives the status from them.
The header names the file and its sha256 (``capitals``).

Bundle (scratch, gitignored under ``runs/``; format in ``labeler.bundle``): one
``page_<N>.jsonl`` per page with lines (pages with none are skipped), a header line, then
one line record per line in reading order, plus ``seeding_report.jsonl``, the prefills
that fail the check after folding. Refuses while answer files sit in the public tree::

    {"format": "labeler-seed", "version": 3, "layout": "review-2026", "page": 520,
     "page_number": "516", "render": {"width": 2192, "height": 3284},
     "section_titles": [...], "image": "page_520/render.png", "engines": ["argon", ...],
     "raw": ["tess-calfa-n", "paddle-calfa-tiny"],
     "groups": {"from": "freeze", "freeze": "data/ocr_outputs/freezes/…json",
                "freeze_sha256": "…", "seed_sha256": "…"},      (or {"from": "dev"})
     "capitals": {"file": "data/drop_caps/capitals/review-2026.jsonl", "sha256": "…"}}
    {"region": "p520/…", "line_id": "p520.001", "order": 1, "boundary": [[x, y], …],
     "bbox": [x1, y1, x2, y2], "prefill_engine": "argon", "prefill": "…",
     "readings": {"argon": "…", "opus": "…", "gpt": null, "tess-calfa-n": "…",
                  "paddle-calfa-tiny": "…"}, "group": "flagged",
     "capital": {"pos": 0, "letters": {"tess-calfa-n": "Ա", "paddle-calfa-tiny": "Ս",
                                       "draft": "Ա"}}}          (drop-cap lines only)

Usage::

    uv run python -m labeler_app.seed.build runs/labeler_seed/ceiling \\
        --readings argon=data/ocr_predictions/ceiling/corr-gemini-4-v4+rules.json \\
        --readings opus=data/ocr_predictions/ceiling/corr-opus-5.5-v4-all+rules.json \\
        --readings gpt=data/ocr_predictions/ceiling/corr-gpt-6.2-v4+rules.json \\
        [--raw tess-calfa-n=FILE --raw paddle-calfa-tiny=FILE] [--capitals FILE] \\
        [--pages 520-530] [--all-pages] [--dev-groups]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from grabar_shared import capitals as caps
from grabar_shared.text import fold, unlisted
from labeler.bundle import FORMAT, VERSION, parse_pages, refuse_public_answers

from dev.line_review import layout
from dev.ocr_eval import bookwide, common, outputs
from dev.ocr_eval import capitals as capital_check
from dev.ocr_eval.consensus import agreed

RAW = {
    e: layout.REPO_ROOT / "data" / "ocr_predictions" / "ceiling" / f"{e}.json"
    for e in ("tess-calfa-n", "paddle-calfa-tiny")
}


def load_readings(path: Path) -> dict[str, str]:
    """``{region: text}`` of a region-keyed predictions file."""
    lines = json.loads(path.read_text(encoding="utf-8"))["lines"]
    bad = [k for k in lines if not layout.is_region(k)]
    if bad:
        raise ValueError(f"{path}: not keyed by region ({bad[0]}, …)")
    return lines


def prefill(readings: dict[str, str | None]) -> tuple[str | None, str | None]:
    """(engine, raw text) of the prefill: the majority reading (folded), else the first
    engine's that has one, else (None, None). ``readings`` is in priority order."""
    have = {e: t for e, t in readings.items() if t is not None}
    if not have:
        return None, None
    votes = Counter(fold(t) for t in have.values())
    best, n = votes.most_common(1)[0]
    if n >= 2 and n > len(readings) / 2:
        engine = next(e for e, t in have.items() if fold(t) == best)
        return engine, have[engine]
    engine = next(iter(have))
    return engine, have[engine]


@dataclass(frozen=True)
class Capitals:
    """The capital check's rows by region, and where they came from (the header's
    ``capitals``)."""

    header: dict | None
    rows: dict[str, dict]


def load_capitals(path: Path | None) -> Capitals:
    """The capital check's file; refused unless it was made from today's drop-cap list.
    ``None``: no capitals (lines carry no ``capital``)."""
    if path is None:
        return Capitals(None, {})
    head, rows = capital_check.read(path)
    have = hashlib.sha256(common.DROP_CAPS.read_bytes()).hexdigest()
    if head["list"]["sha256"] != have:
        raise SystemExit(f"{path}: made from another drop-cap list; rebuild it "
                         "(python -m dev.ocr_eval.capitals build)")
    return Capitals(
        {
            "file": capital_check._rel(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        },
        {r["region"]: r for r in rows},
    )


def capital(row: dict, prefill_text: str | None) -> dict:
    """A line's ``capital`` from its capital-check row and its prefill: ``pos`` and the
    draft's letter both from the prefill as stored (folded)."""
    text = fold(prefill_text) if prefill_text else ""
    pos = caps.position(text)
    if row["typed"]:
        letters = {caps.TYPED: row["typed"], caps.DRAFT: caps.letter(text)}
    else:
        letters = {e: row["letters"][e] for e in (capital_check.TESS, capital_check.PADDLE)}
        letters[caps.DRAFT] = caps.letter(text)
    return {"pos": pos or 0, "letters": letters}


@dataclass(frozen=True)
class Groups:
    """Where the groups come from (the header's ``groups``) and each line's group."""

    header: dict
    of: Callable[[int], dict[str, str]]  # page -> {region: group}


def dev_groups(readings: dict[str, dict[str, str]]) -> Groups:
    """For local runs only: consensus where every reading given agrees."""
    if os.environ.get("LABELER_AUTH") != "dev":
        raise SystemExit("--dev-groups is for local runs only: set LABELER_AUTH=dev")
    members = list(readings.values())

    def of(page: int) -> dict[str, str]:
        return {
            r: "consensus" if agreed(r, members) is not None else "flagged"
            for _, r in layout.lines(page)
        }

    return Groups({"from": "dev"}, of)


def frozen_groups(out: outputs.Outputs | None = None) -> Groups:
    """The groups the book-wide run froze: each page's pinned ``signals-trio`` file."""
    out = out or outputs.Outputs.from_env()
    path = bookwide.freeze_path(out)
    if not path.exists():
        raise SystemExit(
            f"no freeze at {path}: the book-wide run isn't frozen yet "
            "(--dev-groups for local runs)"
        )
    problems = bookwide.check_freeze(out)
    if problems:
        raise SystemExit(f"{path}: " + "; ".join(problems))
    data = path.read_bytes()
    rec = json.loads(data)
    records = {(r.path, r.sha256): r for r in out.records() if r.engine == bookwide.SIGNALS}

    def of(page: int) -> dict[str, str]:
        f = rec["signals"]["files"].get(str(page))
        if f is None:
            raise SystemExit(f"page {page} is not in the freeze {path}")
        rows = out.read_rows(records[(f["path"], f["sha256"])])[1]
        return {r: row["group"] for r, row in rows.items()}

    rel = (
        path.resolve().relative_to(layout.REPO_ROOT.resolve())
        if path.resolve().is_relative_to(layout.REPO_ROOT.resolve())
        else path
    )
    return Groups(
        {
            "from": "freeze",
            "freeze": str(rel),
            "freeze_sha256": hashlib.sha256(data).hexdigest(),
            "seed_sha256": rec["seed_sha256"],
        },
        of,
    )


def page_bundle(
    page: int,
    readings: dict[str, dict[str, str]],
    groups: Groups,
    layout_dir: Path | None = None,
    raw: dict[str, dict[str, str]] | None = None,
    capitals: Capitals | None = None,
) -> list[dict]:
    """The header and line records of one page. ``raw``: the raw engines' readings;
    ``capitals``: the capital check's rows."""
    raw = raw or {}
    capitals = capitals or Capitals(None, {})
    rec = layout.page_record(page, layout_dir)
    if rec is None:
        raise KeyError(f"page {page} is not in layout {layout.LAYOUT_ID}")
    number = rec.get("page_number") or {}
    out = [
        {
            "format": FORMAT,
            "version": VERSION,
            "layout": layout.LAYOUT_ID,
            "page": page,
            "page_number": number.get("value"),
            "render": rec["render"],
            "section_titles": rec.get("section_titles", []),
            "image": f"page_{page}/render.png",
            "engines": list(readings),
            "raw": list(raw),
            "groups": groups.header,
        }
    ]
    if capitals.header is not None:
        out[0]["capitals"] = capitals.header
    group = groups.of(page) if rec["lines"] else {}
    missing = [ln["region"] for ln in rec["lines"] if ln["region"] not in group]
    if missing:
        raise SystemExit(f"page {page}: no group for {len(missing)} lines ({missing[0]}, …)")
    for line in rec["lines"]:
        texts = {e: r.get(line["region"]) for e, r in readings.items()}
        engine, first = prefill(texts)
        cap = capitals.rows.get(line["region"])
        out.append(
            {
                "region": line["region"],
                "line_id": line["id"],
                "order": line["order"],
                "boundary": line["boundary"],
                "bbox": line["bbox"],
                "prefill_engine": engine,
                "prefill": first,
                "readings": texts | {e: r.get(line["region"]) for e, r in raw.items()},
                "group": group[line["region"]],
            }
            | ({} if cap is None else {"capital": capital(cap, first)})
        )
    return out


def write_bundle(
    out_dir: Path,
    pages: list[int],
    readings: dict[str, dict[str, str]],
    groups: Groups,
    layout_dir: Path | None = None,
    raw: dict[str, dict[str, str]] | None = None,
    capitals: Capitals | None = None,
) -> dict:
    """Write one file per page that has lines, and the seeding report; counts of pages,
    empty pages skipped, lines, lines with a prefill, prefills that fail the check, and
    lines with a capital and flagged capitals."""
    refuse_public_answers(layout.REPO_ROOT)
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    failing: list[dict] = []
    for page in pages:
        recs = page_bundle(page, readings, groups, layout_dir, raw, capitals)
        if len(recs) == 1:  # a page with no lines (a blank or a plate): nothing to label
            counts["empty"] += 1
            continue
        (out_dir / f"page_{page}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8"
        )
        counts["pages"] += 1
        counts["lines"] += len(recs) - 1
        counts["prefilled"] += sum(1 for r in recs[1:] if r["prefill"] is not None)
        counts["consensus"] += sum(1 for r in recs[1:] if r["group"] == "consensus")
        counts["capitals"] += sum(1 for r in recs[1:] if "capital" in r)
        counts["capitals_flagged"] += sum(
            1
            for r in recs[1:]
            if "capital" in r and caps.status(r["capital"]["letters"]) == "flagged"
        )
        failing += [
            {
                "line_id": r["line_id"],
                "region": r["region"],
                "engine": r["prefill_engine"],
                "prefill": r["prefill"],
                "unlisted": sorted({c for _, c in unlisted(fold(r["prefill"]))}),
            }
            for r in recs[1:]
            if r["prefill"] is not None and unlisted(fold(r["prefill"]))
        ]
    counts["failing"] = len(failing)
    write_report(out_dir, failing)
    return dict(counts)


def write_report(out_dir: Path, failing: list[dict]) -> None:
    """The seeding report (Phase 12, "Text rules"): prefill lines that still fail the
    check after folding, for rule fixes. ``seeding_report.jsonl`` in the bundle."""
    (out_dir / "seeding_report.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in failing), encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", type=Path, help="bundle directory (under runs/: gitignored)")
    ap.add_argument(
        "--readings",
        action="append",
        required=True,
        metavar="ENGINE=FILE",
        help="a corrector's region-keyed predictions file, first = fallback",
    )
    ap.add_argument(
        "--raw",
        action="append",
        metavar="ENGINE=FILE",
        help="a raw engine's region-keyed predictions (default: the ceiling's "
        + " and ".join(RAW)
        + ")",
    )
    ap.add_argument(
        "--capitals",
        type=Path,
        default=capital_check.OUT,
        help="the capital check's file (default data/drop_caps/capitals/"
        f"{capital_check.OUT.name})",
    )
    ap.add_argument("--no-capitals", action="store_true", help="lines carry no capital")
    ap.add_argument("--pages", help="e.g. 520-530,545 (default: the pages with readings)")
    ap.add_argument("--all-pages", action="store_true", help="every page of the layout")
    ap.add_argument(
        "--dev-groups",
        action="store_true",
        help="groups from the readings' agreement, for local runs (LABELER_AUTH=dev)",
    )
    args = ap.parse_args(argv)
    readings = {}
    for spec in args.readings:
        engine, _, path = spec.partition("=")
        readings[engine] = load_readings(Path(path))
    raw_specs = args.raw or [f"{e}={p}" for e, p in RAW.items()]
    raw = {}
    for spec in raw_specs:
        engine, _, path = spec.partition("=")
        raw[engine] = load_readings(Path(path))
    if args.pages:
        pages = parse_pages(args.pages)
    elif args.all_pages:
        pages = layout.pages()
    else:
        pages = sorted(
            {layout.page_of(r) for rs in readings.values() for r in rs} & set(layout.pages())
        )
    groups = dev_groups(readings) if args.dev_groups else frozen_groups()
    capitals = load_capitals(None if args.no_capitals else args.capitals)
    counts = write_bundle(args.out, pages, readings, groups, raw=raw, capitals=capitals)
    print(json.dumps(counts))
    if args.dev_groups:
        print("DEV GROUPS: the readings' agreement, not the frozen run; local runs only")
    for r in map(json.loads, (args.out / "seeding_report.jsonl").read_text().splitlines()):
        print(f"fails the check: {r['line_id']} ({r['engine']}) {r['unlisted']}: {r['prefill']}")


if __name__ == "__main__":
    main()
