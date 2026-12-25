"""The book key (docs/backlog/second_book.md, step 1): a database holding work under the
schema before it migrates with every row kept and tagged ``tonatsoyts``; two books hold
the same PDF page; a Ճաշոց region carries its prefix."""

from __future__ import annotations

import uuid
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from grabar_shared import catalogue
from labeler_fixtures import as_, region

from labeler import cli, db
from labeler.bundle import SeedError
from labeler.errors import Conflict
from labeler.export import ExportError, TwoBooks, one_book

OLD = Path(__file__).parent / "data" / "schema_8efeac8.sql"  # main before the book key
# every table that names a page, and so gains a book
BOOKED = (
    "page", "region", "claim", "alert", "practice_page", "practice_key", "practice_attempt",
    "release", "practice_set",
)
TABLES = (*BOOKED, "contributor", "submission", "practice_save", "config")
REG = "p497/0123456789abcdef"


def _rows(c: psycopg.Connection) -> dict[str, list[dict]]:
    out = {}
    for t in TABLES:
        cur = c.execute(f"SELECT * FROM {t} ORDER BY 1, 2")
        names = [d.name for d in cur.description]
        out[t] = [dict(zip(names, r)) for r in cur.fetchall()]
    return out


def _catalog(c: psycopg.Connection) -> tuple[list, list, list]:
    """The constraints, indexes and column defaults, by name: what a second application
    of the schema must leave as it is."""
    cons = c.execute(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2"
    ).fetchall()
    return cons, *_indexes_and_defaults(c)


def _book_key_oids(c: psycopg.Connection) -> dict[str, int]:
    """The book key's constraints, by name, with their oids: a constraint dropped and made
    again gets a new one."""
    return {
        name: oid
        for name, oid in c.execute(
            "SELECT conname, oid::int FROM pg_constraint WHERE connamespace = "
            "'public'::regnamespace AND conrelid <> 'book_trust'::regclass "
            "AND (conname LIKE '%%book%%' OR conname = "
            "'region_region_check' OR conname IN ('page_pkey', 'practice_page_pkey'))"
        )
    }


def _indexes_and_defaults(c: psycopg.Connection) -> tuple[list, list]:
    idx = c.execute(
        "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
        "ORDER BY 1, 2"
    ).fetchall()
    defaults = c.execute(
        "SELECT table_name, column_name, column_default, is_nullable FROM "
        "information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2"
    ).fetchall()
    return idx, defaults


def _work(c: psycopg.Connection) -> None:
    """A row in every table that names a page, under the schema before the book key."""
    c.execute("INSERT INTO contributor (uid, first_name, role) VALUES ('andy', 'Andy', 'admin')")
    c.execute("INSERT INTO contributor (uid, first_name) VALUES ('dora', 'Dora')")
    c.execute(
        "INSERT INTO page (page, page_number, layout, width, height, image) "
        "VALUES (497, '493', 'review-2026', 1, 1, 'p.png'), "
        "(498, '494', 'review-2026', 1, 1, 'q.png')"
    )
    c.execute(
        "INSERT INTO region (region, page, line_id, ord, boundary, bbox, prefill) "
        f"VALUES ('{REG}', 497, 'p497.001', 1, '[]', '[]', 'Ա')"
    )
    c.execute(
        "INSERT INTO claim (page, pass, contributor, lease_until) "
        "VALUES (498, 'A', 1, now() + interval '1 day')"
    )
    c.execute(
        "INSERT INTO submission (client_id, claim, region, contributor, pass, text, raw_text, "
        f"status) VALUES (gen_random_uuid(), 1, '{REG}', 1, 'A', 'Ա', 'Ա', 'done')"
    )
    c.execute("INSERT INTO alert (kind, contributor, page) VALUES ('plant misses', 1, 498)")
    c.execute("INSERT INTO alert (kind, contributor) VALUES ('practice set failed', 2)")
    c.execute("INSERT INTO practice_page (page, ord) VALUES (497, 0)")
    c.execute(
        "INSERT INTO practice_key (region, page, answer, raw, source, verified) "
        f"VALUES ('{REG}', 497, 'Ա', 'Ա', 'practice/page_497.json', '{{}}')"
    )
    c.execute("INSERT INTO practice_set (contributor, n, pages) VALUES (2, 1, '{497}')")
    c.execute("INSERT INTO practice_attempt (contributor, page, n, set_id) VALUES (2, 497, 1, 1)")
    c.execute(
        "INSERT INTO practice_save (client_id, attempt, region, contributor, text, raw_text, "
        f"status, judged, correct) VALUES (gen_random_uuid(), 1, '{REG}', 2, 'Ա', 'Ա', 'done', "
        "true, true)"
    )
    c.execute("INSERT INTO release (name, kind, pages) VALUES ('r1', 'release', '{498}')")


