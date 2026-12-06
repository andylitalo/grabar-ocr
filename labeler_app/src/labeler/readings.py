"""What a pass-A line shows (docs/phase_12_hosted_labeler.md, "The labeling screen":
the pick screen is pass A's review screen; maintainer, 2026-12-04).

**Options.** One rule for every package line: the trio's distinct readings (folded, in
corrector order); when that leaves fewer than two, one raw engine reading that differs
from them (tess-calfa-n or paddle-calfa-tiny; when both differ, the line's own draw
``u_engine`` picks). An engine reading is taken with the ``՚ի`` rule applied
(``grabar_shared.text.apostrophe_i``), as the trio's are and as a save is stored, so one
that differs from the trio's only by that ``՚`` adds no option (maintainer, 2026-12-06:
it would draw attention to a difference the save normalizes anyway). The trio's readings
and the prefill already satisfy the rule: they come from the correctors' ``+rules``
files, and on the frozen run none of the 14,127 prefills changes under it. A drop-cap
capital the readers disagree on adds a variant of the agreed reading (when the trio disagree, their majority reading, else one chosen by the
line's draw ``u_engine``: ``capital_base``) for each reader's letter as its capital
(``grabar_shared.capitals.put``: it replaces the first letter when that is uppercase,
else goes in front of it). A typed capital the draft gives wins: ``load`` puts it into
every other reading (``put_typed``), and it isn't flagged; one the draft doesn't give is
flagged, and offered as a variant like any reader's letter. An engine reading with a
character outside the allowlist isn't offered (the other engine's is, if it differs); a
trio reading with one is, and picking it saves the line as ``invalid`` (unlisted
character), for the admin list. A line with one option
shows that option alone; a line with none (no reading at all) is typed in the box.

Marks are computed on the options as read, before any plant, and shifted by the plant's
edit, so a plant never moves a mark (``planted_marks``).

**Highlight.** Each option is marked wherever it differs from any other option: the
union of difflib's differing spans against each of them.

A region's ``readings`` (stored at ``load``) is ``{"trio": {reader: text|null},
"engines": {engine: text|null}}``, folded; ``capital`` is ``{"pos": int, "letters":
{reader: letter|null}}`` or null: the readers ``tess-calfa-n``, ``paddle-calfa-tiny`` and
``draft`` (the prefill's own), or ``typed`` and ``draft`` (``labeler_app/seed/build.py``).
Neither leaves the server whole: only the shown, shuffled options do, under opaque keys.
"""

from __future__ import annotations

import difflib
import random
from collections import Counter

from grabar_shared import capitals as caps
from grabar_shared import text as tx

ENGINE_SPLIT = 0.5  # u_engine below this: the first engine with a differing reading


def capital_flagged(capital: dict | None) -> bool:
    """A capital the readers disagree on: their letters differ, or one has none
    (``grabar_shared.capitals.status``; a typed capital is flagged only when the draft
    doesn't give it)."""
    return bool(capital) and caps.status(capital["letters"]) == "flagged"


def put_typed(text: str | None, capital: dict | None) -> str | None:
    """``text`` with a typed capital put in, when the draft gives the same letter (status
    ``typed``: it wins over every other reader); unchanged otherwise. A typed capital the
    draft doesn't give is flagged, and offered among the options instead (maintainer,
    2026-12-04)."""
    letters = (capital or {}).get("letters", {})
    typed = letters.get(caps.TYPED)
    if not text or not typed or caps.status(letters) != "typed" or caps.letter(text) == typed:
        return text
    return caps.put(text, typed)


def capital_base(trio: dict, out: list[tuple[str, str]], u: float | None) -> str:
    """The reading a capital's variants are built on: the trio's majority reading, else
    (no majority) one of the distinct readings chosen by the line's draw ``u``, so it
    isn't always the first corrector's."""
    votes = Counter(t for t in trio.values() if t)
    if votes:
        best, n = votes.most_common(1)[0]
        if n >= 2 or len(votes) == 1:
            return best
    texts = [t for t, _ in out]
    return texts[min(len(texts) - 1, int((u or 0.0) * len(texts)))]


