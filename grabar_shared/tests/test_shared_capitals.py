"""The capital rule (grabar_shared.capitals): where a capital sits, which letter a reading
gives it, putting one in, and its status."""

from __future__ import annotations

import pytest
from grabar_shared import capitals as caps


@pytest.mark.parametrize(
    "text, pos, letter",
    [
        ("Չորս տէր", 0, "Չ"),
        ("6․ ՀԻՆԳՇԱԲԱԹ", 3, "Հ"),  # a day heading: after the numeral, no special case
        ("— Շաբաթ", 2, "Շ"),  # leading punctuation is skipped
        ("(որս", 1, None),  # the capital read as "(": the first letter is small
        ("րկրորդ", 0, None),  # a reading that lost its capital
        ("12 ․ ", None, None),  # no letter at all
        ("", None, None),
    ],
)
def test_position_and_letter(text: str, pos: int | None, letter: str | None) -> None:
    assert caps.position(text) == pos
    assert caps.letter(text) == letter


def test_letter_of_no_reading() -> None:
    assert caps.letter(None) is None


def test_put_replaces_a_capital_and_goes_in_front_of_a_small_letter() -> None:
    assert caps.put("Չորս", "Զ") == "Զորս"
    assert caps.put("6․ ՀԻՆԳ", "Ե") == "6․ ԵԻՆԳ"
    assert caps.put("րկրորդ", "Ե") == "Երկրորդ"
    assert caps.put("6․ ", "Ե") == "6․ Ե"


@pytest.mark.parametrize(
    "letters, want",
    [
        ({"typed": "Ա", "tess-calfa-n": "Բ"}, "typed"),  # typed wins
        ({"typed": "Ա", "tess-calfa-n": "Բ", "draft": "Ա"}, "typed"),  # the draft gives it
        ({"typed": "Ի", "draft": "Կ"}, "flagged"),  # "1 Կ…": the draft's capital read as 1
        ({"typed": "Ի", "draft": None}, "flagged"),  # the draft lost its capital
        ({"tess-calfa-n": "Ա", "paddle-calfa-tiny": "Ա", "draft": "Ա"}, "agreed"),
        ({"tess-calfa-n": "Ա", "paddle-calfa-tiny": "Ա", "draft": "Ի"}, "flagged"),
        ({"tess-calfa-n": "Ա", "paddle-calfa-tiny": None, "draft": "Ա"}, "flagged"),
        ({"typed": None, "tess-calfa-n": "Ա", "draft": "Ա"}, "agreed"),  # no typed letter
        ({}, "flagged"),
    ],
)
def test_status(letters: dict, want: str) -> None:
    assert caps.status(letters) == want
