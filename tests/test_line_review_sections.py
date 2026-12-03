"""
Line -> section assignment (docs/backlog/book_structure.md, "Assigning lines to sections"):
the walk in reading order, the openings (named pages, taregir marks by geometry, Vol I
seasons from their verse page), the refusals, the Vol II check against the index, and the
committed map being current.
"""

from __future__ import annotations

import json

import pytest

from dev.line_review import sections as sec
from dev.line_review import storage


def line(page: int, n: int, box: tuple[int, int, int, int]) -> dict:
    return {"id": f"p{page}.{n:03d}", "order": n, "region": f"p{page}/{n:016x}",
            "bbox": list(box)}


def column(page: int, start: int, x0: int, x1: int, ys: list[int]) -> list[dict]:
    return [line(page, start + i, (x0, y, x1, y + 40)) for i, y in enumerate(ys)]


@pytest.fixture
def book(tmp_path, monkeypatch):
    """A small book: front matter p.453, verse p.455, season heading p.456, preface p.553,
    Ա on p.557 (under a page-top heading), Բ mid-page on p.558 under two columns."""
    monkeypatch.setattr(storage, "VERIFIED_DIR", tmp_path)
    monkeypatch.setattr(sec, "NAMED", (("front", 453), ("preface", 553)))
    pages = {
        453: {"lines": column(453, 1, 100, 900, [100, 200])},
        454: {"lines": []},
        455: {"lines": column(455, 1, 300, 700, [2000, 2050])},
        456: {"lines": column(456, 1, 100, 900, [100, 200, 300, 400]),
              "section_heads": ["p456.001", "p456.002"]},
        553: {"lines": column(553, 1, 100, 900, [100, 200])},
        557: {"lines": column(557, 1, 300, 1500, [100, 500, 600]),
              "section_titles": [{"letter": "Ա", "box": [900, 200, 1000, 400]}]},
        558: {"lines": column(558, 1, 100, 900, [100, 200]) + column(558, 3, 1000, 1900,
                                                                       [100, 200])
              + column(558, 5, 300, 1500, [700, 800]),
              "section_titles": [{"letter": "Բ", "box": [900, 400, 1000, 600]}]},
    }
    for page, rec in pages.items():
        rec["page"] = page
        (tmp_path / f"page_{page}.json").write_text(json.dumps(rec))
    return tmp_path


def records(pages=(453, 454, 455, 456, 553, 557, 558)) -> dict[int, dict]:
    return {p: json.loads(storage.verified_path(p).read_text()) for p in pages}


def rewrite(page: int, **fields) -> None:
    path = storage.verified_path(page)
    rec = json.loads(path.read_text())
    rec.update(fields)
    path.write_text(json.dumps(rec))


def test_walk_assigns_every_line_once(book):
    recs = records()
    got = sec.assign(recs)
    assert [(s.opening.key, s.opening.opened_by, s.lines[0].id, s.lines[-1].id)
            for s in got] == [
        ("front", "named", "p453.001", "p453.002"),
        ("", "season", "p455.001", "p456.004"),  # opens at the verse, not the heading
        ("preface", "named", "p553.001", "p553.002"),
        ("Ա", "taregir", "p557.001", "p558.004"),  # page top; Բ takes the lines below
        ("Բ", "taregir", "p558.005", "p558.006"),
    ]
    assert sec.coverage_problems(recs, got) == []
    assert sec.line_sections(got)["p558.004"] == ("II", "p557/" + f"{1:016x}")
    assert sec.to_csv(got).splitlines()[0] == ",".join(sec.FIELDS)


def test_a_letter_opens_below_its_mark(book, monkeypatch):
    monkeypatch.setattr(sec, "OPENS_AT_PAGE_TOP", set())
    got = sec.assign(records())
    assert [s.lines[0].id for s in got if s.opening.opened_by == "taregir"] == [
        "p557.002", "p558.005"]
    assert got[2].lines[-1].id == "p557.001"  # the preface takes the line above Ա


