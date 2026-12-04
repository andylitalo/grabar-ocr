"""Exact binomial limits (Phase 11, "Catch rate": *c*<sub>L</sub> is the one-sided
Clopper–Pearson lower limit of caught ÷ placed). Stdlib only, so the labeler and the
scoring share one implementation."""

from __future__ import annotations

import math


def _log_pmf(i: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 0.0 if i == 0 else -math.inf
    if p >= 1.0:
        return 0.0 if i == n else -math.inf
    return (math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
            + i * math.log(p) + (n - i) * math.log1p(-p))


def _cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p)."""
    return min(1.0, sum(math.exp(_log_pmf(i, n, p)) for i in range(k + 1)))


def _bisect(f, lo: float, hi: float) -> float:
    """The root of a decreasing ``f`` on [lo, hi], to about 1e-15."""
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def clopper_pearson_upper(k: int, n: int, alpha: float) -> float:
    """One-sided upper limit of a binomial proportion (``k`` of ``n``) at level ``alpha``:
    the p at which P(X <= k) = alpha."""
    _check(k, n, alpha)
    if k >= n:
        return 1.0
    return _bisect(lambda p: _cdf(k, n, p) - alpha, k / n, 1.0)


def clopper_pearson_lower(k: int, n: int, alpha: float) -> float:
    """One-sided lower limit of a binomial proportion (``k`` of ``n``) at level ``alpha``:
    the p at which P(X >= k) = alpha. 0 when k is 0."""
    _check(k, n, alpha)
    if k == 0:
        return 0.0
    return 1.0 - clopper_pearson_upper(n - k, n, alpha)


def _check(k: int, n: int, alpha: float) -> None:
    if not (0 <= k <= n) or n < 1:
        raise ValueError(f"need 0 <= k <= n and n >= 1, got k={k}, n={n}")
    if not 0 < alpha < 1:
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
