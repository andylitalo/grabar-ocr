"""Ceiling experiment: how rarely do the two Calfa engines err, over the whole book?

Typing a random sample would mostly confirm lines both engines read correctly. Instead:

- **disagree**: a random sample of the lines where `tess-calfa-n` and `paddle-calfa-tiny`
  differ (after the scorer's normalization). At least one of them is wrong there. Over
  the book they disagree on 36.6% of lines (2.2% of characters), mostly look-alike
  Bolorgir letters (Չ/Ձ/Զ, չ/շ, զ/ղ, է/ե), far too many to type them all.
- **agree**: a random sample of the lines where they match. It measures the rarer case
  where both make the same mistake.

Each engine's error rate is the two strata's rates weighted by their share of the book,
and lines-per-error is its inverse. Lines come from every page of the layout
(``review-2026``, the verified lines); a box that clips the text is marked Bad crop and
left out. The data is keyed by region (docs/backlog/region_keyed_data.md) and read here
through the layout, so the sample and the report name lines by id.

    uv run python -m dev.ocr_eval.ceiling export          # crops for every line in the book
    .venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set ceiling
    PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle --set ceiling
    uv run python -m dev.ocr_eval.ceiling sample          # writes <private>/transcriptions/ceiling/sample.json
    uv run python -m dev.ocr_eval.ceiling restrata        # re-sorts the same picks after a re-run
    uv run python -m dev.ocr_eval.ceiling score           # writes reports/phase11_ceiling.md
"""

from __future__ import annotations

import argparse
import functools
import json
import random
from datetime import datetime, timezone

from PIL import Image

import books
from dev.line_review import crops, layout, storage
from dev.line_review import transcribe as tr

from . import common
from .score import edits, normalize

SET = "ceiling"
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
DISAGREE_SAMPLE = 300
AGREE_SAMPLE = 200
EXCLUDED_PAGES = books.rules().EXCLUDED_PAGES  # the book's pages left out (the Paschal table)
BOOTSTRAP, SEED = 2000, 11
MAX_SKIPPED = 0.05  # share of resamples an engine may have no rate on and still show an interval


def export() -> None:
    """A crop of every line of the layout, named by its region (``common.crop_path``)."""
    common.use_set(SET)
    n = 0
    for page in layout.pages():
        rec = layout.page_record(page)
        if page in EXCLUDED_PAGES or not rec["lines"]:
            continue
        render = None
        for line in rec["lines"]:
            path = common.crop_path(line["region"])
            if not path.exists():
                render = render or Image.open(storage.render_path(page)).convert("L")
                path.parent.mkdir(parents=True, exist_ok=True)
                crops.line_crop(render, line).save(path)
                n += 1
    print(f"{n} new crops in {common.CROPS_DIR}")


def _predictions() -> dict[str, dict[str, str]]:
    """The two OCR engines' readings, by line id (read through the layout)."""
    common.use_set(SET)
    cache: dict = {}
    preds = {e: common.by_id(common.load_predictions(e).get("lines", {}), cache) for e in ENGINES}
    if not all(preds.values()):
        raise SystemExit(f"Run both engines with --set {SET} first: {', '.join(ENGINES)}")
    return preds


def strata(preds: dict[str, dict[str, str]]) -> dict[str, str]:
    """Each line both engines read -> "agree" or "disagree" (after the scorer's normalization)."""
    keys = sorted(set(preds[ENGINES[0]]) & set(preds[ENGINES[1]]))
    return {k: "agree" if normalize(preds[ENGINES[0]][k]) == normalize(preds[ENGINES[1]][k])
            else "disagree" for k in keys}


