"""Tests for the corrector consensus (dev.ocr_eval.consensus)."""

from __future__ import annotations

import pytest

from dev.ocr_eval import consensus as c


def test_consensus_compares_after_only_the_scorers_normalization():
    assert c.same("Բ. 11. Քանզի", "Բ . 11 . Քանզի")      # spaces
    assert c.same("ասա։", "ասա:") and c.same("'ի", "՚ի")  # look-alike punctuation
    assert not c.same("ասա,", "ասա.")                      # a comma against a period
    assert not c.same("Թագաւորեաց", "թագաւորեաց")          # case


def test_a_member_without_a_reading_never_agrees():
    a, b = {"k1": "Ա", "k2": "Բ"}, {"k1": "Ա"}
    assert c.agreed("k1", [a, b]) == "Ա"
    assert c.agreed("k2", [a, b]) is None
    assert c.consensus(["k1", "k2"], [a, b]) == {"k1": "Ա"}


@pytest.fixture
def typed() -> c.Typed:
    # 2 agree lines (book: 60 lines), 2 disagree (book: 40): weights .3 and .2 each
    refs = {"a1": ("agree", "Ա"), "a2": ("agree", "Բ"), "d1": ("disagree", "Գ"),
            "d2": ("disagree", "Դ")}
    return c.Typed.from_sample(refs, {"agree": 60, "disagree": 40})


def test_lines_are_weighted_back_to_the_book(typed):
    assert typed.weight == pytest.approx({"a1": .3, "a2": .3, "d1": .2, "d2": .2})


def test_no_reading_is_not_error_free_and_broke_counts_agreed_right_lines(typed):
    tess = {"a1": "Ա", "a2": "Բ", "d1": "x", "d2": "Դ"}
    s = c.score(typed, {"a1": "Ա", "a2": "Բբ", "d1": "Գ"}, tess)  # d2 no reading
    assert (s.wrong, s.no_reading, s.broke) == (2, 1, 1)
    assert s.error_free == pytest.approx(1 - .3 - .2)


def test_pick_follows_error_free_then_broke_then_cost():
    s = c.Score
    assert c.pick({"x": s(.9, 1, 0, 0), "y": s(.95, 1, 0, 3)}, {"x": 1, "y": 9}) == ("y", False)
    assert c.pick({"x": s(.9, 1, 0, 2), "y": s(.9, 1, 0, 0)}, {"x": 1, "y": 9}) == ("y", True)
    assert c.pick({"x": s(.9, 1, 0, 0), "y": s(.9, 1, 0, 0)}, {"x": 9, "y": 1}) == ("y", True)
    assert c.pick({"x": s(.9, 1, 0, 0)}, {"x": 1}) == ("x", False)


def test_coverage_residual_and_bound(typed):
    m = c.measure(typed, {"a1": "Ա", "a2": "wrong", "zz": "not typed"})
    assert m.coverage == pytest.approx(.6) and m.residual == pytest.approx(.3)
    assert (m.skipped, m.wrong) == (2, ["a2"])
    assert m.upper == pytest.approx(c.clopper_pearson_upper(1, 2))


def test_baseline_needs_engines_agreeing_and_the_corrector_unchanged():
    tess = {"k1": "Ա", "k2": "Բ", "k3": "Գ"}
    paddle = {"k1": "Ա", "k2": "Բ", "k3": "Գգ"}
    corrected = {"k1": "Ա", "k2": "Բբ", "k3": "Գ"}
    scored = {"k1": "՚Ա", "k2": "Բբ", "k3": "Գ"}
    assert c.baseline(["k1", "k2", "k3"], tess, paddle, corrected, scored) == {"k1": "՚Ա"}


def test_a_missing_line_must_be_a_recorded_no_reading(typed):
    preds = {"a1": "Ա", "a2": "Բ"}
    assert c.unexplained_gaps(typed, preds, {"d1": {"reason": "too_far"}}) == ["d2"]
    assert c.unexplained_gaps(typed, preds, {"d1": {}, "d2": {}}) == []


def test_run_cost_is_dollars_per_page_over_every_logged_run():
    runs = [{"in": 1_000_000, "out": 100_000, "pages": 10}, {"in": 0, "out": 0, "pages": 0},
            {"in": 1_000_000, "out": 100_000, "pages": 10}]
    assert c.run_cost(runs, (2, 10)) == pytest.approx((2 * 2 + 0.2 * 10) / 20)
    assert c.run_cost([], (2, 10)) == float("inf")


def test_residual_bound_is_the_exact_poisson_limit_with_equal_weights():
    # Garwood one-sided 95% upper limits for 0 and 2 events: 2.9957, 6.2958
    assert c.fay_feuer_upper([(0, .01), (0, .01)]) == pytest.approx(.029957, rel=1e-4)
    assert c.fay_feuer_upper([(2, .01), (0, .01)]) == pytest.approx(.062958, rel=1e-4)
    # unequal weights: at least the bound with every weight at the smaller one
    assert c.fay_feuer_upper([(1, .01), (1, .02)]) > c.fay_feuer_upper([(2, .01), (0, .01)])


def test_measure_reports_the_rate_and_both_bounds(typed):
    m = c.measure(typed, {"a1": "Ա", "a2": "wrong", "d1": "Գ"})
    assert m.rate == pytest.approx(1 / 3)
    assert m.residual_upper == pytest.approx(c.fay_feuer_upper([(1, .3), (0, .2)]))
    assert m.residual_upper > m.residual


def test_veto_routes_only_punctuation_or_case_differences():
    skipped = {"k1": "ասա, Եւ", "k2": "ասա", "k3": "Ասա", "k4": "ասա"}
    other = {"k1": "ասա. Եւ", "k2": "ասէ", "k3": "ասա"}  # k4: no reading
    assert c.punct_case_only("ասա, Եւ", "ասա. եւ") and not c.punct_case_only("ասա", "ասա")
    assert c.veto(skipped, other) == {"k2": "ասա", "k4": "ասա"}