def test_the_book_key_migrates_a_database_holding_work(pg_url: str) -> None:
    """Main's schema (8efeac8) holding work in every table that names a page, then
    today's: every row is kept as it was, with ``book`` ``tonatsoyts`` added; applying it
    again changes no row, constraint, index or default, and drops and makes again none of
    the book key's constraints (no table is scanned under its lock); no ``book`` keeps a
    default once the rows are tagged (``test_a_row_must_name_its_book``)."""
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.execute(OLD.read_text(encoding="utf-8"))
        _work(c)
        before = _rows(c)
        db.apply_schema(c)
        after = _rows(c)
        catalog = _catalog(c)
        # the registry's books, each with its prefix (book_catalogue.md, decision 3)
        assert dict(c.execute("SELECT id, prefix FROM book").fetchall()) == {
            b.id: b.prefix for b in catalogue.books().values()
        }
        oids = _book_key_oids(c)
        db.apply_schema(c)  # idempotent
        assert _rows(c) == after
        assert _catalog(c) == catalog
        # 11 of the book key's (its check of a region's book against its prefix gone),
        # grown_answer's (book, page) foreign key (Phase 12, "R1 design", Part 3), made
        # once with its table, and the book table's (book_catalogue.md, decision 3): its 5
        # and the 7 keys to it from the tables outside book_trust
        assert _book_key_oids(c) == oids and len(oids) == 24
    # the one row added: G2's grown_share (Phase 12, "R1 design", Part 3), seeded where
    # it is missing
    assert {"key": "grown_share", "value": 0.5} in after["config"]
    after["config"].remove({"key": "grown_share", "value": 0.5})
    for t in TABLES:
        assert len(after[t]) == len(before[t]) and before[t], t
        for b, a in zip(before[t], after[t]):
            if t in BOOKED:
                assert a.pop("book") == "tonatsoyts", t
            if t == "region":  # computed from its id: the Տօնացոյց's, none
                assert a.pop("prefix") == ""

            if t == "practice_set":  # a full set (trust per book)
                assert a.pop("short") is False
            if t == "contributor":  # no book chosen yet: the Տօնացոյց is served (step 3)
                assert a.pop("book") is None
            assert a == b, t
    cons = {(t, name): d for t, name, d in catalog[0]}
    assert cons["page", "page_pkey"] == "PRIMARY KEY (book, page)"
    assert cons["practice_page", "practice_page_pkey"] == "PRIMARY KEY (book, page)"
    for t, ref in (
        ("region", "page"), ("claim", "page"), ("alert", "page"), ("practice_page", "page"),
        ("practice_key", "practice_page"), ("practice_attempt", "practice_page"),
    ):
        assert cons[t, f"{t}_book_page_fkey"] == (
            f"FOREIGN KEY (book, page) REFERENCES {ref}(book, page)"
        )
        assert (t, f"{t}_page_fkey") not in cons
    assert cons["practice_attempt", "practice_attempt_set_book_fkey"] == (
        "FOREIGN KEY (set_id, book) REFERENCES practice_set(id, book)"
    )
    # a region's book against its prefix: the key to the book table, naming no book
    assert ("region", "region_book_check") not in cons
    assert cons["region", "region_book_prefix_fkey"] == (
        "FOREIGN KEY (book, prefix) REFERENCES book(id, prefix)"
    )
    indexes = {name: d for _, name, d in catalog[1]}
    assert "(book, page, pass)" in indexes["claim_one_per_book_page_pass"]
    assert "(book, page, ord)" in indexes["region_book_page"]
    assert "claim_one_per_page_pass" not in indexes and "region_page" not in indexes
    defaults = {(t, col): (d, nullable) for t, col, d, nullable in catalog[2]}
    for t in BOOKED:
        assert defaults[t, "book"] == (None, "NO"), t
    assert ("alert", "alert_book_check") not in cons  # NOT NULL replaces it


