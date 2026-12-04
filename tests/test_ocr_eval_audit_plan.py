"""dev/ocr_eval/audit_plan.py: the audit plan's check, and the figures Phase 11 quotes."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from grabar_shared import bound

from dev.ocr_eval import audit_plan as ap
from dev.ocr_eval import common

DOC = common.REPO_ROOT / "docs" / "phase_11_ocr_comparison.md"
SCHEMA = common.REPO_ROOT / "labeler_app" / "src" / "labeler" / "schema.sql"


@pytest.fixture(scope="module")
def plan() -> dict:
    return ap.load()


def _config(key: str) -> float:
    m = re.search(rf"\('{key}', '([0-9.]+)'\)", SCHEMA.read_text(encoding="utf-8"))
    assert m, key
    return float(m.group(1))


def test_the_committed_plan_passes_its_check(plan: dict) -> None:
    assert ap.problems(plan) == []
    assert ap.book_lines(plan) == 14_127


def test_the_plan_agrees_with_the_labeler(plan: dict) -> None:
    from labeler.export import BOUND_USES, PLAN_FORMAT, read_plan

    assert ap.BOUND_USES == BOUND_USES and ap.FORMAT == PLAN_FORMAT
    assert ap.BLANK_RATE == _config("blank_rate")
    assert plan["groups"]["consensus"]["rounds"][0] == _config("audit_share")
    assert ap.PLAN == common.REPO_ROOT / "data" / "audit" / "review-2026-cycle1.json"
    fixed = read_plan(ap.PLAN)["fixed"]
    assert fixed["catch_rate"]["strata"] == list(bound.STRATA)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda p: p["catch_rate"].update(bound_uses="each stratum's own"), "bound_uses"),
        (lambda p: p["catch_rate"].update(looks=10), "looks"),
        (lambda p: p["catch_rate"].update(strata=["single"]), "strata"),
        (lambda p: p["groups"]["flagged"].update(alpha=0.02), "add up to"),
        (lambda p: p["groups"]["consensus"].update(rounds=[0.1, 0.2, 0.35, 0.5, 0.7]),
         "end at 1.0"),
        (lambda p: p["groups"]["consensus"].update(rounds=[0.2, 0.1, 0.35, 0.5, 0.7, 1.0]),
         "rise"),
        (lambda p: p["groups"]["flagged"].update(stretch=[0.5, 1.0]), "stretch"),
        (lambda p: p["groups"]["flagged"].update(n=2918), "doesn't add any"),
        (lambda p: p["plants"]["rates"].pop("multi"), "plants.rates"),
        (lambda p: p["plants"]["changes"].append({"date": "2027-01-01"}), "plants.changes"),
        (lambda p: p["stage0"].update(flagged={"wrong_rate": 0.2, "upper95": 0.1,
                                               "source": "x"}), "stage0.flagged"),
        (lambda p: p["freeze"].update(sha256="0" * 64), "freeze"),
    ],
)
def test_the_check_names_what_is_wrong(plan: dict, change, problem: str) -> None:
    bad = copy.deepcopy(plan)
    change(bad)
    found = ap.problems(bad)
    assert any(problem in p for p in found), found


def test_load_refuses_a_failing_plan(plan: dict, tmp_path: Path) -> None:
    bad = copy.deepcopy(plan)
    bad["catch_rate"]["bound_uses"] = "pooled"
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ap.PlanError, match="bound_uses"):
        ap.load(path)


def test_alpha_per_look(plan: dict) -> None:
    a = ap.alpha_per_look(plan)
    assert a == pytest.approx({"consensus": 0.025 / 6, "flagged": 0.003, "c": 0.01 / 11})


def test_the_effective_share_leaves_out_the_expected_plants(plan: dict) -> None:
    # a due line carries a plant when it isn't typed blank and its stratum's draw hits
    assert ap.planted_share({"single": 0.04, "multi": 0.04}, {"single": 3, "multi": 1}) == (
        pytest.approx(0.97 * 0.04))
    assert ap.planted_share({"single": 0.04, "multi": 0.01}, {"single": 3, "multi": 1}) == (
        pytest.approx(0.97 * (0.75 * 0.04 + 0.25 * 0.01)))
    planted = ap.planted_shares(plan)
    assert planted == pytest.approx({"consensus": 0.0388, "flagged": 0.0388})
    row = ap.rounds_table(plan, "consensus", planted["consensus"])[0]
    assert row.f_eff == pytest.approx(0.10 * (1 - 0.0388))


def test_every_bound_takes_the_lowest_stratum_and_the_effective_share(plan: dict) -> None:
    step = ap.project(plan)[0]
    assert step.plants == {"single": 63, "multi": 94}
    low = bound.c_lower_min({"single": (57, 63), "multi": (85, 94)}, 0.01 / 11)
    assert low == min(step.c_low.values()) == step.c_low["single"]
    f_eff = 0.10 * (1 - 0.0388)
    k = round(134 * f_eff * 0.9)
    assert step.bounds["A"] == {
        "consensus": bound.wrong_left_upper(k, f_eff, low, 0.025 / 6, k),
        "flagged": None,
    }


def test_with_the_share_as_f_it_gives_the_2026_12_04_projections(plan: dict) -> None:
    """The projections first recorded (11,212 / 2,915, strata counted then) took the
    round's share as f: with no plants left out, the script gives them back."""
    old = copy.deepcopy(plan)
    old["groups"]["consensus"]["n"], old["groups"]["flagged"]["n"] = 11_212, 2_915
    shown = {"flagged": {"single": 901, "multi": 2014},
             "consensus": {"single": 7220, "multi": 3992}}
    none = {"consensus": 0.0, "flagged": 0.0}
    rows = ap.rounds_table(old, "consensus", none["consensus"])
    assert [r.by_found[0] for r in rows] == [64, 30, 16, 10, 6, 3]
    assert [r.expected for r in rows][0] == (12, 280)
    steps = ap.project(old, shown, planted=none)
    assert [s.checked for s in steps][-1] == 19_957
    assert steps[0].bounds["A"]["consensus"] == 313
    assert steps[-1].plants == {"single": 541, "multi": 233}
    assert {sc: sum(b.values()) for sc, b in steps[-1].bounds.items()} == {
        "A": 50, "B": 28, "C": 17, "D": 12}
    alt = ap.project(old, shown, rates={"single": 0.04, "multi": 0.01}, planted=none)
    assert sum(alt[-1].bounds["A"].values()) == 83


