"""Trust and practice per book (docs/backlog/second_book.md, section 4; maintainer,
2026-12-23): trust on one book doesn't carry over to another, but someone trained on one
book practises the next on a one-page set, is ``provisional`` there, and their first
``VERIFY_PLANTS`` checked plants in real work on it decide; practice pages served by the
chosen book; the command line's ``--book``; and the schema, which the running revision
(3ae3dc3, live) keeps writing to.

Every key here is made up for the tests (``test_labeler_practice.LINES``)."""

from __future__ import annotations

import json
import random
import uuid
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest
from grabar_shared import ids
from grabar_shared.text import fold
from labeler_fixtures import agree, as_, region
from test_labeler_known import G1, _decide, _gold, _next, _rate
from test_labeler_practice import LINES, key_files
from test_labeler_trusted import _audit_change, _sql

from labeler import admin, claims, cli, db, known, practice
from labeler.errors import Conflict, Forbidden, Invalid

CH, TON = "chashots", "tonatsoyts"
PRACTICE = (530, 531, 532, 533)  # the Ճաշոց's practice pages here, in order
REAL = {540: 2, 541: 2, 542: 1, 543: 1}  # the Ճաշոց's real pages: their lines
AGREED = "Չորս տէր։"  # every real line's one reading: a plant on each (plant_rate_single 1)
OLD = Path(__file__).parent / "data" / "schema_8efeac8.sql"  # main before the book key


def ch(page: int, n: int) -> str:
    return ids.in_book(region(page, n), CH)


KEYS = {ch(p, n): k for p in PRACTICE for n, (_, _, k) in enumerate(LINES, 1)}


def _ch_page(c, page: int, lines: list[tuple[str, tuple | None]]) -> None:
    """A Ճաշոց page with ``lines`` (``(prefill, the trio's readings or None)``), and the
    book's audit share, which a load writes (``claims.audit_share``)."""
    c.execute(
        "INSERT INTO page (book, page, page_number, layout, width, height, image) "
        "VALUES (%s, %s, %s, 'chashots-2026', 100, 100, %s)",
        (CH, page, str(page - 6), f"chashots/page_{page}/render.png"),
    )
    c.execute("INSERT INTO config (key, value) VALUES ('chashots:audit_share', '0.10') "
              "ON CONFLICT (key) DO NOTHING")
    for n, (pre, trio) in enumerate(lines, 1):
        box = [[0, 10 * n], [100, 10 * n], [100, 10 * n + 9], [0, 10 * n + 9]]
        readings = (
            {} if trio is None
            else {"trio": {r: fold(t) for r, t in zip(("argon", "opus", "gpt"), trio)}}
        )
        c.execute(
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, "
            "prefill_engine, prefill_raw, prefill, readings) VALUES "
            "(%s, %s, %s, %s, %s, %s, %s, 'gemini', %s, %s, %s)",
            (
                ch(page, n), CH, page, ids.line_id(CH, page, n), n, json.dumps(box),
                json.dumps([0, 10 * n, 100, 10 * n + 9]), pre, fold(pre), json.dumps(readings),
            ),
        )


@pytest.fixture
def books(pool, seeded: Path) -> Path:
    """The Տօնացոյց's three pages (``seeded``) and a Ճաշոց with four practice pages and
    four real pages, every real line planted. ``dora`` is trained on the Տօնացոյց only,
    ``erin`` new, ``andy`` an admin; alice, bob and carol are trained on both books."""
    with pool.connection() as c:
        c.execute("UPDATE config SET value = '0' WHERE key = 'blank_rate'")
        c.execute("UPDATE config SET value = '1.0' WHERE key = 'plant_rate_single'")
        for i, page in enumerate(PRACTICE):
            _ch_page(c, page, [(pre, trio) for pre, trio, _ in LINES])
            root = key_files(seeded / f"k{page}", page=page)
            cli.load_practice(c, root, [page], add=i > 0, book=CH)
        for page, n in REAL.items():
            _ch_page(c, page, [(AGREED, None)] * n)
        cli.add_contributor(c, "dora", "Dora")
        cli.add_contributor(c, "erin", "Erin")
        cli.add_contributor(c, "andy", "Andy", role="admin")
        c.execute("UPDATE contributor SET trust = 'trained' WHERE uid = 'dora'")
        for uid in ("dora", "erin", "andy"):
            agree(c, uid)
    return seeded


def _id(pool, uid: str) -> int:
    with pool.connection() as c:
        return c.execute("SELECT id FROM contributor WHERE uid = %s", (uid,)).fetchone()["id"]


def me(client, who: str) -> dict:
    return client.get("/api/me", headers=as_(who)).json()


def choose(client, who: str, book: str) -> None:
    r = client.post("/api/me/book", json={"book": book}, headers=as_(who))
    assert r.status_code == 200, r.text


