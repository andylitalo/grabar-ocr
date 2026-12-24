"""The database: a connection pool and the schema (``schema.sql``), with the registry's
books (``grabar_shared.catalogue``) in its ``book`` table."""

from __future__ import annotations

from collections.abc import Iterable
from importlib import resources

import psycopg
from psycopg.rows import dict_row, tuple_row
from psycopg_pool import ConnectionPool

from grabar_shared import catalogue

# Where the schema adds the registry's books (its "the book table" section): between the
# table and the keys that need its rows
BOOKS_MARK = "-- @books\n"


class BookPrefixChanged(RuntimeError):
    """A registry whose prefix for a book differs from the ``book`` table's row: a prefix
    never changes once ids carry it."""


def pool(url: str, min_size: int = 1, max_size: int = 5) -> ConnectionPool:
    """A pool of connections returning rows as dicts. A connection taken with
    ``with pool.connection() as conn`` is one transaction: committed on leaving the
    block, rolled back on an exception."""
    return ConnectionPool(
        url, min_size=min_size, max_size=max_size, kwargs={"row_factory": dict_row}, open=True
    )


def schema() -> str:
    return resources.files("labeler").joinpath("schema.sql").read_text(encoding="utf-8")


def apply_schema(conn: psycopg.Connection) -> None:
    """Create what is missing, the registry's books among it, in one transaction (a
    savepoint inside one already open); idempotent. The books are added where the schema
    marks them (``add_books``), as parameters: no registry value is written into SQL."""
    head, mark, tail = schema().partition(BOOKS_MARK)
    if not mark or BOOKS_MARK in tail:
        raise RuntimeError(f"schema.sql must mark where its books go ({BOOKS_MARK.strip()}) once")
    with conn.transaction():
        conn.execute(head)
        add_books(conn, catalogue.books().values())
        conn.execute(tail)


def add_books(conn: psycopg.Connection, books: Iterable[catalogue.Book]) -> None:
    """Add ``books`` to the ``book`` table with their id prefixes: what ``init-db`` runs,
    and a book's first ``load``, so a book added to the registry needs no schema change. A
    book already there is left alone; one whose prefix differs from its row's is refused
    (``BookPrefixChanged``), and so is a prefix another book's row holds (the table's own
    key)."""
    rows = [(b.id, b.prefix) for b in books]
    if not rows:
        return
    cur = conn.cursor(row_factory=tuple_row)
    cur.executemany(
        "INSERT INTO book (id, prefix) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING", rows
    )
    have = dict(cur.execute(
        "SELECT id, prefix FROM book WHERE id = ANY(%s)", ([i for i, _ in rows],)
    ).fetchall())
    changed = [f"{i} ({have[i]!r}, not {p!r})" for i, p in rows if have.get(i) != p]
    if changed:
        raise BookPrefixChanged(
            "a book's id prefix differs from the registry's: " + ", ".join(changed)
        )