def test_the_docs_tables_come_from_the_script(plan: dict) -> None:
    """Every row of the tables the script prints is in Phase 11 as it stands."""
    doc = DOC.read_text(encoding="utf-8")
    planted = ap.planted_shares(plan)
    tables = [ap.rounds_markdown(plan, g, planted[g]) for g in ap.GROUPS]
    tables += [ap.plant_count_markdown(plan), ap.projection_markdown(plan, ap.project(plan))]
    rows = [ln for t in tables for ln in t.splitlines()
            if ln.startswith("|") and not ln.startswith(("|--", "|---"))]
    missing = [r for r in rows if r not in doc]
    assert not missing, missing


def test_the_simulation_is_seeded(plan: dict) -> None:
    a = ap.simulate(plan, 20, seed=3, scenarios={"D": (10, 2)})
    assert a == ap.simulate(plan, 20, seed=3, scenarios={"D": (10, 2)})
    assert set(a["D"]["passed"]) == set(ap.BARS)
    assert a["D"]["passed"][0.01] == 1.0


def _bundle(tmp_path: Path) -> Path:
    header = {"format": "labeler-seed", "version": 3, "page": 520, "engines": ["a", "b", "c"],
              "raw": ["tess-calfa-n", "paddle-calfa-tiny"]}

    def line(n: int, trio: list[str], engines: list[str], group: str,
             capital: dict | None = None) -> dict:
        rec = {"region": f"p520/{n:016x}", "line_id": f"p520.{n:03d}", "prefill": trio[0],
               "readings": dict(zip(header["engines"], trio))
               | dict(zip(header["raw"], engines)), "group": group}
        return rec | ({"capital": capital} if capital else {})

    lines = [
        line(1, ["Եւ ասէ"] * 3, ["Եւ ասէ", "Եւ ասէ"], "consensus"),  # single
        line(2, ["Եւ ասէ"] * 3, ["Եւ ասե", "Եւ ասէ"], "consensus"),  # an engine differs
        line(3, ["Եւ ասէ", "Եւ ասէ", "Եւ ասե"], ["Եւ ասէ"] * 2, "flagged"),  # trio differ
        # a capital the readers disagree on: flagged at load, with a variant
        line(4, ["Եւ ասէ"] * 3, ["Եւ ասէ"] * 2, "consensus",
             {"pos": 0, "letters": {"tess-calfa-n": "Ե", "paddle-calfa-tiny": "Ս",
                                    "draft": "Ե"}}),
    ]
    out = tmp_path / "bundle"
    out.mkdir()
    (out / "page_520.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *lines]),
        encoding="utf-8")
    return out


def test_count_strata_follows_the_pick_screen(tmp_path: Path) -> None:
    assert ap.count_strata(_bundle(tmp_path)) == {
        "consensus": {"single": 1, "multi": 1},
        "flagged": {"multi": 2},
    }


def test_main_checks_the_plan_and_prints_the_tables(capsys) -> None:
    ap.main([])
    out = capsys.readouterr().out
    assert "every bound uses the lowest over all strata" in out
    assert "| pass A + round C1 | 4,038 | 63 / 94 | 0.74 / 0.77 |" in out


def test_main_refuses_a_bundle_whose_groups_differ(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="group sizes differ"):
        ap.main(["--bundle", str(_bundle(tmp_path))])
