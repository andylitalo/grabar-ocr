"""Routing rules beyond consensus (dev/ocr_eval/routing.py): edge cases of each rule."""

from __future__ import annotations

import math
from collections import Counter

import pytest

from dev.ocr_eval import routing as r

PAGE = 600  # Second Volume


def book(*texts: str, page: int = PAGE) -> tuple[dict[str, str], list[str]]:
    keys = [f"p{page}.{i:03d}" for i in range(1, len(texts) + 1)]
    return dict(zip(keys, texts)), keys


# --- day rows ---------------------------------------------------------------------------------

def test_a_day_row_parses_its_day_weekday_and_tone():
    row = r.parse_day_row("29. Շբ. ԴԿ. Յակոբայ եւ Յովհաննու")
    assert (row.day, r.WEEKDAYS[row.weekday], r.TONES[row.tone]) == (29, "Շբ", "ԴԿ")
    assert not row.barekendan
    assert r.parse_day_row("17. Կիր. ԴԿ. Բուն բարեկենդան։").barekendan


@pytest.mark.parametrize("text", [
    "5. Դչ. ԱՁ. Կիրակոսի",  # weekday misread
    "17. Կիր. Բկ. Չորրորդ։",  # tone with a lowercase letter
    "15. Կիր ԴՉ. Տասներորդ։",  # period missing, Չ for Ձ
])
def test_a_line_that_starts_like_a_day_row_but_doesnt_parse(text):
    assert r.parse_day_row(text) == "unparseable"


@pytest.mark.parametrize("text", [
    "Եւ առաւօտու օրհնութիւն. դկ. Խոր-",  # a hymn tone, not a day row
    "28. Կիր. Պահք։ Հարց ակ.",  # no tone: not in the cycle, and not routed
    "16. Շբ. Պետրոսի հայրապետին",
    "8. զի երկնչէին։ Սրբասացութիւն",  # a verse number
])
def test_other_lines_are_not_day_rows(text):
    assert r.parse_day_row(text) is None


def test_the_cycle_wraps_saturday_to_sunday_and_dk_to_adz():
    texts, order = book("30. Շբ. ԴԿ. Ա", "31. Կիր. ԱՁ. Բ")
    [pair] = r.day_pairs(r.day_rows(texts, order)[0])
    assert pair.gap == 1 and not pair.breaks
    assert r.route_day_rows(texts, order) == {}


def test_a_gap_of_seven_keeps_the_weekday_and_steps_the_tone_seven():
    texts, order = book("3. Կիր. ԲՁ. Ա", "10. Կիր. ԱԿ. Բ")  # ԲՁ + 7 = ԱԿ (mod 8)
    [pair] = r.day_pairs(r.day_rows(texts, order)[0])
    assert pair.gap == 7 and not pair.breaks


@pytest.mark.parametrize("second", ["11. Կիր. ԱԿ. Բ", "2. Գշ. ԱԿ. Բ", "3. Կիր. ԱԿ. Բ"])
def test_gaps_over_seven_falling_or_equal_days_are_not_checked(second):
    texts, order = book("3. Կիր. ԲՁ. Ա", second)
    assert r.day_pairs(r.day_rows(texts, order)[0]) == []
    assert r.route_day_rows(texts, order) == {}


def test_a_row_breaking_with_both_neighbours_is_routed_alone():
    texts, order = book("4. Կիր. ԳՁ. Ա", "5. Բշ. ԴԿ. Բ", "6. Գշ. ԴՁ. Գ")  # ԳԿ misread ԴԿ
    assert r.route_day_rows(texts, order) == {
        "p600.002": "breaks the cycle with both neighbours"}
    [(row, wd, tn)] = r.rows_off_alone(r.day_rows(texts, order)[0])
    assert (row.key, wd, tn) == ("p600.002", "Բշ", "ԳԿ")


def test_a_break_with_one_neighbour_routes_both_rows_of_the_pair():
    texts, order = book("4. Կիր. ԳՁ. Ա", "5. Բշ. ԳԿ. Բ", "6. Գշ. ԱՁ. Գ")
    assert set(r.route_day_rows(texts, order)) == {"p600.002", "p600.003"}


