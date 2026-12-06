"""The audit plan's check and projections (docs/phase_11_ocr_comparison.md, "Fixed at the
book-wide run", "What the rounds buy" and "Projected bounds through the whole review").

**The check.** ``data/audit/review-2026-cycle1.json`` (hand-written) holds the inputs fixed
before any *u* is drawn. ``problems`` checks them: the format; the freeze it pins (path
and sha256); each group's size, round shares (rising, ending at 100%) and α; the catch
rate's α, its looks (one per round of every group) and its strata
(``grabar_shared.bound.STRATA``); ``bound_uses`` exactly ``"lowest over all strata"``, the
rule the labeler's export implements; the α split adding up to the plan's α; the plant
rates; and the stage-0 estimates.

**The figures** use the decided rules (maintainer, 2026-12-04):

- every bound takes the lowest *c*<sub>L</sub> over all strata (``bound.c_lower_min``),
  at the catch rate's α per look;
- the effective share at a look is the look's share × (its due audit lines without a
  plant ÷ its due lines), as the export counts it (``labeler.export``, "Seed and
  export"). A projection doesn't know the plant draws, so it takes the expected count:
  a due line carries a plant when it isn't typed blank (``BLANK_RATE``) and its
  stratum's plant draw hits (the plan's rates), so the share without a plant is
  1 − (1 − ``BLANK_RATE``) × the rate, averaged over the strata the group's lines are
  shown in. Finds on planted lines are real errors subtracted as fixes, but the
  projection doesn't count them, so its bounds are slightly high.

The projections assume a true catch rate of 90% in both strata (``CATCH``), the expected
finds and plant catches at each look rounded to whole lines, and the order of rounds in
``STEPS``. Plants per stratum are 4% of the lines shown not typed blank; the lines shown
per stratum (``SHOWN``) were counted from the book's seed bundle (``--bundle`` recounts
them). ``--simulate`` draws the finds and plant catches instead.

    uv run python -m dev.ocr_eval.audit_plan                  # check, then the tables
    uv run python -m dev.ocr_eval.audit_plan --simulate 2000  # and the simulated bars
    uv run python -m dev.ocr_eval.audit_plan --bundle DIR     # strata from a seed bundle
    uv run python -m dev.ocr_eval.audit_plan --stage0 --bundle DIR  # the stage-0 estimates

A seed bundle is ``labeler_app/seed/build.py``'s output for the frozen pages. Free and
local: nothing here reads the audit seed or calls an API.

**The stage-0 estimates** (maintainer, 2026-12-04): each group's share of wrong prefills
before any review, from the frozen book-wide run. On the typed ceiling lines (the
sample's random picks), each line's group after ``load`` and the prefill the labeler
shows (``labeler.cli.group`` and ``stored_text`` over the bundle) are scored against the
answers (``ceiling.reference``, through ``tr.transcriptions_dir()``: the private
checkout), with the ``՚ի``-rule comparison of ``typed.Typed.wrong``. The rate is unweighted,
with a one-sided 95% Clopper–Pearson upper bound. ``--stage0`` prints aggregate counts
only, never a line id or text: a typed line's group stays private.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import zlib
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from grabar_shared import bound
from grabar_shared.stats import clopper_pearson_upper

from . import common

PLAN = common.REPO_ROOT / "data" / "audit" / "review-2026-cycle1.json"
FORMAT, VERSION = "grabar-ocr audit plan", 1
# The catch-rate rule the labeler's export implements (labeler.export.BOUND_USES).
BOUND_USES = "lowest over all strata"
GROUPS = ("consensus", "flagged")
# The share of package lines typed blank, which carry no plant: the labeler's config
# ``blank_rate`` (labeler_app/src/labeler/schema.sql; maintainer, 2026-12-04).
BLANK_RATE = 0.03
CATCH = 0.90  # the true catch rate the projections assume, in both strata
C_TABLE = 0.82  # the c_L of "What the rounds buy"
# "What the rounds buy": the wrong lines its last column expects (consensus: the plan's
# stage-0 point estimate, 1.81% of 11,210; flagged: after pass B).
EXPECTED_WRONG = {"consensus": 203, "flagged": 10}
# The projections' scenarios: wrong lines left after pass B, (consensus, flagged). A's
# consensus count is the stage-0 point estimate, as in EXPECTED_WRONG.
SCENARIOS = {"A": (203, 10), "B": (56, 6), "C": (22, 3), "D": (10, 2)}
BARS = (0.01, 0.005, 0.001)  # the release bars, on the book's 95% bound
# Lines shown per stratum on pass A's pick screen, each group after `load`: counted from
# the seed bundle of the frozen pages (``count_strata``; the bundle built by
# labeler_app/seed/build.py from the frozen signals-trio with the book-wide `+rules`
# readings and the raw engines, options by ``labeler.readings.compose``). Pass B and the
# flagged audit show one text, so their lines are single. Recounted 2026-12-06, once an
# engine reading differing only by the `՚` of `՚ի` stopped adding an option (it was
# 7,233 / 3,977 consensus and 901 / 2,016 flagged), and again once the fold upper-cased
# chapter numerals (`grabar_shared.text.chapter_numerals`; it was 8,079 / 3,131 and
# 952 / 1,965). Claims made before keep their strata.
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


class PlanError(ValueError):
    """The audit plan fails its check."""


# ------------------------------------------------------------------ the plan and its check


def read(path: Path = PLAN) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=0, abs_tol=1e-12)


def _rate(x: object) -> bool:
    return isinstance(x, (int, float)) and 0 < x < 1


def problems(plan: Mapping, repo: Path = common.REPO_ROOT) -> list[str]:
    """What is wrong with ``plan`` (module docstring); empty when it passes."""
    out: list[str] = []
    if plan.get("format") != FORMAT or plan.get("version") != VERSION:
        return [f"not a {FORMAT} v{VERSION}"]
    freeze = plan.get("freeze") or {}
    path = repo / str(freeze.get("path", ""))
    if not freeze.get("path") or not path.is_file():
        out.append(f"freeze: no file at {freeze.get('path')}")
    elif hashlib.sha256(path.read_bytes()).hexdigest() != freeze.get("sha256"):
        out.append(f"freeze: {freeze['path']} doesn't match its sha256")
    groups = plan.get("groups") or {}
    if set(groups) != set(GROUPS):
        return out + [f"groups: need {GROUPS}, got {sorted(groups)}"]
    for g in GROUPS:
        spec = groups[g]
        rounds = spec.get("rounds") or []
        if not rounds or any(not 0 < f <= 1 for f in rounds):
            out.append(f"{g}: round shares must be in (0, 1]")
        elif any(b <= a for a, b in zip(rounds, rounds[1:])) or rounds[-1] != 1:
            out.append(f"{g}: round shares must rise and end at 1.0")
        stretch = spec.get("stretch", [])
        if stretch and list(rounds[-len(stretch) :]) != list(stretch):
            out.append(f"{g}: the stretch rounds must be the last rounds")
        if not _rate(spec.get("alpha")):
            out.append(f"{g}: alpha must be in (0, 1)")
        if not all(isinstance(spec.get(k), int) and spec[k] > 0 for k in ("n", "n_frozen")):
            out.append(f"{g}: n and n_frozen must be positive whole numbers")
    if not out:
        n = {g: groups[g]["n"] for g in GROUPS}
        frozen = {g: groups[g]["n_frozen"] for g in GROUPS}
        if sum(n.values()) != sum(frozen.values()):
            out.append("groups: load moves lines between the groups, it doesn't add any")
        if n["consensus"] > frozen["consensus"]:
            out.append("groups: load only moves consensus lines to flagged")
    cr = plan.get("catch_rate") or {}
    if cr.get("bound_uses") != BOUND_USES:
        out.append(f"catch_rate.bound_uses: must be exactly {BOUND_USES!r}")
    if tuple(cr.get("strata") or ()) != bound.STRATA:
        out.append(f"catch_rate.strata: must be {list(bound.STRATA)}")
    if not _rate(cr.get("alpha")):
        out.append("catch_rate.alpha must be in (0, 1)")
    if not out:
        looks = sum(len(groups[g]["rounds"]) for g in GROUPS)
        if cr.get("looks") != looks:
            out.append(f"catch_rate.looks: {cr.get('looks')}, but the groups have {looks} rounds")
        total = sum(groups[g]["alpha"] for g in GROUPS) + cr["alpha"]
        if not _rate(plan.get("alpha")) or not _close(total, plan["alpha"]):
            out.append(f"alpha: the groups' and the catch rate's add up to {total}, not "
                       f"{plan.get('alpha')}")
    plants = plan.get("plants") or {}
    rates = plants.get("rates") or {}
    if set(rates) != set(bound.STRATA) or not all(_rate(r) for r in rates.values()):
        out.append(f"plants.rates: one rate in (0, 1) for each of {list(bound.STRATA)}")
    for i, ch in enumerate(plants.get("changes", [])):
        if not {"date", "rates", "reason"} <= set(ch):
            out.append(f"plants.changes[{i}]: needs date, rates and reason")
    stage0 = plan.get("stage0") or {}
    if set(stage0) != set(GROUPS):
        out.append(f"stage0: need {GROUPS}")
    for g, s in stage0.items():
        if s is None:
            continue
        rate, upper = s.get("wrong_rate"), s.get("upper95")
        if not (isinstance(rate, (int, float)) and isinstance(upper, (int, float))
                and 0 <= rate <= upper <= 1 and s.get("source")):
            out.append(f"stage0.{g}: needs 0 <= wrong_rate <= upper95 <= 1 and a source")
    return out


def load(path: Path = PLAN, repo: Path = common.REPO_ROOT) -> dict:
    """The plan at ``path``, checked (``PlanError`` listing its problems)."""
    plan = read(path)
    bad = problems(plan, repo)
    if bad:
        raise PlanError(f"{path}: " + "; ".join(bad))
    return plan


def alpha_per_look(plan: Mapping) -> dict[str, float]:
    """α per look: each group's α over its rounds, and the catch rate's (``c``) over its
    looks."""
    out = {g: spec["alpha"] / len(spec["rounds"]) for g, spec in plan["groups"].items()}
    out["c"] = plan["catch_rate"]["alpha"] / plan["catch_rate"]["looks"]
    return out


def book_lines(plan: Mapping) -> int:
    return sum(plan["groups"][g]["n"] for g in GROUPS)


# ------------------------------------------------------------------ the figures


def planted_share(
    rates: Mapping[str, float], shown: Mapping[str, float], blank_rate: float = BLANK_RATE
) -> float:
    """The expected share of a look's due lines that carry a plant: a line not typed
    blank, at its stratum's rate, averaged over ``shown`` (lines per stratum)."""
    total = sum(shown.values())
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


