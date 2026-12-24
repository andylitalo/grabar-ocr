"""The audit plan's projections (docs/phase_11_ocr_comparison.md, "Projected bounds through
the whole review"), from the start of the review or from where it stands now.

``dev/ocr_eval/audit_plan.py`` prints the plan's tables from ``project``; the labeler's
accuracy panel (``labeler.accuracy``; Phase 12, "Accuracy panel", maintainer, 2026-12-08)
runs ``project_from`` on the live counts. Both rest on ``grabar_shared.bound``.

The figures use the decided rules (maintainer, 2026-12-04):

- every bound takes the lowest *c*<sub>L</sub> over all strata (``bound.c_lower_min``),
  at the catch rate's α per look;
- the effective share at a look is the look's share × (its due audit lines without a
  plant ÷ its due lines). A projection doesn't know the plant draws, so it takes the
  expected count: a due line carries a plant when it isn't typed blank (``BLANK_RATE``)
  and its stratum's plant draw hits (the plan's rates), so the share without a plant is
  1 − (1 − ``BLANK_RATE``) × the rate, averaged over the strata the group's lines are
  shown in. Finds on planted lines are real errors subtracted as fixes, but the
  projection doesn't count them, so its bounds are slightly high.

``project`` assumes a true catch rate of 90% in both strata (``CATCH``), the expected
finds and plant catches at each look rounded to whole lines, and the order of rounds in
``STEPS``. Plants per stratum are the plan's rate of the lines shown not typed blank; the
lines shown per stratum (``SHOWN``) were counted from the book's seed bundle. Stdlib only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from . import bound

GROUPS = ("consensus", "flagged")
# The share of package lines typed blank, which carry no plant: the labeler's config
# ``blank_rate`` (labeler_app/src/labeler/schema.sql; maintainer, 2026-12-04).
BLANK_RATE = 0.03
CATCH = 0.90  # the true catch rate the projections assume, in both strata
# The projections' scenarios: wrong lines left after pass B, (consensus, flagged). A's
# consensus count is the stage-0 point estimate (1.81% of 11,210).
SCENARIOS = {"A": (203, 10), "B": (56, 6), "C": (22, 3), "D": (10, 2)}
# What a plan's release bar may count (``release_bar.counted_on``): the exact text, or its
# letters only (``grabar_shared.text.letters``; the Ճաշոց's, maintainer, 2026-12-23).
COUNTED_ON = ("exact", "letters")


def stage0_left(n: Mapping[str, float], rate: Mapping[str, float]) -> dict[str, float]:
    """Each group's wrong lines left after pass B at a stage-0 ``rate``, for a book whose
    scenarios come from its own stage 0 (not the Տօնացոյց's, ``SCENARIOS``): a consensus
    line is wrong as it was read (no review before its audit), ``n × rate``; a flagged line
    is reviewed in pass A and pass B, each catching at ``CATCH``,
    ``n × rate × (1 − CATCH)²``."""
    return {"consensus": n["consensus"] * rate["consensus"],
            "flagged": n["flagged"] * rate["flagged"] * (1 - CATCH) ** 2}


def counts_letters(release_bar: object) -> bool:
    """Whether a plan's ``release_bar`` (None when it has none, as the Տօնացոյց's) counts
    letters only: the export and ``audit_plan`` then add the letters-only estimate."""
    return isinstance(release_bar, Mapping) and release_bar.get("counted_on") == "letters"
BARS = (0.01, 0.005, 0.001)  # the release bars, on the book's 95% bound
# Lines shown per stratum on pass A's pick screen, each group after `load`: counted from
# the seed bundle of the frozen pages (``dev.ocr_eval.audit_plan.count_strata``; the
# bundle built by labeler_app/seed/build.py from the frozen signals-trio with the
# book-wide `+rules` readings and the raw engines, options by
# ``labeler.readings.compose``). Pass B and the flagged audit show one text, so their
# lines are single. Recounted 2026-12-06, once an engine reading differing only by the `՚`
# of `՚ի` stopped adding an option (it was 7,233 / 3,977 consensus and 901 / 2,016
# flagged), and again once the fold upper-cased chapter numerals
# (`grabar_shared.text.chapter_numerals`; it was 8,079 / 3,131 and 952 / 1,965). Claims
# made before keep their strata.
SHOWN = {
    "flagged": {"single": 963, "multi": 1954},
    "consensus": {"single": 8118, "multi": 3092},
}
# The order of rounds the projections follow: (label, group, round index) with round
# index None for pass B. Pass A runs with consensus round 1 (its hidden audit lines).
STEPS: tuple[tuple[str, str, int | None], ...] = (
    ("pass A + round C1", "consensus", 0),
    ("C2", "consensus", 1),
    ("pass B", "flagged", None),
    ("F1", "flagged", 0),
    ("F2", "flagged", 1),
    ("C3", "consensus", 2),
    ("F3", "flagged", 2),
    ("C4", "consensus", 3),
    ("C5", "consensus", 4),
    ("C6", "consensus", 5),
    ("F4", "flagged", 3),
    ("F5", "flagged", 4),
)


def alpha_per_look(plan: Mapping) -> dict[str, float]:
    """α per look: each group's α over its rounds, and the catch rate's (``c``) over its
    looks."""
    out = {g: spec["alpha"] / len(spec["rounds"]) for g, spec in plan["groups"].items()}
    out["c"] = plan["catch_rate"]["alpha"] / plan["catch_rate"]["looks"]
    return out


def book_lines(plan: Mapping) -> int:
    return sum(plan["groups"][g]["n"] for g in GROUPS)


def planted_share(
    rates: Mapping[str, float], shown: Mapping[str, float], blank_rate: float = BLANK_RATE
) -> float:
    """The expected share of a look's due lines that carry a plant: a line not typed
    blank, at its stratum's rate, averaged over ``shown`` (lines per stratum)."""
    total = sum(shown.values())
    if not total:
        return 0.0
    return (1 - blank_rate) * sum(rates[s] * n for s, n in shown.items()) / total


