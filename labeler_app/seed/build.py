"""Build a seed bundle: the pages of the layout with each line's prefill, for
``labeler.cli load`` (docs/phase_12_hosted_labeler.md, "Seed and export").

Runs in the root env: it reads the layout through ``dev/line_review/layout.py`` (the
stored ``region`` is authoritative, never recomputed) and the readings from
region-keyed predictions files (``{"lines": {region: text}}``). Slice 1 builds from the
committed ceiling files; the book-wide outputs will come through
``dev/ocr_eval/outputs.py``. Nothing here reads ``grabar-ocr-private``.

The prefill is the majority reading of the correctors given (compared folded), else the
first corrector's (argon's; maintainer, 2026-12-03), else none (the line is typed
blank). Every reading is kept in the bundle for later slices.

Bundle (scratch, gitignored under ``runs/``; format in ``labeler.bundle``): one
``page_<N>.jsonl`` per page with lines (pages with none are skipped), a header line, then
one line record per line in reading order, plus ``seeding_report.jsonl``, the prefills
that fail the check after folding. Refuses while answer files sit in the public tree::

    {"format": "labeler-seed", "version": 1, "layout": "review-2026", "page": 520,
     "page_number": "516", "render": {"width": 2192, "height": 3284},
     "section_titles": [...], "image": "page_520/render.png", "engines": ["argon", ...]}
    {"region": "p520/…", "line_id": "p520.001", "order": 1, "boundary": [[x, y], …],
     "bbox": [x1, y1, x2, y2], "prefill_engine": "argon", "prefill": "…",
     "readings": {"argon": "…", "opus": "…", "gpt": null}}

Usage::

    uv run python -m labeler_app.seed.build runs/labeler_seed/ceiling \\
        --readings argon=data/ocr_predictions/ceiling/corr-gemini-4-v4+rules.json \\
        --readings opus=data/ocr_predictions/ceiling/corr-opus-5.5-v4-all+rules.json \\
        --readings gpt=data/ocr_predictions/ceiling/corr-gpt-6.2-v4+rules.json \\
        [--pages 520-530] [--all-pages]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from grabar_shared.text import fold, unlisted
from labeler.bundle import FORMAT, VERSION, parse_pages, refuse_public_answers

from dev.line_review import layout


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


def page_bundle(
    page: int, readings: dict[str, dict[str, str]], layout_dir: Path | None = None
) -> list[dict]:
    """The header and line records of one page."""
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
        }
    ]
    for line in rec["lines"]:
        texts = {e: r.get(line["region"]) for e, r in readings.items()}
        engine, raw = prefill(texts)
        out.append(
            {
                "region": line["region"],
                "line_id": line["id"],
                "order": line["order"],
                "boundary": line["boundary"],
                "bbox": line["bbox"],
                "prefill_engine": engine,
                "prefill": raw,
                "readings": texts,
            }
        )
    return out


def write_bundle(
    out_dir: Path,
    pages: list[int],
    readings: dict[str, dict[str, str]],
    layout_dir: Path | None = None,
) -> dict:
    """Write one file per page that has lines, and the seeding report; counts of pages,
    empty pages skipped, lines, lines with a prefill, and prefills that fail the check."""
    refuse_public_answers(layout.REPO_ROOT)
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    failing: list[dict] = []
    for page in pages:
        recs = page_bundle(page, readings, layout_dir)
        if len(recs) == 1:  # a page with no lines (a blank or a plate): nothing to label
            counts["empty"] += 1
            continue
        (out_dir / f"page_{page}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8"
        )
        counts["pages"] += 1
        counts["lines"] += len(recs) - 1
        counts["prefilled"] += sum(1 for r in recs[1:] if r["prefill"] is not None)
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
    ap.add_argument("--pages", help="e.g. 520-530,545 (default: the pages with readings)")
    ap.add_argument("--all-pages", action="store_true", help="every page of the layout")
    args = ap.parse_args(argv)
    readings = {}
    for spec in args.readings:
        engine, _, path = spec.partition("=")
        readings[engine] = load_readings(Path(path))
    if args.pages:
        pages = parse_pages(args.pages)
    elif args.all_pages:
        pages = layout.pages()
    else:
        pages = sorted(
            {layout.page_of(r) for rs in readings.values() for r in rs} & set(layout.pages())
        )
    counts = write_bundle(args.out, pages, readings)
    print(json.dumps(counts))
    for r in map(json.loads, (args.out / "seeding_report.jsonl").read_text().splitlines()):
        print(f"fails the check: {r['line_id']} ({r['engine']}) {r['unlisted']}: {r['prefill']}")


if __name__ == "__main__":
    main()
