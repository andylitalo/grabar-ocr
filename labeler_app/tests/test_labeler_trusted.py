"""R1-1, trusted labelers (docs/phase_12_hosted_labeler.md, "R1 design"; maintainer,
2026-12-11): the role control on the admin page (``POST /api/admin/contributors/{id}/role``,
``role_change``), who decides the adjudication queue, each contributor's decisions on
the admin page, and the "Both readings wrong" tile (``admin.both_wrong``)."""

from __future__ import annotations

import json
import logging
import uuid

import psycopg
import pytest
from labeler_fixtures import as_, region

from labeler import admin, cli, db

R1 = region(520, 1)
AGREED = "Չորս տէր։"
CHANGED = "Չորս Տէր։"


def _sql(pool, sql: str, *args) -> list[dict]:
    with pool.connection() as c:
        cur = c.execute(sql, args)
        return cur.fetchall() if cur.description else []


def _id(pool, uid: str) -> int:
    return _sql(pool, "SELECT id FROM contributor WHERE uid = %s", uid)[0]["id"]


def _role(client, who: str, target: int, **body):
    return client.post(f"/api/admin/contributors/{target}/role", json=body, headers=as_(who))


@pytest.fixture
def carol_admin(pool, seeded) -> None:
    _sql(pool, "UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")


def _audit_change(client, pool, who: str = "alice") -> None:
    """p520's first line an audit line, changed by ``who`` on a done page: one item."""
    _sql(pool, "UPDATE region SET prefill = %s WHERE region = %s", AGREED, R1)
    _sql(
        pool,
        "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
        "ELSE 0.9 END WHERE page = 520",
        R1,
    )
    r = client.post("/api/claims", json={"page": 520}, headers=as_(who))
    assert r.status_code == 200, r.text
    cid = r.json()["claim"]["id"]
    body = {"client_id": str(uuid.uuid4()), "text": CHANGED}
    r = client.put(f"/api/claims/{cid}/lines/{R1}", json=body, headers=as_(who))
    assert r.json()["claim_state"] == "done"


# ------------------------------------------------------------------ the role control


def test_an_admin_sets_trusted_and_back_recorded_with_its_note_and_logged(
    client, pool, carol_admin, caplog
) -> None:
    bob, carol = _id(pool, "bob"), _id(pool, "carol")
    with caplog.at_level(logging.WARNING, logger="labeler"):
        r = _role(client, "carol", bob, role="trusted", note="20 pages, every plant caught")
        assert r.status_code == 200, r.text
        assert r.json() == {"contributor": bob, "role": "trusted"}
        assert _role(client, "carol", bob, role="contributor", note=" too fast ").json() == {
            "contributor": bob, "role": "contributor"
        }
    assert _sql(pool, "SELECT role FROM contributor WHERE id = %s", bob)[0]["role"] == "contributor"
    rows = _sql(pool, "SELECT * FROM role_change ORDER BY id")
    assert [(x["contributor"], x["role"], x["admin"], x["note"]) for x in rows] == [
        (bob, "trusted", carol, "20 pages, every plant caught"),
        (bob, "contributor", carol, "too fast"),
    ]
    lines = [json.loads(x.getMessage()) for x in caplog.records if x.name == "labeler"]
    assert lines == [
        {"role_change": rows[0]["id"], "contributor": bob, "role": "trusted", "admin": carol},
        {"role_change": rows[1]["id"], "contributor": bob, "role": "contributor", "admin": carol},
    ]  # the ids and the role: no note, no name, no email, and no `alert` key


def test_only_an_admin_sets_a_role(client, pool, carol_admin) -> None:
    bob = _id(pool, "bob")
    body = {"role": "trusted", "note": "why"}
    assert client.post(f"/api/admin/contributors/{bob}/role", json=body).status_code == 401
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'alice'")
    for who in ("alice", "bob"):  # a trusted labeler, a contributor (themselves)
        assert _role(client, who, bob, **body).status_code == 403
    assert _sql(pool, "SELECT count(*) AS n FROM role_change")[0]["n"] == 0


