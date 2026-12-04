"""The audit's bound and point estimates (docs/phase_11_ocr_comparison.md, "The model
behind the bound", "Catch rate *c*" and "Published estimate"), with the catch rate per
stratum (maintainer, 2026-12-04; Phase 12, "Audit: gold lines and plants").

A stratum is what a reviewer was shown on the line: ``single`` (one option), ``multi``
(several), or ``none`` (an empty box: a blank-typed line, or one with no reading).

- **Every bound** uses the same catch-rate limit, for both groups: the lowest over all
  strata (``single``, ``multi``) of their one-sided Clopper–Pearson lower limits, each at
  the existing α_c. That needs no α split: every audit line's own catch rate is at least
  the lowest stratum's, and that stratum's limit fails with probability at most α_c.
  ``none`` has no plants and is covered by that minimum.
- **The point estimates** use each stratum's own ĉ; finds on ``none`` lines use the
  pooled ĉ (a blank line is credited with the prefilled lines' *c*, Phase 11).

Plain numbers in, plain numbers out, so the labeler's export and
``dev/ocr_eval/audit_plan.py`` share them. Stdlib only.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from .stats import clopper_pearson_lower

STRATA = ("single", "multi")  # the strata plants are measured on
NONE = "none"  # lines shown with no options: their finds use the pooled ĉ


def c_lower(caught: int, plants: int, alpha: float) -> float | None:
    """One stratum's *c*<sub>L</sub>: the one-sided Clopper–Pearson lower limit of
    ``caught`` of ``plants`` at ``alpha``; None with no plants."""
    return clopper_pearson_lower(caught, plants, alpha) if plants else None


def c_lower_min(strata: Mapping[str, tuple[int, int]], alpha: float) -> float | None:
    """The *c*<sub>L</sub> every bound uses, for both groups: the lowest over all strata
    (``single``, ``multi``) of their limits, from ``{stratum: (caught, plants)}``, which
    must name exactly those strata (ValueError otherwise: a bound over some strata only
    would claim a limit the others don't vouch for). ``none`` has no plants and is
    covered by that minimum. None while a stratum has no plants."""
    if set(strata) != set(STRATA):
        raise ValueError(f"need the strata {STRATA} exactly, got {sorted(strata)}")
    limits = [c_lower(*strata[s], alpha) for s in STRATA]
    if None in limits:
        return None
    return min(limits)


def c_hats(strata: Mapping[str, tuple[int, int]]) -> dict[str, float | None]:
    """Each stratum's ĉ = caught ÷ plants (None with no plants), and ``none``'s: the
    pooled ĉ over every stratum."""
    out: dict[str, float | None] = {s: (k / n if n else None) for s, (k, n) in strata.items()}
    caught = sum(k for k, _ in strata.values())
    plants = sum(n for _, n in strata.values())
    out[NONE] = caught / plants if plants else None
    return out


def _cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p), 0 < p < 1."""
    total = 0.0
    for i in range(k + 1):
        total += math.exp(
            math.lgamma(n + 1)
            - math.lgamma(i + 1)
            - math.lgamma(n - i + 1)
            + i * math.log(p)
            + (n - i) * math.log1p(-p)
        )
    return min(1.0, total)


def d_upper(k: int, f: float, c_low: float, alpha: float) -> int:
    """*D*<sub>U</sub>: the largest number of wrong lines *D* in a group with
    P(Binomial(*D*, *f*·*c*<sub>L</sub>) ≤ ``k``) > ``alpha``, for ``k`` found on audit
    lines at share ``f``. For ``k`` = 0 that is ⌊ln α / ln(1 − *f*·*c*<sub>L</sub>)⌋."""
    if k < 0 or not 0 < alpha < 1:
        raise ValueError(f"need k >= 0 and 0 < alpha < 1, got k={k}, alpha={alpha}")
    p = f * c_low
    if not 0 < p <= 1:
        raise ValueError(f"need 0 < f·c_L <= 1, got f={f}, c_L={c_low}")
    if p == 1:
        return k
    if k == 0:
        return math.floor(math.log(alpha) / math.log1p(-p))
    lo, hi = k, max(2 * k, k + 1)  # _cdf(k, lo) = 1 > alpha; find hi with _cdf <= alpha
    while _cdf(k, hi, p) > alpha:
        lo, hi = hi, 2 * hi
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if _cdf(k, mid, p) > alpha else (lo, mid)
    return lo


def wrong_left_upper(k: int, f: float, c_low: float, alpha: float, found: int) -> int:
    """The bound on wrong lines left in the group: *D*<sub>U</sub> less every confirmed
    error found in it (audit finds, fixes outside the audit), not below 0."""
    return max(0, d_upper(k, f, c_low, alpha) - found)


def audit_point(
    k: Mapping[str, int], f: float, c_hat: Mapping[str, float | None], found: int
) -> float | None:
    """Point estimate of wrong lines left in an audited group: Σ_s k_s ÷ (*f*·ĉ_s), less
    every confirmed error found in it, not below 0. ``k``: audit finds per stratum;
    ``c_hat``: ``c_hats``. None when a stratum with finds has no ĉ (or ĉ = 0)."""
    total = 0.0
    for s, n in k.items():
        if not n:
            continue
        c = c_hat.get(s)
        if not c:
            return None
        total += n / (f * c)
    return max(0.0, total - found)


def flagged_point(
    found: Mapping[str, int], c_hat: Mapping[str, float | None], broken: int
) -> float | None:
    """Point estimate of wrong lines left in reviewed flagged lines before their audit
    (Phase 12, "Line statuses and certainty"): Σ_s found_s × (1 − ĉ_s) ÷ ĉ_s + lines
    broken. None when a stratum with finds has no ĉ (or ĉ = 0)."""
    total = float(broken)
    for s, n in found.items():
        if not n:
            continue
        c = c_hat.get(s)
        if not c:
            return None
        total += n * (1 - c) / c
    return total