def left(wrong: int, f_eff: float, c_low: float, alpha: float,
         catch: float = CATCH) -> tuple[int, int]:
    """(expected finds, bound on wrong lines left) for ``wrong`` lines in a group audited
    at effective share ``f_eff``: finds = ``wrong`` × ``f_eff`` × ``catch``, rounded."""
    k = round(wrong * f_eff * catch)
    return k, bound.wrong_left_upper(k, f_eff, c_low, alpha, k)


@dataclass(frozen=True)
class RoundRow:
    share: float
    audited: int
    f_eff: float
    by_found: dict[int, int]  # found -> bound on wrong lines left
    expected: tuple[int, int]  # (expected finds, bound)


def rounds_table(plan: Mapping, group: str, planted: float, c_low: float = C_TABLE,
                 wrong: int | None = None, found: Sequence[int] = (0, 1, 3)) -> list[RoundRow]:
    """"What the rounds buy": at each round, the bound on wrong lines left for ``found``
    errors found, and at the expected finds for ``wrong`` lines (``EXPECTED_WRONG``), at
    ``c_low`` and the group's α per look; ``planted``: the share of due lines with a
    plant (``planted_shares``)."""
    spec = plan["groups"][group]
    alpha = alpha_per_look(plan)[group]
    wrong = EXPECTED_WRONG[group] if wrong is None else wrong
    out = []
    for f in spec["rounds"]:
        fe = f * (1 - planted)
        out.append(RoundRow(
            f, round(spec["n"] * f), fe,
            {k: bound.wrong_left_upper(k, fe, c_low, alpha, k) for k in found},
            left(wrong, fe, c_low, alpha)))
    return out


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
        scale = n[g] / sum(per.values()) * (rounds[g][i] - prev)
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


