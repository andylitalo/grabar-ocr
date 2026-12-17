"""Joins: a word broken at the end of a line made whole again (Phase 13, step 3).

The text rules fold every hyphen at a line end after a letter to ``֊`` (Phase 12, "Text
rules"), so the transcription can't tell a word broken at the line end from a compound
written with a hyphen that breaks there, nor from a dot or ``և`` misread as a hyphen.
The rule: a line ending in ``֊`` after a letter is joined to the next line of its unit,
the hyphen dropped (a ``join`` segment, rule ``join:default``), unless a ruling says
otherwise. A line without a hyphen is never joined.

**Rulings** (``data/edition/joins.jsonl``, hand-made, the maintainer's): a header, then
one per line::

    {"id": "f:ըզ֊տէր", "scope": "form", "quoted": "ըզ֊տէր", "action": "join",
     "reading": "զտէր", "decided_by": "maintainer", "decided_at": "2026-12-16", "note": ""}

- ``quoted``: the last word of the line, ``֊``, and the first word of the next, as
  printed. A ``form`` ruling applies wherever that pair stands (letters compared in lower
  case); a ``token`` ruling names its ``line`` (the one ending in ``֊``) and applies
  there only. A token ruling whose words are no longer there, or whose line is gone, is
  an orphan: listed, never applied elsewhere. When the next line opens with no letter
  (``յարեա֊`` before ``՚ի``), ``quoted`` is ``word֊`` and only a token ruling fits it.
- ``action``: ``join`` (with an optional ``reading``: the joined word without the
  line-break ``ը`` the print adds, e.g. ``գը֊թածին`` → ``գթածին``; the dropped letters
  become ``delete`` segments), ``compound`` (the hyphen stays: a word written with one)
  or ``keep`` (the line is left as printed, hyphen and space: a misread to report).

**Confirmed joins.** A join is confirmed when its joined form is written whole elsewhere:
inside a line of the release (never a line's broken first or last word), or, when given,
in the Grabar Bible. The build never reads the Bible; ``join-candidates`` and
``join-sample`` may (maintainer, 2026-12-16, C4). Confirmation sorts the joins for review;
it is not proof (two whole words can join into a third).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from .segments import Boundary, Delete

FORMAT = "grabar-edition joins"
VERSION = 1
HYPHEN = "֊"
SCHWA = "ըԸ"
ACTIONS = ("join", "compound", "keep")
SCOPES = ("form", "token")
DEFAULT = "join:default"
WORD = re.compile(r"[Ա-Ֆա-և]+")
_FIELDS = ("id", "scope", "quoted", "action", "decided_by", "decided_at")
MAX_SCHWAS = 3  # the most line-break ը a proposal drops from one word


class JoinError(ValueError):
    """The rulings file is malformed."""


def fold(word: str) -> str:
    """Lower case, which keeps every Armenian letter one letter (``casefold`` turns ``և``
    into ``եւ``, and a ruling's offsets would slip)."""
    return word.lower()


@dataclass(frozen=True)
class Ruling:
    id: str
    scope: str
    quoted: str
    action: str
    decided_by: str
    decided_at: str
    line: str | None = None
    reading: str | None = None
    note: str = ""

    @property
    def rule_id(self) -> str:
        """``join:<id>`` for a form ruling; ``join:token`` for a token's (its own id is
        its decision id)."""
        return f"join:{self.id}" if self.scope == "form" else "join:token"


@dataclass(frozen=True)
class Rulings:
    rulings: tuple[Ruling, ...] = ()
    sha256: str | None = None  # of the file read; None: no file

    def __post_init__(self) -> None:
        forms: dict[str, Ruling] = {}
        tokens: dict[str, Ruling] = {}
        for r in self.rulings:
            key = fold(r.quoted)
            table, k = (forms, key) if r.scope == "form" else (tokens, r.line or "")
            if k in table:
                raise JoinError(f"rulings {table[k].id} and {r.id} cover the same {r.scope}")
            table[k] = r
        object.__setattr__(self, "_forms", forms)
        object.__setattr__(self, "_tokens", tokens)

    def for_token(self, line: str) -> Ruling | None:
        return self._tokens.get(line)  # type: ignore[attr-defined]

    def for_form(self, quoted: str) -> Ruling | None:
        return self._forms.get(fold(quoted))  # type: ignore[attr-defined]


def load(path: Path) -> Rulings:
    raw = path.read_bytes()
    rows = [json.loads(r) for r in raw.decode("utf-8").splitlines() if r.strip()]
    if not rows or rows[0].get("format") != FORMAT or rows[0].get("version") != VERSION:
        raise JoinError(f"{path} is not a {FORMAT} v{VERSION} file")
    out: list[Ruling] = []
    seen: set[str] = set()
    for i, r in enumerate(rows[1:], 2):
        missing = [f for f in _FIELDS if not r.get(f)]
        if missing:
            raise JoinError(f"{path}:{i} lacks {', '.join(missing)}")
        unknown = set(r) - {*_FIELDS, "line", "reading", "note"}
        if unknown:
            raise JoinError(f"{path}:{i} has unknown fields {sorted(unknown)}")
        if r["id"] in seen:
            raise JoinError(f"{path}:{i}: id {r['id']} is used twice")
        seen.add(r["id"])
        if r["scope"] not in SCOPES or r["action"] not in ACTIONS:
            raise JoinError(f"{path}:{i}: scope {r['scope']!r}, action {r['action']!r}")
        if (r["scope"] == "token") != bool(r.get("line")):
            raise JoinError(f"{path}:{i}: a token ruling names its line, a form ruling none")
        left, sep, right = r["quoted"].partition(HYPHEN)
        right_ok = WORD.fullmatch(right) or (right == "" and r["scope"] == "token")
        if not sep or not WORD.fullmatch(left) or not right_ok:
            raise JoinError(f"{path}:{i}: quoted {r['quoted']!r} is not word֊word "
                            "(or word֊, for a token ruling)")
        if r.get("reading") is not None:
            if r["action"] != "join":
                raise JoinError(f"{path}:{i}: only a join has a reading")
            deletions(r["quoted"], r["reading"])  # raises JoinError when it isn't one
        out.append(Ruling(
            r["id"], r["scope"], r["quoted"], r["action"], r["decided_by"], r["decided_at"],
            r.get("line"), r.get("reading"), r.get("note", ""),
        ))
    return Rulings(tuple(out), hashlib.sha256(raw).hexdigest())


def deletions(quoted: str, reading: str) -> list[int]:
    """The positions in the joined word (``quoted`` without its ``֊``) that ``reading``
    drops; only line-break ``ը`` may be dropped."""
    joined = quoted.replace(HYPHEN, "")
    out: list[int] = []
    j = 0
    for i, ch in enumerate(joined):
        if j < len(reading) and fold(reading[j]) == fold(ch):
            j += 1
        elif ch in SCHWA:
            out.append(i)
        else:
            raise JoinError(f"reading {reading!r} of {quoted!r} changes more than a ը")
    if j != len(reading) or not out:
        raise JoinError(f"reading {reading!r} of {quoted!r} isn't {joined!r} less some ը")
    return out


@dataclass(frozen=True)
class Break:
    """A line ending in ``֊`` after a letter, and the line after it in its unit."""

    line: str
    next: str
    left: str  # the last word of the line, without the hyphen
    right: str  # the first word of the next line ('' when it opens with no letter)

    @property
    def quoted(self) -> str:
        return f"{self.left}{HYPHEN}{self.right}"

    @property
    def joined(self) -> str:
        return self.left + self.right


def _left(text: str) -> str:
    if not text.endswith(HYPHEN):
        return ""
    m = re.search(WORD.pattern + "$", text[:-1])
    return m.group(0) if m else ""


def breaks(line_ids: list[str], text_of: Callable[[str], str]) -> tuple[list[Break], list[str]]:
    """The unit's line-end hyphens after a letter, each with the line after it; and the
    lines that end in one with no line after them in the unit."""
    out: list[Break] = []
    for p, n in zip(line_ids, line_ids[1:]):
        left = _left(text_of(p))
        if left:
            m = WORD.match(text_of(n))
            out.append(Break(p, n, left, m.group(0) if m else ""))
    at_end = [line_ids[-1]] if line_ids and _left(text_of(line_ids[-1])) else []
    return out, at_end


@dataclass
class Plan:
    """What the joins do in one reading."""

    boundaries: dict[str, Boundary] = field(default_factory=dict)  # line -> what follows it
    deletes: dict[str, list[Delete]] = field(default_factory=dict)
    applied: Counter = field(default_factory=Counter)  # ruling id -> times applied
    actions: Counter = field(default_factory=Counter)  # join | compound | keep
    orphans: list[str] = field(default_factory=list)  # token rulings whose words are gone
    at_end: list[str] = field(default_factory=list)  # a hyphen with no next line in the unit


def plan(line_ids: list[str], text_of: Callable[[str], str], rulings: Rulings) -> Plan:
    out = Plan()
    bks, out.at_end = breaks(line_ids, text_of)
    lines = set(line_ids)
    for b in bks:
        r = rulings.for_token(b.line)
        if r is not None and fold(r.quoted) != fold(b.quoted):
            out.orphans.append(r.id)
            r = None
        r = r or rulings.for_form(b.quoted)
        if r is None:
            out.boundaries[b.line] = Boundary("join", DEFAULT)
            out.actions["join"] += 1
            continue
        out.applied[r.id] += 1
        out.actions[r.action] += 1
        dec = r.id if r.scope == "token" else None
        kind = {"join": "join", "compound": "compound", "keep": "space"}[r.action]
        out.boundaries[b.line] = Boundary(kind, r.rule_id, dec, "reviewed")
        if r.reading is None:
            continue
        p_len = len(text_of(b.line)) - 1  # where the hyphen stands
        # offsets from this token's own letters, which match the ruling's in lower case
        for i in deletions(b.quoted, r.reading):
            if i < len(b.left):
                where, off = b.line, p_len - len(b.left) + i
            else:
                where, off = b.next, i - len(b.left)
            if text_of(where)[off] not in SCHWA:
                raise JoinError(f"ruling {r.id} would delete {text_of(where)[off]!r} "
                                f"of {where}, not a ը")
            out.deletes.setdefault(where, []).append(Delete(off, r.rule_id, dec, "reviewed"))
    # a token ruling for a line that ends in no hyphen here, but is in this unit
    for r in rulings.rulings:
        if r.scope == "token" and r.line in lines and r.line not in out.boundaries:
            out.orphans.append(r.id)
    return out


# --- confirmation and candidates --------------------------------------------------------


def book_words(units: Iterable[list[str]], text_of: Callable[[str], str]) -> Counter:
    """Every word written whole inside a line: a line's last word before a ``֊`` and
    the first word of the line after it are left out."""
    out: Counter = Counter()
    for lids in units:
        after_hyphen = False
        for lid in lids:
            t = text_of(lid)
            words = list(WORD.finditer(t))
            for i, m in enumerate(words):
                if i == len(words) - 1 and t.endswith(HYPHEN) and m.end() == len(t) - 1:
                    continue
                if i == 0 and after_hyphen and m.start() == 0:
                    continue
                out[fold(m.group(0))] += 1
            after_hyphen = t.endswith(HYPHEN)
    return out


def bible_words(directory: Path) -> Counter:
    """Every word of a local copy of the 1895 Grabar Bible's chapter pages
    (``t<Book>_<n>.htm``, arak29.org): the Armenian letter runs of each page. Read only,
    never fetched here (maintainer, 2026-12-16, C4)."""
    out: Counter = Counter()
    files = sorted(directory.glob("t*.htm"))
    if not files:
        raise FileNotFoundError(f"{directory} has no t<Book>_<n>.htm chapter pages")
    for f in files:
        for m in WORD.finditer(f.read_text(encoding="utf-8", errors="replace")):
            out[fold(m.group(0))] += 1
    return out


def words_sha256(words: Counter) -> str:
    """A word list's hash (``form<TAB>count`` lines, sorted): what pins a local copy
    that can't be committed."""
    body = "".join(f"{w}\t{n}\n" for w, n in sorted(words.items()))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def sheet_ruling(row: dict, action: str, scope: str, decided_at: str,
                 reading: str | None = None, note: str | None = None) -> dict:
    """The ruling the candidate sheet saves for ``row`` (``sheets.candidates_page`` builds
    the same in the page's script, from the ids written here into ``row``)."""
    r: dict = {"id": row["form_id"] if scope == "form" else row["token_id"], "scope": scope,
               "quoted": row["quoted"], "action": action, "decided_by": "maintainer",
               "decided_at": decided_at}
    if scope == "token":
        r["line"] = row["line"]
    if action == "join" and reading and reading != row["quoted"].replace(HYPHEN, ""):
        r["reading"] = reading
    if note:
        r["note"] = note
    return r


GROUPS = ("confirmed", "ruled", "schwa", "misread", "compound", "other")
GROUP_NOTES = {
    "confirmed": "the joined word is written whole elsewhere",
    "ruled": "already ruled",
    "schwa": "written whole elsewhere without the line-break ը: a reading is proposed",
    "misread": "a short word or abbreviation before the hyphen, not a broken word: "
               "keep, and correct in the labeler",
    "compound": "both halves are words of their own: a compound, or two words",
    "other": "a rare word or name, written whole nowhere else",
}


def _schwa_reading(b: Break, vocab: Counter) -> str | None:
    """The joined word less the fewest ը that makes a word written whole elsewhere."""
    joined = b.joined
    at = [i for i, ch in enumerate(joined) if ch in SCHWA]
    for k in range(1, min(len(at), MAX_SCHWAS) + 1):
        for drop in combinations(at, k):
            w = "".join(ch for i, ch in enumerate(joined) if i not in drop)
            if vocab[fold(w)]:
                return w
    return None


def _misread(b: Break, vocab: Counter) -> bool:
    """The hyphen likely stands for something else: the right half is a word of its own
    and the left half is a letter numeral or a short word (``Ե֊ զայլսն`` for ``Ե․``),
    or reads as a word with ``և`` for its last ``ե`` (``մինչե֊`` for ``մինչև``)."""
    if not b.right or not vocab[fold(b.right)]:
        return False
    if len(b.left) <= 2 and b.left[0].isupper():
        return True
    return b.left[-1] in "եԵ" and any(vocab[fold(b.left[:-1] + e)] for e in ("և", "եւ"))


def classify(b: Break, vocab: Counter, rulings: Rulings) -> tuple[str, str | None]:
    """A line-end hyphen's group (``GROUPS``) and, for ``schwa``, the proposed reading."""
    r = rulings.for_token(b.line)
    if (r and fold(r.quoted) == fold(b.quoted)) or rulings.for_form(b.quoted):
        return "ruled", None
    if b.right and vocab[fold(b.joined)]:
        return "confirmed", None
    reading = _schwa_reading(b, vocab) if b.right else None
    if reading:
        return "schwa", reading
    if _misread(b, vocab):
        return "misread", None
    if b.right and vocab[fold(b.left)] and vocab[fold(b.right)]:
        return "compound", None
    return "other", None
