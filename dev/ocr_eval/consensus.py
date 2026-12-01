"""Consensus of correctors for the first pass (Phase 11, "Planned: corrector comparison for a
consensus first pass").

The first pass skips a line when every corrector in a set gives the same reading, compared
exactly after only the scorer's normalization (NFC, look-alike punctuation, spaces): a comma
against a period is a disagreement. A corrector with no reading for a line (``image-only``'s
``no_reading``) never agrees, so the line is reviewed.

The trio is picked by the rule fixed in advance: the best corrector from each maker, "best"
= most error-free typed lines with the ``՚ի`` rule (a line without a reading is not
error-free), ties to fewer broken lines (agreed and right in Tesseract, wrong after
correction), then to the cheaper run (``PRICE``). It is never picked by the consensus
numbers below, which on ~160 lines would fit the noise.

Measured on the typed ceiling lines, weighted back to the book by the sample's strata:
**coverage** (the book's share of lines skipped), **residual** (the book's share skipped
*and* wrong, judged on the consensus text), with a one-sided 95% Clopper–Pearson upper bound
on the error rate among the skipped typed lines; against the existing "likely correct"
bucket (engines agree and 3.1 Pro v4 left the line unchanged) and the trio's pairs.

    uv run python -m dev.ocr_eval.consensus     # writes reports/phase11_consensus.md

No engine or API calls.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import combinations

from .routing import _page, clopper_pearson_upper
from .score import edits, normalize

SET = "ceiling"
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
RULES = "+rules"
# Candidates per maker: predictions files before the `՚ի` rule (the rule's files are scored).
MAKERS = {
    "Google": ("corr-gemini-3.1-pro-v4", "corr-gemini-4-v4"),
    "Anthropic": ("corr-opus-5.5-v4-all", "corr-opus-5.5-image-only"),
    "OpenAI": ("corr-gpt-6.2-v4",),
}
# Listed price per MTok (in, out) for the tie-break on cost; argon's is the low end of
# Google's range on 2026-11-23 (Phase 11, "Planned: corrector comparison").
PRICE = {"corr-gemini-3.1-pro-v4": (2, 12), "corr-gemini-4-v4": (2, 10),
         "corr-opus-5.5-v4-all": (4, 20), "corr-opus-5.5-image-only": (4, 20),
         "corr-gpt-6.2-v4": (2, 10)}
BASELINE = "corr-gemini-3.1-pro-v4"  # "likely correct": engines agree, this left it unchanged


def same(a: str, b: str) -> bool:
    """The consensus comparison: the scorer's normalization and nothing more."""
    return normalize(a, spaces=False) == normalize(b, spaces=False)


def agreed(key: str, members: Sequence[Mapping[str, str]]) -> str | None:
    """The members' shared reading of ``key``, or None if any has none or any differs."""
    texts = [m.get(key) for m in members]
    if any(t is None for t in texts):
        return None
    return texts[0] if all(same(texts[0], t) for t in texts[1:]) else None


@dataclass(frozen=True)
class Typed:
    """The typed ceiling lines: reference text and book weight per key."""
    ref: Mapping[str, str]
    stratum: Mapping[str, str]
    weight: Mapping[str, float]

    @classmethod
    def from_sample(cls, refs: Mapping[str, tuple[str, str]],
                    population: Mapping[str, int]) -> Typed:
        """``refs``: key -> (stratum, text); ``population``: lines per stratum in the book."""
        total = sum(population.values())
        n = Counter(s for s, _ in refs.values())
        return cls(ref={k: t for k, (_, t) in refs.items()},
                   stratum={k: s for k, (s, _) in refs.items()},
                   weight={k: population[s] / total / n[s] for k, (s, _) in refs.items()})

    def wrong(self, key: str, text: str | None) -> bool:
        return text is None or edits(normalize(self.ref[key], spaces=False),
                                     normalize(text, spaces=False)) > 0


@dataclass(frozen=True)
class Score:
    error_free: float  # weighted share of typed lines right (no reading = not right)
    wrong: int
    no_reading: int
    broke: int


def score(typed: Typed, preds: Mapping[str, str], tess: Mapping[str, str]) -> Score:
    keys = list(typed.ref)
    bad = [k for k in keys if typed.wrong(k, preds.get(k))]
    broke = sum(1 for k in keys if typed.stratum[k] == "agree" and k in preds
                and not typed.wrong(k, tess[k]) and typed.wrong(k, preds[k]))
    return Score(1 - sum(typed.weight[k] for k in bad), len(bad),
                 sum(k not in preds for k in keys), broke)


