"""The accuracy panel (``GET /api/admin/accuracy``, labeler.accuracy; maintainer,
2026-12-08): the export's own estimate on the database as it stands, the kinds of line,
and the team's lines to each release bar; admins only, aggregates only."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from grabar_shared import projection as pj
from labeler_fixtures import as_
from test_labeler_export import R1, R2, R3, _look_page, done_page_520, plan_file, run

from labeler import accuracy, cli
from labeler.app import create_app
from labeler.config import Settings


@pytest.fixture
def plans(pool, seeded: Path, tmp_path: Path) -> Path:
    """The test plan loaded into config (``cli.record_plan``) and a folder of plans with
    it under its layout and cycle, as the app finds it."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    folder = tmp_path / "plans"
    folder.mkdir()
    shutil.copy(tmp_path / "plan.json", folder / "review-2026-cycle1.json")
    return folder


def _app(pool, seeded: Path, plans: Path, ttl: float = 0.0) -> TestClient:
    settings = Settings(
        database_url="unused", auth="dev", images_dir=seeded, rate_limits=False,
        audit_plans=plans, accuracy_ttl=ttl,
    )
    return TestClient(create_app(settings, pool=pool))


@pytest.fixture
def panel(pool, seeded: Path, plans: Path, monkeypatch) -> TestClient:
    monkeypatch.delenv("K_SERVICE", raising=False)
    return _app(pool, seeded, plans)


