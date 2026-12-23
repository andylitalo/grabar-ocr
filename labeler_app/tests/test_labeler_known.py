"""R1-2, known-answer items (docs/phase_12_hosted_labeler.md, "R1 design"; maintainer,
2026-12-11): a gold line on the pick screen with two readings that carry the same plant,
mixed into the trusted queue at ``known_rate`` while a real item is open, scored like a
plant, never a decision. The texts here are made up."""

from __future__ import annotations

import json
import logging
import random
import threading
import time
import uuid
from pathlib import Path

import psycopg
import pytest
from grabar_shared.text import fold
from labeler_fixtures import as_, region
from test_labeler_export import plan_file, run
from test_labeler_trusted import _audit_change, _id, _sql

from labeler import adjudicate, cli, db, known, plants
from labeler.errors import Conflict

G1, G2 = region(522, 1), region(521, 1)
ANSWER = fold("Եւ ասէ ցնոսա զայս։")
WRONG = fold("Եւ ասե ցնոսա զայս։")  # one letter from the answer: the nearest
FAR = fold("Եվ ասե ցնոսա զայա։")  # farther


@pytest.fixture
def queue(client, pool) -> None:
    """A real item open to bob (alice's change on p520), bob trusted, one gold line
    (p522's first) with a wrong reading, and every chance a check (``known_rate`` 1)."""
    _audit_change(client, pool)
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _gold(pool, G1)
    _rate(pool, 1)


def _gold(
    pool, reg: str, answer: str = ANSWER, readings: dict | None = None, done_by: str | None = "alice"
) -> None:
    """A gold line on ``reg``, on a page whose pass A ``done_by`` has done (checks come
    only from those), unless it is done already or ``done_by`` is None."""
    readings = readings or {"trio": {"a": ANSWER, "b": WRONG}, "engines": {"t": FAR}}
    _sql(pool, "UPDATE region SET prefill = %s, readings = %s WHERE region = %s",
         answer, json.dumps(readings), reg)
    _sql(pool, "INSERT INTO gold (region, answer, source) VALUES (%s, %s, 'made-up')", reg, answer)
    if done_by is not None:
        _sql(pool, "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
             "SELECT r.book, r.page, 'A', k.id, 'done', now() FROM region r, contributor k "
             "WHERE r.region = %s AND k.uid = %s AND NOT EXISTS (SELECT 1 FROM claim c "
             "WHERE c.book = r.book AND c.page = r.page AND c.pass = 'A' "
             "AND c.state = 'done')", reg, done_by)


def _rate(pool, rate: float) -> None:
    _sql(pool, "UPDATE config SET value = %s WHERE key = 'known_rate'", json.dumps(rate))


