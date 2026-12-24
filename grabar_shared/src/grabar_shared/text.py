"""The text rules: one fold table and one allowlist (docs/phase_12_hosted_labeler.md,
"Text rules").

The fold is applied as the labeler types (the hosted app's server is authoritative: the
browser gets only the context-free ``CHAR_MAP`` and ``ALLOWED``), at seeding, to the
existing ground truth before comparing, and in scoring. Armenian punctuation is
canonical:

- ``.`` -> ``․`` (U+2024), ``:`` -> ``։``, ``'`` and ``’`` (U+2019) -> ``՚``, ``–`` and
  ``―`` (U+2015) -> ``—``;
- ``-``, ``‐`` (U+2010) or ``֊`` at the end of the line, right after a letter -> ``֊``
  (U+058A), the word break;
- ``-`` after a space, punctuation or at the start of the line -> ``—`` (U+2014), the
  printed punctuation dash;
- any other ``-`` (between letters, or a letter then a space mid-line) is not folded:
  the four cases in the OCR are misreads, and the check blocks them.

Also Unicode NFC, zero-width characters (and the soft hyphen) removed, non-breaking
spaces made plain spaces, runs of spaces collapsed and the ends trimmed. ``,`` is the
Armenian comma and is never folded; ``՝`` (U+055D) is a different printed mark.

**Letter numerals in a citation are capitals** (maintainer, 2026-12-06;
docs/backlog/bible_verse_lookup.md, decision 1): a chapter numeral is upper-cased
(``ժԱ․ 11․`` -> ``ԺԱ․ 11․``), the last step of the fold (``chapter_numerals``). The
print doesn't tell the two cases apart there, so the case is a transcription convention,
like ``.`` -> ``․``. Ordinals (``բ․ Կորն․``), tone codes, years and Vol II's day numbers
are left alone.

**The ``՚ի`` rule** (``apostrophe_i``; Phase 11, "LLM correction"; Phase 12, "Text
rules"): the preposition ի standing alone is printed ``՚ի``. It is not part of the fold:
Phase 11 applies it to the correctors' outputs (``dev/ocr_eval/rules.py``, the ``+rules``
files), and the hosted labeler to every text it stores (``normalize``) and to the raw
engine readings it offers.

Stdlib only.
"""

from __future__ import annotations

import re
import unicodedata

CAPITALS = "".join(chr(c) for c in range(0x0531, 0x0557))  # Ա..Ֆ
SMALL = "".join(chr(c) for c in range(0x0561, 0x0588))     # ա..և (U+0587)
LETTERS = frozenset(CAPITALS + SMALL)
MARKS = "՚՛՜՝՞՟"         # U+055A..U+055F, pativ (՟) included
WORD_BREAK = "֊"         # U+058A, the line-end hyphen
DOT = "․"                # U+2024, every printed dot
DASH = "—"               # U+2014, the punctuation dash
PATIV = "՟"              # allowed, but sends the line to the maintainer's review
# Punctuation, for the dash rule: a `-` right after one of these is the printed dash.
PUNCTUATION = frozenset(MARKS + "։" + WORD_BREAK + DOT + DASH + "«»(),=")
ALLOWED = frozenset(LETTERS | PUNCTUATION | set("0123456789 "))

# Folds that don't depend on the neighbouring characters: the browser applies these as
# the labeler types (served by the app with ``ALLOWED``); ``fold`` applies them first.
CHAR_MAP = {".": DOT, ":": "։", "'": "՚", "’": "՚", "–": DASH, "―": DASH}
_HYPHENS = "-‐" + WORD_BREAK  # folded to the word break at the end of a line after a letter
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"))


def fold(raw: str) -> str:
    """``raw`` as stored: the fold table applied (module docstring), chapter numerals
    last (``chapter_numerals``). Idempotent."""
    text = unicodedata.normalize("NFC", raw).translate(_ZERO_WIDTH)
    # str.split() also splits on non-breaking spaces (U+00A0, U+2007, U+202F), so they
    # become plain spaces here
    text = " ".join(text.split()).translate(str.maketrans(CHAR_MAP))
    out: list[str] = []
    for i, c in enumerate(text):
        prev = out[-1] if out else None
        if c in _HYPHENS and i == len(text) - 1 and prev in LETTERS:
            c = WORD_BREAK
        elif c == "-" and (prev is None or prev == " " or prev in PUNCTUATION):
            c = DASH
        out.append(c)
    return chapter_numerals("".join(out))


