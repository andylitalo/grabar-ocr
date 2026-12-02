"""Tests for the typed ceiling lines and the shared first-pass measurements (dev.ocr_eval.typed)."""

from __future__ import annotations

import math

import pytest

from dev.ocr_eval import typed as t


@pytest.fixture
def typed() -> t.Typed:
    # 2 agree lines (book: 60 lines), 2 disagree (book: 40): weights .3 and .2 each
    refs = {"a1": ("agree", "Ա"), "a2": ("agree", "Բ"), "d1": ("disagree", "Գ"),
            "d2": ("disagree", "Դ")}
    return t.Typed.from_sample(refs, {"agree": 60, "disagree": 40})


def test_readings_compare_after_only_the_scorers_normalization():
    assert t.same("Բ. 11. Քանզի", "Բ . 11 . Քանզի")      # spaces
    assert t.same("ասա։", "ասա:") and t.same("'ի", "՚ի")  # look-alike punctuation
    assert not t.same("ասա,", "ասա.")                      # a comma against a period
    assert not t.same("Թագաւորեաց", "թագաւորեաց")          # case


def test_lines_are_weighted_back_to_the_book(typed):
    assert typed.weight == pytest.approx({"a1": .3, "a2": .3, "d1": .2, "d2": .2})


def test_coverage_residual_and_bound(typed):
    m = t.measure(typed, {"a1": "Ա", "a2": "wrong", "zz": "not typed"})
    assert m.coverage == pytest.approx(.6) and m.residual == pytest.approx(.3)
    assert (m.skipped, m.wrong) == (2, ["a2"])
    assert m.upper == pytest.approx(t.clopper_pearson_upper(1, 2))


def test_baseline_needs_engines_agreeing_and_the_corrector_unchanged():
    tess = {"k1": "Ա", "k2": "Բ", "k3": "Գ"}
    paddle = {"k1": "Ա", "k2": "Բ", "k3": "Գգ"}
    corrected = {"k1": "Ա", "k2": "Բբ", "k3": "Գ"}
    scored = {"k1": "՚Ա", "k2": "Բբ", "k3": "Գ"}
    assert t.baseline(["k1", "k2", "k3"], tess, paddle, corrected, scored) == {"k1": "՚Ա"}


def test_residual_bound_is_the_exact_poisson_limit_with_equal_weights():
    # Garwood one-sided 95% upper limits for 0 and 2 events: 2.9957, 6.2958
    assert t.fay_feuer_upper([(0, .01), (0, .01)]) == pytest.approx(.029957, rel=1e-4)
    assert t.fay_feuer_upper([(2, .01), (0, .01)]) == pytest.approx(.062958, rel=1e-4)
    # unequal weights: at least the bound with every weight at the smaller one
    assert t.fay_feuer_upper([(1, .01), (1, .02)]) > t.fay_feuer_upper([(2, .01), (0, .01)])


def test_measure_reports_the_rate_and_both_bounds(typed):
    m = t.measure(typed, {"a1": "Ա", "a2": "wrong", "d1": "Գ"})
    assert m.rate == pytest.approx(1 / 3)
    assert m.residual_upper == pytest.approx(t.fay_feuer_upper([(1, .3), (0, .2)]))
    assert m.residual_upper > m.residual


def test_clopper_pearson_upper():
    assert math.isclose(t.clopper_pearson_upper(0, 100), 1 - 0.05 ** (1 / 100), rel_tol=1e-6)
    assert t.clopper_pearson_upper(3, 3) == 1.0
    assert t.clopper_pearson_upper(0, 0) == 1.0
    assert 0.02 < t.clopper_pearson_upper(1, 100) < 0.05
