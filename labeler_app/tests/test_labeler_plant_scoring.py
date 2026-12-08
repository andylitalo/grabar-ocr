"""Plant scoring by edit distance (maintainer, 2026-12-06; Phase 12, "Audit: gold lines
and plants"): a plant is caught iff the save is closer, in edit distance, to the shown
text with the plant's original put back than to the shown text, for every type. A tie is
a miss. And the export's revert of a missed plant: a line-end ``։`` when the save also
edits the line's last letter (#108's review, F5), and a swapped letter kept with an edit
beside it, which the alignment alone left in."""

from __future__ import annotations

import random

import pytest

from labeler import plants

LINE = "Հարց աձ․ Եւ ասէ տէր Աստուած։"
# one plant of each type on LINE: (plant, a third letter for a partial fix)
PLANTS = {
    "tone-code": (plants.Plant("tone-code", 6, "ձ", "կ"), "յ"),
    "confusable": (plants.Plant("confusable", 14, "է", "ե"), "ի"),
    "missing-full-stop": (plants.Plant("missing-full-stop", 27, "։", ""), "․"),
    "dropped-letter": (plants.Plant("dropped-letter", 22, "տ", ""), "զ"),
}


def _sub(text: str, i: int, c: str) -> str:
    return text[:i] + c + text[i + 1 :]


@pytest.fixture(params=sorted(PLANTS))
def case(request) -> tuple[plants.Plant, str, str, str]:
    """A plant, its shown text, the original line and a third letter."""
    plant, third = PLANTS[request.param]
    shown = plant.apply(LINE)
    places = plants._places(LINE)[plant.type]
    assert any(pos == plant.pos and plant.planted in ch for pos, _, ch in places)
    return plant, shown, LINE, third


def test_the_places_cover_every_type() -> None:
    assert set(PLANTS) == set(plants.TYPES)


def test_an_exact_restore_is_caught(case) -> None:
    plant, shown, line, _ = case
    assert plants.caught(shown, plant, line)
    assert plants.revert(shown, plant, line) == line


def test_a_restore_with_an_edit_beside_it_is_caught(case) -> None:
    plant, shown, line, _ = case
    before = _sub(line, plant.pos - 1, "ֆ")  # the letter before the place changed
    assert plants.caught(shown, plant, before)
    assert plants.revert(shown, plant, before) == before
    after = line[: plant.pos + 1] + "ֆ" + line[plant.pos + 1 :]  # a letter typed after it
    assert plants.caught(shown, plant, after)
    assert plants.revert(shown, plant, after) == after


def test_a_kept_plant_with_an_edit_beside_it_is_a_miss(case) -> None:
    plant, shown, line, _ = case
    saved = _sub(shown, plant.pos - 1, "ֆ")
    assert not plants.caught(shown, plant, saved)
    assert plants.revert(shown, plant, saved) == _sub(line, plant.pos - 1, "ֆ")


def test_a_kept_plant_with_a_change_far_away_is_a_miss(case) -> None:
    plant, shown, line, _ = case
    saved = _sub(shown, 0, "ֆ")  # Հարց → ֆարց, far from every place
    assert plant.pos >= 5
    assert not plants.caught(shown, plant, saved)
    assert plants.revert(shown, plant, saved) == _sub(line, 0, "ֆ")


def test_a_partial_fix_is_a_miss(case) -> None:
    """A third letter at the place (a confusable or tone-code letter changed to neither
    the planted nor the original one, or another character typed where one was dropped)
    is as far from the original as from the plant: a tie, so a miss. In the export a
    swapped letter keeps the contributor's letter (no span of the save reads as the
    plant); a dropped one is put back beside it, by #108's tie rule (the save hasn't the
    character beside the place)."""
    plant, shown, line, third = case
    saved = shown[: plant.pos] + third + shown[plant.pos + len(plant.planted) :]
    assert plants._lev(saved, line) == plants._lev(saved, shown) == 1
    assert not plants.caught(shown, plant, saved)
    if plant.planted:
        assert plants.revert(shown, plant, saved) == saved
    else:
        assert (
            plants.revert(shown, plant, saved)
            == line[: plant.pos + 1] + third + line[plant.pos + 1 :]
        )


