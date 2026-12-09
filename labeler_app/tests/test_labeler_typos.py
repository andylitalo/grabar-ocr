"""Typo marks' text logic (``labeler.typos``; maintainer, 2026-12-08): a mark is
anchored by word on its save's raw text, its intended reading is folded in its line, it
carries to a final text only where the words are unchanged, and its offsets there are
the published text's."""

from __future__ import annotations

import random

import pytest
from labeler import typos
from labeler.typos import Mark, MarkError

from grabar_shared import text as tx

LINE = "Եւ ճոնաւորութիւն սրբոց հարց։"


# --- words -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        LINE,
        "  Եւ   ճոնաւորութիւն սրբոց  ",  # runs of spaces, a non-breaking space
        "Եւ \u200b ճոն\u200bաւոր",  # a word of zero-width characters alone, one inside
        "ի տէր ի վերայ երկրի.",  # standalone ի gets its ՚
        "Զաքար. ժա. 11. և",  # a chapter numeral is upper-cased
        "- և Հիպերիքեանց, - և բազ-",  # dashes and a line-end hyphen
        "",
    ],
)
def test_word_n_of_the_raw_text_is_word_n_as_read(raw: str) -> None:
    assert len(typos.tokens(raw)) == len(typos.words(tx.normalize(raw)))


# --- make ----------------------------------------------------------------------------------


def test_a_typo_is_its_word_and_what_was_meant() -> None:
    m = typos.make(LINE, 1, "ճոնաւորութիւն", "ճգնաւորութիւն")
    assert m == Mark(1, "ճոնաւորութիւն", "ճգնաւորութիւն")
    assert m.count == 1


def test_the_words_are_read_with_todays_rules() -> None:
    # typed with `.` and a bare ի: read with `․` and `՚ի`
    m = typos.make("Զաքար. ժդ. 6. ի տէր", 1, "ժդ.", "ժգ.")
    assert m == Mark(1, "ԺԴ․", "ԺԳ․")  # the chapter numeral's case, in its line


def test_the_intended_reading_is_folded_in_its_line() -> None:
    # a standalone ի meant: the ՚ի rule sees its neighbours
    m = typos.make("զի ին վերայ", 1, "ին", "ի")
    assert m.intended == "՚ի"


def test_several_words_can_be_one_typo() -> None:
    m = typos.make("Եւ եւ սրբոց", 0, "Եւ եւ", "Եւ")
    assert (m.word, m.count, m.printed, m.intended) == (0, 2, "Եւ եւ", "Եւ")


def test_a_spurious_word_is_meant_as_nothing() -> None:
    m = typos.make("Եւ եւ սրբոց", 1, "եւ", "")
    assert m.intended == ""


@pytest.mark.parametrize(
    "word, printed, intended, why",
    [
        (2, "ճոնաւորութիւն", "ճգնաւորութիւն", "aren't word 3"),
        (-1, "Եւ", "Ու", "aren't word 0"),
        (4, "հարց։", "հարց", "aren't word 5"),
        (1, "", "ճգն", "mark a word"),
        (1, "ճոնաւորութիւն", "ճոնաւորութիւն", "is the printed one"),
        (1, "ճոնաւորութիւն", " ճոնաւորութիւն ", "is the printed one"),
        (1, "ճոնաւորութիւն", "ճգնաւորութիwն", "not in the allowlist"),
    ],
)
def test_a_mark_that_cant_be_made_says_why(
    word: int, printed: str, intended: str, why: str
) -> None:
    with pytest.raises(MarkError, match=why):
        typos.make(LINE, word, printed, intended)


def test_a_lines_marks_come_in_word_order() -> None:
    marks = typos.make_all(
        LINE,
        [
            {"word": 3, "printed": "հարց։", "intended": "հարցն։"},
            {"word": 1, "printed": "ճոնաւորութիւն", "intended": "ճգնաւորութիւն"},
        ],
    )
    assert [m.word for m in marks] == [1, 3]


def test_two_marks_on_one_word_are_refused() -> None:
    with pytest.raises(MarkError, match="same word"):
        typos.make_all(
            "Եւ եւ սրբոց",
            [
                {"word": 0, "printed": "Եւ եւ", "intended": "Եւ"},
                {"word": 1, "printed": "եւ", "intended": ""},
            ],
        )


def test_too_many_marks_are_refused() -> None:
    raw = " ".join(f"ա{c}" for c in "բգդեզէըթժլ")
    sent = [{"word": i, "printed": w, "intended": w + "ն"} for i, w in enumerate(raw.split())]
    with pytest.raises(MarkError, match=f"at most {typos.MAX_MARKS}"):
        typos.make_all(raw, sent)


# --- reread --------------------------------------------------------------------------------


