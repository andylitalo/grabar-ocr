"""The audit plan's projections, from the start and from where the review stands
(grabar_shared.projection)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from grabar_shared import bound
from grabar_shared import projection as pj

PLAN = json.loads(
    (Path(__file__).resolve().parents[2] / "data/audit/review-2026-cycle1.json").read_text()
)
LINES = pj.book_lines(PLAN)  # 14,127


def _start(scenario: str, **change) -> pj.Live:
    c, f = pj.SCENARIOS[scenario]
    live = {
        "done": {},
        "plants": dict.fromkeys(bound.STRATA, (0, 0)),
        "looks": {},
        "held": {},
        "wrong": {"consensus": c, "flagged": f},
        "catch": dict.fromkeys(bound.STRATA, pj.CATCH),
    }
    return pj.Live(**{**live, **change})


@pytest.mark.parametrize("scenario", sorted(pj.SCENARIOS))
def test_from_the_start_it_gives_the_plans_projection(scenario: str) -> None:
    steps = pj.project(PLAN)
    ahead = pj.project_from(PLAN, _start(scenario))
    assert [a.lines for a in ahead] == [s.checked for s in steps]
    assert [a.bounds for a in ahead] == [s.bounds[scenario] for s in steps]


def test_lines_to_each_bar_from_the_start_match_phase_11() -> None:
    """Phase 11, "Projected bounds through the whole review": where each bar is first
    passed, in lines checked."""
    got = {
        sc: {
            r["bar"]: (r["at_step"], r["lines"])
            for r in pj.lines_to_bars(pj.project_from(PLAN, _start(sc)), None, LINES)
        }
        for sc in pj.SCENARIOS
    }
    assert got["A"] == {0.01: ("C6", 18502), 0.005: (None, None), 0.001: (None, None)}
    assert got["B"] == {0.01: ("C3", 10486), 0.005: ("C6", 18502), 0.001: (None, None)}
    assert got["C"] == {0.01: ("F2", 8805), 0.005: ("F3", 11215), 0.001: (None, None)}
    assert got["D"] == {0.01: ("F1", 8368), 0.005: ("C3", 10486), 0.001: ("F5", 19961)}


def test_lines_already_checked_and_complete_looks_are_not_counted_again() -> None:
    first = pj.project_from(PLAN, _start("B"))
    # half of pass A and round 1 checked: the rest of it is still to do
    half = first[0].lines // 2
    ahead = pj.project_from(PLAN, _start("B", done={"pass A + round C1": half}))
    assert ahead[0].lines == first[0].lines - half
    assert [a.lines for a in ahead[1:]] == [a.lines - half for a in first[1:]]
    # round 1's look complete, with its bound held: its audit lines all count as done,
    # the bound is kept, and pass A's flagged lines not yet reviewed are still to do
    audit = round(PLAN["groups"]["consensus"]["n"] * 0.10)
    flagged_left = 500
    done = pj.project_from(PLAN, _start(
        "B", looks={"consensus": 1}, held={"consensus": 150},
        done={"pass A + round C1": first[0].lines - flagged_left}))
    assert first[0].lines == audit + PLAN["groups"]["flagged"]["n"]
    assert done[0].lines == flagged_left and done[0].bounds["consensus"] == 150
    assert done[1].bounds["consensus"] != 150  # C2 is projected


def test_a_bar_the_book_already_passes_needs_no_more_lines() -> None:
    rows = pj.lines_to_bars(pj.project_from(PLAN, _start("A")), 100, LINES)
    assert rows[0] == {"bar": 0.01, "at_step": "now", "lines": 0}
    assert rows[1]["at_step"] is None  # A never reaches 0.5% from here


def test_the_plants_already_scored_set_the_catch_rates_limit() -> None:
    """Few plants caught of many lowers c_L, so the projected bounds rise."""
    plenty = pj.project_from(PLAN, _start("B"))
    poor = pj.project_from(PLAN, _start("B", plants={"single": (10, 20), "multi": (10, 20)}))
    assert poor[0].bounds["consensus"] > plenty[0].bounds["consensus"]


def test_no_projection_while_a_stratum_has_no_plants() -> None:
    no_multi = {**PLAN, "plants": {"rates": {"single": 0.04, "multi": 0.0}, "changes": []}}
    ahead = pj.project_from(no_multi, _start("B"), rates=no_multi["plants"]["rates"])
    assert ahead[0].bounds["consensus"] is None and ahead[0].book is None


def test_a_look_with_no_plant_caught_has_no_bound_and_later_looks_do() -> None:
    """Round C1 checked, its plants all missed (single 0 of 2, multi 0 of 1): c_L is 0 at
    C1's look, which has no bound; later looks add plants caught at ``CATCH``, so theirs
    have a c_L above 0 and a bound."""
    first = pj.STEPS[0][0]
    done = {first: pj.stages(PLAN)[0].checked}
    live = _start("B", done=done, plants={"single": (0, 2), "multi": (0, 1)})
    ahead = pj.project_from(PLAN, live)
    assert ahead[0].label == first and ahead[0].lines == 0
    assert ahead[0].bounds["consensus"] is None and ahead[0].book is None
    later = [a for a in ahead[1:] if a.bounds["consensus"] is not None]
    assert later and later[0].bounds["consensus"] > 0
    assert any(a.book is not None for a in ahead)


def test_a_bound_counted_on_letters_adds_only_the_plants_it_counts() -> None:
    """``counted``: the share of future plants the catch rate counts (a letters bound
    counts the letter-changing ones). All of them is the default; fewer plants give a
    lower c_L at each look in expectation (the rounding of the caught count aside), so no
    bound is tighter. The planted share stays every
    plant's."""
    start = _start("A")
    assert pj.project_from(PLAN, start) == pj.project_from(
        PLAN, _start("A", counted=dict.fromkeys(bound.STRATA, 1.0)))
    every = pj.project_from(PLAN, start)
    fewer = pj.project_from(PLAN, _start("A", counted={"single": 0.5, "multi": 0.5}))
    assert [a.lines for a in fewer] == [a.lines for a in every]
    pairs = [(f.bounds[g], e.bounds[g]) for f, e in zip(fewer, every) for g in pj.GROUPS
             if e.bounds[g] is not None]
    assert all(f is not None and f >= e for f, e in pairs)
    assert any(f > e for f, e in pairs)
