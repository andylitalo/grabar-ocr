"""Serving by book (docs/backlog/second_book.md, step 3): a contributor works on their
chosen book; the books offered are those with pages loaded; requests naming a page name
its book; the queue, search, home's book tile, the pick screen and the admin panels keep
to one book; and a screen that names no book works as it did."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from labeler_fixtures import as_, region, registry_with
from test_labeler_book_cli import CH, ch_region, load_ch, save_page

from grabar_shared import catalogue

from labeler import claims

WEB = Path(__file__).resolve().parents[1] / "web"


def me(client: TestClient, who: str) -> dict:
    return client.get("/api/me", headers=as_(who)).json()


def choose(client: TestClient, who: str, book: str):
    return client.post("/api/me/book", json={"book": book}, headers=as_(who))


def test_a_book_is_offered_only_once_it_has_pages(pool, seeded, client: TestClient) -> None:
    """With the Տօնացոյց alone, /api/me offers it alone (home shows no picker) and the
    Ճաշոց can't be chosen; once a Ճաշոց page is loaded both are offered, the Տօնացոյց
    first, and it stays the book of whoever hasn't chosen."""
    assert [b["id"] for b in me(client, "alice")["books"]] == ["tonatsoyts"]
    assert choose(client, "alice", CH).status_code == 404
    with pool.connection() as c:
        load_ch(c, 101)
    got = me(client, "alice")
    assert got["book"] == "tonatsoyts" and [b["id"] for b in got["books"]] == ["tonatsoyts", CH]
    assert choose(client, "alice", CH).json()["book"] == CH
    assert me(client, "alice")["book"] == CH and me(client, "bob")["book"] == "tonatsoyts"


def test_a_chosen_book_no_longer_served_falls_back(pool, seeded) -> None:
    with pool.connection() as c:
        load_ch(c, 101)
        alice = c.execute("SELECT * FROM contributor WHERE uid = 'alice'").fetchone()
        claims.choose(c, alice, CH)
        assert claims.chosen_book(c, alice) == CH
        for t in ("region", "page"):
            c.execute(f"DELETE FROM {t} WHERE book = %s", (CH,))
        assert claims.served_books(c) == ["tonatsoyts"]
        assert claims.chosen_book(c, alice) == "tonatsoyts"


def test_home_search_and_the_book_tile_are_the_chosen_books(
    pool, seeded, client: TestClient
) -> None:
    with pool.connection() as c:
        load_ch(c, 520, 2)  # the same PDF page number as a Տօնացոյց page
    tile = client.get("/api/progress", headers=as_("alice")).json()["book"]
    assert tile == {"id": "tonatsoyts", "pages_done": 0, "pages": 3, "total": 3}
    pages = client.get("/api/pages?q=520", headers=as_("alice")).json()
    assert [(p["book"], p["page"]) for p in pages] == [("tonatsoyts", 520)]
    pages = client.get(f"/api/pages?q=520&book={CH}", headers=as_("alice")).json()
    assert [(p["book"], p["page"]) for p in pages] == [(CH, 520)]
    choose(client, "alice", CH)
    tile = client.get("/api/progress", headers=as_("alice")).json()["book"]
    assert tile == {"id": CH, "pages_done": 0, "pages": 1, "total": 1}
    assert [p["book"] for p in client.get("/api/pages", headers=as_("alice")).json()] == [CH]
    save_page(client, "alice", 520, [ch_region(520, n) for n in (1, 2)])
    p = client.get("/api/progress", headers=as_("alice")).json()
    assert p["book"]["pages_done"] == 1
    assert [(f["book"], f["page"]) for f in p["finished"]] == [(CH, 520)]
    assert client.get("/api/progress", headers=as_("bob")).json()["book"]["pages_done"] == 0


def test_my_claim_is_compared_by_book_and_page(pool, seeded, client: TestClient) -> None:
    """Holding the Տօնացոյց p.520, asking for the Ճաշոց p.520 is another page: refused,
    one page at a time; asking for my own gives it back."""
    with pool.connection() as c:
        load_ch(c, 520, 2)
    mine = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    r = client.post("/api/claims", json={"page": 520, "book": CH}, headers=as_("alice"))
    assert r.status_code == 409 and "page 520 first" in r.json()["detail"]
    again = client.post(
        "/api/claims", json={"page": 520, "book": "tonatsoyts"}, headers=as_("alice")
    ).json()
    assert again["claim"]["id"] == mine["claim"]["id"] and again["claim"]["book"] == "tonatsoyts"


