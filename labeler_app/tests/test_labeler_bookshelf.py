"""The book catalogue (``GET /api/books``, ``labeler.bookshelf``; the ``#books`` view of the
labeling screen; docs/backlog/book_catalogue.md, BA-6 and BA-11): who sees which books,
with the registry's fields and their numbers; search and paging on the client."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient
from grabar_shared import catalogue
from labeler_fixtures import as_, registry_with
from test_labeler_trust_per_book import CH, TON, choose
from test_labeler_trust_per_book import books as books  # noqa: F401  (the fixture)

from labeler import claims

WEB = Path(__file__).resolve().parents[1] / "web"
FIELDS = {"id", "title", "title_en", "description", "edition", "language", "script", "pages",
          "parts", "keywords", "loaded", "progress", "trust", "served"}
THIRD = """
[third]
title = "Ժամագիրք"
title_en = "Book of Hours (Zhamagirk)"
description = "A third book, for the tests: researched, with no page loaded."
prefix = "zz"
root = "../grabar-third"
layout = "third-2026"
status = "research"
language = "Classical Armenian (Grabar)"
script = "Bolorgir"
pages = [179, 452]
keywords = ["horologion"]

[third.edition]
place = "Jerusalem"
year = 1915

[third.scan]
pdf = "third.pdf"

[third.licence]
state = "pending"
terms = "CC BY-NC 4.0"
basis = "the tests"
"""


def _shelf(client: TestClient, who: str) -> dict:
    r = client.get("/api/books", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def test_a_contributor_sees_the_books_served_to_them(client: TestClient, pool, books) -> None:
    """Both live books, the Տօնացոյց first, each with the registry's fields, how far its
    pass A has gone (home's tile's numbers) and my trust on it; no status, and no
    unregistered list."""
    got = _shelf(client, "dora")
    assert got["book"] == TON and [b["id"] for b in got["books"]] == [TON, CH]
    for b in got["books"]:
        assert set(b) == FIELDS, b["id"]
        reg = catalogue.book(b["id"])
        assert (b["title"], b["title_en"], b["description"]) == (
            reg.title, reg.title_en, reg.description
        )
        assert b["pages"] == list(reg.pages) and b["parts"] == [list(p) for p in reg.parts]
        assert b["served"] and b["loaded"] > 0
    assert got["unregistered"] == []
    ton, ch = got["books"]
    assert (ton["trust"], ch["trust"]) == ("trained", "practice")  # dora: trained on one
    assert ch["parts"] == [[7, 424, "Part 1"], [427, 824, "Part 2"]]
    with pool.connection() as c:
        me = c.execute("SELECT * FROM contributor WHERE uid = 'dora'").fetchone()
        home = claims.progress(c, dict(me))["book"]
    assert {"id": TON, **ton["progress"]} == home


def test_the_progress_is_the_chosen_books_on_home(client: TestClient, pool, books) -> None:
    choose(client, "alice", CH)
    ch = next(b for b in _shelf(client, "alice")["books"] if b["id"] == CH)
    assert _shelf(client, "alice")["book"] == CH
    with pool.connection() as c:
        me = c.execute("SELECT * FROM contributor WHERE uid = 'alice'").fetchone()
        assert {"id": CH, **ch["progress"]} == claims.progress(c, dict(me))["book"]
    assert ch["progress"]["pages"] == 4  # the fixture's four real pages, every line planted


def test_an_admin_sees_every_registered_book_with_its_status(
    client: TestClient, pool, books, tmp_path, monkeypatch
) -> None:
    """Admins: every book in the registry, a research one with no page among them (not
    served, no progress), each with its status; the books with pages that the registry
    doesn't name are listed apart, served to no one (BA-11)."""
    registry_with(tmp_path, monkeypatch, CH, extra=THIRD)
    with pool.connection() as c:
        # its row stays in the book table (rows are never deleted) after its entry is gone
        c.execute("INSERT INTO book (id, prefix) VALUES ('gone', 'gn')")
        c.execute("INSERT INTO page (book, page, layout, width, height, image) "
                  "VALUES ('gone', 1, 'gone-2026', 1, 1, 'gone/page_1/render.png')")
    got = _shelf(client, "andy")
    # the committed registry's books, the Տօնացոյց first, then the registry's order
    registered = catalogue.load(catalogue.CHECKOUT_REGISTRY)
    ids = sorted(registered, key=lambda b: b != TON)
    assert [b["id"] for b in got["books"]] == [*ids, "third"]
    assert [b["status"] for b in got["books"]] == [
        *(registered[b].status for b in ids), "research"]
    third = got["books"][-1]
    assert (third["served"], third["loaded"], third["progress"]) == (False, 0, None)
    assert third["keywords"] == ["horologion"]
    assert got["unregistered"] == [{"id": "gone", "loaded": 1}]
    dora = _shelf(client, "dora")
    assert [b["id"] for b in dora["books"]] == [TON, CH] and dora["unregistered"] == []
    assert "status" not in dora["books"][0]


def test_a_loaded_book_is_shown_to_admins_only(
    client: TestClient, books, tmp_path, monkeypatch
) -> None:
    registry_with(tmp_path, monkeypatch, CH, catalogue.LOADED)
    assert [b["id"] for b in _shelf(client, "dora")["books"]] == [TON]
    ch = next(b for b in _shelf(client, "andy")["books"] if b["id"] == CH)
    assert ch["status"] == "loaded" and ch["served"]


# ------------------------------------------------------------------ the screen


def _function(js: str, name: str) -> str:
    return js.split(f"function {name}(")[1].split("\nfunction ")[0]


