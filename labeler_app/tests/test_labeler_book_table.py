"""The book table (docs/backlog/book_catalogue.md, decision 3): the registry's books, each
with its id prefix, written by ``init-db`` and by a book's first ``load``; a region's
prefix, computed from its id, keyed to its book's; the live schema migrated with every
row, id and config key kept; and a third book added with no change to the schema."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from labeler import claims, cli, db
from labeler_fixtures import as_, region
from test_labeler_book_cli import v4_header, write_bundle

from grabar_shared import catalogue, ids

LIVE = Path(__file__).parent / "data" / "schema_f1d2f87.sql"  # live since #196 (f1d2f87)
HEX = "0123456789abcdef"
CH_REG = f"ch:p101/{HEX}"
TON_REG = f"p497/{HEX}"
# The Ճաշոց's config keys on the live database (2026-12-24), kept exactly as they are
CH_KEYS = ("chashots:audit_plan", "chashots:audit_share", "chashots:groups_from", "chashots:seed")
THIRD = """
[third]
title = "Ժամագիրք"
title_en = "Book of Hours"
description = "A third book, for the tests."
prefix = "zz"
root = "../grabar-third"
layout = "third-2026"
status = "live"
language = "Classical Armenian (Grabar)"
script = "Bolorgir"
pages = [179, 452]

[third.edition]
place = "Jerusalem"
year = 1915

[third.scan]
pdf = "third.pdf"

