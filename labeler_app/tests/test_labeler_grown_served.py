"""Grown checks, G2 (docs/phase_12_hosted_labeler.md, "R1 design", Part 3; maintainer,
2026-12-23): served on the pick screen beside the planted checks, with the line's two
wrong readings and no plant, scored right when the save is the answer, never a decision,
silent for the person, and counted on the admin page's "Real errors on the pick screen".
The texts here are made up, and the answers are loaded straight into ``grown_answer``."""

from __future__ import annotations

import json
import logging
import random
import uuid
from pathlib import Path

import psycopg
import pytest
from grabar_shared import ids
from grabar_shared.stats import clopper_pearson_upper
from grabar_shared.text import fold
from labeler_fixtures import as_, region
from test_labeler_book_cli import CH, ch_region, load_ch
from test_labeler_export import plan_file, run
from test_labeler_known import _gold, _shape
from test_labeler_trusted import _audit_change, _id, _sql

from labeler import adjudicate, admin, claims, cli, db, grown, plants
from labeler.errors import Conflict, Invalid, NotFound

ANSWER = fold("Եւ ասէ ցնոսա զայս։")
W1 = fold("Եւ ասե ցնոսա զայս։")  # one letter from the answer: the nearest
W2 = fold("Եվ ասէ ցնոսա զայս։")
W3 = fold("Եվ ասե ցնոսա զայա։")  # farthest: never shown
ANSWER2 = fold("Որ էր ՚ի սկզբանէն։")
V1, V2 = fold("Որ էր ՚ի սկզբանե։"), fold("Որ եր ՚ի սկզբանէն։")
L1, L2 = region(521, 1), region(522, 1)  # the grown lines; p520.001 is the real item
GOLD = region(521, 2)


def _readings(*texts: str) -> dict:
    return {"trio": {"a": texts[0], "b": texts[1]}, "engines": {"t": texts[-1]}}


def _grow(client, pool, reg: str, answer: str, readings: dict, page: int) -> None:
    """``reg``'s page done in pass A by carol, an admin, the line typed ``answer`` over
    readings every one of which is wrong, and that save loaded as its grown answer."""
    _sql(pool, "UPDATE region SET prefill = %s, readings = %s WHERE region = %s",
         readings["trio"]["a"], json.dumps(readings), reg)
    r = client.post("/api/claims", json={"page": page}, headers=as_("carol"))
    assert r.status_code == 200, r.text
    cid = r.json()["claim"]["id"]
    for line in r.json()["lines"]:
        body = {"client_id": str(uuid.uuid4()),
                "text": answer if line["region"] == reg else "Բ"}
        r = client.put(f"/api/claims/{cid}/lines/{line['region']}", json=body,
                       headers=as_("carol"))
        assert r.status_code == 200, r.text
    assert r.json()["claim_state"] == "done"
    (sub,) = _sql(pool, "SELECT max(id) AS id FROM submission WHERE region = %s", reg)
    _sql(pool, "INSERT INTO grown_answer (region, book, page, answer, raw, submission, source, "
         "verified) VALUES (%s, 'tonatsoyts', %s, %s, %s, %s, %s, '{\"verdict\": \"agree\"}')",
         reg, page, answer, answer, sub["id"], f"grown/page_{page}.json")