def _get(client: TestClient, who: str = "carol") -> dict:
    r = client.get("/api/admin/accuracy", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def test_admins_only(panel) -> None:
    assert panel.get("/api/admin/accuracy", headers=as_("alice")).status_code == 403
    assert panel.get("/api/admin/accuracy", headers=as_("carol")).status_code == 200


def test_before_any_look_it_has_the_stage_0_point_and_says_why_there_is_no_bound(
    panel, pool, plans: Path
) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.05")
    got = _get(panel)
    cert = got["certainty"]
    assert got["lines"] == 6 and cert["book"]["bound"] is None
    assert cert["groups"]["consensus"]["point"] == round(0.012 * 6, 1)
    assert got["plan"]["path"] == str(plans / "review-2026-cycle1.json")
    assert any(m.startswith("consensus bound: round C1 (10%) isn't complete: 0 of 6 due")
               for m in got["missing"])
    assert [c["key"] for c in got["categories"]] == list(accuracy.KINDS)
    assert {c["key"]: c["lines"] for c in got["categories"]}["consensus_machine"] == 6


def test_its_estimate_is_the_exports(client, panel, pool, plans: Path) -> None:
    """Same database, same numbers: certainty.json's estimate is the panel's."""
    _look_page(client, pool)
    got = _get(panel)["certainty"]
    _, out, _ = run(pool, plans.parent)
    cert = json.loads((out / "certainty.json").read_text())
    for key in ("counts", "groups", "book", "practice", "catch_rate"):
        assert got[key] == cert[key], key
    assert got["groups"]["consensus"]["look"]["share"] == 0.10
    assert got["book"]["bound"] is not None


def test_the_kinds_of_line_cover_every_line_once(client, panel, pool) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE page = 522")
    # p520 flagged: R1 changed, R2 kept, R3 typed: one pass each
    done_page_520(client, pool)
    kinds = {c["key"]: c["lines"] for c in _get(panel)["categories"]}
    assert sum(kinds.values()) == 6
    assert kinds["flagged_reviewed"] == 3 and kinds["flagged_machine"] == 2
    assert kinds["consensus_machine"] == 1


def test_a_change_on_an_audit_line_waits(client, panel, pool) -> None:
    _look_page(client, pool, texts=("Սկիզբն աւետայ", "Ս. Ղուկ. Բ. 8.", "Ա"))
    got = _get(panel)
    kinds = {c["key"]: c["lines"] for c in got["categories"]}
    assert kinds["waiting"] == 1 and kinds["consensus_audited"] == 2
    assert any("3 of 3 due audit lines audited, 1 awaiting a decision" in m
               for m in got["missing"])


def test_nothing_per_line_or_per_person_leaves(client, panel, pool) -> None:
    _look_page(client, pool)
    body = json.dumps(_get(panel), ensure_ascii=False)
    for page in (520, 521, 522):
        assert f"p{page}/" not in body and f"p{page}." not in body  # no region, no line id
    for name in ("alice", "bob", "carol"):
        assert name not in body.lower()
    assert "contributors" not in _get(panel)


def test_the_payload_has_exactly_these_fields(client, panel, pool) -> None:
    """A whitelist at every level: a new field is a decision (aggregates only)."""
    _look_page(client, pool)
    got = _get(panel)
    assert set(got) == {"as_of", "lines", "plan", "certainty", "machine", "categories",
                        "missing", "projection"}
    assert set(got["plan"]) == {"path", "sha256", "stage0"}
    assert set(got["machine"]) == {"lines", "point"}
    cert = got["certainty"]
    assert set(cert) == {"format", "version", "counts", "groups", "practice", "book",
                         "catch_rate", "config"}
    assert set(cert["groups"]) == {"consensus", "flagged"}
    assert set(cert["groups"]["consensus"]) == {"lines", "audited", "found", "look", "point",
                                                "bound"}
    assert set(cert["groups"]["flagged"]) == {"lines", "reviewed", "audited", "changed",
                                              "found", "broken_rate", "look", "point", "bound"}
    look = cert["groups"]["consensus"]["look"]
    assert set(look) == {"share", "f_effective", "due", "planted", "alpha", "k", "at",
                         "plants", "c_lower"}
    assert set(look["plants"]) == {"single", "multi"}
    assert all(set(v) == {"plants", "caught"} for v in look["plants"].values())
    assert set(cert["book"]) == {"lines", "point", "bound", "bar"}
    assert set(cert["practice"]) == {"pages", "lines"}
    assert set(cert["catch_rate"]) == {"single", "multi"}
    assert all(set(v) == {"plants", "caught", "c", "c_lower"}
               for v in cert["catch_rate"].values())
    assert set(cert["config"]) == {"plan", "alpha", "alpha_per_look", "rounds", "stage0",
                                   "plant_rate", "bars"}
    assert all(set(c) == {"key", "group", "lines"} for c in got["categories"])
    proj = got["projection"]
    assert set(proj) == {"inputs", "checked", "active", "bars"}
    assert set(proj["inputs"]) == {"consensus_wrong", "flagged_after_b", "wrong_from",
                                   "catch", "catch_from"}
    assert all(set(b) == {"bar", "at_step", "lines"} for b in proj["bars"])
    assert all(isinstance(m, str) and not re.search(r"p\d+", m) for m in got["missing"])


def test_while_the_point_is_missing_the_machine_drafts_is_the_rough_one(
    client, pool, seeded: Path, tmp_path: Path, monkeypatch
) -> None:
    """``machine`` is the machine draft's book estimate (the stage-0 rates on the machine
    text), the same as its ``certainty.json``; it stays as the review goes on, and the
    screen shows it only while the live point is missing (``test_home_shows_...``)."""
    monkeypatch.delenv("K_SERVICE", raising=False)
    stage0 = {"consensus": {"wrong_rate": 0.012, "upper95": 0.037, "source": "test"},
              "flagged": {"wrong_rate": 0.1, "upper95": 0.3, "source": "test"}}
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, stage0=stage0))
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    folder = tmp_path / "plans"
    folder.mkdir()
    shutil.copy(tmp_path / "plan.json", folder / "review-2026-cycle1.json")
    panel = _app(pool, seeded, folder)

    before = _get(panel)  # nothing reviewed: the live point is the stage-0 one
    assert before["machine"] == {"lines": 6, "point": 0.6}  # 6 flagged lines × 10%
    assert before["certainty"]["book"]["point"] == 0.6

    done_page_520(client, pool)  # pass A's changes: no catch rate yet, so no live point
    got = _get(panel)
    assert got["certainty"]["book"]["point"] is None
    assert got["machine"] == {"lines": 6, "point": 0.6}
    _, out, _ = run(pool, tmp_path, draft="machine-draft")
    draft = json.loads((out / "certainty.json").read_text())["book"]
    assert got["machine"] == {"lines": draft["lines"], "point": draft["point"]}
    # one definition of the machine draft's state, for the export and the panel alike
    assert "ex.machine_state(st)" in Path(accuracy.__file__).read_text()
    assert "replace(st" not in Path(accuracy.__file__).read_text()


