"""The book registry as grabar_shared.catalogue reads it (docs/backlog/book_catalogue.md):
the real registry passes its own checks, and each check refuses what it is for."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from grabar_shared import catalogue

REGISTRY = catalogue.CHECKOUT_REGISTRY
pytestmark = pytest.mark.skipif(not REGISTRY.is_file(), reason="no checkout registry")


def test_the_registry_passes_its_checks() -> None:
    found = catalogue.load(REGISTRY)
    assert list(found)[0] == catalogue.DEFAULT_BOOK
    assert found[catalogue.DEFAULT_BOOK].prefix == ""
    for b in found.values():
        assert b.pages[0] <= b.pages[1] and b.description and b.title_en


def test_the_books_in_the_labeler_today_stay_live() -> None:
    """Both books served on 2026-12-24 are live, with their licences cleared
    (maintainer, 2026-12-24): the status gate must not hide either."""
    found = catalogue.load(REGISTRY)
    for book in ("tonatsoyts", "chashots"):
        assert found[book].status == catalogue.LIVE
        assert found[book].licence.state == "cleared" and found[book].licence.basis
    assert found["chashots"].prefix == "ch"  # the live database's ids (ch:p101/…)


def test_the_registry_is_found_from_the_environment(tmp_path: Path, monkeypatch) -> None:
    moved = tmp_path / "books.toml"
    moved.write_text(REGISTRY.read_text(encoding="utf-8").replace(
        'status = "live"', 'status = "loaded"', 1), encoding="utf-8")
    monkeypatch.setenv(catalogue.ENV, str(moved))
    assert catalogue.registry_path() == moved
    assert catalogue.book(catalogue.DEFAULT_BOOK).status == catalogue.LOADED
    monkeypatch.setenv(catalogue.ENV, str(tmp_path / "none.toml"))
    with pytest.raises(catalogue.RegistryError, match=catalogue.ENV):
        catalogue.books()


def test_an_unknown_book_is_refused() -> None:
    with pytest.raises(catalogue.UnknownBook, match="nope"):
        catalogue.book("nope")


def test_the_statuses_shown() -> None:
    assert catalogue.shown(admin=False) == (catalogue.LIVE,)
    assert set(catalogue.shown(admin=True)) == {catalogue.LOADED, catalogue.LIVE}


THIRD = """
[third]
title = "Ժամագիրք"
title_en = "Book of Hours"
description = "A third book, for the tests."
prefix = "zz"
root = "../grabar-third"
layout = "third-2026"
status = "research"
language = "Classical Armenian (Grabar)"
script = "Bolorgir, small"
pages = [10, 20]

[third.edition]
place = "Jerusalem"
year = 1915

[third.scan]
pdf = "third.pdf"

[third.licence]
state = "pending"
terms = "CC BY-NC 4.0"
basis = "not decided"
"""


def _with(tmp_path: Path, extra: str, old: str = "", new: str = "") -> Path:
    text = REGISTRY.read_text(encoding="utf-8") + extra
    path = tmp_path / "books.toml"
    path.write_text(text.replace(old, new) if old else text, encoding="utf-8")
    return path


def test_a_third_book_is_one_entry(tmp_path: Path) -> None:
    found = catalogue.load(_with(tmp_path, THIRD))
    assert list(found)[-1] == "third" and found["third"].prefix == "zz"
    assert found["third"].edition.press is None and found["third"].parts == ()


@pytest.mark.parametrize(
    ("old", "new", "match"),
    [
        ('prefix = "zz"', 'prefix = "ch"', "share the id prefix 'ch'"),
        ('prefix = "zz"', 'prefix = ""', "share the id prefix ''"),
        ('prefix = "zz"', 'prefix = "Z1"', "lowercase letters only"),
        ('status = "research"\nlanguage', 'status = "open"\nlanguage', "one of research"),
        ('status = "research"\nlanguage', 'status = "live"\nlanguage',
         "live, but its licence is pending"),
        ('state = "pending"', 'state = "maybe"', "licence.state 'maybe'"),
        ('pages = [10, 20]', 'pages = [20, 10]', "pages: \\[first, last\\]"),
        ('pages = [10, 20]', 'pages = [10, 20]\nparts = [[10, 15, "A"], [15, 20, "B"]]',
         "out of order"),
        ('pages = [10, 20]', 'pages = [10, 20]\nparts = [[10, 25, "A"]]', "outside pages"),
        ('pages = [10, 20]', 'pages = [10, 20]\nshelf = "x"', "unknown field shelf"),
        ('script = "Bolorgir, small"\n', "", "third: no script"),
        ('year = 1915\n\n[third.scan]', 'year = "1915"\n\n[third.scan]', "edition.year: not a int"),
        ('description = "A third book, for the tests."', 'description = "' + "x" * 301 + '"',
         "over 300 characters"),
        ("[third]", "[Third]", "book id 'Third'"),
    ],
)
def test_an_entry_breaking_a_rule_is_refused(
    tmp_path: Path, old: str, new: str, match: str
) -> None:
    with pytest.raises(catalogue.RegistryError, match=match):
        catalogue.load(_with(tmp_path, THIRD, old, new))


def test_the_tonatsoyts_alone_has_no_prefix(tmp_path: Path) -> None:
    path = tmp_path / "books.toml"
    path.write_text(re.sub(r'(\[tonatsoyts\][^\[]*?)prefix = ""', r'\1prefix = "to"',
                           REGISTRY.read_text(encoding="utf-8"), count=1), encoding="utf-8")
    with pytest.raises(catalogue.RegistryError, match="alone has the empty id prefix"):
        catalogue.load(path)