def test_a_fresh_database_gets_the_same_keys(pg_url: str) -> None:
    """The schema applied to an empty database and to main's give the same catalog."""
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        db.apply_schema(c)
        fresh = _catalog(c)
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.execute(OLD.read_text(encoding="utf-8"))
        db.apply_schema(c)
        assert _catalog(c) == fresh


def test_a_row_must_name_its_book(pool) -> None:
    """The defaults are gone (second_book.md, step 1, "The defaults"): with two books
    loaded, a row naming no book would be a guess."""
    with pool.connection() as c, pytest.raises(psycopg.errors.NotNullViolation):
        c.execute(
            "INSERT INTO page (page, layout, width, height, image) "
            "VALUES (1, 'x', 1, 1, 'i.png')"
        )


def test_the_revision_before_the_book_key_can_no_longer_insert(pool, seeded) -> None:
    """The inserts the app made before the book key (8efeac8: claims.claim and alert,
    practice.start, export.release), verbatim, are refused: this schema is applied only
    once no such revision runs (the README's deploy order)."""
    with pool.connection() as c:
        uid = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        c.execute(
            "INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 521, 0)"
        )
        set_id = c.execute(
            "INSERT INTO practice_set (book, contributor, n, pages) "
            "VALUES ('tonatsoyts', %s, 1, '{521}') RETURNING id",
            (uid,),
        ).fetchone()["id"]
        # claims.py:160, claims.py:503, practice.py:429 and :445, export.py:912 at 8efeac8
        for sql, args in (
            (
                "INSERT INTO claim (page, pass, contributor, lease_until) "
                "VALUES (%s, %s, %s, now() + %s) RETURNING *",
                (520, "A", uid, "1 hour"),
            ),
            (
                "INSERT INTO alert (kind, contributor, page, detail) VALUES (%s, %s, %s, %s)",
                ("plant misses", uid, 520, "{}"),
            ),
            (  # the same insert without a page: a failed practice set's (practice.py:933)
                "INSERT INTO alert (kind, contributor, page, detail) VALUES (%s, %s, %s, %s)",
                ("practice set failed", uid, None, "{}"),
            ),
            (
                "INSERT INTO practice_set (contributor, n, pages) VALUES (%s, %s, %s) "
                "RETURNING id",
                (uid, 1, [521]),
            ),
            (
                "INSERT INTO practice_attempt (contributor, page, n, set_id) "
                "VALUES (%s, %s, %s, %s) RETURNING *",
                (uid, 521, 1, set_id),
            ),
            (
                "INSERT INTO release (name, kind, pages) VALUES (%s, %s, %s) RETURNING *",
                ("r1", "release", [520]),
            ),
        ):
            with pytest.raises(psycopg.errors.NotNullViolation), c.transaction():
                c.execute(sql, args)


def test_every_alert_names_its_book(pool, seeded) -> None:
    """With a page or without one (a failed practice set's alert names its set's book)."""
    for page in (520, None):
        with pool.connection() as c, pytest.raises(psycopg.errors.NotNullViolation):
            c.execute("INSERT INTO alert (kind, page, book) VALUES ('x', %s, NULL)", (page,))


