"""The contributors' accuracy panel (``GET /api/accuracy``, ``accuracy.team_view``; Phase 12,
"Accuracy panel", PR 2; DC1, DC8 as changed, DC9): the book's lines in three kinds, the
team's lines to each release bar rounded up to 100, and the estimate and catch rate held
from one look to the next, the rough estimate before the first. Aggregates only: no
contributor is named or counted."""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from labeler_fixtures import as_, region
from test_labeler_accuracy import _app
from test_labeler_export import P2, _look_page, plan_file

from labeler import accuracy, cli, plants

STAGE0 = {
    "consensus": {"wrong_rate": 0.012, "upper95": 0.037, "source": "test"},
    "flagged": {"wrong_rate": 0.1, "upper95": 0.3, "source": "test"},
}


@pytest.fixture
def team(pool, seeded: Path, tmp_path: Path, monkeypatch) -> TestClient:
    """The app with the test plan (both stage-0 rates) loaded and beside it; carol an
    admin, alice and bob trained."""
    monkeypatch.delenv("K_SERVICE", raising=False)
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, stage0=STAGE0))
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    folder = tmp_path / "plans"
    folder.mkdir()
    shutil.copy(tmp_path / "plan.json", folder / "review-2026-cycle1.json")
    return _app(pool, seeded, folder)


