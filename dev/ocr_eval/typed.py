"""The typed ceiling lines and what the first-pass measurements share (Phase 11).

A first pass publishes some lines without review (it *skips* them). On the typed ceiling
lines, weighted back to the book by the sample's strata, ``measure`` gives the book's share
skipped (coverage), the share skipped *and* wrong (residual) with a one-sided 95% upper
bound, and the error rate among the skipped typed lines with its Clopper–Pearson bound.
``baseline`` is the existing "likely correct" bucket. ``same`` is the one comparison of two
readings: the scorer's normalization, spaces dropped. Used by ``consensus`` and ``routing``.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .score import edits, normalize


def same(a: str, b: str) -> bool:
    """The one comparison of two readings: the scorer's normalization, spaces dropped."""
    return normalize(a, spaces=False) == normalize(b, spaces=False)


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


def baseline(keys, tess: Mapping[str, str], paddle: Mapping[str, str],
             corrected: Mapping[str, str], scored: Mapping[str, str]) -> dict[str, str]:
    """The "likely correct" bucket: engines agree and the corrector left the line as read
    (judged on its raw output; the published text is its ``՚ի``-rule version)."""
    return {k: scored[k] for k in keys if k in corrected and k in scored
            and same(tess[k], paddle[k]) and same(corrected[k], paddle[k])}


# --- statistics ------------------------------------------------------------------------------

def clopper_pearson_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """One-sided upper limit of a binomial proportion (k of n), by bisection."""
    if n == 0:
        return 1.0
    if k >= n:
        return 1.0

    def cdf(p: float) -> float:
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))

    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) > alpha else (lo, mid)
    return hi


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
