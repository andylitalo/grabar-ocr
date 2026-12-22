"""Paragraph breaks from line geometry (edition/src/edition/paragraphs.py)."""

from __future__ import annotations

import pytest

from edition import paragraphs
from edition.layout import Layout, Line, Page

# a two-column page: columns 100-900 and 1000-1800, lines 50 px apart
L, R = (100.0, 900.0), (1000.0, 1800.0)


def _line(lid: str, ord_: int, x0: float, x1: float, y: float, **kw) -> Line:
    box = (x0, y, x1, y + 40)
    return Line(lid, 1, ord_, f"p1/{ord_:016x}", box,
                ((x0, y), (x1, y), (x1, y + 40), (x0, y + 40)), **kw)


def _layout(extra: list[Line]) -> Layout:
    lines = [_line(f"p1.{i:03d}", i, *L, 100.0 * i) for i in range(1, 6)]
    lines += [_line(f"p1.{i:03d}", i, *R, 100.0 * (i - 5)) for i in range(6, 11)]
    lines += extra
    return Layout("l", {1: Page(1, "1", 2000, 3000)}, {ln.line_id: ln for ln in lines}, "")


def _rule(extra: list[Line], texts: dict[str, str], p: str, n: str) -> str | None:
    lay = _layout(extra)
    text = {lid: "բառ բառ" for lid in lay.lines} | texts
    return paragraphs.rule(lay, paragraphs.columns(lay), text.__getitem__, p, n)


def test_columns_are_measured_from_the_layout():
    lay = _layout([_line("p1.020", 20, 100.0, 1800.0, 900.0)])
    cols = paragraphs.columns(lay)
    assert cols["p1.001"] == paragraphs.Column(*L) and cols["p1.006"] == paragraphs.Column(*R)
    assert cols["p1.020"] is None  # spans both columns


def test_a_full_line_runs_on_and_a_short_one_ends_its_paragraph():
    assert _rule([], {}, "p1.001", "p1.002") is None
    short = _line("p1.030", 30, 100.0, 870.0, 600.0)  # 30 px short of 800: 3.75%
    assert _rule([short], {}, "p1.030", "p1.002") == "para:short"
    nearly = _line("p1.031", 31, 100.0, 885.0, 600.0)  # 15 px short: 1.9%
    assert _rule([nearly], {}, "p1.031", "p1.002") is None


def test_a_line_ending_in_a_hyphen_never_ends_a_paragraph():
    short = _line("p1.030", 30, 100.0, 500.0, 600.0)
    assert _rule([short], {"p1.030": "բառ սաղ֊"}, "p1.030", "p1.002") is None


@pytest.mark.parametrize(
    "extra, texts, p, n, rule",
    [
        ([_line("p1.040", 40, 300.0, 700.0, 600.0, kind="title")], {}, "p1.001", "p1.040",
         "para:title"),
        ([_line("p1.041", 41, 100.0, 1800.0, 600.0)], {}, "p1.041", "p1.002", "para:wide"),
        ([_line("p1.042", 42, *L, 600.0, initial=True)], {}, "p1.001", "p1.042", "para:initial"),
        ([_line("p1.043", 43, 250.0, 900.0, 600.0), _line("p1.044", 44, *L, 650.0)],
         {"p1.044": "24․ Եշ․ ԳԿ․ Դաւթի"}, "p1.043", "p1.044", "para:entry"),
        ([_line("p1.045", 45, 400.0, 600.0, 600.0)], {"p1.001": "կալ։", "p1.045": "Օգոստոս"},
         "p1.001", "p1.045", "para:heading"),
    ],
)
def test_the_other_paragraph_ends(extra, texts, p, n, rule):
    assert _rule(extra, texts, p, n) == rule


def test_a_verse_number_after_a_full_line_is_no_entry():
    # Vol I: a continuation line may start with a verse number; it isn't outdented
    nxt = _line("p1.044", 44, *L, 650.0)
    assert _rule([nxt], {"p1.044": "9․ Քարոզ"}, "p1.001", "p1.044") is None


def test_a_centred_last_line_with_its_stop_is_not_a_heading():
    last = _line("p1.045", 45, 400.0, 600.0, 600.0)
    assert _rule([last], {"p1.001": "կալ", "p1.045": "մենայնի։"}, "p1.001", "p1.045") is None
