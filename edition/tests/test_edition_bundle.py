"""Building an edition and writing its bundle (edition.build, edition.bundle, the CLI)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import edition_fixtures as fx
from edition import __main__ as cli
from edition import build, bundle, layout, release, review, sources, units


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
        "--regions-dir", str(tmp_path / "regions"), "--joins", str(fx.write_joins(tmp_path)),
    ])


def _jsonl(path: Path) -> tuple[dict, list[dict]]:
    rows = [json.loads(r) for r in path.read_text(encoding="utf-8").splitlines()]
    return rows[0], rows[1:]


def test_a_section_reads_across_its_pages_and_the_release_lacks_none(tmp_path):
    ed = build.build("reading-0", *_inputs(tmp_path))
    r = ed.readings["p10/bbbbbbbbbbbbbbbb"]
    # page 11's two lines are a column as wide as its widest line: they run on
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
    assert set(edition[0]["inputs"]) == {"release", "layout", "sections", "sources", "joins"}

    base = out / "reader" / "v" / "reading-0"
    index = json.loads((base / "index.json").read_text())
    assert (index["format"], index["version"], index["kind"]) == (
        "grabar-edition reader", 2, "index")
    assert index["source"]["license"] == "CC BY-NC 4.0"
    assert index["source"]["license_url"] == "https://creativecommons.org/licenses/by-nc/4.0/"
    assert [u["id"] for u in index["units"]][:2] == ["vol1", "p10/aaaaaaaaaaaaaaaa"]
    table = next(u for u in index["units"] if u["id"] == "p12/cccccccccccccccc")
    assert table["file"] is None and table["lines"] == 0
    # every page of the layout, so the scan's ← Page → reaches a page without text
    assert index["pages"] == [[10, "6", "vol1"], [11, "7", "vol1"], [12, None, "back"]]
    assert index["retired"] == {"p10.004": [], "p11.003": ["p11.001", "p11.002"]}
    assert index["rules"]["para:short"]["kind"] == "paragraph"
    assert index["translations"] == []
    p12 = json.loads((base / "pages" / "12.json").read_text())
    assert p12["lines"]["p12.001"]["unit"] is None  # without text
    assert p12["images"] == [[600, 900, "J1915/p12-600.webp"]]  # narrower than 1100: one size
    # no file names a host: the roots are reader_web/editions.json's
    assert "http" not in json.dumps([json.loads(f.read_text()) for f in base.rglob("*.json")]
                                    ).replace(index["source"]["license_url"], "")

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
        assert (unit["version"], unit["kind"]) == (2, "unit")
        for r0, r1, op, li, l0, l1, *_ in unit["segments"]:
            assert r0 == at
            at = r1
            lid, page, line_text, kind, side = lines[li]
            assert kind in ("body", "title") and side in ("l", "r", "w", "s")
            boxed = json.loads((base / "pages" / f"{page}.json").read_text())["lines"][lid]
            assert boxed["bbox"] and boxed["boundary"] and boxed["unit"] == u["id"]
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


MOVED = f"p11/{0xabc:016x}"  # the region a bad-crop fix moved p11.001 to


def test_a_line_the_release_moved_is_boxed_on_its_new_region(tmp_path):
    source, lay, _, unit_list, members = _inputs(tmp_path)
    (tmp_path / "moved").mkdir()
    rel = release.from_export(fx.write_export(tmp_path / "moved", moved={"p11.001": MOVED}))
    with pytest.raises(build.BuildError, match="region store lacks"):
        build.build("e", source, lay, rel, unit_list, members)
    store = layout.RegionStore(fx.write_regions(tmp_path, {MOVED: fx.boundary(11, 1, x=30.0)}))
    ed = build.build("e", source, lay, rel, unit_list, members, store)
    assert ed.box("p11.001").region == MOVED and ed.box("p11.001").bbox == (30.0, 100, 500.0, 140.5)
    assert ed.box("p11.002").region == lay.lines["p11.002"].region
    tables = bundle.tables(ed, bundle.edition_record(ed, None, {}))
    assert {r["region_id"] for r in tables["region"]} >= {MOVED, lay.lines["p11.001"].region}
    (lt,) = [r for r in tables["line_text"] if r["line_id"] == "p11.001"]
    assert (lt["region_id"], lt["provenance"]) == (MOVED, "consensus")
    page = bundle.reader_files(ed, bundle.edition_record(ed, None, {}))["pages/11.json"]
    assert page["lines"]["p11.001"]["bbox"] == [30.0, 100, 500.0, 140.5]
    assert page["lines"]["p11.001"]["unit"] == "p10/bbbbbbbbbbbbbbbb"
    assert bundle.report(ed)["moved"] == {
        "p11.001": {"layout": lay.lines["p11.001"].region, "release": MOVED}}


def test_titles_kinds_and_lineage_reach_the_tables(tmp_path):
    ed = build.build("reading-0", *_inputs(tmp_path))
    assert ed.title("p10/aaaaaaaaaaaaaaaa") == "Իսկ զկնի պատարագին՝"
    tables = bundle.tables(ed, bundle.edition_record(ed, None, {}))
    kinds = {r["line_id"]: r["kind"] for r in tables["layout_line"]}
    assert kinds["p10.001"] == "title" and kinds["p10.002"] == "body"
    assert [(r["old_line_id"], r["new_line_id"], r["relation"]) for r in tables["line_lineage"]] == [
        ("p11.003", "p11.001", "split"), ("p11.003", "p11.002", "split")]
    assert bundle.report(ed)["retired_without_successor"] == ["p10.004"]
    assert tables["release"][0]["certainty"]["release"]["name"] == "machine-draft-1"


def test_a_failed_build_leaves_nothing_behind(tmp_path, monkeypatch):
    out = tmp_path / "out"
    ed = build.build("reading-0", *_inputs(tmp_path))

    def boom(*_):
        raise RuntimeError("disk full")

    monkeypatch.setattr(bundle, "report", boom)
    with pytest.raises(RuntimeError):
        bundle.write(ed, out, None, {})
    assert not out.exists() and not list(tmp_path.glob(".out.*"))


def _cli(tmp_path: Path, cmd: str, out: Path | str, *extra: str, rulings: list[dict] = ()) -> None:
    """A step 3 command on the fixture book, with one section over pages 10-11."""
    if not (tmp_path / "book.md").exists():
        fx.write_draft_book(tmp_path)
        fx.write_layout(tmp_path)
        fx.write_sections(tmp_path, fx.ONE_SECTION)
        fx.write_sources(tmp_path)
    cli.main([
        cmd, str(out), "--draft-book", str(tmp_path / "book.md"),
        "--certainty", str(tmp_path / "certainty.json"),
        "--layout-dir", str(tmp_path / "verified_lines"),
        "--sections", str(tmp_path / "sections.csv"), "--sources", str(tmp_path / "sources.json"),
        "--regions-dir", str(tmp_path / "regions"),
        "--joins", str(fx.write_joins(tmp_path, list(rulings))), *extra,
    ])


def test_a_hyphen_at_a_units_end_is_reported_not_joined(tmp_path):
    _run(tmp_path, tmp_path / "out")
    j = json.loads((tmp_path / "out" / "report.json").read_text())["joins"]
    assert j["hyphen_at_unit_end"] == ["p10.002"] and j["actions"] == {}


def test_the_join_rulings_reach_the_reading_and_the_tables(tmp_path):
    ruling = {"id": "t:p10.002", "scope": "token", "line": "p10.002", "quoted": "սաղ֊մոս",
              "action": "keep", "decided_by": "maintainer", "decided_at": "2026-12-16"}
    _cli(tmp_path, "build", tmp_path / "out", "--edition", "reading-1", rulings=[ruling])
    tables = {p.stem: _jsonl(p)[1] for p in (tmp_path / "out" / "tables").glob("*.jsonl")}
    (reading,) = tables["reading"]
    assert "սաղ֊ մոս" in reading["text"]
    (dec,) = tables["norm_decision"]
    assert (dec["decision_id"], dec["action"], dec["rule_id"]) == ("t:p10.002", "keep", "join:token")
    rules = {r["rule_id"]: r for r in tables["norm_rule"]}
    assert {"join:default", "join:token", "para:short"} <= set(rules)
    (edition,) = tables["edition"]
    assert edition["lexicon_sha256"] == edition["inputs"]["joins"]
    rep = json.loads((tmp_path / "out" / "report.json").read_text())["joins"]
    assert rep["applied"] == {"t:p10.002": 1} and not rep["orphans"]
    # the reader's unit names the decision its keep segment carries
    unit = json.loads((tmp_path / "out" / "reader" / "v" / "reading-1" / "units"
                       / "p10-aaaaaaaaaaaaaaaa.json").read_text())
    assert unit["decisions"]["t:p10.002"]["action"] == "keep"
    assert any(s[7:8] == ["t:p10.002"] for s in unit["segments"])
    assert unit["sha256"] == reading["sha256"]


def test_the_candidate_sheet_and_the_gate_sample(tmp_path):
    _cli(tmp_path, "join-candidates", tmp_path / "cand")
    head, rows = _jsonl(tmp_path / "cand" / "candidates.jsonl")
    assert head["groups"] == {"other": 1}
    assert [(r["line"], r["quoted"], r["group"]) for r in rows] == [("p10.002", "սաղ֊մոս", "other")]
    page = (tmp_path / "cand" / "candidates.html").read_text(encoding="utf-8")
    assert "սաղ֊մոս" in page and "Download rulings" in page and "(no render)" in page

    _cli(tmp_path, "join-sample", tmp_path / "sample", "--seed", "7")
    sample = json.loads((tmp_path / "sample" / "sample.json").read_text(encoding="utf-8"))
    assert sample["joins"] == {"population": 0, "drawn": 0}  # its one hyphen is unconfirmed
    assert sample["unjoined"] == {"population": 3, "drawn": 3}
    assert sample["unconfirmed_unruled"] == 1 and sample["pages"] == [10, 11]
    assert (tmp_path / "sample" / "paragraphs.html").exists()
    with pytest.raises(SystemExit, match="not empty"):
        _cli(tmp_path, "join-sample", tmp_path / "sample", "--seed", "7")

    # the page's answers file opens with the draw's record; join-gate redraws and scores it
    page = (tmp_path / "sample" / "index.html").read_text(encoding="utf-8")
    head = json.loads(page.split("const HEAD=", 1)[1].split(";\n", 1)[0])
    assert head["format"] == review.ANSWERS and head["seed"] == 7
    assert head["vocab"] == sample["vocab"] and head["inputs"] == sample["inputs"]
    answers = tmp_path / "answers.jsonl"

    def answer(*given: str) -> None:
        rows = [{k: x[k] for k in ("n", "kind", "line", "next")} | {"answer": a}
                for x, a in zip(sample["items"], given)]
        answers.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [head, *rows]),
                           encoding="utf-8")

    # all answered right, but the fixture's one unconfirmed hyphen is unruled (C6)
    answer("right", "right", "right")
    with pytest.raises(SystemExit) as e:
        _cli(tmp_path, "join-gate", answers)
    assert e.value.code == 1
    # ruled, then drawn again (the rulings are an input the answers' header pins)
    ruled = [{"id": "t:p10.002", "scope": "token", "line": "p10.002", "quoted": "սաղ֊մոս",
              "action": "join", "decided_by": "maintainer", "decided_at": "2026-12-16"}]
    with pytest.raises(SystemExit, match="inputs"):
        _cli(tmp_path, "join-gate", answers, rulings=ruled)
    _cli(tmp_path, "join-sample", tmp_path / "sample2", "--seed", "7", rulings=ruled)
    page = (tmp_path / "sample2" / "index.html").read_text(encoding="utf-8")
    head = json.loads(page.split("const HEAD=", 1)[1].split(";\n", 1)[0])
    sample = json.loads((tmp_path / "sample2" / "sample.json").read_text(encoding="utf-8"))
    assert head["unconfirmed_unruled"] == 0
    answer("right", "right", "right")
    _cli(tmp_path, "join-gate", answers, rulings=ruled)
    answer("right", "wrong", "right")
    with pytest.raises(SystemExit) as e:
        _cli(tmp_path, "join-gate", answers, rulings=ruled)
    assert e.value.code == 1
    head["vocab"] = {**head["vocab"], "book_forms": 1}  # drawn on other words
    answer("right", "right", "right")
    with pytest.raises(SystemExit, match="vocab"):
        _cli(tmp_path, "join-gate", answers, rulings=ruled)
    for broken in ({k: v for k, v in head.items() if k != "seed"}, {**head, "joins": None}):
        answers.write_text(json.dumps(broken, ensure_ascii=False) + "\n", encoding="utf-8")
        with pytest.raises(SystemExit, match="lacks the seed"):
            _cli(tmp_path, "join-gate", answers, rulings=ruled)
    head["vocab"], head["seed"] = sample["vocab"], 8  # the redraw on seed 8 picks others
    with pytest.raises(SystemExit, match="aren't this draw's"):
        answer("right", "right", "right")
        _cli(tmp_path, "join-gate", answers, rulings=ruled)


def test_the_gate_bounds_are_exact():
    assert review.upper_bound(3171, 100, 0) == 92
    assert review.upper_bound(10529, 100, 0) == 309
    assert review.upper_bound(10, 10, 0) == 0


def test_a_token_ruling_on_a_line_no_reading_holds_is_an_orphan(tmp_path):
    gone = {"id": "t:p12.001", "scope": "token", "line": "p12.001", "quoted": "ա֊բ",
            "action": "keep", "decided_by": "maintainer", "decided_at": "2026-12-16"}
    keep = {"id": "t:p10.002", "scope": "token", "line": "p10.002", "quoted": "սաղ֊մոս",
            "action": "keep", "decided_by": "maintainer", "decided_at": "2026-12-16"}
    _cli(tmp_path, "build", tmp_path / "out", "--edition", "reading-1", rulings=[gone, keep])
    rep = json.loads((tmp_path / "out" / "report.json").read_text())["joins"]
    assert rep["orphans"] == ["t:p12.001"] and rep["unused"] == []
    assert rep["kept"] == ["p10.002"]
    decisions = _jsonl(tmp_path / "out" / "tables" / "norm_decision.jsonl")[1]
    assert [d["decision_id"] for d in decisions] == ["t:p10.002"]
    assert all(isinstance(d["word"], int) for d in decisions)
