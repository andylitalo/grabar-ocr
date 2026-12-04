"""The audit bound and point estimates (grabar_shared.bound)."""

from __future__ import annotations

import math

import pytest
from grabar_shared import bound
from grabar_shared.stats import clopper_pearson_lower


def _cdf(k: int, n: int, p: float) -> float:
    return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))


def _brute(k: int, f: float, c: float, alpha: float) -> int:
    d = k
    while _cdf(k, d + 1, f * c) > alpha:
        d += 1
    return d


@pytest.mark.parametrize("k", [0, 1, 3, 12])
@pytest.mark.parametrize(
    "f, c, alpha", [(0.10, 0.629, 0.0042), (0.35, 0.8, 0.025), (1.0, 0.9, 0.05)]
)
def test_d_upper_is_the_largest_d_the_test_keeps(k: int, f: float, c: float, alpha: float) -> None:
    assert bound.d_upper(k, f, c, alpha) == _brute(k, f, c, alpha)


def test_d_upper_with_nothing_found_is_the_closed_form() -> None:
    # Phase 11, "The bound": ⌊ln α / ln(1 − f·c_L)⌋
    assert bound.d_upper(0, 0.10, 0.629, 0.0042) == math.floor(
        math.log(0.0042) / math.log(1 - 0.0629)
    )
    assert bound.d_upper(0, 0.10, 0.629, 0.0042) == 84


def test_d_upper_refuses_nonsense() -> None:
    with pytest.raises(ValueError):
        bound.d_upper(0, 0.1, 0.0, 0.05)  # c_L = 0: no bound
    with pytest.raises(ValueError):
        bound.d_upper(-1, 0.1, 0.8, 0.05)
    assert bound.d_upper(5, 1.0, 1.0, 0.05) == 5  # every error caught


def test_wrong_left_subtracts_every_confirmed_find() -> None:
    d = bound.d_upper(3, 0.2, 0.8, 0.01)
    assert bound.wrong_left_upper(3, 0.2, 0.8, 0.01, found=10) == d - 10
    assert bound.wrong_left_upper(0, 1.0, 1.0, 0.01, found=4) == 0


def test_the_group_uses_the_lowest_strata_limit() -> None:
    strata = {"single": (36, 40), "multi": (27, 30)}
    lows = {s: clopper_pearson_lower(k, n, 0.0009) for s, (k, n) in strata.items()}
    assert bound.c_lower_min(strata, 0.0009) == min(lows.values()) == lows["multi"]
    assert bound.c_lower(0, 0, 0.05) is None
    # a stratum with no plants can't vouch for its lines
    assert bound.c_lower_min({"single": (36, 40), "multi": (0, 0)}, 0.0009) is None
    # every bound takes the minimum over all strata: some only, or others, are refused
    for wrong in ({"single": (36, 40)}, {**strata, "none": (1, 1)}, {"a": (1, 1), "b": (1, 1)}):
        with pytest.raises(ValueError, match="strata"):
            bound.c_lower_min(wrong, 0.0009)


def test_point_estimates_use_each_strata_c_and_the_pooled_one_for_none() -> None:
    hats = bound.c_hats({"single": (9, 10), "multi": (4, 5)})
    assert hats == {"single": 0.9, "multi": 0.8, "none": 13 / 15}
    got = bound.audit_point({"single": 2, "multi": 1, "none": 1}, 0.1, hats, found=5)
    assert got == pytest.approx(2 / 0.09 + 1 / 0.08 + 1 / (0.1 * 13 / 15) - 5)
    assert bound.audit_point({"single": 0}, 0.1, hats, found=3) == 0.0  # not below 0
    assert bound.audit_point({"single": 1}, 0.1, {"single": None}, found=0) is None
    assert bound.flagged_point({"single": 9, "multi": 4}, hats, broken=2) == pytest.approx(
        9 * 0.1 / 0.9 + 4 * 0.2 / 0.8 + 2
    )
