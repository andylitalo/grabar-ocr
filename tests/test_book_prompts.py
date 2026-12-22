"""A book's own corrector prompts (books/<id>.py, ``corrector_prompts``) and the page cutter."""

from __future__ import annotations

import hashlib
import types

import fitz
import pytest

import books
from data_prep import cut_book_pages
from dev.ocr_eval import correct

BASE = {"SYSTEM": correct.SYSTEM, "LINE_IMAGES": correct.LINE_IMAGES,
        "ALL_LINE_IMAGES": correct.ALL_LINE_IMAGES}
# The prompts' sha256 as the Ճաշոց pilot and its book-wide run sent them (2026-12-21 → 22),
# built then by a copy of correct.py patched by setup_root.py. A run's settings record the
# prompt's text: a change here would no longer match the run's settings.
CHASHOTS_SHA256 = {
    "jv3": ("e6e89c6cc1752193981198e1cf2e44714a0b5aa14c8fa9526b178ecc98dc9260", None),
    "jv4": ("8158a765e2c64b616a289aae330bdff1117413c06b8d0131db6cd24c7f06ee3a", ("line", False)),
    "jv4-all": ("934a732991932b5c060786778f3681aa49fb0c6fac9262385ca03234329e243e", ("line", True)),
    "jv5": ("03712f217d2c2ad8c5df0239c0a69ae16672fdc9bfe4bd30d6244f52a9eb7550", ("line", False)),
}


def test_the_chashots_prompts_are_the_ones_its_run_sent():
    prompts = books.rules(books.registry()["chashots"]).corrector_prompts(BASE)
    got = {k: (hashlib.sha256(t.encode()).hexdigest(), img) for k, (t, img) in prompts.items()}
    assert got == CHASHOTS_SHA256


def test_the_tonatsoyts_adds_none_and_keeps_its_own():
    assert books.rules(books.registry()["tonatsoyts"]).corrector_prompts(BASE) == {}
    assert set(correct.PROMPTS) == {"v2", "v3", "v4", "v5", "v4-all", "image-only"}


def test_a_book_prompt_is_added_with_its_images(monkeypatch):
    rule = types.SimpleNamespace(corrector_prompts=lambda base: {"xv1": ("x", ("line", True))})
    monkeypatch.setattr(correct, "PROMPTS", dict(correct.PROMPTS))
    monkeypatch.setattr(correct, "WITH_IMAGES", dict(correct.WITH_IMAGES))
    monkeypatch.setattr(books, "rules", lambda book=None: rule)
    correct._add_book_prompts()
    assert correct.PROMPTS["xv1"] == "x" and correct.WITH_IMAGES["xv1"] == ("line", True)


def test_a_book_cannot_redefine_a_shared_prompt(monkeypatch):
    rule = types.SimpleNamespace(corrector_prompts=lambda base: {"v4": ("x", None)})
    monkeypatch.setattr(correct, "PROMPTS", dict(correct.PROMPTS))
    monkeypatch.setattr(books, "rules", lambda book=None: rule)
    with pytest.raises(ValueError, match="'v4' is a shared one"):
        correct._add_book_prompts()


def test_the_chashots_prompts_refuse_a_changed_base():
    rule = books.rules(books.registry()["chashots"])
    with pytest.raises(ValueError, match="Tonatsuyts changed"):
        rule.corrector_prompts({**BASE, "SYSTEM": "another description"})


def _pdf(path, n):
    doc = fitz.open()
    for i in range(n):
        doc.new_page().insert_text((72, 72), f"page {i + 1}")
    doc.save(path)


def test_pages_are_cut_under_the_chosen_book(tmp_path, monkeypatch):
    _pdf(tmp_path / "book.pdf", 4)
    root = tmp_path / "root"
    monkeypatch.setenv("GRABAR_BOOK", "chashots")
    monkeypatch.setenv("GRABAR_BOOK_ROOT", str(root))
    cut_book_pages.main(["--pdf", str(tmp_path / "book.pdf"), "--pages", "2-3"])
    out = root / "data" / "pages"
    assert sorted(p.name for p in out.iterdir()) == ["2.pdf", "3.pdf"]
    assert "page 3" in fitz.open(out / "3.pdf")[0].get_text()
    (out / "3.pdf").write_bytes(b"kept")  # a page already cut is left as it is
    assert cut_book_pages.cut(tmp_path / "book.pdf", [3, 4], out) == 1
    assert (out / "3.pdf").read_bytes() == b"kept"
    with pytest.raises(SystemExit, match="has 4 pages"):
        cut_book_pages.cut(tmp_path / "book.pdf", [5], out)
    (out / "4.pdf.tmp").write_bytes(b"half")  # an interrupted write is not a page cut
    (out / "4.pdf").unlink()
    assert cut_book_pages.cut(tmp_path / "book.pdf", [4], out) == 1
    assert "page 4" in fitz.open(out / "4.pdf")[0].get_text()


def test_page_specs():
    assert cut_book_pages.parse_pages("7,9") == [7, 9]
    assert cut_book_pages.parse_pages("7-9,12") == [7, 8, 9, 12]
    for bad in ("9-7", "", "7-x"):
        with pytest.raises(SystemExit):
            cut_book_pages.parse_pages(bad)
