"""Accuracy by purpose on the admin panel (``GET /api/admin/accuracy``, ``tiers``;
docs/phase_12_hosted_labeler.md, "Accuracy by purpose"; maintainer, 2026-12-08): the
export's estimate at each tier of ``grabar_shared.tiers``, the rough one from the stage-0
counts beside the plan, and a tier's catch rate from its own kinds of plant."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from grabar_shared import bound
from grabar_shared import tiers as tr
from labeler_fixtures import as_, region
from test_labeler_accuracy import _app, _get
from test_labeler_export import P1, P2, R2, _look_page, plan_file

from labeler import accuracy, cli
from labeler import export as ex

STAGE0 = {"consensus": {"wrong_rate": 0.012, "upper95": 0.037, "source": "test"},
          "flagged": {"wrong_rate": 0.1, "upper95": 0.3, "source": "test"}}
# 3 of 250 and 4 of 40 wrong exactly: the plan's rates
COUNTS = {"consensus": {"typed": 250, "wrong": {"edition": 3, "search": 2, "reading": 1}},
          "flagged": {"typed": 40, "wrong": {"edition": 4, "search": 2, "reading": 2}}}


def tier_file(folder: Path, **change) -> Path:
    p = folder / "review-2026-cycle1-tiers.json"
    p.write_text(json.dumps({
        "format": accuracy.TIER_FORMAT, "version": 1, "layout": "review-2026",
        "cycle": "cycle1", "tiers": list(tr.TIERS), "stage0": COUNTS, **change,
    }), encoding="utf-8")
    return p


@pytest.fixture
def folder(pool, seeded: Path, tmp_path: Path) -> Path:
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, stage0=STAGE0))
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    out = tmp_path / "plans"
    out.mkdir()
    shutil.copy(tmp_path / "plan.json", out / "review-2026-cycle1.json")
    tier_file(out)
    return out


@pytest.fixture
def panel(pool, seeded: Path, folder: Path, monkeypatch) -> TestClient:
    monkeypatch.delenv("K_SERVICE", raising=False)
    return _app(pool, seeded, folder)


def _tiers(got: dict) -> dict[str, dict]:
    assert [t["tier"] for t in got["tiers"]] == list(tr.TIERS)
    return {t["tier"]: t for t in got["tiers"]}


def test_before_review_each_tier_has_its_stage_0_point(panel) -> None:
    got = _get(panel)
    t = _tiers(got)
    # the seeded 6 lines are flagged: the plan's 10%, × 2 of 4 at search and reading
    assert t["edition"]["rough"] == got["machine"]["point"] == 0.6
    assert t["search"]["rough"] == t["reading"]["rough"] == 0.3
    assert t["search"]["point"] == 0.3 and t["search"]["bound"] is None
    assert [t[k]["release_bar"] for k in tr.TIERS] == [True, False, False]
    assert not any(m.startswith("accuracy by purpose") for m in got["missing"])


def test_the_edition_row_is_the_exact_estimate(client, panel, pool) -> None:
    _look_page(client, pool)
    got = _get(panel)
    e, cert = _tiers(got)["edition"], got["certainty"]
    assert (e["point"], e["bound"], e["lines"]) == (
        cert["book"]["point"], cert["book"]["bound"], cert["book"]["lines"])
    for g in ("consensus", "flagged"):
        assert e["groups"][g] == {k: cert["groups"][g][k] for k in ("point", "bound", "found")}
    assert e["catch"] == {s: {k: v[k] for k in ("plants", "caught")}
                          for s, v in cert["catch_rate"].items()}


def _plants_with_texts(pool) -> None:
    """``_look_page``'s plant stand-ins given the option they were scored on: tone codes
    (wrong at every tier), but the one on p522's line a missed full stop (wrong as an
    edition only), and missed."""
    with pool.connection() as c:
        c.execute("UPDATE plant SET type = 'tone-code', shown = 'գկ․ Որ', shown_pos = 0, "
                  "original = 'դ', planted = 'գ'")
        c.execute("UPDATE plant SET type = 'missing-full-stop', shown = 'Որ', shown_pos = 2, "
                  "original = '։', planted = '', caught = false WHERE region = %s",
                  (region(522, 1),))


def test_a_tiers_catch_rate_counts_only_the_plants_wrong_at_it(client, panel, pool) -> None:
    _look_page(client, pool)
    _plants_with_texts(pool)
    t = _tiers(_get(panel))
    assert t["edition"]["catch"] == {"single": {"plants": 2, "caught": 1},
                                     "multi": {"plants": 1, "caught": 1}}
    for k in ("search", "reading"):
        assert t[k]["catch"] == {"single": {"plants": 1, "caught": 1},
                                 "multi": {"plants": 1, "caught": 1}}


def test_a_punctuation_find_counts_as_an_edition_only(client, panel, pool) -> None:
    """A confirmed change on an audit line that only drops a dot: a find and a fix as an
    edition, neither at search or reading, whose bound is its own: k = 0, the tier's
    plants."""
    _look_page(client, pool, texts=(P1, "Ս․ Ղուկ․ Բ․ 8", "Ա"))
    _plants_with_texts(pool)
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    change = next(o for o in item["options"] if o["text"] == "Ս․ Ղուկ․ Բ․ 8")
    body = {"client_id": str(uuid.uuid4()), "key": change["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200

    got = _get(panel)
    t = _tiers(got)
    look = got["certainty"]["groups"]["consensus"]["look"]
    assert look["share"] == 0.10 and sum(look["k"].values()) == 1
    assert t["edition"]["groups"]["consensus"]["found"] == 1
    alpha_c, alpha_d = 0.01 / 11, 0.025 / 6
    c_ed = bound.c_lower_min({"single": (1, 2), "multi": (1, 1)}, alpha_c)
    assert t["edition"]["groups"]["consensus"]["bound"] == bound.wrong_left_upper(
        1, 0.10, c_ed, alpha_d, 1)
    c_tier = bound.c_lower_min({"single": (1, 1), "multi": (1, 1)}, alpha_c)
    for k in ("search", "reading"):
        g = t[k]["groups"]["consensus"]
        assert g["found"] == 0
        assert g["bound"] == bound.wrong_left_upper(0, 0.10, c_tier, alpha_d, 0)
        assert g["point"] == 0.0  # no find at the tier
        assert t[k]["bound"] == g["bound"]  # every line is consensus here
    # nested: a tier never has more wrong lines than a stricter one
    assert t["edition"]["groups"]["consensus"]["bound"] >= t["search"]["groups"][
        "consensus"]["bound"]


def test_without_the_counts_file_there_are_no_tiers_and_it_says_why(
    pool, seeded: Path, folder: Path, monkeypatch
) -> None:
    monkeypatch.delenv("K_SERVICE", raising=False)
    (folder / "review-2026-cycle1-tiers.json").unlink()
    got = _get(_app(pool, seeded, folder))
    assert got["tiers"] is None
    assert "accuracy by purpose: no stage-0 tier counts review-2026-cycle1-tiers.json " \
        "beside the plan" in got["missing"]


@pytest.mark.parametrize(
    "change",
    [
        {"stage0": {**COUNTS, "consensus": {"typed": 250,
                                            "wrong": {"edition": 4, "search": 2, "reading": 1}}}},
        {"stage0": {**COUNTS, "flagged": {"typed": 40,
                                          "wrong": {"edition": 4, "search": 2, "reading": 3}}}},
        {"cycle": "cycle2"},
        {"tiers": ["edition", "search"]},
    ],
)
def test_counts_that_dont_fit_the_plan_are_refused(
    pool, seeded: Path, folder: Path, monkeypatch, change: dict
) -> None:
    monkeypatch.delenv("K_SERVICE", raising=False)
    tier_file(folder, **change)
    got = _get(_app(pool, seeded, folder))
    assert got["tiers"] is None
    assert "accuracy by purpose: review-2026-cycle1-tiers.json doesn't give the plan's " \
        "stage-0 rates" in got["missing"]


def test_a_tier_row_has_exactly_these_fields_and_nothing_per_line(client, panel, pool) -> None:
    _look_page(client, pool)
    got = _get(panel)
    for t in got["tiers"]:
        assert set(t) == {"tier", "release_bar", "lines", "rough", "point", "bound", "groups",
                          "catch"}
        assert set(t["groups"]) == {"consensus", "flagged"}
        assert all(set(g) == {"point", "bound", "found"} for g in t["groups"].values())
        assert set(t["catch"]) == {"single", "multi"}
        assert all(set(v) == {"plants", "caught"} for v in t["catch"].values())
    assert not re.search(r"p\d{3}", json.dumps(got["tiers"]))


def test_the_judge_at_edition_is_plain_inequality() -> None:
    assert ex.EXACT.wrong("Ս․ Ղուկ", "Ս․ Ղուկ") is False
    assert ex.EXACT.wrong("Ս․ Ղուկ", "Ս Ղուկ") is True
    assert ex.EXACT.wrong(None, "Ս") is True and ex.EXACT.wrong(None, None) is False
    search = ex.Judge("search", tr.Lexicon([]), {})
    assert search.wrong("Ս․ Ղուկ", "Ս Ղուկ") is False
    assert search.wrong(None, "Ս") is True  # a missing text is wrong at every tier
    assert search.wrong(P2, P2.replace("Բ", "Գ")) is True  # a numeral


def test_the_committed_counts_give_the_plans_stage_0_rates() -> None:
    """``data/audit/review-2026-cycle1-tiers.json`` (``dev/ocr_eval/tiers.py --write``)
    beside the committed plan, as the panel reads them in the container."""
    repo = Path(__file__).resolve().parents[2]
    plan = ex.read_plan(repo / "data/audit/review-2026-cycle1.json")
    counts, problem = accuracy._tier_counts(repo / "data/audit", plan)
    assert problem is None
    assert all(counts[g]["wrong"]["edition"] >= counts[g]["wrong"]["search"]
               >= counts[g]["wrong"]["reading"] for g in counts)


def test_home_shows_the_tiers_marked_as_no_release_bar() -> None:
    web = Path(__file__).resolve().parents[1] / "web"
    js = (web / "app.js").read_text()
    assert 'id="acc-tiers"' in (web / "index.html").read_text()
    names = js[js.index("const TIER_NAMES"):js.index("};", js.index("const TIER_NAMES"))]
    assert re.findall(r"^  (\w+): \[", names, re.M) == list(tr.TIERS)
    assert '"Only the faithful edition is a release bar. The search and reading bounds' in js
    # a rough number is marked as rough, as on the first tile
    assert '`${mark}${pct(1 - wrongN / t.lines)}${live ? "" : " (rough)"}`' in js
