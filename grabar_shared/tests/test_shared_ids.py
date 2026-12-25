"""Region and line ids, with or without a book's prefix (grabar_shared.ids)."""

import re

import pytest

from grabar_shared import ids

HEX = "0123456789abcdef"


def test_the_tonatsoyts_ids_have_no_prefix() -> None:
    assert ids.parse_region(f"p520/{HEX}") == ("tonatsoyts", 520, HEX)
    assert ids.parse_line("p520.013") == ("tonatsoyts", 520, 13)
    assert ids.region_id("tonatsoyts", 520, HEX) == f"p520/{HEX}"
    assert ids.line_id("tonatsoyts", 520, 13) == "p520.013"


def test_the_chashots_ids_carry_ch() -> None:
    r = ids.parse_region(f"ch:p101/{HEX}")
    assert (r.book, r.page, r.geometry) == ("chashots", 101, HEX)
    line = ids.parse_line("ch:p101.035")
    assert (line.book, line.page, line.n) == ("chashots", 101, 35)
    assert ids.region_id("chashots", 101, HEX) == f"ch:p101/{HEX}"
    assert ids.line_id("chashots", 7, 1) == "ch:p7.001"


@pytest.mark.parametrize(
    "book, page, n",
    [("tonatsoyts", 453, 1), ("tonatsoyts", 643, 120), ("chashots", 7, 99),
     ("chashots", 1, 0), ("chashots", 828, 1234)],
)
def test_formatting_and_parsing_round_trip(book: str, page: int, n: int) -> None:
    assert ids.parse_line(ids.line_id(book, page, n)) == (book, page, n)
    assert ids.parse_region(ids.region_id(book, page, HEX)) == (book, page, HEX)


@pytest.mark.parametrize(
    "written", ["p520.013", "ch:p7.001", "p1.000", "ch:p828.1234", f"p520/{HEX}", f"ch:p7/{HEX}"]
)
def test_what_parses_is_what_the_writers_write(written: str) -> None:
    """Only the writers' own form parses, so parse then write gives the id back."""
    if ids.is_line(written):
        assert ids.line_id(*ids.parse_line(written)) == written
    else:
        assert ids.region_id(*ids.parse_region(written)) == written


def test_the_writers_refuse_what_no_parser_reads() -> None:
    for book, page, n in (("tonatsoyts", 0, 1), ("tonatsoyts", 1, -1), ("chashots", 1, 1.0)):
        with pytest.raises(ValueError):
            ids.line_id(book, page, n)
    with pytest.raises(ValueError):
        ids.region_id("tonatsoyts", 520, HEX.upper())


@pytest.mark.parametrize(
    "bad",
    [
        f"520/{HEX}", f"p520/{HEX[:15]}", f"p520/{HEX.upper()}", f"P520/{HEX}",
        f"CH:p520/{HEX}", f"p520/{HEX}x", f" p520/{HEX}", "p520.013", None, 520,
        f"p0520/{HEX}", f"p0/{HEX}", f"ch:p007/{HEX}",
    ],
)
def test_a_malformed_region_is_refused(bad) -> None:
    with pytest.raises(ValueError, match="is not"):
        ids.parse_region(bad)
    assert not ids.is_region(bad)


@pytest.mark.parametrize(
    "bad",
    ["p520", "520.013", "p520.", "p520.013 ", f"p520/{HEX}", None,
     "p0520.013", "p0.001", "p520.13", "p520.1", "ch:p07.001"],
)
def test_a_malformed_line_id_is_refused(bad) -> None:
    with pytest.raises(ValueError, match="is not"):
        ids.parse_line(bad)
    assert not ids.is_line(bad)


def test_an_unknown_prefix_or_book_is_refused() -> None:
    with pytest.raises(ValueError, match="no book has the id prefix 'zz'"):
        ids.parse_region(f"zz:p1/{HEX}")
    with pytest.raises(ValueError, match="no book has the id prefix 'zz'"):
        ids.parse_line("zz:p1.001")
    with pytest.raises(ValueError, match="no id prefix for book 'nope'"):
        ids.line_id("nope", 1, 1)
    assert ids.book_of_prefix("") == "tonatsoyts" and ids.prefix_of("chashots") == "ch"


def test_line_ids_are_found_in_prose() -> None:
    text = (
        "p520.013 and ch:p101.035, (p453.001); zz:p101.036, note:p102.002, Ch:p103.003 and "
        "xp522.003, p523.0044, p524.05, p0526.001 and p525/0123; "
        '{"line_id":"p127.004"}'
    )
    # after a word that is no book's prefix, the id is read bare: never dropped (pages off
    # the Տօնացոյց here, so this file publishes none of its lines)
    assert ids.find_line_ids(text) == ["p520.013", "ch:p101.035", "p453.001", "p101.036",
                                       "p102.002", "p103.003", "p127.004"]


def test_the_sql_check_matches_the_parser() -> None:
    sql = re.compile(ids.REGION_SQL)
    for good in (f"p520/{HEX}", f"ch:p101/{HEX}"):
        assert sql.search(good) and ids.is_region(good)
    for bad in (f"520/{HEX}", f"CH:p520/{HEX}", f"p520/{HEX.upper()}", f"p0520/{HEX}"):
        assert not sql.search(bad) and not ids.is_region(bad)
    # the SQL check is the shape alone: a prefix no book has is refused by the region's
    # key to the book table (labeler schema.sql, "the book table"), the parser by the registry
    assert sql.search(f"zz:p520/{HEX}") and not ids.is_region(f"zz:p520/{HEX}")


@pytest.mark.parametrize(
    "own_id, book, shared",
    [
        (f"p101/{HEX}", "chashots", f"ch:p101/{HEX}"),
        ("p101.035", "chashots", "ch:p101.035"),
        (f"p520/{HEX}", "tonatsoyts", f"p520/{HEX}"),
        ("p520.013", "tonatsoyts", "p520.013"),
    ],
)
def test_a_books_own_ids_take_its_prefix_and_give_it_back(own_id, book, shared) -> None:
    """The private transcriptions and the layout write a book's ids unprefixed: ``in_book``
    gives them the book's prefix, ``own`` takes it off; the Տօնացոյց's are the same."""
    assert ids.in_book(own_id, book) == shared
    assert ids.own(shared) == (book, own_id)


@pytest.mark.parametrize("bad", [f"ch:p101/{HEX}", "ch:p101.035", "p101", "x", None])
def test_in_book_refuses_a_prefixed_or_malformed_id(bad) -> None:
    with pytest.raises(ValueError):
        ids.in_book(bad, "chashots")