def simulate(plan: Mapping, runs: int, seed: int = 0,
             shown: Mapping[str, Mapping[str, float]] = SHOWN,
             rates: Mapping[str, float] | None = None,
             scenarios: Mapping[str, tuple[int, int]] = SCENARIOS,
             catch: float = CATCH, blank_rate: float = BLANK_RATE) -> dict[str, dict]:
    """``runs`` simulated reviews per scenario, in the order of ``STEPS``, with random finds
    and plant catches: each wrong line gets its own *u*, plant draw and catch; each step's
    new plants (``project``'s counts) are caught at ``catch``. Effective shares are the
    expected ones (``planted_shares``). Per scenario: the share of runs whose book bound
    passes each bar at some look, and the median book bound at the last step. Each
    scenario draws from its own stream, seeded by ``seed`` and its name."""
    import numpy as np

    rates = rates or plan["plants"]["rates"]
    alpha = alpha_per_look(plan)
    lines_book = book_lines(plan)
    planted = planted_shares(plan, shown, rates)
    steps = project(plan, shown, rates, planted, {}, catch, blank_rate)
    rounds = {g: plan["groups"][g]["rounds"] for g in GROUPS}
    c_low = functools.lru_cache(maxsize=None)(
        lambda caught, plants: bound.c_lower_min(dict(zip(bound.STRATA, zip(caught, plants))),
                                                 alpha["c"]))
    left_upper = functools.lru_cache(maxsize=None)(bound.wrong_left_upper)
    out = {}
    for sc, wrong in scenarios.items():
        # each scenario its own stream, so one scenario's counts don't move another's draws
        rng = np.random.default_rng([seed, zlib.crc32(sc.encode())])
        passed = Counter()
        finals = []
        for _ in range(runs):
            u = {g: rng.random(w) for g, w in zip(GROUPS, wrong)}
            # a wrong audit line is found when it carries no plant and is caught
            ok = {g: (rng.random(w) >= planted[g]) & (rng.random(w) < catch)
                  for g, w in zip(GROUPS, wrong)}
            caught = dict.fromkeys(bound.STRATA, 0)
            before = dict.fromkeys(bound.STRATA, 0)
            held: dict[str, int | None] = dict.fromkeys(GROUPS, None)
            best = None
            for (_, g, i), step in zip(STEPS, steps):
                for s in bound.STRATA:
                    caught[s] += int(rng.binomial(step.plants[s] - before[s], catch))
                    before[s] = step.plants[s]
                if i is None:
                    continue
                f = rounds[g][i]
                k = int(((u[g] < f) & ok[g]).sum())
                low = c_low(tuple(caught[s] for s in bound.STRATA),
                            tuple(step.plants[s] for s in bound.STRATA))
                held[g] = left_upper(k, f * (1 - planted[g]), low, alpha[g], k)
                if None not in held.values():
                    b = bar_passed(sum(held.values()), lines_book)
                    if b is not None and (best is None or b < best):
                        best = b
            for b in BARS:
                passed[b] += best is not None and best <= b
            finals.append(sum(v for v in held.values() if v is not None))
        out[sc] = {"passed": {b: passed[b] / runs for b in BARS},
                   "median_final": float(np.median(finals))}
    return out