def test_the_module_never_draws_u() -> None:
    src = Path(accuracy.__file__).read_text()
    assert "audit_u" not in src and "grabar_shared.audit" not in src
    assert "from grabar_shared import audit" not in src


def test_with_no_plan_file_it_says_so(pool, seeded: Path, plans: Path, monkeypatch) -> None:
    monkeypatch.delenv("K_SERVICE", raising=False)
    got = _get(_app(pool, seeded, plans.parent / "nowhere"))
    assert got["certainty"] is None and got["projection"] is None
    assert got["missing"] == ["no audit plan file review-2026-cycle1.json beside the app"]
    assert sum(c["lines"] for c in got["categories"]) == 6


def test_the_projection_starts_from_the_plans_assumptions(panel, pool) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.5 WHERE page <> 520")
    proj = _get(panel)["projection"]
    assert proj["inputs"]["catch"] == {"single": pj.CATCH, "multi": pj.CATCH}
    assert proj["inputs"]["catch_from"] == {"single": "plan", "multi": "plan"}
    assert proj["inputs"]["consensus_wrong"] == round(0.012 * 3, 1)  # stage 0, no finds
    assert proj["inputs"]["wrong_from"]["flagged"] == "plan scenario A"
    assert [b["bar"] for b in proj["bars"]] == ["1.0%", "0.5%", "0.1%"]
    assert proj["checked"] == 0 and proj["active"] == 0
    assert "per_contributor" not in json.dumps(proj)


def test_the_lines_checked_and_the_active_contributors(client, panel, pool) -> None:
    done_page_520(client, pool)
    proj = _get(panel)["projection"]
    assert proj["checked"] == 3  # pass A's flagged lines
    assert proj["active"] == 1  # alice


def test_the_flagged_lines_left_after_pass_b() -> None:
    f = {"lines": 100, "reviewed": 40, "point": 6.0, "broken_rate": 0.01}
    plan = {"stage0": {"flagged": {"wrong_rate": 0.1}}}
    catch = {"single": 0.9, "multi": 0.8}
    shown = {"single": 1.0, "multi": 3.0}  # c_A = (0.9 + 2.4) / 4 = 0.825
    reviewed_point = 6.0 - 0.1 * 60
    want = (reviewed_point + 0.1 * 60 * (1 - 0.825)) * (1 - 0.9) + 0.01 * 100
    assert accuracy._flagged_after_b(f, plan, catch, shown) == pytest.approx(want)
    assert accuracy._flagged_after_b({**f, "broken_rate": None}, plan, catch, shown) is None


def test_it_is_reused_for_its_ttl(pool, seeded: Path, plans: Path, monkeypatch) -> None:
    monkeypatch.delenv("K_SERVICE", raising=False)
    app = _app(pool, seeded, plans, ttl=3600)
    first = _get(app)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus'")
    assert _get(app) == first
    assert _get(_app(pool, seeded, plans))["categories"] != first["categories"]


