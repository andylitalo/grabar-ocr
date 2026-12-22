"""
Tests for automatic page-number marking (dev.line_review.page_number).

The printed page number (the running header ``-( 459 )-``) is the topmost line on a
numbered page, centred, small, above the double rule. ``detect`` finds that line in a
paddle-filled baseline; a fresh review starts with a ``page_number`` op on it.
"""

from __future__ import annotations

import json

import pytest

import books

from dev.line_review import page_number as pn
from dev.line_review import storage


def line(key, x1, y1, x2, y2, source="hyocr-paddle", text=""):
    return {"id": key, "boundary": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
            "bbox": [x1, y1, x2, y2], "source": source, "text": text}


def seg(*lines, width=2192):
    return {"page": 463, "width": width, "height": 3100, "lines": list(lines)}


BODY = [line("line_001", 100, 330, 1050, 380, text="Ի սուրբ"),
        line("line_002", 1150, 330, 2100, 380, text="Աստուած")]


def test_finds_the_paddle_running_header():
    s = seg(*BODY, line("line_090", 940, 170, 1260, 265, text="-( 459)"))
    assert pn.detect(s) == "line_090"


def test_finds_a_kraken_fill_over_the_digits():
    # Paddle missed the number; the kraken fill covers only the digits (p.491).
    s = seg(*BODY, line("line_047", 962, 168, 1056, 239, source="kraken-fill"))
    assert pn.detect(s) == "line_047"


def test_ignores_a_section_heading_at_the_top():
    # A first page of a section opens with a wide title, not a number (p.457).
    s = seg(*BODY, line("line_000", 300, 101, 1871, 202, text="ԿԱՆՈՆ ԱՍՏՈՒԱԾԱՅԱՅՏՆՈ"))
    assert pn.detect(s) is None


def test_ignores_a_narrow_title_word():
    # "ԿԱՆՈՆ" alone is centred and short, but lower than a number (p.483).
    s = seg(*BODY, line("line_000", 900, 817, 1313, 914, text="ԿԱՆՈՆ"))
    assert pn.detect(s) is None


def test_paddle_text_without_digits_or_brackets_is_not_a_number():
    s = seg(*BODY, line("line_090", 940, 170, 1260, 265, text="Տէր"))
    assert pn.detect(s) is None


def test_off_centre_box_is_not_a_number():
    s = seg(*BODY, line("line_090", 1500, 170, 1820, 265, text="-( 459)"))
    assert pn.detect(s) is None


def test_only_the_topmost_line_is_considered():
    s = seg(line("line_000", 100, 120, 2100, 200, text="ԳԼՈՒԽ"),
            line("line_090", 940, 210, 1260, 300, text="-( 459)"), *BODY)
    assert pn.detect(s) is None


def test_empty_page():
    assert pn.detect(seg()) is None


def test_auto_op_uses_the_expected_value_not_paddles_reading():
    s = seg(*BODY, line("line_090", 940, 170, 1260, 265, text="-( 458)"))  # misread
    assert pn.auto_ops(s, "459") == [
        {"op": "page_number", "line": "line_090", "value": "459", "auto": True}]
    assert pn.auto_ops(seg(*BODY), "459") == []


@pytest.fixture
def tmp_store(tmp_path, monkeypatch):
    base = tmp_path / "baseline"
    (base / "page_463").mkdir(parents=True)
    s = seg(*BODY, line("line_090", 940, 170, 1260, 265, text="-( 459)"))
    for l in s["lines"]:
        y = l["bbox"][3] - 10
        l["baseline"] = [[l["bbox"][0], y], [l["bbox"][2], y]]
    (base / "page_463" / "segmentation.json").write_text(json.dumps(s))
    monkeypatch.setattr(storage, "BASELINE_DIR", base)
    monkeypatch.setattr(storage, "REVIEWS_DIR", tmp_path / "reviews")
    monkeypatch.setattr(storage, "RENDER_DIR", tmp_path / "renders")  # no auto unclip
    return tmp_path


def test_a_fresh_review_starts_with_the_page_number_marked(tmp_store):
    review = storage.load_review(463)
    assert review["status"] == "unreviewed"
    assert review["ops"] == [
        {"op": "page_number", "line": "line_090", "value": "459", "auto": True}]
    assert [l["key"] for l in storage.materialized(463, review)] == ["line_001", "line_002"]


