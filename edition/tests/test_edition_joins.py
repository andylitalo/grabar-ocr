"""Joins: line-end hyphens made whole, the rulings, and their confirmation
(edition/src/edition/joins.py; Phase 13, step 3)."""

from __future__ import annotations

import json
from collections import Counter

import pytest

import edition_fixtures as fx
from edition import joins
from edition.segments import Boundary, build, check

LINES = {
    "a": "Գիրք Ե֊",
    "b": "լից․ Դ․ Ապա զկնի՝ ըզ֊",
    "c": "տէր ասէ։ Մեսե․ գը֊",
    "d": "թածին եւ Ծը֊",
    "e": "նընդեան սրբոյ։",
}
ORDER = list(LINES)
text_of = LINES.__getitem__


def _ruling(**kw) -> dict:
    base = {"decided_by": "maintainer", "decided_at": "2026-12-16"}
    return {**base, **kw}


def _rulings(tmp_path, *rows: dict) -> joins.Rulings:
    return joins.load(fx.write_joins(tmp_path, list(rows)))


def _read(plan: joins.Plan):
    r = build("u", ORDER, text_of, plan.boundaries, plan.deletes)
    assert check(r, text_of) == []
    return r


def test_every_line_end_hyphen_joins_by_default():
    p = joins.plan(ORDER, text_of, joins.Rulings())
    r = _read(p)
    assert r.text == "Գիրք Ելից․ Դ․ Ապա զկնի՝ ըզտէր ասէ։ Մեսե․ գըթածին եւ Ծընընդեան սրբոյ։"
    assert p.actions == Counter(join=4) and not p.orphans and not p.at_end
    assert {b.rule_id for b in p.boundaries.values()} == {joins.DEFAULT}


def test_a_ruled_reading_drops_the_line_break_schwa(tmp_path):
    rulings = _rulings(
        tmp_path,
        _ruling(id="f:ըզ֊տէր", scope="form", quoted="ըզ֊տէր", action="join", reading="զտէր"),
        _ruling(id="f:գը֊թածին", scope="form", quoted="գը֊թածին", action="join", reading="գթածին"),
        # a ը on both sides of the break
        _ruling(id="t:d", scope="token", line="d", quoted="Ծը֊նընդեան", action="join",
                reading="Ծննդեան"),
    )
    p = joins.plan(ORDER, text_of, rulings)
    r = _read(p)
    assert r.text == "Գիրք Ելից․ Դ․ Ապա զկնի՝ զտէր ասէ։ Մեսե․ գթածին եւ Ծննդեան սրբոյ։"
    dels = [s for s in r.segments if s.op == "delete"]
    assert [(s.line_id, LINES[s.line_id][s.l_start]) for s in dels] == [
        ("b", "ը"), ("c", "ը"), ("d", "ը"), ("e", "ը")]
    assert {s.status for s in dels} == {"reviewed"}
    assert dels[-1].decision_id == "t:d" and dels[0].rule_id == "join:f:ըզ֊տէր"


def test_a_compound_keeps_its_hyphen_and_a_kept_line_its_space(tmp_path):
    rulings = _rulings(
        tmp_path,
        _ruling(id="f:գը֊թածին", scope="form", quoted="ԳԸ֊ԹԱԾԻՆ", action="compound"),
        _ruling(id="t:a", scope="token", line="a", quoted="Ե֊լից", action="keep",
                note="Ե․ misread: report it"),
    )
    p = joins.plan(ORDER, text_of, rulings)
    r = _read(p)
    assert r.text.startswith("Գիրք Ե֊ լից․")
    assert "գը֊թածին" in r.text  # the form ruling matches without case
    assert p.actions == Counter(join=2, compound=1, keep=1)
    assert p.applied == Counter({"f:գը֊թածին": 1, "t:a": 1})


def test_a_token_ruling_whose_words_are_gone_is_an_orphan(tmp_path):
    rulings = _rulings(
        tmp_path,
        _ruling(id="t:a", scope="token", line="a", quoted="Ա֊լից", action="keep"),
        _ruling(id="t:e", scope="token", line="e", quoted="սրբոյ֊այլ", action="keep"),
    )
    p = joins.plan(ORDER, text_of, rulings)
    assert sorted(p.orphans) == ["t:a", "t:e"]
    assert p.boundaries["a"] == Boundary("join", joins.DEFAULT)  # never applied elsewhere


def test_a_hyphen_at_the_end_of_a_unit_is_listed_not_joined():
    p = joins.plan(["a"], text_of, joins.Rulings())
    assert p.at_end == ["a"] and not p.boundaries


@pytest.mark.parametrize(
    "row, message",
    [
        ({"id": "x", "scope": "form", "quoted": "ա֊բ", "action": "merge"}, "action"),
        ({"id": "x", "scope": "token", "quoted": "ա֊բ", "action": "keep"}, "names its line"),
        ({"id": "x", "scope": "form", "quoted": "ա֊բ", "action": "keep", "line": "a"}, "names its line"),
        ({"id": "x", "scope": "form", "quoted": "աբ", "action": "keep"}, "word֊word"),
        ({"id": "x", "scope": "form", "quoted": "ա֊բ", "action": "keep", "reading": "աբ"}, "only a join"),
        ({"id": "x", "scope": "form", "quoted": "ըզ֊տէր", "action": "join", "reading": "զտեր"},
         "more than a ը"),
        ({"id": "x", "scope": "form", "quoted": "ա֊բ", "action": "join", "reading": "աբ"}, "less some ը"),
        ({"id": "x", "scope": "form", "quoted": "ա֊բ", "action": "keep", "colour": "red"}, "unknown"),
        ({"scope": "form", "quoted": "ա֊բ", "action": "keep"}, "lacks id"),
    ],
)
def test_a_malformed_ruling_is_refused(tmp_path, row, message):
    with pytest.raises(joins.JoinError, match=message):
        _rulings(tmp_path, _ruling(**row))


