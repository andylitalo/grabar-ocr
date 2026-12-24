"""A book in the database but not served (docs/backlog/book_catalogue.md, decision 8;
maintainer, 2026-12-24): one the registry doesn't name is served to no one and named on
the admin page; one that drops out of ``live`` hands out no new page or practice set, the
page someone holds stays theirs until its lease runs out, unrenewed, and an open practice
page pauses, its set kept open."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from grabar_shared import catalogue
from labeler_fixtures import as_, registry_with
from test_labeler_trust_per_book import CH, TON, choose, me, start
from test_labeler_trust_per_book import books as books  # noqa: F401  (the fixture)

from labeler import claims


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


def test_an_open_practice_page_pauses_and_goes_on_when_the_book_is_live_again(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    """erin, in practice on the Ճաշոց, has a practice page open when it drops to
    ``loaded``: the page pauses (its attempt stopped, as no try), so she may choose the
    Տօնացոյց; her set stays open, never failed, and goes on from that page once the
    Ճաշոց is live again."""
    choose(client, "erin", CH)
    first = start(client, "erin")
    aid, set_id = first["attempt"]["id"], first["set"]["id"]
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    assert me(client, "erin")["book"] == TON
    choose(client, "erin", TON)  # no longer held up by the practice page
    with pool.connection() as c:
        assert c.execute("SELECT state FROM practice_attempt WHERE id = %s", (aid,)).fetchone()[
            "state"
        ] == "stopped"
        assert c.execute("SELECT state FROM practice_set WHERE id = %s", (set_id,)).fetchone()[
            "state"
        ] == "active"
    monkeypatch.delenv(catalogue.ENV)
    choose(client, "erin", CH)
    again = start(client, "erin")
    assert again["set"]["id"] == set_id and again["attempt"]["id"] != aid
    assert again["page"] == first["page"]  # the paused page, from the start
