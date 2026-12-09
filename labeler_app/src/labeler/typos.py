"""Typo marks (docs/phase_12_hosted_labeler.md; maintainer, 2026-12-08, TYPO-MARK T1–T7).

A true typo in the print is typed as printed (``ճոնաւորութիւն``, where ``ճգնաւորութիւն``
is meant), and the contributor marks it: the word, as printed, and what was meant. A
letter that is only poorly printed is typed as the context makes clear and needs no
mark. This module is the marks' text logic, with no database: making a mark from a save,
reading it again with today's rules, carrying it to a line's final text, and its offsets
there for the export.

**A mark is anchored by word, not by character.** A save is read from its raw text with
today's rules (``claims.saved_text``: ``grabar_shared.text.normalize``), and those rules
move characters: the fold collapses spaces and drops zero-width characters, and the
``՚ի`` rule inserts a ``՚``. None of them splits or joins a word, so word *n* of the raw
text (``tokens``) is word *n* of the text as read (``words``), whatever the rules were
when the save was made. A mark is ``(word, count)`` on its save's raw text, which is
never rewritten, so it never goes stale on its own save.

**The intended reading is folded in its line** (``make``, ``reread``): the marked words
are replaced by it and the whole line is read again, so the rules that look at a word's
neighbours (a chapter numeral's case, a standalone ``ի``) see them.

**Carrying a mark to the final text** (``carry``): the final text may come from another
save (pass B), a decision, or the same save with a missed plant reverted. A mark moves
there when its words lie in a stretch of words the two texts share (difflib over the
words, as ``plants`` aligns characters); otherwise it is dropped. So a mark on a planted
word, whose plant the export reverts, never reaches the final text (maintainer,
2026-12-08, T5a: marking a planted change as a typo is a miss, not a catch).
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from grabar_shared import text as tx

KINDS = ("typo",)  # T6a: typo only; the kind column leaves room for more
MAX_MARKS = 8  # a line's marks at most


class MarkError(ValueError):
    """A mark that can't be made as sent; the message says why, for the contributor."""


@dataclass(frozen=True)
class Mark:
    """A typo mark on a text as read: words ``word`` to ``word + count - 1`` (from 0)
    are ``printed``, where ``intended`` was meant (``""``: the words shouldn't be there).
    ``printed`` and ``intended`` are read with today's rules, words joined by one space."""

    word: int
    printed: str
    intended: str

    @property
    def count(self) -> int:
        return len(self.printed.split(" "))


def tokens(raw: str) -> list[str]:
    """``raw``'s words as ``grabar_shared.text.fold`` splits them: on whitespace, a word
    of zero-width characters alone dropped. Word *n* here is word *n* of
    ``normalize(raw)`` (module docstring)."""
    return [t for t in raw.split() if tx.fold(t)]


def words(text: str) -> list[str]:
    """The words of a text as read (``normalize``d: single spaces, trimmed)."""
    return text.split(" ") if text else []


def _read(toks: list[str]) -> list[str]:
    """``toks`` joined and read with today's rules, as words; one per token."""
    out = words(tx.normalize(" ".join(toks)))
    if len(out) != len(toks):  # the rules never split or join a word (module docstring)
        raise MarkError("the line's words changed when it was read: tell the maintainer")
    return out


def _in_line(toks: list[str], word: int, count: int, intended: str) -> str:
    """``intended`` read in its line: ``toks``' words ``word``..``word + count - 1``
    replaced by it, the line read with today's rules, and its words taken back."""
    new = intended.split()
    read = _read(toks[:word] + new + toks[word + count :])
    return " ".join(read[word : word + len(new)])


def make(raw_text: str, word: int, printed: str, intended: str) -> Mark:
    """A mark from the screen, on a save's raw text ``raw_text``: ``word`` the index of
    the first marked word (``tokens``), ``printed`` the marked words as the box has them
    (raw), ``intended`` what was meant (raw; empty: the words shouldn't be there).
    Raises ``MarkError`` when the words aren't the line's, the intended reading is the
    printed one, or it has a character outside the allowlist."""
    toks = tokens(raw_text)
    sent = printed.split()
    if not sent:
        raise MarkError("mark a word: the typo's words are empty")
    if word < 0 or toks[word : word + len(sent)] != sent:
        raise MarkError(f"the marked words {printed!r} aren't word {word + 1} of the line")
    read = _read(toks)
    mark = Mark(word, " ".join(read[word : word + len(sent)]), _in_line(toks, word, len(sent), intended))
    if mark.intended == mark.printed:
        raise MarkError(f"the intended reading of {mark.printed!r} is the printed one")
    if bad := tx.unlisted(mark.intended):
        chars = ", ".join(tx.describe(ch) for ch in dict.fromkeys(ch for _, ch in bad))
        raise MarkError(f"the intended reading has characters not in the allowlist: {chars}")
    return mark


def make_all(raw_text: str, sent: Iterable[Mapping]) -> list[Mark]:
    """A save's marks (``[{word, printed, intended}]``, as the screen sends them), each
    made by ``make``, in word order. Refuses more than ``MAX_MARKS`` and two marks on the
    same word."""
    marks = sorted(
        (make(raw_text, m["word"], m["printed"], m["intended"]) for m in sent),
        key=lambda m: m.word,
    )
    if len(marks) > MAX_MARKS:
        raise MarkError(f"at most {MAX_MARKS} typos on a line")
    for a, b in zip(marks, marks[1:]):
        if a.word + a.count > b.word:
            raise MarkError(f"two typo marks on the same word ({a.printed!r}, {b.printed!r})")
    return marks


def reread(raw_text: str, word: int, count: int, intended_raw: str) -> Mark:
    """A stored mark read again with today's rules: words ``word``..``word + count - 1``
    of the save's raw text ``raw_text``, and the intended reading as typed
    (``intended_raw``) read in its line."""
    toks = tokens(raw_text)
    read = _read(toks)
    if word < 0 or word + count > len(read):
        raise MarkError(f"no words {word + 1}–{word + count} in the line")
    return Mark(word, " ".join(read[word : word + count]), _in_line(toks, word, count, intended_raw))


def carry(source: str, marks: Iterable[Mark], target: str) -> list[Mark]:
    """``marks``, made on ``source`` (a text as read), moved onto ``target`` (a text as
    read, such as a line's final text): each mark whose words are still ``source``'s at
    its place and lie in a stretch of words the two texts share, at its place in
    ``target``, its intended reading read again in that line. The others are dropped: a
    mark on a word changed between the two (an edit, a reverted plant) no longer holds."""
    src, dst = words(source), words(target)
    blocks = difflib.SequenceMatcher(None, src, dst, autojunk=False).get_matching_blocks()
    out = []
    for m in marks:
        if src[m.word : m.word + m.count] != m.printed.split(" "):
            continue
        for a, b, size in blocks:
            if a <= m.word and m.word + m.count <= a + size:
                at = b + m.word - a
                moved = replace(m, word=at, intended=_in_line(dst, at, m.count, m.intended))
                if moved.intended != moved.printed:
                    out.append(moved)
                break
    return out


def span(text: str, mark: Mark) -> tuple[int, int]:
    """``(at, end)``: the code-point offsets of ``mark``'s words in ``text`` (a text as
    read), ``text[at:end] == mark.printed``, as WORN's ``at`` counts (from 0)."""
    ws = words(text)
    if ws[mark.word : mark.word + mark.count] != mark.printed.split(" "):
        raise MarkError(f"{mark.printed!r} isn't word {mark.word + 1} of the text")
    at = sum(len(w) + 1 for w in ws[: mark.word])
    return at, at + len(mark.printed)