def test_the_app_finds_the_plans_in_a_checkout_or_where_the_container_puts_them(
    monkeypatch,
) -> None:
    from labeler.config import AUDIT_PLANS

    assert (AUDIT_PLANS / "review-2026-cycle1.json").is_file()
    monkeypatch.setenv("LABELER_DATABASE_URL", "postgresql://x")
    monkeypatch.delenv("LABELER_AUDIT_PLANS", raising=False)
    assert Settings.from_env().plans_dir() == AUDIT_PLANS
    monkeypatch.setenv("LABELER_AUDIT_PLANS", "/plans")
    assert Settings.from_env().plans_dir() == Path("/plans")


def test_the_admin_page_shows_the_panel() -> None:
    """The admins' panel is on the admin page's Overview (maintainer, 2026-12-23: D3), a
    module of its own (accuracy.js) that admin.js imports; home no longer draws it."""
    web = Path(__file__).resolve().parents[1] / "web"
    assert "accuracyPanel" not in (web / "app.js").read_text()
    assert 'id="accuracy-card"' not in (web / "index.html").read_text()
    admin = (web / "admin.js").read_text()
    assert 'import { accuracyPanel } from "./accuracy.js";' in admin
    assert admin.count("accuracyPanel(") == 1  # that one call
    assert "accuracyPanel(api, DATA.book);" in admin
    html = (web / "admin.html").read_text()
    assert '<details id="fold-acc" class="fold accuracy">' in html
    assert '<div id="accuracy-card" hidden>' in html


def test_the_rough_estimate_shows_only_while_the_live_point_is_missing() -> None:
    """The first tile: the live point when there is one, else the machine draft's,
    labelled rough (maintainer, 2026-12-08); the bound tile has no rough value."""
    web = Path(__file__).resolve().parents[1] / "web"
    js = (web / "accuracy.js").read_text()
    live = js.index("if (book && book.point != null) {\n    $(\"acc-point\")")
    rough = js.index("} else if (rough) {")
    unknown = js.index('$("acc-point-note").textContent = "not known yet";')
    assert live < rough < unknown
    assert "const rough = d.machine && d.machine.point != null ? d.machine : null;" in js
    assert '`≈${pct(1 - rough.point / rough.lines)}`' in js
    assert '"rough: the machine text before review, from the "' in js
    assert '"sample checked before R0; "' in js
    assert "`about ${num(Math.round(rough.point))} of ${num(rough.lines)} lines wrong`" in js
    bound_tile = js[js.index('$("acc-lower").textContent'):js.index("const cr = cert")]
    assert "rough" not in bound_tile and "machine" not in bound_tile
    assert 'id="acc-point-label"' in (web / "admin.html").read_text()



def _every_plant_missed(client, pool) -> None:
    """``_look_page``'s look (round C1 is p520 alone), with all its plants missed: single
    0 of 2, multi 0 of 1, so the look's c_L is 0. The plant rates set to 0.5 (the
    fixture has 0), so the rounds ahead add plants to the projection."""
    _look_page(client, pool)
    with pool.connection() as c:
        c.execute("UPDATE plant SET caught = false")
        c.execute("UPDATE config SET value = '0.5' WHERE key IN ('plant_rate', 'plant_rate_single')")


