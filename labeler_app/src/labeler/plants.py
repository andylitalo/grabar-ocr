"""Plants (docs/phase_12_hosted_labeler.md, "Audit: gold lines and plants"): a realistic
corruption of a package line's prefill, applied on the server when a claim is made, and
scored by whether the change was undone.

The types are the engines' actual error kinds that need no typed answer. The mix is
uniform over the types that apply to a line, then over the places in it (maintainer,
2026-12-04: the measured mix of types 1–2 is computed before R0 and replaces it). The
texts are folded (``grabar_shared.text.fold``), as prefills and saves are stored.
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
APOSTROPHE, FULL_STOP = "՚", "։"

TYPES = ("tone-code", "confusable", "dropped-apostrophe", "missing-full-stop")

# What the end-of-page reveal says about each type ("what to look for").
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
        elif c == APOSTROPHE:
            out["dropped-apostrophe"].append((i, c, [""]))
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


def caught(shown: str, plant: Plant, submitted: str) -> bool:
    """Whether ``submitted`` undid ``plant`` in ``shown`` (the planted prefill): the part
    of the submission that aligns with the planted span reads as the original again."""
    start, end = plant.pos, plant.pos + len(plant.planted)
    seg = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, shown, submitted, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            lo, hi = max(i1, start), min(i2, end)
            if lo < hi:
                seg.append(submitted[j1 + lo - i1 : j1 + hi - i1])
        elif tag == "insert":
            if start <= i1 <= end:
                seg.append(submitted[j1:j2])
        elif i1 < end and i2 > start or (start == end and i1 <= start < i2):
            seg.append(submitted[j1:j2])
    got = "".join(seg)
    if plant.planted:
        return plant.original in got and plant.planted not in got
    return plant.original in got