def start(client, who: str) -> dict:
    r = client.post("/api/practice", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def put(client, aid: int, reg: str, who: str, **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.put(f"/api/practice/{aid}/lines/{reg}", headers=as_(who), json=body)


def all_right(client, pkg: dict, who: str) -> None:
    for x in pkg["lines"]:
        if x["in_package"]:
            assert put(client, pkg["attempt"]["id"], x["region"], who, text=KEYS[x["region"]])


def with_new_error(client, pool, pkg: dict, who: str) -> None:
    """Every line right but a clean one (no plant, its one reading its key) missing its
    final ։: a new error."""
    aid = pkg["attempt"]["id"]
    with pool.connection() as c:
        planted = {r["region"] for r in c.execute(
            "SELECT region FROM practice_plant WHERE attempt = %s", (aid,))}
    bad = next(x["region"] for x in pkg["lines"][:3] if x["region"] not in planted)
    put(client, aid, bad, who, text=KEYS[bad][:-1])
    for x in pkg["lines"]:
        if x["region"] != bad:
            put(client, aid, x["region"], who, text=KEYS[x["region"]])


def provisional(client, who: str = "dora") -> None:
    """``who`` (trained on the Տօնացոյց) chooses the Ճաշոց and passes its one-page set."""
    choose(client, who, CH)
    pkg = start(client, who)
    assert pkg["set"]["pages"] == [PRACTICE[0]]
    all_right(client, pkg, who)
    assert me(client, who)["trust"] == "provisional"


def work(client, who: str, page: int, caught: int) -> None:
    """``who`` claims ``page`` of my chosen book and saves every line, the first
    ``caught`` typed right (the plant undone), the rest picked as shown (the plant kept)."""
    r = client.post("/api/claims", json={"page": page}, headers=as_(who))
    assert r.status_code == 200, r.text
    cid = r.json()["claim"]["id"]
    for i, ln in enumerate(r.json()["lines"]):
        body = {"text": AGREED} if i < caught else {"key": ln["options"][0]["key"]}
        body["client_id"] = str(uuid.uuid4())
        r = client.put(f"/api/claims/{cid}/lines/{ln['region']}", json=body, headers=as_(who))
        assert r.status_code == 200, r.text


def check(pool, uid: str, book: str = CH) -> dict | None:
    """Where ``uid``'s check on ``book`` stands, as the admin report shows it (home shows
    only that one is under way)."""
    with pool.connection() as c:
        return practice.verification(c, _id(pool, uid), book)


def changes(pool, uid: str) -> list[tuple]:
    with pool.connection() as c:
        return [
            (r["book"], r["trust"], r["source"])
            for r in c.execute(
                "SELECT t.* FROM trust_change t JOIN contributor k ON k.id = t.contributor "
                "WHERE k.uid = %s ORDER BY t.id",
                (uid,),
            )
        ]


def alerts(pool, kind: str) -> list[dict]:
    with pool.connection() as c:
        return c.execute("SELECT * FROM alert WHERE kind = %s ORDER BY id", (kind,)).fetchall()


# ------------------------------------------------------------------ trust per book


def test_trust_is_per_book_and_gates_the_chosen_book(client, pool, books) -> None:
    """Dora is trained on the Տօնացոյց only: real work there, practice on the Ճաշոց,
    whichever book a request names. With no row of hers for the Ճաշոց, she is in
    practice there since she joined."""
    got = me(client, "dora")
    assert (got["book"], got["trust"], got["practice"], got["verification"]) == (
        TON, "trained", None, None,
    )
    r = client.post("/api/claims", json={"page": 540, "book": CH}, headers=as_("dora"))
    assert r.status_code == 403 and "practice pages come first" in r.json()["detail"]
    choose(client, "dora", CH)
    got = me(client, "dora")
    assert (got["book"], got["trust"]) == (CH, "practice")
    assert got["practice"]["book"] == CH and got["practice"]["state"] == "todo"
    for r in (
        client.post("/api/claims", json={}, headers=as_("dora")),
        client.get("/api/pick/next", headers=as_("dora")),
    ):
        assert r.status_code == 403 and "practice" in r.json()["detail"]
    # the book named is the one that gates: her Տօնացոյց page, from the Ճաշոց
    r = client.post("/api/claims", json={"page": 520, "book": TON}, headers=as_("dora"))
    assert r.status_code == 200, r.text
    with pool.connection() as c:
        dora = c.execute("SELECT * FROM contributor WHERE uid = 'dora'").fetchone()
        assert practice.trust_of(c, dora["id"], CH) == {
            "trust": "practice", "trust_at": dora["created_at"],
        }
        assert practice.trust_of(c, dora["id"], TON) == {
            "trust": "trained", "trust_at": dora["trust_at"],
        }
        assert c.execute("SELECT count(*) AS n FROM book_trust WHERE contributor = %s",
                         (dora["id"],)).fetchone()["n"] == 0
    with pool.connection() as c:  # the admin page's contributors, on each book
        trust = {
            b: next((p["trust"], p["trust_at"]) for p in admin.contributors(c, [], b)
                    if p["id"] == dora["id"])
            for b in (TON, CH)
        }
    assert trust == {
        TON: ("trained", dora["trust_at"].isoformat()),
        CH: ("practice", dora["created_at"].isoformat()),
    }


def test_the_book_trust_table_holds_no_tonatsoyts_row(pool, books) -> None:
    with pool.connection() as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO book_trust (contributor, book, trust) "
                  "SELECT id, 'tonatsoyts', 'trained' FROM contributor WHERE uid = 'dora'")


def test_a_trust_change_on_one_book_leaves_the_other(client, pool, books) -> None:
    """The admin's change names its book (``?book=``, else the admin's chosen one): it
    releases a page of that book only, and the report reads that book."""
    dora = _id(pool, "dora")
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("dora")).json()
    r = client.post(
        f"/api/admin/contributors/{dora}/trust?book={CH}", headers=as_("andy"),
        json={"trust": "paused", "note": "not this book yet"},
    )
    assert r.status_code == 200 and (r.json()["book"], r.json()["trust"]) == (CH, "paused")
    with pool.connection() as c:
        held = c.execute("SELECT state FROM claim WHERE id = %s", (pkg["claim"]["id"],))
        assert held.fetchone()["state"] == "active"  # her Տօնացոյց page stays hers
    rep = client.get(f"/api/admin/contributors/{dora}/practice?book={CH}",
                     headers=as_("andy")).json()
    assert (rep["book"], rep["book_title"], rep["trust"]) == (CH, "Ճաշոց Գիրք (Jerusalem, 1967)",
                                                             "paused")
    assert [c["note"] for c in rep["changes"]] == ["not this book yet"] and rep["claim"] is None
    rep = client.get(f"/api/admin/contributors/{dora}/practice", headers=as_("andy")).json()
    assert (rep["book"], rep["trust"], rep["changes"]) == (TON, "trained", [])
    assert rep["claim"]["id"] == pkg["claim"]["id"]
    r = client.post(f"/api/admin/contributors/{dora}/trust", headers=as_("andy"),
                    json={"trust": "provisional"})
    assert r.status_code == 422  # only a one-page set makes it
    # the Տօնացոյց's change releases her Տօնացոյց page, as it always has
    r = client.post(f"/api/admin/contributors/{dora}/trust", headers=as_("andy"),
                    json={"trust": "paused"})
    assert r.status_code == 200 and r.json()["book"] == TON
    with pool.connection() as c:
        held = c.execute("SELECT state FROM claim WHERE id = %s", (pkg["claim"]["id"],))
        assert held.fetchone()["state"] == "released"
    assert changes(pool, "dora") == [(CH, "paused", "admin"), (TON, "paused", "admin")]


def test_choosing_a_book_waits_for_the_practice_page_open_on_another(client, books) -> None:
    choose(client, "erin", CH)
    start(client, "erin")
    r = client.post("/api/me/book", json={"book": TON}, headers=as_("erin"))
    assert r.status_code == 409 and "practice page you have open" in r.json()["detail"]


# ------------------------------------------------------------------ the short set


