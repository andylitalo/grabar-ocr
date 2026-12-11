"""R1-2, known-answer items (docs/phase_12_hosted_labeler.md, "R1 design"; maintainer,
2026-12-11): a gold line on the pick screen with two readings that carry the same plant,
mixed into the trusted queue at ``known_rate`` while a real item is open, scored like a
plant, never a decision. The texts here are made up."""

from __future__ import annotations

import json
import logging
import random
import uuid
from pathlib import Path

import psycopg
import pytest
from grabar_shared.text import fold
from labeler_fixtures import as_, region
from test_labeler_export import plan_file, run
from test_labeler_trusted import _audit_change, _id, _sql

from labeler import cli, db, known, plants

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


def _gold(pool, reg: str, answer: str = ANSWER, readings: dict | None = None) -> None:
    readings = readings or {"trio": {"a": ANSWER, "b": WRONG}, "engines": {"t": FAR}}
    _sql(pool, "UPDATE region SET prefill = %s, readings = %s WHERE region = %s",
         answer, json.dumps(readings), reg)
    _sql(pool, "INSERT INTO gold (region, answer, source) VALUES (%s, %s, 'made-up')", reg, answer)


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


def test_a_check_looks_like_any_item(client, pool, queue) -> None:
    item = _next(client)
    assert item["line_id"] == "p522.001"
    _rate(pool, 0)  # carol sees the real item: the same fields, the options alike
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'carol'")
    real = _next(client, "carol")
    assert real["line_id"] == "p520.001"
    assert set(item) == set(real) and set(item["page"]) == set(real["page"])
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
    _sql(pool, "UPDATE pick_lease SET until = now() - interval '1 minute' WHERE id = %s",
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
    _sql(pool, "INSERT INTO claim (page, pass, contributor, state, lease_until) "
         "VALUES (522, 'A', %s, 'released', now())", _id(pool, "bob"))
    assert _next(client)["line_id"] == "p520.001"
    _gold(pool, G2)
    _sql(pool, "INSERT INTO practice_page (page, ord) VALUES (521, 1)")
    _sql(pool, "UPDATE pick_lease SET until = NULL")
    assert _next(client)["line_id"] == "p520.001"
    assert _sql(pool, "SELECT count(*) AS n FROM known_item")[0]["n"] == 0


def test_a_page_with_my_check_is_never_served_to_me(client, pool, queue) -> None:
    """Orchestrator, 2026-12-11: a check showed its gold line's answer among the readings,
    so its page is never the decider's to review, answered or not, asked for by number or
    not; someone else is served it."""
    item = _next(client)  # drawn on p522, not answered yet
    assert item["line_id"] == "p522.001"
    r = client.post("/api/claims", json={"page": 522}, headers=as_("bob"))
    assert r.status_code == 409
    assert "gold" not in r.text and "check" not in r.text and "known" not in r.text
    r = client.post("/api/claims", json={}, headers=as_("bob"))
    assert r.json()["claim"]["page"] == 521  # 520 is done: 521, never 522
    assert _decide(client, item, key=item["options"][0]["key"]).status_code == 200  # answered
    _sql(pool, "UPDATE claim SET state = 'released' WHERE page = 521")
    _sql(pool, "UPDATE contributor SET role = 'contributor' WHERE uid = 'bob'")  # no item held
    _sql(pool, "UPDATE pick_lease SET until = NULL")
    _sql(pool, "INSERT INTO claim (page, pass, contributor, state, lease_until) "
         "SELECT 521, 'A', id, 'done', now() FROM contributor WHERE uid = 'alice'")
    r = client.post("/api/claims", json={}, headers=as_("bob"))
    assert r.status_code == 404  # nothing else free: still never 522
    assert client.post("/api/claims", json={}, headers=as_("carol")).json()["claim"]["page"] == 522


def test_home_counts_real_items_only(client, pool, queue) -> None:
    _next(client)
    decide = client.get("/api/progress", headers=as_("bob")).json()["decide"]
    assert decide["count"] == 1 and [x["line_id"] for x in decide["lines"]] == ["p520.001"]
    assert decide["checks"] == {"found": 0, "of": 0}


# ------------------------------------------------------------------ scoring


def test_a_pick_keeps_the_plant_and_is_no_decision(client, pool, queue) -> None:
    item = _next(client)
    r = _decide(client, item, key=item["options"][1]["key"], seconds=3.5)
    assert r.status_code == 200, r.text
    k = _row(pool)
    assert (k["caught"], k["pick"], k["seconds"]) == (False, item["options"][1]["key"], 3.5)
    assert k["shown"] == item["options"][1]["text"] and k["answered_at"] is not None
    assert _sql(pool, "SELECT count(*) AS n FROM decision")[0]["n"] == 0
    assert _sql(pool, "SELECT until FROM pick_lease WHERE id = %s", item["id"])[0]["until"] is None


def test_typing_the_line_right_undoes_the_plant(client, pool, queue) -> None:
    item = _next(client)
    assert _decide(client, item, text=ANSWER).status_code == 200
    k = _row(pool)
    assert k["caught"] is True and k["pick"] is None and k["raw_text"] == ANSWER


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
    client, pool, queue, caplog
) -> None:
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
    shown = json.dumps(listed)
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
