"""dev/ocr_eval/audit_plan.py: the audit plan's check, and the figures Phase 11 quotes."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from grabar_shared import bound

from dev.line_review import transcribe as tr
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
    assert plan["plants"]["rates"] == {"single": _config("plant_rate_single"),
                                       "multi": _config("plant_rate")}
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
    assert step.plants == {"single": 69, "multi": 88}
    low = bound.c_lower_min({"single": (62, 69), "multi": (79, 88)}, 0.01 / 11)
    assert low == min(step.c_low.values()) == step.c_low["single"]
    f_eff = 0.10 * (1 - 0.0388)
    k = round(203 * f_eff * 0.9)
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
    scenarios = {**ap.SCENARIOS, "A": (134, 10)}  # A was the ceiling's residual then
    rows = ap.rounds_table(old, "consensus", none["consensus"], wrong=134)
    assert [r.by_found[0] for r in rows] == [64, 30, 16, 10, 6, 3]
    assert [r.expected for r in rows][0] == (12, 280)
    steps = ap.project(old, shown, planted=none, scenarios=scenarios)
    assert [s.checked for s in steps][-1] == 19_957
    assert steps[0].bounds["A"]["consensus"] == 313
    assert steps[-1].plants == {"single": 541, "multi": 233}
    assert {sc: sum(b.values()) for sc, b in steps[-1].bounds.items()} == {
        "A": 50, "B": 28, "C": 17, "D": 12}
    alt = ap.project(old, shown, rates={"single": 0.04, "multi": 0.01}, planted=none,
                     scenarios=scenarios)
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


def test_the_docs_figures_come_from_the_script(plan: dict) -> None:
    """The figures Phase 11's prose quotes from the tables' method."""
    doc = " ".join(DOC.read_text(encoding="utf-8").split())
    planted = ap.planted_shares(plan)
    steps = ap.project(plan)
    first = ap.rounds_table(plan, "consensus", planted["consensus"],
                            min(steps[0].c_low.values()))[0]
    a_end = sum(steps[-1].bounds["A"].values())
    alt = ap.project(plan, rates={"single": 0.04, "multi": 0.01})
    plants = steps[-1].plants
    s0 = plan["stage0"]
    figures = [
        "the 10% row's bounds are " + " / ".join(map(str, first.by_found.values())) + " lines",
        f"ends at {a_end} lines ({a_end / ap.book_lines(plan):.2%})",
        f"line still leaves {steps[-1].bounds['A']['consensus']},",
        f"A ends at {sum(alt[-1].bounds['A'].values())} lines",
        f"pass A and round 1 ({steps[0].checked:,} lines)",
        f"~{plants['single']} single and ~{plants['multi']} multi plants, "
        f"~{sum(plants.values())} in all",
        f"~{round(s0['consensus']['wrong_rate'] * plan['groups']['consensus']['n'])} of its "
        f"{plan['groups']['consensus']['n']:,} lines",
        f"~{round(s0['flagged']['wrong_rate'] * plan['groups']['flagged']['n'])} of its "
        f"{plan['groups']['flagged']['n']:,}",
        f"{s0['consensus']['wrong_rate']:.2%} (95% upper {s0['consensus']['upper95']:.1%})",
        f"{s0['flagged']['wrong_rate']:.2%} (95% upper {s0['flagged']['upper95']:.1%})",
    ]
    missing = [f for f in figures if f not in doc]
    assert not missing, missing


def test_scenario_a_is_the_consensus_stage0_point_estimate(plan: dict) -> None:
    n = plan["groups"]["consensus"]["n"]
    a = round(plan["stage0"]["consensus"]["wrong_rate"] * n)
    assert ap.SCENARIOS["A"][0] == ap.EXPECTED_WRONG["consensus"] == a


def test_the_simulation_is_seeded(plan: dict) -> None:
    a = ap.simulate(plan, 20, seed=3, scenarios={"D": (10, 2)})
    assert a == ap.simulate(plan, 20, seed=3, scenarios={"D": (10, 2)})
    # each scenario has its own stream: adding one doesn't move another's draws
    both = ap.simulate(plan, 20, seed=3, scenarios={"A": (203, 10), "D": (10, 2)})
    assert both["D"] == a["D"]


def test_the_simulation_results(plan: dict) -> None:
    r = ap.simulate(plan, 40, seed=0, scenarios={"D": (10, 2), "big": (2000, 200)})
    # D: 1% and 0.5% every time; 0.1% in most runs (72.4% of 2,000), with the noise of 40
    assert r["D"]["passed"][0.01] == r["D"]["passed"][0.005] == 1.0
    assert 0.6 <= r["D"]["passed"][0.001] <= 0.95
    assert 11 <= r["D"]["median_final"] <= 16
    # 2,200 wrong lines: the audit finds many, and no bar is ever passed
    assert r["big"]["passed"] == {0.01: 0.0, 0.005: 0.0, 0.001: 0.0}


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
        "flagged": {"single": 0, "multi": 2},
    }


def _plan_for(tmp_path: Path, plan: dict, n: dict[str, int], frozen: dict[str, int]) -> Path:
    small = copy.deepcopy(plan)
    for g in ap.GROUPS:
        small["groups"][g].update(n=n[g], n_frozen=frozen[g])
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(small), encoding="utf-8")
    return path


def test_main_counts_the_strata_from_a_bundle(plan: dict, tmp_path: Path,
                                              monkeypatch) -> None:
    path = _plan_for(tmp_path, plan, {"consensus": 2, "flagged": 2},
                     {"consensus": 3, "flagged": 1})
    seen = {}
    monkeypatch.setattr(ap, "report", lambda p, shown, *a: seen.update(shown=shown) or "")
    ap.main(["--plan", str(path), "--bundle", str(_bundle(tmp_path))])
    assert seen["shown"] == {"consensus": {"single": 1, "multi": 1},
                             "flagged": {"single": 0, "multi": 2}}


def test_main_refuses_a_bundle_with_a_line_with_no_options(plan: dict, tmp_path: Path) -> None:
    bundle = _bundle(tmp_path)
    page = bundle / "page_520.jsonl"
    rows = [json.loads(x) for x in page.read_text(encoding="utf-8").splitlines()]
    rows.append({**rows[1], "region": "p520/00000000000000ff", "line_id": "p520.099",
                 "prefill": None, "readings": dict.fromkeys(rows[1]["readings"])})
    page.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")
    path = _plan_for(tmp_path, plan, {"consensus": 3, "flagged": 2},
                     {"consensus": 4, "flagged": 1})
    with pytest.raises(SystemExit, match="no options"):
        ap.main(["--plan", str(path), "--bundle", str(bundle)])


def test_stage0_counts_wrong_prefills_per_group(tmp_path: Path) -> None:
    refs = {"p520.001": "Եւ ասէ", "p520.002": "Եւ ասէ։", "p520.003": "Եւ ասէ",
            "p520.004": "Եւ ասէ", "p999.001": "Ա"}
    est, missing = ap.stage0(_bundle(tmp_path), refs)
    # p520.002's prefill lacks the ։; p520.004 is flagged by its capital, prefill right
    assert est == {"consensus": ap.Stage0(1, 2), "flagged": ap.Stage0(0, 2)}
    assert missing == 1
    text = ap.stage0_markdown(ap.load(), est)
    assert "consensus: 1 of 2 typed ceiling lines wrong, 0.5000" in text
    assert "p520" not in text


@pytest.mark.skipif(not tr.PRIVATE_ROOT.is_dir(), reason="needs grabar-ocr-private")
def test_the_typed_ceiling_lines(plan: dict) -> None:
    assert len(ap.typed_refs()) == 208  # the sample's random picks, typed done
    s0 = plan["stage0"]  # the counts behind the plan's rates, in their source text
    assert "3 of 166" in s0["consensus"]["source"] and "4 of 42" in s0["flagged"]["source"]


def test_main_checks_the_plan_and_prints_the_tables(capsys) -> None:
    ap.main([])
    out = capsys.readouterr().out
    assert "every bound uses the lowest over all strata" in out
    assert "| pass A + round C1 | 4,038 | 69 / 88 | 0.74 / 0.76 |" in out
    assert "Simulated" not in out


def test_main_simulates_on_request(capsys) -> None:
    ap.main(["--simulate", "3", "--seed", "1"])
    out = capsys.readouterr().out
    assert "Simulated, 3 runs per scenario (seed 1, plan's rates):" in out
    assert "Simulated, 3 runs per scenario (seed 1, 1% on multi):" in out


def test_stage0_needs_a_bundle() -> None:
    with pytest.raises(SystemExit):
        ap.main(["--stage0"])


def test_main_refuses_a_bundle_whose_groups_differ(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="group sizes differ"):
        ap.main(["--bundle", str(_bundle(tmp_path))])


def _letters_plan(plan: dict) -> dict:
    """The Տօնացոյց's plan as another book's whose release bar counts letters (the
    Ճաշոց's form, maintainer 2026-12-23)."""
    p = copy.deepcopy(plan) | {"layout": "chashots-2026"}
    p["release_bar"] = {"bar": 0.005, "counted_on": "letters"}
    p["stage0"]["consensus"]["letters"] = {"wrong_rate": 0.01, "upper95": 0.04}
    p["stage0"]["flagged"]["letters"] = {"wrong_rate": 0.02, "upper95": 0.1}
    return p


def test_the_tonatsoyts_plan_has_no_release_bar_and_phase_11s_scenarios(plan: dict) -> None:
    assert "release_bar" not in plan and not ap.counts_letters(plan.get("release_bar"))
    assert ap.scenarios(plan) == ap.SCENARIOS


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda p: p["release_bar"].update(counted_on="words"), "release_bar"),
        (lambda p: p["release_bar"].update(bar=0), "release_bar"),
        (lambda p: p["stage0"]["flagged"].pop("letters"), "stage0.flagged.letters"),
        (lambda p: p["stage0"]["consensus"]["letters"].update(upper95=0.001),
         "stage0.consensus.letters"),
        (lambda p: p["stage0"]["flagged"]["letters"].update(wrong_rate=0.5, upper95=0.9),
         "at most the exact ones"),
    ],
)
def test_a_release_bar_counted_on_letters_needs_letters_rates(plan: dict, change,
                                                               problem: str) -> None:
    good = _letters_plan(plan)
    assert ap.problems(good) == [] and ap.counts_letters(good["release_bar"])
    change(good)
    assert any(problem in p for p in ap.problems(good))


