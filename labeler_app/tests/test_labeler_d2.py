"""D2: the pick screen as pass A's review screen (options, highlight, shared-part plants
per stratum, scoring against the pick), the adjudication queue with leases, reports on
lines outside a package, the admin queue, the catch rate, and the plant-miss and
gold-disagreement alerts."""

from __future__ import annotations

import json
import random
import threading
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from grabar_shared.stats import clopper_pearson_lower
from labeler_fixtures import as_, region, texts

from labeler import adjudicate, claims, cli, plants
from labeler import readings as rd

R1, R2, R3 = region(520, 1), region(520, 2), region(520, 3)
AGREED = "Չորս տէր։"


def set_line(pool, reg: str, *, trio=None, engines=None, u_engine=0.1, capital=None, **cols):
    """A region's stored readings (and any other columns given)."""
    with pool.connection() as c:
        c.execute(
            "UPDATE region SET readings = %s, u_engine = %s, capital = %s WHERE region = %s",
            (
                json.dumps({"trio": trio or {}, "engines": engines or {}}),
                u_engine,
                None if capital is None else json.dumps(capital),
                reg,
            ),
        )
        for k, v in cols.items():
            c.execute(f"UPDATE region SET {k} = %s WHERE region = %s", (v, reg))


def set_config(pool, **cfg) -> None:
    with pool.connection() as c:
        for k, v in cfg.items():
            c.execute("UPDATE config SET value = %s WHERE key = %s", (json.dumps(v), k))


def role(pool, uid: str, r: str) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = %s WHERE uid = %s", (r, uid))


