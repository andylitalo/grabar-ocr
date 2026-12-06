"""The ``՚ի`` rule in the labeler (maintainer, 2026-12-06; Phase 12, "Text rules"): engine
readings are offered with it, saves, decisions and reports are stored with it (the raw
text as sent), gold is compared with it on both sides, and the dropped-apostrophe plant
is no longer placed, while one placed before keeps scoring as it did."""

from __future__ import annotations

import json
import random
import uuid

from labeler_fixtures import as_, region

from labeler import adjudicate, plants
from labeler import readings as rd

R1 = region(520, 1)
TRIO = {"argon": "՚ի տէր։", "opus": "՚ի տէր։", "gpt": "՚ի տէր։"}


def put(client, cid, reg, who="alice", **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.put(f"/api/claims/{cid}/lines/{reg}", headers=as_(who), json=body)


def only_r1(pool, *, trio=TRIO, engines=None, plant_rate=0.0) -> None:
    """p520 with R1 alone in the package (flagged), showing ``trio`` and ``engines``."""
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
        c.execute(
            "UPDATE region SET readings = %s, u_engine = 0.1, u_blank = 0.9, prefill = %s "
            "WHERE region = %s",
            (json.dumps({"trio": trio, "engines": engines or {}}), trio["argon"], R1),
        )
        for k in ("plant_rate", "plant_rate_single"):
            c.execute("UPDATE config SET value = %s WHERE key = %s", (json.dumps(plant_rate), k))


def claim_r1(client) -> tuple[int, dict]:
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    return pkg["claim"]["id"], next(ln for ln in pkg["lines"] if ln["region"] == R1)


# ------------------------------------------------------------------ options


def test_an_engine_reading_that_differs_only_by_the_apostrophe_adds_no_option() -> None:
    trio = {"argon": "՚ի տէր", "opus": "՚ի տէր", "gpt": "՚ի տէր"}
    tess = {"tess-calfa-n": "ի տէր", "paddle-calfa-tiny": "՚ի տէր"}
    assert rd.compose({"trio": trio, "engines": tess}, None, 0.1) == [("՚ի տէր", "trio")]
    # a real difference is still offered, with the rule applied
    other = {"tess-calfa-n": "ի տեր", "paddle-calfa-tiny": None}
    assert rd.compose({"trio": trio, "engines": other}, None, 0.1) == [
        ("՚ի տէր", "trio"),
        ("՚ի տեր", "engine:tess-calfa-n"),
    ]
    # when one engine differs only by ՚ and the other really differs, the other is offered
    both = {"tess-calfa-n": "ի տէր", "paddle-calfa-tiny": "՚ի տեր"}
    assert rd.compose({"trio": trio, "engines": both}, None, 0.1)[1] == (
        "՚ի տեր",
        "engine:paddle-calfa-tiny",
    )


def test_a_line_whose_engines_lack_only_the_apostrophe_shows_one_option(client, pool) -> None:
    only_r1(pool, engines={"tess-calfa-n": "ի տէր։", "paddle-calfa-tiny": "ի տէր։"})
    _, ln = claim_r1(client)
    assert [o["text"] for o in ln["options"]] == ["՚ի տէր։"]


# ------------------------------------------------------------------ saves


def test_a_save_is_stored_with_the_rule_and_its_raw_text_as_sent(client, pool) -> None:
    only_r1(pool, engines={"tess-calfa-n": "ի տեր։"})
    cid, ln = claim_r1(client)
    r = put(client, cid, R1, text="ի տէր.")
    assert r.status_code == 200
    assert (r.json()["text"], r.json()["raw_text"]) == ("՚ի տէր․", "ի տէր.")
    # a typed apostrophe and word-final ի are left as they are
    r = put(client, cid, R1, text="'ի տէր զի")
    assert (r.json()["text"], r.json()["raw_text"]) == ("՚ի տէր զի", "'ի տէր զի")
    with pool.connection() as c:
        rows = c.execute(
            "SELECT text, raw_text FROM submission WHERE region = %s ORDER BY id", (R1,)
        ).fetchall()
    assert [(s["text"], s["raw_text"]) for s in rows] == [
        ("՚ի տէր․", "ի տէր."),
        ("՚ի տէր զի", "'ի տէր զի"),
    ]


def test_gold_is_compared_with_the_rule_on_both_sides(client, pool) -> None:
    only_r1(pool)
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, 'ի տէր։')", (R1,))
    cid, _ = claim_r1(client)
    put(client, cid, R1, text="՚ի տէր։")
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM alert").fetchone()["n"] == 0
    put(client, cid, R1, text="՚ի տեր։")  # a real difference still alerts
    with pool.connection() as c:
        kinds = [a["kind"] for a in c.execute("SELECT kind FROM alert")]
    assert kinds == ["gold disagreement"]


# ------------------------------------------------------------------ plants