def _next(client, who: str = "bob") -> dict | None:
    r = client.get("/api/pick/next", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()["item"]


def _decide(client, item: dict, who: str = "bob", **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.post(f"/api/pick/{item['id']}", json=body, headers=as_(who))


def _row(pool) -> dict:
    (k,) = _sql(pool, "SELECT * FROM known_item")
    return k


def _tie(item: dict, k: dict) -> str:
    """The first option's text with a third letter where the plant is: as far from the
    reading with the plant undone as from the reading shown, a tie."""
    o = item["options"][0]
    pos = k["at"][o["key"]]
    third = next(c for c in "ՖՔՓ" if c not in (k["original"], k["planted"]))
    return o["text"][:pos] + third + o["text"][pos + len(k["planted"]) :]


# ------------------------------------------------------------------ the item


def test_the_nearest_wrong_reading_trio_first_on_a_tie_and_none_when_all_are_right() -> None:
    near = {"trio": {"a": ANSWER, "b": FAR}, "engines": {"t": WRONG, "u": None}}
    assert known.wrong_reading(near, ANSWER) == WRONG
    tie = {"trio": {"a": WRONG}, "engines": {"t": fold("Եւ ասէ ցնոսա զայա։")}}
    assert known.wrong_reading(tie, ANSWER) == WRONG
    assert known.wrong_reading({"trio": {"a": ANSWER}, "engines": {"t": ANSWER}}, ANSWER) is None
    unlisted = {"trio": {"a": "Եւ ասէ ցնոսա զայս։ $"}, "engines": {}}
    assert known.wrong_reading(unlisted, ANSWER) is None


def test_both_readings_carry_the_same_plant_in_their_shared_part() -> None:
    for seed in range(20):
        opts, plant, at = known.make(ANSWER, {"trio": {"a": WRONG}}, random.Random(seed))
        by = {o["src"]: o for o in opts}
        assert set(by) == {"answer", "wrong"}
        for src, text in (("answer", ANSWER), ("wrong", WRONG)):
            o = by[src]
            assert o["text"] == plants.apply_at(plant, text, at[o["key"]]) != text
    assert known.make(ANSWER, {"trio": {"a": ANSWER}}, random.Random(0)) is None


def _shape(x):
    """A value's shape: its keys, and the kind of each value, all the way down."""
    if isinstance(x, dict):
        return {k: _shape(v) for k, v in x.items()}
    if isinstance(x, list):
        kinds = [_shape(v) for v in x]
        return ["list", kinds[0] if kinds else None]
    return type(x).__name__


def test_a_check_looks_like_any_item(client, pool, queue) -> None:
    """Field by field (orchestrator, 2026-12-11): the same keys and the same kinds of
    value, and an id that is the same kind of random token, whose order says nothing."""
    item = _next(client)
    assert item["line_id"] == "p522.001"
    _rate(pool, 0)  # carol sees the real item: the same fields, the options alike
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'carol'")
    real = _next(client, "carol")
    assert real["line_id"] == "p520.001"
    assert _shape(item) == _shape(real)
    for it in (item, real):
        assert len(it["id"]) == 32 and int(it["id"], 16) >= 0  # a token, not a serial id
        assert len(it["options"]) == 2 and all(o["typos"] == [] for o in it["options"])
        assert it["region"].startswith(f"p{it['page']['page']}/")
    for o in item["options"] + real["options"]:
        assert set(o) == {"key", "text", "marks", "typos"}
    assert {o["text"] for o in item["options"]} != {ANSWER, WRONG}  # both planted
    assert client.get(f"/api/pick/{item['id']}/image", headers=as_("bob")).status_code == 200
    r, s = _decide(client, item, key=item["options"][0]["key"]), _decide(
        client, real, who="carol", key=real["options"][0]["key"]
    )
    assert set(r.json()) == set(s.json())


# ------------------------------------------------------------------ the mix


def test_no_check_while_no_real_item_is_open(client, pool) -> None:
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _gold(pool, G1)
    _rate(pool, 1)
    assert _next(client) is None
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 0


def test_at_most_one_unanswered_served_first_and_each_gold_line_once(client, pool, queue) -> None:
    _gold(pool, G2)
    first = _next(client)
    assert _next(client)["id"] == first["id"]  # unanswered: the same one again
    _sql(pool, "UPDATE pick_lease SET until = now() - interval '1 minute' WHERE token = %s",
         first["id"])
    assert _next(client)["id"] == first["id"]  # lapsed: still the one, before anything new
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 1
    assert _decide(client, first, key=first["options"][0]["key"]).status_code == 200
    second = _next(client)
    assert {first["line_id"], second["line_id"]} == {"p522.001", "p521.001"}
    assert _decide(client, second, key=second["options"][0]["key"]).status_code == 200
    assert _next(client)["line_id"] == "p520.001"  # no gold line left for bob: the real one
    assert _sql(pool, "SELECT count(*) AS n FROM decision")[0]["n"] == 0


def test_rate_zero_never_draws_one(client, pool, queue) -> None:
    _rate(pool, 0)
    assert _next(client)["line_id"] == "p520.001"
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 0


def test_the_rate_is_seeded_at_ten_percent(pool, seeded) -> None:
    assert _sql(pool, "SELECT value FROM config WHERE key = 'known_rate'")[0]["value"] == 0.1


def test_my_held_real_item_comes_before_a_check(client, pool, queue) -> None:
    _rate(pool, 0)
    real = _next(client)
    _rate(pool, 1)
    assert _next(client)["id"] == real["id"]
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 0


def test_never_on_a_page_i_claimed_nor_a_practice_page(client, pool, queue) -> None:
    _sql(pool, "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
         "VALUES ('tonatsoyts', 522, 'A', %s, 'released', now())", _id(pool, "bob"))
    assert _next(client)["line_id"] == "p520.001"
    _gold(pool, G2)
    _sql(pool, "INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 521, 1)")
    _sql(pool, "UPDATE pick_lease SET until = NULL")
    assert _next(client)["line_id"] == "p520.001"
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 0


def test_only_pages_whose_pass_a_someone_else_did(client, pool, queue) -> None:
    """Orchestrator, 2026-12-11: a check comes, as a real item does, from a page whose
    pass A is done, by someone other than the decider."""
    _sql(pool, "DELETE FROM claim WHERE page = 522")
    _gold(pool, G2, done_by=None)  # p521: no pass A yet
    assert _next(client)["line_id"] == "p520.001"
    _sql(pool, "UPDATE pick_lease SET until = NULL")
    _sql(pool, "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
         "VALUES ('tonatsoyts', 521, 'A', %s, 'active', now() + interval '1 day')",
         _id(pool, "carol"))
    assert _next(client)["line_id"] == "p520.001"  # p521 in progress: still not
    _sql(pool, "UPDATE pick_lease SET until = NULL")
    _sql(pool, "UPDATE claim SET state = 'done' WHERE page = 521")
    assert _next(client)["line_id"] == "p521.001"  # done by carol: now


def test_a_page_with_my_check_is_never_served_to_me(client, pool, queue) -> None:
    """Orchestrator, 2026-12-11: a check showed its gold line's answer among the readings,
    so its page is never the decider's to review. Pass A has done it already, so a claim
    by number reads as any done page's; and were it free again (pass B, once built, serves
    through the same condition), it is still never served to them, but is to others."""
    item = _next(client)
    assert item["line_id"] == "p522.001"
    r = client.post("/api/claims", json={"page": 522}, headers=as_("bob"))
    assert r.status_code == 409 and r.json()["detail"] == "page 522 is done"
    assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200
    _sql(pool, "DELETE FROM claim WHERE page IN (521, 522)")  # 522 free again
    _sql(pool, "UPDATE contributor SET role = 'contributor' WHERE uid = 'bob'")
    r = client.post("/api/claims", json={}, headers=as_("bob"))
    assert r.json()["claim"]["page"] == 521  # never 522
    _sql(pool, "UPDATE claim SET state = 'done' WHERE page = 521")
    assert client.post("/api/claims", json={}, headers=as_("bob")).status_code == 404
    assert client.post("/api/claims", json={}, headers=as_("carol")).json()["claim"]["page"] == 522


def test_a_line_i_had_as_a_check_never_comes_as_a_real_item(client, pool, queue) -> None:
    """F3, one order: a check on a line, then a real change on it, which goes to others."""
    assert _next(client)["line_id"] == "p522.001"  # the check, unanswered
    _change(client, pool, 522, G1, WRONG)
    _sql(pool, "UPDATE pick_lease SET until = NULL")
    assert client.get("/api/progress", headers=as_("bob")).json()["decide"]["count"] == 1
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'carol'")
    assert client.get("/api/progress", headers=as_("carol")).json()["decide"]["count"] == 2


def test_a_line_i_decided_is_never_a_check(client, pool) -> None:
    """F3, the other order: a real change decided on a gold line, then no check on it."""
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _gold(pool, G1, done_by=None)
    _change(client, pool, 522, G1, WRONG)
    _rate(pool, 0)
    item = _next(client)
    assert item["line_id"] == "p522.001"
    assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200
    _audit_change(client, pool)  # a real item open again, on p520
    _rate(pool, 1)
    assert _next(client)["line_id"] == "p520.001"
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 0


def test_a_line_with_an_open_real_item_is_never_a_check(client, pool) -> None:
    """A real change on a gold line, open to the decider: no check is drawn on it (it
    would come as a check and as a real item at once)."""
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _gold(pool, G1, done_by=None)
    _change(client, pool, 522, G1, WRONG)
    _rate(pool, 1)
    assert _next(client)["line_id"] == "p522.001"  # the real item, not a check
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 0


def _change(client, pool, page: int, reg: str, text: str) -> None:
    """``reg`` an audit line of ``page``, changed to ``text`` by alice on a done page."""
    _sql(pool, "DELETE FROM claim WHERE page = %s AND state = 'done' AND NOT EXISTS "
         "(SELECT 1 FROM submission s WHERE s.claim = claim.id)", page)
    _sql(pool, "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s "
         "THEN 0.01 ELSE 0.9 END WHERE page = %s", reg, page)
    r = client.post("/api/claims", json={"page": page}, headers=as_("alice"))
    assert r.status_code == 200, r.text
    cid = r.json()["claim"]["id"]
    body = {"client_id": str(uuid.uuid4()), "text": text}
    r = client.put(f"/api/claims/{cid}/lines/{reg}", json=body, headers=as_("alice"))
    assert r.json()["claim_state"] == "done"


def test_pending_skips_a_retired_line_and_a_page_claimed_since(client, pool, queue) -> None:
    _gold(pool, G2)
    first = _next(client)
    reg = G1 if first["line_id"] == "p522.001" else G2
    _sql(pool, "UPDATE region SET state = 'retired', retired_at = now() WHERE region = %s", reg)
    second = _next(client)  # the retired one isn't served: a new one is drawn
    assert second["line_id"] not in (first["line_id"], "p520.001")
    page = int(second["line_id"][1:4])
    _sql(pool, "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
         "VALUES ('tonatsoyts', %s, 'B', %s, 'active', now() + interval '1 day')",
         page, _id(pool, "bob"))
    assert _next(client)["line_id"] == "p520.001"  # its page claimed since: not served
    assert _sql(pool, "SELECT count(*) AS n FROM known_item WHERE answered_at IS NULL")[0]["n"] == 2


def test_home_counts_real_items_only(client, pool, queue) -> None:
    _next(client)
    decide = client.get("/api/progress", headers=as_("bob")).json()["decide"]
    assert decide == {"count": 1, "checks": {"found": 0, "of": 0}}  # no line named


# ------------------------------------------------------------------ scoring


def test_a_pick_keeps_the_plant_and_is_no_decision(client, pool, queue) -> None:
    item = _next(client)
    r = _decide(client, item, key=item["options"][1]["key"], seconds=3.5)
    assert r.status_code == 200, r.text
    k = _row(pool)
    assert (k["caught"], k["pick"], k["seconds"]) == (False, item["options"][1]["key"], 3.5)
    assert k["shown"] == item["options"][1]["text"] and k["answered_at"] is not None
    assert _sql(pool, "SELECT count(*) AS n FROM decision")[0]["n"] == 0
    assert _sql(pool, "SELECT until FROM pick_lease WHERE token = %s", item["id"])[0]["until"] is None


def test_typing_the_line_right_undoes_the_plant(client, pool, queue) -> None:
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200
    k = _row(pool)
    assert k["caught"] is True and k["pick"] is None and k["raw_text"] == ANSWER


def test_the_side_scored_against_is_recorded(client, pool, queue) -> None:
    _gold(pool, G2)
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200
    item = _next(client)
    assert _decide(client, item, text=WRONG).status_code == 200
    item_rows = _sql(pool, "SELECT raw_text, side FROM known_item ORDER BY id")
    assert [(r["raw_text"], r["side"]) for r in item_rows] == [(ANSWER, "answer"), (WRONG, "wrong")]
    with pool.connection() as c:  # a pick records the picked option's side
        lease = c.execute("SELECT options FROM pick_lease WHERE item LIKE 'known:%%' "
                          "ORDER BY id LIMIT 1").fetchone()
    assert {o["src"] for o in lease["options"]} == {"answer", "wrong"}


def test_a_tie_is_a_miss(client, pool, queue) -> None:
    item = _next(client)
    k = _sql(pool, "SELECT * FROM known_item")[0]
    assert _decide(client, item, text=_tie(item, k)).status_code == 200
    assert _row(pool)["caught"] is False


def test_an_empty_or_unlisted_answer_is_refused_and_a_retry_returns_the_first(
    client, pool, queue
) -> None:
    item = _next(client)
    assert _decide(client, item, text="  ").status_code == 422
    assert _decide(client, item, text="Եւ $").status_code == 422
    assert _decide(client, item, key="nope").status_code == 422
    cid = str(uuid.uuid4())
    first = _decide(client, item, client_id=cid, text=ANSWER).json()
    assert _decide(client, item, client_id=cid, text=ANSWER).json() == first
    assert first["text"] == ANSWER and first["region"] == G1
    assert _decide(client, item, client_id=cid, text=ANSWER, who="carol").status_code == 409
    assert _decide(client, item, text=ANSWER).status_code == 409  # answered: lease let go


def test_a_miss_enters_the_window_and_alerts_with_the_others(
    client, pool, queue, caplog, monkeypatch
) -> None:
    """Two checks missed: with the alert at 2 (the queue holds two checks, the alert is
    at 3 of the last 6), they alert as claims' plants do."""
    from labeler import claims

    monkeypatch.setattr(claims, "MISS_ALERT", 2)
    _gold(pool, G2)
    with caplog.at_level(logging.WARNING, logger="labeler"):
        for _ in range(2):
            item = _next(client)
            assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200
    bob = _id(pool, "bob")
    with pool.connection() as c:
        from labeler.claims import recent_plants

        assert recent_plants(c, bob) == [False, False]
    (a,) = _sql(pool, "SELECT * FROM alert WHERE kind = 'plant misses'")
    assert a["contributor"] == bob and a["detail"]["misses"] == 2 and "known_item" in a["detail"]
    lines = [json.loads(x.getMessage()) for x in caplog.records if x.name == "labeler"]
    assert any("a check in the queue" in x.get("summary", "") for x in lines)


def test_home_checks_and_the_checks_route_agree(client, pool, queue) -> None:
    _gold(pool, G2)
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200  # undone
    item = _next(client)
    assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200
    checks = client.get("/api/progress", headers=as_("bob")).json()["decide"]["checks"]
    listed = client.get("/api/pick/checks", headers=as_("bob")).json()
    assert checks["of"] == len(listed) == 2
    assert checks["found"] == sum(x["found"] for x in listed) == 1
    for x in listed:
        assert set(x) == {"found", "status", "shown", "original", "pos", "planted", "was",
                          "note", "at"}  # no line named: it would mark a gold line
        assert x["shown"][x["pos"] : x["pos"] + len(x["planted"])] == x["planted"]
    # the timestamps left out: their digits can spell 521 or 522
    shown = json.dumps([{k: v for k, v in x.items() if k != "at"} for x in listed])
    for name in ("p522", "p521", G1, G2, "522", "521"):
        assert name not in shown, name
    assert client.get("/api/pick/checks", headers=as_("alice")).json() == []


def test_an_answer_changes_neither_the_export_nor_certainty(
    client, pool, queue, tmp_path: Path
) -> None:
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
    _, out, private = run(pool, tmp_path)
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*.json*")}
    assert any(p.name == "certainty.json" for p in before) and len(before) > 3
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200
    _, out, private = run(pool, tmp_path)
    after = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*.json*")}
    assert after == before


# ------------------------------------------------------------------ races


def _me(pool, uid: str) -> dict:
    with pool.connection() as c:
        return c.execute("SELECT * FROM contributor WHERE uid = %s", (uid,)).fetchone()


def _in_thread(pool, fn) -> tuple[threading.Thread, dict]:
    out: dict = {}

    def run() -> None:
        try:
            with pool.connection() as c:
                out["value"] = fn(c)
        except Exception as e:  # noqa: BLE001 (the test inspects it)
            out["error"] = e

    t = threading.Thread(target=run)
    t.start()
    return t, out


def test_two_next_items_at_once_draw_one_check(client, pool, queue) -> None:
    _gold(pool, G2)
    bob = _me(pool, "bob")
    with pool.connection() as c:
        first = adjudicate.next_item(c, bob, "adjudication")
        t, out = _in_thread(pool, lambda c2: adjudicate.next_item(c2, bob, "adjudication"))
        time.sleep(0.3)
        assert t.is_alive()  # waits for bob's row
    t.join(5)
    assert out["value"]["id"] == first["id"]
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 1


def test_a_retry_racing_its_first_answer_returns_it(client, pool, queue) -> None:
    bob = _me(pool, "bob")
    item = _next(client)
    cid = str(uuid.uuid4())
    with pool.connection() as c:
        first = adjudicate.decide(c, bob, item["id"], client_id=cid, text=ANSWER)
        t, out = _in_thread(
            pool, lambda c2: adjudicate.decide(c2, bob, item["id"], client_id=cid, text=ANSWER)
        )
        time.sleep(0.3)
        assert t.is_alive()
    t.join(5)
    assert out.get("value") == first, out
    assert _row(pool)["client_id"] == uuid.UUID(cid)


def test_a_second_answer_waits_and_is_refused(client, pool, queue) -> None:
    bob = _me(pool, "bob")
    item = _next(client)
    with pool.connection() as c:
        adjudicate.decide(c, bob, item["id"], client_id=str(uuid.uuid4()), text=ANSWER)
        t, out = _in_thread(
            pool,
            lambda c2: adjudicate.decide(c2, bob, item["id"], client_id=str(uuid.uuid4()),
                                         text=WRONG),
        )
        time.sleep(0.3)
        assert t.is_alive()
    t.join(5)
    assert isinstance(out.get("error"), Conflict)
    assert _row(pool)["raw_text"] == ANSWER


# ------------------------------------------------------------------ the admin page


def test_the_admin_page_lists_checks_among_the_plants_and_in_both_wrong(
    client, pool, queue
) -> None:
    _sql(pool, "UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    _gold(pool, G2)
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200  # both gold answers: undone
    item = _next(client)
    assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200  # kept
    d = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()
    found = 1
    bob = next(p for p in d["contributors"] if p["first_name"] == "Bob")
    assert bob["checks"] == {"found": found, "of": 2} and bob["decisions"] == 0
    assert bob["plants"]["scored"] == 2 and bob["recent"]["plants"] == 2
    listed = [p for p in d["plants"] if p["source"] == "known"]
    assert len(listed) == 2 and {p["status"] for p in listed} == {"done"}
    assert all(p["claim"] is None and p["stratum"] is None for p in listed)
    bw = d["both_wrong"]
    assert bw["known"] == {"plants": 2, "undone": found}
    assert (bw["plants"], bw["undone"], bw["typed_first"]) == (2, found, found)
    # c counts plants drawn at the rate on claims only
    assert d["catch_rate"]["pooled"]["plants"] == 0


# ------------------------------------------------------------------ the schema


def test_the_schema_applies_over_a_database_holding_known_items(client, pool, queue) -> None:
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200
    _sql(pool, "UPDATE config SET value = '0.25' WHERE key = 'known_rate'")
    with pool.connection() as c:
        before = c.execute("SELECT * FROM known_item").fetchall()
        db.apply_schema(c)
        assert c.execute("SELECT * FROM known_item").fetchall() == before
        rate = c.execute("SELECT value FROM config WHERE key = 'known_rate'").fetchone()
        assert rate["value"] == 0.25  # a rate set since is kept
        with pytest.raises(psycopg.errors.UniqueViolation):  # each gold line once a decider
            c.execute(
                "INSERT INTO known_item (region, contributor, type, at, original, planted) "
                "SELECT region, contributor, type, at, original, planted FROM known_item"
            )


# ------------------------------------------------------------------ the screens


WEB = Path(__file__).resolve().parents[1] / "web"


def test_home_shows_the_checks_line_and_its_results() -> None:
    html = (WEB / "index.html").read_text()
    for t in ("checks-wrap", "checks-count", "checks-results"):
        assert f'id="{t}"' in html, t
    assert "Checks in the queue: found" in html
    js = (WEB / "app.js").read_text()
    results = js.split("async function checkResults()")[1].split("\nasync function ")[0]
    assert 'api("/api/pick/checks")' in results and "revealPlants(checks" in results
    assert "line_id: `Check ${n - i}`" in results  # the server names no line
    assert '$("checks-results").onclick = checkResults;' in js
    assert "checks.found} of ${checks.of}" in js


def test_leases_made_before_the_token_each_get_their_own(pool, seeded) -> None:
    with pool.connection() as c:
        c.execute("DROP INDEX pick_lease_token")
        c.execute("ALTER TABLE pick_lease DROP COLUMN token")
        for item in ("audit:1", "audit:2"):
            c.execute("INSERT INTO pick_lease (item, region) VALUES (%s, %s)", (item, G1))
        db.apply_schema(c)
        tokens = [r["token"] for r in c.execute("SELECT token FROM pick_lease")]
    assert len(set(tokens)) == 2 and all(len(t) == 32 for t in tokens)