def claim(client: TestClient, who: str, page: int) -> dict:
    r = client.post("/api/claims", json={"page": page}, headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def put(client, cid, reg, who="alice", **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.put(f"/api/claims/{cid}/lines/{reg}", headers=as_(who), json=body)


def line(pkg: dict, reg: str) -> dict:
    return next(ln for ln in pkg["lines"] if ln["region"] == reg)


# ------------------------------------------------------------------ options and highlight


def test_the_options_are_the_trios_distinct_readings() -> None:
    trio = {"argon": "Ա բ", "opus": "Ա բ", "gpt": "Ա գ"}
    assert rd.compose({"trio": trio, "engines": {"tess": "Ա դ"}}, "Ա բ", 0.9) == [
        ("Ա բ", "trio"),
        ("Ա գ", "trio"),
    ]


def test_a_line_the_trio_agree_on_adds_one_engine_reading_that_differs() -> None:
    trio = {"argon": "Ա բ", "opus": "Ա բ", "gpt": "Ա բ"}
    one = {"tess-calfa-n": "Ա բ", "paddle-calfa-tiny": "Ա դ"}
    assert rd.compose({"trio": trio, "engines": one}, None, 0.9) == [
        ("Ա բ", "trio"),
        ("Ա դ", "engine:paddle-calfa-tiny"),
    ]
    both = {"tess-calfa-n": "Ա գ", "paddle-calfa-tiny": "Ա դ"}
    # both differ: the line's own draw picks one
    assert rd.compose({"trio": trio, "engines": both}, None, 0.2)[1][1] == "engine:tess-calfa-n"
    assert rd.compose({"trio": trio, "engines": both}, None, 0.7)[1][1] == (
        "engine:paddle-calfa-tiny"
    )
    same = {"tess-calfa-n": "Ա բ", "paddle-calfa-tiny": None}
    assert rd.compose({"trio": trio, "engines": same}, None, 0.2) == [("Ա բ", "trio")]  # single
    # no stored readings (a bad-crop fix's successor): the prefill alone; none: typed
    assert rd.compose({}, "Ա", None) == [("Ա", "prefill")]
    assert rd.compose({}, None, None) == []


def test_a_flagged_capital_adds_a_variant_for_each_readers_letter() -> None:
    trio = {"argon": "Չորս", "opus": "Չորս", "gpt": "Չորս"}
    engines = {"tess-calfa-n": "Ձորս"}
    cap = {"pos": 0, "letters": {"argon": "Չ", "e": "Զ", "f": None}}
    assert rd.capital_flagged(cap)
    assert rd.compose({"trio": trio, "engines": engines}, None, 0.1, cap) == [
        ("Չորս", "trio"),
        ("Զորս", "capital:Զ"),
    ]
    agreed = {"pos": 0, "letters": {"argon": "Չ", "e": "Չ"}}
    assert not rd.capital_flagged(agreed) and not rd.capital_flagged(None)
    assert rd.compose({"trio": trio, "engines": engines}, None, 0.1, agreed)[1][0] == "Ձորս"


def test_a_capital_variant_goes_in_front_of_a_reading_that_lost_its_capital() -> None:
    # the trio dropped a stem-cut Ի; Tesseract's plain crop has it
    trio = {"argon": "րկրորդ", "opus": "րկրորդ", "gpt": "րկրորդ"}
    cap = {"pos": 0, "letters": {"tess-calfa-n": "Ի", "paddle-calfa-tiny": None, "draft": None}}
    assert rd.compose({"trio": trio}, None, 0.1, cap) == [
        ("րկրորդ", "trio"),
        ("Իրկրորդ", "capital:Ի"),
    ]
    # a day heading's capital after its numeral
    head = {"argon": "6․ ՀԻՆԳ", "opus": "6․ ՀԻՆԳ"}
    cap = {"pos": 3, "letters": {"tess-calfa-n": "Հ", "paddle-calfa-tiny": "Ա", "draft": "Հ"}}
    assert rd.compose({"trio": head}, None, 0.1, cap)[-1] == ("6․ ԱԻՆԳ", "capital:Ա")


def test_a_typed_capital_is_put_in_and_never_flagged() -> None:
    cap = {"pos": 0, "letters": {"typed": "Ե"}}
    assert not rd.capital_flagged(cap)
    assert rd.put_typed("Չորս", cap) == "Եորս"
    assert rd.put_typed("րկրորդ", cap) == "Երկրորդ"
    assert rd.put_typed("Երկ", cap) == "Երկ" and rd.put_typed(None, cap) is None
    assert rd.put_typed("Չորս", {"pos": 0, "letters": {"draft": "Չ"}}) == "Չորս"
    # a typed capital the draft doesn't give is flagged, offered, and not written in
    for draft, dletter, variant in (
        ("1 Կիւրակէին", "Կ", "1 Իիւրակէին"),  # the capital read as a digit
        ("յԱստուած", None, "ԻյԱստուած"),  # the capital missing
    ):
        cap = {"pos": 0, "letters": {"typed": "Ի", "draft": dletter}}
        assert rd.capital_flagged(cap) and rd.put_typed(draft, cap) == draft
        trio = {"argon": draft, "opus": draft}
        assert rd.compose({"trio": trio}, None, 0.1, cap) == [
            (draft, "trio"),
            (variant, "capital:Ի"),
        ]


def test_an_engine_reading_with_an_unlisted_character_isnt_offered() -> None:
    trio = {"argon": "Ա բ", "opus": "Ա բ", "gpt": "Ա բ"}
    engines = {"tess-calfa-n": "Ա-բ", "paddle-calfa-tiny": "Ա գ"}  # a mid-line "-"
    # the draw would pick tess-calfa-n; its reading fails the check, so paddle's is shown
    assert rd.compose({"trio": trio, "engines": engines}, None, 0.1)[1] == (
        "Ա գ",
        "engine:paddle-calfa-tiny",
    )
    both = {"tess-calfa-n": "Ա-բ", "paddle-calfa-tiny": "Ա x"}
    assert rd.compose({"trio": trio, "engines": both}, None, 0.1) == [("Ա բ", "trio")]
    # a trio reading with one is still offered
    assert ("Ա-գ", "trio") in rd.compose({"trio": {"argon": "Ա բ", "opus": "Ա-գ"}}, None, 0.1)


def test_capital_variants_also_when_the_trio_disagree() -> None:
    cap = {"pos": 0, "letters": {"argon": "Չ", "e": "Զ"}}
    # built on the majority reading, not argon's
    trio = {"argon": "Չորս", "opus": "Չորք", "gpt": "Չորք"}
    assert rd.compose({"trio": trio}, None, 0.1, cap) == [
        ("Չորս", "trio"),
        ("Չորք", "trio"),
        ("Զորք", "capital:Զ"),
    ]
    # no majority: the line's draw chooses
    trio = {"argon": "Չորս", "opus": "Չորք"}
    assert rd.compose({"trio": trio}, None, 0.1, cap)[-1] == ("Զորս", "capital:Զ")
    assert rd.compose({"trio": trio}, None, 0.9, cap)[-1] == ("Զորք", "capital:Զ")


def test_a_plant_never_moves_a_mark() -> None:
    base = ["շարական", "շչարական"]
    shown = ["չարական", "չչարական"]  # the plant շ→չ at 0 in both
    assert rd.marks(shown) != rd.marks(base)  # marked on the shown texts, it would move
    assert rd.planted_marks(shown, [0, 0], "շ", "չ") == rd.marks(base)
    # a plant that changes the length shifts the marks after it
    assert rd.planted_marks(["ի տէր", "ի Տէր"], [0, 0], "՚ի", "ի") == [[[2, 3]], [[2, 3]]]
    assert rd.planted_marks(["ա", "բ"], None) == rd.marks(["ա", "բ"])
    # a plant that deletes a whole mark (a final ։ beside a gap) leaves a mark on its
    # neighbour, never none
    base = ["տէր։ա", "տէր։"]
    assert rd.marks(base)[1] == [[3, 4]]  # the gap's neighbour: the ։ alone
    got = rd.planted_marks(["տէրա", "տէր"], [3, 3], "։", "")
    assert got == [[[3, 4]], [[2, 3]]]


def test_every_differing_span_is_marked() -> None:
    a, b, c = "Ա բգ դ ե", "Ա բկ դ զ", "Ա բգ դ ե"
    assert rd.marks([a, b]) == [[[3, 4], [7, 8]], [[3, 4], [7, 8]]]
    assert rd.marks([a, c]) == [[], []]
    # an insertion in one marks the gap's neighbours in the other
    assert rd.marks(["աբ", "աxբ"]) == [[[0, 2]], [[1, 2]]]


# ------------------------------------------------------------------ shared-part plants


def test_a_plant_goes_only_in_the_shared_part_and_the_same_in_every_option() -> None:
    rng = random.Random(1)
    opts = ["Չորս տէր։", "Ձորս տէր։"]  # the first letter differs
    for _ in range(100):
        p, at = plants.draw_shared(opts, rng)
        assert p.pos != 0 and at[0] == at[1] == p.pos
        shown = [plants.apply_at(p, t, i) for t, i in zip(opts, at)]
        assert shown[0][1:] == shown[1][1:] and shown[0] != opts[0]
    # an insertion shifts the place in the other option
    p, at = plants.draw_shared(["տէր։", "Ա տէր։"], random.Random(0))
    assert at[1] == at[0] + 2
    # nowhere shared to plant: None
    assert plants.draw_shared(["Չ", "Ձ"], rng) is None


def test_revert_puts_a_missed_plant_back() -> None:
    p = plants.Plant("confusable", 0, "Չ", "Ձ")
    assert plants.revert("Ձորս տէր", p, "Ձորս Տէր") == "Չորս Տէր"
    assert plants.revert("Ձորս տէր", p, "Չորս Տէր") == "Չորս Տէր"  # caught: unchanged
    stop = plants.Plant("missing-full-stop", 3, "։", "")
    assert plants.revert("տէր", stop, "տէր Ամէն") == "տէր։ Ամէն"


# ------------------------------------------------------------------ the package


def test_a_package_line_shows_shuffled_options_under_opaque_keys(client, pool) -> None:
    set_line(pool, R1, trio={"argon": "Ա բ", "opus": "Ա գ", "gpt": "Ա բ"})
    orders = set()
    for who in ("alice", "bob", "carol"):
        pkg = claim(client, who, 520)
        ln = line(pkg, R1)
        assert sorted(texts(ln)) == ["Ա բ", "Ա գ"]
        assert all(set(o) == {"key", "text", "marks"} for o in ln["options"])
        assert all(o["marks"] == [[2, 3]] for o in ln["options"])
        assert "trio" not in json.dumps(pkg) and "argon" not in json.dumps(pkg)
        orders.add(tuple(texts(ln)))
        client.post(f"/api/claims/{pkg['claim']['id']}/release", headers=as_(who))
    assert len({o["key"] for o in ln["options"]}) == 2


def test_single_option_lines_carry_plants_at_their_own_rate(client, pool) -> None:
    set_line(pool, R1, trio={"argon": AGREED})  # one option
    set_line(pool, R2, trio={"argon": AGREED, "opus": "Չորս տէր"})  # two
    set_config(pool, plant_rate=0.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE page = 520", (AGREED,))
    claim(client, "alice", 520)
    with pool.connection() as c:
        rows = c.execute("SELECT region, stratum FROM plant").fetchall()
    # R3 has no stored readings: its prefill alone is one option too
    assert sorted(r["region"] for r in rows) == sorted([R1, R3])
    assert {r["stratum"] for r in rows} == {"single"}


def test_a_line_with_no_shared_place_skips_its_plant_and_logs_it(client, pool) -> None:
    set_line(pool, R1, trio={"argon": "Ա", "opus": "Բ"})  # nothing shared
    set_config(pool, plant_rate=1.0, plant_rate_single=1.0)
    claim(client, "alice", 520)
    with pool.connection() as c:
        assert (
            c.execute("SELECT count(*) AS n FROM plant WHERE region = %s", (R1,)).fetchone()["n"]
            == 0
        )
        skips = c.execute("SELECT region, stratum FROM plant_skip").fetchall()
    assert {"region": R1, "stratum": "multi"} in skips


# ------------------------------------------------------------------ picks and scoring


def test_a_pick_saves_the_option_as_shown(client, pool) -> None:
    set_line(pool, R1, trio={"argon": "Ա բ", "opus": "Ա գ"})
    pkg = claim(client, "alice", 520)
    cid, opt = pkg["claim"]["id"], line(pkg, R1)["options"][1]
    assert put(client, cid, R1, key="nope").status_code == 422
    assert put(client, cid, R1, key=opt["key"], status="illegible").status_code == 422
    r = put(client, cid, R1, key=opt["key"])
    assert r.status_code == 200 and r.json()["text"] == opt["text"]
    saved = line(client.get(f"/api/claims/{cid}", headers=as_("alice")).json(), R1)["saved"]
    assert saved["pick"] == opt["key"]


def test_picking_a_reading_with_an_unlisted_character_saves_it_invalid(client, pool) -> None:
    role(pool, "carol", "admin")
    set_line(pool, R1, trio={"argon": "Ա բ", "opus": "Ա-բ"})
    pkg = claim(client, "alice", 520)
    cid = pkg["claim"]["id"]
    bad = next(o for o in line(pkg, R1)["options"] if "-" in o["text"])
    r = put(client, cid, R1, key=bad["key"])
    assert r.status_code == 200 and r.json()["status"] == "invalid"
    q = client.get("/api/admin/queue", headers=as_("carol")).json()
    assert [(x["line_id"], x["why"]) for x in q] == [("p520.001", "invalid")]


def _planted(client, pool):
    """p520 with a plant on R1 (two options) and nothing else in the package."""
    set_line(pool, R1, trio={"argon": AGREED, "opus": "Չորս տէր"})
    set_config(pool, plant_rate=1.0, plant_rate_single=0.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
    pkg = claim(client, "alice", 520)
    with pool.connection() as c:
        p = c.execute("SELECT * FROM plant").fetchone()
    return pkg["claim"]["id"], line(pkg, R1)["options"], p


def test_picking_a_planted_option_misses_the_plant(client, pool) -> None:
    cid, opts, p = _planted(client, pool)
    assert {p["original"], p["planted"]} and all(
        o["text"][p["at"][o["key"]] :].startswith(p["planted"]) for o in opts
    )
    put(client, cid, R1, key=opts[0]["key"])
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    (plant,) = rev["plants"]
    assert plant["found"] is False and plant["shown"] == opts[0]["text"]
    assert plant["shown"][plant["pos"] :].startswith(plant["planted"])


def test_a_typed_line_is_scored_against_the_closest_option(client, pool) -> None:
    cid, opts, p = _planted(client, pool)
    # type the option without the full stop, with the plant undone
    dot = next(o for o in opts if not o["text"].endswith("։"))
    pos = p["at"][dot["key"]]
    fixed = dot["text"][:pos] + p["original"] + dot["text"][pos + len(p["planted"]) :]
    put(client, cid, R1, text=fixed)
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    assert rev["plants"][0]["found"] is True and rev["plants"][0]["shown"] == dot["text"]


def test_three_misses_in_the_last_six_plants_alert(client, pool) -> None:
    """Half the window (maintainer, 2026-12-15): p521's two plants missed are 2 of the
    last 6, no alert; p522's makes 3, and alerts. Catching all three of p520's after
    keeps 3 misses in the window, but only a new miss alerts again."""
    assert (claims.MISS_WINDOW, claims.MISS_ALERT) == (6, 3)
    set_config(pool, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s", (AGREED,))

    def plant_alerts() -> list[tuple[int, int, int]]:
        with pool.connection() as c:
            rows = c.execute("SELECT page, detail FROM alert WHERE kind = 'plant misses' "
                             "ORDER BY id").fetchall()
        return [(a["page"], a["detail"]["misses"], a["detail"]["of"]) for a in rows]

    pkg = claim(client, "alice", 521)
    for ln in pkg["lines"]:
        put(client, pkg["claim"]["id"], ln["region"], key=ln["options"][0]["key"])
    assert plant_alerts() == []
    pkg = claim(client, "alice", 522)
    (ln,) = pkg["lines"]
    put(client, pkg["claim"]["id"], ln["region"], key=ln["options"][0]["key"])
    assert plant_alerts() == [(522, 3, 3)]
    pkg = claim(client, "alice", 520)
    for ln in pkg["lines"]:
        put(client, pkg["claim"]["id"], ln["region"], text=AGREED)
    assert plant_alerts() == [(522, 3, 3)]
    with pool.connection() as c:
        alice = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        window = claims.recent_plants(c, alice)
    assert len(window) == 6 and sum(not w for w in window) == 3


def test_a_done_save_that_differs_from_gold_alerts_without_the_answer(client, pool) -> None:
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, 'Գ')", (region(522, 1),))
    cid = claim(client, "alice", 522)["claim"]["id"]
    put(client, cid, region(522, 1), text="Դ")
    with pool.connection() as c:
        (a,) = c.execute("SELECT kind, detail FROM alert").fetchall()
    assert a["kind"] == "gold disagreement" and "Գ" not in json.dumps(a["detail"])


# ------------------------------------------------------------------ adjudication


def _audit_change(client, pool, text="Չորս Տէր։", who="alice") -> int:
    """p520's R1 an audit line, changed by ``who`` on a done page; the claim id."""
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (AGREED, R1))
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    set_config(pool, plant_rate=0.0, plant_rate_single=0.0)
    cid = claim(client, who, 520)["claim"]["id"]
    assert put(client, cid, R1, who=who, text=text).json()["claim_state"] == "done"
    return cid


def test_a_change_on_an_audit_line_is_decided_by_someone_else(client, pool) -> None:
    _audit_change(client, pool)
    role(pool, "bob", "trusted")
    assert client.get("/api/pick/next", headers=as_("carol")).status_code == 403
    role(pool, "alice", "trusted")
    assert client.get("/api/pick/next", headers=as_("alice")).json() == {"item": None}  # hers
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    assert item["line_id"] == "p520.001" and sorted(texts(item)) == sorted([AGREED, "Չորս Տէր։"])
    assert "machine" not in json.dumps(item) and "change" not in json.dumps(item)
    assert client.get(f"/api/pick/{item['id']}/image", headers=as_("bob")).status_code == 200
    assert client.get(f"/api/pick/{item['id']}/image", headers=as_("alice")).status_code == 409
    # the same item again while the lease holds
    assert client.get("/api/pick/next", headers=as_("bob")).json()["item"]["id"] == item["id"]
    change = next(o for o in item["options"] if o["text"] != AGREED)
    body = {"client_id": str(uuid.uuid4()), "key": change["key"], "seconds": 3}
    r = client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob"))
    assert r.status_code == 200 and r.json()["text"] == "Չորս Տէր։"
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200
    with pool.connection() as c:
        (d,) = c.execute("SELECT item, choice, capital, fix, stratum FROM decision").fetchall()
    assert d["choice"] == "change" and not d["capital"]
    assert not d["fix"] and d["stratum"] == "single"  # an audit find; one option shown
    assert client.get("/api/pick/next", headers=as_("bob")).json() == {"item": None}


def test_a_blank_audit_lines_change_has_the_stratum_none(client, pool) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET u_blank = CASE WHEN region = %s THEN 0.0 ELSE 0.9 END "
                  "WHERE page = 520", (R1,))
    _audit_change(client, pool)
    role(pool, "bob", "trusted")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    change = next(o for o in item["options"] if o["text"] != AGREED)
    body = {"client_id": str(uuid.uuid4()), "key": change["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200
    with pool.connection() as c:
        assert c.execute("SELECT stratum FROM decision").fetchone()["stratum"] == "none"


def test_a_pages_reviewers_dont_decide_its_items(client, pool) -> None:
    _audit_change(client, pool)
    role(pool, "bob", "trusted")
    with pool.connection() as c:  # bob holds the page's pass-B claim
        bob = c.execute("SELECT id FROM contributor WHERE uid = 'bob'").fetchone()["id"]
        c.execute(
            "INSERT INTO claim (book, page, pass, contributor, lease_until) "
            "VALUES ('tonatsoyts', 520, 'B', %s, now() + interval '1 day')",
            (bob,),
        )
    assert client.get("/api/pick/next", headers=as_("bob")).json() == {"item": None}


def test_a_released_claimant_doesnt_decide_the_pages_items(client, pool) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (AGREED, R1))
    role(pool, "bob", "trusted")
    cid = claim(client, "bob", 520)["claim"]["id"]
    client.post(f"/api/claims/{cid}/release", headers=as_("bob"))
    _audit_change(client, pool)
    assert client.get("/api/pick/next", headers=as_("bob")).json() == {"item": None}


def test_an_item_changed_since_it_was_shown_is_refused(client, pool) -> None:
    cid = _audit_change(client, pool)
    role(pool, "bob", "trusted")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    put(client, cid, R1, text=AGREED)  # alice undoes her change: no item any more
    body = {"client_id": str(uuid.uuid4()), "key": item["options"][0]["key"]}
    r = client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob"))
    assert r.status_code == 409 and "changed" in r.json()["detail"]


def test_a_lease_is_skipped_by_others_and_runs_out(client, pool) -> None:
    _audit_change(client, pool)
    role(pool, "bob", "trusted")
    role(pool, "carol", "admin")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    assert client.get("/api/pick/next", headers=as_("carol")).json() == {"item": None}
    with pool.connection() as c:
        c.execute("UPDATE pick_lease SET until = now() - interval '1 second'")
    body = {"client_id": str(uuid.uuid4()), "text": AGREED}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 409
    again = client.get("/api/pick/next", headers=as_("carol")).json()["item"]
    assert again["id"] == item["id"] and texts(again) == texts(item)  # the same order
    r = client.post(f"/api/pick/{item['id']}", json=body, headers=as_("carol"))
    assert r.status_code == 200
    with pool.connection() as c:
        assert c.execute("SELECT choice FROM decision").fetchone()["choice"] == "typed"


def test_two_deciders_at_once_never_share_an_item(client, pool) -> None:
    _audit_change(client, pool)
    role(pool, "bob", "trusted")
    role(pool, "carol", "trusted")
    me = {}
    with pool.connection() as c:
        for uid in ("bob", "carol"):
            me[uid] = c.execute("SELECT * FROM contributor WHERE uid = %s", (uid,)).fetchone()
    with pool.connection() as c:  # the lease row exists
        adjudicate.next_item(c, me["bob"], "adjudication")
        c.execute("UPDATE pick_lease SET until = NULL")
    got: dict = {}
    hold = threading.Event()

    def take(uid: str) -> None:
        with pool.connection() as c:
            got[uid] = adjudicate.next_item(c, me[uid], "adjudication")
            hold.wait(2)

    t = threading.Thread(target=take, args=("bob",))
    t.start()
    while "bob" not in got:
        time.sleep(0.01)
    with pool.connection() as c:  # bob's transaction holds the row: carol skips it
        assert adjudicate.next_item(c, me["carol"], "adjudication") is None
    hold.set()
    t.join()
    assert got["bob"] is not None


def test_a_missed_plant_on_an_audit_line_is_put_back_first(client, pool) -> None:
    set_config(pool, plant_rate=1.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (AGREED, R1))
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    pkg = claim(client, "alice", 520)
    cid, (opt,) = pkg["claim"]["id"], line(pkg, R1)["options"]
    put(client, cid, R1, key=opt["key"])  # the plant slipped by, nothing else changed
    with pool.connection() as c:
        assert adjudicate.items(c) == []
    # a second claim on another page: the plant missed and another change made
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (AGREED, region(522, 1)))
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.01 WHERE page = 522")
    pkg = claim(client, "alice", 522)
    cid2, (opt,) = pkg["claim"]["id"], line(pkg, region(522, 1))["options"]
    put(client, cid2, region(522, 1), text=opt["text"] + " Ամէն")
    with pool.connection() as c:
        (it,) = adjudicate.items(c)
    assert it["fix"] and it["options"] == [(AGREED, "machine"), (AGREED + " Ամէն", "change")]


def _planted_audit_line(client, pool) -> tuple[int, str]:
    """p520's R1 an audit line with a plant, alone in its package; the claim id and the
    option shown (the plant in it)."""
    set_config(pool, plant_rate=1.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (AGREED, R1))
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    pkg = claim(client, "alice", 520)
    (opt,) = line(pkg, R1)["options"]
    assert opt["text"] != AGREED  # the plant is in the option shown
    return pkg["claim"]["id"], opt["text"]


def test_a_plant_kept_after_a_line_first_marked_illegible_is_put_back(client, pool) -> None:
    """A line marked illegible when its page was first done keeps its plant unscored
    (``caught`` NULL); fixed later with the plant kept, the audit item's change has the
    plant put back, as the export puts it back."""
    cid, shown = _planted_audit_line(client, pool)
    r = put(client, cid, R1, text="x", status="illegible")
    assert r.json()["claim_state"] == "done"
    with pool.connection() as c:
        assert c.execute("SELECT caught FROM plant").fetchone()["caught"] is None
        assert adjudicate.items(c) == []  # an illegible save is no item
    # the done page corrected: the plant kept, another change made
    assert put(client, cid, R1, text=shown + " Ամէն").status_code == 200
    with pool.connection() as c:
        assert c.execute("SELECT caught FROM plant").fetchone()["caught"] is None  # kept
        (it,) = adjudicate.items(c)
    assert it["fix"] and it["options"] == [(AGREED, "machine"), (AGREED + " Ամէն", "change")]


def test_a_plant_stored_as_caught_that_todays_rule_calls_a_miss_is_put_back(
    client, pool
) -> None:
    """A plant whose stored ``caught`` is true (scored by an older rule) but which the
    save kept is put back in the audit item's change: the plant is judged again, as the
    export judges it."""
    cid, shown = _planted_audit_line(client, pool)
    put(client, cid, R1, text=shown + " Ամէն")
    with pool.connection() as c:
        assert c.execute("SELECT caught FROM plant").fetchone()["caught"] is False
        c.execute("UPDATE plant SET caught = true")  # as an older rule might have stored it
        (it,) = adjudicate.items(c)
    assert it["fix"] and it["options"] == [(AGREED, "machine"), (AGREED + " Ամէն", "change")]
    # a plant kept and nothing else changed is no item, whatever is stored
    assert put(client, cid, R1, text=shown).status_code == 200
    with pool.connection() as c:
        assert adjudicate.items(c) == []


def test_a_change_on_a_capital_is_marked(pool) -> None:
    cap = {"pos": 0, "letters": {"a": "Չ", "b": "Զ"}}
    assert adjudicate.capital_change(cap, "Չորս", "Զորս")
    assert not adjudicate.capital_change(cap, "Չորս", "Չորք")
    assert not adjudicate.capital_change(None, "Չորս", "Զորս")


# ------------------------------------------------------------------ reports


def test_a_report_on_a_line_outside_the_package_goes_to_adjudication(client, pool) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region = %s", (R2,))
    cid = claim(client, "alice", 520)["claim"]["id"]
    url = f"/api/claims/{cid}/reports"
    assert client.post(url, json={"region": R1, "text": "Ա"}, headers=as_("alice")).status_code == (
        422
    )  # in the package
    assert (
        client.post(
            url, json={"region": R2, "text": "Ս․ Ղուկ․ Բ․ 8․"}, headers=as_("alice")
        ).status_code
        == 422
    )  # unchanged
    assert (
        client.post(url, json={"region": R2, "text": "x"}, headers=as_("alice")).status_code == 422
    )
    r = client.post(url, json={"region": R2, "text": "Ս․ Ղուկ․ Բ․ 9․"}, headers=as_("alice"))
    assert r.status_code == 200
    again = client.post(url, json={"region": R2, "text": "Ս. Ղուկ. Բ. 9."}, headers=as_("alice"))
    assert again.status_code == 409  # the same correction, folded, is already open
    assert client.post(url, json={"region": R2, "text": "Ա"}, headers=as_("bob")).status_code == 403
    role(pool, "bob", "trusted")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    assert sorted(texts(item)) == ["Ս․ Ղուկ․ Բ․ 8․", "Ս․ Ղուկ․ Բ․ 9․"]


@pytest.mark.parametrize(
    "typed,current",
    [
        (lambda shown: shown[:-1] + "Բ", "Չ Բ"),  # the plant missed, another change made
        (lambda shown: shown, "Չ Ա"),  # the plant missed, nothing else changed
        (lambda shown: "Չ Բ", "Չ Բ"),  # the plant caught, another change made
    ],
)
def test_a_reports_current_text_has_a_missed_plant_put_back(client, pool, typed, current) -> None:
    """The current option on a report is the line's latest done save with a missed plant
    reverted, as the export reverts it; a caught one leaves the save as it is."""
    set_config(pool, plant_rate=1.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = 'Չ Ա' WHERE region = %s", (R1,))
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    pkg = claim(client, "alice", 520)
    cid, (opt,) = pkg["claim"]["id"], line(pkg, R1)["options"]
    with pool.connection() as c:
        p = c.execute("SELECT * FROM plant WHERE region = %s", (R1,)).fetchone()
    assert p["type"] == "confusable" and opt["text"] != "Չ Ա"  # Չ planted as Ձ or Զ
    assert put(client, cid, R1, text=typed(opt["text"])).status_code == 200
    with pool.connection() as c:
        alice = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        # a report on the line (the screen doesn't offer one; its route checks the package)
        c.execute(
            "INSERT INTO report (claim, region, contributor, text, raw_text) "
            "VALUES (%s, %s, %s, 'Չ Գ', 'Չ Գ')",
            (cid, R1, alice),
        )
        assert adjudicate._current(c, R1) == current
        (it,) = [it for it in adjudicate.items(c) if it["item"].startswith("report:")]
    assert it["options"] == [(current, "current"), ("Չ Գ", "report")]


# ------------------------------------------------------------------ admin


def test_the_admin_queue_lists_review_bad_crop_and_invalid(client, pool) -> None:
    role(pool, "carol", "admin")
    cid = claim(client, "alice", 520)["claim"]["id"]
    put(client, cid, R1, text="Ա՟")
    put(client, cid, R2, text="", status="bad-crop")
    put(client, cid, R3, text="Ա x", status="invalid")
    q = client.get("/api/admin/queue", headers=as_("carol")).json()
    assert sorted((x["line_id"], x["why"]) for x in q) == [
        ("p520.001", "needs-review"),
        ("p520.002", "bad-crop"),
        ("p520.003", "invalid"),
    ]
    assert client.get("/api/admin/review", headers=as_("carol")).status_code in (404, 405)


def test_the_catch_rate_is_reported_per_stratum(client, pool) -> None:
    role(pool, "carol", "admin")
    assert client.get("/api/admin/catch-rate", headers=as_("carol")).status_code == 422
    assert client.get("/api/admin/catch-rate?alpha=0.05", headers=as_("alice")).status_code == 403
    set_config(pool, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s", (AGREED,))
    pkg = claim(client, "alice", 521)
    cid = pkg["claim"]["id"]
    first, second = pkg["lines"]
    put(client, cid, first["region"], text=AGREED)  # caught
    put(client, cid, second["region"], key=second["options"][0]["key"])  # missed
    r = client.get("/api/admin/catch-rate?alpha=0.05", headers=as_("carol")).json()
    single = r["strata"]["single"]
    assert (single["plants"], single["caught"], single["c"]) == (2, 1, 0.5)
    assert single["c_lower"] == pytest.approx(clopper_pearson_lower(1, 2, 0.05))
    assert (single["lines"], single["placed"], single["realized_rate"]) == (2, 2, 1.0)
    assert r["strata"]["multi"]["plants"] == 0 and r["strata"]["multi"]["c"] is None
    # only plants drawn at the rate count
    with pool.connection() as c:
        assert {x["source"] for x in c.execute("SELECT source FROM plant")} == {"rate"}
        c.execute("UPDATE plant SET source = 'trap' WHERE caught")
    r = client.get("/api/admin/catch-rate?alpha=0.05", headers=as_("carol")).json()
    assert (r["strata"]["single"]["plants"], r["strata"]["single"]["caught"]) == (1, 0)


# ------------------------------------------------------------------ the seed


def test_load_stores_folded_readings_the_capital_and_the_engine_draw(
    pool, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("LABELER_AUTH", "dev")
    header = {
        "format": "labeler-seed",
        "version": 3,
        "layout": "review-2026",
        "page": 600,
        "page_number": "596",
        "render": {"width": 10, "height": 10},
        "section_titles": [],
        "image": "page_600/render.png",
        "engines": ["argon", "opus"],
        "raw": ["tess-calfa-n"],
        "groups": {"from": "dev"},
    }
    base = {"boundary": [], "bbox": [0, 0, 1, 1], "prefill_engine": "argon"}
    lines = [
        {
            **base,
            "region": "p600/" + "1" * 16,
            "line_id": "p600.001",
            "order": 1,
            "prefill": "Ա.",
            "readings": {"argon": "Ա.", "opus": "Ա.", "tess-calfa-n": "Բ."},
            "group": "consensus",
        },
        {
            **base,
            "region": "p600/" + "2" * 16,
            "line_id": "p600.002",
            "order": 2,
            "prefill": "Չորս",
            "readings": {"argon": "Չորս", "opus": "Չորս", "tess-calfa-n": None},
            "group": "consensus",
            "capital": {"pos": 0, "letters": {"argon": "Չ", "e": "Զ"}},
        },
    ]
    (tmp_path / "page_600.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *lines])
    )
    with pool.connection() as c:
        assert cli.load(c, tmp_path, cli.Seed.dev()) == {"added": 1, "unchanged": 0}
        rows = c.execute(
            "SELECT grp, u_audit, u_engine, readings, capital FROM region WHERE page = 600 "
            "ORDER BY ord"
        ).fetchall()
        assert cli.load(c, tmp_path, cli.Seed.dev()) == {"added": 0, "unchanged": 1}
    assert rows[0]["readings"] == {
        "trio": {"argon": "Ա․", "opus": "Ա․"},
        "engines": {"tess-calfa-n": "Բ․"},
    }
    assert rows[0]["grp"] == "consensus" and rows[0]["u_audit"] is not None
    assert 0 <= rows[0]["u_engine"] < 1
    # only its capital flagged: the line is flagged
    assert rows[1]["grp"] == "flagged" and rows[1]["u_audit"] is None
    assert rows[1]["capital"] == lines[1]["capital"]


def test_load_puts_a_typed_capital_into_the_prefill_and_every_reading(
    pool, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("LABELER_AUTH", "dev")
    header = {
        "format": "labeler-seed", "version": 3, "layout": "review-2026", "page": 601,
        "page_number": "597", "render": {"width": 10, "height": 10}, "section_titles": [],
        "image": "page_601/render.png", "engines": ["argon", "opus"], "raw": ["tess-calfa-n"],
        "groups": {"from": "dev"},
    }
    line = {
        "boundary": [], "bbox": [0, 0, 1, 1], "prefill_engine": "argon",
        "region": "p601/" + "3" * 16, "line_id": "p601.001", "order": 1,
        "prefill": "Եորս", "group": "consensus",
        "readings": {"argon": "Եորս", "opus": "որս", "tess-calfa-n": "Ձորս"},
        "capital": {"pos": 0, "letters": {"typed": "Ե", "draft": "Ե"}},
    }
    # typed capitals the draft doesn't give: a digit in their place, and none at all
    digit = {
        **line, "region": "p601/" + "4" * 16, "line_id": "p601.002", "order": 2,
        "prefill": "1 Կիւրակէին", "readings": {"argon": "1 Կիւրակէին", "opus": "1 Կիւրակէին"},
        "capital": {"pos": 2, "letters": {"typed": "Ի", "draft": "Կ"}},
    }
    lost = {
        **line, "region": "p601/" + "5" * 16, "line_id": "p601.003", "order": 3,
        "prefill": "յԱստուած", "readings": {"argon": "յԱստուած", "opus": "յԱստուած"},
        "capital": {"pos": 0, "letters": {"typed": "Ի", "draft": None}},
    }
    (tmp_path / "page_601.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, line, digit, lost])
    )
    with pool.connection() as c:
        assert cli.load(c, tmp_path, cli.Seed.dev()) == {"added": 1, "unchanged": 0}
        row, digit_row, lost_row = c.execute(
            "SELECT grp, prefill, prefill_raw, readings FROM region WHERE page = 601 "
            "ORDER BY ord"
        ).fetchall()
        assert cli.load(c, tmp_path, cli.Seed.dev()) == {"added": 0, "unchanged": 1}
    assert row["prefill"] == "Եորս" and row["prefill_raw"] == "Եորս"
    assert row["readings"] == {
        "trio": {"argon": "Եորս", "opus": "Եորս"},
        "engines": {"tess-calfa-n": "Եորս"},
    }
    assert row["grp"] == "consensus"  # a typed capital the draft gives isn't flagged
    # one the draft doesn't give: flagged, and nothing written in
    assert digit_row["grp"] == "flagged" and digit_row["prefill"] == "1 Կիւրակէին"
    assert digit_row["readings"]["trio"]["opus"] == "1 Կիւրակէին"
    assert lost_row["grp"] == "flagged" and lost_row["prefill"] == "յԱստուած"