def test_two_rulings_on_one_form_or_id_are_refused(tmp_path):
    a = _ruling(id="x", scope="form", quoted="ա֊բ", action="keep")
    with pytest.raises(joins.JoinError, match="used twice"):
        _rulings(tmp_path, a, a)
    with pytest.raises(joins.JoinError, match="same form"):
        _rulings(tmp_path, a, {**a, "id": "y", "quoted": "Ա֊Բ"})


def test_a_file_that_isnt_rulings_is_refused(tmp_path):
    p = tmp_path / "j.jsonl"
    p.write_text(json.dumps({"format": "other", "version": 1}) + "\n")
    with pytest.raises(joins.JoinError, match="not a grabar-edition joins v1"):
        joins.load(p)


def test_the_committed_rulings_load():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    assert joins.load(root / "data" / "edition" / "joins.jsonl").sha256


def test_the_broken_halves_are_left_out_of_the_words_that_confirm():
    words = joins.book_words([ORDER], text_of)
    assert words["լից"] == 0 and words["ե"] == 0  # a broken word's halves
    assert words["ապա"] == 1 and words["եւ"] == 1


@pytest.mark.parametrize(
    "left, right, vocab, group, proposed",
    [
        ("Աս", "տուած", {"աստուած": 3}, "confirmed", None),
        ("գը", "թածին", {"գթածին": 1}, "schwa", "գթածին"),
        ("Ծը", "նընդեան", {"ծննդեան": 1}, "schwa", "Ծննդեան"),
        ("Ե", "զայլսն", {"զայլսն": 4}, "misread", None),
        ("մինչե", "յԱստուածածնի", {"մինչեւ": 9, "յաստուածածնի": 2}, "misread", None),
        ("չորեք", "շաբաթս", {"չորեք": 2, "շաբաթս": 5}, "compound", None),
        ("Ռատիկո", "սի", {}, "other", None),
    ],
)
def test_a_hyphen_is_confirmed_or_put_in_a_group(left, right, vocab, group, proposed):
    b = joins.Break("p1.001", "p1.002", left, right)
    assert joins.classify(b, Counter(vocab), joins.Rulings()) == (group, proposed)


def test_a_ruled_hyphen_is_not_a_candidate(tmp_path):
    rulings = _rulings(tmp_path, _ruling(id="t:x", scope="token", line="p1.001",
                                         quoted="Ռատիկո֊սի", action="join"))
    b = joins.Break("p1.001", "p1.002", "Ռատիկո", "սի")
    assert joins.classify(b, Counter(), rulings) == ("ruled", None)


def test_the_bible_words_are_read_from_local_chapter_pages(tmp_path):
    (tmp_path / "tMk_6.htm").write_text("<td>Եւ <a>ժողովեցան</a> առաքեալքն</td><td>KJV</td>",
                                        encoding="utf-8")
    assert joins.bible_words(tmp_path) == Counter({"եւ": 1, "ժողովեցան": 1, "առաքեալքն": 1})
    with pytest.raises(FileNotFoundError):
        joins.bible_words(tmp_path / "missing")


def test_a_token_ruling_may_quote_a_hyphen_with_no_word_after_it(tmp_path):
    lines = {"x": "յարեա֊", "y": "՚ի մեռելոց"}
    rulings = _rulings(tmp_path, _ruling(id="t:x", scope="token", line="x", quoted="յարեա֊",
                                         action="keep"))
    p = joins.plan(["x", "y"], lines.__getitem__, rulings)
    assert p.applied == Counter({"t:x": 1})
    with pytest.raises(joins.JoinError, match="word֊word"):
        _rulings(tmp_path, _ruling(id="f:x", scope="form", quoted="յարեա֊", action="keep"))


def test_a_form_ruling_matches_in_lower_case_and_deletes_only_a_schwa(tmp_path):
    lines = {"x": "բառ աև֊", "y": "ըբ բառ"}
    text = lines.__getitem__
    ruled = _rulings(tmp_path, _ruling(id="f:աև֊ըբ", scope="form", quoted="Աև֊ըբ",
                                       action="join", reading="Աևբ"))
    p = joins.plan(["x", "y"], text, ruled)
    r = build("u", ["x", "y"], text, p.boundaries, p.deletes)
    assert check(r, text) == [] and r.text == "բառ աևբ բառ"
    # casefold would read և as եւ: a ruling on աեւ֊ըբ must not reach աև֊ըբ
    other = _rulings(tmp_path, _ruling(id="f:աեւ֊ըբ", scope="form", quoted="աեւ֊ըբ",
                                       action="join", reading="աեւբ"))
    assert joins.plan(["x", "y"], text, other).applied == Counter()


def test_a_bible_word_list_is_pinned_by_its_hash():
    a = joins.words_sha256(Counter({"եւ": 2, "ժողովեցան": 1}))
    assert a == joins.words_sha256(Counter({"ժողովեցան": 1, "եւ": 2}))
    assert a != joins.words_sha256(Counter({"եւ": 1, "ժողովեցան": 1}))
