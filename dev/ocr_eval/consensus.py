"""Consensus of correctors for the first pass (Phase 11, "Planned: corrector comparison for a
consensus first pass").

The first pass skips a line when every corrector in a set gives the same reading, compared
exactly after only the scorer's normalization (NFC, look-alike punctuation, spaces): a comma
against a period is a disagreement. A corrector with no reading for a line (``image-only``'s
``no_reading``) never agrees, so the line is reviewed.

The trio is picked by the rule fixed in advance: the best corrector from each maker, "best"
= most error-free typed lines with the ``՚ի`` rule (a line without a reading is not
error-free), ties to fewer broken lines (agreed and right in Tesseract, wrong after
correction), then to the cheaper run (``PRICE`` on the logged tokens per page). It is never picked by the consensus
numbers below, which on ~160 lines would fit the noise.

Measured on the typed ceiling lines, weighted back to the book by the sample's strata:
**coverage** (the book's share of lines skipped) and **residual** (the book's share skipped
*and* wrong, judged on the consensus text) with a one-sided 95% upper bound on that share
(Fay–Feuer, for a weighted sum of counts); and the **error rate among the skipped** typed
lines with a one-sided 95% Clopper–Pearson upper bound. Against the existing "likely
correct" bucket (engines agree and 3.1 Pro v4 left the line unchanged) and the trio's pairs.

    uv run python -m dev.ocr_eval.consensus     # writes reports/phase11_consensus.md

No engine or API calls.
"""

from __future__ import annotations

import json
import math
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import combinations

from .routing import BASELINE, PADDLE, SET, TESS, clopper_pearson_upper, page_of
from .score import edits, normalize

RULES = "+rules"
# Candidates per maker: predictions files before the `՚ի` rule (the rule's files are scored).
MAKERS = {
    "Google": ("corr-gemini-3.1-pro-v4", "corr-gemini-4-v4"),
    "Anthropic": ("corr-opus-5.5-v4", "corr-opus-5.5-v4-all", "corr-opus-5.5-image-only"),
    "OpenAI": ("corr-gpt-6.2-v4",),
}
# Listed price per MTok (in, out) for the tie-break on cost. `corr-gemini-4-v4` is Gemini 4
# argon (served as `gemini-4-argon`, stable): its standard price on Google's pricing page
# (2026-12-02), after the introductory $2 / $10 that ended 2026-11-30.
PRICE = {"corr-gemini-3.1-pro-v4": (2, 12), "corr-gemini-4-v4": (4, 20),
         "corr-opus-5.5-v4": (4, 20), "corr-opus-5.5-v4-all": (4, 20),
         "corr-opus-5.5-image-only": (4, 20),
         "corr-gpt-6.2-v4": (2, 10)}


def same(a: str, b: str) -> bool:
    """The consensus comparison: the scorer's normalization and nothing more."""
    return normalize(a, spaces=False) == normalize(b, spaces=False)


def _letters(s: str) -> str:
    s = normalize(s, spaces=False)
    return "".join(c for c in s if not unicodedata.category(c).startswith("P")).casefold()


def punct_case_only(a: str, b: str) -> bool:
    """``a`` and ``b`` differ, but only in punctuation or case."""
    return not same(a, b) and _letters(a) == _letters(b)


def veto(skipped: Mapping[str, str], other: Mapping[str, str]) -> dict[str, str]:
    """``skipped`` less the lines where ``other`` reads differently only in punctuation or
    case (the image-only veto, set down 2026-12-02 to be tested on lines typed after it)."""
    return {k: v for k, v in skipped.items()
            if not (k in other and punct_case_only(other[k], v))}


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


def unexplained_gaps(typed: Typed, preds: Mapping[str, str],
                     no_reading: Mapping[str, object]) -> list[str]:
    """Typed lines missing from ``preds`` that the run didn't record as ``no_reading``: a gap
    in the run's coverage, not a line the corrector declined to read."""
    return [k for k in typed.ref if k not in preds and k not in no_reading]


def run_cost(runs: Sequence[Mapping], price: tuple[float, float]) -> float:
    """Dollars per page over every logged run of one predictions file (``inf`` if none)."""
    pages = sum(r["pages"] for r in runs)
    if not pages:
        return math.inf
    return sum(r["in"] * price[0] + r["out"] * price[1] for r in runs) / 1e6 / pages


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
    residual_upper: float  # 95% upper bound on the residual (the book's share)

    @property
    def rate(self) -> float:
        """Error rate among the skipped typed lines (unweighted, the bound's estimate)."""
        return len(self.wrong) / self.skipped if self.skipped else 0.0