def sample() -> None:
    by_key = strata(_predictions())
    keys = list(by_key)
    agree = [k for k in keys if by_key[k] == "agree"]
    disagree = [k for k in keys if by_key[k] == "disagree"]
    agree_pick = sorted(agree, key=lambda k: tr.rank(tr.SEED, k))[:AGREE_SAMPLE]
    disagree_pick = sorted(disagree, key=lambda k: tr.rank(tr.SEED, k))[:DISAGREE_SAMPLE]
    regions = {k: layout.region_of(k) for k in disagree_pick + agree_pick}
    picks = [{"region": regions[k], "id": k, "stratum": "disagree", "page": layout.page_of(k)}
             for k in disagree_pick]
    picks += [{"region": regions[k], "id": k, "stratum": "agree", "page": layout.page_of(k)}
              for k in agree_pick]
    rec = {"seed": tr.SEED, "engines": list(ENGINES),
           "population": {"agree": len(agree), "disagree": len(disagree)},
           "quotas": {"disagree": len(disagree_pick), "agree": len(agree_pick)},
           "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "picks": picks}
    tr.save_sample(rec, SET)
    path = tr.sample_path(SET)
    print(f"{len(keys)} lines: {len(agree)} agree, {len(disagree)} disagree "
          f"({100 * len(disagree) / len(keys):.1f}%). Sample: {len(picks)} lines "
          f"({len(disagree_pick)} disagreements + {len(agree_pick)} agreements) -> {path}")


def restrata() -> None:
    """Re-sort the drawn picks by the engines' current output, without drawing again.

    The sample was drawn mostly on baseline lines; after the review the engines re-read
    the lines whose shape changed, so some picks now fall in the other stratum, and the
    population (each stratum's weight) moves. Picks keep their regions and ids; only each
    pick's ``stratum`` and the ``population`` change. Idempotent: a second run changes
    nothing. A pick is read by its line id through the layout. Holds the ceiling set's
    transcription lock from reading the sample to saving it, so a pick typed or added
    meanwhile isn't overwritten.
    """
    by_key = strata(_predictions())
    with tr.locked(SET):
        _restrata(by_key)


def _restrata(by_key: dict[str, str]) -> None:
    smp = tr.load_sample(SET)
    unread = [p["id"] for p in smp["picks"] if p["id"] not in by_key]
    if unread:
        raise SystemExit(f"{len(unread)} picks have no reading from both engines "
                         f"(run them first): {', '.join(unread[:10])}")
    population = {s: sum(v == s for v in by_key.values()) for s in ("agree", "disagree")}
    moved = [(p, by_key[p["id"]]) for p in smp["picks"] if p["stratum"] != by_key[p["id"]]]
    if not moved and smp["population"] == population:
        print(f"unchanged: {len(smp['picks'])} picks, population {population}")
        return
    print(f"population {smp['population']} -> {population}")
    for p, now in moved:
        typed = " (typed)" if reference(p["id"]) is not None else ""
        print(f"  {p['id']}: {p['stratum']} -> {now}{typed}")
        p["stratum"] = now
    smp["population"] = population
    tr.save_sample(smp, SET)
    print(f"{len(moved)} of {len(smp['picks'])} picks changed stratum -> {tr.sample_path(SET)}")


def random_picks(smp: dict) -> list[dict]:
    """The sample's picks less the ``selected`` ones: picks typed because a rule chose
    them, not in the sample's random order. Leave those out of any estimate weighted back
    to the book, or they bias it toward the lines the rule chose. Matched by line id, which
    every pick and ``selected`` entry carries beside its region."""
    chosen = {s["id"] for s in smp.get("selected", [])}
    return [p for p in smp["picks"] if p["id"] not in chosen]


def reference(key: str) -> str | None:
    """The human transcription of ``key`` (a line id of the layout, or a region), or None
    if untyped, illegible or a bad crop."""
    rec = tr.effective_line(key, SET)
    return rec["text"] if rec and rec["status"] == "done" else None


def _resamples(typed: dict[str, tuple[str, str]], n: int) -> list[dict[str, list[str]]]:
    """``n`` paired-bootstrap resamples of the typed lines: each draws every stratum's
    typed lines again with replacement. Every engine is scored on the same resamples, so
    the intervals of two engines differ only by their readings, and they don't move when
    a predictions file is added or removed (the draw never sees the engines)."""
    rng = random.Random(SEED)
    by = {s: [k for k, (st, _) in typed.items() if st == s] for s in ("disagree", "agree")}
    return [{s: [rng.choice(ks) for _ in ks] if ks else [] for s, ks in by.items()}
            for _ in range(n)]


def score() -> None:
    preds = _predictions()
    no_reading: dict[str, dict[str, dict]] = {e: {} for e in preds}
    fallback: dict[str, dict[str, dict]] = {e: {} for e in preds}
    cache: dict = {}
    for path in sorted(common.PREDICTIONS_DIR.glob("*.json")):  # correctors etc. too
        name = path.stem
        if name not in preds:
            rec = json.loads(path.read_text(encoding="utf-8"))
            preds[name] = common.by_id(rec["lines"], cache)
            # Lines asked for and given no reading (image-only correctors): kept apart
            # from ``lines``, scored as wrong. A line not run at all is left out.
            no_reading[name] = common.by_id(rec.get("no_reading", {}), cache)
            # Lines of ``lines`` that hold the OCR in place of an answer (``correct.py``):
            # scored on the text they hold, and reported apart.
            fallback[name] = common.by_id(rec.get("fallback", {}), cache)
    out, n_rows = report(preds, tr.load_sample(SET), reference, no_reading, fallback)
    path = common.REPO_ROOT / "reports" / "phase11_ceiling.md"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[4:8 + n_rows]))
    print(f"\nreport: {path.relative_to(common.REPO_ROOT)}")