# ------------------------------------------------------------------ strata from a bundle


def count_strata(bundle: Path) -> dict[str, dict[str, int]]:
    """Lines per group (after ``load``'s capital move) and stratum, from a seed bundle:
    each line's options as the pick screen composes them (``labeler.readings.compose``
    over ``load``'s stored readings). A line with no options counts as ``none``, which
    has no plant rate: ``main`` refuses a bundle with any."""
    from labeler.cli import group, stored_readings, stored_text
    from labeler.readings import compose

    out: dict[str, Counter] = {g: Counter() for g in GROUPS}
    for path in sorted(bundle.glob("page_*.jsonl")):
        header, *lines = (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines())
        for ln in lines:
            opts = compose(stored_readings(header, ln), stored_text(ln["prefill"], ln), None,
                           ln.get("capital"))
            s = bound.NONE if not opts else "single" if len(opts) == 1 else "multi"
            out[group(ln)][s] += 1
    return {g: {s: c[s] for s in (*bound.STRATA, bound.NONE) if s in bound.STRATA or c[s]}
            for g, c in out.items()}


# ------------------------------------------------------------------ stage 0


def typed_refs() -> dict[str, str]:
    """The typed ceiling lines' answers by line id: the sample's random picks that are
    typed done (reads the private checkout)."""
    from dev.line_review import transcribe as tr

    from .ceiling import SET, random_picks, reference

    refs = {p["id"]: reference(p["id"]) for p in random_picks(tr.load_sample(SET))}
    return {k: v for k, v in refs.items() if v is not None}


