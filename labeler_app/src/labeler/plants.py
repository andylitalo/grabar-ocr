"""Plants (docs/phase_12_hosted_labeler.md, "Audit: gold lines and plants"): a realistic
corruption of a package line's prefill, applied on the server when a claim is made, and
scored by whether the change was undone.

The types are the engines' actual error kinds that need no typed answer. The mix is
uniform over the types that apply to a line, then over the places in it (maintainer,
2026-12-04: the measured mix of types 1–2 is computed before R0 and replaces it). The
texts are folded (``grabar_shared.text.fold``), as prefills and saves are stored.

**Retired: dropped-apostrophe** (maintainer, 2026-12-06). Saves are stored with the
``՚ի`` rule (``grabar_shared.text.normalize``), which would put most such plants back by
itself, so no new one is placed. One placed before keeps scoring as it did (the save is
scored before the rule, ``claims.score_plants``), and its reveal keeps its note.
"""

from __future__ import annotations

import difflib
import random
import re
from dataclasses import dataclass

# A hymn's tone code, folded: a lowercase tone letter, a second letter, the dot
# (dev/ocr_eval/routing.py, HYMN_TONE_CODE, on folded text).
TONE_CODE = re.compile(r"(?:^|(?<=[\s․,։]))([աբգդ])([ձկյՁԿՉԶ])․(?=\s|$)")
TONE_FIRST = "աբգդ"
TONE_SECOND = ("ձկյ", "ՁԿՉԶ")  # a second letter is swapped for another of its own case
# The engines' confusions (Phase 11's v3 rules): each letter and what it is misread as.
CONFUSABLE = {
    "Չ": "ՁԶ",
    "Ձ": "ՉԶ",
    "Զ": "ՉՁ",
    "չ": "շ",
    "շ": "չ",
    "զ": "ղ",
    "ղ": "զ",
    "է": "ե",
    "ե": "է",
    "գ": "դ",
    "դ": "գ",
}
FULL_STOP = "։"

TYPES = ("tone-code", "confusable", "missing-full-stop")  # placed on new claims
RETIRED = ("dropped-apostrophe",)  # no longer placed; old ones are scored and revealed

# What the end-of-page reveal says about each type ("what to look for"), retired ones too.
NOTES = {
    "tone-code": "Tone codes like բձ․ or դկ․ are easy to misread: check both letters "
    "against the page.",
    "confusable": "Some letters look alike in this type: Չ, Ձ and Զ; չ and շ; զ and ղ; "
    "է and ե; գ and դ. Check each one against the page.",
    "dropped-apostrophe": "The apostrophe of ՚ի is small and easy to miss: check that "
    "every one printed is in the line.",
    "missing-full-stop": "Check the end of each sentence for the full stop ։.",
}


@dataclass(frozen=True)
class Plant:
    type: str
    pos: int  # where the change starts in the planted text
    original: str  # the span as the prefill had it
    planted: str  # the span as shown

    def apply(self, text: str) -> str:
        assert text[self.pos : self.pos + len(self.original)] == self.original
        return text[: self.pos] + self.planted + text[self.pos + len(self.original) :]


def _second(c: str) -> str:
    return next(group for group in TONE_SECOND if c in group)


def _places(text: str) -> dict[str, list[tuple[int, str, list[str]]]]:
    """Per type, the places it can go: ``(pos, original, [possible planted spans])``."""
    out: dict[str, list] = {t: [] for t in TYPES}
    for m in TONE_CODE.finditer(text):
        out["tone-code"].append(
            (m.start(1), m.group(1), [c for c in TONE_FIRST if c != m.group(1)])
        )
        out["tone-code"].append(
            (m.start(2), m.group(2), [c for c in _second(m.group(2)) if c != m.group(2)])
        )
    tone_letters = {p for p, _, _ in out["tone-code"]}
    for i, c in enumerate(text):
        if c in CONFUSABLE and i not in tone_letters:
            out["confusable"].append((i, c, list(CONFUSABLE[c])))
        elif c == FULL_STOP:
            out["missing-full-stop"].append((i, c, [""]))
    return {t: v for t, v in out.items() if v}