def test_trained_on_another_book_practises_one_page_and_is_provisional(
    client, pool, books
) -> None:
    dora = _id(pool, "dora")
    with pool.connection() as c:
        before = c.execute("SELECT trust, trust_at FROM contributor WHERE id = %s",
                           (dora,)).fetchone()
    choose(client, "dora", CH)
    st = me(client, "dora")["practice"]
    assert (st["state"], st["set_pages"], st["short"]) == ("todo", 1, True)
    assert [p["page"] for p in st["pages"]] == [PRACTICE[0]]
    pkg = start(client, "dora")
    assert pkg["set"]["pages"] == [PRACTICE[0]]
    all_right(client, pkg, "dora")
    result = client.get(f"/api/practice/{pkg['attempt']['id']}/result", headers=as_("dora"))
    assert result.json()["set"]["state"] == "passed" and result.json()["trust"] == "provisional"
    assert result.json()["practice"] is None
    got = me(client, "dora")
    assert (got["trust"], got["practice"]) == ("provisional", None)
    assert got["verification"] == {"book": CH}  # under way: home shows no counts
    assert check(pool, "dora") == {
        "book": CH, "checked": 0, "caught": 0, "of": 4, "needed": 2, "pages": 0,
    }
    report = client.get(f"/api/admin/contributors/{dora}/practice?book={CH}",
                        headers=as_("andy")).json()
    assert report["verification"] == check(pool, "dora")  # the admin page has the counts
    assert changes(pool, "dora") == [(CH, "provisional", "practice")]
    with pool.connection() as c:  # her Տօնացոյց trust is as it was
        assert c.execute("SELECT trust, trust_at FROM contributor WHERE id = %s",
                         (dora,)).fetchone() == before
        assert c.execute("SELECT short FROM practice_set").fetchone()["short"] is True
    # provisional does real work
    assert client.post("/api/claims", json={"page": 540}, headers=as_("dora")).status_code == 200


def test_a_new_contributor_does_the_full_set(client, books) -> None:
    choose(client, "erin", CH)
    st = me(client, "erin")["practice"]
    assert (st["set_pages"], st["short"]) == (2, False)
    assert [p["page"] for p in st["pages"]] == list(PRACTICE[:2])


def test_a_failed_short_set_is_followed_by_the_full_set(client, pool, books) -> None:
    choose(client, "dora", CH)
    pkg = start(client, "dora")
    with_new_error(client, pool, pkg, "dora")
    st = me(client, "dora")["practice"]
    assert (st["state"], st["failed_sets"], st["set_pages"], st["short"]) == ("todo", 1, 2, False)
    assert [p["page"] for p in st["pages"]] == list(PRACTICE[1:3])
    second = start(client, "dora")
    assert second["set"]["pages"] == list(PRACTICE[1:3])
    all_right(client, second, "dora")
    all_right(client, start(client, "dora"), "dora")
    assert me(client, "dora")["trust"] == "trained"  # a full set: trained, no check
    assert changes(pool, "dora") == [(CH, "trained", "practice")]


def test_the_maintainer_setting_practice_again_means_the_full_set(
    client, pool, books, pg_url: str, monkeypatch, capsys
) -> None:
    provisional(client)
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["trust", "dora", "practice", "--book", CH, "--note", "again"])
    assert "is now practice on chashots" in capsys.readouterr().out
    st = me(client, "dora")["practice"]
    assert (st["set_pages"], st["short"], st["failed_sets"]) == (2, False, 0)
    with pool.connection() as c:  # the Տօնացոյց's trust, with no --book, is hers alone
        assert c.execute("SELECT trust FROM contributor WHERE uid = 'dora'").fetchone() == {
            "trust": "trained"
        }
    cli.main(["trust", "dora", "paused"])
    assert "is now paused on tonatsoyts" in capsys.readouterr().out
    assert me(client, "dora")["trust"] == "practice"  # her chosen book's: the Ճաշոց
    assert changes(pool, "dora")[-2:] == [(CH, "practice", "cli"), (TON, "paused", "cli")]
    with pytest.raises(SystemExit):  # provisional isn't the maintainer's to set
        cli.main(["trust", "dora", "provisional", "--book", CH])


# ------------------------------------------------------------------ the check


def test_the_check_passes_at_four_plants_with_half_caught(client, pool, books) -> None:
    provisional(client)
    work(client, "dora", 540, caught=0)  # 2 of the 4 missed: still reachable
    assert me(client, "dora")["trust"] == "provisional"
    assert (check(pool, "dora")["checked"], check(pool, "dora")["caught"]) == (2, 0)
    work(client, "dora", 541, caught=2)  # 2 of 4: the set's bar (caught × 2 ≥ checked)
    got = me(client, "dora")
    assert (got["trust"], got["verification"]) == ("trained", None)
    assert changes(pool, "dora") == [(CH, "provisional", "practice"), (CH, "trained", "verification")]
    assert alerts(pool, "provisional check failed") == []


def test_one_of_four_fails_the_check_and_the_next_set_is_full(client, pool, books) -> None:
    provisional(client)
    work(client, "dora", 540, caught=0)
    work(client, "dora", 541, caught=1)  # 1 of 4
    got = me(client, "dora")
    assert got["trust"] == "practice" and got["verification"] is None
    st = got["practice"]
    assert (st["set_pages"], st["short"], st["failed_sets"]) == (2, False, 0)
    assert [p["page"] for p in st["pages"]] == list(PRACTICE[1:3])  # PRACTICE[0] was hers
    assert changes(pool, "dora")[-1] == (CH, "practice", "verification")
    (a,) = alerts(pool, "provisional check failed")
    assert (a["book"], a["page"], a["detail"]) == (
        CH, None, {"book": CH, "checked": 4, "caught": 1, "of": 4, "pages": [
            {"page": 540, "page_number": "534", "pass": "A"},
            {"page": 541, "page_number": "535", "pass": "A"},
        ]},
    )
    assert client.post("/api/claims", json={}, headers=as_("dora")).status_code == 403
    with pool.connection() as c:
        assert c.execute("SELECT trust FROM contributor WHERE uid = 'dora'").fetchone() == {
            "trust": "trained"
        }


