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
Another book's groups may come from a rule's pinned file (``--groups``, bundle v4's
``groups.from``): the Ճաշոց's are one Gemini reading's agreement with a raw engine
(``dev.ocr_eval.gemini_engine``), and its seed is named with ``--seed`` (or
``--dev-seed`` for local runs), since that rule draws no *u*. Its ``--readings`` and each
``--raw`` must be the very files the groups were made from (the raw corrector file, to
which the groups' ``՚ի`` rule is applied here), and the bundle goes under the book's data
root.

**Another book** (``GRABAR_BOOK``; docs/backlog/second_book.md, step 4): its bundle is
v4, its ids take the book's prefix and its images sit under its name
(``chashots/page_<N>/render.png``); it is written under the book's data root, never in
this checkout. A line no engine read (its box changed after the run) has no reading: it
is typed blank, in whatever group the rule gave it (the Ճաշոց's: flagged).

The prefill is the majority reading of the correctors given (compared folded), else the
first corrector's (argon's; maintainer, 2026-12-03), else none (the line is typed
blank). Every reading is kept in the bundle, the raw engines' too (``--raw``: by default
the ceiling's ``tess-calfa-n`` and ``paddle-calfa-tiny``), for the pick screen; groups
and prefills come from the correctors only.

**Capitals** (Phase 11 drop-cap step 4; Phase 12, "Flagged capitals go with the body
text"): each line of the capital check's file (``--capitals``, by default the book's
``data/drop_caps/capitals/<layout>.jsonl``, ``dev/ocr_eval/capitals.py``; a book with no
capital check, as the Ճաշոց, whose drop capitals are in the line crop, takes
``--no-capitals``) gets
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

    GRABAR_BOOK=chashots uv run python -m labeler_app.seed.build \\
        ../grabar-chashots/runs/labeler_seed/cycle1 --all-pages --no-capitals \\
        --groups ../grabar-chashots/data/freezes/chashots-2026-cycle1.jsonl \\
        --seed ../grabar-ocr-private/books/chashots/audit/chashots-2026/cycle1/seed.json \\
        --readings carbon=../grabar-chashots/runs/bookwide/predictions/corr-gemini-4-carbon-jv4-lowres.json \\
        --raw tess-calfa-n=../grabar-chashots/runs/bookwide/predictions/tess-calfa-n.json \\
        --raw paddle-calfa-tiny=../grabar-chashots/runs/bookwide/predictions/paddle-calfa-tiny.json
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

from grabar_shared import audit, ids
from grabar_shared import capitals as caps
from grabar_shared.ids import DEFAULT_BOOK
from grabar_shared.text import fold, unlisted
from labeler.bundle import BOOK_VERSION, FORMAT, VERSION, parse_pages, refuse_public_answers

import books
from dev.line_review import layout
from dev.ocr_eval import bookwide, common, gemini_engine, outputs
from dev.ocr_eval import capitals as capital_check
from dev.ocr_eval.consensus import agreed

BOOK = books.current().id  # the chosen book (GRABAR_BOOK): the Տօնացոյց's bundle is v3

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


def gemini_inputs(
    path: Path, seed_sha256: str, readings: dict[str, Path], raw: dict[str, Path]
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]], Groups]:
    """The readings and groups of one Gemini reading and the raw engines
    (``dev.ocr_eval.gemini_engine``, the Ճաշոց's: docs/backlog/second_book.md, section 3),
    from the file that pins the groups; ``seed_sha256`` is the audit seed's commitment
    (``"dev"`` for a dev seed). ``readings`` must be the one corrector, under
    ``gemini_engine.NAME``, and its file the raw one the groups were made from; ``raw``
    each engine the groups name, each its own file. The lines get the groups' rules
    (``gemini_engine.ruled``, ``engines_ruled``), as they did when the groups were made."""
    header, of = gemini_engine.read(path)
    made = header["inputs"]
    if list(readings) != [gemini_engine.NAME]:
        raise SystemExit(f"--readings: name the one corrector {gemini_engine.NAME}, its file "
                         f"{header['corrector']}.json")
    if set(raw) != set(header["engines"]):
        raise SystemExit(f"--raw: the groups name {', '.join(header['engines'])}")
    files = {header["corrector"]: readings[gemini_engine.NAME]} | raw
    wrong = [n for n, f in files.items() if hashlib.sha256(f.read_bytes()).hexdigest() != made[n]]
    if wrong:
        raise SystemExit(
            f"{path}: its groups weren't made from the files given for {', '.join(wrong)}"
        )
    data = path.read_bytes()
    rel = (
        path.resolve().relative_to(layout.REPO_ROOT.resolve())
        if path.resolve().is_relative_to(layout.REPO_ROOT.resolve())
        else path
    )

    def page_of(page: int) -> dict[str, str]:
        if page not in of:
            raise SystemExit(f"page {page} is not in the groups file {path}")
        return of[page]

    groups = Groups(
        {
            "from": gemini_engine.RULE,
            "file": str(rel),
            "sha256": hashlib.sha256(data).hexdigest(),
            "seed_sha256": seed_sha256,
        },
        page_of,
    )
    ruled = {gemini_engine.NAME: gemini_engine.ruled(load_readings(readings[gemini_engine.NAME]))}
    engines = {e: gemini_engine.engines_ruled(load_readings(f)) for e, f in raw.items()}
    return ruled, engines, groups


def seed_commitment(path: Path) -> str:
    """The sha256 of the audit seed in ``path`` (``grabar-ocr-private``), checked to be a
    seed of this layout: what a bundle's groups name (``seed_sha256``)."""
    try:
        seed = audit.check_seed(json.loads(path.read_text(encoding="utf-8")), layout.LAYOUT_ID)
    except ValueError as e:
        raise SystemExit(f"{path}: {e}") from None
    return audit.seed_sha256(seed)