def _get(client: TestClient, path: str = "/api/accuracy", who: str = "alice") -> dict:
    r = client.get(path, headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def _admin(client: TestClient) -> dict:
    return _get(client, "/api/admin/accuracy", "carol")


def test_trained_contributors_and_admins_only(team, pool) -> None:
    assert team.get("/api/accuracy", headers=as_("alice")).status_code == 200
    assert team.get("/api/accuracy", headers=as_("carol")).status_code == 200
    with pool.connection() as c:
        c.execute("UPDATE contributor SET trust = 'practice' WHERE uid = 'bob'")
    assert team.get("/api/accuracy", headers=as_("bob")).status_code == 403
    assert team.get("/api/accuracy").status_code in (401, 403)


def test_before_any_look_the_estimate_is_the_rough_one(team) -> None:
    got = _get(team)
    admin = _admin(team)
    assert got["estimate"] == {"basis": "rough", "point": admin["machine"]["point"],
                               "bound": None, "look": None}
    assert got["estimate"]["point"] == 0.6  # 6 flagged lines × 10%
    assert got["catch_rate"] is None and got["bars"] is None
    assert got["lines"] == 6 and sum(got["slices"].values()) == 6
    assert got["slices"] == {"machine": 6, "reviewed": 0, "practice": 0}


def test_at_a_look_the_estimate_and_catch_rate_are_the_looks(client, team, pool) -> None:
    _look_page(client, pool)
    got = _get(team)
    book = _admin(team)["certainty"]["book"]
    look = _admin(team)["certainty"]["groups"]["consensus"]["look"]
    assert got["estimate"] == {"basis": "look", "point": book["point"], "bound": book["bound"],
                               "look": {"share": 0.10, "at": look["at"]}}
    assert got["catch_rate"] == {"plants": 3, "caught": 3}  # 2 single + 1 multi, pooled
    assert got["slices"] == {"machine": 3, "reviewed": 3, "practice": 0}


def _decide_the_change(client) -> None:
    """bob, made trusted, confirms the change on p520's audit line."""
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    change = next(o for o in item["options"] if o["text"] == "Սկիզբն աւետայ")
    body = {"client_id": str(uuid.uuid4()), "key": change["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200


def test_the_estimate_and_catch_rate_are_held_until_the_next_look(client, team, pool) -> None:
    """Between looks the admins' numbers move (an error found by a report, a plant
    scored later); the contributors' don't, so a page's work can't be read off them."""
    _look_page(client, pool, texts=("Սկիզբն աւետայ", P2, "Ա"))
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _decide_the_change(client)
    first = _get(team)
    before = _admin(team)
    assert first["estimate"]["basis"] == "look" and first["estimate"]["point"] > 0
    with pool.connection() as c:  # after the look: a report fixes another line, a plant missed
        c.execute(
            "INSERT INTO decision (client_id, item, region, contributor, choice, text, "
            "raw_text, fix, at) SELECT gen_random_uuid(), 'report:1', %s, id, 'typed', 'x', "
            "'x', true, now() + interval '2 minutes' FROM contributor WHERE uid = 'carol'",
            (region(521, 1),),
        )
        later = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until, ended_at) "
            "SELECT 'tonatsoyts', 522, 'A', id, 'done', now(), now() + interval '3 minutes' "
            "FROM contributor WHERE uid = 'alice' RETURNING id"
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) VALUES (%s, %s, 'rate', 'multi', 'confusable', '{}', 'ա', "
            "'բ', false, now() + interval '3 minutes')",
            (later, region(522, 1)),
        )
    after = _admin(team)
    assert after["certainty"]["book"]["point"] != before["certainty"]["book"]["point"]
    assert after["certainty"]["catch_rate"] != before["certainty"]["catch_rate"]
    assert accuracy.look_key(after) == accuracy.look_key(before)
    held = _get(team)
    assert held["estimate"] == first["estimate"] and held["catch_rate"] == first["catch_rate"]


def test_a_new_look_replaces_the_held_figures(client, team, pool) -> None:
    rough = _get(team)
    assert rough["estimate"]["basis"] == "rough"
    _look_page(client, pool)
    assert _get(team)["estimate"]["basis"] == "look"


def test_the_payload_has_exactly_these_fields_and_names_nobody(client, team, pool) -> None:
    """A whitelist at every level: a new field is a decision (aggregates only; no count
    of contributors, no even split, DC7)."""
    _look_page(client, pool)
    got = _get(team)
    assert set(got) == {"as_of", "lines", "slices", "estimate", "catch_rate", "bars"}
    assert set(got["slices"]) == {"machine", "reviewed", "practice"}
    assert set(got["estimate"]) == {"basis", "point", "bound", "look"}
    assert set(got["estimate"]["look"]) == {"share", "at"}
    assert set(got["catch_rate"]) == {"plants", "caught"}
    assert [b["bar"] for b in got["bars"]] == ["1.0%", "0.5%", "0.1%"]
    assert all(set(b) == {"bar", "lines"} for b in got["bars"])
    body = json.dumps(got, ensure_ascii=False)
    assert not re.search(r"p\d{3}", body)  # no region, no line id
    for name in ("alice", "bob", "carol", "active", "contributor"):
        assert name not in body.lower()


def _view(share: float | None, point: float = 5.0, lines: int = 101) -> dict:
    """An admin view with the consensus group's look at ``share`` (None: no look)."""
    look = None if share is None else {
        "share": share, "at": f"2026-12-0{int(share * 10)}T00:00:00Z",
        "plants": {"single": {"plants": 4, "caught": 3}, "multi": {"plants": 1, "caught": 1}}}
    return {
        "as_of": "2026-12-10T00:00:00Z",
        "lines": 20,
        "categories": [{"key": k, "group": None, "lines": i + 1}
                       for i, k in enumerate(accuracy.KINDS)],
        "machine": {"lines": 20, "point": 3.0},
        "certainty": {"book": {"point": point, "bound": 9, "bar": None},
                      "groups": {"consensus": {"look": look}, "flagged": {"look": None}}},
        "projection": {"bars": [{"bar": "1.0%", "at_step": "now", "lines": 0},
                                {"bar": "0.5%", "at_step": "C2", "lines": lines},
                                {"bar": "0.1%", "at_step": None, "lines": None}],
                       "active": 3},
    }


def test_the_team_view_sums_the_kinds_and_rounds_the_bars_up() -> None:
    held = accuracy.at_look(_view(0.1))
    got = accuracy.team_view(_view(0.1), held)
    assert got["slices"] == {"machine": 1 + 2, "reviewed": 3 + 4 + 5 + 6, "practice": 7}
    assert got["bars"] == [{"bar": "1.0%", "lines": 0}, {"bar": "0.5%", "lines": 200},
                           {"bar": "0.1%", "lines": None}]
    assert accuracy.at_look(_view(0.1, lines=100))["bars"][1]["lines"] == 100
    assert accuracy.at_look({**_view(0.1), "projection": None})["bars"] is None
    # before any look the bars are left out, and the estimate is the rough one
    before = accuracy.at_look(_view(None))
    assert before["bars"] is None and before["estimate"]["basis"] == "rough"


def _stored(pool) -> dict | None:
    with pool.connection() as c:
        row = c.execute("SELECT value FROM config WHERE key = %s",
                        (accuracy.HELD_KEY,)).fetchone()
    return None if row is None else row["value"]


def _held(pool, view: dict) -> dict:
    with pool.connection() as c:
        return accuracy.held(c, view)


def test_the_held_figures_are_stored_per_look_first_writer_wins(pool) -> None:
    """P1 (maintainer, 2026-12-10): nothing stored before the first look; the first view
    seen at a look is stored and served; another at the same look, or at an earlier one
    (a round fallen incomplete again), or with none, doesn't replace it; a later look
    does."""
    assert _held(pool, _view(None))["estimate"]["basis"] == "rough"
    assert _stored(pool) is None
    first = _held(pool, _view(0.1, point=5.0))
    assert first["estimate"]["point"] == 5.0 and first["bars"][1]["lines"] == 200
    assert _stored(pool)["look"] == [["consensus", 0.1, "2026-12-01T00:00:00Z"],
                                     ["flagged", None, None]]
    assert _held(pool, _view(0.1, point=7.0, lines=900)) == first  # same look
    later = _held(pool, _view(0.2, point=4.0))
    assert later["estimate"]["point"] == 4.0
    assert _held(pool, _view(0.1, point=7.0)) == later  # the round before: kept
    assert _held(pool, _view(None)) == later  # no look complete again: kept, not rough
    assert _stored(pool)["estimate"] == later["estimate"]


def test_later_looks() -> None:
    key = (("consensus", 0.2, "t"), ("flagged", None, None))
    assert accuracy.later(key, None)
    assert accuracy.later(key, [["consensus", 0.1, "t"], ["flagged", None, None]])
    assert not accuracy.later(key, [["consensus", 0.2, "u"], ["flagged", None, None]])
    assert not accuracy.later(key, [["consensus", 0.35, "t"], ["flagged", None, None]])
    assert not accuracy.later((("consensus", None, None), ("flagged", None, None)), None)
    assert not accuracy.later(None, None)


def test_every_instance_serves_the_same_held_figures(
    client, team, pool, seeded: Path, tmp_path: Path
) -> None:
    """Another instance, or this one after a cold start, serves the figures the first
    one stored, though a decision has moved the live numbers since."""
    _look_page(client, pool, texts=("Սկիզբն աւետայ", P2, "Ա"))
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _decide_the_change(client)
    first = _get(team)
    assert first["estimate"]["basis"] == "look" and first["bars"] is not None
    before = _admin(team)
    with pool.connection() as c:  # a report fixes another line: the live point moves
        c.execute(
            "INSERT INTO decision (client_id, item, region, contributor, choice, text, "
            "raw_text, fix, at) SELECT gen_random_uuid(), 'report:1', %s, id, 'typed', 'x', "
            "'x', true, now() + interval '2 minutes' FROM contributor WHERE uid = 'carol'",
            (region(521, 1),),
        )
    fresh = _app(pool, seeded, tmp_path / "plans")  # another instance: nothing in memory
    assert _admin(fresh)["certainty"]["book"]["point"] != before["certainty"]["book"]["point"]
    got = _get(fresh)
    for k in ("estimate", "catch_rate", "bars"):
        assert got[k] == first[k], k


def test_a_round_that_falls_incomplete_again_keeps_the_snapshot(client, team, pool) -> None:
    _look_page(client, pool)
    first = _get(team)
    assert first["estimate"]["basis"] == "look"
    with pool.connection() as c:  # p521's lines fall due: round 1 is incomplete again
        c.execute("UPDATE region SET u_audit = 0.05 WHERE page = 521")
    assert _admin(team)["certainty"]["groups"]["consensus"]["look"] is None
    got = _get(team)
    for k in ("estimate", "catch_rate", "bars"):
        assert got[k] == first[k], k


def test_with_no_plan_there_is_no_estimate(pool, seeded: Path, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("K_SERVICE", raising=False)
    got = _get(_app(pool, seeded, tmp_path / "nowhere"))
    assert got["estimate"] is None and got["catch_rate"] is None and got["bars"] is None
    assert sum(got["slices"].values()) == 6


def test_home_shows_the_slim_panel_to_contributors_and_the_full_one_to_admins() -> None:
    web = Path(__file__).resolve().parents[1] / "web"
    js = (web / "app.js").read_text()
    assert ('if (me.role === "admin") {\n    attention();\n'
            '  } else {\n    teamAccuracy();\n  }') in js
    assert js.count("teamAccuracy()") == 2  # its definition and that one call
    assert '"team-card",' in js  # hidden on every visit home until its numbers are in
    html = (web / "index.html").read_text()
    # folded, its key numbers in the summary (maintainer, 2026-12-23: D4)
    assert '<details id="team-card" class="fold accuracy" hidden>' in html
    assert '<span id="team-sum" class="sum"></span>' in html
    # the admins' panel is on the admin page (D3)
    assert 'id="accuracy-card"' in (web / "admin.html").read_text()


def test_the_rough_estimate_is_marked_rough_and_has_no_bound() -> None:
    js = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text()
    panel = js[js.index("async function teamAccuracy()"):js.index("async function goHome(")]
    rough = panel[panel.index('} else if (est && est.basis === "rough") {'):]
    rough = rough[:rough.index("} else {")]
    assert "`≈${pct(1 - est.point / d.lines)}`" in rough
    assert '"of lines right (rough)"' in rough
    assert '"rough: the machine text before review, from the "' in rough
    # the bound tile shows a bound only: a rough estimate never has one (at_look)
    assert "const sure = est && est.bound != null;" in panel
    assert "/api/admin/" not in panel


def test_at_a_look_with_no_point_the_estimate_is_the_rough_one_on_no_look() -> None:
    look = {"share": 0.1, "at": None, "plants": {"single": {"plants": 2, "caught": 1},
                                                  "multi": {"plants": 1, "caught": 1}}}
    view = {"machine": {"lines": 6, "point": 0.6}, "projection": None,
            "certainty": {"book": {"point": None, "bound": None, "bar": None},
                          "groups": {"consensus": {"look": look}, "flagged": {"look": None}}}}
    held = accuracy.at_look(view)
    assert held["estimate"] == {"basis": "rough", "point": 0.6, "bound": None, "look": None}
    assert held["catch_rate"] == {"plants": 3, "caught": 2} and held["bars"] is None
    assert accuracy.look_key(view) == (("consensus", 0.1, None), ("flagged", None, None))


def test_a_request_gets_the_view_before_while_another_computes_it(team, monkeypatch) -> None:
    """Only one request computes the view; the others get the one before meanwhile
    instead of waiting on the lock, each holding a connection of the pool."""
    first = _get(team)  # the TTL is 0: every request after this one is stale
    entered, release = threading.Event(), threading.Event()
    real = accuracy.admin_view

    def slow(conn, plans, book):
        entered.set()
        assert release.wait(10)
        return real(conn, plans, book)

    monkeypatch.setattr(accuracy, "admin_view", slow)
    computing = threading.Thread(target=_get, args=(team,))
    computing.start()
    try:
        assert entered.wait(10)
        started = time.monotonic()
        assert _get(team) == first
        assert _get(team, "/api/admin/accuracy", "carol")["as_of"] == first["as_of"]
        assert time.monotonic() - started < 5
    finally:
        release.set()
        computing.join(10)



def test_with_every_plant_missed_it_still_answers(client, team, pool) -> None:
    """c_L = 0 at the look: the contributors' panel answers, with the estimate at the look
    (no bound) and the bars as projected."""
    _look_page(client, pool)
    with pool.connection() as c:
        c.execute("UPDATE plant SET caught = false")
    got = _get(team)
    assert got["catch_rate"] == {"plants": 3, "caught": 0}
    assert got["estimate"]["basis"] == "look" and got["estimate"]["bound"] is None
    assert [b["bar"] for b in got["bars"]] == ["1.0%", "0.5%", "0.1%"]


# ------------------------------------------------------------------ counted on letters

LETTERS = {
    "release_bar": {"bar": 0.005, "counted_on": "letters"},
    "stage0": {
        "consensus": {**STAGE0["consensus"], "letters": {"wrong_rate": 0.002, "upper95": 0.02}},
        "flagged": {**STAGE0["flagged"], "letters": {"wrong_rate": 0.05, "upper95": 0.2}},
    },
}


@pytest.fixture
def letters_team(pool, seeded: Path, tmp_path: Path, monkeypatch) -> TestClient:
    """``team``, with a plan whose release bar counts letters (the Ճաշոց's form)."""
    monkeypatch.delenv("K_SERVICE", raising=False)
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, **LETTERS))
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    folder = tmp_path / "plans"
    folder.mkdir()
    shutil.copy(tmp_path / "plan.json", folder / "review-2026-cycle1.json")
    return _app(pool, seeded, folder)