def test_the_catalogue_is_a_view_of_the_labeling_screen() -> None:
    """``#books``: a screen of its own, reached by the top bar's Books link and home's
    "Change book"; its search box, its pager and its cards; Back or Labeling go home."""
    html = (WEB / "index.html").read_text()
    books = html.split('<section id="books"')[1].split("</section>")[0]
    for part in ('id="books-title"', 'id="books-q" type="search"', 'id="books-pager"',
                 'id="book-cards"', 'id="books-unregistered"', 'id="books-msg"'):
        assert part in books, part
    js = (WEB / "app.js").read_text()
    assert '"signin", "agreement", "home", "books", "label", "done"' in _function(js, "show")
    start = _function(js, "start")
    # /#books is read before home() shows home (which clears it), and opened after
    assert 'const wantBooks = location.hash === "#books";' in start
    assert start.index("const wantBooks") < start.index("home(me.data);")
    assert start.index("home(me.data);") < start.index("booksScreen();")
    assert "showSignIn" in start and 'id !== "signin"' in _function(js, "show")
    assert 'window.addEventListener("hashchange"' in js
    assert 'location.hash === "#books"' in _function(js, "show")  # leaving it clears it


def test_the_catalogue_is_searched_and_paged_on_the_client() -> None:
    """A case-folded substring match (Armenian folds too) on the titles, description,
    edition, language, script and keywords, paged with chrome.js's Pager, 12 to a page."""
    js = (WEB / "app.js").read_text()
    assert re.search(r"const BOOKS_SHOWN = 12;", js)
    assert 'normalize("NFKC").toLocaleLowerCase()' in js
    text = _function(js, "bookText")
    for field in ("b.title", "b.title_en", "b.description", "e.place", "e.press", "e.year",
                  "b.language", "b.script", "b.keywords"):
        assert field in text, field
    screen = _function(js, "booksScreen")
    assert 'api("/api/books")' in screen and "new Pager(" in screen
    assert "size: BOOKS_SHOWN" in screen
    assert "bookText(b).includes(q)" in _function(js, "filterShelf")


def test_a_card_offers_the_book_unless_it_is_current_or_not_served() -> None:
    """"Work on this book" (POST /api/me/book, then home), "Current" on mine, and no
    button on a book not served to me (research: greyed out); admins see its status and,
    on the current book, the Admin view."""
    js = (WEB / "app.js").read_text()
    card = _function(js, "bookCard")
    assert '"Current"' in card and '"Work on this book"' in card
    assert card.index("if (now)") < card.index("else if (b.served)")
    assert 'b.status === "research" ? " research" : ""' in card
    assert '"Admin view ›"' in card and "admin && now" in card
    assert 'admin && b.status' in card
    choose = _function(js, "chooseBook")
    assert '"/api/me/book"' in choose and "goHome();" in choose
    # an admin's own trust says nothing: "admin" instead
    assert '`You: ${admin ? "admin" : TRUST_SHOWN[b.trust] || b.trust}`' in card
    # the button's name starts with its words (label in name)
    assert 'go.setAttribute("aria-label", `Work on this book: ${b.title}`);' in card
    css = (WEB / "app.css").read_text()
    # greyed by its frame, not by opacity, so its text keeps its contrast; and a badge
    assert ".book-card.research { background: transparent; border-style: dashed; }" in css
    assert "opacity" not in css.split(".book-card.research")[1].split("}")[0]
    assert '"not served"' not in card  # the status chip, "research only", says it once
    assert ".chip.status-loaded, .chip.status-research { border-color: currentColor;" in css


def test_leaving_the_catalogue_clears_its_hash() -> None:
    """Any screen but the catalogue leaves ``#books`` (home by the account menu's
    Agreement and credit, the label screen, …), so the Books link and "Change book" open
    it again: a hashchange needs the hash to change."""
    js = (WEB / "app.js").read_text()
    show = _function(js, "show")
    # (the sign-in keeps it, for start() to open once signed in)
    assert 'if (id !== "books" && id !== "signin" && location.hash === "#books")' in show
    assert 'history.replaceState(null, "", location.pathname + location.search);' in show
    for screen in ("home", "agreementScreen"):
        assert 'show("' in _function(js, screen), screen  # each goes through show()


def test_the_catalogue_opens_at_its_heading_and_announces_what_it_finds() -> None:
    js = (WEB / "app.js").read_text()
    screen = _function(js, "booksScreen")
    assert 'if (location.hash !== "#books") history.replaceState(null, "", "#books");' in screen
    assert "window.scrollTo(0, 0);" in screen
    assert '$("books-title").focus({ preventScroll: true });' in screen
    html = (WEB / "index.html").read_text()
    books = html.split('<section id="books"')[1].split("</section>")[0]
    assert '<p id="books-none" class="books-none" role="status"></p>' in books
    assert '<p id="books-unregistered" class="notice" role="status" hidden></p>' in books
    assert '<p id="books-msg" class="books-error" aria-live="polite"></p>' in books
    css = (WEB / "app.css").read_text()
    assert ".books-error { color: var(--danger-text);" in css
    assert "#books-title { scroll-margin-top: var(--topbar-h); }" in css
    assert 'plural(u.loaded, "page")' in screen


def test_the_admin_pages_top_bar_has_books_too() -> None:
    """The top bar is the same on both pages: the admin page's has Books (to /#books)."""
    admin = (WEB / "admin.html").read_text()
    nav = admin.split('<nav id="nav"')[1].split("</nav>")[0]
    assert '<a href="/#books">Books</a>' in nav
    assert nav.index('href="/"') < nav.index('href="/#books"') < nav.index('id="nav-admin"')