@pytest.fixture
def served(client, pool) -> None:
    """A real item open to bob (alice's change on p520), bob trusted, carol an admin who
    did p521 and p522 in pass A, one grown answer (p521's first line), and every check
    drawn grown (``known_rate`` and ``grown_share`` 1)."""
    _audit_change(client, pool)
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _sql(pool, "UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    _grow(client, pool, L1, ANSWER, _readings(W1, W2, W3), 521)
    _config(pool, known_rate=1, grown_share=1)


def _config(pool, **values: float) -> None:
    for k, v in values.items():
        _sql(pool, "UPDATE config SET value = %s WHERE key = %s", json.dumps(v), k)


def _next(client, who: str = "bob") -> dict | None:
    r = client.get("/api/pick/next", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()["item"]


def _decide(client, item: dict, who: str = "bob", **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.post(f"/api/pick/{item['id']}", json=body, headers=as_(who))


def _count(pool, table: str, where: str = "true") -> int:
    return _sql(pool, f"SELECT count(*) AS n FROM {table} WHERE {where}")[0]["n"]


def _free(pool) -> None:
    """Every lease let go, so the next request leases afresh."""
    _sql(pool, "UPDATE pick_lease SET until = NULL")


# ------------------------------------------------------------------ the item


def test_two_wrong_readings_no_plant_and_no_decision(client, pool, served) -> None:
    item = _next(client)
    assert item["line_id"] == "p521.001"
    # the machine text (W1, the prefill) and the other wrong reading nearest the answer
    assert sorted(o["text"] for o in item["options"]) == sorted([W1, W2])
    assert all(o["marks"] for o in item["options"])  # highlighted as any item's
    pick = item["options"][0]
    r = _decide(client, item, key=pick["key"], seconds=4.5)
    assert r.status_code == 200, r.text
    (k,) = _sql(pool, "SELECT * FROM grown_item")
    assert (k["pick"], k["raw_text"], k["seconds"], k["matched"]) == (
        pick["key"], pick["text"], 4.5, False)
    assert k["distance"] == plants.lev(pick["text"], ANSWER)
    assert k["nearest"] == plants.lev(W1, ANSWER) == 1
    for table in ("decision", "plant", "known_item"):
        assert _count(pool, table) == 0, table
    assert _sql(pool, "SELECT until FROM pick_lease WHERE token = %s", item["id"])[0]["until"] is None
    assert _next(client)["line_id"] == "p520.001"  # answered: the real item comes next


def test_the_machine_text_and_the_nearest_other_wrong_reading() -> None:
    """G2-D4 (maintainer, 2026-12-23): every real item shows the machine text, and the
    public draft has it, so a grown check shows it too, beside the other wrong reading
    nearest the answer."""
    r = _readings(W1, W2, W3)
    for seed in range(5):
        opts = grown.make(ANSWER, W3, r, random.Random(seed))
        assert {o["text"]: o["src"] for o in opts} == {W3: "machine", W1: "wrong"}
    assert grown.make(ANSWER, W1, r, random.Random(0))[0]["text"] in (W1, W2)
    for prefill in (None, ANSWER, "Եւ $"):  # missing, right, or unlisted: no item
        assert grown.make(ANSWER, prefill, r, random.Random(0)) is None
    assert grown.make(ANSWER, W1, _readings(W1, W1, ANSWER), random.Random(0)) is None


def test_typed_right_is_matched_and_a_retry_returns_the_first(client, pool, served) -> None:
    item = _next(client)
    cid = str(uuid.uuid4())
    first = _decide(client, item, client_id=cid, text=ANSWER).json()
    assert _decide(client, item, client_id=cid, text=W2).json() == first
    (k,) = _sql(pool, "SELECT * FROM grown_item")
    assert (k["pick"], k["matched"], k["distance"], k["nearest"]) == (None, True, 0, 1)
    assert k["client_id"] == uuid.UUID(cid) and _count(pool, "alert") == 0
    r = _decide(client, item, text=ANSWER)
    assert r.status_code == 409  # the lease is spent


def test_a_check_looks_like_any_item(client, pool, served) -> None:
    item = _next(client)
    _config(pool, known_rate=0)
    real = _next(client, "carol")
    assert (item["line_id"], real["line_id"]) == ("p521.001", "p520.001")
    assert _shape(item) == _shape(real)
    for it in (item, real):
        assert len(it["id"]) == 32 and int(it["id"], 16) >= 0
        assert len(it["options"]) == 2 and all(o["typos"] == [] for o in it["options"])
    for o in item["options"] + real["options"]:
        assert set(o) == {"key", "text", "marks", "typos"}
    assert client.get(f"/api/pick/{item['id']}/image", headers=as_("bob")).status_code == 200
    r = _decide(client, item, key=item["options"][0]["key"])
    s = _decide(client, real, who="carol", key=real["options"][0]["key"])
    assert set(r.json()) == set(s.json())


# ------------------------------------------------------------------ the mix


def test_the_share_picks_the_kind_and_either_stands_in_for_the_other(
    client, pool, served
) -> None:
    _gold(pool, GOLD, readings=_readings(ANSWER, W1, W3), done_by=None)  # p521: done
    _config(pool, grown_share=0)
    assert _next(client)["line_id"] == "p521.002"  # a planted check
    assert _count(pool, "known_item") == 1 and _count(pool, "grown_item") == 0
    _sql(pool, "DELETE FROM known_item")
    _sql(pool, "DELETE FROM gold")
    _free(pool)
    assert _next(client)["line_id"] == "p521.001"  # no planted one can be made: grown
    _sql(pool, "DELETE FROM grown_item")
    _sql(pool, "UPDATE grown_answer SET withdrawn = 'changed', withdrawn_at = now()")
    _gold(pool, GOLD, readings=_readings(ANSWER, W1, W3), done_by=None)
    _config(pool, grown_share=1)
    _free(pool)
    assert _next(client)["line_id"] == "p521.002"  # no grown one open: planted


def test_the_share_is_seeded_at_one_half(pool, seeded) -> None:
    assert _sql(pool, "SELECT value FROM config WHERE key = 'grown_share'")[0]["value"] == 0.5


def test_at_most_one_unanswered_of_either_kind(client, pool, served) -> None:
    _gold(pool, GOLD, readings=_readings(ANSWER, W1, W3), done_by=None)
    first = _next(client)  # grown
    _config(pool, grown_share=0)
    _free(pool)
    assert _next(client)["id"] == first["id"]  # unanswered: the same one, no planted drawn
    assert _count(pool, "known_item") == 0
    assert _decide(client, first, text=ANSWER).status_code == 200
    planted = _next(client)
    assert planted["line_id"] == "p521.002"
    _config(pool, grown_share=1)
    _grow(client, pool, L2, ANSWER2, _readings(V1, V2, V2), 522)
    _free(pool)
    assert _next(client)["id"] == planted["id"]  # and the other way round
    assert _count(pool, "grown_item") == 1


def test_never_twice_and_never_while_no_real_item_is_open(client, pool, served) -> None:
    _grow(client, pool, L2, ANSWER2, _readings(V1, V2, V2), 522)
    seen = []
    for _ in range(2):
        item = _next(client)
        seen.append(item["line_id"])
        assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200
    assert sorted(seen) == ["p521.001", "p522.001"]
    assert _next(client)["line_id"] == "p520.001"  # each line once: the real item
    _sql(pool, "DELETE FROM grown_item")
    _sql(pool, "UPDATE region SET grp = 'flagged' WHERE region = %s", region(520, 1))
    _sql(pool, "DELETE FROM pick_lease")
    _sql(pool, "INSERT INTO decision (client_id, item, region, contributor, choice, text, "
         "raw_text, fix, stratum) SELECT gen_random_uuid(), 'audit:' || max(s.id), %s, "
         "%s, 'change', 'x', 'x', false, 'single' FROM submission s WHERE s.region = %s",
         region(520, 1), _id(pool, "carol"), region(520, 1))
    assert _next(client) is None  # no real item open: never a check alone
    assert _count(pool, "grown_item") == 0


def test_never_to_whoever_did_the_page_nor_on_a_page_i_claimed(client, pool, served) -> None:
    """Every R0 page is the maintainer's, so the maintainer, who typed the answers, never
    gets one; nor does anyone on a page they have claimed, released or lapsed too."""
    assert _next(client, "carol")["line_id"] == "p520.001"
    assert _count(pool, "grown_item") == 0
    _free(pool)
    _sql(pool, "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
         "VALUES ('tonatsoyts', 521, 'B', %s, 'released', now())", _id(pool, "bob"))
    assert _next(client)["line_id"] == "p520.001"
    assert _count(pool, "grown_item") == 0


@pytest.mark.parametrize("why", ["withdrawn", "practice", "released", "saved again", "decided"])
def test_never_drawn_and_never_served_on_a_line_that_left(client, pool, served, why) -> None:
    """A withdrawn answer, a practice page, a page a release published, a line saved again
    since its answer grew, or one decided: never drawn, and an unanswered one drawn before
    is never served afterwards."""
    item = _next(client)
    assert item["line_id"] == "p521.001"
    changes = {
        "withdrawn": "UPDATE grown_answer SET withdrawn = 'wrong', withdrawn_at = now()",
        "practice": "INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 521, 0)",
        "released": "INSERT INTO release (name, kind, book, pages) "
                    "VALUES ('r1', 'release', 'tonatsoyts', '{521}')",
        "saved again": "INSERT INTO submission (client_id, claim, region, contributor, pass, "
                       "text, raw_text, status) SELECT gen_random_uuid(), claim, region, "
                       "contributor, pass, text, raw_text, status FROM submission "
                       "WHERE id = (SELECT submission FROM grown_answer)",
        "decided": "INSERT INTO decision (client_id, item, region, contributor, choice, "
                   "text, raw_text, fix, stratum) VALUES (gen_random_uuid(), 'report:0', "
                   f"'{L1}', 1, 'report', 'x', 'x', true, NULL)",
    }
    _sql(pool, changes[why])
    _free(pool)
    assert _next(client)["line_id"] == "p520.001"  # the real item, not the check
    _sql(pool, "DELETE FROM grown_item")
    _sql(pool, "DELETE FROM pick_lease WHERE left(item, 6) = 'grown:'")
    _free(pool)
    assert _next(client)["line_id"] == "p520.001"
    assert _count(pool, "grown_item") == 0


def test_planted_checks_skip_released_pages_too(client, pool, served) -> None:
    _sql(pool, "UPDATE grown_answer SET withdrawn = 'changed', withdrawn_at = now()")
    _gold(pool, GOLD, readings=_readings(ANSWER, W1, W3), done_by=None)
    _sql(pool, "INSERT INTO release (name, kind, book, pages) "
         "VALUES ('r1', 'release', 'tonatsoyts', '{521}')")
    assert _next(client)["line_id"] == "p520.001"
    assert _count(pool, "known_item") == 0
    _sql(pool, "DELETE FROM release")
    _free(pool)
    item = _next(client)
    assert item["line_id"] == "p521.002"
    _sql(pool, "INSERT INTO release (name, kind, book, pages) "
         "VALUES ('r1', 'release', 'tonatsoyts', '{521}')")
    _free(pool)
    assert _next(client)["id"] != item["id"]  # drawn before: never served now


def test_the_draw_keeps_to_the_chosen_book(client, pool, served) -> None:
    """Only answers of the decider's chosen book (``claims.chosen_book``), as
    ``known.draw`` since serving by book."""
    with pool.connection() as c:
        load_ch(c, 101, 1)  # the Ճաշոց served too
        bob = c.execute("SELECT * FROM contributor WHERE uid = 'bob'").fetchone()
        assert grown.draw(c, {**bob, "book": CH}, random.Random(0)) is None
        assert grown.draw(c, {**bob, "book": "tonatsoyts"}, random.Random(0)) is not None
        c.rollback()


# ------------------------------------------------------------------ the exclusions


def test_a_line_i_had_as_a_check_never_comes_as_a_real_item(client, pool, served) -> None:
    assert _next(client)["line_id"] == "p521.001"  # unanswered
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'alice'")
    r = client.post("/api/admin/lines/p521.001/reports", json={"text": W3},
                    headers=as_("carol"))
    assert r.status_code == 200, r.text
    with pool.connection() as c:
        mine = lambda uid: {it["region"] for it in adjudicate._mine(  # noqa: E731
            c, c.execute("SELECT * FROM contributor WHERE uid = %s", (uid,)).fetchone())}
        assert L1 not in mine("bob") and L1 in mine("alice")


def test_a_page_with_my_check_is_never_served_to_me_for_review(client, pool, served) -> None:
    _next(client)
    sql = f"SELECT p.page FROM page p WHERE {claims.CHECKED_PAGE}"
    with pool.connection() as c:
        assert [r["page"] for r in c.execute(sql, {"me": _id(pool, "bob")})] == [521]
        assert c.execute(sql, {"me": _id(pool, "alice")}).fetchall() == []


def test_promote_practice_refuses_a_page_with_an_unanswered_grown_check(
    client, pool, served
) -> None:
    _next(client)
    with pool.connection() as c:
        (got,) = cli.promote_practice(c, None, [521])
    assert "1 unanswered grown check(s)" in got["problems"]
    _sql(pool, "UPDATE grown_answer SET withdrawn = 'changed', withdrawn_at = now()")
    with pool.connection() as c:
        (got,) = cli.promote_practice(c, None, [521])
    assert not any("grown" in p for p in got["problems"])  # never served now


# ------------------------------------------------------------------ for the person


def test_nothing_on_home_in_results_or_the_miss_window(client, pool, served) -> None:
    for _ in range(3):
        item = _next(client)
        if item["line_id"] != "p521.001":
            break
        assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200
    decide = client.get("/api/progress", headers=as_("bob")).json()["decide"]
    assert decide == {"count": 1, "checks": {"found": 0, "of": 0}}
    assert client.get("/api/pick/checks", headers=as_("bob")).json() == []
    with pool.connection() as c:
        assert claims.recent_plants(c, _id(pool, "bob")) == []
    assert _count(pool, "alert", "kind = 'plant misses'") == 0
    d = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()
    bob = next(p for p in d["contributors"] if p["first_name"] == "Bob")
    assert bob["checks"] == {"found": 0, "of": 0} and bob["plants"]["scored"] == 0
    assert d["both_wrong"]["known"] == {"plants": 0, "undone": 0}


def test_a_miss_alerts_the_maintainer_naming_the_item_never_the_text(
    client, pool, served, caplog
) -> None:
    item = _next(client)
    with caplog.at_level(logging.WARNING, logger="labeler"):
        assert _decide(client, item, text=W3).status_code == 200
    (a,) = _sql(pool, "SELECT * FROM alert")
    (k,) = _sql(pool, "SELECT id FROM grown_item")
    assert (a["kind"], a["page"]) == ("grown disagreement", 521)
    assert a["detail"] == {"grown_item": k["id"], "region": L1}
    (line,) = [json.loads(r.message) for r in caplog.records if "alert" in r.message]
    assert line["summary"] == (
        "Bob (contributor 2): a check in the queue disagrees with its grown answer — "
        "p521 (printed 517), line p521.001")
    for text in (ANSWER, W1, W2, W3):
        assert text not in caplog.text and text not in json.dumps(a["detail"])


# ------------------------------------------------------------------ never a decision


def test_an_answer_changes_neither_the_export_nor_certainty(
    client, pool, served, tmp_path: Path
) -> None:
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
    _grow(client, pool, L2, ANSWER2, _readings(V1, V2, V2), 522)
    run(pool, tmp_path)
    alerts = Path("private/rel/alerts.jsonl")

    def files() -> dict:
        got = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*.json*")}
        return got, got.pop(alerts)

    before, quiet = files()
    assert any(p.name == "certainty.json" for p in before) and len(before) > 3
    item = _next(client)
    right = ANSWER if item["line_id"] == "p521.001" else ANSWER2
    assert _decide(client, item, text=right).status_code == 200  # matched
    item = _next(client)
    assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200  # missed
    run(pool, tmp_path)
    after, loud = files()
    assert after == before
    # the private export's alerts gain the miss's alert only (``grown disagreement``)
    assert loud.startswith(quiet) and loud[len(quiet):].count(b"\n") == 1
    assert b'"grown disagreement"' in loud[len(quiet):]


# ------------------------------------------------------------------ the admin page


def test_the_tile_sets_real_errors_against_the_planted_checks(
    client, pool, served, monkeypatch
) -> None:
    _grow(client, pool, L2, ANSWER2, _readings(V1, V2, V2), 522)
    for _ in range(2):  # both grown checks missed, drawn in either order
        item = _next(client)
        text = W3 if item["line_id"] == "p521.001" else V1
        assert _decide(client, item, text=text).status_code == 200
    _gold(pool, GOLD, readings=_readings(ANSWER, W1, W3), done_by=None)
    item = _next(client)
    assert item["line_id"] == "p521.002"
    assert _decide(client, item, text=ANSWER).status_code == 200  # the plant undone
    # the same weeks (G2-D1): a planted check bob answered before his first grown check
    # was drawn, and one by alice, who has answered none, are no part of the baseline
    for uid, caught, when in (("bob", False, "now() - interval '1 day'"), ("alice", False, "now()")):
        _sql(pool, "INSERT INTO known_item (region, contributor, type, at, original, planted, "
             "shown, shown_pos, raw_text, answered_at, caught) VALUES (%s, %s, 'confusable', "
             f"'{{}}', 'ա', 'ո', 'ո', 0, 'ո', {when}, %s)", region(522, 1), _id(pool, uid), caught)
    monkeypatch.setattr(admin, "GROWN_TARGET", 2)  # the rule's reading once n reaches it
    g = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["grown"]
    upper = clopper_pearson_upper(0, 2, 0.05)
    assert {k: g[k] for k in ("answered", "matched", "lines", "left_out", "target")} == {
        "answered": 2, "matched": 0, "lines": 2, "left_out": 0, "target": 2}
    assert g["upper"] == pytest.approx(upper) and upper < 1
    assert g["planted"] == {"deciders": 1, "checks": 1, "undone": 1, "c": 1.0}
    assert g["reading"] == "plants easier" and g["pass_a_c"] is None
    first = next(i for i in g["items"] if i["line_id"] == "p521.001")
    assert (first["line_id"], first["save"], first["answer"], first["matched"]) == (
        "p521.001", W3, ANSWER, False)
    assert (first["distance"], first["nearest"], first["picked"]) == (
        plants.lev(W3, ANSWER), 1, False)
    _sql(pool, "UPDATE grown_item SET matched = true")
    g = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["grown"]
    assert (g["matched"], g["upper"], g["reading"]) == (2, 1.0, "not shown")
    _sql(pool, "UPDATE grown_answer SET withdrawn = 'wrong', withdrawn_at = now() "
         "WHERE region = %s", L1)
    g = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["grown"]
    assert (g["answered"], g["left_out"], len(g["items"])) == (1, 1, 2)
    assert g["reading"] == "collect more"  # n below the target (G2-D5)


def test_the_tile_reads_collect_more_below_fourteen(client, pool, served) -> None:
    for text in (W3,):
        item = _next(client)
        assert _decide(client, item, text=text).status_code == 200
    g = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["grown"]
    assert (g["answered"], g["target"], g["reading"]) == (1, 14, "collect more")


def test_the_tile_with_nothing_answered(client, pool, served) -> None:
    g = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["grown"]
    assert (g["answered"], g["upper"], g["reading"], g["items"]) == (
        0, None, "collect more", [])
    assert g["planted"] == {"deciders": 0, "checks": 0, "undone": 0, "c": None}


# ------------------------------------------------------------------ withdraw-grown


def test_withdraw_grown_marks_a_loaded_answer_wrong_and_logs_it(
    client, pool, served, pg_url, monkeypatch, capsys, caplog
) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    item = _next(client)
    assert _decide(client, item, text=W3).status_code == 200
    with pytest.raises(NotFound, match="no grown answer is loaded for p522.001"):
        cli.main(["withdraw-grown", "p522.001", "--wrong"])
    with pytest.raises(Invalid, match="a chashots line, not tonatsoyts's"):
        cli.main(["withdraw-grown", "ch:p101.001", "--wrong"])
    with pytest.raises(SystemExit):  # --wrong is required: the one reason it takes
        cli.main(["withdraw-grown", "p521.001"])
    capsys.readouterr()
    with caplog.at_level(logging.WARNING, logger="labeler"):
        cli.main(["withdraw-grown", "p521.001", "--wrong"])
    assert json.loads(capsys.readouterr().out) == {
        "line_id": "p521.001", "region": L1, "withdrawn": "wrong", "was": None}
    (row,) = _sql(pool, "SELECT withdrawn, withdrawn_at FROM grown_answer")
    assert row["withdrawn"] == "wrong" and row["withdrawn_at"] is not None
    (logged,) = [json.loads(r.message) for r in caplog.records if "grown_withdrawn" in r.message]
    assert logged["grown_withdrawn"] == L1 and ANSWER not in caplog.text
    with pytest.raises(Conflict, match="withdrawn as wrong already"):
        cli.main(["withdraw-grown", "p521.001", "--wrong"])
    g = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["grown"]
    assert (g["answered"], g["left_out"]) == (0, 1)  # the check answered on it leaves


@pytest.mark.parametrize("was", ["changed", "practice"])
def test_withdraw_grown_turns_a_withdrawn_answer_wrong(
    client, pool, served, pg_url, monkeypatch, capsys, was
) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    _sql(pool, "UPDATE grown_answer SET withdrawn = %s, withdrawn_at = now()", was)
    cli.main(["withdraw-grown", "p521.001", "--wrong"])
    assert json.loads(capsys.readouterr().out)["was"] == was
    assert _sql(pool, "SELECT withdrawn FROM grown_answer")[0]["withdrawn"] == "wrong"


def test_withdraw_grown_on_another_books_line(pool, seeded, pg_url, monkeypatch, capsys) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    reg = ch_region(101, 1)
    with pool.connection() as c:
        load_ch(c, 101, 1)
        cid = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
            "VALUES (%s, 101, 'A', 1, 'done', now()) RETURNING id", (CH,)).fetchone()["id"]
        sub = c.execute(
            "INSERT INTO submission (client_id, claim, region, contributor, pass, text, "
            "raw_text, status) VALUES (gen_random_uuid(), %s, %s, 1, 'A', %s, %s, 'done') "
            "RETURNING id", (cid, reg, ANSWER, ANSWER)).fetchone()["id"]
        c.execute(
            "INSERT INTO grown_answer (region, book, page, answer, raw, submission, source, "
            "verified) VALUES (%s, %s, 101, %s, %s, %s, 'grown/page_101.json', '{}')",
            (reg, CH, ANSWER, ANSWER, sub))
    line = ids.line_id(CH, 101, 1)
    with pytest.raises(Invalid, match="not tonatsoyts's"):
        cli.main(["withdraw-grown", line, "--wrong"])
    cli.main(["withdraw-grown", line, "--wrong", "--book", CH])
    assert json.loads(capsys.readouterr().out) == {
        "line_id": line, "region": reg, "withdrawn": "wrong", "was": None}


def test_a_decider_whose_only_grown_answer_is_wrong_leaves_the_baseline(
    client, pool, served
) -> None:
    item = _next(client)
    assert _decide(client, item, text=W3).status_code == 200
    _sql(pool, "INSERT INTO known_item (region, contributor, type, at, original, planted, "
         "shown, shown_pos, raw_text, answered_at, caught) VALUES (%s, %s, 'confusable', "
         "'{}', 'ա', 'ո', 'ո', 0, 'ո', now(), true)", region(522, 1), _id(pool, "bob"))
    get = lambda: client.get(  # noqa: E731
        "/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["grown"]["planted"]
    assert get() == {"deciders": 1, "checks": 1, "undone": 1, "c": 1.0}
    _sql(pool, "UPDATE grown_answer SET withdrawn = 'wrong', withdrawn_at = now()")
    assert get() == {"deciders": 0, "checks": 0, "undone": 0, "c": None}


WEB = Path(__file__).resolve().parents[1] / "web"


def test_the_admin_page_shows_the_tile_beside_both_readings_wrong() -> None:
    html = (WEB / "admin.html").read_text()
    assert html.index('id="fold-both"') < html.index('id="fold-grown"') < html.index(
        'id="fold-acc"')
    assert "Real errors on the pick screen" in html
    for t in ("grown-sum", "grown-count", "grown-reading", "grown-detail", "grown-items"):
        assert f'id="{t}"' in html, t
    js = (WEB / "admin.js").read_text()
    assert "function grownChecks(d)" in js and "grownChecks(DATA);" in js


# ------------------------------------------------------------------ the schema


def test_the_running_revisions_check_writes_still_work(pool, seeded) -> None:
    """``init-db`` runs before the deploy, so the revision before G2 (115fcc4) runs on
    this schema for a while: its writes to the tables the pick screen's checks use,
    verbatim (known.py:144, :149, :152 and :236, adjudicate.py:283 at 115fcc4), still
    work, and its next item reads ``config`` as before."""
    with pool.connection() as c:
        reg, bob = region(522, 1), c.execute(
            "SELECT id FROM contributor WHERE uid = 'bob'").fetchone()["id"]
        c.execute("INSERT INTO gold (region, answer, source) VALUES (%s, 'Գ', 'made-up')",
                  (reg,))
        k = c.execute(
            "INSERT INTO known_item (region, contributor, type, at, original, planted) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (reg, bob, "confusable", json.dumps({"k1": 0}), "Գ", "Դ"),
        ).fetchone()
        lease = c.execute(
            "INSERT INTO pick_lease (item, region, options) VALUES (%s, %s, %s) RETURNING *",
            (f"known:{k['id']}", reg, json.dumps([{"key": "k1", "text": "Դ", "src": "answer"}])),
        ).fetchone()
        c.execute("UPDATE known_item SET lease = %s WHERE id = %s", (lease["id"], k["id"]))
        c.execute(
            "INSERT INTO pick_lease (item, region, options) VALUES (%s, %s, %s) "
            "ON CONFLICT (item) DO NOTHING",
            ("audit:1", region(520, 1), json.dumps([])),
        )
        c.execute(
            """UPDATE known_item SET client_id = %s, pick = %s, raw_text = %s, seconds = %s,
                  answered_at = now(), caught = %s, shown = %s, shown_pos = %s, side = %s
           WHERE id = %s RETURNING *""",
            (str(uuid.uuid4()), "k1", "Դ", 1.0, False, "Դ", 0, "answer", k["id"]),
        )
        assert float(claims.config(c)["known_rate"]) == 0.1


def test_the_schema_applies_again_over_grown_items(client, pool, served) -> None:
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200
    _config(pool, grown_share=0.25)
    with pool.connection() as c:
        before = c.execute("SELECT * FROM grown_item").fetchall()
        db.apply_schema(c)
        assert c.execute("SELECT * FROM grown_item").fetchall() == before
        share = c.execute("SELECT value FROM config WHERE key = 'grown_share'").fetchone()
        assert share["value"] == 0.25  # a share set since is kept
        with pytest.raises(psycopg.errors.UniqueViolation):  # each line once a decider
            c.execute("INSERT INTO grown_item (region, contributor) "
                      "SELECT region, contributor FROM grown_item")
