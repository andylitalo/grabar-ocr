"""Accuracy by purpose: three nested tiers of "right" (docs/phase_12_hosted_labeler.md,
"Accuracy panel", "Accuracy by purpose"; maintainer, 2026-12-08).

- **edition** (a faithful edition): every character as printed;
- **search** (search and citation): every word form, code, numeral and number right;
  pause punctuation (``IGNORED``) and the case of an ordinary word may differ, and the
  ligature ``և`` is ``եւ``;
- **reading** (reading and prayer): as search, and one obvious letter slip in an
  ordinary word is forgiven (``obvious_slip``), when the book's own text vouches for it.

``wrong_at(right, wrong)`` is how many tiers, from the strictest, ``wrong`` is wrong at:
0 right everywhere, 1 wrong only as an edition, 2 wrong for search too, 3 wrong for
reading too. So the tiers nest by construction: a line wrong at a looser tier is wrong at
every stricter one. Texts are compared as stored (``text.normalize``: the fold and the
``՚ի`` rule); the caller normalizes them.

**Protected words** (``Word.protected``) are compared exactly, case included, at every
tier, and never forgiven: a word with a digit, a tone code, a weekday code, and a letter
numeral directly before ``․``. A pair compares exactly when either word is protected.

**When unsure, the error counts.** With no ``Lexicon`` nothing is forgiven, and reading
equals search.

Stdlib only.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from . import text as tx

TIERS = ("edition", "search", "reading")
# Pause and phrase punctuation, ignored at search and reading: read as a space, so a mark
# inside a word still splits it. Not the word break ``֊``, nor the marks of ``MARKS``.
IGNORED = "․։,՝—()«»="
# Marks that belong to a word and are never part of a forgiven slip: the word break, the
# emphasis, exclamation and question marks, the apostrophe and the pativ.
MARKS = "֊՛՜՞՚՟"
_WORD = re.compile(rf"[^\s{re.escape(IGNORED)}]+")
# A tone code: the routing rules' letters with their misreads (dev/ocr_eval/routing.py,
# TONE_CODE), either case, as a word of its own.
TONE = re.compile(r"[ԱԲԳԴաբգդ][ՁԿՉԶձկչզյ]")
WEEKDAY = re.compile(r"[ԲԳԴԵբգդե][շչՇՉ]")
WEEKDAY_WORDS = frozenset({"կիր", "ուր", "շբ"})  # Sunday, Friday, Saturday, either case

# The obvious slip (``obvious_slip``): the right word's least length in letters, the
# letters at its start and end a change may not touch (the prefixed particles; endings
# and articles), and how often the book must show the right word.
MIN_LETTERS = 5
HEAD = 1
TAIL = 2
MIN_SEEN = 3


def fold_case(word: str) -> str:
    """``word`` with its case folded and ``և`` written ``եւ``: how an ordinary word is
    compared at search and reading."""
    return word.replace("և", "եւ").lower()


@dataclass(frozen=True)
class Word:
    text: str  # as written
    protected: bool

    @property
    def key(self) -> str:
        """What the word is compared by at search: itself if protected, else case-folded."""
        return self.text if self.protected else fold_case(self.text)


def protected(word: str, after: str = "") -> bool:
    """Whether ``word`` is compared exactly at every tier (module docstring). ``after``:
    the character right after it in the line (a letter numeral is one before ``․``)."""
    if any(c.isdigit() for c in word):
        return True
    if TONE.fullmatch(word) or WEEKDAY.fullmatch(word) or fold_case(word) in WEEKDAY_WORDS:
        return True
    return after == tx.DOT and tx.numeral(word)


def words(text: str) -> list[Word]:
    """``text``'s words at search: the runs between spaces and ``IGNORED`` marks, each
    with whether it is protected."""
    return [
        Word(m.group(), protected(m.group(), text[m.end() : m.end() + 1]))
        for m in _WORD.finditer(text)
    ]


def _same(a: Word, b: Word) -> bool:
    return a.text == b.text if a.protected or b.protected else a.key == b.key


class Lexicon:
    """The book's own word forms (case-folded, unprotected words), with how often each
    occurs: the dictionary an obvious slip is checked against. ``own``, in each query: a
    text that went into it (the line's own machine text), whose words are left out."""

    def __init__(self, texts: Iterable[str | None]) -> None:
        self.counts: Counter[str] = Counter()
        for t in texts:
            if t:
                self.counts.update(_forms(t))
        self.letters = sorted({c for f in self.counts for c in f})

    def seen(self, form: str, own: str | None = None) -> int:
        n = self.counts.get(form, 0)
        return n - _forms(own).count(form) if own and n else n

    def neighbours(self, form: str, own: str | None = None) -> set[str]:
        """The forms seen in the book one letter away from ``form`` (changed, added or
        dropped)."""
        near = set()
        for i in range(len(form) + 1):
            if i < len(form):
                near.add(form[:i] + form[i + 1 :])
                near.update(form[:i] + c + form[i + 1 :] for c in self.letters)
            near.update(form[:i] + c + form[i:] for c in self.letters)
        near.discard(form)
        return {f for f in near if self.seen(f, own)}


def _forms(text: str) -> list[str]:
    return [w.key for w in words(text) if not w.protected]


def _edit(right: str, wrong: str) -> tuple[int, int] | None:
    """Where ``wrong`` is one letter away from ``right`` (changed, added or dropped):
    (letters of ``right`` before the change, letters after it), with the longest common
    start taken first; None if it is not one letter away."""
    if abs(len(right) - len(wrong)) > 1 or right == wrong:
        return None
    p = 0
    while p < min(len(right), len(wrong)) and right[p] == wrong[p]:
        p += 1
    s = 0
    while s < min(len(right), len(wrong)) - p and right[-1 - s] == wrong[-1 - s]:
        s += 1
    if len(right) - p - s > 1 or len(wrong) - p - s > 1:
        return None
    return p, s


def obvious_slip(right: Word, wrong: Word, lexicon: Lexicon, own: str | None = None) -> bool:
    """Whether ``wrong`` is an obvious slip for ``right`` (module docstring; the doc's
    "Reading and prayer"): neither protected; ``right`` an ordinary lower-case word of
    ``MIN_LETTERS`` letters or more, with no mark of ``MARKS``; ``wrong`` one letter away,
    not in its first ``HEAD`` letters nor its last ``TAIL``; and over the book (``own``
    left out) the right form seen ``MIN_SEEN`` times or more, the wrong one never, and the
    right one the only form one letter from the wrong one."""
    if right.protected or wrong.protected:
        return False
    if any(c.isupper() for c in right.text):
        return False
    r, w = right.key, wrong.key
    if not (set(r) | set(w)) <= tx.LETTERS or set(MARKS) & (set(r) | set(w)):
        return False
    if len(r) < MIN_LETTERS:
        return False
    at = _edit(r, w)
    if at is None or at[0] < HEAD or at[1] < TAIL:
        return False
    return (
        lexicon.seen(r, own) >= MIN_SEEN
        and lexicon.seen(w, own) == 0
        and lexicon.neighbours(w, own) == {r}
    )


def wrong_at(
    right: str, wrong: str, lexicon: Lexicon | None = None, own: str | None = None
) -> int:
    """How many tiers (``TIERS``, from the strictest) ``wrong`` is wrong at against
    ``right``: 0, 1 (edition only), 2 (search too) or 3 (reading too). ``lexicon``: the
    book's word forms (none: no slip is forgiven); ``own``: the line's text in it."""
    if right == wrong:
        return 0
    rw, ww = words(right), words(wrong)
    if len(rw) == len(ww) and all(_same(a, b) for a, b in zip(rw, ww)):
        return 1
    if lexicon is None or len(rw) != len(ww):
        return 3
    pairs = [(a, b) for a, b in zip(rw, ww) if not _same(a, b)]
    if len(pairs) == 1 and obvious_slip(*pairs[0], lexicon, own):
        return 2
    return 3


def wrong(
    tier: str, right: str, text: str, lexicon: Lexicon | None = None, own: str | None = None
) -> bool:
    """Whether ``text`` is wrong at ``tier`` against ``right`` (``wrong_at``)."""
    return wrong_at(right, text, lexicon, own) > TIERS.index(tier)