def test_with_every_plant_missed_the_look_has_no_bound_and_the_panel_says_why(
    client, panel, pool, plans: Path, monkeypatch
) -> None:
    """c_L = 0 at the look: no bound there (f·c_L = 0), the reason in ``missing`` per
    stratum, and the rest of the payload as before. With fewer than ``MIN_PLANTS`` plants
    the projection assumes the plan's catch rate, so later looks add plants caught and
    have a bound: the bars come out as projected (none is reached on a 6-line book,
    where a bar needs a bound of 0)."""
    _every_plant_missed(client, pool)
    projected = []
    project_from = pj.project_from

    def recorded(*args):
        projected.append(project_from(*args))
        return projected[-1]

    monkeypatch.setattr(pj, "project_from", recorded)
    with pool.connection() as snap:
        direct = accuracy.admin_view(snap, plans)
    ahead = projected[-1]
    assert ahead[0].bounds["consensus"] is None  # round C1's look: c_L 0, no bound
    assert any(a.bounds["consensus"] is not None for a in ahead[1:])  # later looks have one
    for got in (_get(panel), direct):
        cert, proj = got["certainty"], got["projection"]
        assert cert["groups"]["consensus"]["look"]["c_lower"] == 0
        assert cert["groups"]["consensus"]["bound"] is None and cert["book"]["bound"] is None
        assert cert["book"]["point"] == 0.0  # no finds: the point needs no ĉ, and stays
        assert proj["inputs"]["catch"] == {"single": pj.CATCH, "multi": pj.CATCH}
        assert proj["checked"] == 3 and "missing" not in proj
        assert proj["bars"] == [
            {**b, "bar": f"{b['bar']:.1%}"} for b in pj.lines_to_bars(ahead, None, 6)
        ]
        assert (
            "catch rate: no single plant has been caught yet (0 of 2), so the catch rate's "
            "lower limit is 0 and a look has no bound until one is"
        ) in got["missing"]
        assert any(m.startswith("catch rate: no multi plant") for m in got["missing"])
        assert (
            "consensus bound: round 10% is complete, but no single or multi plant scored "
            "by then was caught, so the catch rate's lower limit is 0"
        ) in got["missing"]


def test_with_every_plant_missed_and_counted_no_look_ahead_has_a_bound(
    client, panel, pool, monkeypatch
) -> None:
    """With ``MIN_PLANTS`` lowered to the 3 plants, their ĉ of 0 is the catch rate assumed
    ahead: c_L stays 0 at every look, so no bar is reached in this cycle."""
    _every_plant_missed(client, pool)
    monkeypatch.setattr(accuracy, "MIN_PLANTS", 1)
    got = _get(panel)
    proj = got["projection"]
    assert proj["inputs"]["catch"] == {"single": 0.0, "multi": 0.0}
    assert proj["inputs"]["catch_from"] == {"single": "plants", "multi": "plants"}
    assert proj["bars"] == [
        {"bar": b, "at_step": None, "lines": None} for b in ("1.0%", "0.5%", "0.1%")
    ]


def test_a_look_whose_due_lines_all_carry_a_plant_has_no_bound(
    client, panel, pool, plans: Path
) -> None:
    """Every due line of round C1 planted: its effective share is 0, so it has no bound
    and no point from its finds, as with a c_L of 0; the panel and the export answer."""
    _look_page(client, pool)
    with pool.connection() as c:
        for reg in (R1, R2, R3):
            c.execute(
                "INSERT INTO plant (claim, region, source, stratum, type, at, original, "
                "planted, caught, scored_at) SELECT id, %s, 'rate', 'single', 'confusable', "
                "'{}', 'ա', 'բ', true, now() - interval '1 day' FROM claim",
                (reg,),
            )
    got = _get(panel)
    look = got["certainty"]["groups"]["consensus"]["look"]
    assert (look["due"], look["planted"], look["f_effective"]) == (3, 3, 0)
    assert look["c_lower"] > 0 and got["certainty"]["groups"]["consensus"]["bound"] is None
    assert (
        "consensus bound: round 10% is complete, but every one of its due audit lines "
        "carries a plant, so its effective share is 0"
    ) in got["missing"]
    _, out, _ = run(pool, plans.parent)
    cert = json.loads((out / "certainty.json").read_text())
    assert cert["groups"]["consensus"]["bound"] is None


def test_with_no_plants_at_all_the_projection_still_answers(client, panel, pool) -> None:
    """No plant scored: no stratum has a c_L (None, not 0), so there is no bound to
    project at a look, and the panel still answers."""
    _look_page(client, pool)
    with pool.connection() as c:
        c.execute("DELETE FROM plant")
    got = _get(panel)
    assert got["certainty"]["book"]["bound"] is None
    assert [b["bar"] for b in got["projection"]["bars"]] == ["1.0%", "0.5%", "0.1%"]
    assert any("a stratum had no plants scored by then" in m for m in got["missing"])
