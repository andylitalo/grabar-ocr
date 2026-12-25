"""Region and line ids, and the book a prefix names (docs/backlog/second_book.md, step 1).

- **The Տօնացոյց's ids carry no prefix, ever:** region ``p520/<16 hex>``, line
  ``p520.013``. They are exported already, and ``armenian-lectionary`` cites them.
- **Another book's carry its prefix where books mix:** the labeler's database, its bundles,
  its exports and their readers. The Ճաշոց's are ``ch:p101/<16 hex>`` and
  ``ch:p101.035`` (maintainer, 2026-12-22). Each book's prefix is its ``prefix`` in the
  registry (``books/books.toml``, read through ``grabar_shared.catalogue``).
- **Inside a book's own data repo** and the ``dev/`` tools, which always run in one book's
  root (``GRABAR_BOOK``), ids stay unprefixed, and this module isn't needed. So do the
  private transcriptions and the layout: ``in_book`` gives an id read from them the
  book's prefix (``load-gold``, ``load-practice``), and ``own`` takes it off again where
  an export meets the layout (``promote-practice``, the edition).

Every place in ``labeler_app/``, ``grabar_shared/`` and ``edition/`` that reads a page or a
book out of an id goes through here (``tests/test_book_ids.py`` refuses a hand-written
pattern elsewhere). The schema's ``region`` check is ``REGION_SQL``, and its prefix
column ``PREFIX_SQL``.

Stdlib only.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from . import catalogue
# The Տօնացոյց: its ids carry no prefix, and it is the book of a bundle, a command or a
# file that names none (``catalogue.DEFAULT_BOOK``).
from .catalogue import DEFAULT_BOOK

# What the writers produce, and nothing else: a page from 1 with no leading zero, a line
# number of 3 digits or more (``line_id``), 16 lowercase hex digits
_PREFIX = r"(?:([a-z]+):)?"
_PAGE = r"p([1-9][0-9]*)"
_REGION = re.compile(_PREFIX + _PAGE + r"/([0-9a-f]{16})")
_LINE = re.compile(_PREFIX + _PAGE + r"\.([0-9]{3,})")
# A line id inside prose (a report, a doc): what precedes a colon before it is read as its
# prefix when it is a book's; after any other word and colon (``J1915:p458.003``, a label)
# the id is read bare, as the Տօնացոյց's
_LINE_IN_TEXT = re.compile(r"(?:\b(\w+):)?\bp[1-9][0-9]*\.[0-9]{3}\b")


def book_prefixes() -> dict[str, str]:
    """Prefix -> book id, every book's in the registry (``grabar_shared.catalogue``; the
    Տօնացոյց's prefix is "")."""
    return catalogue.prefixes()


# What the schema checks of ``region`` (labeler_app/src/labeler/schema.sql, which holds
# these texts; tests/test_book_ids.py checks it), naming no book: an id's shape, with a
# prefix of lowercase letters or none (``_REGION``'s), and its prefix, computed from the
# id into ``region.prefix``, whose key to the ``book`` table checks it is its row's book's
# (docs/backlog/book_catalogue.md, decision 3)
REGION_SQL = "^([a-z]+:)?p[1-9][0-9]*/[0-9a-f]{16}$"
PREFIX_SQL = "coalesce(substring(region from '^([a-z]+):'), '')"


class UnknownPrefix(ValueError):
    """An id whose prefix names no book."""


class Region(NamedTuple):
    book: str
    page: int
    geometry: str  # the 16 hex digits of the boundary's hash (dev/line_review/layout.py)


class Line(NamedTuple):
    book: str
    page: int
    n: int  # the line's number on its page


def book_of_prefix(prefix: str) -> str:
    """The book a prefix names (``""``: the Տօնացոյց); ValueError for an unknown one."""
    known = book_prefixes()
    if prefix not in known:
        raise UnknownPrefix(f"no book has the id prefix {prefix!r}")
    return known[prefix]