def page_bundle(
    page: int,
    readings: dict[str, dict[str, str]],
    groups: Groups,
    layout_dir: Path | None = None,
    raw: dict[str, dict[str, str]] | None = None,
    capitals: Capitals | None = None,
    book: str = BOOK,
) -> list[dict]:
    """The header and line records of one page. ``raw``: the raw engines' readings;
    ``capitals``: the capital check's rows. The Տօնացոյց's page is v3, as it always was;
    another ``book``'s is v4 (``labeler.bundle``): its header names the book, its ids take
    the book's prefix (``grabar_shared.ids.in_book``), and its image sits under the
    book's name in the images bucket (``chashots/page_<N>/render.png``)."""
    raw = raw or {}
    capitals = capitals or Capitals(None, {})
    rec = layout.page_record(page, layout_dir)
    if rec is None:
        raise KeyError(f"page {page} is not in layout {layout.LAYOUT_ID}")
    number = rec.get("page_number") or {}
    v4 = book != DEFAULT_BOOK
    head = {"format": FORMAT, "version": BOOK_VERSION, "book": book} if v4 else {
        "format": FORMAT, "version": VERSION
    }
    out = [
        head
        | {
            "layout": layout.LAYOUT_ID,
            "page": page,
            "page_number": number.get("value"),
            "render": rec["render"],
            "section_titles": rec.get("section_titles", []),
            "image": f"{book}/page_{page}/render.png" if v4 else f"page_{page}/render.png",
            "engines": list(readings),
            "raw": list(raw),
            "groups": groups.header,
        }
    ]

    def shared(own_id: str) -> str:
        return ids.in_book(own_id, book) if v4 else own_id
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
                "region": shared(line["region"]),
                "line_id": shared(line["id"]),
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
    book: str = BOOK,
) -> dict:
    """Write one file per page that has lines, and the seeding report; counts of pages,
    empty pages skipped, lines, lines with a prefill, prefills that fail the check, and
    lines with a capital and flagged capitals. Another book's bundle is refused inside
    this public checkout: its data stays in its own data root."""
    refuse_public_answers(layout.REPO_ROOT)
    if book != DEFAULT_BOOK and not out_dir.resolve().is_relative_to(layout.REPO_ROOT.resolve()):
        raise SystemExit(f"{out_dir} is not under {book}'s data root ({layout.REPO_ROOT}): its "
                         "data stays there, never in a public checkout")
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    failing: list[dict] = []
    for page in pages:
        recs = page_bundle(page, readings, groups, layout_dir, raw, capitals, book)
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
        help="the capital check's file (default the book's, data/drop_caps/capitals/"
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
    ap.add_argument(
        "--groups",
        type=Path,
        help="a gemini-engine groups file (dev/ocr_eval/gemini_engine.py: the Ճաշոց's "
        "data/freezes/chashots-2026-cycle1.jsonl), with --seed or --dev-seed",
    )
    seed = ap.add_mutually_exclusive_group()
    seed.add_argument("--seed", type=Path, help="the audit seed file its groups name")
    seed.add_argument(
        "--dev-seed", action="store_true", help="a dev seed, for local runs (LABELER_AUTH=dev)"
    )
    args = ap.parse_args(argv)
    if args.groups and args.dev_groups:
        ap.error("--groups or --dev-groups, not both")
    if args.groups and not (args.seed or args.dev_seed):
        ap.error("--groups needs --seed or --dev-seed")
    reading_files = {e: Path(f) for e, _, f in (x.partition("=") for x in args.readings)}
    raw_specs = args.raw or [f"{e}={p}" for e, p in RAW.items()]
    raw_files = {e: Path(f) for e, _, f in (x.partition("=") for x in raw_specs)}
    if args.groups:
        if args.dev_seed and os.environ.get("LABELER_AUTH") != "dev":
            raise SystemExit("--dev-seed is for local runs only: set LABELER_AUTH=dev")
        commitment = "dev" if args.dev_seed else seed_commitment(args.seed)
        readings, raw, groups = gemini_inputs(args.groups, commitment, reading_files, raw_files)
    else:
        readings = {e: load_readings(f) for e, f in reading_files.items()}
        raw = {e: load_readings(f) for e, f in raw_files.items()}
        groups = dev_groups(readings) if args.dev_groups else frozen_groups()
    if args.pages:
        pages = parse_pages(args.pages)
    elif args.all_pages:
        pages = layout.pages()
    else:
        pages = sorted(
            {layout.page_of(r) for rs in readings.values() for r in rs} & set(layout.pages())
        )
    if not args.no_capitals and not args.capitals.is_file():
        raise SystemExit(f"no capital check at {args.capitals}: name one with --capitals, "
                         "or --no-capitals for a book without one")
    capitals = load_capitals(None if args.no_capitals else args.capitals)
    counts = write_bundle(args.out, pages, readings, groups, raw=raw, capitals=capitals)
    print(json.dumps(counts))
    if args.dev_groups:
        print("DEV GROUPS: the readings' agreement, not the frozen run; local runs only")
    if args.dev_seed:
        print("DEV SEED: the groups name a dev seed; it loads only with LABELER_AUTH=dev")
    for r in map(json.loads, (args.out / "seeding_report.jsonl").read_text().splitlines()):
        print(f"fails the check: {r['line_id']} ({r['engine']}) {r['unlisted']}: {r['prefill']}")


if __name__ == "__main__":
    main()
