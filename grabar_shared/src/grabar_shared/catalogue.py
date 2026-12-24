"""The book registry (``books/books.toml``) as the labeler, ``ids`` and the edition read it:
every book's id prefix, layout, status and catalogue fields (docs/backlog/book_catalogue.md,
"What a registry entry says"). Adding a book is one entry in the registry, plus
``books/<id>.py`` for its rules: nothing here or in the labeler names a book but the
Տօնացոյց, the first, whose ids carry no prefix. Until the book table (the plan's
decision 3) is built, a new prefix also needs the region checks in
``labeler_app/src/labeler/schema.sql``.

The registry is found from ``GRABAR_BOOKS_REGISTRY`` (the labeler's image sets it: its
container has no checkout), else in this checkout, where ``grabar_shared`` is installed
editable. ``books/__init__.py`` reads the same file for the pipeline (a book's data root and
rules), since the engine venvs don't have this package; ``tests/test_book_ids.py`` checks
that the two agree.

Every entry is checked when the registry is read (``RegistryError``): a field missing or
unknown, a prefix malformed or repeated, a status off the list, a book live without its
licence cleared, parts out of order or outside the book's pages.

Stdlib only.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

# The Տօնացոյց: its ids carry no prefix, and it is the book of a bundle, a command or a
# file that names none. The one spelling of it in labeler_app/, grabar_shared/ and edition/
# (``ids.DEFAULT_BOOK`` is this).
DEFAULT_BOOK = "tonatsoyts"
ENV = "GRABAR_BOOKS_REGISTRY"
# src/grabar_shared/catalogue.py -> the checkout (an editable install; absent in a wheel)
CHECKOUT_REGISTRY = Path(__file__).resolve().parents[3] / "books" / "books.toml"

# A book's status: ``research`` (the pipeline only: ``labeler.cli load`` refuses it, and
# the labeler never shows it), ``loaded`` (its pages may be loaded; admins only), ``live``
# (offered to contributors). A book is served once it has a page loaded too.
RESEARCH, LOADED, LIVE = "research", "loaded", "live"
STATUSES = (RESEARCH, LOADED, LIVE)
LICENCE_STATES = ("pending", "cleared", "refused")
DESCRIPTION_MAX = 300  # characters: a catalogue card's description

_ID = re.compile(r"[a-z][a-z0-9_]*")
_PREFIX = re.compile(r"[a-z]*")  # ids.py's prefix: lowercase letters; "" for the default
_FIELDS = {
    # field: (type, required)
    "title": (str, True),
    "title_en": (str, True),
    "description": (str, True),
    "prefix": (str, True),
    "root": (str, True),
    "layout": (str, True),
    "status": (str, True),
    "language": (str, True),
    "script": (str, True),
    "pages": (list, True),
    "edition": (dict, True),
    "scan": (dict, True),
    "licence": (dict, True),
    "parts": (list, False),
    "published": (list, False),
    "keywords": (list, False),
}
_TABLES = {
    "edition": {"place": (str, True), "year": (int, True), "press": (str, False)},
    "scan": {"pdf": (str, True)},
    "licence": {"terms": (str, True), "state": (str, True), "basis": (str, True)},
}


class RegistryError(ValueError):
    """A registry that can't be read, or an entry that breaks its rules."""


class UnknownBook(KeyError):
    """A book the registry doesn't name."""

    def __str__(self) -> str:  # KeyError's repr()s its message
        return str(self.args[0])


@dataclass(frozen=True)
class Edition:
    place: str
    year: int
    press: str | None = None


@dataclass(frozen=True)
class Licence:
    state: str  # LICENCE_STATES
    terms: str
    basis: str  # where it was decided


@dataclass(frozen=True)
class Book:
    id: str
    title: str  # as printed, in Armenian
    title_en: str
    description: str
    prefix: str  # its ids' prefix, without its colon ("" for the Տօնացոյց)
    root: str  # its data root, as written: relative to the checkout (books/__init__.py)
    layout: str  # its layout's id (dev/line_review/layout.py)
    status: str  # STATUSES
    language: str
    script: str
    pages: tuple[int, int]  # the PDF pages its text runs on
    edition: Edition
    scan_pdf: str  # the scan's file name (the scanner is never named)
    licence: Licence
    parts: tuple[tuple[int, int, str], ...] = ()  # each pagination: first, last, name
    published: tuple[str, ...] = ()  # folders where its answers were published, ids bare
    keywords: tuple[str, ...] = ()  # search aliases


def registry_path() -> Path:
    """The registry's file: ``GRABAR_BOOKS_REGISTRY``, else this checkout's."""
    given = os.environ.get(ENV)
    return Path(given).expanduser() if given else CHECKOUT_REGISTRY


def books() -> dict[str, Book]:
    """Every book in the registry, in its order (the catalogue's)."""
    path = registry_path()
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        raise RegistryError(
            f"no book registry at {path}: set {ENV} to books/books.toml"
        ) from None
    return _cached(path, stamp)