def test_a_saved_review_is_not_reseeded(tmp_store):
    storage.save_ops(463, [], [])  # the reviewer removed the auto mark
    assert storage.load_review(463)["ops"] == []


# --- the real book --------------------------------------------------------------

# Pages in 453-643 whose top has no printed number: title pages, section openings
# (a heading or a hymn's first line on top), and blank pages.
UNNUMBERED = {453, 454, 455, 456, 457, 481, 482, 483, 495, 496, 497, 501, 502, 503,
              514, 515, 521, 522, 523, 529, 530, 531, 552, 553, 554, 555, 557}


@pytest.mark.skipif(not storage.BASELINE_DIR.exists(), reason="paddle-filled not present")
def test_book_wide_detection_matches_the_survey():
    marked = {p for p in storage.list_pages() if pn.detect(storage.load_baseline(p))}
    assert marked == set(storage.list_pages()) - UNNUMBERED


def test_finds_the_chashots_wider_running_header():
    # The Ճաշոց renders wider (~2540 px) and its header boxes run ~385 x 70 (p.150), up
    # to ~450 with a stray mark (p.398, ``-"(392)"``).
    for x1, x2, y2 in ((1100, 1481, 239), (1072, 1521, 249)):
        s = seg(*BODY, line("line_094", x1, 169, x2, y2, text="-( 144 )-"), width=2546)
        assert pn.detect(s) == "line_094"


def test_a_title_at_the_top_is_not_a_number():
    # A short title within a Paddle box's limits is told apart by its reading (no digit or
    # bracket); a kraken fill has no reading, so a title-sized fill (~400 x 102, Տօնացոյց
    # pp.497, 515, 531) is refused by its size.
    assert pn.detect(seg(*BODY, line("line_000", 900, 200, 1313, 297, text="ԿԱՆՈՆ"))) is None
    fill = line("line_000", 900, 200, 1300, 302, source="kraken-fill")
    assert pn.detect(seg(*BODY, fill)) is None


# The Ճաշոց's pages whose top line isn't a number: its two openings (PDF 7, 427), blanks
# (425, 426, 620, 662), section openings under a title (621, 663), pages topped by an
# ornament (273, 475, 567), and p.12, whose header Paddle didn't box.
CHASHOTS_UNNUMBERED = {7, 12, 273, 425, 426, 427, 475, 567, 620, 621, 662, 663}
CHASHOTS_BASELINE = (books.registry()["chashots"].root / "data" / "lineseg_survey"
                     / "paddle-filled" / "pages")


@pytest.mark.skipif(not CHASHOTS_BASELINE.exists(), reason="grabar-chashots not cloned")
def test_chashots_detection_matches_its_survey():
    pages = {int(d.name.split("_")[1]): d for d in CHASHOTS_BASELINE.glob("page_*")}
    unmarked = {p for p, d in pages.items()
                if pn.detect(json.loads((d / "segmentation.json").read_text())) is None}
    assert len(pages) == 818 and unmarked == CHASHOTS_UNNUMBERED


def test_a_fresh_review_marks_no_page_number_where_the_book_has_none(monkeypatch):
    """A page off the book's pagination (``printed_page`` None: the Ճաշոց's blank pages)
    starts with no page-number op, whatever ``detect`` finds; a numbered page starts with
    one carrying the book's number."""
    called = []
    monkeypatch.setattr(storage, "load_baseline", lambda page: {"lines": []})
    monkeypatch.setattr(storage, "baseline_sha256", lambda page: "x")
    monkeypatch.setattr(storage, "_initial_ops", lambda page, ops: [])
    monkeypatch.setattr(storage, "_unclip_ops", lambda page, ops: [])
    monkeypatch.setattr(storage.pn, "auto_ops", lambda seg, value: called.append(value) or [
        {"op": "page_number", "line": "line_001", "value": value, "auto": True}])
    monkeypatch.setattr(storage, "expected_page_number", lambda page: None)
    assert storage.new_review(425)["ops"] == [] and called == []
    monkeypatch.setattr(storage, "expected_page_number", lambda page: "398")
    assert [op["value"] for op in storage.new_review(824)["ops"]] == ["398"]
