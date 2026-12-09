"""The accuracy tiers (docs/phase_12_hosted_labeler.md, "Accuracy by purpose"), on the
doc's examples and the published ones (reports/phase11_consensus.md)."""

from __future__ import annotations

import pytest

from grabar_shared import tiers
from grabar_shared.text import normalize
from grabar_shared.tiers import Lexicon, wrong, wrong_at


def at(right: str, text: str, lexicon: Lexicon | None = None, own: str | None = None) -> int:
    return wrong_at(normalize(right), normalize(text), lexicon, own)


# ------------------------------------------------------------------ edition only


@pytest.mark.parametrize(
    "right, text",
    [
        # a comma read as a dot (p543.047)
        ("և միջոցդ իբրու անշարժք, սակայն ոմանք տօնք շար-",
         "և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-"),
        # a dropped dot after a word, and after a code (p489.078, p519.032)
        ("Երեքշաբաթ ահ. աձ Երգեսցուք։ Հարց", "Երեքշաբաթ. ահ. աձ. Երգեսցուք։ Հարց"),
        ("վ. 14. ձեօք հանդերձ։ Ալէ. Կացցէ դըշ-", "վ. 14. ձեօք հանդերձ։ Ալէ Կացցէ դըշ-"),
        # a dropped full stop, a dash, the case of an ordinary word, the ligature
        ("նոցա։ Եւ ասէ", "նոցա Եւ ասէ"),
        ("պահոցն։ — Է․ օր", "պահոցն։ Է․ օր"),
        ("Աւետարան Յովհ․", "աւետարան Յովհ․"),
        ("ԵՒ ՊԱՀՔ", "եւ պահք"),
        ("և միջոցդ", "եւ միջոցդ"),
        # a dot read as a space between words
        ("Սաղ․ ԻԶ․", "Սաղ․ԻԶ․"),
    ],
)
def test_punctuation_and_case_are_wrong_only_as_an_edition(right: str, text: str) -> None:
    assert at(right, text) == 1
    assert wrong("edition", normalize(right), normalize(text))
    assert not wrong("search", normalize(right), normalize(text))


def test_the_same_text_is_right_everywhere() -> None:
    assert at("դկ․ Որ զամենազօր։", "դկ․ Որ զամենազօր։") == 0


# ------------------------------------------------------------------ never forgiven


@pytest.mark.parametrize(
    "right, text",
    [
        ("օրհնութիւն. դկ. Խոր-", "օրհնութիւն. գկ. Խոր-"),  # a hymn tone (p457.006)
        ("աձ. Ըզքեզ արդար", "այ. Ըզքեզ արդար"),  # a hymn tone read as a word (p638.027)
        ("29․ Շբ․ ԴԿ․ Յակոբայ", "29․ Շբ․ դկ․ Յակոբայ"),  # a day tone's case
        ("29․ Շբ․ ԴԿ․ Յակոբայ", "29․ Դշ․ ԴԿ․ Յակոբայ"),  # a weekday
        ("29․ Շբ․ ԴԿ․ Յակոբայ", "28․ Շբ․ ԴԿ․ Յակոբայ"),  # a day number
        ("Յովհ․ ԺԱ․ 1․", "Յովհ․ ԺԲ․ 1․"),  # a chapter numeral
        ("բ․ Կորն․", "Բ․ Կորն․"),  # an ordinal's case
        ("մերոյ։ Եւ", "մերոյ։ Ե-"),  # a word broken at the line end (p560.051)
        ("Ոնոփրիոսի ճըգ-", "Ոնոփրիոսի ճըդ-"),  # a letter before the word break (p632.057)
        ("Ընդէ՞ր խռովեցան", "Ընդէր խռովեցան"),  # the question mark
        ("զի մի՛ ոք", "զի մի ոք"),  # the emphasis mark
        ("սանել զնան. փոխ", "սանել զնա. փոխ"),  # a dropped last letter (p478.063)
        ("որպէս եդեալքդ են", "որպէս եդեալդ են"),  # the plural before the article
        ("Առաքես զոգի", "Առաքես զհոգի"),  # a letter added after the particle (p505.015)
        ("երկնից արքայութիւն", "երկնիցարքայութիւն"),  # two words joined
    ],
)
def test_codes_numbers_marks_joins_and_ends_count_at_every_tier(right: str, text: str) -> None:
    book = Lexicon([normalize(right)] * 5 + ["օրհնութիւն եդեալդ"])
    assert at(right, text, book) == 3