@lru_cache(maxsize=8)
def _cached(path: Path, stamp: int) -> dict[str, Book]:
    return load(path)


def book(book_id: str) -> Book:
    """The registry's entry for ``book_id``; ``UnknownBook`` if it names none."""
    found = books()
    if book_id not in found:
        raise UnknownBook(f"no book {book_id!r} in the registry ({', '.join(found)})")
    return found[book_id]


def prefixes() -> dict[str, str]:
    """Prefix -> book id (the Տօնացոյց's prefix is "")."""
    return {b.prefix: b.id for b in books().values()}


def shown(admin: bool) -> tuple[str, ...]:
    """The statuses whose books the labeler serves: ``live`` ones, and for an admin
    ``loaded`` ones too."""
    return (LOADED, LIVE) if admin else (LIVE,)


def load(path: Path) -> dict[str, Book]:
    """The registry at ``path``, every entry checked."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise RegistryError(f"{path}: {e}") from None
    out = {k: _entry(k, v) for k, v in raw.items()}
    seen: dict[str, str] = {}
    for b in out.values():
        if b.prefix in seen:
            raise RegistryError(f"{b.id} and {seen[b.prefix]} share the id prefix {b.prefix!r}")
        seen[b.prefix] = b.id
    if seen.get("") != DEFAULT_BOOK:
        raise RegistryError(f"the {DEFAULT_BOOK} alone has the empty id prefix")
    return out


def _fields(where: str, raw: object, spec: dict) -> dict:
    if not isinstance(raw, dict):
        raise RegistryError(f"{where}: not a table")
    unknown = sorted(set(raw) - set(spec))
    if unknown:
        raise RegistryError(f"{where}: unknown field {', '.join(unknown)}")
    for name, (kind, required) in spec.items():
        if name not in raw:
            if required:
                raise RegistryError(f"{where}: no {name}")
            continue
        value = raw[name]
        if not isinstance(value, kind) or isinstance(value, bool):
            raise RegistryError(f"{where}.{name}: not a {kind.__name__}")
        if kind is str and not value.strip() and name != "prefix":
            raise RegistryError(f"{where}.{name}: empty")
    return raw


def _strings(where: str, value: list) -> tuple[str, ...]:
    if not all(isinstance(v, str) and v.strip() for v in value):
        raise RegistryError(f"{where}: not a list of words")
    return tuple(value)


def _entry(book_id: str, raw: object) -> Book:
    if not _ID.fullmatch(book_id):
        raise RegistryError(f"book id {book_id!r}: lowercase letters, digits and _")
    v = _fields(book_id, raw, _FIELDS)
    tables = {k: _fields(f"{book_id}.{k}", v[k], spec) for k, spec in _TABLES.items()}
    if not _PREFIX.fullmatch(v["prefix"]):
        raise RegistryError(f"{book_id}.prefix {v['prefix']!r}: lowercase letters only")
    if v["status"] not in STATUSES:
        raise RegistryError(f"{book_id}.status {v['status']!r}: one of {', '.join(STATUSES)}")
    licence = Licence(**tables["licence"])
    if licence.state not in LICENCE_STATES:
        raise RegistryError(
            f"{book_id}.licence.state {licence.state!r}: one of {', '.join(LICENCE_STATES)}"
        )
    if v["status"] == LIVE and licence.state != "cleared":
        raise RegistryError(f"{book_id}: live, but its licence is {licence.state}")
    if len(v["description"]) > DESCRIPTION_MAX:
        raise RegistryError(f"{book_id}.description: over {DESCRIPTION_MAX} characters")
    pages = v["pages"]
    if not (len(pages) == 2 and all(isinstance(p, int) and not isinstance(p, bool) for p in pages)
            and 1 <= pages[0] <= pages[1]):
        raise RegistryError(f"{book_id}.pages: [first, last], PDF pages from 1")
    parts = []
    for part in v.get("parts", []):
        if not (isinstance(part, list) and len(part) == 3 and isinstance(part[2], str)
                and all(isinstance(p, int) and not isinstance(p, bool) for p in part[:2])):
            raise RegistryError(f"{book_id}.parts: each [first, last, name]")
        first, last, name = part
        lowest = parts[-1][1] + 1 if parts else pages[0]
        if not (lowest <= first <= last <= pages[1]) or not name.strip():
            raise RegistryError(
                f"{book_id}.parts: {part} out of order, or outside pages {pages}"
            )
        parts.append((first, last, name))
    return Book(
        id=book_id,
        title=v["title"],
        title_en=v["title_en"],
        description=v["description"],
        prefix=v["prefix"],
        root=v["root"],
        layout=v["layout"],
        status=v["status"],
        language=v["language"],
        script=v["script"],
        pages=(pages[0], pages[1]),
        edition=Edition(**tables["edition"]),
        scan_pdf=tables["scan"]["pdf"],
        licence=licence,
        parts=tuple(parts),
        published=_strings(f"{book_id}.published", v.get("published", [])),
        keywords=_strings(f"{book_id}.keywords", v.get("keywords", [])),
    )
