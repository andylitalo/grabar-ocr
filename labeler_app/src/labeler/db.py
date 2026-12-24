"""The database: a connection pool and the schema (``schema.sql``), with the registry's
books (``grabar_shared.catalogue``) in its ``book`` table."""

from __future__ import annotations

import re
from collections.abc import Iterable
from importlib import resources

import psycopg
from grabar_shared import catalogue
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Where the schema's text takes the registry's books (its "the book table" section)
BOOKS_MARK = "-- @books\n"
_ID = re.compile(r"[a-z][a-z0-9_]*")  # what the book table's checks take
_PREFIX = re.compile(r"[a-z]*")


def pool(url: str, min_size: int = 1, max_size: int = 5) -> ConnectionPool:
    """A pool of connections returning rows as dicts. A connection taken with
    ``with pool.connection() as conn`` is one transaction: committed on leaving the
    block, rolled back on an exception."""
    return ConnectionPool(
        url, min_size=min_size, max_size=max_size, kwargs={"row_factory": dict_row}, open=True
    )


def books_sql(books: Iterable[catalogue.Book]) -> str:
    """The statements that add ``books`` to the ``book`` table with their id prefixes. A
    book already there is left alone; one whose prefix differs from its row's is refused
    (a prefix never changes once ids carry it), and so is a prefix another book's row
    holds (the table's own key). The values are the registry's, which
    ``grabar_shared.catalogue`` checks; they are checked again here, since they are
    written into the text."""
    rows = []
    for b in books:
        if not (_ID.fullmatch(b.id) and _PREFIX.fullmatch(b.prefix)):
            raise ValueError(f"book {b.id!r} or its prefix {b.prefix!r}: not one the table takes")
        rows.append(f"('{b.id}', '{b.prefix}')")
    if not rows:
        return ""
    values = ", ".join(rows)
    return (
        f"INSERT INTO book (id, prefix) VALUES {values} ON CONFLICT (id) DO NOTHING;\n"
        "DO $$\nDECLARE\n    bad text;\nBEGIN\n"
        "    SELECT string_agg(format('%s (%L, not %L)', b.id, b.prefix, r.prefix), ', ')\n"
        f"      INTO bad FROM book b JOIN (VALUES {values}) AS r (id, prefix) USING (id)\n"
        "     WHERE b.prefix <> r.prefix;\n"
        "    IF bad IS NOT NULL THEN\n"
        "        RAISE EXCEPTION 'a book''s id prefix differs from the registry''s: %', bad;\n"
        "    END IF;\nEND $$;\n"
    )


def schema(books: Iterable[catalogue.Book] | None = None) -> str:
    """``schema.sql``, with ``books`` (default: the registry's) written where it marks
    them."""
    text = resources.files("labeler").joinpath("schema.sql").read_text(encoding="utf-8")
    if text.count(BOOKS_MARK) != 1:
        raise RuntimeError(f"schema.sql must mark its books ({BOOKS_MARK.strip()}) once")
    books = catalogue.books().values() if books is None else books
    return text.replace(BOOKS_MARK, books_sql(books))


def apply_schema(conn: psycopg.Connection) -> None:
    """Create what is missing, the registry's books among it; idempotent."""
    conn.execute(schema())


def add_books(conn: psycopg.Connection, books: Iterable[catalogue.Book]) -> None:
    """Add ``books`` to the ``book`` table as ``apply_schema`` does (``books_sql``): what
    a book's first ``load`` runs, so a book added to the registry since ``init-db`` needs
    no schema change."""
    sql = books_sql(books)
    if sql:
        conn.execute(sql)
