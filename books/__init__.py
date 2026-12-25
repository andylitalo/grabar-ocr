"""The books grabar-ocr reads, and where the chosen one's data lives.

grabar-ocr began as the Տօնացոյց's repo: every tool found its data from its own location,
so the repo root was the book. Now the code is shared, and each book has a data root
(``books.toml``): the Տօնացոյց's is this checkout, so nothing moves for it, and another
book's is its own repo cloned beside this one (``docs/backlog/multi_book_repo.md``).

    GRABAR_BOOK=chashots python -m dev.ocr_eval.correct ...    # the book's data root
    GRABAR_BOOK_ROOT=/tmp/x GRABAR_BOOK=chashots ...           # ... somewhere else

Without ``GRABAR_BOOK``, the book is the Տօնացոյց. Paths to the code itself (tessdata,
``.env``, the git commit a run records) come from ``CODE_ROOT``, never from a book.

This reads the registry's pipeline fields (title, root, layout, parts). The labeler, ``ids`` and
the edition read the same file through ``grabar_shared.catalogue``, which checks every
field (docs/backlog/book_catalogue.md); ``tests/test_book_ids.py`` checks the two agree.

Stdlib only: the engine venvs import it, and they don't have ``grabar_shared``.
"""

from __future__ import annotations

import importlib
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from types import ModuleType

CODE_ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path(__file__).with_name("books.toml")
DEFAULT = "tonatsoyts"
# The private repo (every book's answers): beside this checkout, or where this names it (a
# relative path is taken from the checkout's root).
PRIVATE_ENV = "GRABAR_OCR_PRIVATE"
# What the shared pipeline asks a book (books/<id>.py defines each; tonatsoyts.py documents
# them): the printed number of a PDF page, the pages the OCR leaves out, the drop-cap
# sweep's hand-sorted kinds file (None: every line it finds is a drop cap), the
# corrector's own prompts, the practice pages whose keys are typed blank, and which volume
# (or part) a page is in.
RULES = ("printed_page", "EXCLUDED_PAGES", "DROP_CAP_KINDS", "corrector_prompts",
         "PRACTICE_PAGES", "volume")


@dataclass(frozen=True)
class Book:
    id: str
    title: str
    root: Path  # the data root: data/, runs/ … under it
    layout: str  # its layout's id (dev/line_review/layout.py, LAYOUT_ID)
    # each pagination of a book whose numbering restarts: its first and last PDF page and
    # its name (none for a book with one); books/<id>.py numbers the pages
    parts: tuple[tuple[int, int, str], ...] = ()


class UnknownBook(ValueError):
    pass


def registry(path: Path = REGISTRY) -> dict[str, Book]:
    """Every book in the registry, its root resolved from ``CODE_ROOT``."""
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return {
        k: Book(k, v["title"], (CODE_ROOT / v["root"]).resolve(), v["layout"],
                tuple(tuple(p) for p in v.get("parts", ())))
        for k, v in raw.items()
    }


def current(env: Mapping[str, str] = os.environ, path: Path = REGISTRY) -> Book:
    """The chosen book: ``GRABAR_BOOK`` (default the Տօնացոյց), its root moved by
    ``GRABAR_BOOK_ROOT`` when that is set."""
    books = registry(path)
    name = env.get("GRABAR_BOOK") or DEFAULT
    if name not in books:
        raise UnknownBook(f"GRABAR_BOOK={name!r}: not in {path.name} ({', '.join(books)})")
    book = books[name]
    if env.get("GRABAR_BOOK_ROOT"):
        book = replace(book, root=Path(env["GRABAR_BOOK_ROOT"]).expanduser().resolve())
    return book


def private_checkout(env: Mapping[str, str] = os.environ) -> Path:
    """The private repo's checkout: ``GRABAR_OCR_PRIVATE``, else ``grabar-ocr-private``
    beside this checkout. The Տօնացոյց's answers are at its top, another book's in its
    ``books/<id>/`` (``dev/line_review/transcribe.py``)."""
    return CODE_ROOT / Path(env.get(PRIVATE_ENV) or CODE_ROOT.parent / "grabar-ocr-private").expanduser()


def root() -> Path:
    """The chosen book's data root."""
    return current().root


def command_env(book: Book | None = None) -> str:
    """What a printed command (a review sheet's, say) puts before ``uv run`` to run on
    ``book`` (default the chosen one): ``GRABAR_BOOK=<id> `` for another book than the
    Տօնացոյց, nothing for the Տօնացոյց, whose commands are printed bare."""
    book = book or current()
    return "" if book.id == DEFAULT else f"GRABAR_BOOK={book.id} "


def rules(book: Book | None = None) -> ModuleType:
    """The book's rules module, ``books/<id>.py`` (default the chosen book's). Refuses one
    that lacks any of ``RULES``."""
    book = book or current()
    mod = importlib.import_module(f"{__name__}.{book.id}")
    missing = [r for r in RULES if not hasattr(mod, r)]
    if missing:
        raise AttributeError(f"books/{book.id}.py lacks {', '.join(missing)}")
    return mod