@pytest.mark.parametrize(
    "word, after, kept",
    [
        ("դկ", "․", True), ("ԴԿ", "", True), ("Դկ", "", True), ("այ", "․", True),
        ("Շբ", "․", True), ("Կիր", "․", True), ("Բշ", "", True), ("Գչ", "", True),
        ("ԺԱ", "․", True), ("Է", "․", True), ("1364", "", True), ("ա3", "", True),
        ("ԺԱ", " ", False), ("ժամ", "․", False), ("Ս", "․", False), ("Տ", "․", False),
        ("միջոցդ", "", False), ("՚ի", "", False),
    ],
)
def test_protected_words(word: str, after: str, kept: bool) -> None:
    assert tiers.protected(word, after) is kept


def test_a_protected_word_in_either_text_compares_exactly() -> None:
    # an ordinary word's case is forgiven; a weekday code's is not, even when the other
    # text reads it as something else
    assert at("Կիր․ ԴՁ․", "կիր․ ԴՁ․") == 3
    assert at("Կիրակէ", "կիրակէ") == 1


# ------------------------------------------------------------------ the obvious slip

BOOK = Lexicon(
    ["աստուածային փառաց"] * 3 + ["աստուածային"] + ["ողորմութեան տեառն"] * 4
)


def test_one_letter_inside_a_word_the_book_knows_is_forgiven_at_reading() -> None:
    assert at("աստուածային փառաց", "աստուածաին փառաց", BOOK) == 2  # dropped
    assert at("ողորմութեան տեառն", "ողորմոթեան տեառն", BOOK) == 2  # changed
    assert at("ողորմութեան տեառն", "ողորմութեեան տեառն", BOOK) == 2  # added
    # the shortest word and the changes nearest its ends the guards allow: 5 letters,
    # after its first letter, 3 or 2 letters before its end
    assert at("տեառն", "տառն", BOOK) == 2
    assert at("փառաց", "փաղաց", BOOK) == 2
    assert wrong("search", "ողորմութեան", "ողորմոթեան", BOOK)
    assert not wrong("reading", "ողորմութեան", "ողորմոթեան", BOOK)


def test_without_the_book_nothing_is_forgiven() -> None:
    assert at("աստուածային փառաց", "աստուածաին փառաց") == 3


@pytest.mark.parametrize(
    "right, text, why",
    [
        ("աստուածային", "ստուածային", "the first letter"),
        ("աստուածային", "աստուածայի", "the last letter"),
        ("աստուածային", "աստուածայն", "the second to last letter"),
        ("աստուածային", "աստուաձաին", "two letters away"),
        ("աստուածային փառաց", "աստուածաին փաղաց", "two slips in one line"),
        ("Աստուածային", "Աստուածաին", "a capital: maybe a name"),
        ("աստուածային", "աստուածային փառաց", "a word added"),
    ],
)
def test_what_is_not_an_obvious_slip(right: str, text: str, why: str) -> None:
    assert at(right, text, BOOK) == 3, why


def test_short_words_are_never_forgiven() -> None:
    book = Lexicon(["որպէս"] * 5 + ["ասէ"] * 5)
    assert at("ասէ", "աէ", book) == 3
    assert at("որպէս", "որէս", book) == 2


def test_the_book_must_vouch_for_the_right_word_and_not_know_the_wrong_one() -> None:
    rare = Lexicon(["աստուածային"] * 2)
    assert at("աստուածային", "աստուածաին", rare) == 3  # seen twice only
    known = Lexicon(["աստուածային"] * 3 + ["աստուածաին"])
    assert at("աստուածային", "աստուածաին", known) == 3  # the wrong form is a word too
    two = Lexicon(["աստուածային"] * 3 + ["աստուածախն"])
    assert at("աստուածային", "աստուածաին", two) == 3  # two words one letter away


def test_the_lines_own_text_is_left_out_of_the_book() -> None:
    own = "աստուածաին փառաց"  # the machine text, wrong: its form isn't evidence
    book = Lexicon(["աստուածային"] * 3 + [own])
    assert at("աստուածային փառաց", own, book) == 3
    assert at("աստուածային փառաց", own, book, own=own) == 2
    # nor is the right form counted from the line itself
    line = "աստուածային աստուածային աստուածային աստուածաին"
    assert book.seen("աստուածային", own=line) == 0


def test_the_tiers_nest() -> None:
    pairs = [
        ("աստուածային փառաց", "աստուածաին փառաց"),
        ("դկ․ Որ", "գկ․ Որ"),
        ("նոցա։ Եւ", "նոցա Եւ"),
        ("նոցա։ Եւ", "նոցա։ Եւ"),
    ]
    for right, text in pairs:
        n = at(right, text, BOOK)
        flags = [wrong(t, normalize(right), normalize(text), BOOK) for t in tiers.TIERS]
        assert flags == [i < n for i in range(3)]
        assert flags == sorted(flags, reverse=True)  # wrong at a looser tier: at all stricter