def test_three_misses_fail_the_check_early(client, pool, books) -> None:
    """2 missed on p540, then a third on p542 (one line): with 3 of 4 missed the bar can't
    be met, so the check fails at 3, with an alert."""
    provisional(client)
    work(client, "dora", 540, caught=0)
    work(client, "dora", 542, caught=0)
    got = me(client, "dora")
    assert got["trust"] == "practice"
    (a,) = alerts(pool, "provisional check failed")
    assert a["detail"] == {"book": CH, "checked": 3, "caught": 0, "of": 4, "pages": [
        {"page": 540, "page_number": "534", "pass": "A"},
        {"page": 542, "page_number": "536", "pass": "A"},
    ]}
    assert claims.alert_summary("provisional check failed", 7, "Dora", None, None, a["detail"]) == (
        "Dora (contributor 7) failed the check on chashots (0 of 3 plants found); full set "
        "next; 2 pages done while provisional, none requeued automatically; see "
        "requeue-provisional"
    )


def test_six_pages_with_the_check_open_alert_the_maintainer_once(client, pool, books) -> None:
    """A bound on staying provisional (maintainer, 2026-12-23): once Dora has finished
    ``PROVISIONAL_PAGES`` (6) pages of the Ճաշոց with fewer than 4 checked plants, the
    maintainer is alerted, with the counts, once; she stays provisional and works on."""
    assert practice.PROVISIONAL_PAGES == 6
    extra = range(544, 549)
    with pool.connection() as c:
        for page in extra:
            _ch_page(c, page, [(AGREED, None)])
    provisional(client)
    work(client, "dora", 540, caught=2)  # 2 checked, both caught
    with pool.connection() as c:  # no plants from here on
        c.execute("UPDATE config SET value = '0' WHERE key = 'plant_rate_single'")
    for page in extra[:4]:
        work(client, "dora", page, caught=0)
    assert alerts(pool, "provisional check open") == []  # 5 pages
    work(client, "dora", extra[4], caught=0)
    (a,) = alerts(pool, "provisional check open")
    assert (a["book"], a["page"], a["contributor"]) == (CH, None, _id(pool, "dora"))
    assert a["detail"] == {
        "book": CH, "pages": 6, "checked": 2, "caught": 2, "of": 4, "bound": 6,
    }
    assert claims.alert_summary("provisional check open", 7, "Dora", None, None, a["detail"]) == (
        "Dora (contributor 7) has done 6 pages on chashots while provisional, check open "
        "(2 of 4 plants checked, 2 found)"
    )
    with pool.connection() as c:
        c.execute("UPDATE config SET value = '1.0' WHERE key = 'plant_rate_single'")
    work(client, "dora", 541, caught=2)  # a seventh page, with plants: the check passes
    assert len(alerts(pool, "provisional check open")) == 1
    assert me(client, "dora")["trust"] == "trained"


def test_the_open_check_alert_is_once_per_person_and_book(client, pool, books) -> None:
    """A seventh page with the check still open alerts no more, and no trust changes."""
    extra = range(544, 551)
    with pool.connection() as c:
        c.execute("UPDATE config SET value = '0' WHERE key = 'plant_rate_single'")
        for page in extra:
            _ch_page(c, page, [(AGREED, None)])
    provisional(client)
    for page in extra:
        work(client, "dora", page, caught=0)
    (a,) = alerts(pool, "provisional check open")
    assert a["detail"]["pages"] == 6
    assert me(client, "dora")["trust"] == "provisional"
    assert check(pool, "dora")["pages"] == 7
    assert changes(pool, "dora") == [(CH, "provisional", "practice")]


def test_a_page_released_or_lapsed_is_not_one_finished_while_provisional(
    client, pool, books
) -> None:
    """Only done claims count toward ``PROVISIONAL_PAGES`` and are listed by a failed
    check (``practice.provisional_pages``): Dora releases p540 and lets p541 lapse, then
    finishes three one-line pages, each plant missed, and fails at the third miss."""
    with pool.connection() as c:
        for page in (544, 545):
            _ch_page(c, page, [(AGREED, None)])
    provisional(client)
    cid, _ = _claim(client, pool, "dora", 540)
    r = client.post(f"/api/claims/{cid}/release", headers=as_("dora"))
    assert r.status_code == 200, r.text
    cid, _ = _claim(client, pool, "dora", 541)
    with pool.connection() as c:
        c.execute("UPDATE claim SET state = 'lapsed', ended_at = now() WHERE id = %s", (cid,))
        states = {r["page"]: r["state"] for r in c.execute(
            "SELECT page, state FROM claim WHERE contributor = %s", (_id(pool, "dora"),))}
    assert states == {540: "released", 541: "lapsed"}
    assert check(pool, "dora")["pages"] == 0
    work(client, "dora", 542, caught=0)
    work(client, "dora", 544, caught=0)
    assert check(pool, "dora")["pages"] == 2
    work(client, "dora", 545, caught=0)  # a third miss: the check fails
    (a,) = alerts(pool, "provisional check failed")
    assert [x["page"] for x in a["detail"]["pages"]] == [542, 544, 545]


def _ch_check(pool, page: int) -> None:
    """A gold line, the first of Ճաշոց ``page``, with a reading one letter off, on a page
    alice has done in pass A: a known-answer item of the Ճաշոց for anyone else."""
    reg, answer = ch(page, 1), fold(AGREED)
    with pool.connection() as c:
        c.execute(
            "UPDATE region SET readings = %s WHERE region = %s",
            (json.dumps({"trio": {"a": answer, "b": fold("Չորս տէր")}}), reg),
        )
        c.execute("INSERT INTO gold (region, answer, source) VALUES (%s, %s, 'made-up')",
                  (reg, answer))
        c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
            "SELECT %s, %s, 'A', id, 'done', now() FROM contributor WHERE uid = 'alice'",
            (CH, page),
        )