def draw(text: str, rng: random.Random) -> Plant | None:
    """A plant for ``text``: a type, uniform over those that apply, then a place and a
    change, uniform. None if no type applies."""
    places = _places(text)
    if not places:
        return None
    kind = rng.choice(sorted(places))
    pos, original, options = rng.choice(places[kind])
    return Plant(kind, pos, original, rng.choice(options))


def _aligned(shown: str, start: int, end: int, submitted: str) -> tuple[int, int] | None:
    """The span of ``submitted`` that aligns with ``shown[start:end]`` (an empty span: the
    insertion point), or None if nothing aligns."""
    lo = hi = None
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, shown, submitted, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            a, b = max(i1, start), min(i2, end)
            if a < b or (start == end and i1 <= start <= i2):
                a, b = (a, b) if a < b else (start, start)
                lo = j1 + a - i1 if lo is None else min(lo, j1 + a - i1)
                hi = j1 + b - i1 if hi is None else max(hi, j1 + b - i1)
        elif (tag == "insert" and start <= i1 <= end) or (
            tag != "insert" and (i1 < end and i2 > start or (start == end and i1 <= start < i2))
        ):
            lo = j1 if lo is None else min(lo, j1)
            hi = j2 if hi is None else max(hi, j2)
    return None if lo is None else (lo, hi)


def caught(shown: str, plant: Plant, submitted: str) -> bool:
    """Whether ``submitted`` undid ``plant`` in ``shown`` (the planted reading it started
    from): the part of the submission that aligns with the planted span reads as the
    original again."""
    span = _aligned(shown, plant.pos, plant.pos + len(plant.planted), submitted)
    got = "" if span is None else submitted[span[0] : span[1]]
    if plant.planted:
        return plant.original in got and plant.planted not in got
    return plant.original in got


def revert(shown: str, plant: Plant, submitted: str) -> str:
    """``submitted`` with a missed ``plant`` taken out again (its aligned span put back to
    the original); unchanged if the plant was caught or can't be found."""
    if caught(shown, plant, submitted):
        return submitted
    if not plant.planted:  # a dropped character: put it back where its place maps to
        for tag, i1, i2, j1, _ in difflib.SequenceMatcher(
            None, shown, submitted, autojunk=False
        ).get_opcodes():
            if tag == "equal" and i1 <= plant.pos <= i2:
                j = j1 + plant.pos - i1
                return submitted[:j] + plant.original + submitted[j:]
        return submitted
    span = _aligned(shown, plant.pos, plant.pos + len(plant.planted), submitted)
    if span is None or submitted[span[0] : span[1]] != plant.planted:
        return submitted
    return submitted[: span[0]] + plant.original + submitted[span[1] :]


def shared_map(options: list[str]) -> list[dict[int, int]]:
    """For each option, ``{position in options[0]: position in it}`` over the characters
    every option shares with ``options[0]`` (difflib's equal blocks)."""
    first = options[0]
    maps = []
    for o in options:
        m: dict[int, int] = {}
        for tag, i1, i2, j1, _ in difflib.SequenceMatcher(
            None, first, o, autojunk=False
        ).get_opcodes():
            if tag == "equal":
                m.update({i: j1 + i - i1 for i in range(i1, i2)})
        maps.append(m)
    return maps


def draw_shared(options: list[str], rng: random.Random) -> tuple[Plant, list[int]] | None:
    """A plant in the part every option shares (maintainer, 2026-12-04): drawn on
    ``options[0]`` among the places whose characters every option has in the same
    alignment, with its position in each option. None if there is no such place."""
    maps = shared_map(options)
    shared = set.intersection(*(set(m) for m in maps))
    places = {
        kind: [pl for pl in v if all(i in shared for i in range(pl[0], pl[0] + len(pl[1])))]
        for kind, v in _places(options[0]).items()
    }
    places = {k: v for k, v in places.items() if v}
    if not places:
        return None
    kind = rng.choice(sorted(places))
    pos, original, changes = rng.choice(places[kind])
    plant = Plant(kind, pos, original, rng.choice(changes))
    return plant, [m[pos] for m in maps]


def apply_at(plant: Plant, text: str, pos: int) -> str:
    """``plant`` applied to ``text`` at ``pos`` (its place in that option)."""
    return Plant(plant.type, pos, plant.original, plant.planted).apply(text)