def test_a_tie_is_a_miss() -> None:
    """A save at equal distance from the plant and from the original gives no sign it was
    undone, so it scores as a miss: here ս restored and the letter beside it deleted
    (``Ատուած``) is also the plant kept with ս changed to տ. Taking the miss keeps *c*
    from being overstated."""
    p = plants.Plant("dropped-letter", 1, "ս", "")
    shown = p.apply("Աստուած")
    assert shown == "Ատուած"
    saved = "Ասուած"  # ս restored, տ deleted; or the plant kept, տ changed to ս
    assert plants._lev(saved, "Աստուած") == plants._lev(saved, shown) == 1
    assert not plants.caught(shown, p, saved)
    assert plants.revert(shown, p, saved) == saved  # the save has ս beside the place


@pytest.mark.parametrize(
    "shown, plant, saved",
    [
        # difflib drew the restored letter away from its place and scored these as misses
        ("Եւ ասէ տեր", plants.Plant("confusable", 8, "է", "ե"), "Եւ ասէ տրէր"),
        ("Եւ ասէ տեր", plants.Plant("confusable", 8, "է", "ե"), "Եւ ասէ եէր"),
        ("Եղիսե", plants.Plant("confusable", 4, "է", "ե"), "Եղիեէ"),
        ("Փաաւորեալ", plants.Plant("dropped-letter", 2, "ռ", ""), "Փառաաւորեալ"),
        ("աա բաա", plants.Plant("dropped-letter", 1, "բ", ""), "աբա աաա"),
        ("տէր", plants.Plant("missing-full-stop", 3, "։", ""), "տէդ։"),
    ],
)
def test_a_restore_difflib_scored_as_a_miss_is_caught(shown, plant, saved) -> None:
    assert plants.caught(shown, plant, saved)
    assert plants.revert(shown, plant, saved) == saved  # never given the letter twice


def test_abab() -> None:
    """In ``աբաբ`` difflib scored an exact restore of the first բ as a miss, so the place
    was left out; by edit distance it is a place like any other."""
    assert (1, "բ") in [(i, c) for i, c, _ in plants._places("աբաբ")["dropped-letter"]]
    p = plants.Plant("dropped-letter", 1, "բ", "")
    shown = p.apply("աբաբ")
    assert shown == "աաբ"
    assert plants.caught(shown, p, "աբաբ")
    assert not plants.caught(shown, p, shown)
    assert plants.revert(shown, p, shown) == "աբաբ"


@pytest.mark.parametrize(
    "saved, found, exported",
    [
        ("տէր", False, "տէր։"),  # kept
        ("տէդ", False, "տէդ։"),  # kept, the last letter changed (F5)
        ("տէ", False, "տէ։"),  # kept, the last letter deleted (F5)
        ("տէրք", False, "տէր։ք"),  # kept, a letter added: ։ goes back at its place
        ("տէդ։", True, "տէդ։"),  # restored, the last letter changed
        ("տէ։", False, "տէ։"),  # a tie (or ր changed to ։): kept as saved, not doubled
    ],
)
def test_a_line_end_full_stop(saved: str, found: bool, exported: str) -> None:
    p = plants.Plant("missing-full-stop", 3, "։", "")
    shown = p.apply("տէր։")
    assert plants.caught(shown, p, saved) is found
    assert plants.revert(shown, p, saved) == exported


@pytest.mark.parametrize(
    "line, plant, saved, exported",
    [
        # the plant kept and a letter typed right beside it: difflib aligned the planted
        # letter with the typed one, so the export kept the plant
        (
            "մատուցանելոյ․ և ոչ",
            plants.Plant("confusable", 8, "ե", "է"),
            "մատուցանխէլոյ․ և ոչ",
            "մատուցանխելոյ․ և ոչ",
        ),
        (
            "մատուցանելոյ․ և ոչ",
            plants.Plant("confusable", 8, "ե", "է"),
            "մատուցանէբլոյ․ և ոչ",
            "մատուցանեբլոյ․ և ոչ",
        ),
        (
            "Աստուածածին զքեզ։",
            plants.Plant("confusable", 14, "ե", "է"),
            "Աստուածածին զքէպզ։",
            "Աստուածածին զքեպզ։",
        ),
        ("Սաղ․ ՃԹ․", plants.Plant("confusable", 2, "ղ", "զ"), "Սաեզ․ ՃԹ․", "Սաեղ․ ՃԹ․"),
        (
            "Առաքեալքն, զարդարեալք",
            plants.Plant("confusable", 11, "զ", "ղ"),
            "Առաքեալքն, հղարդարեալք",
            "Առաքեալքն, հզարդարեալք",
        ),
        ("Հարց աձ․ Եւ", plants.Plant("tone-code", 6, "ձ", "կ"), "Հարց ակմ․ Եւ", "Հարց աձմ․ Եւ"),
        ("Հարց աձ․ Եւ", plants.Plant("tone-code", 5, "ա", "գ"), "Հարց մգձ․ Եւ", "Հարց մաձ․ Եւ"),
    ],
)
def test_a_kept_swap_with_an_edit_beside_it_is_reverted(line, plant, saved, exported) -> None:
    shown = plant.apply(line)
    assert not plants.caught(shown, plant, saved)
    assert plants.revert(shown, plant, saved) == exported
    assert plants._lev(exported, line) < plants._lev(saved, line)