# Chapter numerals (docs/backlog/bible_verse_lookup.md, "Capitalized chapter numerals").
# The letters with a value from Ա (1) to Ռ (1000), U+0531..U+054C, as armenian-lectionary's
# ARM_NUM_CHARS, and their small letters. Not Ց: the abbreviation կց in ``Սաղ․ կց․``.
NUMERALS = "".join(chr(c) for c in range(0x0531, 0x054D))
_NUM = f"[{NUMERALS}{NUMERALS.lower()}]{{1,4}}"
# A word of its own: not after a letter or a mark (``՚ի`` keeps its ի; ``՞`` sits inside
# a word).
_WORD = f"(?<![{''.join(sorted(LETTERS))}{MARKS}])"
# Each letter's decimal place: units Ա..Թ, tens Ժ..Ղ, hundreds Ճ..Ջ, thousands Ռ.
_PLACE = {c: i // 9 for i, c in enumerate(NUMERALS)}
CHAPTER = (
    # before ``․ <verse>․``: ``Զաքար․ ԺԱ․ 11․``, ``վ․ ԺԴ․ 6․``
    re.compile(f"{_WORD}({_NUM})(?=․ *[0-9]{{1,3}}․)"),
    # after ``վ․``, before ``․ <verse>`` (the verse end, which needs no dot after it)
    re.compile(f"{_WORD}վ․ *{_WORD}({_NUM})(?=․ *[0-9]{{1,3}})"),
    # a psalm's number: ``Սաղ․ ԻԶ․``, ``Սաղմոս ԻԶ․``
    re.compile(f"{_WORD}Սաղ(?:մոս)?(?:․ *| +){_WORD}({_NUM})(?=․)"),
)


def numeral(word: str) -> bool:
    """Whether ``word`` is written as a numeral: at most one letter per decimal place,
    the places falling (``ԺԱ`` 11, ``ՃԾ`` 150; not ``ժամ``, ``այն``, nor a tone code's
    ``բձ``, whose places rise)."""
    places = [_PLACE.get(c.upper()) for c in word]
    return None not in places and all(a > b for a, b in zip(places, places[1:]))


def chapter_numerals(text: str) -> str:
    """``text`` (folded: dots are ``․``) with every chapter numeral in a citation
    upper-cased (``CHAPTER``): before ``․ <verse>․``, after ``վ․`` and after ``Սաղ․``, when
    the word is written as a numeral (``numeral``). Idempotent."""
    spans = {m.span(1) for p in CHAPTER for m in p.finditer(text) if numeral(m.group(1))}
    for a, b in spans:
        text = text[:a] + text[a:b].upper() + text[b:]
    return text


# The preposition ի standing alone: at the line start or after a space, and followed by a
# space, the line end, ``։``, ``.`` or ``․`` (the dot unfolded or folded), ``,`` or ``՝``.
# Not word-final ի (``զի``, ``երկրի``), not ``ի֊`` (a word broken at the line end), and
# not capital ``Ի`` (the numeral 20, or a sentence-initial preposition, never ``՚Ի``).
STANDALONE_I = re.compile(r"(^|\s)ի(?=\s|$|[։.․,՝])")


def apostrophe_i(text: str) -> str:
    """``text`` with ``՚`` put before every standalone ի (``STANDALONE_I``). Idempotent:
    an ի already after ``՚`` doesn't stand alone."""
    return STANDALONE_I.sub(lambda m: f"{m.group(1)}՚ի", text)


def normalize(raw: str) -> str:
    """``raw`` as the labeler stores a save: folded (``fold``), then the ``՚ի`` rule
    (``apostrophe_i``). Idempotent."""
    return apostrophe_i(fold(raw))


def letters(text: str) -> str:
    """``text``'s letters and digits only (NFC), every other mark dropped: punctuation, the
    accents ``՛ ՜ ՞``, the abbreviation mark, the apostrophe ``՚``, hyphens and spaces;
    case and spelling still count. So a word divided in the wrong place, or a line-end
    hyphen lost, is no letters error. The letters-only comparison of the Ճաշոց pilot's scores
    (``experiments/chashots_pilot/score_typed.py``, ``bare``) and of a book whose release
    bar counts letters (docs/backlog/second_book.md, step 4)."""
    return "".join(ch for ch in unicodedata.normalize("NFC", text) if ch.isalnum())


def unlisted(text: str) -> list[tuple[int, str]]:
    """``(position, character)`` of every character of ``text`` outside the allowlist,
    in order. A line with any can't be submitted (the error names the character; the
    escape hatch is **Unlisted character**). Check folded text."""
    return [(i, c) for i, c in enumerate(text) if c not in ALLOWED]


def needs_review(text: str) -> bool:
    """A line with pativ (``՟``) also goes to the maintainer's review queue: it appears
    nowhere in the OCR or in the lines typed so far."""
    return PATIV in text


def describe(c: str) -> str:
    """``c`` for an error message: ``'-' U+002D HYPHEN-MINUS``."""
    return f"{c!r} U+{ord(c):04X} {unicodedata.name(c, 'UNNAMED')}"