def audit_shown(group: str, shown: Mapping[str, Mapping[str, float]] = SHOWN,
                plan: Mapping | None = None) -> dict[str, float]:
    """The strata a group's audit lines are shown in: the consensus audit on pass A's pick
    screen (``shown``), the flagged audit as one text (single)."""
    if group == "consensus":
        return dict(shown["consensus"])
    n = plan["groups"]["flagged"]["n"] if plan is not None else sum(shown["flagged"].values())
    return {"single": n, "multi": 0}


def planted_shares(plan: Mapping, shown: Mapping[str, Mapping[str, float]] = SHOWN,
                   rates: Mapping[str, float] | None = None) -> dict[str, float]:
    """``planted_share`` of each group's audit lines, at the plan's plant rates (or
    ``rates``)."""
    rates = rates or plan["plants"]["rates"]
    return {g: planted_share(rates, audit_shown(g, shown, plan)) for g in GROUPS}


def left(wrong: float, f_eff: float, c_low: float, alpha: float,
         catch: float = CATCH) -> tuple[int, int]:
    """(expected finds, bound on wrong lines left) for ``wrong`` lines in a group audited
    at effective share ``f_eff``: finds = ``wrong`` × ``f_eff`` × ``catch``, rounded."""
    k = round(wrong * f_eff * catch)
    return k, bound.wrong_left_upper(k, f_eff, c_low, alpha, k)


@dataclass(frozen=True)
class Stage:
    """One step of ``STEPS``: lines shown per stratum on the round's own audit lines
    (``audit``) and on other lines (``other``: pass A's or pass B's flagged lines), and
    lines checked in it (the group's *N* × share, rounded, for an audit round)."""

    label: str
    group: str
    round: int | None
    audit: dict[str, float]
    other: dict[str, float]
    checked: int


