"""The reading's segments and their invariants (edition/src/edition/segments.py)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from edition.segments import Reading, Segment, build, check, resolve

LINES = {"a": "Զկնի՝ սաղ֊", "b": "մոս ԻԸ․ կցորդ", "c": "Մեսե․ Աստուածածնի"}
text_of = LINES.__getitem__


def test_the_plain_reading_is_the_lines_with_a_space_between():
    r = build("u", ["a", "b"], text_of)
    assert r.text == "Զկնի՝ սաղ֊ մոս ԻԸ․ կցորդ"
    assert [s.op for s in r.segments] == ["copy", "break", "copy"]
    assert check(r, text_of) == []


def test_every_character_resolves_to_its_line_and_offset():
    r = build("u", ["a", "b"], text_of)
    for i, ch in enumerate(r.text):
        s = resolve(r, i)
        if s.op == "copy":
            assert text_of(s.line_id)[s.l_start + i - s.r_start] == ch
        else:  # the break is anchored to the end of the line it ends
            assert (s.op, s.line_id, s.l_start) == ("break", "a", len(LINES["a"]))
    with pytest.raises(IndexError):
        resolve(r, len(r.text))


def _joined() -> Reading:
    # սաղ֊ + մոս -> սաղմոս: the join stands where the break was
    a, b = LINES["a"], LINES["b"]
    segs = (
        Segment(0, 0, 9, "copy", "a", 0, 9),
        Segment(1, 9, 9, "join", "a", 9, 10),
        Segment(2, 9, 9 + len(b), "copy", "b", 0, len(b)),
    )
    return Reading("u", a[:9] + b, ("a", "b"), segs)


def _expanded() -> Reading:
    # Մեսե․ -> Մեսեդի: դի added, anchored to the word; the ․ dropped
    c = LINES["c"]
    rest = c[5:]
    segs = (
        Segment(0, 0, 4, "copy", "c", 0, 4),
        Segment(1, 4, 6, "insert", "c", 0, 5, rule_id="abbr:Մեսե․"),
        Segment(2, 6, 6, "delete", "c", 4, 5, rule_id="abbr:Մեսե․"),
        Segment(3, 6, 6 + len(rest), "copy", "c", 5, len(c)),
    )
    return Reading("u", "Մեսեդի" + rest, ("c",), segs)


def test_joins_insertions_and_deletions_keep_the_invariants():
    j = _joined()
    assert j.text.startswith("Զկնի՝ սաղմոս")
    assert check(j, text_of) == []
    e = _expanded()
    assert e.text == "Մեսեդի Աստուածածնի"
    assert check(e, text_of) == []
    # an added character resolves to the word it extends
    s = resolve(e, 5)
    assert (s.op, s.line_id, text_of(s.line_id)[s.l_start : s.l_end]) == ("insert", "c", "Մեսե․")


def test_a_correction_maps_the_intended_reading_to_the_printed_word():
    line = {"d": "ճոնաւորութիւն եւ"}
    r = Reading("u", "ճգնաւորութիւն եւ", ("d",), (
        Segment(0, 0, 13, "correct", "d", 0, 13, decision_id="typo-1", status="reviewed"),
        Segment(1, 13, 16, "copy", "d", 13, 16),
    ))
    assert check(r, line.__getitem__) == []


@pytest.mark.parametrize(
    "breakage, message",
    [
        (lambda r: replace(r, text=r.text + "x"), "the segments end at"),
        (lambda r: replace(r, segments=r.segments[:1] + r.segments[2:]), "reading span"),
        (lambda r: replace(r, segments=(replace(r.segments[0], l_end=8, r_end=8),) + r.segments[1:]),
         "reading span"),
        (lambda r: replace(r, text="X" + r.text[1:]), "copy of"),
        (lambda r: replace(r, segments=r.segments[:2]), "the segments end at"),
        (lambda r: replace(r, lines=("b", "a")), "out of order"),
        (lambda r: replace(r, segments=(replace(r.segments[0], line_id="zz"),) + r.segments[1:]),
         "not the unit's"),
        (lambda r: replace(r, segments=r.segments[:1] + (replace(r.segments[1], l_start=3, l_end=3),)
                           + r.segments[2:]), "break"),
        (lambda r: replace(r, segments=(replace(r.segments[0], op="paraphrase"),) + r.segments[1:]),
         "op 'paraphrase'"),
    ],
)
def test_a_broken_reading_is_caught(breakage, message):
    r = breakage(build("u", ["a", "b"], text_of))
    errs = check(r, text_of)
    assert errs and any(message in e for e in errs), errs


def test_a_line_left_partly_unread_is_caught():
    j = _joined()
    # drop the join: the hyphen is read by nobody, so line a doesn't come back whole
    r = replace(j, segments=(j.segments[0], replace(j.segments[2], seq=1)))
    assert any("a is read to 9" in e for e in check(r, text_of))


def test_an_insertion_needs_an_anchor_and_text():
    e = _expanded()
    bad = replace(e, segments=(e.segments[0], replace(e.segments[1], l_start=0, l_end=0))
                  + e.segments[2:])
    assert any("empty line span" in m for m in check(bad, text_of))


def _plain(segs: tuple[Segment, ...]) -> Reading:
    text = "".join(" " if s.op == "break" else LINES[s.line_id][s.l_start : s.l_end]
                   for s in segs)
    return Reading("u", text, ("a", "b"), segs)


A, B = len(LINES["a"]), len(LINES["b"])


@pytest.mark.parametrize(
    "segs",
    [
        # anchored to the end of the next line, not the line just read
        (Segment(0, 0, A, "copy", "a", 0, A), Segment(1, A, A + 1, "break", "b", B, B),
         Segment(2, A + 1, A + 1 + B, "copy", "b", 0, B)),
        # before any line is read
        (Segment(0, 0, 1, "break", "a", A, A), Segment(1, 1, 1 + A, "copy", "a", 0, A),
         Segment(2, 1 + A, 1 + A + B, "copy", "b", 0, B)),
        # after the last line
        (Segment(0, 0, A, "copy", "a", 0, A), Segment(1, A, A + B, "copy", "b", 0, B),
         Segment(2, A + B, A + B + 1, "break", "b", B, B)),
        # two breaks in a row
        (Segment(0, 0, A, "copy", "a", 0, A), Segment(1, A, A + 1, "break", "a", A, A),
         Segment(2, A + 1, A + 2, "break", "a", A, A),
         Segment(3, A + 2, A + 2 + B, "copy", "b", 0, B)),
    ],
    ids=["on-the-next-line", "before-any-line", "trailing", "twice"],
)
def test_a_break_hangs_on_the_line_just_read_and_a_read_follows(segs):
    errs = check(_plain(segs), text_of)
    assert any("break" in e for e in errs), errs