@dataclass(frozen=True)
class Stage0:
    wrong: int
    typed: int

    @property
    def rate(self) -> float:
        return self.wrong / self.typed

    @property
    def upper(self) -> float:
        return clopper_pearson_upper(self.wrong, self.typed, 0.05)


def stage0(bundle: Path, refs: Mapping[str, str] | None = None
           ) -> tuple[dict[str, Stage0], int]:
    """Each group's stage-0 estimate (module docstring) from a seed bundle, and the number
    of typed lines the bundle doesn't hold. ``refs``: answers by line id (default
    ``typed_refs()``)."""
    from labeler.cli import group, stored_text

    from .typed import Typed

    refs = typed_refs() if refs is None else refs
    typed = Typed(ref=refs, stratum={}, weight={})
    counts = {g: [0, 0] for g in GROUPS}
    seen = set()
    for path in sorted(bundle.glob("page_*.jsonl")):
        for ln in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()[1:]):
            if ln["line_id"] not in refs:
                continue
            seen.add(ln["line_id"])
            c = counts[group(ln)]
            c[0] += typed.wrong(ln["line_id"], stored_text(ln["prefill"], ln))
            c[1] += 1
    return {g: Stage0(*c) for g, c in counts.items()}, len(set(refs) - seen)


def stage0_markdown(plan: Mapping, est: Mapping[str, Stage0]) -> str:
    """The stage-0 estimates, aggregate counts only, beside the plan's."""
    out = []
    for g in GROUPS:
        e, have = est[g], (plan["stage0"] or {}).get(g)
        line = (f"stage 0, {g}: {e.wrong} of {e.typed} typed ceiling lines wrong, "
                f"{e.rate:.4f} (95% upper {e.upper:.3f})")
        if have is None:
            line += "; the plan has none"
        elif (round(e.rate, 4), round(e.upper, 3)) != (have["wrong_rate"], have["upper95"]):
            line += f"; the plan has {have['wrong_rate']} (upper {have['upper95']})"
        else:
            line += "; the plan agrees"
        out.append(line)
    return "\n".join(out)


# ------------------------------------------------------------------ the report


def _pct(x: float) -> str:
    return f"{100 * x:.2f}%"


def _n(x: float) -> str:
    return f"{x:,}"


def rounds_markdown(plan: Mapping, group: str, planted: float, c_low: float = C_TABLE) -> str:
    spec = plan["groups"][group]
    alpha = alpha_per_look(plan)[group]
    n = spec["n"]
    rows = [f"{group.capitalize()} group (*N* = {_n(n)}, α per look {alpha:.4g}, "
            f"*c*<sub>L</sub> = {c_low}, effective share = share × {1 - planted:.4f}):", "",
            "| round (share) | audited lines | 0 found | 1 found | 3 found | "
            "expected finds → bound |",
            "|--:|--:|--:|--:|--:|--:|"]
    for r in rounds_table(plan, group, planted, c_low):
        cells = [f"{b} ({_pct(b / n)})" for b in r.by_found.values()]
        k, b = r.expected
        rows.append(f"| {r.share:.0%} | ~{_n(r.audited)} | " + " | ".join(cells)
                    + f" | {k} → {b} ({_pct(b / n)}) |")
    return "\n".join(rows)