@pytest.mark.parametrize(
    "body",
    [
        {"role": "trusted", "note": ""},
        {"role": "trusted", "note": "   "},
        {"role": "trusted"},
        {"role": "admin", "note": "why"},
        {"role": "paused", "note": "why"},
        {"role": "trusted", "note": "x" * 2001},
    ],
)
def test_an_empty_note_or_another_role_is_refused(client, pool, carol_admin, body) -> None:
    bob = _id(pool, "bob")
    assert _role(client, "carol", bob, **body).status_code == 422
    assert _sql(pool, "SELECT role FROM contributor WHERE id = %s", bob)[0]["role"] == "contributor"
    assert _sql(pool, "SELECT count(*) AS n FROM role_change")[0]["n"] == 0


def test_an_admins_row_and_an_unknown_contributor_are_refused(client, pool, carol_admin) -> None:
    _sql(pool, "UPDATE contributor SET role = 'admin' WHERE uid = 'alice'")
    for target in ("alice", "carol"):  # another admin, and themselves
        r = _role(client, "carol", _id(pool, target), role="contributor", note="why")
        assert r.status_code == 409 and "add-contributor" in r.json()["detail"]
    assert _role(client, "carol", 999, role="trusted", note="why").status_code == 404
    assert _sql(pool, "SELECT count(*) AS n FROM role_change")[0]["n"] == 0
    roles = {x["uid"]: x["role"] for x in _sql(pool, "SELECT uid, role FROM contributor")}
    assert roles == {"alice": "admin", "bob": "contributor", "carol": "admin"}


def test_the_trust_report_lists_the_role_changes(client, pool, carol_admin) -> None:
    bob, carol = _id(pool, "bob"), _id(pool, "carol")
    report = client.get(f"/api/admin/contributors/{bob}/practice", headers=as_("carol")).json()
    assert report["role"] == "contributor" and report["role_changes"] == []
    _role(client, "carol", bob, role="trusted", note="ready")
    report = client.get(f"/api/admin/contributors/{bob}/practice", headers=as_("carol")).json()
    assert report["role"] == "trusted" and report["trust"] == "trained"
    (change,) = report["role_changes"]
    assert {k: change[k] for k in ("role", "admin", "note")} == {
        "role": "trusted", "admin": carol, "note": "ready"
    }
    assert report["changes"] == []  # the trust changes: a role change is not one


# ------------------------------------------------------------------ who decides