# ------------------------------------------------------------------ a second book


def _header(page: int, book: str | None = None) -> dict:
    h = {
        "format": "labeler-seed",
        "version": 3,
        "page": page,
        "page_number": "1",
        "layout": "chashots-2026",
        "render": {"width": 100, "height": 100},
        "section_titles": [],
        "image": f"chashots/page_{page}/render.png",
        "engines": ["gemini"],
        "raw": [],
        "groups": {"from": "dev"},
    }
    if book is not None:  # a book's own bundle is v4 (labeler.bundle)
        h["book"], h["version"] = book, 4
    return h


def _line(reg: str, line_id: str, n: int) -> dict:
    return {
        "region": reg,
        "line_id": line_id,
        "order": n,
        "boundary": [[0, n], [10, n], [10, n + 1], [0, n + 1]],
        "bbox": [0, n, 10, n + 1],
        "prefill_engine": "gemini",
        "prefill": "Ա",
        "readings": {"gemini": "Ա"},
        "group": "flagged",
    }


CH = "ch:p520/00000000000000aa"
CH7 = "ch:p7/00000000000000aa"


def test_two_books_hold_the_same_pdf_page(pool, seeded, client: TestClient) -> None:
    """A Ճաշոց p.520 loads beside the Տօնացոյց's p.520, its region and line ids carrying
    ``ch:``; neither page is changed. A claim by its number alone is my chosen book's (the
    Տօնացոյց's, until I choose); one naming the Ճաշոց gets its own p.520."""
    with pool.connection() as c:
        mine = "SELECT * FROM region WHERE book = 'tonatsoyts' ORDER BY region"
        before = c.execute(mine).fetchall()
        lines = [_line(CH, "ch:p520.001", 1)]
        assert cli.load_page(c, _header(520, "chashots"), lines, cli.Seed.dev())
        assert not cli.load_page(c, _header(520, "chashots"), lines, cli.Seed.dev())  # the same
        pages = c.execute("SELECT book, page FROM page WHERE page = 520 ORDER BY book").fetchall()
        assert [(p["book"], p["page"]) for p in pages] == [("chashots", 520), ("tonatsoyts", 520)]
        r = c.execute("SELECT * FROM region WHERE region = %s", (CH,)).fetchone()
        assert (r["book"], r["page"], r["line_id"]) == ("chashots", 520, "ch:p520.001")
        assert c.execute(mine).fetchall() == before
        with pytest.raises(ExportError, match="2 books"):
            one_book(c)
    r = client.post("/api/claims", json={"page": 520}, headers=as_("alice"))
    assert r.status_code == 200 and r.json()["page"]["book"] == "tonatsoyts"
    r = client.post("/api/claims", json={"page": 520, "book": "chashots"}, headers=as_("bob"))
    assert r.status_code == 200 and [ln["region"] for ln in r.json()["lines"]] == [CH]
    r = client.post("/api/claims", json={"page": 520, "book": "nope"}, headers=as_("carol"))
    assert r.status_code == 404


def test_a_page_loads_only_with_its_books_ids(pool, seeded) -> None:
    """A bundle page's regions and line ids must name its book and page: a Ճաշոց page
    with an unprefixed region, a Տօնացոյց page (a v3 header with no book) with a ``ch:``
    one, an unknown prefix, or another page's id are refused."""
    seed = cli.Seed.dev()
    with pool.connection() as c:
        for header, line in (
            (_header(101, "chashots"), _line("p101/00000000000000aa", "ch:p101.001", 1)),
            (_header(101, "chashots"), _line("ch:p101/00000000000000aa", "p101.001", 1)),
            (_header(101), _line("ch:p101/00000000000000aa", "ch:p101.001", 1)),
            (_header(101, "chashots"), _line("ch:p102/00000000000000aa", "ch:p102.001", 1)),
        ):
            with pytest.raises(SeedError, match="is not a line of"):
                cli.load_page(c, header, [line], seed)
        with pytest.raises(SeedError, match="no book has the id prefix 'zz'"):
            cli.load_page(
                c, _header(101), [_line("zz:p101/00000000000000aa", "zz:p101.001", 1)], seed
            )
        assert c.execute("SELECT count(*) AS n FROM page WHERE page = 101").fetchone()["n"] == 0