def stages(plan: Mapping, shown: Mapping[str, Mapping[str, float]] = SHOWN) -> list[Stage]:
    """The steps of ``STEPS`` with the lines each shows."""
    rounds = {g: plan["groups"][g]["rounds"] for g in GROUPS}
    n = {g: plan["groups"][g]["n"] for g in GROUPS}
    none = dict.fromkeys(bound.STRATA, 0.0)
    out = []
    for label, g, i in STEPS:
        if i is None:  # pass B: every flagged line, one text
            out.append(Stage(label, g, i, dict(none), {**none, "single": n[g]}, n[g]))
            continue
        prev = rounds[g][i - 1] if i else 0.0
        per = audit_shown(g, shown, plan)
        total = sum(per.values())
        scale = n[g] / total * (rounds[g][i] - prev) if total else 0.0
        audit = {**none, **{s: v * scale for s, v in per.items()}}
        checked = round(n[g] * rounds[g][i]) - round(n[g] * prev)
        other = dict(none)
        if label.startswith("pass A"):  # pass A's flagged lines, with round 1
            other = {**none, **shown["flagged"]}
            checked += n["flagged"]
        else:
            label = f"{label} ({rounds[g][i]:.0%})"
        out.append(Stage(label, g, i, audit, other, checked))
    return out


@dataclass(frozen=True)
class Step:
    label: str
    checked: int  # lines checked so far
    plants: dict[str, int]  # plants so far, per stratum
    c_low: dict[str, float]  # each stratum's c_L at this step
    bounds: dict[str, dict[str, int | None]]  # scenario -> group -> bound (None: no look yet)


def project(plan: Mapping, shown: Mapping[str, Mapping[str, float]] = SHOWN,
            rates: Mapping[str, float] | None = None,
            planted: Mapping[str, float] | None = None,
            scenarios: Mapping[str, tuple[int, int]] = SCENARIOS,
            catch: float = CATCH, blank_rate: float = BLANK_RATE) -> list[Step]:
    """"Projected bounds through the whole review": at each step of ``STEPS``, the plants
    and *c*<sub>L</sub> per stratum, and each scenario's bounds. A group's bound is taken at
    its own looks, with the lowest *c*<sub>L</sub> at that look, and stands until its next.
    ``rates``: plant rates (default the plan's); ``planted``: each group's share of due
    lines with a plant (default the expected one, ``planted_shares``)."""
    rates = rates or plan["plants"]["rates"]
    planted = planted if planted is not None else planted_shares(plan, shown, rates)
    alpha = alpha_per_look(plan)
    cum = {s: 0.0 for s in bound.STRATA}
    checked = 0
    held: dict[str, dict[str, int | None]] = {sc: {g: None for g in GROUPS} for sc in scenarios}
    out = []
    for st in stages(plan, shown):
        g, i = st.group, st.round
        checked += st.checked
        for s in bound.STRATA:
            cum[s] += st.audit[s] + st.other[s]
        plants = {s: round(cum[s] * (1 - blank_rate) * rates[s]) for s in bound.STRATA}
        c_low = {s: bound.c_lower(round(catch * plants[s]), plants[s], alpha["c"])
                 for s in bound.STRATA}
        if i is not None:
            f_eff = plan["groups"][g]["rounds"][i] * (1 - planted[g])
            low = bound.c_lower_min(
                {s: (round(catch * plants[s]), plants[s]) for s in bound.STRATA}, alpha["c"])
            for sc, wrong in scenarios.items():
                held[sc][g] = left(wrong[GROUPS.index(g)], f_eff, low, alpha[g], catch)[1]
        out.append(Step(st.label, checked, plants, c_low,
                        {sc: dict(b) for sc, b in held.items()}))
    return out


def bar_passed(total: int | None, lines: int) -> float | None:
    """The strictest release bar the book's bound passes (bound ≤ bar × lines)."""
    if total is None:
        return None
    return next((b for b in sorted(BARS) if total <= b * lines), None)


# ------------------------------------------------------------------ from where it stands


@dataclass(frozen=True)
class Live:
    """Where the review stands, and what ``project_from`` assumes from here on.

    ``done``: lines checked so far in each step of ``STEPS``, by its label; a step whose
    look is complete counts all its audit lines (its planned count), so only its other
    lines (pass A's flagged lines, with round 1) can be left. ``plants``:
    stratum → (caught, plants) scored so far. ``looks``: each group's complete looks
    (its rounds, counted from the first). ``held``: each group's bound at its last
    complete look (None: none yet). ``wrong``: the true wrong lines assumed, for
    ``consensus`` in the group before its audit fixed any, for ``flagged`` those left
    after pass B (the plan's scenarios). ``catch``: the true catch rate per stratum.
    ``counted``: per stratum, the share of the plants still to come that the catch rate
    counts (None: all of them). A bound counted on letters counts only the plants that
    change letters, so its future plants are the plant rate × that share; the planted
    share of an audit round (``planted_shares``) is every plant's still."""

    done: Mapping[str, int]
    plants: Mapping[str, tuple[int, int]]
    looks: Mapping[str, int]
    held: Mapping[str, int | None]
    wrong: Mapping[str, float]
    catch: Mapping[str, float]
    counted: Mapping[str, float] | None = None


