"""The books grabar-ocr reads, and where the chosen one's data lives.

grabar-ocr began as the Տօնացոյց's repo: every tool found its data from its own location,
so the repo root was the book. Now the code is shared, and each book has a data root
(``books.toml``): the Տօնացոյց's is this checkout, so nothing moves for it, and another
book's is its own repo cloned beside this one (``docs/backlog/multi_book_repo.md``).

    GRABAR_BOOK=chashots python -m dev.ocr_eval.correct ...    # the book's data root
    GRABAR_BOOK_ROOT=/tmp/x GRABAR_BOOK=chashots ...           # ... somewhere else

Without ``GRABAR_BOOK``, the book is the Տօնացոյց. Paths to the code itself (tessdata,
``.env``, the git commit a run records) come from ``CODE_ROOT``, never from a book.

Stdlib only: the engine venvs import it, and they don't have ``grabar_shared``.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path(__file__).with_name("books.toml")
DEFAULT = "tonatsoyts"


@dataclass(frozen=True)
class Book:
    id: str
    title: str
    root: Path  # the data root: data/, runs/ … under it


class UnknownBook(ValueError):
    pass


def registry(path: Path = REGISTRY) -> dict[str, Book]:
    """Every book in the registry, its root resolved from ``CODE_ROOT``."""
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return {k: Book(k, v["title"], (CODE_ROOT / v["root"]).resolve()) for k, v in raw.items()}


def current(env: Mapping[str, str] = os.environ, path: Path = REGISTRY) -> Book:
    """The chosen book: ``GRABAR_BOOK`` (default the Տօնացոյց), its root moved by
    ``GRABAR_BOOK_ROOT`` when that is set."""
    books = registry(path)
    name = env.get("GRABAR_BOOK") or DEFAULT
    if name not in books:
        raise UnknownBook(f"GRABAR_BOOK={name!r}: not in {path.name} ({', '.join(books)})")
    book = books[name]
    if env.get("GRABAR_BOOK_ROOT"):
        book = Book(book.id, book.title, Path(env["GRABAR_BOOK_ROOT"]).expanduser().resolve())
    return book


def root() -> Path:
    """The chosen book's data root."""
    return current().root