def projection_markdown(plan: Mapping, steps: Sequence[Step]) -> str:
    lines = book_lines(plan)
    scs = list(steps[0].bounds)
    rows = ["| after | lines checked | plants | *c*<sub>L</sub> | " + " | ".join(scs) + " |",
            "|---|--:|--:|--:|" + "---|" * len(scs)]
    passed: dict[str, float | None] = dict.fromkeys(scs)
    for st in steps:
        cells = []
        for sc in scs:
            c, f = st.bounds[sc]["consensus"], st.bounds[sc]["flagged"]
            if f is None:
                cells.append(f"{c} / –")
                continue
            total = c + f
            cell = f"{c} / {f} → {total} ({_pct(total / lines)})"
            b = bar_passed(total, lines)
            if b is not None and (passed[sc] is None or b < passed[sc]):
                cell += ", " + ", ".join(
                    f"**≤{x:.1%}**".replace(".0%", "%") for x in sorted(BARS, reverse=True)
                    if x >= b and (passed[sc] is None or x < passed[sc]))
                passed[sc] = b
            cells.append(cell)
        p = " / ".join(str(st.plants[s]) for s in bound.STRATA)
        c_low = " / ".join(f"{st.c_low[s]:.2f}" for s in bound.STRATA)
        rows.append(f"| {st.label} | {_n(st.checked)} | {p} | {c_low} | " + " | ".join(cells)
                    + " |")
    return "\n".join(rows)


def plant_count_markdown(plan: Mapping,
                         shown: Mapping[str, Mapping[str, float]] = SHOWN) -> str:
    """"Plant count": *c*<sub>L</sub> by plants in a stratum, the lines shown per stratum
    over the whole review, and the plants they carry."""
    alpha = alpha_per_look(plan)["c"]
    counts = (63, 100, 190, 300, 600)
    lows = [bound.c_lower(round(CATCH * n), n, alpha) for n in counts]
    n_f = plan["groups"]["flagged"]["n"]
    rows = {
        "pass A, flagged lines": shown["flagged"],
        "consensus audit, all six rounds": audit_shown("consensus", shown, plan),
        "pass B": {"single": n_f, "multi": 0},
        "flagged audit, all five rounds": {"single": n_f, "multi": 0},
    }
    total = {s: sum(r.get(s, 0) for r in rows.values()) for s in bound.STRATA}
    rates = plan["plants"]["rates"]
    plants = {s: round(total[s] * (1 - BLANK_RATE) * rates[s]) for s in bound.STRATA}
    out = ["| plants in a stratum | " + " | ".join(map(str, counts)) + " |",
           "|---|" + "--:|" * len(counts),
           "| *c*<sub>L</sub> | " + " | ".join(f"{c:.2f}" for c in lows) + " |", "",
           "| stage | single | multi |", "|---|--:|--:|"]
    for label, r in rows.items():
        out.append(f"| {label} | {_n(round(r['single']))} | "
                   + (f"{_n(round(r['multi']))}" if r.get("multi") else "–") + " |")
    out += [f"| **total** ({_n(round(sum(total.values())))}) | "
            + " | ".join(f"**{_n(round(total[s]))}**" for s in bound.STRATA) + " |", "",
            "Plants over the whole review: "
            + " / ".join(f"{s} {plants[s]}" for s in bound.STRATA)
            + f", {sum(plants.values())} in all; missed at {1 - CATCH:.0%}: "
            + f"~{round((1 - CATCH) * sum(plants.values()))}."]
    return "\n".join(out)