def test_a_contributor_made_trusted_decides_and_one_set_back_cant(client, pool, carol_admin) -> None:
    _audit_change(client, pool)
    bob = _id(pool, "bob")
    assert client.get("/api/pick/next", headers=as_("bob")).status_code == 403
    assert client.get("/api/progress", headers=as_("bob")).json()["decide"] is None
    _role(client, "carol", bob, role="trusted", note="ready")
    assert client.get("/api/progress", headers=as_("bob")).json()["decide"]["count"] == 1
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    assert item["line_id"] == "p520.001"
    _role(client, "carol", bob, role="contributor", note="not yet")
    assert client.get("/api/pick/next", headers=as_("bob")).status_code == 403
    body = {"client_id": str(uuid.uuid4()), "key": item["options"][0]["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 403
    assert _sql(pool, "SELECT count(*) AS n FROM decision")[0]["n"] == 0
    # the item bob held is let go at once: the next decider takes it, not after 5 minutes
    assert client.get("/api/pick/next", headers=as_("carol")).json()["item"]["id"] == item["id"]


def test_a_paused_decider_is_refused(client, pool) -> None:
    _audit_change(client, pool)
    _sql(pool, "UPDATE contributor SET role = 'trusted', trust = 'paused' WHERE uid = 'bob'")
    r = client.get("/api/pick/next", headers=as_("bob"))
    assert r.status_code == 403 and "paused" in r.json()["detail"]


def test_an_admins_own_page_waits_for_a_second_person(client, pool, carol_admin) -> None:
    """No override (R7): an admin's own change, on a page they claimed, is never theirs
    to decide; a trusted labeler decides it."""
    _audit_change(client, pool, who="carol")
    assert client.get("/api/pick/next", headers=as_("carol")).json() == {"item": None}
    assert client.get("/api/progress", headers=as_("carol")).json()["decide"]["count"] == 0
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    assert client.get("/api/pick/next", headers=as_("bob")).json()["item"] is not None


# ------------------------------------------------------------------ the admin page's numbers


def test_each_contributor_has_their_decisions(client, pool, carol_admin) -> None:
    _audit_change(client, pool)
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    body = {"client_id": str(uuid.uuid4()), "key": item["options"][0]["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200
    # a typo verdict's correction is a decision row, but no decision on the queue
    _sql(
        pool,
        "INSERT INTO decision (client_id, item, region, contributor, choice, text, raw_text, "
        "fix) VALUES (gen_random_uuid(), 'typo:' || gen_random_uuid(), %s, %s, 'typed', "
        "'Ա', 'Ա', true)",
        region(521, 1), _id(pool, "carol"),
    )
    r = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol"))
    people = {p["first_name"]: p for p in r.json()["contributors"]}
    assert {n: p["decisions"] for n, p in people.items()} == {"Alice": 0, "Bob": 1, "Carol": 0}


def _plant(
    pool, claim: int, reg: str, stratum: str, caught: bool | None, saves: list,
    source: str = "rate",
) -> None:
    """A scored plant on ``reg`` of ``claim``, and the line's saves in order: each an
    option key picked, None for a typed save, or ``(pick, status)``."""
    _sql(
        pool,
        "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
        "caught, shown, shown_pos, scored_at) VALUES (%s, %s, %s, %s, 'confusable', "
        "'{}', 'ա', 'բ', %s, 'բ', 0, now())",
        claim, reg, source, stratum, caught,
    )
    for save in saves:
        pick, status = save if isinstance(save, tuple) else (save, "done")
        _sql(
            pool,
            "INSERT INTO submission (client_id, claim, region, contributor, pass, text, "
            "raw_text, status, pick) SELECT gen_random_uuid(), %s, %s, contributor, pass, "
            "'Ա', 'Ա', %s, %s FROM claim WHERE id = %s",
            claim, reg, status, pick, claim,
        )


def _done_claim(pool, page: int, uid: str, pass_: str = "A", state: str = "done") -> int:
    return _sql(
        pool,
        "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
        "SELECT 'tonatsoyts', %s, %s, id, %s, now() FROM contributor WHERE uid = %s RETURNING id",
        page, pass_, state, uid,
    )[0]["id"]


def test_both_readings_wrong_counts_pass_as_shared_plants_and_reads_the_rule(
    client, pool, carol_admin
) -> None:
    a = _done_claim(pool, 520, "alice")
    _plant(pool, a, region(520, 1), "multi", True, [None])  # typed at the first save
    _plant(pool, a, region(520, 2), "multi", False, ["k1"])  # kept: a planted reading picked
    _plant(pool, a, region(520, 3), "single", True, [None])  # one option: beside the rule
    b = _done_claim(pool, 521, "bob")
    _plant(pool, b, region(521, 1), "multi", True, ["k1", None])  # picked, then corrected
    _plant(pool, b, region(521, 2), "multi", None, [])  # not checked: out
    c = _done_claim(pool, 522, "alice")
    _plant(pool, c, region(522, 1), "multi", False, ["k2"])
    # a first save marked illegible isn't "typed": the first done save was a pick
    d = _done_claim(pool, 520, "carol")
    _plant(pool, d, region(520, 3), "multi", True, [(None, "illegible"), "k1", None])
    # out: a pass-B claim's plant, a claim not done, and a plant not drawn at the rate
    _plant(pool, _done_claim(pool, 522, "bob", "B"), region(522, 1), "multi", False, ["k1"])
    _plant(pool, _done_claim(pool, 520, "bob", state="released"), region(520, 1), "multi",
           False, ["k1"])
    _plant(pool, d, region(520, 1), "multi", False, ["k1"], source="other")
    bw = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["both_wrong"]
    rule = admin.confirm_reading(3, 5)
    assert bw == {
        "plants": 5, "undone": 3, "kept": 2, "typed_first": 1, "picked_first": 2,
        "kept_pages": 2, "pages": 3, "single": {"plants": 1, "undone": 1},
        "known": {"plants": 0, "undone": 0},  # no known-answer item answered (R1-2)
        "lower": pytest.approx(rule["lower"]), "upper": pytest.approx(rule["upper"]),
        "reading": rule["reading"],
    }


@pytest.mark.parametrize(
    ("undone", "n", "upper", "reading"),
    [
        (4, 9, 0.749, "needed"),  # R0's count (Part 2(a)): the confirm is needed
        (35, 40, 0.949, "not needed"),  # what reversing it would take: lower 0.755
        (34, 40, 0.933, "collect more"),
        (7, 9, 0.959, "collect more"),
    ],
)
def test_the_rule_reads_the_one_sided_limits(undone, n, upper, reading) -> None:
    r = admin.confirm_reading(undone, n)
    assert r["upper"] == pytest.approx(upper, abs=5e-4) and r["reading"] == reading
    assert admin.confirm_reading(0, 0) == {"lower": None, "upper": None, "reading": "collect more"}


def test_no_plant_yet_reads_collect_more(client, pool, carol_admin) -> None:
    bw = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()["both_wrong"]
    assert (bw["plants"], bw["pages"], bw["upper"], bw["reading"]) == (0, 0, None, "collect more")


def test_a_decider_paused_lets_go_of_the_item_they_hold(client, pool, carol_admin) -> None:
    """Leaving trained (paused here) lets go a held pick item at once, as a role set back
    does: the next decider takes it, not after 5 minutes."""
    _audit_change(client, pool)
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    assert client.get("/api/pick/next", headers=as_("carol")).json() == {"item": None}  # held
    r = client.post(f"/api/admin/contributors/{_id(pool, 'bob')}/trust",
                    json={"trust": "paused", "note": "away"}, headers=as_("carol"))
    assert r.status_code == 200, r.text
    assert client.get("/api/pick/next", headers=as_("carol")).json()["item"]["id"] == item["id"]


# ------------------------------------------------------------------ add-contributor


def test_add_contributor_keeps_a_role_unless_given_and_never_makes_a_trusted_labeler(
    pool, seeded, carol_admin
) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
        assert cli.add_contributor(c, "bob", "Bob", "Smith")["role"] == "trusted"  # kept
        assert cli.add_contributor(c, "carol", "Carol")["role"] == "admin"
        assert cli.add_contributor(c, "dora", "Dora")["role"] == "contributor"  # new
        assert cli.add_contributor(c, "dora", "Dora", role="admin")["role"] == "admin"
        assert cli.add_contributor(c, "dora", "Dora", role="contributor")["role"] == "contributor"
        with pytest.raises(ValueError, match="admin page"):
            cli.add_contributor(c, "bob", "Bob", role="trusted")
        assert c.execute("SELECT role FROM contributor WHERE uid = 'bob'").fetchone()["role"] == "trusted"
    with pytest.raises(SystemExit):  # the command offers contributor and admin only
        cli.main(["add-contributor", "erin", "Erin", "--role", "trusted"])


# ------------------------------------------------------------------ the schema


def test_the_schema_applies_over_a_database_holding_role_changes(pool, seeded) -> None:
    with pool.connection() as c:
        c.execute(
            "INSERT INTO role_change (contributor, role, admin, note) "
            "SELECT k.id, 'trusted', k.id, 'kept' FROM contributor k WHERE uid = 'bob'"
        )
        before = c.execute("SELECT * FROM role_change").fetchall()
        db.apply_schema(c)
        assert c.execute("SELECT * FROM role_change").fetchall() == before
        with pytest.raises(psycopg.errors.CheckViolation):  # admins aren't set here
            c.execute(
                "INSERT INTO role_change (contributor, role, admin, note) "
                "SELECT id, 'admin', id, 'no' FROM contributor WHERE uid = 'bob'"
            )