def test_a_letters_book_panels_count_letters_with_the_exact_text_beside(letters_team) -> None:
    """Before any look: the rough estimate at the letters-only stage-0 rate, the exact one
    beside it, and the projection's fallback the plan's letters-only stage 0."""
    admin = _admin(letters_team)
    cert = admin["certainty"]
    assert cert["counted_on"] == "letters" and "letters" not in cert
    assert cert["book"]["point"] == 0.3  # 6 flagged lines × 5%, letters
    assert cert["exact"]["book"]["point"] == 0.6  # × 10%, the exact text
    assert set(cert["exact"]) == {"groups", "book", "catch_rate"}
    assert cert["release_bar"] == {"bar": 0.005, "counted_on": "letters", "passes": None}
    assert admin["machine"] == {"lines": 6, "point": 0.3, "exact": {"point": 0.6}}
    proj = admin["projection"]
    assert proj["inputs"]["wrong_from"]["flagged"] == "plan's stage 0, letters"
    # 6 flagged lines × 5% × (1 − 90%)², as audit_plan's letters scenario has it
    assert any("letters-only stage 0 (0)" in m for m in admin["missing"])
    got = _get(letters_team)
    assert got["estimate"] == {"basis": "rough", "point": 0.3, "bound": None, "look": None,
                               "counted_on": "letters",
                               "exact": {"point": 0.6, "bound": None}}