def prefix_of(book: str) -> str:
    """The book's id prefix, without its colon (``""`` for the Տօնացոյց)."""
    found = catalogue.books()
    if book not in found:
        raise ValueError(f"no id prefix for book {book!r}")
    return found[book].prefix


def _head(book: str, page: int) -> str:
    if not isinstance(page, int) or page < 1:
        raise ValueError(f"page {page!r} is not a PDF page (from 1)")
    prefix = prefix_of(book)
    return f"{prefix}:p{page}" if prefix else f"p{page}"


def parse_region(region: str) -> Region:
    """``p520/<hex>`` or ``ch:p101/<hex>`` -> its book, page and geometry."""
    m = _REGION.fullmatch(region) if isinstance(region, str) else None
    if m is None:
        raise ValueError(f"region {region!r} is not [<prefix>:]p<N>/<16 hex>")
    return Region(book_of_prefix(m.group(1) or ""), int(m.group(2)), m.group(3))


def parse_line(line_id: str) -> Line:
    """``p520.013`` or ``ch:p101.035`` -> its book, page and line number."""
    m = _LINE.fullmatch(line_id) if isinstance(line_id, str) else None
    if m is None:
        raise ValueError(f"line id {line_id!r} is not [<prefix>:]p<N>.<n>")
    return Line(book_of_prefix(m.group(1) or ""), int(m.group(2)), int(m.group(3)))


def is_region(region: str) -> bool:
    try:
        parse_region(region)
    except ValueError:
        return False
    return True


def is_line(line_id: str) -> bool:
    try:
        parse_line(line_id)
    except ValueError:
        return False
    return True


def region_id(book: str, page: int, geometry: str) -> str:
    out = f"{_head(book, page)}/{geometry}"
    parse_region(out)  # 16 lowercase hex digits
    return out


def line_id(book: str, page: int, n: int) -> str:
    if not isinstance(n, int) or n < 0:
        raise ValueError(f"line number {n!r} is not a count")
    return f"{_head(book, page)}.{n:03d}"


def in_book(own_id: str, book: str) -> str:
    """A region or line id as ``book``'s own files write it (unprefixed), as the labeler
    holds it: with ``book``'s prefix (none for the Տօնացոյց). ValueError for an id that
    carries a prefix already, or is neither."""
    if is_region(own_id):
        r = parse_region(own_id)
        if r.book != DEFAULT_BOOK:
            raise ValueError(f"{own_id!r} carries a prefix: a book's own files write none")
        return region_id(book, r.page, r.geometry)
    try:
        line = parse_line(own_id)
    except ValueError:
        raise ValueError(f"{own_id!r} is neither a region nor a line id") from None
    if line.book != DEFAULT_BOOK:
        raise ValueError(f"{own_id!r} carries a prefix: a book's own files write none")
    return line_id(book, line.page, line.n)


def own(shared_id: str) -> tuple[str, str]:
    """A region or line id as the labeler holds it -> its book, and the id as the book's
    own files write it (unprefixed): ``in_book`` undone."""
    if is_region(shared_id):
        r = parse_region(shared_id)
        return r.book, region_id(DEFAULT_BOOK, r.page, r.geometry)
    try:
        line = parse_line(shared_id)
    except ValueError:
        raise ValueError(f"{shared_id!r} is neither a region nor a line id") from None
    return line.book, line_id(DEFAULT_BOOK, line.page, line.n)


def find_line_ids(text: str) -> list[str]:
    """The line ids written in ``text``, with their prefixes, in order. One after a word
    and a colon that is no book's prefix (a label, a source: ``J1915:p458.003``) is read
    bare. Its caller (``labeler.cli.published_line_ids``) keeps published lines out of the
    hidden gold, so an id is never dropped: reading one too many costs a gold line at most,
    one too few would hide a published answer."""
    out, known = [], book_prefixes()
    for m in _LINE_IN_TEXT.finditer(text):
        prefix = m.group(1)
        out.append(m.group(0) if prefix is None or prefix in known
                   else m.group(0)[len(prefix) + 1:])
    return out
