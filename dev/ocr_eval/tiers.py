"""Accuracy by purpose, offline (docs/phase_12_hosted_labeler.md, "Accuracy by purpose";
maintainer, 2026-12-08): the typed ceiling lines sorted into the tiers
(``grabar_shared.tiers``), and the stage-0 counts per group and tier the accuracy panel's
rough estimate reads.

On a seed bundle of the frozen pages (``labeler_app/seed/build.py``), each typed ceiling
line's prefill as the labeler shows it (``labeler.cli.stored_text``, then
``text.normalize``) is judged against its answer (``ceiling.reference``, through
``tr.transcriptions_dir()``: the private checkout), in its group after ``load``
(``labeler.cli.group``). The book's word forms for the reading tier's obvious slip are
the bundle's prefills, each line's own left out (``tiers.Lexicon``), as the panel takes
them from the database's.

Printed, aggregate counts only, never a typed line's id, group or text (a typed line's
group stays private):

- **stage 0**: per group, the typed lines and how many are wrong at each tier; the edition
  counts must give the plan's stage-0 rates (``data/audit/<layout>-<cycle>.json``);
- **readers**: every reading in the bundle (the trio and the raw engines) on all the
  typed lines, wrong at each tier;
- **plants**: one plant drawn on each line's prefill (``labeler.plants.draw``, seed 0),
  by type, and how many of each type are wrong at each tier: the share of plants each
  tier's catch rate keeps.

``--write`` writes the stage-0 counts to ``data/audit/<layout>-<cycle>-tiers.json``::

    uv run python -m dev.ocr_eval.tiers --bundle runs/labeler_seed/cycle1 [--write]

Free and local: nothing here reads the audit seed or calls an API.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from collections.abc import Iterator, Mapping
from pathlib import Path

from grabar_shared import tiers as tr_
from grabar_shared.text import normalize

from . import common
from .audit_plan import GROUPS, PLAN, typed_refs

FORMAT, VERSION = "grabar-ocr accuracy tiers", 1
COMMAND = "uv run python -m dev.ocr_eval.tiers --bundle DIR --write"


def _lines(bundle: Path) -> Iterator[tuple[dict, dict]]:
    for path in sorted(bundle.glob("page_*.jsonl")):
        header, *lines = (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines())
        for ln in lines:
            yield header, ln


def _text(raw: str | None, ln: dict) -> str | None:
    from labeler.cli import stored_text

    t = stored_text(raw, ln)
    return None if t is None else normalize(t)


def lexicon(bundle: Path) -> tuple[tr_.Lexicon, int]:
    """The book's word forms from the bundle's prefills, and how many lines gave them."""
    texts = [_text(ln.get("prefill"), ln) for _, ln in _lines(bundle)]
    return tr_.Lexicon(texts), len(texts)


def _empty() -> dict:
    return {"typed": 0, "wrong": dict.fromkeys(tr_.TIERS, 0)}


def _add(c: dict, n: int) -> None:
    c["typed"] += 1
    for i, t in enumerate(tr_.TIERS):
        c["wrong"][t] += n > i


def sort_typed(
    bundle: Path, refs: Mapping[str, str], lex: tr_.Lexicon
) -> tuple[dict[str, dict], dict[str, dict], int]:
    """Per group, the typed lines and those wrong at each tier (the prefill; a line with
    none is wrong everywhere); per reader, the same over every typed line; and the typed
    lines the bundle lacks."""
    from labeler.cli import group

    groups = {g: _empty() for g in GROUPS}
    readers: dict[str, dict] = {}
    seen = set()
    for _, ln in _lines(bundle):
        if ln["line_id"] not in refs:
            continue
        seen.add(ln["line_id"])
        ref = normalize(refs[ln["line_id"]])
        own = _text(ln.get("prefill"), ln)
        _add(groups[group(ln)], 3 if own is None else tr_.wrong_at(ref, own, lex, own))
        for name, raw in ln["readings"].items():
            t = _text(raw, ln)
            _add(readers.setdefault(name, _empty()),
                 3 if t is None else tr_.wrong_at(ref, t, lex, own))
    return groups, readers, len(set(refs) - seen)


def plant_mix(bundle: Path, lex: tr_.Lexicon, seed: int = 0) -> dict[str, dict]:
    """One plant drawn on each line's prefill (``labeler.plants.draw``), by type: the
    plants, and how many are wrong at each tier against the prefill."""
    from labeler import plants

    rng = random.Random(seed)
    out: dict[str, dict] = {}
    for _, ln in _lines(bundle):
        own = _text(ln.get("prefill"), ln)
        if not own:
            continue
        p = plants.draw(own, rng)
        if p is None:
            continue
        c = out.setdefault(p.type, {"plants": 0, "wrong": dict.fromkeys(tr_.TIERS, 0)})
        c["plants"] += 1
        n = tr_.wrong_at(own, normalize(p.apply(own)), lex, own)
        for i, t in enumerate(tr_.TIERS):
            c["wrong"][t] += n > i
    return dict(sorted(out.items()))


def check(plan: Mapping, groups: Mapping[str, dict]) -> list[str]:
    """The edition counts must give the plan's stage-0 rates (as the plan rounds them)."""
    out = []
    for g in GROUPS:
        c, want = groups[g], plan["stage0"][g]["wrong_rate"]
        got = round(c["wrong"]["edition"] / c["typed"], 4) if c["typed"] else None
        if got != want:
            out.append(f"{g}: edition {c['wrong']['edition']} of {c['typed']} = {got}, "
                       f"the plan's stage-0 rate is {want}")
    return out