def report(preds: dict[str, dict[str, str]], smp: dict, reference,
           no_reading: dict[str, dict[str, dict]] | None = None,
           fallback: dict[str, dict[str, dict]] | None = None) -> tuple[list[str], int]:
    """The report's lines and its number of engine rows. ``preds``: engine -> {line id:
    text}, the two OCR engines first; ``smp``: the sample; ``reference(line id)``: the
    typed text or None; ``no_reading``: engine -> its ``no_reading`` section (lines asked
    for and given no reading), by line id; ``fallback``: engine -> its ``fallback`` section
    (lines of ``lines`` that hold the OCR in place of an answer, ``{"reason", "asked"}``),
    by line id. A fallback line is scored on the text it holds; coverage counts it apart
    from the answered lines, and a section lists the typed ones (written only when an
    engine has a fallback line). ``score`` reads the region-keyed files through
    the layout; the inputs are passed in so the region conversion's check
    (dev/ocr_eval/region_keys.py, ``check``) scores the same way."""
    no_reading = {e: (no_reading or {}).get(e, {}) for e in preds}
    fallback = {e: (fallback or {}).get(e, {}) for e in preds}
    pop = smp["population"]
    total = pop["agree"] + pop["disagree"]
    picked = {s: sum(p["stratum"] == s for p in smp["picks"]) for s in ("disagree", "agree")}
    typed = {p["id"]: (p["stratum"], reference(p["id"])) for p in random_picks(smp)}
    typed = {k: v for k, v in typed.items() if v[1] is not None}
    # A typed line whose OCR was dropped (its shape changed on verify) waits for a re-run
    # of the engines: it can't be compared with the engines' agreement yet.
    unpredicted = sorted(k for k in typed if not all(k in preds[e] for e in ENGINES))
    typed = {k: v for k, v in typed.items() if k not in unpredicted}

    def covers(engine: str, key: str) -> bool:
        return key in preds[engine] or key in no_reading[engine]

    @functools.cache
    def wrong(engine: str, key: str) -> bool:
        if key in no_reading[engine]:
            return True
        return edits(normalize(typed[key][1], spaces=False),
                     normalize(preds[engine][key], spaces=False)) > 0

    def rate(engine: str, keys_by_stratum: dict[str, list[str]]) -> float:
        """Weighted line error rate; NaN until every populated stratum has a typed line."""
        out = 0.0
        for stratum, ks in keys_by_stratum.items():
            if not ks:
                if pop[stratum]:
                    return float("nan")
                continue
            out += pop[stratum] / total * sum(wrong(engine, k) for k in ks) / len(ks)
        return out

    def pct(x: float) -> str:
        return "–" if x != x else f"{100 * x:.1f}%"

    def per(x: float) -> str:
        return "–" if x != x else "∞" if x == 0 else f"{1 / x:,.0f}"

    out = ["# Phase 11: ceiling of the Calfa engines, and LLM correction (provisional)", "",
           f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by "
           "`dev/ocr_eval/ceiling.py`. A line counts as wrong if any character differs after "
           "normalization (look-alike punctuation folded, spaces ignored), or if a corrector "
           "was asked for it and gave no reading. Rates are weighted back to the whole book "
           "from the two strata, each engine's on the typed lines it covers (a line it wasn't "
           "run on is left out: see coverage). The 95% intervals are a paired bootstrap: every "
           "engine is scored on the same resamples of the typed lines.", "",
           f"Book: {total} lines; the OCR engines disagree on {pop['disagree']} "
           f"({100 * pop['disagree'] / total:.1f}%). Typed so far: {sum(v[0] == 'disagree' for v in typed.values())} "
           f"of {picked['disagree']} sampled disagreements, "
           f"{sum(v[0] == 'agree' for v in typed.values())} of {picked['agree']} agreements"
           + (f"; {len(unpredicted)} more typed lines wait for the OCR engines to be re-run "
              f"(their shape changed on verify)" if unpredicted else "") + ".", "",
           "| engine | coverage (answered / typed) | wrong on disagree | wrong on agree | **error-free lines** | 95% interval | ≈ lines per error | broke (agreed & right → wrong) |",
           "|---|--:|--:|--:|--:|--:|--:|--:|"]
    resamples = _resamples(typed, BOOTSTRAP)
    rows, common_rows, notes = [], [], []
    full = [e for e in preds if all(covers(e, k) for k in typed)]
    for e in preds:
        keys = [k for k in typed if covers(e, k)]
        by = {s: [k for k in keys if typed[k][0] == s] for s in ("disagree", "agree")}
        r = rate(e, by)
        boots = [rate(e, {s: [k for k in ks if covers(e, k)] for s, ks in rs.items()})
                 for rs in resamples] if r == r else []
        # A resample with none of an engine's lines in a populated stratum gives no rate.
        # Leaving those out narrows the interval, so past MAX_SKIPPED it isn't shown.
        skipped = sum(b != b for b in boots)
        boots = sorted(b for b in boots if b == b)
        if skipped:
            notes.append(f"- `{e}`: {skipped} of {len(resamples)} resamples had none of its "
                         "lines in a stratum; " + ("its interval leaves them out."
                                                   if skipped <= MAX_SKIPPED * len(resamples)
                                                   else "too many to show an interval."))
        if skipped > MAX_SKIPPED * len(resamples):
            boots = []
        lo, hi = (boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]) if boots else (r, r)
        interval = f"{pct(1 - hi)}–{pct(1 - lo)}" if boots else "–"
        broke = sum(1 for k in by["agree"] if not wrong(ENGINES[0], k) and wrong(e, k))
        silent = sum(k in no_reading[e] for k in keys)
        kept = sum(k in fallback[e] for k in keys)
        coverage = (f"{len(keys) - silent - kept}/{len(typed)}"
                    + (f" + {kept} fallback" if kept else "")
                    + (f" + {silent} no reading" if silent else ""))
        cells = [f"{sum(wrong(e, k) for k in by['disagree'])}/{len(by['disagree'])}",
                 f"{sum(wrong(e, k) for k in by['agree'])}/{len(by['agree'])}", f"**{pct(1 - r)}**",
                 interval, per(r), f"{broke if e not in ENGINES else '–'}"]
        key = r if r == r else 9
        rows.append((key, f"| `{e}` | {coverage} | " + " | ".join(cells) + " |"))
        if e in full:  # every typed line: the same lines and resamples as every other row here
            common_rows.append((key, f"| `{e}` | " + " | ".join(cells) + " |"))
    out += [row for _, row in sorted(rows)]
    if notes:
        out += ["", *notes]
    partial = [e for e in preds if e not in full]
    out += ["", "## On the lines every engine covers", "",
            f"The {len(full)} engines that cover all {len(typed)} typed lines (answered, or asked "
            "and given no reading), each scored on those same lines, so the rows compare like "
            "with like. Left out: " + (", ".join(f"`{e}`" for e in partial) or "none") +
            " (run on part of the sample). The rows repeat those engines' rows above: an "
            "engine that covers every typed line is scored on the same lines and resamples "
            "there too.", "",
            "| engine | wrong on disagree | wrong on agree | **error-free lines** | 95% interval | ≈ lines per error | broke (agreed & right → wrong) |",
            "|---|--:|--:|--:|--:|--:|--:|"]
    out += [row for _, row in sorted(common_rows)]
    out += _fallback_section(preds, fallback, typed, wrong)
    out += ["", "## Agreed but wrong (both OCR engines made the same mistake)", ""]
    agreed = [k for k, (st, _) in typed.items() if st == "agree"]
    both = [k for k in agreed if wrong(ENGINES[0], k)]
    out += [f"- `{k}`: ref `{typed[k][1]}`, both `{preds[ENGINES[0]][k]}`" for k in both] or ["- none yet"]
    return out, len(rows)