def report(plan: Mapping, shown: Mapping[str, Mapping[str, float]] = SHOWN,
           simulate_runs: int = 0, seed: int = 0) -> str:
    """The check's summary and the tables, as markdown."""
    alpha = alpha_per_look(plan)
    planted = planted_shares(plan, shown)
    lines = book_lines(plan)
    out = [f"Plan: {plan['layout']} {plan['cycle']}, groups after load "
           + ", ".join(f"{g} {_n(plan['groups'][g]['n'])}" for g in GROUPS)
           + f" ({_n(lines)} lines); α per look "
           + ", ".join(f"{k} {v:.4g}" for k, v in alpha.items())
           + f"; every bound uses the {plan['catch_rate']['bound_uses']}.",
           "",
           "Expected share of due lines with a plant: "
           + ", ".join(f"{g} {planted[g]:.4f}" for g in GROUPS)
           + f" (not typed blank, {1 - BLANK_RATE:.2f}, × the plan's rates).", ""]
    for g in GROUPS:
        out += [rounds_markdown(plan, g, planted[g]), ""]
    steps = project(plan, shown)
    low = min(steps[0].c_low.values())
    rows = rounds_table(plan, "consensus", planted["consensus"], low)[0]
    out += [f"At the first look (*c*<sub>L</sub> {low:.2f}), the consensus 10% row: "
            + " / ".join(str(b) for b in rows.by_found.values()) + " lines.", ""]
    out += [plant_count_markdown(plan, shown), ""]
    out += ["Projected bounds (consensus / flagged → book; scenarios "
            + ", ".join(f"{k} {c} / {f}" for k, (c, f) in SCENARIOS.items()) + "):", "",
            projection_markdown(plan, steps), ""]
    multi1 = {**plan["plants"]["rates"], "multi": 0.01}
    alt = project(plan, shown, rates=multi1)
    out += ["With 1% plants on multi-option lines: scenario A ends at "
            + f"{sum(alt[-1].bounds['A'].values())} lines "
            + f"(c_L {alt[0].c_low['multi']:.2f}–{alt[-1].c_low['multi']:.2f} on multi).", ""]
    if simulate_runs:
        for label, rates in (("plan's rates", None), ("1% on multi", multi1)):
            sim = simulate(plan, simulate_runs, seed, shown, rates)
            out.append(f"Simulated, {simulate_runs} runs per scenario (seed {seed}, {label}):")
            out += ["", "| scenario | ≤1% | ≤0.5% | ≤0.1% | median final book bound |",
                    "|---|--:|--:|--:|--:|"]
            for sc, r in sim.items():
                out.append(f"| {sc} | " + " | ".join(f"{100 * r['passed'][b]:.1f}%"
                                                   for b in BARS)
                           + f" | {r['median_final']:.0f} |")
            out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan", type=Path, default=PLAN, help="the audit plan file")
    ap.add_argument("--bundle", type=Path,
                    help="a seed bundle of the frozen pages: count the strata from it, and "
                    "check the plan's group sizes against it")
    ap.add_argument("--simulate", type=int, default=0, metavar="RUNS",
                    help="simulated runs per scenario (the bars' pass rates)")
    ap.add_argument("--seed", type=int, default=0, help="the simulation's random seed")
    ap.add_argument("--stage0", action="store_true",
                    help="the stage-0 estimates from --bundle and the typed ceiling lines "
                    "(reads the private checkout; prints counts only)")
    args = ap.parse_args(argv)
    if args.stage0 and not args.bundle:
        ap.error("--stage0 needs --bundle")
    try:
        plan = load(args.plan)
    except PlanError as e:
        raise SystemExit(str(e)) from None
    shown = SHOWN
    if args.bundle:
        counted = count_strata(args.bundle)
        blank = {g: c[bound.NONE] for g, c in counted.items() if c.get(bound.NONE)}
        if blank:
            raise SystemExit(
                "lines with no options to show (no reading at all), which carry no plant "
                "and fit no stratum of the projections: "
                + ", ".join(f"{g} {n}" for g, n in blank.items()))
        sizes = {g: sum(c.values()) for g, c in counted.items()}
        wrong = [g for g in GROUPS if sizes[g] != plan["groups"][g]["n"]]
        if wrong:
            raise SystemExit("the bundle's group sizes differ from the plan's: "
                             + ", ".join(f"{g} {sizes[g]} (plan {plan['groups'][g]['n']})"
                                         for g in wrong))
        if counted != SHOWN:
            print(f"strata from the bundle differ from SHOWN: {counted}\n")
        shown = counted
    if args.stage0:
        est, missing = stage0(args.bundle)
        if missing:
            raise SystemExit(f"the bundle lacks {missing} typed ceiling lines: build it for "
                             "every frozen page")
        print(stage0_markdown(plan, est) + "\n")
    print(report(plan, shown, args.simulate, args.seed))


if __name__ == "__main__":
    main()