def test_the_admin_routes_read_one_book(pool, seeded, client: TestClient) -> None:
    """The admin page's numbers, alerts and plants, its line queue and a page's image are
    the book named, else the admin's chosen one; the books served come with them."""
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
        load_ch(c, 520, 2)
        c.execute(
            "INSERT INTO alert (kind, contributor, book, page) VALUES "
            "('gold disagreement', 1, 'tonatsoyts', 520), ('gold disagreement', 2, %s, 520)",
            (CH,),
        )
    save_page(client, "bob", 520, [ch_region(520, n) for n in (1, 2)])
    get = lambda url: client.get(url, headers=as_("carol")).json()  # noqa: E731
    t = get("/api/admin/stats?alpha=0.05")
    assert (t["book"], t["title"], t["books"]) == ("tonatsoyts", "Տօնացոյց", ["tonatsoyts", CH])
    assert [a["contributor"] for a in t["alerts"]] == [1]
    assert next(p for p in t["contributors"] if p["id"] == 2)["pages_done"] == 0
    ch = get(f"/api/admin/stats?alpha=0.05&book={CH}")
    assert ch["book"] == CH and [a["contributor"] for a in ch["alerts"]] == [2]
    # the Ճաշոց's two paginations, for the part beside a printed number; none for one
    assert "parts" not in t and ch["parts"] == [[7, 424, "Part 1"], [427, 824, "Part 2"]]
    bob = next(p for p in ch["contributors"] if p["id"] == 2)
    assert (bob["pages_done"], bob["lines"]) == (1, 2)
    choose(client, "carol", CH)
    assert get("/api/admin/stats?alpha=0.05")["book"] == CH
    # the page image is the named book's: the test's images dir has the Տօնացոյց's only
    image = "/api/admin/pages/520/image"
    assert client.get(f"{image}?book=tonatsoyts", headers=as_("carol")).status_code == 200
    assert client.get(image, headers=as_("carol")).status_code == 404
    assert client.get("/api/admin/pages/999/image?book=tonatsoyts",
                      headers=as_("carol")).status_code == 404


def test_the_pick_screen_draws_from_the_chosen_book(pool, seeded, client: TestClient) -> None:
    """A decider's open items are the chosen book's (``adjudicate._mine``): a change on a
    Ճաշոց line waits for them only once they choose the Ճաշոց."""
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'carol'")
        load_ch(c, 101, 1)
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0 WHERE book = %s", (CH,))
    cid = client.post(
        "/api/claims", json={"page": 101, "book": CH}, headers=as_("bob")
    ).json()["claim"]["id"]
    r = client.put(
        f"/api/claims/{cid}/lines/{ch_region(101, 1)}",
        json={"client_id": "00000000-0000-4000-8000-000000000001", "text": "Բ", "status": "done"},
        headers=as_("bob"),
    )
    assert r.status_code == 200, r.text
    waiting = lambda: client.get("/api/progress", headers=as_("carol")).json()["decide"]  # noqa: E731
    assert waiting()["count"] == 0
    choose(client, "carol", CH)
    assert waiting()["count"] == 1


def test_home_names_the_book_and_links_the_catalogue_only_for_two_books() -> None:
    """Home's "Working on: ‹title› · Change book ›" and the top bar's Books link show once
    two or more books are served to me (admins: always), so a screen with one book is as
    it was (docs/backlog/book_catalogue.md, BA-6)."""
    js = (WEB / "app.js").read_text()
    working = js[js.index("function workingOn(me)"):js.index("function current(id)")]
    assert "const many = (me.books || []).length > 1;" in working
    assert '$("working-on").hidden = !many;' in working
    assert '$("nav-books").hidden = !admin && !many;' in working
    html = (WEB / "index.html").read_text()
    assert '<p id="working-on" class="working-on" hidden>Working on:' in html
    assert '<a href="#books">Change book' in html
    assert '<a id="nav-books" href="#books" hidden>Books' in html
    assert "book-picker" not in html and "bookPicker" not in js
    assert region(520, 1)  # the fixture's ids are the Տօնացոյց's


