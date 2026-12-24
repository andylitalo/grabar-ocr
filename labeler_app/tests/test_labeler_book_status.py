"""A book in the database but not served (docs/backlog/book_catalogue.md, BA-11;
maintainer, 2026-12-24): one the registry doesn't name is served to no one and named on
the admin page; one that drops out of ``live`` hands out no new page or practice set, the
page someone holds stays theirs until its lease runs out, unrenewed, and an open practice
page pauses, kept as it was, its set open, to be picked up once the book is live again."""

from __future__ import annotations

import json
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from grabar_shared import catalogue
from labeler_fixtures import as_, region, registry_with
from test_labeler_practice import write_verify
from test_labeler_trust_per_book import CH, KEYS, TON, _id, choose, me, put, start
from test_labeler_trust_per_book import books as books  # noqa: F401  (the fixture)

from labeler import claims, cli, practice


def _claim(client: TestClient, who: str, **body):
    return client.post("/api/claims", json=body, headers=as_(who))


def _lease(pool, claim_id: int):
    with pool.connection() as c:
        return c.execute("SELECT lease_until FROM claim WHERE id = %s", (claim_id,)).fetchone()[
            "lease_until"
        ]


def _save(client: TestClient, who: str, claim_id: int, region: str):
    page_key, geom = region.split("/")
    return client.put(
        f"/api/claims/{claim_id}/lines/{page_key}/{geom}",
        json={"client_id": str(uuid.uuid4()), "text": "Չորս տէր։", "status": "done"},
        headers=as_(who),
    )


def test_an_unregistered_book_is_served_to_no_one(pool, seeded, client: TestClient) -> None:
    """Pages of a book the registry doesn't name: never offered, to admins either, never
    chosen (a contributor who had it falls back), and named on the admin page."""
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
        # its row stays in the book table (rows are never deleted) after its entry is gone
        c.execute("INSERT INTO book (id, prefix) VALUES ('gone', 'gn')")
        c.execute(
            "INSERT INTO page (book, page, layout, width, height, image) "
            "VALUES ('gone', 1, 'gone-2026', 1, 1, 'gone/page_1/render.png')"
        )
        c.execute("UPDATE contributor SET book = 'gone' WHERE uid = 'alice'")
        assert claims.served_books(c, admin=True) == [TON]
        assert claims.unregistered_books(c) == ["gone"]
    for who in ("alice", "carol"):
        got = me(client, who)
        assert got["book"] == TON and [b["id"] for b in got["books"]] == [TON], who
        r = client.post("/api/me/book", json={"book": "gone"}, headers=as_(who))
        assert r.status_code == 404 and "served to you" in r.json()["detail"]
    stats = client.get("/api/admin/stats?alpha=0.01", headers=as_("carol")).json()
    assert stats["unregistered"] == ["gone"] and stats["books"] == [TON]