def test_the_region_check_takes_a_known_prefix_of_its_book(pool, seeded) -> None:
    """A region's id has a prefix of lowercase letters or none (the check), and its
    prefix is its row's book's (the key to the book table): a malformed id, a ``ch:``
    region of the Տօնացոյց, an unprefixed one of the Ճաշոց, or an unknown prefix is
    refused by the database itself."""
    with pool.connection() as c:
        c.execute(
            "INSERT INTO page (book, page, layout, width, height, image) "
            "VALUES ('chashots', 7, 'chashots-2026', 1, 1, 'i.png')"
        )
        c.execute(
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox) "
            "VALUES ('ch:p7/0123456789abcdef', 'chashots', 7, 'ch:p7.001', 1, '[]', '[]')"
        )
        check, key = psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation
        for book, page, bad, refusal in (
            ("chashots", 7, "CH:p7/0123456789abcdef", check),
            ("chashots", 7, "ch:p7/0123456789ABCDEF", check),
            ("chashots", 7, "ch:7/0123456789abcdef", check),
            ("chashots", 7, "ch:p07/0123456789abcdef", check),
            ("chashots", 7, "zz:p7/0123456789abcdef", key),
            ("chashots", 7, "p7/0123456789abcdef", key),
            ("tonatsoyts", 520, "ch:p520/0123456789abcdef", key),
        ):
            with pytest.raises(refusal), c.transaction():
                c.execute(
                    "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox) "
                    "VALUES (%s, %s, %s, 'x', 2, '[]', '[]')",
                    (bad, book, page),
                )


def test_an_attempt_is_of_its_sets_book(pool, seeded) -> None:
    with pool.connection() as c:
        c.execute(
            "INSERT INTO page (book, page, layout, width, height, image) "
            "VALUES ('chashots', 7, 'chashots-2026', 1, 1, 'i.png')"
        )
        c.execute("INSERT INTO practice_page (book, page, ord) VALUES ('chashots', 7, 0)")
        uid = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        set_id = c.execute(
            "INSERT INTO practice_set (book, contributor, n, pages) "
            "VALUES ('tonatsoyts', %s, 1, '{7}') RETURNING id",
            (uid,),
        ).fetchone()["id"]
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(
                "INSERT INTO practice_attempt (book, contributor, page, n, set_id) "
                "VALUES ('chashots', %s, 7, 1, %s)",
                (uid, set_id),
            )