def test_at_a_look_a_letters_book_shows_the_letters_bound_and_the_exact_one(
    client, letters_team, pool
) -> None:
    _look_page(client, pool)
    cert = _admin(letters_team)["certainty"]
    got = _get(letters_team)
    est = got["estimate"]
    assert est["basis"] == "look" and est["counted_on"] == "letters"
    assert (est["point"], est["bound"]) == (cert["book"]["point"], cert["book"]["bound"])
    assert est["exact"] == {"point": cert["exact"]["book"]["point"],
                            "bound": cert["exact"]["book"]["bound"]}
    # the letters catch rate, of the letter-changing plants (all of _look_page's)
    assert got["catch_rate"] == {"plants": 3, "caught": 3}


def test_the_tonatsoyts_panels_have_no_measure_keys(client, team, pool) -> None:
    _look_page(client, pool)
    admin, got = _admin(team), _get(team)
    assert "counted_on" not in admin["certainty"] and "exact" not in admin["certainty"]
    assert set(admin["machine"]) == {"lines", "point"}
    assert set(got["estimate"]) == {"basis", "point", "bound", "look"}
    assert admin["projection"]["inputs"]["wrong_from"]["flagged"] in ("estimate",
                                                                       "plan scenario A")


def test_both_panels_say_a_letters_book_is_counted_on_letters() -> None:
    """The admins' and the contributors' panels name the measure and give the exact text's
    figure beside it, only for a book whose bar counts letters."""
    web = Path(__file__).resolve().parents[1] / "web"
    admin, app = (web / "accuracy.js").read_text(), (web / "app.js").read_text()
    assert 'if (cert && cert.counted_on === "letters") {' in admin
    assert 'if (est && est.counted_on === "letters") {' in app
    for js in (admin, app):
        assert '", counted on letters"' in js and "; the exact text: about " in js
        assert "; the exact text: at most " in js
    assert '" (the plants that change letters)"' in app
    assert '" (the plants that change letters only; each "' in admin
    assert "plant-miss alert count every plant" in admin
    # the per-group table and the projection's assumptions say it too
    assert 'basis += `, counted on letters (the exact text: ' in admin
    assert '(letters ? "Counted on letters. " : "")' in admin
    assert "if (est.exact.point != null) {" in app  # a rough estimate may have none


