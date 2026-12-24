"""Plants (docs/phase_12_hosted_labeler.md, "Audit: gold lines and plants"): a realistic
corruption of a package line's prefill, applied on the server when a claim is made, and
scored by whether the change was undone.

The types are the engines' actual error kinds that need no typed answer. The mix is
uniform over the types that apply to a line, then over the places in it, with no
per-type weights (maintainer, 2026-12-08: the type mix can't be measured reliably, so *c*
is one rate pooled over the types' uniform mix; a new type joins the uniform draw). The
texts are folded (``grabar_shared.text.fold``), as prefills and saves are stored.

**Dropped-letter** (maintainer, 2026-12-06): a letter dropped inside a word, the
replacement for the dropped ``՚``. Its places are the letters with a letter on both
sides, except a letter beside the same letter (``նն``), a tone code's letters, and the
letters of a letter numeral before a dot (``ՃԺԸ․``, a chapter or psalm number). The
place must pass those checks in every option shown (``draw_shared``). Neither the fold
nor the ``՚ի`` rule can put the letter back: a letter beside a letter on both sides is no
part of a hyphen or a dash, Armenian letters have no canonical composition, and the
word keeps two letters or more, so no ի is left standing alone.

**Scoring** (maintainer, 2026-12-06): a plant is caught when the save is closer, in edit
distance (``lev``), to the shown text with the plant's original put back than to the
shown text, for every type. A tie is a miss: such a save is no nearer the original than
the plant, as a confusable or tone-code letter changed to a third letter is (``Չ``
planted as ``Ձ``, saved as ``Զ``). So an exact restore is always a catch, and an edit
next to the place doesn't turn a restore into a miss or a kept plant into a catch, as
difflib's alignment did; a save at equal distance from both is the only miss that could
be a restore, and the save alone can't tell those apart.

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

from grabar_shared import text as tx

from . import readings as rd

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
# How far either side of the place ``revert`` looks for a missed swap-type plant.
SWAP_WINDOW = 3
# The letter numerals, Ա (1) to Ռ (1000) in either case (``grabar_shared.text.NUMERALS``,
# as the fold's chapter-numeral rule; docs/backlog/bible_verse_lookup.md); a run of up to
# four of them before a dot is a chapter, verse-end or psalm number, and no dropped-letter
# plant goes in it.
NUMERAL = re.compile(rf"(?<![Ա-Ֆա-և])[{tx.NUMERALS}{tx.NUMERALS.lower()}]{{1,4}}(?=[․.])")

TYPES = (  # placed on new claims
    "tone-code",
    "confusable",
    "missing-full-stop",
    "dropped-letter",
)
RETIRED = ("dropped-apostrophe",)  # no longer placed; old ones are scored and revealed
# The types that change a line's letters (``grabar_shared.text.letters``): a book whose
# release bar counts letters counts only these in its letters bound's catch rate
# (maintainer, 2026-12-23). A missing full stop and a dropped ``՚`` change marks only.
LETTER_TYPES = ("tone-code", "confusable", "dropped-letter")
# The share of plants that change letters, per stratum, before a stratum's own plants
# measure it (``accuracy``'s projection): one draw per line of the Ճաշոց's seed bundle
# (2026-12-23), the only book whose bar counts letters. A type is drawn uniformly among
# those that apply, so a line with a full stop gets slightly fewer letters plants
# (accepted: c is a pooled-mix rate, maintainer, 2026-12-08).
LETTER_SHARE = {"single": 0.88, "multi": 0.95}

# What the end-of-page reveal says about each type ("what to look for"), retired ones too.
NOTES = {
    "tone-code": "Tone codes like բձ․ or դկ․ are easy to misread: check both letters "
    "against the page.",
    "confusable": "Some letters look alike in this type: Չ, Ձ and Զ; չ and շ; զ and ղ; "
    "է and ե; գ and դ. Check each one against the page.",
    "dropped-apostrophe": "The apostrophe of ՚ի is small and easy to miss: check that "
    "every one printed is in the line.",
    "missing-full-stop": "Check the end of each sentence for the full stop ։.",
    "dropped-letter": "A letter can go missing inside a word: check each word, letter "
    "by letter, against the page.",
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
    numerals = {i for m in NUMERAL.finditer(text) for i in range(m.start(), m.end())}
    for i, c in enumerate(text):
        if c in CONFUSABLE and i not in tone_letters:
            out["confusable"].append((i, c, list(CONFUSABLE[c])))
        elif c == FULL_STOP:
            out["missing-full-stop"].append((i, c, [""]))
        if i not in tone_letters and i not in numerals and _inside(text, i):
            out["dropped-letter"].append((i, c, [""]))
    return {t: v for t, v in out.items() if v}


def _inside(text: str, i: int) -> bool:
    """Whether a dropped-letter plant can go at ``i`` (module docstring): a letter with a
    different letter on both sides. (Its exact restore scores as a catch, as every
    plant's does under ``caught``.)"""
    if not 0 < i < len(text) - 1:
        return False
    left, c, right = text[i - 1 : i + 2]
    return {left, c, right} <= tx.LETTERS and c not in (left, right)


def draw(text: str, rng: random.Random) -> Plant | None:
    """A plant for ``text`` alone, as ``draw_shared`` draws one: a type, uniform over
    those that apply, then a place and a change, uniform. None if no type applies."""
    drawn = draw_shared([text], rng)
    return None if drawn is None else drawn[0]


Opcodes = list[tuple[str, int, int, int, int]]


def _aligned(ops: Opcodes, start: int, end: int) -> tuple[int, int] | None:
    """The span of the save that aligns with ``shown[start:end]`` (an empty span: the
    insertion point), or None if nothing aligns; ``ops`` are difflib's opcodes from the
    shown text to the save."""
    lo = hi = None
    for tag, i1, i2, j1, j2 in ops:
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


def _unplanted(shown: str, plant: Plant) -> str:
    """``shown`` (the planted reading) with the plant's original put back."""
    return shown[: plant.pos] + plant.original + shown[plant.pos + len(plant.planted) :]


def caught(shown: str, plant: Plant, submitted: str) -> bool:
    """Whether ``submitted`` undid ``plant`` in ``shown`` (the planted reading it started
    from): it is closer, in edit distance, to ``shown`` with the plant's original put back
    than to ``shown`` itself (maintainer, 2026-12-06). A tie is a miss."""
    return lev(submitted, _unplanted(shown, plant)) < lev(submitted, shown)


def revert(shown: str, plant: Plant, submitted: str) -> str:
    """``submitted`` with a missed ``plant`` taken out again; unchanged if the plant was
    caught or can't be found. Neither kind of plant is put back where that would leave the
    save farther from the original.

    A swapped letter (a confusable or tone-code plant) is put back where the save reads
    as the plant, if that brings the save closer to the original and no closer to the
    shown text (``_swap_back``).

    A dropped character is put back where its place maps to, if that brings the save
    closer (``lev``) to the shown text with the character in it, or leaves it as close
    and the save hasn't the character right beside the place. So it never leaves the
    save farther from the original, and a save that ties isn't given the character twice
    when it already has it beside the place. When no unchanged stretch of
    the save reaches the place (a line-end ``։`` with the line's last letter edited:
    ``տէր`` saved as ``տէդ`` or ``տէ``), it is tried at each edge of the edits that start
    or end there, and put back where that brings the save closest, if closer at all."""
    if caught(shown, plant, submitted):
        return submitted
    if not plant.planted:
        unplanted = _unplanted(shown, plant)
        before = lev(submitted, unplanted)
        ops = difflib.SequenceMatcher(None, shown, submitted, autojunk=False).get_opcodes()
        for tag, i1, i2, j1, _ in ops:
            if tag == "equal" and i1 <= plant.pos <= i2:
                j = j1 + plant.pos - i1
                reverted = submitted[:j] + plant.original + submitted[j:]
                after = lev(reverted, unplanted)
                # a tie: put back unless the save already has it right at the place
                beside = plant.original in (submitted[j - 1 : j], submitted[j : j + 1])
                return reverted if after < before or (after == before and not beside) else submitted
        best, closest = submitted, before
        for _, i1, i2, j1, j2 in ops:
            for i, j in ((i1, j1), (i2, j2)):
                reverted = submitted[:j] + plant.original + submitted[j:]
                if i == plant.pos and (after := lev(reverted, unplanted)) < closest:
                    best, closest = reverted, after
        return best
    return _swap_back(shown, plant, submitted)


def _swap_back(shown: str, plant: Plant, submitted: str) -> str:
    """A missed swap-type plant (a letter for a letter) put back in ``submitted``: the
    planted span swapped for the original where that brings the save closer (``lev``)
    to the shown text with the original in it and no closer to the shown text; else
    ``submitted`` as it is.

    The places tried are those of ``submitted`` that read as the planted span: the span
    the alignment gives (``_aligned``), the edges of the edits that touch the place, and
    ``SWAP_WINDOW`` characters either side of the place and of where it maps to (the
    place shifted by the difference in length). The alignment alone misses the plant when
    an edit sits right beside it (``մատուցանէլոյ`` saved as ``մատուցանխէլոյ``, difflib
    aligning the planted ``է`` with the typed ``խ``). A swap must also leave the save no
    closer to the shown text: swapping a letter the contributor typed (``Մէսե``, planted
    from ``Մեսե``, saved as ``Մծսէ``: a third letter at the place and the last ``ե``
    corrected to ``է``) would bring it closer, undoing their edit. So a third letter at
    the place (a partial fix) or a deleted plant is kept as saved. One swap changes a
    distance by one at most, so every swap made brings the save exactly one closer to the
    original; among the places that qualify, the aligned span wins, then the one nearest
    the place."""
    n = len(plant.planted)
    unplanted = _unplanted(shown, plant)
    before = lev(submitted, unplanted)
    seen = lev(submitted, shown)
    start, end = plant.pos, plant.pos + n
    ops = difflib.SequenceMatcher(None, shown, submitted, autojunk=False).get_opcodes()
    span = _aligned(ops, start, end)
    aligned = span[0] if span is not None and span[1] - span[0] == n else None
    mapped = start + len(submitted) - len(shown)  # where the place lands if edited before it
    near = {aligned} if aligned is not None else set()
    for tag, i1, i2, j1, j2 in ops:
        if i1 <= end and i2 >= start:  # the opcode touches the place
            near |= {j1, j2 - n, j1 + start - i1}
            if tag != "equal":
                near |= {j1 - n, j2}
    for centre in (start, mapped):
        near |= set(range(centre - SWAP_WINDOW, centre + SWAP_WINDOW + 1))
    best, rank = submitted, None
    for j in sorted(j for j in near if 0 <= j <= len(submitted) - n):
        if submitted[j : j + n] != plant.planted:
            continue
        reverted = submitted[:j] + plant.original + submitted[j + n :]
        if lev(reverted, unplanted) >= before or lev(reverted, shown) < seen:
            continue
        key = (j != aligned, min(abs(j - start), abs(j - mapped)))
        if rank is None or key < rank:
            best, rank = reverted, key
    return best


def lev(a: str, b: str) -> int:
    """The Levenshtein distance between ``a`` and ``b``: insertions, deletions and
    substitutions, each costing 1. A prefix or suffix the two share is left out first,
    which leaves the distance as it is."""
    n = min(len(a), len(b))
    k = next((i for i in range(n) if a[i] != b[i]), n)
    a, b = a[k:], b[k:]
    n = min(len(a), len(b))
    k = next((i for i in range(n) if a[-1 - i] != b[-1 - i]), n)
    a, b = a[: len(a) - k], b[: len(b) - k]
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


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


def draw_shared(
    options: list[str], rng: random.Random, types: tuple[str, ...] | None = None
) -> tuple[Plant, list[int]] | None:
    """A plant in the part every option shares (maintainer, 2026-12-04): drawn on
    ``options[0]`` among the places whose characters every option has in the same
    alignment, with its position in each option. None if there is no such place.

    A dropped-letter place must also be one in every option (``_inside``): its
    neighbours there can differ. And for every type, a change is kept only if the fold
    (``grabar_shared.text.fold``) leaves each planted option as it is and an exact
    restore of each option, folded, still scores as a catch, so no fold rule, now or
    added later (a numeral's case, spaces), changes a plant the contributor kept or
    one they undid. ``types``: draw only among these types (all of ``TYPES`` if None).

    A practice plant (``labeler.practice``) passes the line's answer key as the last of
    ``options``, unshown: the place must then be one the key shares, so undoing the plant
    gives the key there."""
    maps = shared_map(options)
    shared = set.intersection(*(set(m) for m in maps))

    def folds_alone(kind: str, pos: int, original: str, change: str) -> bool:
        """The fold leaves each planted option as it is, and an exact restore of each
        option, folded, still scores as a catch."""
        for o, m in zip(options, maps):
            plant = Plant(kind, m[pos], original, change)
            planted = plant.apply(o)
            if tx.fold(planted) != planted or not caught(planted, plant, tx.fold(o)):
                return False
        return True

    places: dict[str, list] = {}
    for kind, v in _places(options[0]).items():
        if types is not None and kind not in types:
            continue
        for pos, original, changes in v:
            if not all(i in shared for i in range(pos, pos + len(original))):
                continue
            if kind == "dropped-letter" and not all(
                _inside(o, m[pos]) for o, m in zip(options[1:], maps[1:])
            ):
                continue
            kept = [c for c in changes if folds_alone(kind, pos, original, c)]
            if kept:
                places.setdefault(kind, []).append((pos, original, kept))
    if not places:
        return None
    kind = rng.choice(sorted(places))
    pos, original, changes = rng.choice(places[kind])
    plant = Plant(kind, pos, original, rng.choice(changes))
    return plant, [m[pos] for m in maps]


def apply_at(plant: Plant, text: str, pos: int) -> str:
    """``plant`` applied to ``text`` at ``pos`` (its place in that option)."""
    return Plant(plant.type, pos, plant.original, plant.planted).apply(text)


def _shown(s: dict, prefill: str | None) -> tuple[str, int] | None:
    """The planted text a submission started from, and the plant's place in it: the
    plant's scored ``shown``, else the option picked (or, typed, the closest), else the
    prefill with the plant put back in (a retired region's package line is gone)."""
    if s["shown"] is not None:
        return s["shown"], s["shown_pos"]
    at = s["plant_at"] or {}
    if s["options"]:
        o = next((o for o in s["options"] if o["key"] == s["pick"]), None)
        o = o or rd.closest(s["options"], tx.fold(s["raw_text"]))  # as score_plants matches
        return None if o["key"] not in at else (o["text"], at[o["key"]])
    if prefill is not None:
        for pos in sorted(set(at.values())):
            if prefill[pos : pos + len(s["original"])] == s["original"]:
                return prefill[:pos] + s["planted"] + prefill[pos + len(s["original"]) :], pos
    return None


def unplant(s: dict, prefill: str | None) -> tuple[str, str]:
    """A submission's ``text`` and ``raw_text`` with a missed plant reverted, for the
    export (``export._read``), a report's current text (``adjudicate._current``) and an
    audit item's change (``adjudicate.items``).
    ``s`` is the submission joined with its plant (``plant_type``, ``original``,
    ``planted``, ``plant_at``, ``shown``, ``shown_pos``) and its package line
    (``options``, ``pick``). The plant is judged on the save as given (folded with
    today's fold, before the ``՚ի`` rule), as it was scored (``claims.score_plants``), so
    the rule never hides one. The raw text is reverted the same way; if its fold still
    differs from the reverted text, the reverted (folded) text stands for it, so no plant
    is left in either. The returned text is folded only; the caller applies the ``՚ի``
    rule (``grabar_shared.text.normalize``)."""
    text, raw = tx.fold(s["raw_text"]), s["raw_text"]
    got = None if s["plant_type"] is None else _shown(s, prefill)
    if got is None:
        return text, raw
    shown, pos = got
    if shown[pos : pos + len(s["planted"])] != s["planted"]:
        return text, raw
    plant = Plant(s["plant_type"], pos, s["original"], s["planted"])
    new = revert(shown, plant, text)
    if new == text:
        return text, raw
    new_raw = revert(shown, plant, raw)
    return new, (new_raw if tx.fold(new_raw) == new else new)