def test_a_claim_and_its_package_keep_to_their_book(
    pool, seeded, client: TestClient
) -> None:
    """With a Ճաշոց p.520 loaded beside the Տօնացոյց's: the Տօնացոյց p.520's package,
    image and saves are its own. The queue serves my chosen book only: with the
    Տօնացոյց's pages all held there is no free page for me, until I choose the Ճաշոց,
    whose p.520 is still free (a claim holds its own book's page) and whose package holds
    only its own line. A book is chosen only while I hold no page of another."""
    with pool.connection() as c:
        cli.load_page(c, _header(520, "chashots"), [_line(CH, "ch:p520.001", 1)], cli.Seed.dev())
        c.execute("UPDATE page SET priority = -10 WHERE book = 'chashots'")
    pkg = client.post("/api/claims", json={}, headers=as_("alice")).json()
    cid = pkg["claim"]["id"]
    assert pkg["page"]["page"] == 520
    assert [ln["region"] for ln in pkg["lines"]] == [region(520, n) for n in (1, 2, 3)]
    assert client.get(f"/api/claims/{cid}/image", headers=as_("alice")).status_code == 200
    for n in (1, 2, 3):
        r = client.put(
            f"/api/claims/{cid}/lines/{region(520, n)}",
            json={"client_id": str(uuid.uuid4()), "text": "Ա", "status": "done"},
            headers=as_("alice"),
        )
        assert r.status_code == 200, r.text
    assert r.json()["claim_state"] == "done"
    for who, page in (("bob", 521), ("carol", 522)):
        assert client.post("/api/claims", json={}, headers=as_(who)).json()["page"]["page"] == page
    assert client.post("/api/claims", json={}, headers=as_("alice")).status_code == 404
    r = client.post("/api/me/book", json={"book": "chashots"}, headers=as_("bob"))
    assert r.status_code == 409 and "page 521" in r.json()["detail"]  # bob holds p.521
    r = client.post("/api/me/book", json={"book": "chashots"}, headers=as_("alice"))
    assert r.json() == {"book": "chashots", "books": [
        {"id": "tonatsoyts", "title": "Տօնացոյց"},
        {"id": "chashots", "title": "Ճաշոց Գիրք",
         "parts": [[7, 424, "Part 1"], [427, 824, "Part 2"]]},
    ]}
    pkg = client.post("/api/claims", json={}, headers=as_("alice")).json()
    assert pkg["page"]["book"] == "chashots" and [ln["region"] for ln in pkg["lines"]] == [CH]
    with pool.connection() as c:
        claims = c.execute("SELECT book, page, state FROM claim ORDER BY id").fetchall()
    assert [tuple(r.values()) for r in claims] == [
        ("tonatsoyts", 520, "done"), ("tonatsoyts", 521, "active"),
        ("tonatsoyts", 522, "active"), ("chashots", 520, "active"),
    ]
    # no Ճաշոց image in the test's images dir: the Ճաշոց page's own image is looked for
    image = client.get(f"/api/claims/{pkg['claim']['id']}/image", headers=as_("alice"))
    assert image.status_code == 404


def test_the_panels_read_the_book_named(pool, seeded, client: TestClient) -> None:
    """With a second book loaded, the export's reader alone (``one_book``) refuses, while
    the app's routes that read as it does (the accuracy panels, the snapshot, the typo
    queue) read one book: the one named, else my chosen one; a book not loaded is a 404."""
    with pool.connection() as c:
        assert one_book(c) == "tonatsoyts"
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
        cli.load_page(c, _header(520, "chashots"), [_line(CH, "ch:p520.001", 1)], cli.Seed.dev())
        with pytest.raises(TwoBooks, match=r"2 books \(chashots, tonatsoyts\)") as e:
            one_book(c)
        assert isinstance(e.value, ExportError) and isinstance(e.value, Conflict)
    for url, who in (
        ("/api/admin/accuracy", "carol"),
        ("/api/accuracy", "alice"),
        ("/api/admin/snapshot", "carol"),
        ("/api/admin/typos", "carol"),
    ):
        r = client.get(url, headers=as_(who))
        assert r.status_code == 200, (url, r.text)
    assert client.get("/api/admin/accuracy", headers=as_("carol")).json()["lines"] == 6
    ch = client.get("/api/admin/accuracy?book=chashots", headers=as_("carol")).json()
    assert ch["lines"] == 1
    snap = client.get("/api/admin/snapshot?book=chashots", headers=as_("carol"))
    assert "== Page 520 " in snap.text and "== Page 521 " not in snap.text  # its one page
    assert "chashots" in snap.headers["content-disposition"]
    assert client.get("/api/admin/typos?book=nope", headers=as_("carol")).status_code == 404


def test_an_empty_database_holds_no_book(pg_url: str) -> None:
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        db.apply_schema(c)
        c.row_factory = psycopg.rows.dict_row
        assert one_book(c) is None


def test_the_old_schema_fixture_has_no_book() -> None:
    """The fixture is main's schema before the book key."""
    text = OLD.read_text(encoding="utf-8")
    assert "page            integer PRIMARY KEY" in text and "book" not in text
