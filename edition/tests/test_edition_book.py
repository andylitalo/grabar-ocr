"""The whole book: the committed machine draft, layout and sections build an edition
(``build`` refuses one that breaks the invariants: Phase 13, "Gate"), and its characters
resolve to their lines."""

from __future__ import annotations

from pathlib import Path

import pytest

from edition import build, layout, release, segments, sources, units

ROOT = Path(__file__).resolve().parents[2]
DRAFT = ROOT / "corpus" / "book.grabar.draft.md"
CERTAINTY = ROOT / "corpus" / "book.grabar.draft.certainty.json"


@pytest.fixture(scope="module")
def edition() -> build.Edition:
    if not DRAFT.exists():
        pytest.skip("no machine draft in this checkout")
    source = sources.default(sources.load(ROOT / "data" / "edition" / "sources.json"))
    lay = layout.load(ROOT / "data" / "verified_lines", source["layout"])
    unit_list, members = units.load(ROOT / "data" / "sections" / "sections.csv", lay.book_order())
    rel = release.from_draft_book(DRAFT, CERTAINTY, source["layout"])
    return build.build("reading-0", source, lay, rel, unit_list, members)


def test_every_line_of_the_draft_is_read_once(edition):
    read = [lid for r in edition.readings.values() for lid in r.lines]
    assert len(read) == len(set(read)) == len(edition.release.lines) == 14127


def test_only_the_paschal_table_is_left_without_text(edition):
    (unit, lids), = edition.without_text.items()
    assert unit == "p640/0ed48f1f7f1f7b1c"
    assert {lid.split(".")[0] for lid in lids} == {"p641"} and len(lids) == 582


def test_a_sample_of_characters_resolves_to_its_line(edition):
    text_of = edition.release.text
    for r in edition.readings.values():
        for i in range(0, len(r.text), 997):
            s = segments.resolve(r, i)
            if s.op == "copy":
                assert text_of(s.line_id)[s.l_start + i - s.r_start] == r.text[i]
            assert edition.box(s.line_id).boundary


def test_a_season_heading_is_a_title_and_names_its_section(edition):
    lines = edition.layout.lines
    assert (lines["p457.001"].kind, lines["p457.002"].kind) == ("title", "title")
    (unit,) = [u for u, r in edition.readings.items() if "p457.001" in r.lines]
    text = edition.release.text
    assert edition.title(unit) == f"{text('p457.001')} {text('p457.002')}"


def test_the_layouts_deleted_lines_give_no_lineage(edition):
    assert {o for o, s in edition.layout.retired.items() if not s} >= {"p463.042", "p474.091", "p557.002"}


def test_every_line_end_hyphen_joins_and_the_rest_break(edition):
    """Step 3 on the draft: each of the 14,080 line ends within a unit (14,127 lines
    less the 47 that end a reading) is a join, a space or a paragraph break."""
    ops = {}
    for r in edition.readings.values():
        for s in r.segments:
            ops[s.op] = ops.get(s.op, 0) + 1
    assert len(edition.readings) == 47
    assert (ops["join"], ops["break"]) == (3551, 10529)
    assert sum(edition.paragraphs.values()) == 3344
    assert edition.paragraphs["para:short"] == 3049
    assert not any(p.at_end for p in edition.join_plans.values())