def test_a_provisional_contributor_does_real_pages_but_decides_nothing(
    client, pool, books
) -> None:
    """Deciding needs ``trained`` on the item's book (maintainer, 2026-12-23): Dora, a
    trusted labeler provisional on the Ճաշոց, does its pages, but the pick screen refuses
    her there, home offers her nothing to decide, and a known-answer item of it leased to
    her is refused when she answers. Her Տօնացոյց items she decides as before; once her
    Ճաշոց check passes, that book's too."""
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'dora'")
    _rate(pool, 0)
    provisional(client)
    r = client.get("/api/pick/next", headers=as_("dora"))
    assert r.status_code == 403 and "check on this book" in r.json()["detail"], r.text
    assert client.get("/api/progress", headers=as_("dora")).json()["decide"] is None
    _ch_check(pool, 543)
    with pool.connection() as c:
        dora = c.execute("SELECT * FROM contributor WHERE uid = 'dora'").fetchone()
        drawn = known.draw(c, dora, random.Random(4))
        assert drawn is not None
        lease = known.lease(c, drawn["id"], dora, timedelta(minutes=5))
    r = _decide(client, {"id": lease["token"]}, who="dora", key=lease["options"][0]["key"])
    assert r.status_code == 403 and "check on this book" in r.json()["detail"], r.text
    assert _sql(pool, "SELECT count(*) AS n FROM known_item WHERE answered_at IS NOT NULL"
                )[0]["n"] == 0
    # the Տօնացոյց, where she is trained: as before
    _audit_change(client, pool)
    choose(client, "dora", TON)
    assert client.get("/api/progress", headers=as_("dora")).json()["decide"]["count"] == 1
    item = _next(client, "dora")
    assert item["line_id"] == "p520.001"
    assert _decide(client, item, who="dora", key=item["options"][0]["key"]).status_code == 200
    # the check passed: the Ճաշոց's items are hers to decide
    choose(client, "dora", CH)
    work(client, "dora", 540, caught=2)
    work(client, "dora", 541, caught=2)
    assert me(client, "dora")["trust"] == "trained"
    assert client.get("/api/progress", headers=as_("dora")).json()["decide"] is not None
    assert client.get("/api/pick/next", headers=as_("dora")).status_code == 200


def test_the_check_counts_only_its_books_plants(client, pool, books) -> None:
    """Plants on the Տօնացոյց, before and since, are no part of the Ճաշոց's check."""
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE book = %s", (fold(AGREED), TON))
    work(client, "dora", 522, caught=0)  # a Տօնացոյց page, before her Ճաշոց practice
    with pool.connection() as c:
        assert claims.recent_plants(c, _id(pool, "dora")) == [False]
    provisional(client)
    assert check(pool, "dora")["checked"] == 0
    choose(client, "dora", TON)
    work(client, "dora", 521, caught=0)  # on the Տօնացոյց since: still none of the Ճաշոց's
    choose(client, "dora", CH)
    assert check(pool, "dora")["checked"] == 0


def test_plants_from_before_the_provisional_trust_are_no_part_of_the_check(
    client, pool, books
) -> None:
    """The check counts from the book's ``trust_at`` (``practice.verification``): Andy,
    an admin, labels a Ճաշոց page (both its plants missed), is made a contributor
    (``cli add-contributor --role contributor``) trained on the Տօնացոյց, and passes the
    Ճաշոց's short set, his trust there never set before. His admin plants, scored before
    he was provisional, are not his check's."""
    andy = _id(pool, "andy")
    choose(client, "andy", CH)
    work(client, "andy", 540, caught=0)
    with pool.connection() as c:
        assert claims.recent_plants(c, andy) == [False, False]
        cli.add_contributor(c, "andy", "Andy", role="contributor")
        c.execute("UPDATE contributor SET trust = 'trained' WHERE id = %s", (andy,))
    provisional(client, "andy")
    assert (check(pool, "andy")["checked"], check(pool, "andy")["pages"]) == (0, 0)
    work(client, "andy", 541, caught=2)
    got = check(pool, "andy")
    assert (got["checked"], got["caught"], got["pages"]) == (2, 2, 1)


def test_a_trust_change_on_another_book_waits_for_a_save_under_way(pool, books) -> None:
    """``set_trust`` on the Ճաշոց locks the contributor's row, as the Տօնացոյց's UPDATE
    does: while a save or a decision of theirs holds it (``claims.lock_person``), the
    change waits, so it never interleaves with that save's check
    (``practice.verify``)."""
    dora = _id(pool, "dora")
    with pool.connection() as a, pool.connection() as b:
        claims.lock_person(a, {"id": dora})
        b.execute("SET LOCAL lock_timeout = '200ms'")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            practice.set_trust(b, dora, "paused", "cli", book=CH)
        b.rollback()
        a.rollback()
    with pool.connection() as c:
        assert practice.trust_of(c, dora, CH)["trust"] == "practice"


# ------------------------------------------------------------------ the claim's book gates


def _outside(pool, reg: str) -> None:
    """``reg`` out of its page's package (consensus, nothing to audit): a line to report."""
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region = %s",
                  (reg,))


def _claim(client, pool, who: str, page: int, book: str | None = None) -> tuple[int, list]:
    """``who`` claims ``page`` (of ``book``, else their chosen one): the claim's id and
    its package's lines."""
    body = {"page": page} | ({"book": book} if book else {})
    r = client.post("/api/claims", json=body, headers=as_(who))
    assert r.status_code == 200, r.text
    cid = r.json()["claim"]["id"]
    with pool.connection() as c:
        return cid, [x["region"] for x in c.execute(
            "SELECT region FROM claim_line WHERE claim = %s ORDER BY region", (cid,))]


def _save(client, who: str, cid: int, reg: str):
    body = {"client_id": str(uuid.uuid4()), "text": AGREED}
    return client.put(f"/api/claims/{cid}/lines/{reg}", json=body, headers=as_(who))


def _report(client, who: str, cid: int, reg: str):
    return client.post(f"/api/claims/{cid}/reports", json={"region": reg, "text": AGREED},
                       headers=as_(who))


def test_a_claims_book_gates_its_edits_and_reports_whichever_book_is_chosen(
    client, pool, books
) -> None:
    """Alice, paused on the Ճաշոց after a page of it, and Dora, in practice there again
    after a failed check, choose the Տօնացոյց, where both are trained: an edit of their
    done Ճաշոց page and a report on it are refused, by the Ճաշոց's trust."""
    alice = _id(pool, "alice")
    _outside(pool, ch(540, 2))
    choose(client, "alice", CH)
    cid, lines = _claim(client, pool, "alice", 540)
    assert lines == [ch(540, 1)]
    r = _save(client, "alice", cid, ch(540, 1))
    assert r.status_code == 200 and r.json()["claim_state"] == "done"
    with pool.connection() as c:
        practice.set_trust(c, alice, "paused", "cli", book=CH)
    choose(client, "alice", TON)
    assert me(client, "alice")["trust"] == "trained"
    for r in (_save(client, "alice", cid, ch(540, 1)), _report(client, "alice", cid, ch(540, 2))):
        assert r.status_code == 403 and "paused" in r.json()["detail"], r.text

    provisional(client)
    work(client, "dora", 541, caught=0)
    work(client, "dora", 542, caught=0)  # a third miss: the check failed
    with pool.connection() as c:
        assert practice.trust_of(c, _id(pool, "dora"), CH)["trust"] == "practice"
        (cid,) = [r["id"] for r in c.execute(
            "SELECT c.id FROM claim c JOIN contributor k ON k.id = c.contributor "
            "WHERE k.uid = 'dora' AND c.page = 541 AND c.state = 'done'")]
    choose(client, "dora", TON)
    for r in (_save(client, "dora", cid, ch(541, 1)), _report(client, "dora", cid, ch(541, 2))):
        assert r.status_code == 403 and "practice pages come first" in r.json()["detail"], r.text
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM submission s JOIN claim k ON k.id = "
                         "s.claim WHERE k.book = %s", (CH,)).fetchone()["n"] == 1 + 2 + 1
        assert c.execute("SELECT count(*) AS n FROM report").fetchone()["n"] == 0


