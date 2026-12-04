"""Exact binomial limits (grabar_shared.stats)."""

from __future__ import annotations

import pytest

from grabar_shared.stats import clopper_pearson_lower, clopper_pearson_upper


@pytest.mark.parametrize("k, n", [(0, 10), (3, 10), (9, 10), (10, 10), (77, 86), (230, 260)])
def test_the_upper_limit_matches_the_scorings(k, n) -> None:
    from dev.ocr_eval.typed import clopper_pearson_upper as scoring

    assert clopper_pearson_upper(k, n, 0.05) == pytest.approx(scoring(k, n, 0.05), abs=1e-9)


def test_known_values() -> None:
    # 0 of n: the "rule of three" region; the exact one-sided 95% limit is 1 - 0.05**(1/n)
    assert clopper_pearson_upper(0, 30, 0.05) == pytest.approx(1 - 0.05 ** (1 / 30))
    # n of n: the lower limit is 0.05**(1/n)
    assert clopper_pearson_lower(30, 30, 0.05) == pytest.approx(0.05 ** (1 / 30))
    assert clopper_pearson_lower(0, 30, 0.05) == 0.0


def test_the_lower_limit_is_the_upper_mirrored() -> None:
    for k in range(0, 21):
        assert clopper_pearson_lower(k, 20, 0.1) == pytest.approx(
            1 - clopper_pearson_upper(20 - k, 20, 0.1), abs=1e-12)
    lo = clopper_pearson_lower(77, 86, 0.05)  # Phase 11: ~86 plants at 90% gives ~0.76-0.83
    assert 0.80 < lo < 77 / 86


def test_bad_inputs_are_refused() -> None:
    for args in ((5, 3, 0.05), (1, 0, 0.05), (1, 3, 0.0), (1, 3, 1.0)):
        with pytest.raises(ValueError):
            clopper_pearson_lower(*args)
