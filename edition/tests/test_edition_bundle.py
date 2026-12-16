"""Building an edition and writing its bundle (edition.build, edition.bundle, the CLI)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import edition_fixtures as fx
from edition import __main__ as cli
from edition import build, layout, release, sources, units


def _inputs(tmp_path: Path):
    srcs = sources.load(fx.write_sources(tmp_path))
    lay = layout.load(fx.write_layout(tmp_path), "review-2026")
    unit_list, members = units.load(fx.write_sections(tmp_path), lay.book_order())
    rel = release.from_export(fx.write_export(tmp_path))
    return sources.default(srcs), lay, rel, unit_list, members


def _run(tmp_path: Path, out: Path) -> None:
    """The CLI on the fixture book (its inputs written on the first run)."""
    book, cert = tmp_path / "book.md", tmp_path / "certainty.json"
    if not book.exists():
        fx.write_draft_book(tmp_path)
        fx.write_layout(tmp_path)
        fx.write_sections(tmp_path)
        fx.write_sources(tmp_path)
    cli.main([
        "build", str(out), "--edition", "reading-0", "--draft-book", str(book),
        "--certainty", str(cert), "--layout-dir", str(tmp_path / "verified_lines"),
        "--sections", str(tmp_path / "sections.csv"), "--sources", str(tmp_path / "sources.json"),
    ])


def _jsonl(path: Path) -> tuple[dict, list[dict]]:
    rows = [json.loads(r) for r in path.read_text(encoding="utf-8").splitlines()]
    return rows[0], rows[1:]


def test_a_section_reads_across_its_pages_and_the_release_lacks_none(tmp_path):
    ed = build.build("reading-0", *_inputs(tmp_path))
    r = ed.readings["p10/bbbbbbbbbbbbbbbb"]
    assert r.text == "մոս ԻԸ․ կցորդ Մեսե․ Աստուածածնի Կիր․ ԲԿ․ Չորրորդ։"
    assert ed.without_text == {"p12/cccccccccccccccc": ["p12.001", "p12.002"]}
    assert "p12/cccccccccccccccc" not in ed.readings


def test_a_release_on_another_layout_or_with_unknown_lines_is_refused(tmp_path):
    source, lay, rel, unit_list, members = _inputs(tmp_path)
    with pytest.raises(build.BuildError, match="layout"):
        build.build("e", source, lay, rel.__class__(**{**rel.__dict__, "layout_id": "kraken-1"}),
                    unit_list, members)
    lines = {**rel.lines, "p99.001": rel.lines["p10.001"]}
    with pytest.raises(build.BuildError, match="not in the layout"):
        build.build("e", source, lay, rel.__class__(**{**rel.__dict__, "lines": lines}),
                    unit_list, members)


def test_the_bundle_holds_the_tables_and_the_reader_files(tmp_path):
    out = tmp_path / "out"
    _run(tmp_path, out)
    header, segs = _jsonl(out / "tables" / "segment.jsonl")
    assert header == {"format": "grabar-edition table", "table": "segment", "version": 1,
                      "edition": "reading-0", "rows": len(segs)}
    assert {s["op"] for s in segs} == {"copy", "break"}
    _, regions = _jsonl(out / "tables" / "region.jsonl")
    assert len(regions) == 7 and regions[0]["boundary"][0] == [10.0, 100]
    _, edition = _jsonl(out / "tables" / "edition.jsonl")
    assert edition[0]["base_release"] == "machine-draft-1"
    assert set(edition[0]["inputs"]) == {"release", "layout", "sections", "sources"}

    base = out / "reader" / "v" / "reading-0"
    index = json.loads((base / "index.json").read_text())
    assert index["source"]["license"] == "CC BY-NC 4.0"
    assert [u["id"] for u in index["units"]][:2] == ["vol1", "p10/aaaaaaaaaaaaaaaa"]
    table = next(u for u in index["units"] if u["id"] == "p12/cccccccccccccccc")
    assert table["file"] is None and table["lines"] == 0
    assert not (base / "pages" / "12.json").exists()  # no line of it is shown

    rep = json.loads((out / "report.json").read_text())
    assert rep["lines_read"] == 5 and rep["segments"]["break"] == 3


def test_every_reader_character_opens_a_boxed_line_on_its_page(tmp_path):
    """What a click does in the reader: character -> segment -> line -> page -> box."""
    out = tmp_path / "out"
    _run(tmp_path, out)
    base = out / "reader" / "v" / "reading-0"
    index = json.loads((base / "index.json").read_text())
    for u in index["units"]:
        if not u.get("file"):
            continue
        unit = json.loads((base / u["file"]).read_text())
        text, lines = unit["text"], unit["lines"]
        at = 0
        for r0, r1, op, li, l0, l1, *_ in unit["segments"]:
            assert r0 == at
            at = r1
            lid, page, line_text = lines[li]
            boxed = json.loads((base / "pages" / f"{page}.json").read_text())["lines"][lid]
            assert boxed["bbox"] and boxed["boundary"]
            if op == "copy":
                assert text[r0:r1] == line_text[l0:l1]
        assert at == len(text)


def test_a_build_never_writes_into_a_used_folder(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "old").write_text("keep me")
    with pytest.raises(SystemExit, match="not empty"):
        _run(tmp_path, out)
    assert (out / "old").read_text() == "keep me"


def test_two_builds_of_the_same_inputs_are_the_same(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _run(tmp_path, a)
    _run(tmp_path, b)
    files = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
    assert files == sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
    for f in files:
        assert (a / f).read_bytes() == (b / f).read_bytes(), f