def test_the_cycle_is_reanchored_at_great_barekendan():
    texts, order = book("1. Ուր. ԱՁ. Ա", "3. Կիր. ԴԿ. Բուն բարեկենդան։", "4. Բշ. ԱՁ. Գ")
    pairs = r.day_pairs(r.day_rows(texts, order)[0])
    assert [(p.before.key, p.after.key) for p in pairs] == [("p600.002", "p600.003")]
    assert r.route_day_rows(texts, order) == {}


def test_a_great_barekendan_row_must_read_dk():
    texts, order = book("3. Կիր. ԳԿ. Բուն բարեկենդան։", "4. Բշ. ԴՁ. Գ")
    assert r.route_day_rows(texts, order) == {"p600.001": "Great Barekendan doesn't read ԴԿ"}


def test_an_unparseable_day_row_is_routed_and_skipped_in_the_cycle():
    texts, order = book("4. Կիր. ԳՁ. Ա", "5. Բչ. ԳԿ. Բ", "6. Գշ. ԴՁ. Գ")
    assert r.route_day_rows(texts, order) == {"p600.002": "day row doesn't parse"}
    [pair] = r.day_pairs(r.day_rows(texts, order)[0])
    assert pair.gap == 2 and not pair.breaks


def test_day_rows_are_only_read_in_the_second_volume():
    texts, order = book("4. Կիր. ԳՁ. Ա", "5. Բչ. ԴԿ. Բ", page=500)
    assert r.route_day_rows(texts, order) == {}


def test_breaks_are_classified():
    texts, order = book("4. Կիր. ԳՁ. Ա", "5. Բշ. ԴԿ. Բ", "6. Գշ. ԴՁ. Գ",
                        "7. Դշ. ԲՁ. Դ")  # Wed after Tue is right, ԲՁ for ԴԿ is not
    kinds = r.classify_breaks(r.day_pairs(r.day_rows(texts, order)[0]))
    assert sorted(kinds.values()) == ["out of cycle", "out of cycle", "tone"]


@pytest.mark.parametrize("text,heading", [
    ("Նոյեմբեր", True), ("Ցուլիս", True), ("Փեsրուար", True), ("Ապիլ", True),
    ("մարտի", False),  # a word of running text
    ("Նոյեմբեր ամսոյ", False),
])
def test_month_headings(text, heading):
    assert r.is_month_heading(text) is heading


def test_a_month_heading_reanchors_the_cycle():
    # 14 Sep (Sunday) ... see the First Volume ... then 16 Nov (Sunday): a jump, not a break
    texts, order = book("14. Կիր. ԴԿ. Խաչվերաց։ Մինչէ ի տասներորդ", "տես յԱռաջին հատորն",
                        "Նոյեմբեր", "16. Կիր. ԴՁ. Տասներորդ։", "17. Բշ. ԴԿ. Ե")
    skipped = Counter()
    pairs = r.day_pairs(r.day_rows(texts, order)[0], skipped)
    assert [(p.before.key, p.after.key) for p in pairs] == [("p600.004", "p600.005")]
    assert skipped == {"month heading": 1}
    assert r.route_day_rows(texts, order) == {}


def test_a_pair_breaking_in_both_weekday_and_tone_is_a_jump_not_a_break():
    texts, order = book("2. Շբ. ԲՁ. Տօն Ծննդեան", "9. Կիր. ԲԿ. Հինգերորդ։")
    skipped = Counter()
    assert r.day_pairs(r.day_rows(texts, order)[0], skipped) == []
    assert skipped == {"weekday and tone both break": 1}
    assert r.route_day_rows(texts, order) == {}


# --- risk patterns ---------------------------------------------------------------------------

def test_risk_patterns_match_tone_and_weekday_codes():
    routed = r.route_risk_patterns({"a": "Եւ առաւօտու օրհնութիւն. դկ. Խոր-",
                                    "b": "8. Դչ. ԳՁ. Հարց", "c": "Աւետարան ըստ Մատթէոսի"})
    assert routed == {"a": "tone code", "b": "tone code + weekday code"}