def test_no_dropped_apostrophe_plant_is_placed() -> None:
    assert "dropped-apostrophe" not in plants.TYPES
    assert set(plants.NOTES) == set(plants.TYPES) | set(plants.RETIRED)
    rng = random.Random(0)
    seen = {plants.draw("՚ի տէր։ բձ․", rng).type for _ in range(200)}
    assert seen == set(plants.TYPES)  # the types that are placed, and only those
    assert plants.draw("՚ի ա", rng) is None  # a ՚ alone is no place for a plant
    shared = {plants.draw_shared(["՚ի տէր։", "՚ի տեր։"], rng)[0].type for _ in range(100)}
    assert shared == {"missing-full-stop"}  # է/ե is where they differ: not shared


def test_a_dropped_apostrophe_plant_placed_before_still_counts_a_miss(client, pool) -> None:
    """A plant placed before the type was retired: picking the planted option (or typing
    it) is a miss, though the save is stored with the ՚ put back by the rule."""
    only_r1(pool)
    cid, ln = claim_r1(client)
    (opt,) = ln["options"]
    with pool.connection() as c:  # the plant as an old claim had it
        options = c.execute(
            "SELECT options FROM claim_line WHERE claim = %s AND region = %s", (cid, R1)
        ).fetchone()["options"]
        options[0]["text"] = "ի տէր։"
        c.execute(
            "UPDATE claim_line SET options = %s WHERE claim = %s AND region = %s",
            (json.dumps(options), cid, R1),
        )
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted) "
            "VALUES (%s, %s, 'rate', 'single', 'dropped-apostrophe', %s, '՚', '')",
            (cid, R1, json.dumps({opt["key"]: 0})),
        )
    r = put(client, cid, R1, key=opt["key"])
    assert (r.json()["text"], r.json()["raw_text"]) == ("՚ի տէր։", "ի տէր։")
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    (p,) = rev["plants"]
    assert p["found"] is False and p["note"] == plants.NOTES["dropped-apostrophe"]


# ------------------------------------------------------------------ adjudication


def test_a_save_made_before_the_rule_is_no_change_on_an_audit_line(client, pool) -> None:
    """An audit line saved before the rule moved to saves, without the ՚ the machine text
    has, is no adjudication item; a real change still is, with the rule applied."""
    only_r1(pool)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.0 WHERE region = %s", (R1,))
    cid, _ = claim_r1(client)
    assert put(client, cid, R1, text="ի տէր։").json()["claim_state"] == "done"
    with pool.connection() as c:
        c.execute("UPDATE submission SET text = 'ի տէր։'")  # as stored before the rule
        assert adjudicate.items(c) == []
        c.execute("UPDATE submission SET text = 'ի տեր։', raw_text = 'ի տեր։'")
        (it,) = adjudicate.items(c)
    assert it["options"] == [("՚ի տէր։", "machine"), ("՚ի տեր։", "change")]


def test_reports_and_decisions_are_stored_and_compared_with_the_rule(client, pool) -> None:
    """A report that differs from the line only by the ՚ is its text already; a report or
    a decision typed without it is stored with it, its raw text as sent; and a report
    made before the rule moved to saves is read with it."""
    agreed = "՚ի տէր։"
    only_r1(pool)
    r2 = region(520, 2)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (agreed, r2))
    cid, _ = claim_r1(client)
    url = f"/api/claims/{cid}/reports"
    same = client.post(url, json={"region": r2, "text": "ի տէր։"}, headers=as_("alice"))
    assert same.status_code == 422 and "already" in same.text
    r = client.post(url, json={"region": r2, "text": "ի տեր։"}, headers=as_("alice"))
    assert r.status_code == 200 and r.json()["text"] == "՚ի տեր։"
    with pool.connection() as c:
        assert c.execute("SELECT text, raw_text FROM report").fetchone() == {
            "text": "՚ի տեր։",
            "raw_text": "ի տեր։",
        }
        c.execute("UPDATE report SET text = 'ի տեր։'")  # as stored before the rule
        (it,) = [i for i in adjudicate.items(c) if i["item"].startswith("report:")]
    assert it["options"] == [(agreed, "current"), ("՚ի տեր։", "report")]
    again = client.post(url, json={"region": r2, "text": "՚ի տեր։"}, headers=as_("alice"))
    assert again.status_code == 409  # the same correction is already open
    # a decision typed without the ՚
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    body = {"client_id": str(uuid.uuid4()), "text": "ի տեր։"}
    d = client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob"))
    assert d.status_code == 200 and d.json()["text"] == "՚ի տեր։"
    with pool.connection() as c:
        assert c.execute("SELECT text, raw_text FROM decision").fetchone() == {
            "text": "՚ի տեր։",
            "raw_text": "ի տեր։",
        }
        # a report made before the rule, equal to the line up to the ՚, is no item: it
        # is read from its raw text with today's rules
        c.execute("DELETE FROM decision")
        c.execute("UPDATE report SET text = 'ի տէր։', raw_text = 'ի տէր։'")
        assert [i for i in adjudicate.items(c) if i["item"].startswith("report:")] == []