def test_another_books_scenarios_come_from_its_stage0(plan: dict) -> None:
    p = _letters_plan(plan)
    n_c, n_f = p["groups"]["consensus"]["n"], p["groups"]["flagged"]["n"]
    miss = (1 - ap.CATCH) ** 2  # a flagged line reviewed twice
    s0 = p["stage0"]
    assert ap.scenarios(p) == {
        "exact point": (round(n_c * s0["consensus"]["wrong_rate"]),
                        round(n_f * s0["flagged"]["wrong_rate"] * miss)),
        "exact upper": (round(n_c * s0["consensus"]["upper95"]),
                        round(n_f * s0["flagged"]["upper95"] * miss)),
        "letters point": (round(n_c * 0.01), round(n_f * 0.02 * miss)),
        "letters upper": (round(n_c * 0.04), round(n_f * 0.1 * miss)),
    }
    exact = copy.deepcopy(p)
    exact["release_bar"]["counted_on"] = "exact"
    assert list(ap.scenarios(exact)) == ["exact point", "exact upper"]
    text = ap.report(p)
    assert "scenarios exact point" in text and "scenario exact point ends at" in text
    assert "scenarios A" not in text


def test_stage0_counts_letters_apart(plan: dict, tmp_path: Path) -> None:
    """A wrong mark is wrong text but right letters; a wrong letter is wrong both ways."""
    refs = {"p520.001": "Եւ ասէ", "p520.002": "Եւ ասէ։", "p520.003": "Եւ ասեմ"}
    est, _ = ap.stage0(_bundle(tmp_path), refs)
    # p520.002 (consensus) lacks the ։; p520.003 (flagged) has ասէ for ասեմ
    assert (est["consensus"].wrong, est["consensus"].letters) == (1, 0)
    assert (est["flagged"].wrong, est["flagged"].letters, est["flagged"].typed) == (1, 1, 1)
    assert est["flagged"].letters_rate == 1.0
    text = ap.stage0_markdown(_letters_plan(plan), est)
    assert "stage 0, consensus, letters only: 0 of 2 wrong, 0.0000" in text
    assert "stage 0, flagged, letters only: 1 of 1 wrong, 1.0000" in text
    assert "letters only" not in ap.stage0_markdown(plan, est)
