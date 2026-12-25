"""The book catalogue (``GET /api/books``; docs/backlog/book_catalogue.md, BA-6 and BA-11):
the books a person may see, with the registry's fields (``grabar_shared.catalogue``) and
their numbers on each. Contributors see the books served to them (``claims.served_books``:
``live``, with a page loaded). Admins see every book in the registry, with its status, and
the books with pages that the registry doesn't name, as ``unregistered``."""

from __future__ import annotations

import psycopg
from grabar_shared import catalogue
from grabar_shared.catalogue import DEFAULT_BOOK

from . import claims, practice


def entry(
    conn: psycopg.Connection, me: dict, b: catalogue.Book, loaded: int, served: bool, admin: bool
) -> dict:
    """One card: the registry's fields, how far its pass A has gone (``claims.book_progress``,
    for a book with pages loaded), my trust on it, and whether I may choose it."""
    out = {
        "id": b.id,
        "title": b.title,
        "title_en": b.title_en,
        "description": b.description,
        "edition": {"place": b.edition.place, "year": b.edition.year, "press": b.edition.press},
        "language": b.language,
        "script": b.script,
        "pages": list(b.pages),
        "parts": [list(p) for p in b.parts],
        "keywords": list(b.keywords),
        "loaded": loaded,
        "progress": claims.book_progress(conn, me, b.id) if loaded else None,
        "trust": practice.trust_of(conn, me["id"], b.id)["trust"],
        "served": served,
    }
    if admin:
        out["status"] = b.status
    return out


def shelf(conn: psycopg.Connection, me: dict) -> dict:
    """The catalogue for ``me``: ``book``, my chosen one; ``books``, the Տօնացոյց first,
    then in the registry's order; for admins, ``unregistered``: ``{id, loaded}`` for each
    book with pages the registry doesn't name, served to no one (BA-11)."""
    admin = claims.is_admin(me)
    served = set(claims.served_books(conn, admin))
    loaded = {r["book"]: r["n"] for r in conn.execute(
        "SELECT book, count(*) AS n FROM page GROUP BY book"
    )}
    registry = list(catalogue.books().values())
    shown = [b for b in registry if admin or b.id in served]
    shown.sort(key=lambda b: b.id != DEFAULT_BOOK)
    return {
        "book": claims.chosen_book(conn, me),
        "books": [entry(conn, me, b, loaded.get(b.id, 0), b.id in served, admin) for b in shown],
        "unregistered": [
            {"id": u, "loaded": loaded[u]} for u in claims.unregistered_books(conn)
        ] if admin else [],
    }