def pick(scores: Mapping[str, Score], cost: Mapping[str, float]) -> tuple[str, bool]:
    """The best of one maker's candidates by the fixed rule, and whether it won only on a
    tie-break (equal error-free share)."""
    ranked = sorted(scores, key=lambda e: (-round(scores[e].error_free, 9), scores[e].broke,
                                           cost[e]))
    tied = len(ranked) > 1 and round(scores[ranked[0]].error_free, 9) == round(
        scores[ranked[1]].error_free, 9)
    return ranked[0], tied


@dataclass(frozen=True)
class Skip:
    coverage: float      # weighted share of the book skipped
    residual: float      # weighted share skipped and wrong
    skipped: int         # typed lines skipped
    wrong: list[str]     # typed lines skipped and wrong
    upper: float         # 95% upper bound on the error rate among skipped lines


def measure(typed: Typed, skipped: Mapping[str, str]) -> Skip:
    """``skipped``: key -> the text the first pass would publish without review."""
    keys = [k for k in typed.ref if k in skipped]
    bad = [k for k in keys if typed.wrong(k, skipped[k])]
    return Skip(sum(typed.weight[k] for k in keys), sum(typed.weight[k] for k in bad),
                len(keys), bad, clopper_pearson_upper(len(bad), len(keys)))


def consensus(keys, members: Sequence[Mapping[str, str]]) -> dict[str, str]:
    out = {}
    for k in keys:
        t = agreed(k, members)
        if t is not None:
            out[k] = t
    return out


def baseline(keys, tess: Mapping[str, str], paddle: Mapping[str, str],
             corrected: Mapping[str, str], scored: Mapping[str, str]) -> dict[str, str]:
    """The "likely correct" bucket: engines agree and the corrector left the line as read
    (judged on its raw output; the published text is its ``՚ի``-rule version)."""
    return {k: scored[k] for k in keys if k in corrected and k in scored
            and same(tess[k], paddle[k]) and same(corrected[k], paddle[k])}