@dataclass(frozen=True)
class Ahead:
    """One step of ``STEPS`` ahead: the lines still to check from now through it, each
    group's projected bound after it, and the book's (None while a group has none)."""

    label: str
    lines: int
    bounds: dict[str, int | None]
    book: int | None


def project_from(plan: Mapping, live: Live, shown: Mapping[str, Mapping[str, float]] = SHOWN,
                 rates: Mapping[str, float] | None = None,
                 blank_rate: float = BLANK_RATE) -> list[Ahead]:
    """``project`` from where the review stands: the steps of ``STEPS``, each with the
    lines still to check in it (its lines less ``live.done``), the plants they add at the plan's rates (caught at ``live.catch``) on top
    of those scored, and at each look still to come the group's bound for
    ``live.wrong`` (``left``, at the catch rate of the strata its audit lines are shown
    in); a look at which a stratum has no plants, or none caught (*c*<sub>L</sub> None or
    0), has no bound, as the labeler's export takes none there. A look already complete keeps
    its bound (``live.held``). From the start (nothing
    done, no plants, ``wrong`` a scenario, ``catch`` ``CATCH``) it gives ``project``'s
    bounds for that scenario."""
    rates = rates or plan["plants"]["rates"]
    planted = planted_shares(plan, shown, rates)
    alpha = alpha_per_look(plan)
    future = dict.fromkeys(bound.STRATA, 0.0)
    held = {g: live.held.get(g) for g in GROUPS}
    lines = 0
    out = []
    for (key, g, i), st in zip(STEPS, stages(plan, shown)):
        past = i is not None and i < live.looks.get(g, 0)
        todo = max(0, st.checked - live.done.get(key, 0))
        share_left = todo / st.checked if st.checked else 0.0
        lines += todo
        for s in bound.STRATA:
            future[s] += (st.audit[s] + st.other[s]) * share_left
        if i is not None and not past:
            share = live.counted or dict.fromkeys(bound.STRATA, 1.0)
            new = {s: round(future[s] * (1 - blank_rate) * rates[s] * share[s])
                   for s in bound.STRATA}
            counts = {
                s: (live.plants[s][0] + round(live.catch[s] * new[s]), live.plants[s][1] + new[s])
                for s in bound.STRATA
            }
            low = bound.c_lower_min(counts, alpha["c"])
            if not low:  # a stratum with no plants, or none caught: no bound at this look
                held[g] = None
            else:
                per = audit_shown(g, shown, plan)
                weight = sum(per.values())
                catch = (sum(live.catch[s] * n for s, n in per.items()) / weight if weight
                         else live.catch["single"])
                f_eff = plan["groups"][g]["rounds"][i] * (1 - planted[g])
                held[g] = left(live.wrong[g], f_eff, low, alpha[g], catch)[1]
        book = None if None in held.values() else sum(held.values())
        out.append(Ahead(key, lines, dict(held), book))
    return out


def lines_to_bars(ahead: list[Ahead], now: int | None, lines: int) -> list[dict]:
    """For each release bar, loosest first: the first step at which the book's projected
    bound passes it (``now`` when the book's bound at its last looks, ``now``, already
    does) and the lines still to check through it; ``at_step`` and ``lines`` None when no
    step of the plan does (a second audit cycle would be needed)."""
    out = []
    for b in sorted(BARS, reverse=True):
        if now is not None and now <= b * lines:
            out.append({"bar": b, "at_step": "now", "lines": 0})
            continue
        hit = next((a for a in ahead if a.book is not None and a.book <= b * lines), None)
        out.append({"bar": b, "at_step": hit and hit.label, "lines": hit and hit.lines})
    return out