def test_a_tie_beside_a_swap_is_kept_as_saved() -> None:
    """The original typed beside the kept plant (``զքէզ`` saved as ``զքեէզ``) is as near
    the original as the plant: a miss, and no swap brings it nearer, so it stays."""
    p = plants.Plant("confusable", 2, "ե", "է")
    shown = p.apply("զքեզ")
    saved = "զքեէզ"
    assert plants._lev(saved, "զքեզ") == plants._lev(saved, shown) == 1
    assert not plants.caught(shown, p, saved)
    assert plants.revert(shown, p, saved) == saved


def _one_edit(text: str, rng: random.Random, lo: int, hi: int, keep: range) -> str:
    i = rng.randrange(max(lo, 0), min(hi, len(text)) + 1)
    op = rng.choice(("insert", "delete", "sub") if i < len(text) and i not in keep else ("insert",))
    c = rng.choice([x for x in "աբգդեզէթժիլխծկհձղճմյնշոչպջռսվտրցւփքօֆ" if x != text[i : i + 1]])
    if op == "insert":
        return text[:i] + c + text[i:]
    return text[:i] + ("" if op == "delete" else c) + text[i + 1 :]


@pytest.mark.parametrize("kind", ["confusable", "tone-code"])
def test_a_swap_revert_never_harms_the_save(kind: str) -> None:
    """For random saves near a swap plant (restored or kept, with one or two edits beside
    it or a third letter at the place): a caught save is returned as it is; a missed
    one is returned as it is or with one planted letter swapped back, never farther from
    the original; and a kept plant with one edit beside it, at a clear distance, is
    always reverted."""
    plant, third = PLANTS[kind]
    shown = plant.apply(LINE)
    rng = random.Random(kind)
    n = len(plant.planted)
    keep = range(plant.pos, plant.pos + n)
    for _ in range(3000):
        start = rng.choice((shown, LINE, shown[: plant.pos] + third + shown[plant.pos + n :]))
        saved = start
        for _ in range(rng.choice((1, 1, 2))):
            saved = _one_edit(saved, rng, plant.pos - 3, plant.pos + n + 3, keep)
        out = plants.revert(shown, plant, saved)
        if plants.caught(shown, plant, saved):
            assert out == saved
            continue
        assert plants._lev(out, LINE) <= plants._lev(saved, LINE), (saved, out)
        if out != saved:
            assert len(out) == len(saved)
            diff = [j for j in range(len(out)) if out[j] != saved[j]]
            assert len(diff) == 1 and saved[diff[0]] == plant.planted, (saved, out)
            assert out[diff[0]] == plant.original
            assert plants._lev(out, LINE) < plants._lev(saved, LINE)
        clear = plants._lev(saved, LINE) != plants._lev(saved, shown)
        if start == shown and clear and plants._lev(saved, shown) == 1:
            assert out != saved, saved


def _naive_lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def test_lev() -> None:
    """Leaving out the shared prefix and suffix first keeps the distance."""
    rng = random.Random(0)
    for _ in range(2000):
        a = "".join(rng.choice("աբգ ") for _ in range(rng.randrange(8)))
        b = "".join(rng.choice("աբգ ") for _ in range(rng.randrange(8)))
        assert plants._lev(a, b) == _naive_lev(a, b), (a, b)
    assert plants._lev("", "") == 0
    assert plants._lev("աբ", "") == plants._lev("", "աբ") == 2
    assert plants._lev("տէր", "տէդ") == 1
    assert plants._lev("աբգդ", "աբդ") == 1
    assert plants._lev("աբաբ", "բաբա") == 2
    assert plants._lev("Փառաաւորեալ", "Փաաւորեալ") == 2