def _gamma_p(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x) (series, or continued fraction past a+1)."""
    if x <= 0:
        return 0.0
    log_front = a * math.log(x) - x - math.lgamma(a)
    if x < a + 1:
        term = total = 1 / a
        n = a
        while abs(term) > abs(total) * 1e-15:
            n += 1
            term *= x / n
            total += term
        return total * math.exp(log_front)
    b, c, d = x + 1 - a, 1e300, 1 / (x + 1 - a)
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return 1 - math.exp(log_front) * h


def _gamma_quantile(q: float, a: float) -> float:
    lo, hi = 0.0, max(1.0, a)
    while _gamma_p(a, hi) < q:
        hi *= 2
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _gamma_p(a, mid) < q else (lo, mid)
    return hi


def fay_feuer_upper(counts: Sequence[tuple[int, float]], alpha: float = 0.05) -> float:
    """One-sided upper limit of a weighted sum of counts ``sum(w * x)``, by the gamma method
    (Fay & Feuer 1997, Statistics in Medicine 16:791–801). ``counts``: (x, w) per stratum,
    with every stratum's weight, events or not. With equal weights it is the exact Poisson
    limit times the weight; for binomial counts it is conservative."""
    y = sum(w * x for x, w in counts)
    v = sum(w * w * x for x, w in counts)
    wm = max(w for _, w in counts)
    shape = (y + wm) ** 2 / (v + wm ** 2)
    return (v + wm ** 2) / (y + wm) * _gamma_quantile(1 - alpha, shape)


def measure(typed: Typed, skipped: Mapping[str, str]) -> Skip:
    """``skipped``: key -> the text the first pass would publish without review."""
    keys = [k for k in typed.ref if k in skipped]
    bad = [k for k in keys if typed.wrong(k, skipped[k])]
    # The residual sums, per stratum, (wrong and skipped lines) x (book weight per typed line).
    per_stratum = {s: (0, typed.weight[k]) for k, s in typed.stratum.items()}
    for k in bad:
        x, w = per_stratum[typed.stratum[k]]
        per_stratum[typed.stratum[k]] = (x + 1, w)
    return Skip(sum(typed.weight[k] for k in keys), sum(typed.weight[k] for k in bad),
                len(keys), bad, clopper_pearson_upper(len(bad), len(keys)),
                fay_feuer_upper(list(per_stratum.values())))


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


HEADER = ("| first pass skips | coverage | on pages | skipped typed | wrong among them | "
          "residual | 95% upper (residual) | error rate in skipped | 95% upper (rate) | "
          "wrong lines |")
RULE = "|---|--:|--:|--:|--:|--:|--:|--:|--:|---|"


def main() -> None:  # pragma: no cover - a report over the committed data
    from dev.line_review import transcribe as tr

    from . import common
    from .ceiling import random_picks, reference
    from .routing import reading_order, route_day_rows, route_hymn_tones, route_near_duplicates

    common.use_set(SET)

    def load(name: str) -> dict:
        return json.loads((common.PREDICTIONS_DIR / f"{name}.json").read_text(encoding="utf-8"))

    tess, paddle = load(TESS)["lines"], load(PADDLE)["lines"]
    names = [e for es in MAKERS.values() for e in es]
    raw = {e: load(e) for e in names}
    ruled = {e: load(e + RULES)["lines"] for e in names}
    smp = tr.load_sample(SET)
    refs = {p["id"]: (p["stratum"], reference(p["id"])) for p in random_picks(smp)}
    refs = {k: v for k, v in refs.items() if v[1] is not None and k in tess and k in paddle}
    typed = Typed.from_sample(refs, smp["population"])
    gaps = {e: g for e in names if (g := unexplained_gaps(typed, ruled[e], raw[e].get("no_reading", {})))}
    if gaps:
        raise SystemExit(f"typed lines missing from a run without a no_reading record: {gaps}")
    # The token log is local only (git-ignored, written by correct.py): without it the report
    # shows no tokens or cost, and a tie that reaches the cost step is left unresolved.
    usage_log = common.REPO_ROOT / "reports" / "phase11_correction_usage.json"
    usage = json.loads(usage_log.read_text(encoding="utf-8")) if usage_log.exists() else []

    scores = {e: score(typed, ruled[e], tess) for e in names}
    runs = {e: [r for r in usage if r["engine"] == e] for e in names}
    cost = {e: run_cost(runs[e], PRICE[e]) for e in names}
    picks = {m: pick({e: scores[e] for e in es}, cost) for m, es in MAKERS.items()}
    trio = [picks[m][0] for m in MAKERS]

    # The lines on the 103 corrected pages: every line any typed page holds.
    pages = {page_of(k) for k in typed.ref}
    page_keys = [k for k in paddle if page_of(k) in pages]

    def row(label: str, skipped: Mapping[str, str]) -> str:
        m = measure(typed, skipped)
        on_pages = sum(k in skipped for k in page_keys) / len(page_keys)
        return (f"| {label} | {100 * m.coverage:.1f}% | {100 * on_pages:.1f}% | {m.skipped} | "
                f"{len(m.wrong)} | {100 * m.residual:.2f}% | {100 * m.residual_upper:.1f}% | "
                f"{100 * m.rate:.2f}% | {100 * m.upper:.1f}% | "
                + (", ".join(f"`{k}`" for k in m.wrong) or "–") + " |")

    order = reading_order()
    paddle_r = load(PADDLE + RULES)["lines"]
    hymn_tones = route_hymn_tones(paddle)  # the tone codes read Paddle, as the v6 patterns do

    def unrouted(skipped: Mapping[str, str], text: Mapping[str, str]) -> dict[str, str]:
        """``skipped`` less the lines the adopted rules route, reading ``text`` (the text the
        first pass would publish: the corrector's on the corrected pages, Paddle's elsewhere)."""
        text = {**paddle_r, **text}
        routed = {**hymn_tones, **route_day_rows(text, order), **route_near_duplicates(text)}
        return {k: v for k, v in skipped.items() if k not in routed}

    base = baseline(page_keys, tess, paddle, raw[BASELINE]["lines"], ruled[BASELINE])
    trio_skip = consensus(page_keys, [ruled[e] for e in trio])
    # The Google pick's reading: the shared one where all three agree (``agreed`` keeps the
    # first member's), and where they disagree the line is reviewed anyway.
    trio_text = ruled[trio[0]]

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
           "| maker | corrector + rule | error-free | wrong | no reading | broke | run (in / out tokens) | cost per page | picked |",
           "|---|---|--:|--:|--:|--:|--:|--:|---|"]
    for m, es in MAKERS.items():
        for e in es:
            s = scores[e]
            rs = runs[e]
            tok = (f"{sum(r['in'] for r in rs) / 1e6:.2f}M / {sum(r['out'] for r in rs) / 1e6:.2f}M"
                   if rs else "–")
            per_page = f"${cost[e]:.3f}" if rs else "–"
            chosen = "**yes**" + (" (tie-break)" if picks[m][1] else "") if picks[m][0] == e else ""
            out.append(f"| {m} | `{e}{RULES}` | {100 * s.error_free:.1f}% | {s.wrong} | "
                       f"{s.no_reading} | {s.broke} | {tok} | {per_page} | {chosen} |")
    out += ["", ("Token totals sum every logged run of that predictions file (fills and "
                 "smoke tests included); cost per page is those tokens at the listed price "
                 "(`PRICE`) over the pages those runs corrected, the tie-break's cost."
                 if usage else "No token log (`reports/phase11_correction_usage.json` is "
                 "local only): no tokens or cost, and a tie on error-free share and broken "
                 "lines is left to the order in `MAKERS`."), "",
            "## Coverage and residual", "",
            "**Coverage** is the book's share of lines skipped (weighted typed lines); *on "
            f"pages* is the share of all {len(page_keys):,} lines on the {len(pages)} corrected "
            "pages skipped (unweighted, every line). **Residual** is the book's share skipped "
            "*and* wrong, with a one-sided 95% upper bound on that share (Fay–Feuer gamma "
            "method over the two strata). **Error rate in skipped** is the share of the "
            "skipped typed lines that are wrong (unweighted: a typed line's book weight differs "
            "by ~12% between the strata), with a one-sided 95% Clopper–Pearson upper bound.", "",
            HEADER, RULE,
            row("baseline: engines agree, 3.1 Pro v4 unchanged", base),
            row("**trio**: " + " + ".join(f"`{e}`" for e in trio), trio_skip)]
    for a, b in combinations(trio, 2):
        out.append(row(f"pair: `{a}` + `{b}`", consensus(page_keys, [ruled[a], ruled[b]])))
    out += [row("baseline + adopted routing rules", unrouted(base, ruled[BASELINE])),
            row("**trio + adopted routing rules**", unrouted(trio_skip, trio_text)),
            "", "The routing rules read the text each first pass would publish: 3.1 Pro v4 + "
            "the rule for the baseline; for the trio, its shared reading where all three "
            f"agree and `{trio[0]}`'s elsewhere; Paddle + the rule off the corrected pages. "
            "Hymn tone codes read Paddle."]
    others = [e for e in MAKERS["Anthropic"] if e not in trio]
    out += ["", "For information only (not a pick: the rule above chose the trio):", "",
            HEADER, RULE]
    for e in others:
        alt = [e if x in MAKERS["Anthropic"] else x for x in trio]
        out.append(row("trio with " + f"`{e}`", consensus(page_keys, [ruled[x] for x in alt])))
    out.append(row(f"all {len(names)} correctors", consensus(page_keys, [ruled[e] for e in names])))
    image_only = "corr-opus-5.5-image-only"
    vetoed = veto(trio_skip, ruled[image_only])
    out.append(row(f"trio, `{image_only}` vetoing on punctuation or case only", vetoed))
    gone = [k for k in typed.ref if k in trio_skip and k not in vetoed]
    caught = [k for k in gone if typed.wrong(k, trio_skip[k])]
    out += ["", f"The veto (set down 2026-12-02, after `p543.047` suggested it) sends to review "
            f"a skipped line where `{image_only}` reads it differently only in punctuation or "
            f"case. It routes {sum(k not in vetoed for k in trio_skip):,} of the "
            f"{len(trio_skip):,} lines the trio skips on the corrected pages, {len(gone)} of them "
            f"typed: {len(caught)} the trio has wrong ("
            + (", ".join(f"`{k}`" for k in caught) or "–")
            + f"), {len(gone) - len(caught)} it has right. Lines typed after 2026-12-02 test it."]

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