def record(plan: Mapping, groups: Mapping[str, dict], lines: int, freeze: dict) -> dict:
    """The stage-0 tier file (``data/audit/<layout>-<cycle>-tiers.json``)."""
    return {
        "format": FORMAT,
        "version": VERSION,
        "layout": plan["layout"],
        "cycle": plan["cycle"],
        "doc": "docs/phase_12_hosted_labeler.md, \"Accuracy by purpose\"",
        "decided": "maintainer, 2026-12-08",
        "tiers": list(tr_.TIERS),
        "classifier": "grabar_shared.tiers",
        "plan_stage0": {g: plan["stage0"][g]["wrong_rate"] for g in GROUPS},
        "freeze": freeze,
        "lexicon_lines": lines,
        "stage0": {g: groups[g] for g in GROUPS},
        "reading": (
            "stage0: per group after load, the typed ceiling lines (the sample's random "
            "picks) and those whose prefill is wrong at each tier. A tier's stage-0 rate "
            "is the plan's rate x wrong[tier] / wrong[edition], so the edition tier gives "
            "the plan's. The reading tier's book is the frozen run's prefills "
            f"({lines} lines), each line's own left out. Written by: {COMMAND}"
        ),
    }


def _md(title: str, rows: Mapping[str, dict]) -> str:
    out = [f"{title}\n", "| | typed | " + " | ".join(tr_.TIERS) + " |",
           "|---|--:|" + "--:|" * len(tr_.TIERS)]
    for name, c in rows.items():
        out.append(f"| {name} | {c.get('typed', c.get('plants'))} | "
                   + " | ".join(str(c["wrong"][t]) for t in tr_.TIERS) + " |")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--bundle", type=Path, required=True, help="a seed bundle of the frozen pages")
    ap.add_argument("--plan", type=Path, default=PLAN, help="the audit plan file")
    ap.add_argument("--write", action="store_true",
                    help="write data/audit/<layout>-<cycle>-tiers.json")
    args = ap.parse_args(argv)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    lex, lines = lexicon(args.bundle)
    groups, readers, missing = sort_typed(args.bundle, typed_refs(), lex)
    if missing:
        raise SystemExit(f"the bundle lacks {missing} typed ceiling lines: build it for "
                         "every frozen page")
    print(_md("Stage 0: the prefill's typed lines wrong at each tier, per group", groups))
    print()
    print(_md("Every reading on all the typed lines, wrong at each tier", readers))
    print()
    print(_md("One plant per line (seed 0), wrong at each tier, by type", plant_mix(args.bundle, lex)))
    problems = check(plan, groups)
    if problems:
        raise SystemExit("the edition counts don't give the plan's stage-0 rates: "
                         + "; ".join(problems))
    if args.write:
        header = next(h for h, _ in _lines(args.bundle))
        freeze = {k: header["groups"][k] for k in ("freeze", "freeze_sha256")}
        out = common.REPO_ROOT / "data" / "audit" / f"{plan['layout']}-{plan['cycle']}-tiers.json"
        out.write_text(json.dumps(record(plan, groups, lines, freeze), ensure_ascii=False,
                                  indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {out.relative_to(common.REPO_ROOT)}")


if __name__ == "__main__":
    main()
