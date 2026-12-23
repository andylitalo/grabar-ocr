"""Region and line ids, and the book a prefix names (docs/backlog/second_book.md, step 1).

- **The Տօնացոյց's ids carry no prefix, ever:** region ``p520/<16 hex>``, line
  ``p520.013``. They are exported already, and ``armenian-lectionary`` cites them.
- **Another book's carry its prefix where books mix:** the labeler's database, its bundles,
  its exports and their readers. The Ճաշոց's are ``ch:p101/<16 hex>`` and
  ``ch:p101.035`` (maintainer, 2026-12-22).
- **Inside a book's own data repo** and the ``dev/`` tools, which always run in one book's
  root (``GRABAR_BOOK``), ids stay unprefixed, and this module isn't needed.

Every place in ``labeler_app/``, ``grabar_shared/`` and ``edition/`` that reads a page or a
book out of an id goes through here (``tests/test_book_ids.py`` refuses a hand-written
pattern elsewhere). The schema's ``region`` check is ``REGION_SQL``.

Stdlib only.
"""

from __future__ import annotations

import re
from typing import NamedTuple

# Prefix -> book id (books/books.toml; tests/test_book_ids.py checks they agree).
BOOKS = {"": "tonatsoyts", "ch": "chashots"}
PREFIXES = {book: prefix for prefix, book in BOOKS.items()}

_PREFIX = r"(?:([a-z]+):)?"
_REGION = re.compile(_PREFIX + r"p([0-9]+)/([0-9a-f]{16})")
_LINE = re.compile(_PREFIX + r"p([0-9]+)\.([0-9]+)")
# A line id inside prose (a report, a doc): a known prefix or none, and a 3-digit line
# number, as ids are minted
_KNOWN = "|".join(re.escape(p) for p in BOOKS if p)
_LINE_IN_TEXT = re.compile(rf"(?:\b(?:{_KNOWN}):)?\bp[0-9]+\.[0-9]{{3}}\b")
# The schema's check on ``region.region`` (labeler_app/src/labeler/schema.sql): any
# lowercase prefix; which prefixes name a book is ``BOOKS``, checked at load.
REGION_SQL = "^([a-z]+:)?p[0-9]+/[0-9a-f]{16}$"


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
    if prefix not in BOOKS:
        raise ValueError(f"no book has the id prefix {prefix!r}")
    return BOOKS[prefix]


def prefix_of(book: str) -> str:
    """The book's id prefix, without its colon (``""`` for the Տօնացոյց)."""
    if book not in PREFIXES:
        raise ValueError(f"no id prefix for book {book!r}")
    return PREFIXES[book]


def _head(book: str, page: int) -> str:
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
    return f"{_head(book, page)}/{geometry}"


def line_id(book: str, page: int, n: int) -> str:
    return f"{_head(book, page)}.{n:03d}"


def find_line_ids(text: str) -> list[str]:
    """The line ids written in ``text``, with their prefixes, in order."""
    return _LINE_IN_TEXT.findall(text)
