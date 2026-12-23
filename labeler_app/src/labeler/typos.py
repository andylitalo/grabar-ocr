"""Typo marks (docs/phase_12_hosted_labeler.md, "Typos in the print"; maintainer, 2026-12-08).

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
2026-12-08: marking a planted change as a typo is a miss, not a catch).

**The database side** (below ``span``): a save's marks are stored with it
(``typo_mark``, written by ``claims.save`` in the save's transaction), and the
maintainer's verdicts in ``typo_verdict`` (``labeler.typo_review``). ``placed`` puts
both on each line's final text, as the export computes it: the marks of each claim's
latest save on the line, and every verdict, each carried from the text it was made on. A
save on a claim still in progress is left for later, as the export leaves it.
"""

from __future__ import annotations

import difflib
import itertools
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime

import psycopg

from grabar_shared import text as tx

KINDS = ("typo",)  # typo only; the kind column leaves room for more
MAX_MARKS = 8  # a line's marks at most
# The maintainer's verdicts: a typo in the print, of one of TYPOS.md's two classes;
# not a typo (the print has it, rightly); or misread (the print has the intended
# reading: the line is corrected by a decision).
VERDICTS = ("typo", "not-typo", "misread")
CLASSES = ("consequential", "inconsequential")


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
    mark = Mark(
        word, " ".join(read[word : word + len(sent)]), _in_line(toks, word, len(sent), intended)
    )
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
    for a, b in itertools.pairwise(marks):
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
    return Mark(
        word, " ".join(read[word : word + count]), _in_line(toks, word, count, intended_raw)
    )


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


# ------------------------------------------------------------------ the database side


def store(
    conn: psycopg.Connection, submission: int, marks: list[Mark], sent: list[Mapping]
) -> None:
    """Store a save's marks (``make_all``'s, with the intended readings as typed in
    ``sent``, matched by word) in the save's transaction."""
    typed = {m["word"]: m["intended"] for m in sent}
    for n, m in enumerate(marks):
        conn.execute(
            "INSERT INTO typo_mark (submission, n, word, count, printed, intended, "
            "intended_raw) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (submission, n, m.word, m.count, m.printed, m.intended, typed[m.word]),
        )


def stored(conn: psycopg.Connection, submissions: Iterable[int]) -> dict[int, list[dict]]:
    """The stored marks of ``submissions``, by submission, in word order."""
    out: dict[int, list[dict]] = {}
    for r in conn.execute(
        "SELECT * FROM typo_mark WHERE submission = ANY(%s) ORDER BY submission, n",
        (list(submissions),),
    ):
        out.setdefault(r["submission"], []).append(r)
    return out


def read(raw_text: str, rows: Iterable[Mapping]) -> list[Mark]:
    """Stored marks (``typo_mark`` rows) on a save's raw text, read with today's rules
    (``reread``). A mark that no longer reads (a rule changed under it) or that today's
    rules read as no typo (its intended reading now the printed one) is left out; the
    private list keeps it, with its intended reading as typed."""
    out = []
    for r in rows:
        try:
            m = reread(raw_text, r["word"], r["count"], r["intended_raw"])
        except MarkError:
            continue
        if m.intended != m.printed:
            out.append(m)
    return out


def view(m: Mark) -> dict:
    """A mark as the screen gets it back."""
    return {"word": m.word, "count": m.count, "printed": m.printed, "intended": m.intended}


def views(conn: psycopg.Connection, saves: Mapping[int, str]) -> dict[int, list[dict]]:
    """The marks of saves (``{submission id: raw text}``) as the screen gets them back."""
    rows = stored(conn, saves)
    return {sid: [view(m) for m in read(saves[sid], rows.get(sid, []))] for sid in saves}


@dataclass
class Place:
    """Marks and verdicts on one place of a line's final text: words ``word`` to
    ``word + count - 1``, ``printed`` there. ``marks``: each mark carried there, with its
    intended reading and who made it; ``verdict``: the latest verdict carried there (its
    ``typo_verdict`` row, ``intended`` read in the final text), or None."""

    word: int
    count: int
    printed: str
    marks: list[dict]
    verdict: dict | None = None


