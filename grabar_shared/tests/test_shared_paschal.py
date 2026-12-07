"""The taregir closed form (grabar_shared.paschal)."""

from __future__ import annotations

import pytest

from grabar_shared.paschal import (ALPHABET, CYCLE, EASTER_LETTERS, easter_letter,
                                   julian_easter, taregir)


@pytest.mark.parametrize("year, letters", [
    # p.640's worked examples: the first row's first and second cells, its last, and the
    # second row's first
    (1909, "Ը"), (1910, "Ռ"), (1927, "Յ"), (1928, "ԽԼ"),
    # the table's last cell (p.641; p.640's text prints «ՈՉ», a misprint: corpus/TYPOS.md)
    (2440, "ՈՇ"),
])
def test_the_books_examples(year, letters) -> None:
    assert taregir(year) == letters


def test_the_alphabet() -> None:
    assert len(ALPHABET) == 36 and len(set(ALPHABET)) == 36
    assert EASTER_LETTERS[0] == "Ա" and EASTER_LETTERS[-1] == "Փ" and ALPHABET[-1] == "Ք"


def test_the_letter_is_the_easter_date() -> None:
    # Ա is March 22, Ժ March 31, Ի April 1, Փ April 25 (the Vol II sections' Easters)
    for year in range(1909, 1909 + CYCLE):
        month, day = julian_easter(year)
        k = (day - 22) if month == 3 else (day + 9)
        assert easter_letter(year) == EASTER_LETTERS[k]
    # Orthodox Easter 2025 was April 20 Gregorian, April 7 Julian: Ձ
    assert julian_easter(2025) == (4, 7) and easter_letter(2025) == "Ձ"


def test_the_cycle_repeats_after_532_years() -> None:
    first = [taregir(y) for y in range(1909, 1909 + CYCLE)]
    assert first == [taregir(y + CYCLE) for y in range(1909, 1909 + CYCLE)]
    assert taregir(2441) == taregir(1909) == "Ը"  # p.640: 2441 starts over
    # every Easter letter occurs in a cycle, and no shorter period repeats it
    assert set("".join(first)) == set(ALPHABET)
    assert all(first != first[p:] + first[:p] for p in range(1, CYCLE))


def test_a_leap_year_has_the_next_letter_first() -> None:
    for year in range(1909, 1909 + CYCLE):
        t = taregir(year)
        if year % 4:
            assert len(t) == 1
        else:
            assert len(t) == 2 and ALPHABET.index(t[0]) == ALPHABET.index(t[1]) + 1
    assert taregir(2100) == "ՍՌ"  # Julian: 2100 is a leap year


def test_after_pe_comes_ke() -> None:
    leap_pe = [y for y in range(1909, 1909 + CYCLE) if y % 4 == 0 and easter_letter(y) == "Փ"]
    assert leap_pe and all(taregir(y) == "ՔՓ" for y in leap_pe)
    assert 2268 in leap_pe  # the one ՔՓ cell of p.641
    assert all("Ք" not in taregir(y) for y in range(1909, 1909 + CYCLE) if y % 4)