def test_a_line_straddling_the_mark_is_refused(book):
    rec = records()[558]
    rec["lines"][1]["bbox"] = [100, 300, 900, 450]  # reaches into the mark, read before it
    rewrite(558, lines=rec["lines"])
    with pytest.raises(sec.SectionError, match="straddles"):
        sec.assign(records())


def test_a_verse_page_with_too_many_lines_is_refused(book):
    rewrite(455, lines=column(455, 1, 300, 700, [2000, 2050, 2100, 2150, 2200]))
    with pytest.raises(sec.SectionError, match="verse page"):
        sec.assign(records())


def test_a_heading_below_other_lines_is_refused(book):
    rewrite(456, section_heads=["p456.002"])
    with pytest.raises(sec.SectionError, match="first line"):
        sec.assign(records())


def test_a_letter_mark_outside_vol_two_is_refused(book):
    rewrite(456, section_titles=[{"letter": "Գ", "box": [0, 0, 10, 10]}])
    with pytest.raises(sec.SectionError, match="outside"):
        sec.assign(records())


def test_a_line_before_the_first_opening_is_refused(book, monkeypatch):
    monkeypatch.setattr(sec, "NAMED", (("preface", 553),))
    with pytest.raises(sec.SectionError, match="before the first section"):
        sec.assign(records())


def test_vol_two_check_against_the_index(book, monkeypatch):
    monkeypatch.setattr(sec, "VOL_II_LAST_PAGE", 558)
    got = sec.assign(records())
    ok = [{"taregir": "Ա", "page": "557"}, {"taregir": "Բ", "page": "558"}]
    assert sec.vol_two_problems(got, ok) == []
    wrong_page = [{"taregir": "Ա", "page": "557"}, {"taregir": "Բ", "page": "559"}]
    assert sec.vol_two_problems(got, wrong_page) == [
        "Բ: section opens on p.558, index gives p.559"]
    missing = ok + [{"taregir": "Գ", "page": "560"}]
    assert sec.vol_two_problems(got, missing)[0].startswith("letters differ")


def test_committed_map_is_current():
    """data/sections/sections.csv is the walk of data/verified_lines; a re-verified page
    that moves a section's first line needs ``--write`` and a look at the diff."""
    assert sec.MAP_PATH.read_text(encoding="utf-8") == sec.to_csv(sec.assign(sec.load_pages()))


def test_a_page_top_letter_needs_exactly_one_line_above_its_mark(book):
    rec = records()[557]
    rec["lines"].insert(1, line(557, 9, (300, 150, 1500, 190)))
    rec["lines"][1]["order"] = 2
    for ln in rec["lines"][2:]:
        ln["order"] += 1
    rewrite(557, lines=rec["lines"])
    with pytest.raises(sec.SectionError, match="2 lines are above it"):
        sec.assign(records())


def test_headings_stored_out_of_order_are_accepted(book):
    rewrite(456, section_heads=["p456.002", "p456.001"])
    assert sec.assign(records())[1].lines[0].id == "p455.001"


def test_a_heading_with_no_verse_page_is_refused(book, monkeypatch):
    monkeypatch.setattr(sec, "NAMED", (("preface", 553),))
    for page in (453, 455):
        rewrite(page, lines=[])
    with pytest.raises(sec.SectionError, match="no verse page"):
        sec.assign(records())


def test_a_line_opening_two_sections_is_refused(book, monkeypatch):
    monkeypatch.setattr(sec, "NAMED", (("front", 453), ("preface", 553), ("again", 553)))
    with pytest.raises(sec.SectionError, match="opens both"):
        sec.assign(records())


def test_a_section_running_into_another_volume_is_refused(book, monkeypatch):
    monkeypatch.setattr(sec, "VOLUMES", (("I", range(453, 552)), ("II", range(552, 558)),
                                         ("back_matter", range(558, 644))))
    with pytest.raises(sec.SectionError, match="runs onto p558.001"):
        sec.assign(records())
