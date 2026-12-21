"""
Tests for automatic drop capitals (dev.line_review.initials).

A drop capital stands two or three lines tall at a column's left edge; Paddle leaves it
outside every box, in a box of its own, or boxed with the wrong line. A fresh review
starts with an ``initial`` op (``"auto": true``) attaching it to the line it opens.

Synthetic pages: white images with black rectangles as letters, lines as boxes. Lines are
50 px tall, 20 px apart; the capital is 115 px tall (2.3 line heights).
"""

from __future__ import annotations

import json

import numpy as np
import pytest
from shapely.geometry import Polygon

from dev.line_review import initials
from dev.line_review import materialize as mz
from dev.line_review import storage

H, W = 600, 800
CAP = (40, 100, 110, 215)  # x1, y1, x2, y2


def rect(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def line(key, boundary):
    xs, ys = [p[0] for p in boundary], [p[1] for p in boundary]
    return {"key": key, "boundary": boundary, "bbox": [min(xs), min(ys), max(xs), max(ys)]}


def letters(y1, y2, x0=130):
    return [(x, y1, x + 30, y2) for x in range(x0, 680, 60)]


def page(*blobs):
    img = np.full((H, W), 255, np.uint8)
    for x1, y1, x2, y2 in blobs:
        img[y1:y2, x1:x2] = 0
    return img


TEXT = letters(110, 140) + letters(180, 210) + letters(250, 280, x0=40)
L1 = line("line_001", rect(120, 100, 700, 150))
L2 = line("line_002", rect(120, 170, 700, 220))
L3 = line("line_003", rect(30, 240, 700, 290))


def flat(groups):
    return [(op["op"], op["line"]) for g in groups for op in g]


def test_a_capital_outside_every_box_joins_the_line_it_opens():
    groups = initials.auto_ops([L1, L2, L3], page(*TEXT, CAP))
    assert flat(groups) == [("initial", "line_001")]
    op = groups[0][0]
    assert op["auto"] is True and op["letter"] == ""
    assert op["box"] == [38, 98, 112, 217]  # the capital plus MARGIN


def test_a_box_of_the_capital_alone_is_deleted_first():
    alone = line("line_cap", rect(36, 96, 114, 219))
    groups = initials.auto_ops([alone, L1, L2, L3], page(*TEXT, CAP))
    assert flat(groups) == [("delete", "line_cap"), ("initial", "line_001")]


def test_a_capital_already_in_its_line_is_left_alone():
    with_cap = line("line_001", rect(30, 95, 700, 95)[:2] + [[700, 150], [120, 150],
                                                               [120, 222], [30, 222]])
    assert initials.auto_ops([with_cap, L2, L3], page(*TEXT, CAP)) == []


def test_a_capital_boxed_with_the_line_below_joins_the_line_it_opens():
    # Paddle's box takes the capital with the second line and reaches up over the first
    # (p.610 of the Ճաշոց pilot): the capital still opens line_001.
    l2 = line("line_002", [[36, 96], [700, 96], [700, 220], [36, 220]])
    groups = initials.auto_ops([L1, l2, L3], page(*TEXT, CAP))
    assert flat(groups) == [("initial", "line_001")]


def test_a_column_rule_and_a_lone_tall_mark_are_left_alone():
    rule = (10, 20, 18, 580)            # thinner than CAP_W
    block = (720, 100, 790, 215)        # no line runs on to the right of it
    tall = (40, 300, 110, 590)          # 5.8 line heights: over CAP_MAX
    assert initials.auto_ops([L1, L2, L3], page(*TEXT, rule, block, tall)) == []


def test_the_ops_materialize_with_the_capital_in_its_line():
    base = [{**ln, "id": ln["key"], "source": "hyocr-paddle",
             "baseline": [[ln["bbox"][0], ln["bbox"][3] - 10], [ln["bbox"][2], ln["bbox"][3] - 10]]}
            for ln in (L1, L2, L3)]
    groups = initials.auto_ops([L1, L2, L3], page(*TEXT, CAP))
    out = mz.materialize_page(mz.baseline_lines({"lines": base}), [op for g in groups for op in g])
    first = next(ln for ln in out["lines"] if ln["key"] == "line_001")
    assert Polygon(first["boundary"]).buffer(1e-6).contains(Polygon(rect(*CAP)))
    assert [ln["key"] for ln in out["lines"]] == ["line_001", "line_002", "line_003"]


# --- storage: a fresh review starts with them -------------------------------------------

@pytest.fixture
def store(tmp_path, monkeypatch):
    base = tmp_path / "baseline"
    (base / "page_500").mkdir(parents=True)
    seg = {"page": 500, "tool": "paddle-filled", "width": W, "height": H, "lines": [
        {"id": ln["key"], "boundary": ln["boundary"], "bbox": ln["bbox"],
         "baseline": [[ln["bbox"][0], ln["bbox"][3] - 10], [ln["bbox"][2], ln["bbox"][3] - 10]],
         "source": "hyocr-paddle"} for ln in (L1, L2, L3)]}
    (base / "page_500" / "segmentation.json").write_text(json.dumps(seg))
    monkeypatch.setattr(storage, "BASELINE_DIR", base)
    monkeypatch.setattr(storage, "REVIEWS_DIR", tmp_path / "reviews")
    monkeypatch.setattr(storage, "RENDER_DIR", tmp_path / "renders")
    monkeypatch.setattr(storage, "_unclip_cache", {})
    return tmp_path


def write_render(root, img):
    import cv2
    (root / "renders" / "page_500").mkdir(parents=True)
    cv2.imwrite(str(root / "renders" / "page_500" / "render.png"), img)


def test_a_fresh_review_attaches_the_capital_before_unclipping(store):
    write_render(store, page(*TEXT, CAP))
    ops = storage.load_review(500)["ops"]
    assert ops[0]["op"] == "initial" and ops[0]["line"] == "line_001" and ops[0]["auto"] is True
    assert all(op["op"] == "reshape" for op in ops[1:])


def test_a_group_that_does_not_materialize_is_left_out(store, monkeypatch, caplog):
    write_render(store, page(*TEXT, CAP))
    bad = [[{"op": "initial", "line": "line_009", "letter": "", "box": [0, 0, 5, 5], "auto": True}]]
    monkeypatch.setattr(initials, "auto_ops", lambda lines, gray: bad)
    assert not any(op["op"] == "initial" for op in storage.load_review(500)["ops"])
    assert "not attached automatically" in caplog.text