def test_the_running_revisions_contributor_writes_still_work(pool, seeded) -> None:
    """``init-db`` runs before the deploy, so the revision before serving by book (3ae3dc3,
    live) runs on this schema for a while: its writes to ``contributor``, verbatim
    (cli.py:1113, admin.py:363, agreement.py:167, practice.py:150 at 3ae3dc3), still
    work, and the new contributor has no chosen book (the Տօնացոյց is served)."""
    with pool.connection() as c:
        dora = c.execute(
            "INSERT INTO contributor (uid, first_name, last_name, role, credit) "
            "VALUES (%s, %s, %s, coalesce(%s, 'contributor'), coalesce(%s, false)) "
            "ON CONFLICT (uid) DO UPDATE SET first_name = EXCLUDED.first_name, "
            "last_name = EXCLUDED.last_name, role = coalesce(%s, contributor.role), "
            "credit = coalesce(%s, contributor.credit) RETURNING *",
            ("dora", "Dora", None, None, None, None, None),
        ).fetchone()
        c.execute("UPDATE contributor SET role = %s WHERE id = %s", ("trusted", dora["id"]))
        c.execute("UPDATE contributor SET credit = %s WHERE id = %s", (True, dora["id"]))
        row = c.execute(
            "UPDATE contributor SET trust = %s, trust_at = now() WHERE id = %s RETURNING *",
            ("trained", dora["id"]),
        ).fetchone()
        assert row["book"] is None and claims.chosen_book(c, row) == "tonatsoyts"


def test_the_parts_shown_are_the_books_paginations() -> None:
    """The registry's parts, what the screen names a printed number's part by, are each
    book's own paginations (books/<id>.py: each part's numbering starts at 1 on its first
    page; for the Ճաշոց, books/chashots.py PARTS: first PDF page, last, PDF − printed)."""
    import books
    from books import chashots

    from labeler import export as ex

    parts = ex.parts_of(CH)["parts"]
    assert parts == [[7, 424, "Part 1"], [427, 824, "Part 2"]]
    assert [p[:2] for p in parts] == [list(p[:2]) for p in chashots.PARTS]
    for book in catalogue.books().values():
        rules = books.rules(books.registry()[book.id])
        for first, last, _ in book.parts:  # numbered from 1 across the part, and not beyond
            assert [rules.printed_page(p) for p in range(first, last + 1)] == [
                str(n) for n in range(1, last - first + 2)
            ], book.id
        inside = {p for first, last, _ in book.parts for p in range(first, last + 1)}
        ends = [(first - 1, last + 1) for first, last, _ in book.parts]
        outside = {p for pair in ends for p in pair}
        for p in sorted(outside - inside):
            assert rules.printed_page(p) is None, (book.id, p)


def test_both_books_served_today_stay_served(pool, seeded, client: TestClient) -> None:
    """The Տօնացոյց and the Ճաշոց, both live on 2026-12-24, are offered to a contributor
    once each has a page: the status gate hides neither."""
    with pool.connection() as c:
        load_ch(c, 101)
        assert claims.served_books(c) == ["tonatsoyts", CH]
    assert [b["id"] for b in me(client, "alice")["books"]] == ["tonatsoyts", CH]


def test_a_loaded_book_is_for_admins_only(
    pool, seeded, client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    """A book whose status is ``loaded`` is served to admins, never to a contributor: it
    isn't offered, can't be chosen, and a contributor who chose it while it was live
    falls back to the Տօնացոյց (docs/backlog/book_catalogue.md, decision 5)."""
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
        load_ch(c, 101)
    assert choose(client, "alice", CH).json()["book"] == CH  # while it is live
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    assert [b["id"] for b in me(client, "alice")["books"]] == ["tonatsoyts"]
    assert me(client, "alice")["book"] == "tonatsoyts"
    assert choose(client, "bob", CH).status_code == 404
    assert [b["id"] for b in me(client, "carol")["books"]] == ["tonatsoyts", CH]
    assert choose(client, "carol", CH).json()["book"] == CH
    with pool.connection() as c:
        assert claims.served_books(c) == ["tonatsoyts"]
        assert claims.served_books(c, admin=True) == ["tonatsoyts", CH]


def test_a_research_book_is_never_served(
    pool, seeded, client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    """A book whose status is ``research`` is offered to no one, admins included."""
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
        load_ch(c, 101)
    registry_with(tmp_path, monkeypatch, CH, catalogue.RESEARCH)
    for who in ("alice", "carol"):
        assert [b["id"] for b in me(client, who)["books"]] == ["tonatsoyts"]
        assert choose(client, who, CH).status_code == 404
    with pool.connection() as c:
        assert claims.served_books(c, admin=True) == ["tonatsoyts"]