def test_a_claim_on_a_book_im_trained_on_works_from_one_i_practise(client, pool, books) -> None:
    """Dora, trained on the Տօնացոյց only, has chosen the Ճաշոց, where she practises: her
    Տօնացոյց page saves, finishes, takes an edit once done and a report, by the
    Տօնացոյց's trust."""
    _outside(pool, region(520, 2))
    choose(client, "dora", CH)
    cid, lines = _claim(client, pool, "dora", 520, TON)
    assert region(520, 2) not in lines
    for reg in lines:
        r = _save(client, "dora", cid, reg)
        assert r.status_code == 200, r.text
    assert r.json()["claim_state"] == "done"
    assert _save(client, "dora", cid, lines[0]).status_code == 200  # an edit of the done page
    r = _report(client, "dora", cid, region(520, 2))
    assert r.status_code == 200, r.text


def test_a_pick_item_and_a_check_are_gated_by_their_books(client, pool, books) -> None:
    """Bob, trusted and trained on the Տօնացոյց only, takes a check (a known-answer item)
    and then an item of it, choosing the Ճաշոց, where he practises, before he answers
    each: both are answered, by the Տօնացոյց's trust, and refused while he is paused
    there. The next item, of his chosen book, is refused."""
    bob = _id(pool, "bob")
    with pool.connection() as c:
        practice.set_trust(c, bob, "practice", "cli", book=CH)
    _audit_change(client, pool)
    _sql(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    _gold(pool, G1)
    _rate(pool, 1)
    check = _next(client)
    assert check["line_id"] == "p522.001"
    choose(client, "bob", CH)
    assert client.get("/api/pick/next", headers=as_("bob")).status_code == 403
    r = _decide(client, check, key=check["options"][0]["key"])
    assert r.status_code == 200, r.text
    choose(client, "bob", TON)
    _rate(pool, 0)
    item = _next(client)
    assert item["line_id"] == "p520.001"
    choose(client, "bob", CH)
    # paused on the Տօնացոյց with the item held (in SQL, so it isn't let go): refused
    _sql(pool, "UPDATE contributor SET trust = 'paused' WHERE id = %s", bob)
    r = _decide(client, item, key=item["options"][0]["key"])
    assert r.status_code == 403 and "paused" in r.json()["detail"], r.text
    _sql(pool, "UPDATE contributor SET trust = 'trained' WHERE id = %s", bob)
    r = _decide(client, item, key=item["options"][0]["key"])
    assert r.status_code == 200, r.text
    assert _sql(pool, "SELECT count(*) AS n FROM decision")[0]["n"] == 1
    assert _sql(pool, "SELECT count(*) AS n FROM known_item WHERE answered_at IS NOT NULL"
                )[0]["n"] == 1


# ------------------------------------------------------------------ practice served by book


def test_practice_pages_of_two_books_are_each_their_books(
    client, pool, books, tmp_path: Path
) -> None:
    """The Տօնացոյց has its own practice page (p.522 here) beside the Ճաշոց's: a new
    contributor is served the chosen book's, each book's set counted on its own."""
    with pool.connection() as c:
        folder = tmp_path / "priv" / "transcriptions" / "practice"
        folder.mkdir(parents=True)
        recs = {region(522, 1): {"text": "Գ", "status": "done", "prefill": None,
                                 "typed_as": "p522.001"}}
        (folder / "page_522.json").write_text(json.dumps(recs, ensure_ascii=False))
        from test_labeler_practice import write_verify

        write_verify(folder, 522, recs)
        assert cli.load_practice(c, folder.parent, [522])["pages"] == 1
        assert practice.pages(c, TON) == [522] and practice.pages(c, CH) == list(PRACTICE)
    st = me(client, "erin")["practice"]
    assert (st["book"], [p["page"] for p in st["pages"]]) == (TON, [522])
    choose(client, "erin", CH)
    pkg = start(client, "erin")
    assert (pkg["attempt"]["page"], pkg["set"]["pages"]) == (530, [530, 531])
    with_new_error(client, pool, pkg, "erin")  # fails her Ճաշոց set 1 at its first page
    st = me(client, "erin")["practice"]
    assert (st["failed_sets"], [p["page"] for p in st["pages"]]) == (1, [531, 532])
    choose(client, "erin", TON)
    st = me(client, "erin")["practice"]
    assert (st["book"], st["failed_sets"], st["set"]) == (TON, 0, None)
    with pool.connection() as c:
        assert practice.practised(c, _id(pool, "erin"), CH) == {530}
        assert practice.practised(c, _id(pool, "erin"), TON) == set()


def test_an_open_set_on_each_book(client, pool, books, tmp_path: Path) -> None:
    """A set waiting for its second page on the Ճաշոց doesn't stop one on the Տօնացոյց."""
    with pool.connection() as c:
        folder = tmp_path / "priv" / "transcriptions" / "practice"
        folder.mkdir(parents=True)
        recs = {region(522, 1): {"text": "Գ", "status": "done", "prefill": None,
                                 "typed_as": "p522.001"}}
        (folder / "page_522.json").write_text(json.dumps(recs, ensure_ascii=False))
        from test_labeler_practice import write_verify

        write_verify(folder, 522, recs)
        cli.load_practice(c, folder.parent, [522])
    choose(client, "erin", CH)
    all_right(client, start(client, "erin"), "erin")  # page 1 of 2: the set stays open
    choose(client, "erin", TON)
    pkg = start(client, "erin")
    assert pkg["attempt"]["page"] == 522
    with pool.connection() as c:
        sets = c.execute("SELECT book, state FROM practice_set ORDER BY id").fetchall()
    assert [tuple(s.values()) for s in sets] == [(CH, "active"), (TON, "active")]


# ------------------------------------------------------------------ the command line


def test_remove_practice_and_practice_dispute_take_the_book(
    client, pool, books, pg_url: str, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    with pytest.raises(Exception, match="533 is not a practice page"):
        cli.main(["remove-practice", "533"])  # the Տօնացոյց has none
    cli.main(["remove-practice", "533", "--book", CH])
    assert json.loads(capsys.readouterr().out) == {"page": 533, "keys": len(LINES)}
    with pool.connection() as c:
        assert practice.pages(c, CH) == list(PRACTICE[:3])
    choose(client, "erin", CH)
    pkg = start(client, "erin")
    aid = pkg["attempt"]["id"]
    reg = pkg["lines"][0]["region"]
    put(client, aid, reg, "erin", text=KEYS[reg][:-1])
    r = client.post(f"/api/practice/{aid}/lines/{reg}/dispute", headers=as_("erin"))
    assert r.status_code == 200, r.text
    cli.main(["practice-dispute", "list"])
    assert capsys.readouterr().out == ""  # none on the Տօնացոյց
    cli.main(["practice-dispute", "list", "--book", CH])
    (d,) = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert (d["book"], d["page"]) == (CH, 530)
    with pytest.raises(Conflict, match="on a chashots practice page, not tonatsoyts"):
        cli.main(["practice-dispute", "rule", str(d["id"]), "key-right"])
    cli.main(["practice-dispute", "rule", str(d["id"]), "key-right", "--book", CH])
    assert json.loads(capsys.readouterr().out)["ruling"] == "key-right"


# ------------------------------------------------------------------ the schema


def test_the_running_revisions_trust_writes_still_work(pool, seeded) -> None:
    """ae56e9d's writes (labeler-00040-fmm, live) to the tables these changes touch,
    verbatim (practice.py:224, :233, :240, :247, :252, :257, :263, :268, :273, :573 and
    :589, cli.py:1119), on this schema: every trust change names its book, on the
    Տօնացոյց and on another book."""
    with pool.connection() as c:
        c.execute("INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 521, 0)")
        row = c.execute(
            "INSERT INTO contributor (uid, first_name, last_name, role, credit) "
            "VALUES (%s, %s, %s, coalesce(%s, 'contributor'), coalesce(%s, false)) "
            "ON CONFLICT (uid) DO UPDATE SET first_name = EXCLUDED.first_name, "
            "last_name = EXCLUDED.last_name, role = coalesce(%s, contributor.role), "
            "credit = coalesce(%s, contributor.credit) RETURNING *",
            ("dora", "Dora", None, None, None, None, None),
        ).fetchone()
        assert row["trust"] == "practice"
        contributor, admin_, note = row["id"], None, None
        for book, trust, source in (
            (TON, "trained", "cli"), (CH, "paused", "admin"), (CH, "provisional", "practice"),
            (CH, "practice", "verification"), (TON, "paused", "admin"),
        ):
            if book == TON:
                row = c.execute(
                    "UPDATE contributor SET trust = %s, trust_at = now() WHERE id = %s "
                    "RETURNING *",
                    (trust, contributor),
                ).fetchone()
            else:
                row = c.execute(
                    "SELECT * FROM contributor WHERE id = %s FOR NO KEY UPDATE", (contributor,)
                ).fetchone()
                row = {
                    **row,
                    **c.execute(
                        "INSERT INTO book_trust (contributor, book, trust) VALUES (%s, %s, %s) "
                        "ON CONFLICT (contributor, book) DO UPDATE SET trust = EXCLUDED.trust, "
                        "trust_at = now() RETURNING trust, trust_at",
                        (contributor, book, trust),
                    ).fetchone(),
                }
            c.execute(
                "INSERT INTO trust_change (contributor, book, trust, source, admin, note) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (contributor, book, trust, source, admin_, note),
            )
            c.execute(
                "UPDATE practice_attempt SET state = 'stopped', ended_at = now() "
                "WHERE contributor = %s AND book = %s AND state = 'active'",
                (contributor, book),
            )
            c.execute(
                "UPDATE practice_set SET state = 'stopped', ended_at = now() "
                "WHERE contributor = %s AND book = %s AND state IN ('active', 'pending')",
                (contributor, book),
            )
            if trust not in ("trained", "provisional"):
                for r in c.execute(
                    "UPDATE claim SET state = 'released', ended_at = now() "
                    "WHERE contributor = %s AND book = %s AND state = 'active' "
                    "RETURNING book, page",
                    (contributor, book),
                ).fetchall():
                    c.execute(
                        "UPDATE page SET requeued_at = now() WHERE book = %s AND page = %s",
                        (r["book"], r["page"]),
                    )
                c.execute(
                    "UPDATE pick_lease l SET until = NULL FROM region r WHERE "
                    "r.region = l.region AND r.book = %s AND l.contributor = %s "
                    "AND l.until IS NOT NULL",
                    (book, contributor),
                )
        set_id = c.execute(
            "INSERT INTO practice_set (contributor, n, book, pages, short) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (contributor, 1, TON, [521], False),
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO practice_attempt (contributor, book, page, n, set_id) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING *",
            (contributor, TON, 521, 1, set_id),
        ).fetchone()
        got = [(r["book"], r["trust"]) for r in c.execute(
            "SELECT book, trust FROM trust_change WHERE contributor = %s ORDER BY id",
            (contributor,))]
        assert got == [(TON, "trained"), (CH, "paused"), (CH, "provisional"),
                       (CH, "practice"), (TON, "paused")]
        assert practice.trust_of(c, contributor, CH)["trust"] == "practice"


def test_the_revision_before_trust_per_book_can_no_longer_change_trust(pool, seeded) -> None:
    """3ae3dc3's trust change, verbatim (practice.py:156), named no book: refused now that
    the default is gone, as this schema is applied only once no such revision runs (the
    book key's defaults went the same way: test_labeler_book_key)."""
    with pool.connection() as c, pytest.raises(psycopg.errors.NotNullViolation):
        uid = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        c.execute(
            "INSERT INTO trust_change (contributor, trust, source, admin, note) "
            "VALUES (%s, %s, %s, %s, %s)",
            (uid, "trained", "cli", None, None),
        )


def _catalog(c: psycopg.Connection) -> tuple[list, list, list]:
    cons = c.execute(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2"
    ).fetchall()
    idx = c.execute(
        "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
        "ORDER BY 1, 2"
    ).fetchall()
    defaults = c.execute(
        "SELECT table_name, column_name, column_default, is_nullable FROM "
        "information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2"
    ).fetchall()
    return cons, idx, defaults


def test_every_tonatsoyts_contributors_trust_and_practice_come_through(pg_url: str) -> None:
    """Main's schema before the book key (8efeac8) holding contributors in each trust,
    their changes and a practice set each; then today's, twice: every contributor's trust
    and ``trust_at`` are as they were and are their Տօնացոյց trust, their changes the
    Տօնացոյց's, their sets full, and where each stands in practice as before. The second
    application changes no row or catalog entry, and drops and makes again no check."""
    at = {"trained": "2026-12-01", "paused": "2026-12-02", "practice": "2026-12-03"}
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.execute(OLD.read_text(encoding="utf-8"))
        for i, (trust, when) in enumerate(at.items(), 1):
            c.execute(
                "INSERT INTO contributor (uid, first_name, trust, trust_at) "
                "VALUES (%s, %s, %s, %s)",
                (trust, trust.title(), trust, when),
            )
            c.execute("INSERT INTO trust_change (contributor, trust, source, at) "
                      "VALUES (%s, %s, 'cli', %s)", (i, trust, when))
        c.execute("INSERT INTO page (page, layout, width, height, image) "
                  "VALUES (497, 'review-2026', 1, 1, 'p.png'), (498, 'review-2026', 1, 1, 'q.png')")
        c.execute("INSERT INTO practice_page (page, ord) VALUES (497, 0), (498, 1)")
        # the one in practice: a set failed since their trust was set, and one before it
        c.execute("INSERT INTO practice_set (contributor, n, pages, state, started_at) VALUES "
                  "(3, 1, '{497}', 'failed', '2026-12-02'), (3, 1, '{497}', 'failed', "
                  "'2026-12-04')")
        people = "SELECT id, uid, trust, trust_at FROM contributor ORDER BY id"
        before = c.execute(people).fetchall()
        history = c.execute("SELECT * FROM trust_change ORDER BY id").fetchall()
        db.apply_schema(c)
        after = c.execute(people).fetchall()
        rows = {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
                for t in ("contributor", "trust_change", "practice_set", "book_trust")}
        catalog = _catalog(c)
        checks = {
            name: oid for name, oid in c.execute(
                "SELECT conname, oid::int FROM pg_constraint WHERE conname IN "
                "('contributor_trust_check', 'trust_change_trust_check', "
                "'trust_change_source_check')"
            )
        }
        db.apply_schema(c)
        assert {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in rows} == rows
        assert _catalog(c) == catalog
        assert dict(c.execute(
            "SELECT conname, oid::int FROM pg_constraint WHERE conname IN "
            "('contributor_trust_check', 'trust_change_trust_check', "
            "'trust_change_source_check')"
        ).fetchall()) == checks and len(checks) == 3
        assert after == before
        assert rows["book_trust"] == []
        cols = [d.name for d in c.execute("SELECT * FROM trust_change LIMIT 0").description]
        assert [r[: len(h)] for r, h in zip(rows["trust_change"], history)] == history
        assert {dict(zip(cols, r))["book"] for r in rows["trust_change"]} == {TON}
        c.row_factory = psycopg.rows.dict_row
        assert {r["short"] for r in c.execute("SELECT short FROM practice_set")} == {False}
        for p in c.execute("SELECT * FROM contributor ORDER BY id").fetchall():
            assert practice.trust_of(c, p["id"], TON) == {
                "trust": p["trust"], "trust_at": p["trust_at"],
            }
            st = practice.status(c, p, TON)
            if p["trust"] != "practice":
                assert st is None
            else:  # the set before trust_at doesn't count; the one since does
                assert (st["state"], st["failed_sets"], st["set_pages"], st["short"]) == (
                    "todo", 1, 2, False,
                )
        defaults = {(t, col): d for t, col, d, _ in catalog[2]}
        assert defaults["trust_change", "book"] is None  # dropped: every change names it
        assert defaults["practice_set", "short"] == "false"
        idx = {name for _, name, _ in catalog[1]}
        assert "practice_set_one_open_per_book" in idx and "practice_set_one_open" not in idx


def test_trust_values_and_sources_are_checked(pool, seeded) -> None:
    with pool.connection() as c:
        uid = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        c.execute("UPDATE contributor SET trust = 'provisional' WHERE id = %s", (uid,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE contributor SET trust = 'boss' WHERE id = %s", (uid,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("INSERT INTO trust_change (contributor, book, trust, source) "
                      "VALUES (%s, 'tonatsoyts', 'trained', 'guess')", (uid,))
        with pytest.raises(Invalid, match="one-page practice set"):
            practice.set_trust(c, uid, "provisional", "cli", book=CH)
        with pytest.raises(Forbidden, match="practice pages come first"):
            practice.gate({"role": "contributor", "trust": "practice"})
        practice.gate({"role": "contributor", "trust": "provisional"})


def test_the_admin_trust_control_names_its_book_and_shows_provisional() -> None:
    """The trust control acts on the book the page shows and says which, naming it in its
    requests (not the admin's chosen book at the click, which another tab may have
    changed); ``provisional`` shows a person's trust as it is, but is no choice (only the
    practice result sets it, and ``set_trust`` refuses it)."""
    web = Path(__file__).resolve().parents[1] / "web"
    html = (web / "admin.html").read_text()
    assert 'Set trust on <span id="trust-book"></span>' in html
    assert '<option value="provisional" disabled>' in html
    js = (web / "admin.js").read_text()
    assert '$("trust-book").textContent = d.book_title;' in js
    assert 'if (to === "provisional")' in js
    assert "/practice?book=${encodeURIComponent(DATA.book)}`" in js
    assert "PERSON_BOOK = d.book;" in js
    assert "/practice?book=${book}`" in js and "/trust?book=${book}`" in js
    assert "contributors/${id}/practice`" not in js and "contributors/${id}/trust`" not in js


def test_home_says_a_check_is_under_way_without_counts() -> None:
    """Home no longer shows "N of 4 so far" (maintainer, 2026-12-23): only that a check is
    under way on the book; a passed one-page set's result says so too, and real pages
    open (not "paused", as it read when ``provisional`` fell through)."""
    js = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text()
    body = js.split("function verifyNote(v) {")[1].split("\n}\n")[0]
    assert "VERIFY_NOTE" in body
    for counts in ("v.checked", "v.of", "v.needed", "so far"):
        assert counts not in body, counts
    assert "A check is under " in js
    assert 'if (d.trust === "trained" || d.trust === "provisional") {' in js