@pytest.mark.parametrize("text,routed", [
    ("Եւ առաւօտու օրհնութիւն. դկ. Խոր-", True),
    ("այ. Ըզքեզ արդար եւ ուղիղ դա-", True),  # a misread աձ. still matches
    ("28. Կիր. ԴՁ. Կիրակէ։ Հարց ակ.", True),  # the hymn's tone, not the day's
    ("29. Շբ. ԴԿ. Յակոբայ", False),  # day tone and weekday: left to the day rows
    ("Աւետարան ըստ Մատթէոսի", False),
])
def test_only_hymn_tone_codes_are_routed(text, routed):
    assert (r.route_hymn_tones({"k": text}) == {"k": "hymn tone code"}) is routed


@pytest.mark.parametrize("text,routed", [
    ("- և Գորդիոսի, եւայլն։ Հարց ա.", True),
    ("Երեքշաբաթի. ահ. բ. Ի գերեղման", True),
    ("26. Կիր. ԲԿ. Հինգերորդ։ Հարց կ.", True),
    ("Փոխ, Տէր թագաւորեաց։ Շարական դ.", True),
    ("Համբարձումն Քրիստոսի։ Ա. Ընթերցուած", False),  # not a hymn word, and a capital
    ("Աստուածահ ա. բան", False),  # ահ inside a word
    ("Հարց. Որ եկիր", False),
])
def test_a_lone_letter_after_a_hymn_word_is_routed(text, routed):
    assert (r.route_hymn_tones({"k": text}) ==
            {"k": "hymn tone code with a letter missing"}) is routed


# --- near-duplicates -------------------------------------------------------------------------

@pytest.mark.parametrize("a,b,expected", [
    ("Քարոզ", "Քարող", True), ("Քարոզ", "Քարոզս", True), ("Քարոզ", "Քրոզ", True),
    ("Քարոզ", "Քարոզ", True), ("Քարոզ", "Քրող", False), ("ab", "ba", False),
])
def test_within_one_edit(a, b, expected):
    assert r.within_one_edit(a, b) is expected
    assert r.within_one_edit(b, a) is expected


def test_a_line_one_edit_from_a_line_printed_three_times_is_routed():
    rubric = "Աւետարան ըստ Մատթէոսի։"
    texts = {"a": rubric, "b": rubric, "c": rubric, "d": "Աւետարան ըստ Մատթեոսի։",
             "e": "Աւետարան ըստ Ղուկասու։"}
    assert set(r.route_near_duplicates(texts)) == {"d"}


def test_near_duplicates_need_three_copies_and_twelve_characters():
    short = {k: "Ալէ. Սաղմոս" for k in "abc"} | {"d": "Ալէ. Սաղմոն"}
    assert r.route_near_duplicates(short) == {}  # 11 characters
    two = {k: "Աւետարան ըստ Մատթէոսի։" for k in "ab"} | {"d": "Աւետարան ըստ Մատթեոսի։"}
    assert r.route_near_duplicates(two) == {}


def test_a_variant_printed_three_times_itself_is_not_routed():
    texts = {f"a{i}": "Եւ ասէ ցնոսա Յիսուս" for i in range(3)}
    texts |= {f"b{i}": "եւ ասէ ցնոսա Յիսուս" for i in range(3)}
    assert r.route_near_duplicates(texts) == {}


def test_near_duplicates_compare_after_the_scorers_normalization():
    texts = {k: "Աւետարան ըստ Մատթէոսի։" for k in "abc"} | {"d": "Աւետարան  ըստ Մատթէոսի:"}
    assert r.route_near_duplicates(texts) == {}


# --- statistics ------------------------------------------------------------------------------

def test_clopper_pearson_upper():
    assert math.isclose(r.clopper_pearson_upper(0, 100), 1 - 0.05 ** (1 / 100), rel_tol=1e-6)
    assert r.clopper_pearson_upper(3, 3) == 1.0
    assert r.clopper_pearson_upper(0, 0) == 1.0
    assert 0.02 < r.clopper_pearson_upper(1, 100) < 0.05
