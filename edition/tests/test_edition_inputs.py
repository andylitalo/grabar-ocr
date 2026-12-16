"""The edition's inputs: sources, layout, releases and units."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import edition_fixtures as fx
from edition import layout, release, sources, units


def test_sources_have_one_default_and_bare_ids_are_its(tmp_path):
    srcs = sources.load(fx.write_sources(tmp_path))
    assert sources.default(srcs)["source_id"] == "J1915"
    assert sources.split("p458.003", srcs) == ("J1915", "p458.003")
    assert sources.split("J1915:p458.003", srcs) == ("J1915", "p458.003")
    assert sources.qualify("J1915", "p458.003") == "J1915:p458.003"
    with pytest.raises(sources.SourceError):
        sources.split("X1868:p1.001", srcs)


def test_sources_refuse_two_defaults_or_a_missing_field(tmp_path):
    p = fx.write_sources(tmp_path)
    doc = json.loads(p.read_text())
    doc["sources"].append({**doc["sources"][0], "source_id": "J1868"})
    p.write_text(json.dumps(doc))
    with pytest.raises(sources.SourceError, match="exactly one"):
        sources.load(p)
    doc["sources"] = [{**doc["sources"][0], "credit": ""}]
    p.write_text(json.dumps(doc))
    with pytest.raises(sources.SourceError, match="credit"):
        sources.load(p)


def test_the_committed_sources_file_loads():
    root = Path(__file__).resolve().parents[2]
    srcs = sources.load(root / "data" / "edition" / "sources.json")
    assert sources.default(srcs)["layout"] == "review-2026"


def test_the_layout_is_in_book_order_with_render_sizes(tmp_path):
    lay = layout.load(fx.write_layout(tmp_path), "review-2026")
    assert lay.book_order()[:4] == ["p10.001", "p10.002", "p10.003", "p11.001"]
    assert lay.pages[10].printed == "6" and lay.pages[12].printed is None
    assert (lay.pages[10].render_w, lay.pages[10].render_h) == (600, 900)
    assert lay.lines["p11.002"].region == f"p11/{2:016x}"
    assert lay.lines["p11.002"].bbox == (10.0, 200, 500.0, 240.5)


def test_an_export_and_the_draft_book_read_the_same(tmp_path):
    a = release.from_export(fx.write_export(tmp_path))
    book, cert = fx.write_draft_book(tmp_path)
    b = release.from_draft_book(book, cert, "review-2026")
    assert a.lines == b.lines
    assert "p10.099" not in a.lines  # the retired region
    assert (a.release_id, a.kind, a.layout_id) == ("machine-draft-1", "draft", "review-2026")


def test_an_export_from_another_release_or_a_dev_run_is_refused(tmp_path):
    d = fx.write_export(tmp_path)
    f = d / "page_11.jsonl"
    rows = [json.loads(r) for r in f.read_text().splitlines()]
    rows[0]["release"] = {**fx.RELEASE, "name": "other"}
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(release.ReleaseError, match="another export"):
        release.from_export(d)
    rows[0]["release"] = fx.RELEASE
    rows[0]["dev"] = True
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(release.ReleaseError, match="dev export"):
        release.from_export(d)


def test_an_invalid_line_is_refused(tmp_path):
    with pytest.raises(release.ReleaseError, match="invalid"):
        release.from_export(fx.write_export(tmp_path, status="invalid"))


def test_a_draft_book_must_match_its_certainty(tmp_path):
    book, cert = fx.write_draft_book(tmp_path)
    c = json.loads(cert.read_text())
    c["book"]["lines"] += 1
    cert.write_text(json.dumps(c))
    with pytest.raises(release.ReleaseError, match="lines"):
        release.from_draft_book(book, cert, "review-2026")
    c["book"]["lines"] -= 1
    c["release"] = {**fx.RELEASE, "name": "machine-draft-2"}
    cert.write_text(json.dumps(c))
    with pytest.raises(release.ReleaseError, match="machine-draft-2"):
        release.from_draft_book(book, cert, "review-2026")


def test_sections_cut_the_book_into_runs_under_their_volumes(tmp_path):
    lay = layout.load(fx.write_layout(tmp_path), "review-2026")
    unit_list, members = units.load(fx.write_sections(tmp_path), lay.book_order())
    assert [(u.unit_id, u.parent_id, u.kind) for u in unit_list] == [
        ("vol1", None, "volume"),
        ("p10/aaaaaaaaaaaaaaaa", "vol1", "section"),
        ("p10/bbbbbbbbbbbbbbbb", "vol1", "section"),
        ("back", None, "volume"),
        ("p12/cccccccccccccccc", "back", "section"),
    ]
    assert members["p10/bbbbbbbbbbbbbbbb"] == ["p10.003", "p11.001", "p11.002"]
    assert units.file_name("p10/aaaaaaaaaaaaaaaa") == "p10-aaaaaaaaaaaaaaaa"


@pytest.mark.parametrize(
    "edit, message",
    [
        (lambda rows: rows[:-1], "no section holds"),
        (lambda rows: rows[:2] + rows[3:], "leave out or overlap at p10.003"),
        (lambda rows: [rows[0], rows[2].replace("p10.003", "p10.002"), rows[3]], "overlap"),
        (lambda rows: [rows[0], rows[1].rsplit(",", 1)[0] + ",5", *rows[2:]], "lines, the file"),
        (lambda rows: [rows[0], rows[1].replace(",I,", ",III,"), *rows[2:]], "unknown volume"),
    ],
)
def test_sections_that_leave_out_or_overlap_lines_are_refused(tmp_path, edit, message):
    lay = layout.load(fx.write_layout(tmp_path), "review-2026")
    p = fx.write_sections(tmp_path)
    rows = p.read_text().splitlines()
    p.write_text("\n".join(edit(rows)) + "\n")
    with pytest.raises(units.UnitError, match=message):
        units.load(p, lay.book_order())