def main() -> None:  # pragma: no cover - a report over the committed data
    from dev.line_review import transcribe as tr

    from . import common
    from .ceiling import reference
    from .routing import reading_order, route_day_rows, route_hymn_tones, route_near_duplicates

    common.use_set(SET)

    def load(name: str) -> dict:
        return json.loads((common.PREDICTIONS_DIR / f"{name}.json").read_text(encoding="utf-8"))

    tess, paddle = (load(e)["lines"] for e in ENGINES)
    names = [e for es in MAKERS.values() for e in es]
    raw = {e: load(e) for e in names}
    ruled = {e: load(e + RULES)["lines"] for e in names}
    smp = tr.load_sample(SET)
    refs = {p["id"]: (p["stratum"], reference(p["id"])) for p in smp["picks"]}
    refs = {k: v for k, v in refs.items() if v[1] is not None and k in tess and k in paddle}
    typed = Typed.from_sample(refs, smp["population"])
    usage = json.loads((common.REPO_ROOT / "reports" / "phase11_correction_usage.json")
                       .read_text(encoding="utf-8"))

    scores = {e: score(typed, ruled[e], tess) for e in names}
    cost = {e: PRICE[e][0] for e in names}  # equal token use assumed; ties are reported
    picks = {m: pick({e: scores[e] for e in es}, cost) for m, es in MAKERS.items()}
    trio = [picks[m][0] for m in MAKERS]

    # The lines on the 103 corrected pages: every line any typed page holds.
    pages = {_page(k) for k in typed.ref}
    page_keys = [k for k in paddle if _page(k) in pages]

    def row(label: str, skipped: Mapping[str, str]) -> str:
        m = measure(typed, skipped)
        on_pages = sum(k in skipped for k in page_keys) / len(page_keys)
        return (f"| {label} | {100 * m.coverage:.1f}% | {100 * on_pages:.1f}% | {m.skipped} | "
                f"{len(m.wrong)} | {100 * m.residual:.2f}% | {100 * m.upper:.1f}% | "
                + (", ".join(f"`{k}`" for k in m.wrong) or "–") + " |")

    order = reading_order()
    paddle_r = load(ENGINES[1] + RULES)["lines"]
    standin = {**paddle_r, **ruled[BASELINE]}
    routed = {**route_hymn_tones(paddle), **route_day_rows(standin, order),
              **route_near_duplicates(standin)}

    def unrouted(skipped: Mapping[str, str]) -> dict[str, str]:
        return {k: v for k, v in skipped.items() if k not in routed}

    base = baseline(page_keys, tess, paddle, raw[BASELINE]["lines"], ruled[BASELINE])
    trio_skip = consensus(page_keys, [ruled[e] for e in trio])

    n_agree = sum(s == "agree" for s in typed.stratum.values())
    out = ["# Phase 11: corrector comparison and consensus", "",
           f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by "
           "`uv run python -m dev.ocr_eval.consensus`. Plan and findings: "
           "`docs/phase_11_ocr_comparison.md`, \"Planned: corrector comparison for a consensus "
           "first pass\".", "",
           f"Typed ceiling lines: {len(typed.ref)} ({n_agree} agree, "
           f"{len(typed.ref) - n_agree} disagree stratum), weighted back to the book by the "
           "strata. Every corrector is scored with the `՚ի` rule. A line a corrector gave no "
           "reading for counts as not error-free and never agrees.", "",
           "## Correctors, and the trio by the rule fixed in advance", "",
           "| maker | corrector + rule | error-free | wrong | no reading | broke | run (in / out tokens) | picked |",
           "|---|---|--:|--:|--:|--:|--:|---|"]
    for m, es in MAKERS.items():
        for e in es:
            s = scores[e]
            runs = [r for r in usage if r["engine"] == e]
            tok = (f"{sum(r['in'] for r in runs) / 1e6:.2f}M / {sum(r['out'] for r in runs) / 1e6:.2f}M"
                   if runs else "–")
            chosen = "**yes**" + (" (tie-break)" if picks[m][1] else "") if picks[m][0] == e else ""
            out.append(f"| {m} | `{e}{RULES}` | {100 * s.error_free:.1f}% | {s.wrong} | "
                       f"{s.no_reading} | {s.broke} | {tok} | {chosen} |")
    out += ["", "Token totals sum every logged run of that predictions file (fills and "
            "smoke tests included).", "",
            "## Coverage and residual", "",
            "**Coverage** is the book's share of lines skipped (weighted typed lines); *on "
            f"pages* is the share of all {len(page_keys):,} lines on the {len(pages)} corrected "
            "pages skipped (unweighted, every line). **Residual** is the book's share skipped "
            "*and* wrong; the upper bound is one-sided 95% Clopper–Pearson on the error rate "
            "among the skipped typed lines.", "",
            "| first pass skips | coverage | on pages | skipped typed | wrong among them | residual | 95% upper (rate in skipped) | wrong lines |",
            "|---|--:|--:|--:|--:|--:|--:|---|",
            row("baseline: engines agree, 3.1 Pro v4 unchanged", base),
            row("**trio**: " + " + ".join(f"`{e}`" for e in trio), trio_skip)]
    for a, b in combinations(trio, 2):
        out.append(row(f"pair: `{a}` + `{b}`", consensus(page_keys, [ruled[a], ruled[b]])))
    out += [row("baseline + adopted routing rules", unrouted(base)),
            row("**trio + adopted routing rules**", unrouted(trio_skip))]
    others = [e for e in MAKERS["Anthropic"] if e not in trio]
    out += ["", "For information only (not a pick: the rule above chose the trio):", "",
            "| first pass skips | coverage | on pages | skipped typed | wrong among them | residual | 95% upper (rate in skipped) | wrong lines |",
            "|---|--:|--:|--:|--:|--:|--:|---|"]
    for e in others:
        alt = [e if x in MAKERS["Anthropic"] else x for x in trio]
        out.append(row("trio with " + f"`{e}`", consensus(page_keys, [ruled[x] for x in alt])))
    out.append(row("all five correctors", consensus(page_keys, [ruled[e] for e in names])))

    wrong_any = sorted({k for e in trio for k in typed.ref if typed.wrong(k, ruled[e].get(k))})
    out += ["", "## The trio's wrong lines", "",
            "Every typed line at least one trio member gets wrong; *skipped* marks the ones "
            "all three agree on (the residual).", ""]
    for k in wrong_any:
        out.append(f"- `{k}` ({typed.stratum[k]}){' **skipped**' if k in trio_skip else ''}: "
                   f"typed `{typed.ref[k]}`; " + "; ".join(
                       f"{e.removeprefix('corr-')} `{ruled[e].get(k, '(no reading)')}`" for e in trio))
    path = common.REPO_ROOT / "reports" / "phase11_consensus.md"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))
    print(f"\nreport: {path.relative_to(common.REPO_ROOT)}")


if __name__ == "__main__":  # pragma: no cover
    main()