def placed(
    conn: psycopg.Connection, subs: Mapping[str, list[dict]], finals: Mapping[str, dict]
) -> dict[str, list[Place]]:
    """Each line's places with a mark or a verdict on its final text (module docstring),
    in word order. ``subs``: the export's submissions by region (``export.State.subs``,
    each with ``given``, its raw text as saved, and ``public_id``); ``finals``: each live
    line's ``{text, status}`` (``export.finals_of``). Marks come from each done claim's
    latest save on the line: a released or lapsed claim's saves, which the final text
    doesn't take, add none. A line marked illegible, bad crop or unlisted has none."""
    latest: dict[str, dict[int, dict]] = {}
    for reg, ss in subs.items():
        for s in ss:  # by id: each claim's latest save wins
            if s["claim_state"] == "done":
                latest.setdefault(reg, {})[s["claim"]] = s
    rows = stored(conn, [s["id"] for by in latest.values() for s in by.values()])
    out: dict[str, dict[tuple[int, int], Place]] = {}

    def at(reg: str, m: Mark) -> Place:
        places = out.setdefault(reg, {})
        return places.setdefault((m.word, m.count), Place(m.word, m.count, m.printed, []))

    def final_text(reg: str) -> str | None:
        f = finals.get(reg)
        return None if f is None or f["status"] == "invalid" or not f["text"] else f["text"]

    for reg, by in latest.items():
        text = final_text(reg)
        if text is None:
            continue
        for s in by.values():
            for m in read(s["given"], rows.get(s["id"], [])):
                for c in carry(tx.normalize(s["given"]), [m], text):
                    at(reg, c).marks.append(
                        {
                            "intended": c.intended,
                            "contributor": s["contributor"],
                            "public_id": s["public_id"],
                            "pass": s["pass"],
                            "at": s["at"],
                        }
                    )
    for v in conn.execute("SELECT * FROM typo_verdict ORDER BY id"):
        text = final_text(v["region"])
        if text is None:
            continue
        for c in carry(v["text"], [Mark(v["word"], v["printed"], v["intended"])], text):
            at(v["region"], c).verdict = {**v, "intended": c.intended}
    return {reg: [ps[k] for k in sorted(ps)] for reg, ps in out.items()}


def public_rows(
    places: Mapping[str, list[Place]], regions: Iterable[Mapping], finals: Mapping[str, dict]
) -> list[dict]:
    """The public list (``typos.jsonl``): each typo the maintainer confirmed that stands
    in a line's final text, in page and line order, with its code-point offsets there
    (``span``), its class and the maintainer's note."""
    out = []
    for r in regions:
        for p in places.get(r["region"], []):
            v = p.verdict
            if v is None or v["verdict"] != "typo":
                continue
            at, end = span(finals[r["region"]]["text"], Mark(p.word, p.printed, v["intended"]))
            out.append(
                {
                    "region": r["region"],
                    "line_id": r["line_id"],
                    "page": r["page"],
                    "at": at,
                    "end": end,
                    "printed": p.printed,
                    "intended": v["intended"],
                    "class": v["class"],
                    "note": v["note"] or "",
                }
            )
    return out


def private_rows(
    conn: psycopg.Connection,
    line_id: Mapping[str, str],
    public: Mapping[int, str],
    iso: Callable[[datetime], str],
) -> list[dict]:
    """The private list (``typo_marks.jsonl``): every mark on a save of a claim not in
    progress (superseded saves' and released or lapsed claims' too), read with today's
    rules, with its intended reading as typed, then every verdict; times written by
    ``iso``. A mark that no longer reads keeps its stored words. Only the lines of
    ``line_id``, the book exported."""
    rows = []
    for r in conn.execute(
        """SELECT m.*, s.region, s.raw_text, s.claim, s.pass, s.contributor, s.at
           FROM typo_mark m JOIN submission s ON s.id = m.submission
           JOIN claim c ON c.id = s.claim WHERE c.state <> 'active'
           ORDER BY s.id, m.n"""
    ):
        if r["region"] not in line_id:  # another book's
            continue
        try:
            m = reread(r["raw_text"], r["word"], r["count"], r["intended_raw"])
        except MarkError:
            m = Mark(r["word"], r["printed"], r["intended"])
        rows.append(
            {
                "record": "mark",
                "region": r["region"],
                "line_id": line_id[r["region"]],
                "claim": r["claim"],
                "pass": r["pass"],
                "contributor": public[r["contributor"]],
                "saved_at": iso(r["at"]),
                "kind": r["kind"],
                "word": m.word,
                "count": m.count,
                "printed": m.printed,
                "intended": m.intended,
                "intended_raw": r["intended_raw"],
            }
        )
    for v in conn.execute("SELECT * FROM typo_verdict ORDER BY id"):
        if v["region"] not in line_id:
            continue
        rows.append(
            {
                "record": "verdict",
                "region": v["region"],
                "line_id": line_id[v["region"]],
                "text": v["text"],
                "word": v["word"],
                "count": v["count"],
                "printed": v["printed"],
                "intended": v["intended"],
                "verdict": v["verdict"],
                "class": v["class"],
                "note": v["note"],
                "admin": public[v["admin"]],
                "decision": v["decision"],
                "at": iso(v["at"]),
            }
        )
    return rows