def test_a_held_page_of_a_book_out_of_live_stays_mine_until_its_lease_runs_out(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    """The Ճաշոց drops to ``loaded``: alice's page of it is still hers, by no page or by
    its own, and she saves and finishes it, but its lease isn't renewed; no new page of it
    is handed out, and once her lease has run out it is gone."""
    choose(client, "alice", CH)
    pkg = _claim(client, "alice").json()
    cid, page = pkg["claim"]["id"], pkg["page"]["page"]
    assert pkg["page"]["book"] == CH
    regions = [ln["region"] for ln in pkg["lines"]]
    assert _save(client, "alice", cid, regions[0]).status_code == 200
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    lease = _lease(pool, cid)
    got = me(client, "alice")
    assert got["book"] == TON and got["claim"]["id"] == cid
    for body in ({}, {"page": page, "book": CH}):
        r = _claim(client, "alice", **body)
        assert r.status_code == 200 and r.json()["claim"]["id"] == cid, body
    assert client.get(f"/api/claims/{cid}", headers=as_("alice")).status_code == 200
    for reg in regions[1:]:
        assert _save(client, "alice", cid, reg).status_code == 200
    with pool.connection() as c:
        row = c.execute("SELECT state, lease_until FROM claim WHERE id = %s", (cid,)).fetchone()
    assert row["state"] == "done" and row["lease_until"] == lease  # never renewed
    assert _claim(client, "alice", book=CH).status_code == 404  # no new page of it
    assert _claim(client, "bob", book=CH).status_code == 404
    nxt = _claim(client, "alice").json()
    assert nxt["page"]["book"] == TON  # her chosen book is the Տօնացոյց again


def test_a_held_page_lapses_as_its_lease_runs_out(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    choose(client, "alice", CH)
    pkg = _claim(client, "alice").json()
    cid, page = pkg["claim"]["id"], pkg["page"]["page"]
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    with pool.connection() as c:
        c.execute("UPDATE claim SET lease_until = now() - interval '1 second' WHERE id = %s",
                  (cid,))
    assert _claim(client, "alice", page=page, book=CH).status_code == 404
    assert me(client, "alice")["claim"] is None  # lapsed as /api/me reads it
    with pool.connection() as c:
        assert c.execute("SELECT state FROM claim WHERE id = %s", (cid,)).fetchone()[
            "state"
        ] == "lapsed"


def _attempt(pool, aid: int) -> dict:
    with pool.connection() as c:
        return c.execute("SELECT * FROM practice_attempt WHERE id = %s", (aid,)).fetchone()


def test_an_open_practice_page_pauses_kept_as_it_was_and_is_picked_up_again(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    """dora (trained on the Տօնացոյց, in practice on the Ճաշոց) has its one-page set's page
    open, one line saved, when the Ճաշոց drops to ``loaded``. Home names the page kept;
    choosing the Տօնացոյց pauses it, kept as it was (no end, the same try), its set open,
    and it takes no save. Once the Ճաշոց is live again, home says so; choosing it, the
    practice card offers to pick the page up, and a start does: the same attempt, its save
    kept. Finished, its set is judged as any (passed: provisional)."""
    choose(client, "dora", CH)
    first = start(client, "dora")
    aid, set_id = first["attempt"]["id"], first["set"]["id"]
    lines = [x["region"] for x in first["lines"] if x["in_package"]]
    assert put(client, aid, lines[0], "dora", text=KEYS[lines[0]]).status_code == 200
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    kept = {"book": CH, "title": catalogue.book(CH).title, "page": first["page"]["page"],
            "page_number": first["page"]["page_number"],
            "parts": [list(x) for x in catalogue.book(CH).parts]}  # its printed number's part
    got = me(client, "dora")
    assert got["book"] == TON and got["paused_practice"] == [{**kept, "served": False}]
    choose(client, "dora", TON)  # no longer held up by the practice page
    a = _attempt(pool, aid)
    assert (a["state"], a["ended_at"], a["n"]) == ("paused", None, 1)
    with pool.connection() as c:
        assert c.execute("SELECT state FROM practice_set WHERE id = %s", (set_id,)).fetchone()[
            "state"
        ] == "active"
    r = put(client, aid, lines[1], "dora", text=KEYS[lines[1]])
    assert r.status_code == 409 and "paused" in r.json()["detail"]
    assert me(client, "dora")["paused_practice"] == [{**kept, "served": False}]
    monkeypatch.delenv(catalogue.ENV)
    assert me(client, "dora")["paused_practice"] == [{**kept, "served": True}]
    choose(client, "dora", CH)
    got = me(client, "dora")
    st = got["practice"]
    assert (st["state"], st["paused"], st["attempt"], st["next"]) == (
        "active", True, aid, first["page"]["page"]
    )
    assert got["paused_practice"] == []  # the practice card says it
    again = start(client, "dora")
    assert (again["attempt"]["id"], again["attempt"]["try"], again["set"]["id"]) == (
        aid, 1, set_id
    )
    assert again["attempt"]["state"] == "active" and _attempt(pool, aid)["state"] == "active"
    saved = {x["region"]: x.get("saved") for x in again["lines"]}
    assert saved[lines[0]] is not None and saved[lines[1]] is None
    assert me(client, "dora")["practice"]["paused"] is False
    for reg in lines[1:]:
        assert put(client, aid, reg, "dora", text=KEYS[reg]).status_code == 200
    assert _attempt(pool, aid)["state"] == "ended"
    assert me(client, "dora")["trust"] == "provisional"


def _ton_practice_page(pool, tmp_path) -> None:
    """A Տօնացոյց practice page, 522, with one keyed line (``Գ``)."""
    with pool.connection() as c:
        folder = tmp_path / "priv" / "transcriptions" / "practice"
        folder.mkdir(parents=True)
        recs = {region(522, 1): {"text": "Գ", "status": "done", "prefill": None,
                                 "typed_as": "p522.001"}}
        (folder / "page_522.json").write_text(json.dumps(recs, ensure_ascii=False))
        write_verify(folder, 522, recs)
        cli.load_practice(c, folder.parent, [522])


def test_a_paused_practice_page_holds_up_no_practice_on_another_book(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    """erin pauses her Ճաշոց page by choosing the Տօնացոյց while the Ճաշոց is
    ``loaded``, and practises there; one paused page per person and book. Back on the
    Ճաշոց once it is live and her Տօնացոյց page is done, she picks hers up."""
    _ton_practice_page(pool, tmp_path)
    choose(client, "erin", CH)
    ch_page = start(client, "erin")
    aid = ch_page["attempt"]["id"]
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    choose(client, "erin", TON)
    ton = start(client, "erin")
    assert ton["attempt"]["page"] == 522 and _attempt(pool, aid)["state"] == "paused"
    with pool.connection() as c, pytest.raises(psycopg.errors.UniqueViolation):
        c.execute(  # a second paused page of the Ճաշոց
            "INSERT INTO practice_attempt (contributor, book, page, n, set_id, state) "
            "SELECT contributor, book, 531, 1, set_id, 'paused' FROM practice_attempt "
            "WHERE id = %s",
            (aid,),
        )
    monkeypatch.delenv(catalogue.ENV)
    r = client.post("/api/me/book", json={"book": CH}, headers=as_("erin"))
    assert r.status_code == 409  # her Տօնացոյց practice page is open
    assert put(client, ton["attempt"]["id"], region(522, 1), "erin", text="Գ").status_code == 200
    choose(client, "erin", CH)
    assert start(client, "erin")["attempt"]["id"] == aid


def test_a_trust_change_stops_a_paused_practice_page(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    choose(client, "erin", CH)
    aid = start(client, "erin")["attempt"]["id"]
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    choose(client, "erin", TON)
    assert _attempt(pool, aid)["state"] == "paused"
    with pool.connection() as c:
        practice.set_trust(c, _id(pool, "erin"), "trained", "cli", book=CH)
    a = _attempt(pool, aid)
    assert a["state"] == "stopped" and a["ended_at"] is not None


def test_a_start_on_the_book_served_in_place_of_mine_makes_it_my_book(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    """#206 review: erin's chosen Ճաշոց drops to ``loaded``, so she is served the
    Տօնացոյց in its place and starts practice there without choosing it. The start counts
    as choosing it: once the Ճաշոց is live again her book stays the Տօնացոյց, with her
    page open there, and home names the Ճաշոց page kept, rather than the Ճաշոց coming back
    as her book with a pick-up that can't open. Were it her book again (the resume's other
    path), the pick-up is a 409 while the Տօնացոյց page is open."""
    _ton_practice_page(pool, tmp_path)
    choose(client, "erin", CH)
    aid = start(client, "erin")["attempt"]["id"]
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    ton = start(client, "erin")  # no choice made: the book served in place of hers
    assert ton["page"]["book"] == TON and _attempt(pool, aid)["state"] == "paused"
    monkeypatch.delenv(catalogue.ENV)
    got = me(client, "erin")
    assert got["book"] == TON and got["practice"]["attempt"] == ton["attempt"]["id"]
    assert [(p["book"], p["served"]) for p in got["paused_practice"]] == [(CH, True)]
    assert start(client, "erin")["attempt"]["id"] == ton["attempt"]["id"]
    with pool.connection() as c:
        c.execute("UPDATE contributor SET book = %s WHERE uid = 'erin'", (CH,))
    st = me(client, "erin")["practice"]
    assert (st["book"], st["attempt"], st["paused"]) == (CH, aid, True)
    r = client.post("/api/practice", headers=as_("erin"))
    assert r.status_code == 409 and "already have a practice page open" in r.json()["detail"]
    assert _attempt(pool, aid)["state"] == "paused"


def test_a_paused_practice_page_takes_no_flag(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    """A line saved unlike its key on a page that then pauses can't be flagged until the
    page is picked up: its feedback says so (``can_dispute``), and a flag is a 409 that
    writes nothing."""
    choose(client, "erin", CH)
    pkg = start(client, "erin")
    aid = pkg["attempt"]["id"]
    reg = next(x["region"] for x in pkg["lines"] if x["in_package"])
    assert put(client, aid, reg, "erin", text=KEYS[reg][:-1]).json()["feedback"]["can_dispute"]
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    choose(client, "erin", TON)
    assert _attempt(pool, aid)["state"] == "paused"
    got = client.get(f"/api/practice/{aid}", headers=as_("erin")).json()
    line = next(x for x in got["lines"] if x["region"] == reg)
    assert line["saved"]["feedback"]["can_dispute"] is False
    r = client.post(f"/api/practice/{aid}/lines/{reg}/dispute", headers=as_("erin"))
    assert r.status_code == 409 and "paused" in r.json()["detail"]
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM practice_dispute").fetchone()["n"] == 0
        assert c.execute(
            "SELECT count(*) AS n FROM alert WHERE kind = 'practice key disputed'"
        ).fetchone()["n"] == 0


def test_a_kept_page_of_a_book_the_registry_no_longer_names_is_named_by_its_id(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    choose(client, "erin", CH)
    aid = start(client, "erin")["attempt"]["id"]
    text = catalogue.CHECKOUT_REGISTRY.read_text(encoding="utf-8")
    path = tmp_path / "books.toml"
    path.write_text(text.split("[chashots]\n")[0], encoding="utf-8")  # its entries gone
    monkeypatch.setenv(catalogue.ENV, str(path))
    choose(client, "erin", TON)
    assert _attempt(pool, aid)["state"] == "paused"
    (kept,) = me(client, "erin")["paused_practice"]
    assert (kept["book"], kept["title"], kept["served"], "parts" in kept) == (
        CH, CH, False, False
    )
