"""Shared fixtures."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

import pytest

import books
from dev.line_review import layout
from dev.ocr_eval.typed import Typed


# A test of one book's data: ``@pytest.mark.needs_book("chashots")`` skips with "<id>'s
# data isn't here (<root>)" when the book's registry root doesn't exist (no grabar-books
# clone, a sparse checkout without the book, a book being prepared without the private
# clone, a research root not made yet). ``GRABAR_REQUIRE_BOOKS=1`` fails it instead, for
# every book but a ``research`` one, for the run before a data PR (MR-9,
# docs/backlog/multi_book_repo.md, "Tests that read book data"). The registry is the
# checkout's, or ``GRABAR_BOOKS_REGISTRY``'s, as the catalogue reads it.
REQUIRE_BOOKS = "GRABAR_REQUIRE_BOOKS"


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "needs_book(id): skip (or with GRABAR_REQUIRE_BOOKS=1, fail) when the "
        "book's data root isn't there")


def needs_book(book_id: str, env=os.environ) -> tuple[str, str] | None:
    """``("skip" | "fail", reason)`` when ``book_id``'s root isn't there, else None."""
    path = Path(env.get("GRABAR_BOOKS_REGISTRY") or books.REGISTRY)
    root = books.registry(path)[book_id].root
    if root.exists():
        return None
    reason = f"{book_id}'s data isn't here ({root})"
    status = tomllib.loads(path.read_text(encoding="utf-8"))[book_id].get("status")
    if env.get(REQUIRE_BOOKS) == "1" and status != "research":
        return "fail", f"{reason}, and {REQUIRE_BOOKS}=1"
    return "skip", reason


def pytest_runtest_setup(item):
    for mark in item.iter_markers("needs_book"):
        if missing := needs_book(*mark.args):
            (pytest.fail if missing[0] == "fail" else pytest.skip)(missing[1])


@pytest.fixture(autouse=True)
def _region_store(tmp_path_factory, monkeypatch):
    """No test writes the committed region store (data/regions/): verifying a page adds
    its regions there (storage.write_verified)."""
    monkeypatch.setattr(layout, "REGIONS_DIR", tmp_path_factory.mktemp("regions"))


@pytest.fixture
def typed() -> Typed:
    """Four typed ceiling lines for the ocr_eval measurement tests."""
    # 2 agree lines (book: 60 lines), 2 disagree (book: 40): weights .3 and .2 each
    refs = {"a1": ("agree", "Ա"), "a2": ("agree", "Բ"), "d1": ("disagree", "Գ"),
            "d2": ("disagree", "Դ")}
    return Typed.from_sample(refs, {"agree": 60, "disagree": 40})


@pytest.fixture
def test_layout(tmp_path, monkeypatch):
    """``make(*ids) -> {line id: region}``: a layout of those lines in a temp dir (each
    page's lines in the order given, 50 px apart), set as the layout every lookup reads
    (``layout.LAYOUT_DIR``), so no test resolves a line through the committed one."""
    root = tmp_path / "layout"
    root.mkdir()
    monkeypatch.setattr(layout, "LAYOUT_DIR", root)
    pages: dict[int, list] = {}

    def make(*ids: str, shift: int = 0) -> dict[str, str]:
        for lid in ids:
            page = layout.page_of(lid)
            y = 100 + 50 * int(lid.split(".")[1]) + shift
            b = [[100.0, float(y)], [900.0, float(y)], [900.0, y + 40.0], [100.0, y + 40.0]]
            lines = [ln for ln in pages.setdefault(page, []) if ln["id"] != lid]
            pages[page] = lines + [{"id": lid, "region": layout.region_id(page, b), "boundary": b}]
            (root / f"page_{page}.json").write_text(json.dumps({"page": page, "lines": pages[page]}))
        return {ln["id"]: ln["region"] for ls in pages.values() for ln in ls}

    return make