def test_a_stored_mark_reads_as_it_was_made() -> None:
    raw = "Զաքար. ժդ. 6. ի տէր"
    made = typos.make(raw, 1, "ժդ.", "ժգ.")
    assert typos.reread(raw, made.word, made.count, "ժգ.") == made


def test_a_stored_mark_out_of_its_line_is_refused() -> None:
    with pytest.raises(MarkError, match="no words"):
        typos.reread(LINE, 3, 2, "x")


# --- carry ---------------------------------------------------------------------------------


MARK = Mark(1, "ճոնաւորութիւն", "ճգնաւորութիւն")


def test_a_mark_carries_to_the_same_text() -> None:
    final = tx.normalize(LINE)
    assert typos.carry(final, [MARK], final) == [MARK]


def test_a_mark_moves_with_its_word() -> None:
    # pass B (or a decision) added a word before it and changed one after it
    final = "Եւ ահա ճոնաւորութիւն սրբոց հարցն։"
    assert typos.carry(tx.normalize(LINE), [MARK], final) == [
        Mark(2, "ճոնաւորութիւն", "ճգնաւորութիւն")
    ]


def test_a_mark_on_a_changed_word_is_dropped() -> None:
    # the final text has the intended word: the print wasn't wrong after all
    final = "Եւ ճգնաւորութիւն սրբոց հարց։"
    assert typos.carry(tx.normalize(LINE), [MARK], final) == []


def test_a_mark_on_a_reverted_plant_is_dropped() -> None:
    # a ղ planted for զ, kept and marked a typo; the export reverts the plant, so the
    # mark doesn't reach the final text: a miss, not a catch
    saved = "Եւ ղօրութիւն սրբոց"
    planted = typos.make(saved, 1, "ղօրութիւն", "զօրութիւն")
    assert typos.carry(saved, [planted], "Եւ զօրութիւն սրբոց") == []


def test_a_mark_whose_words_arent_the_sources_is_dropped() -> None:
    assert typos.carry("Եւ սրբոց", [MARK], "Եւ սրբոց") == []


def test_a_carried_mark_meant_as_its_printed_reading_is_dropped() -> None:
    # an intended reading the rules now read as the printed one (here: ՚ի both)
    m = Mark(1, "՚ի", "ի")
    assert typos.carry("զի ՚ի վերայ", [m], "զի ՚ի վերայ") == []


def test_a_repeated_word_keeps_its_own_place() -> None:
    m = Mark(3, "տէր", "Տէր")  # the second տէր
    source = "Ա տէր Բ տէր Գ"
    assert typos.carry(source, [m], "Ա տէր Բ տէր Գ Դ") == [m]
    assert typos.carry(source, [m], "Ա Բ տէր Գ") == [Mark(2, "տէր", "Տէր")]


# --- span ----------------------------------------------------------------------------------


def test_the_offsets_are_the_words_in_the_text() -> None:
    final = tx.normalize(LINE)
    at, end = typos.span(final, MARK)
    assert final[at:end] == "ճոնաւորութիւն"
    assert (at, end) == (3, 3 + len("ճոնաւորութիւն"))


def test_the_offsets_of_several_words() -> None:
    m = Mark(0, "Եւ եւ", "Եւ")
    assert typos.span("Եւ եւ սրբոց", m) == (0, 5)


def test_offsets_of_a_mark_not_in_the_text_are_refused() -> None:
    with pytest.raises(MarkError):
        typos.span("Եւ սրբոց", MARK)


def test_no_rule_adds_or_drops_a_word() -> None:
    # the invariant marks rest on: the fold (its char map, dashes and hyphens, spaces,
    # zero-width characters), a chapter numeral's case and the ՚ի rule never split or
    # join a word, so word n of the raw text is word n as read
    rng = random.Random(20261209)
    pieces = [
        "ի",
        "Ի",
        "ժդ",
        "ԺԱ",
        "Սաղ",
        "վ",
        "6",
        "11",
        "աւետարանի",
        "զի",
        "բձ",
        ".",
        ":",
        "'",
        "’",
        "-",
        "–",
        "―",
        "‐",
        ",",
        "՝",
        "։",
        "«",
        "»",
        " ",
        "  ",
        "\u00a0",
        "\u200b",
        "\u00ad",
        "\t",
    ]
    for _ in range(5000):
        raw = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 12)))
        assert len(typos.tokens(raw)) == len(typos.words(tx.normalize(raw))), repr(raw)


def test_a_stored_mark_that_no_longer_reads_is_left_out() -> None:
    rows = [
        {"word": 3, "count": 2, "intended_raw": "x"},
        {"word": 1, "count": 1, "intended_raw": "ճգնաւորութիւն"},
    ]
    assert typos.read(LINE, rows) == [Mark(1, "ճոնաւորութիւն", "ճգնաւորութիւն")]