def _fallback_section(preds: dict[str, dict[str, str]], fallback: dict[str, dict[str, dict]],
                      typed: dict[str, tuple[str, str]], wrong) -> list[str]:
    """The report's section on fallback lines (OCR kept in place of a corrector's answer),
    or nothing when no engine has one."""
    engines = [e for e in preds if fallback[e]]
    if not engines:
        return []
    out = ["", "## Fallback lines (the OCR kept in place of a corrector's answer)", "",
           "A corrector's answer that fails its checks (missing, echoed, shifted, swapped, or "
           "too far from the line's readings) leaves the line's OCR in its place "
           "(`dev/ocr_eval/correct.py`). Such a line is scored on the text it holds and counted "
           "apart from the answered lines in coverage.", "",
           "| engine | fallback lines | typed | wrong (typed) |", "|---|--:|--:|--:|"]
    for e in engines:
        ks = [k for k in typed if k in fallback[e]]
        out.append(f"| `{e}` | {len(fallback[e])} | {len(ks)} | {sum(wrong(e, k) for k in ks)} |")
    out.append("")
    for e in engines:
        for k in (k for k in typed if k in fallback[e]):
            entry = fallback[e][k]
            out.append(f"- `{e}` `{k}` ({entry.get('reason', '?')}, asked "
                       f"{entry.get('asked', 1)}): {'wrong' if wrong(e, k) else 'right'}, "
                       f"ref `{typed[k][1]}`, holds `{preds[e][k]}`")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = {"export": export, "sample": sample, "restrata": restrata, "score": score}
    ap.add_argument("step", choices=list(steps))
    steps[ap.parse_args().step]()


if __name__ == "__main__":
    main()