def _plants(pool, n: int, kind: str, stratum: str = "multi", caught: bool = True) -> None:
    """``n`` scored rate plants of ``kind``, each on a done claim of its own."""
    with pool.connection() as c:
        for _ in range(n):
            cid = c.execute(
                "INSERT INTO claim (book, page, pass, contributor, state, lease_until, ended_at) "
                "SELECT 'tonatsoyts', 521, 'A', id, 'done', now(), now() FROM contributor "
                "WHERE uid = 'bob' RETURNING id"
            ).fetchone()["id"]
            c.execute(
                "INSERT INTO plant (claim, region, source, stratum, type, at, original, "
                "planted, caught, scored_at) VALUES (%s, %s, 'rate', %s, %s, '{}', 'ա', 'բ', "
                "%s, now())",
                (cid, region(521, 1), stratum, kind, caught),
            )


def test_a_letters_projection_adds_only_the_future_plants_that_change_letters(
    letters_team, pool
) -> None:
    """The bundle's share of letter-changing plants until a stratum has 30 plants, then
    its own: 30 confusable and 10 full-stop multi plants give 30 of 40. A full-stop plant
    is in neither letters count (now or to come); the Տօնացոյց counts every plant."""
    proj = _admin(letters_team)["projection"]["inputs"]
    assert proj["letters_share"] == plants.LETTER_SHARE
    assert proj["letters_share_from"] == {"single": "bundle", "multi": "bundle"}
    _plants(pool, 30, "confusable")
    _plants(pool, 10, "missing-full-stop", caught=False)
    admin = _admin(letters_team)
    proj = admin["projection"]["inputs"]
    assert proj["letters_share"] == {"single": plants.LETTER_SHARE["single"], "multi": 0.75}
    assert proj["letters_share_from"] == {"single": "bundle", "multi": "plants"}
    cr = admin["certainty"]["catch_rate"]["multi"]
    assert (cr["plants"], cr["caught"]) == (30, 30)  # the letters one
    exact = admin["certainty"]["exact"]["catch_rate"]["multi"]
    assert (exact["plants"], exact["caught"]) == (40, 30)
    assert proj["catch"]["multi"] == 1.0  # the letters ĉ, 30 of 30


