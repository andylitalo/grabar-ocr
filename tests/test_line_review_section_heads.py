"""
Vol I season headings (docs/backlog/book_structure.md, "Vol I sections"): a page-level
``section_heads`` list of line ids, saved on its own path (not an op) on verified pages.
Marking must leave the page verified and its ops, ids, geometry, reading order and the
materialize/overlap keys untouched; the verified file carries the field only while the
page has marks, and the reproduce check and ``rewrite_verified`` accept it either way.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from dev.line_review import app as app_mod
from dev.line_review import materialize as mz
from dev.line_review import migrate, overlap, rewrite_verified, section_heads, storage
from dev.line_review import transcribe as tr
from tests.test_verified_lines_reproduce import check_reproduces

PAGE = 500  # in Vol I (pp.453-551)


def rect(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def seg_line(lid, box):
    x1, y1, x2, y2 = box
    return {"id": lid, "boundary": rect(*box), "baseline": [[x1, y1 + 37.5], [x2, y1 + 37.5]],
            "bbox": list(box), "source": "hyocr-paddle"}


@pytest.fixture
def store(tmp_path, monkeypatch):
    base = tmp_path / "baseline"
    for page in (PAGE, 600):
        (base / f"page_{page}").mkdir(parents=True)
        lines = [seg_line(f"line_00{i}", [100, 100 * i, 900, 100 * i + 50]) for i in range(1, 5)]
        seg = {"page": page, "tool": "paddle-filled", "width": 2000, "height": 3000,
               "lines": lines}
        (base / f"page_{page}" / "segmentation.json").write_text(json.dumps(seg))
    monkeypatch.setattr(storage, "BASELINE_DIR", base)
    monkeypatch.setattr(storage, "REVIEWS_DIR", tmp_path / "reviews")
    monkeypatch.setattr(storage, "RENDER_DIR", tmp_path / "renders")  # no auto unclip
    monkeypatch.setattr(storage, "VERIFIED_DIR", tmp_path / "verified")
    monkeypatch.setattr(storage, "BLANK_DIR", tmp_path / "blank")
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    monkeypatch.setattr(migrate, "PREDICTIONS_DIR", tmp_path / "predictions")
    monkeypatch.setattr(migrate, "CROPS_DIR", tmp_path / "runs")
    return tmp_path


def verify(page: int = PAGE) -> dict:
    storage.save_ops(page, [{"op": "delete", "line": "line_002"}], [])
    storage.set_status(page, "fixed")
    return storage.set_status(page, "verified")


def keys(page: int, review: dict) -> dict:
    """Everything a mark must not change."""
    return {
        "status": review["status"], "ops": review["ops"],
        "section_titles": review.get("section_titles"), "ids": review["ids"],
        "verified_at": review["verified_at"], "retired": review.get("retired"),
        "materialize": (storage.baseline_sha256(page),
                        json.dumps([review["ops"], review.get("section_titles", [])],
                                   sort_keys=True)),
        "overlap": overlap._state_key(page, review),
        "lines": storage.materialized(page, review),
    }


def test_toggle_on_then_off(store):
    review = verify()
    before_file = storage.verified_path(PAGE).read_text()
    assert "section_heads" not in json.loads(before_file)

    review = storage.set_section_heads(PAGE, ["p500.002"], review["revision"])
    assert review["section_heads"] == ["p500.002"]
    assert json.loads(storage.verified_path(PAGE).read_text())["section_heads"] == ["p500.002"]

    review = storage.set_section_heads(PAGE, [], review["revision"])
    assert "section_heads" not in review
    assert storage.verified_path(PAGE).read_text() == before_file  # byte for byte


def test_marks_are_kept_in_reading_order(store):
    verify()
    review = storage.set_section_heads(PAGE, ["p500.003", "p500.001"])
    assert review["section_heads"] == ["p500.001", "p500.003"]


def test_page_stays_verified_and_nothing_else_moves(store):
    review = verify()
    before = keys(PAGE, review)
    before_lines = json.loads(storage.verified_path(PAGE).read_text())
    review = storage.set_section_heads(PAGE, ["p500.001", "p500.002"])
    assert storage.page_statuses()[PAGE] == "verified"
    assert keys(PAGE, review) == before
    after = json.loads(storage.verified_path(PAGE).read_text())
    assert after.pop("section_heads") == ["p500.001", "p500.002"]
    assert after == before_lines


def test_reproduce_check_passes_with_and_without_the_field(store):
    verify()
    check_reproduces(storage.verified_path(PAGE))  # absent
    storage.set_section_heads(PAGE, ["p500.002"])
    check_reproduces(storage.verified_path(PAGE))  # present
    # and a re-verify (resume, fix, verify) keeps the marks in the file
    storage.set_status(PAGE, "fixing")
    storage.set_status(PAGE, "fixed")
    storage.set_status(PAGE, "verified")
    check_reproduces(storage.verified_path(PAGE))
    assert json.loads(storage.verified_path(PAGE).read_text())["section_heads"] == ["p500.002"]


def test_rewrite_verified_keeps_the_field_and_sees_it_as_content(store):
    verify()
    storage.set_section_heads(PAGE, ["p500.002"])
    path = storage.verified_path(PAGE)
    marked = path.read_text()
    assert rewrite_verified.main([]) == 0
    assert path.read_text() == marked
    assert "section_heads" in rewrite_verified.PAGE_FIELDS
    # a file whose marks disagree with the review is a content change, not a format one
    record = json.loads(marked)
    record["section_heads"] = ["p500.001"]
    path.write_text(mz.dumps(record))
    assert rewrite_verified.main([]) == 1
    assert json.loads(path.read_text())["section_heads"] == ["p500.001"]


@pytest.mark.parametrize("status", ["unreviewed", "fixing", "fixed"])
def test_marks_need_a_verified_page(store, status):
    if status != "unreviewed":
        storage.save_ops(PAGE, [], [])
    if status == "fixed":
        storage.set_status(PAGE, "fixed")
    with pytest.raises(storage.StateError):
        storage.set_section_heads(PAGE, ["p500.001"])


def test_marks_are_vol_one_only(store):
    verify(600)
    with pytest.raises(storage.StateError, match="Vol I"):
        storage.set_section_heads(600, ["p600.001"])


def test_unknown_or_retired_id_is_refused(store):
    verify()
    with pytest.raises(mz.OpError):
        storage.set_section_heads(PAGE, ["p500.099"])
    with pytest.raises(mz.OpError):
        storage.set_section_heads(PAGE, ["p499.001"])


def test_stale_revision_is_refused(store):
    review = verify()
    storage.set_section_heads(PAGE, ["p500.001"], review["revision"])
    with pytest.raises(storage.StateError):
        storage.set_section_heads(PAGE, [], review["revision"])


def test_endpoint_toggles_and_page_payload_shows_marks(store):
    verify()
    client = TestClient(app_mod.app)
    d = client.get(f"/api/pages/{PAGE}").json()
    assert d["section_heads"] == [] and d["vol_one"]
    r = client.put(f"/api/pages/{PAGE}/section_heads",
                   json={"section_heads": ["p500.003"], "revision": d["revision"]})
    assert r.status_code == 200
    assert r.json()["section_heads"] == ["p500.003"] and r.json()["status"] == "verified"
    r = client.put(f"/api/pages/{PAGE}/section_heads",
                   json={"section_heads": ["p500.003"], "revision": d["revision"]})
    assert r.status_code == 409  # stale
    r = client.put(f"/api/pages/{PAGE}/section_heads", json={"section_heads": ["nope"]})
    assert r.status_code == 400


def test_listing_puts_heads_beside_the_table_rows(store):
    verify()
    storage.set_section_heads(PAGE, ["p500.001"])
    rows = section_heads.vol_one_rows(
        "## Volume I — section index\n\n| Section | Page(s) | x |\n|---|---|---|\n"
        "| **Canon of A** | 457–458 | |\n| Fasts | 512, 519 | |\n| B | p.499 | |\n\n---\n")
    assert [r.pages for r in rows] == [{457, 458}, {512, 519}, {499}]
    out = section_heads.report(rows, section_heads.marked_heads(),
                               [{"p500.001": "ԿԱՆՈՆ"}])
    lines = out.splitlines()
    assert any("Canon of A" in s and "no heading near" in s for s in lines)
    head = next(s for s in lines if "p500.001" in s)
    assert "ԿԱՆՈՆ" in head and "no row" in head
    assert lines.index(head) > next(i for i, s in enumerate(lines) if "p.499" in s)


def write_verified(page: int, n: int) -> None:
    storage.VERIFIED_DIR.mkdir(parents=True, exist_ok=True)
    lines = [{"id": f"p{page}.{i:03d}"} for i in range(1, n + 1)]
    storage.verified_path(page).write_text(json.dumps({"lines": lines}), encoding="utf-8")


def test_epigraph_is_the_nearest_earlier_page_with_lines(store):
    write_verified(498, 2)  # the verse
    write_verified(499, 0)  # blank, skipped
    assert section_heads.epigraph(500, [(500, "p500.001")]) == (498, ["p498.001", "p498.002"], True)


@pytest.mark.parametrize("n, marked, ok", [(4, False, True), (5, False, False), (2, True, False)])
def test_epigraph_flags_a_page_that_is_not_just_a_verse(store, n, marked, ok):
    write_verified(499, n)
    heads = [(499, "p499.001")] * marked + [(500, "p500.001")]
    assert section_heads.epigraph(500, heads)[2] is ok


def test_listing_shows_the_verse_once_before_each_heading(store):
    write_verified(499, 2)
    verify()
    storage.set_section_heads(PAGE, ["p500.001", "p500.002"])
    out = section_heads.report([], section_heads.marked_heads(),
                               [{"p499.001": "Յարեաւ", "p499.002": "Աստուած"}]).splitlines()
    verses = [s for s in out if s.startswith("v ")]
    assert len(verses) == 1 and "p.499" in verses[0] and "Յարեաւ / Աստուած" in verses[0]
    assert out.index(verses[0]) + 1 == next(i for i, s in enumerate(out) if "p500.001" in s)