[third.licence]
state = "cleared"
terms = "CC BY-NC 4.0"
basis = "the tests"
"""
TABLES = ("contributor", "page", "region", "config", "book_trust", "alert")


def third_registry(tmp_path: Path, monkeypatch, extra: str = THIRD) -> Path:
    """The registry with a third book (``extra``), chosen through GRABAR_BOOKS_REGISTRY."""
    path = tmp_path / "books.toml"
    path.write_text(catalogue.CHECKOUT_REGISTRY.read_text(encoding="utf-8") + extra,
                    encoding="utf-8")
    monkeypatch.setenv(catalogue.ENV, str(path))
    return path


def _rows(c: psycopg.Connection, tables=TABLES) -> dict[str, list[dict]]:
    out = {}
    for t in tables:
        cur = c.execute(f"SELECT * FROM {t} ORDER BY 1, 2")
        names = [d.name for d in cur.description]
        out[t] = [dict(zip(names, r)) for r in cur.fetchall()]
    return out


def _catalog(c: psycopg.Connection) -> list:
    """Every constraint by name, with its oid where it is this change's (a constraint
    dropped and made again gets a new one)."""
    return c.execute(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid), "
        "CASE WHEN conname LIKE '%book%' OR conrelid = 'region'::regclass THEN oid::int END "
        "FROM pg_constraint WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2"
    ).fetchall()


def _live_work(c: psycopg.Connection) -> None:
    """Rows of both books as the live database holds them (2026-12-24): pages, regions
    with and without ``ch:``, the Ճաշոց's own config keys, its trust, a contributor who
    chose it, and its alert."""
    c.execute("INSERT INTO contributor (uid, first_name, book) VALUES ('andy', 'Andy', 'chashots')")
    c.execute(
        "INSERT INTO page (book, page, page_number, layout, width, height, image) VALUES "
        "('tonatsoyts', 497, '493', 'review-2026', 1, 1, 'p.png'), "
        "('chashots', 101, '95', 'chashots-2026', 1, 1, 'chashots/page_101/render.png')"
    )
    c.execute(
        "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox) VALUES "
        f"('{TON_REG}', 'tonatsoyts', 497, 'p497.001', 1, '[]', '[]'), "
        f"('{CH_REG}', 'chashots', 101, 'ch:p101.001', 1, '[]', '[]')"
    )
    for k in CH_KEYS:
        c.execute("INSERT INTO config (key, value) VALUES (%s, %s)", (k, json.dumps({"k": k})))
    c.execute("INSERT INTO book_trust (contributor, book, trust) VALUES (1, 'chashots', 'trained')")
    c.execute(
        "INSERT INTO alert (kind, contributor, book, page) "
        "VALUES ('plant misses', 1, 'chashots', 101)"
    )


def test_the_live_schema_migrates_keeping_every_id_and_key(pg_url: str) -> None:
    """The live schema (since #196) holding both books' work, then today's: every row is
    kept as it was, the Ճաշոց's ``ch:`` ids and ``chashots:*`` config keys among them; each
    region gains its prefix, computed; the book table holds the registry's books; the
    per-book check is gone, its key in place; and applying it again changes nothing, no
    constraint made again (no table scanned under its lock)."""
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.execute(LIVE.read_text(encoding="utf-8"))
        _live_work(c)
        before = _rows(c)
        db.apply_schema(c)
        after = _rows(c)
        catalog = _catalog(c)
        books = c.execute("SELECT id, prefix FROM book ORDER BY id").fetchall()
        db.apply_schema(c)  # idempotent
        assert _rows(c) == after and _catalog(c) == catalog
    assert books == sorted((b.id, b.prefix) for b in catalogue.books().values())
    prefixes = {r["region"]: r.pop("prefix") for r in after["region"]}
    assert prefixes == {TON_REG: "", CH_REG: "ch"}
    assert after == before  # every row, id and key as it was
    assert [r["key"] for r in after["config"] if r["key"].startswith("chashots:")] == sorted(
        CH_KEYS
    )
    cons = {(t, name): d for t, name, d, _ in catalog}
    assert ("region", "region_book_check") not in cons
    assert cons["region", "region_book_prefix_fkey"] == (
        "FOREIGN KEY (book, prefix) REFERENCES book(id, prefix)"
    )
    assert cons["region", "region_region_check"] == f"CHECK ((region ~ '{ids.REGION_SQL}'::text))"
    for t in ("page", "alert", "release", "practice_set", "book_trust", "trust_change",
              "contributor"):
        assert cons[t, f"{t}_book_fkey"] == "FOREIGN KEY (book) REFERENCES book(id)", t


def test_a_fresh_database_holds_the_registrys_books(pool) -> None:
    with pool.connection() as c:
        got = {r["id"]: r["prefix"] for r in c.execute("SELECT id, prefix FROM book")}
    assert got == {b.id: b.prefix for b in catalogue.books().values()}


def test_a_book_column_names_a_book_of_the_table(pool, seeded) -> None:
    with pool.connection() as c:
        for sql in (
            "INSERT INTO page (book, page, layout, width, height, image) "
            "VALUES ('nobook', 1, 'x', 1, 1, 'i.png')",
            "UPDATE contributor SET book = 'nobook' WHERE uid = 'alice'",
            "INSERT INTO book_trust (contributor, book, trust) "
            "SELECT id, 'nobook', 'trained' FROM contributor WHERE uid = 'alice'",
        ):
            with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
                c.execute(sql)


def test_a_third_book_needs_no_schema_change(pool, tmp_path: Path, monkeypatch) -> None:
    """The schema's text names no book, and ``init-db`` with a third book in the registry
    adds its row and nothing else: the same constraints, the same oids."""
    with pool.connection() as c:
        before = _catalog(c)
        third_registry(tmp_path, monkeypatch)
        db.apply_schema(c)
        assert _catalog(c) == before
        rows = c.execute("SELECT id, prefix FROM book ORDER BY added_at, id").fetchall()
        assert {(r["id"], r["prefix"]) for r in rows} == {
            (b.id, b.prefix) for b in catalogue.books().values()
        }
        assert ("third", "zz") in {(r["id"], r["prefix"]) for r in rows}
    assert "third" not in db.schema()


def test_a_third_books_first_load_adds_it_and_serves_it(
    pool, seeded, client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    """A book added to the registry after ``init-db`` gets its row at its first ``load``;
    its regions carry its prefix, checked by the key; and, live, it is served."""
    third_registry(tmp_path, monkeypatch)
    monkeypatch.setenv("LABELER_AUTH", "dev")
    lines = [
        {
            "region": ids.in_book(region(200, n), "third"),
            "line_id": ids.line_id("third", 200, n),
            "order": n,
            "boundary": [[0, n], [10, n], [10, n + 1], [0, n + 1]],
            "bbox": [0, n, 10, n + 1],
            "prefill_engine": "gemini",
            "prefill": "Ա",
            "readings": {"gemini": "Ա", "tess-calfa-n": "Ա"},
            "group": "flagged",
        }
        for n in (1, 2)
    ]
    header = v4_header(200, book="third", layout="third-2026",
                       image="third/page_200/render.png", page_number="196")
    folder = write_bundle(tmp_path / "b", header, lines)
    with pool.connection() as c:
        assert not c.execute("SELECT 1 FROM book WHERE id = 'third'").fetchone()
        assert cli.load(c, folder, cli.Seed.dev(), book="third")["added"] == 1
        assert c.execute("SELECT prefix FROM book WHERE id = 'third'").fetchone()["prefix"] == "zz"
        got = c.execute("SELECT region, prefix FROM region WHERE book = 'third' ORDER BY ord")
        assert [(r["region"][:8], r["prefix"]) for r in got] == [("zz:p200/", "zz")] * 2
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox) "
                f"VALUES ('ch:p200/{HEX}', 'third', 200, 'x', 9, '[]', '[]')"
            )
        assert claims.served_books(c) == ["tonatsoyts", "third"]
        assert cli.load(c, folder, cli.Seed.dev(), book="third")["unchanged"] == 1  # again
    books = client.get("/api/me", headers=as_("alice")).json()["books"]
    assert [b["id"] for b in books] == ["tonatsoyts", "third"]


@pytest.mark.parametrize(
    ("status", "served", "to_admins"),
    [("live", True, True), ("loaded", False, True), ("research", False, False)],
)
def test_a_third_books_status_decides_who_it_is_served_to(
    pool, seeded, client: TestClient, tmp_path: Path, monkeypatch, status: str, served: bool,
    to_admins: bool,
) -> None:
    """A third book with pages loaded is served by its registry status alone, as the
    Ճաշոց is (decision 5): ``live`` to all, ``loaded`` to admins, ``research`` to no one."""
    third_registry(tmp_path, monkeypatch, THIRD.replace('status = "live"', f'status = "{status}"'))
    with pool.connection() as c:
        db.add_books(c, [catalogue.book("third")])
        c.execute(
            "INSERT INTO page (book, page, layout, width, height, image) "
            "VALUES ('third', 200, 'third-2026', 1, 1, 'third/page_200/render.png')"
        )
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    for who, want in (("alice", served), ("carol", to_admins)):
        got = [b["id"] for b in client.get("/api/me", headers=as_(who)).json()["books"]]
        assert got == (["tonatsoyts", "third"] if want else ["tonatsoyts"]), who
        r = client.post("/api/me/book", json={"book": "third"}, headers=as_(who))
        assert r.status_code == (200 if want else 404), who


def test_a_changed_prefix_is_refused(pool, tmp_path: Path, monkeypatch) -> None:
    """A prefix never changes once ids carry it: a registry whose prefix differs from the
    table's row is refused by ``init-db`` (``db.apply_schema``) and by ``db.add_books``
    (what a book's first ``load`` runs), and a prefix another book's row holds is refused
    by the table's key."""
    text = catalogue.CHECKOUT_REGISTRY.read_text(encoding="utf-8")
    path = tmp_path / "books.toml"
    path.write_text(text.replace('prefix = "ch"', 'prefix = "cs"'), encoding="utf-8")
    monkeypatch.setenv(catalogue.ENV, str(path))
    with pool.connection() as c:
        with pytest.raises(db.BookPrefixChanged, match="chashots .'ch', not 'cs'."):
            db.apply_schema(c)
        with pytest.raises(db.BookPrefixChanged, match="differs from the registry"):
            with c.transaction():
                db.add_books(c, [catalogue.book("chashots")])
        other = dataclasses.replace(catalogue.book("chashots"), id="other", prefix="ch")
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            db.add_books(c, [other])
        kept = c.execute("SELECT prefix FROM book WHERE id = 'chashots'").fetchone()
        assert kept["prefix"] == "ch"


def test_the_registry_values_are_parameters_never_sql(pool, tmp_path: Path, monkeypatch) -> None:
    """The schema marks where its books go once, and ``add_books`` passes their ids and
    prefixes as parameters: a value with a quote in it is refused by the table's checks,
    never run as SQL."""
    assert db.schema().count(db.BOOKS_MARK) == 1 and "INSERT INTO book" not in db.schema()
    odd = dataclasses.replace(catalogue.book("chashots"), id="x'); DROP TABLE page; --")
    with pool.connection() as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            db.add_books(c, [odd])
        assert c.execute("SELECT count(*) AS n FROM page").fetchone()["n"] >= 0