def test_the_tonatsoyts_projection_has_no_letters_share(team, pool) -> None:
    _plants(pool, 10, "missing-full-stop", caught=False)
    inputs = _admin(team)["projection"]["inputs"]
    assert set(inputs) == {"consensus_wrong", "flagged_after_b", "wrong_from", "catch",
                           "catch_from"}


def test_without_a_letters_stage0_the_projection_has_no_bars(
    pool, seeded: Path, tmp_path: Path, monkeypatch
) -> None:
    """A letters book whose plan has no letters-only rate for a group: no scenario to fall
    back on, so no lines to each bar, and ``missing`` says why (not 0 wrong lines)."""
    monkeypatch.delenv("K_SERVICE", raising=False)
    stage0 = {"consensus": LETTERS["stage0"]["consensus"], "flagged": STAGE0["flagged"]}
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, release_bar=LETTERS["release_bar"],
                                     stage0=stage0))
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    folder = tmp_path / "plans"
    folder.mkdir()
    shutil.copy(tmp_path / "plan.json", folder / "review-2026-cycle1.json")
    admin = _admin(_app(pool, seeded, folder))
    proj = admin["projection"]
    assert proj["bars"] == [] and proj["inputs"]["flagged_after_b"] is None
    assert any("no letters-only stage-0 rate for flagged lines" in m for m in admin["missing"])


def test_the_admin_stats_keep_every_plant_for_a_letters_book(letters_team, pool) -> None:
    """Each person's catch rate and the plant-miss alert measure contributors: every
    plant counts, mark-only ones too."""
    _plants(pool, 3, "missing-full-stop", caught=False)
    got = _get(letters_team, "/api/admin/catch-rate?alpha=0.05", "carol")
    assert got["strata"]["multi"]["plants"] == 3
    src = (Path(accuracy.__file__).parent / "admin.py").read_text()
    assert "LETTER_TYPES" not in src and "types=" not in src  # the stats' catch rate too