def compose(
    readings: dict,
    prefill: str | None,
    u_engine: float | None,
    capital: dict | None = None,
) -> list[tuple[str, str]]:
    """The options of one line, before shuffling: ``(text, source)`` pairs, distinct.
    ``source`` (private) is ``trio``, ``engine:<name>``, ``capital:<letter>`` or
    ``prefill`` (a region with no stored readings: a bad-crop fix's successor)."""
    out: list[tuple[str, str]] = []

    def add(text: str | None, src: str) -> None:
        if text and all(text != t for t, _ in out):
            out.append((text, src))

    trio = readings.get("trio") or {}
    for t in trio.values():
        add(t, "trio")
    if not trio:
        add(prefill, "prefill")
    if capital_flagged(capital) and out:
        base = capital_base(trio, out, u_engine)
        for letter in dict.fromkeys(v for v in capital["letters"].values() if v):
            add(caps.put(base, letter), f"capital:{letter}")
    if len(out) < 2:
        engines = {e: tx.apostrophe_i(t) for e, t in (readings.get("engines") or {}).items() if t}
        differ = [
            (t, e) for e, t in engines.items() if all(t != o for o, _ in out) and not tx.unlisted(t)
        ]
        if differ:
            i = 0 if len(differ) == 1 or u_engine is None or u_engine < ENGINE_SPLIT else 1
            add(differ[i][0], f"engine:{differ[i][1]}")
    return out


def marks(texts: list[str]) -> list[list[list[int]]]:
    """For each text, its differing spans ``[start, end)`` against every other text,
    merged. A text with nothing in another's place (an insertion there) marks the
    characters on either side of the gap."""
    out = []
    for i, a in enumerate(texts):
        spans: list[tuple[int, int]] = []
        for j, b in enumerate(texts):
            if i == j:
                continue
            for tag, i1, i2, _, _ in difflib.SequenceMatcher(
                None, a, b, autojunk=False
            ).get_opcodes():
                if tag == "equal":
                    continue
                if i1 == i2:  # b has more here
                    i1, i2 = max(0, i1 - 1), min(len(a), i2 + 1)
                if i1 < i2:
                    spans.append((i1, i2))
        merged: list[list[int]] = []
        for s, e in sorted(spans):
            if merged and s <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        out.append(merged)
    return out


def planted_marks(
    shown: list[str], pos: list[int] | None, original: str = "", planted: str = ""
) -> list[list[list[int]]]:
    """The marks of options as shown, a plant included: computed on the options as read
    (``planted`` at ``pos[i]`` of option i put back to ``original``), then shifted by the
    plant's edit. Without a plant (``pos`` None), plain ``marks``."""
    if pos is None:
        return marks(shown)
    base = [t[:p] + original + t[p + len(planted) :] for t, p in zip(shown, pos)]
    delta = len(planted) - len(original)

    def moved(i: int, p: int) -> int:
        if i <= p:
            return i
        if i >= p + len(original):
            return i + delta
        return p + min(i - p, len(planted))

    out = []
    for m, p, text in zip(marks(base), pos, shown):
        spans: list[list[int]] = []
        for a, b in m:
            a, b = moved(a, p), moved(b, p)
            if a >= b:  # the plant took the whole mark: mark its neighbours, as for a gap
                a, b = max(0, a - 1), min(len(text), a + 1)
            if spans and a <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], b)
            elif a < b:
                spans.append([a, b])
        out.append(spans)
    return out


def key(rng: random.Random) -> str:
    """An opaque option key (it says nothing about where the option came from)."""
    return f"{rng.getrandbits(48):012x}"


def closest(options: list[dict], text: str) -> dict:
    """The option a typed ``text`` is closest to (difflib's ratio; the first on a tie)."""
    return max(
        options,
        key=lambda o: difflib.SequenceMatcher(None, o["text"], text, autojunk=False).ratio(),
    )
