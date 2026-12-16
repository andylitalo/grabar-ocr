"""The reading text of a unit, cut into segments (Phase 13, "Layers, and how they
link").

A segment maps a span of the reading text (``r_start``–``r_end``) to a span of one
line's text (``l_start``–``l_end``) with an operation:

==========  =====================================  =======================================
op          reading span                           line span
==========  =====================================  =======================================
``copy``    the same characters                    the characters
``break``   a space, or a newline between blocks   empty, at the end of the line it ends
``join``    empty                                  the line-end ``֊`` (replaces a break)
``insert``  the added characters                   the word they extend (the anchor)
``delete``  empty                                  the dropped characters
``correct`` the intended reading                   the printed word
==========  =====================================  =======================================

Two invariants hold for every reading (``check``): the segments tile the reading text,
so every character resolves to a line; and the line spans of ``copy``, ``join``,
``delete`` and ``correct``, in order, give back each line's text exactly, so the reading
text never loses a character of the print.

Step 3 adds the joins (a ``join`` in place of a ``break``; a compound's hyphen copied;
a line-break ը dropped as a ``delete``) and the paragraph breaks (a ``break`` of
``"\n"``); the expansions and corrections come in steps 5 and 7.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass

OPS = ("copy", "break", "join", "insert", "delete", "correct")
WRITES = frozenset({"copy", "break", "insert", "correct"})  # has reading characters
READS = frozenset({"copy", "join", "delete", "correct"})  # consumes line characters
BREAKS = frozenset({" ", "\n"})
STATUSES = ("auto", "reviewed", "disputed")


@dataclass(frozen=True)
class Segment:
    seq: int
    r_start: int
    r_end: int
    op: str
    line_id: str
    l_start: int
    l_end: int
    rule_id: str | None = None
    decision_id: str | None = None
    status: str = "auto"


@dataclass(frozen=True)
class Reading:
    unit_id: str
    text: str
    lines: tuple[str, ...]  # the unit's lines with text, in reading order
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Boundary:
    """What stands between a line and the next one in a reading.

    ``space`` and ``para``: a ``break`` of ``" "`` or ``"\n"``. ``join``: the line's last
    character (its ``֊``) is a ``join`` segment and nothing stands between the two words.
    ``compound``: that ``֊`` is copied as its own segment, carrying the rule, and nothing
    stands between. The rule and decision go on the break, the join or the hyphen's copy.
    """

    kind: str  # space | para | join | compound
    rule_id: str | None = None
    decision_id: str | None = None
    status: str = "auto"


@dataclass(frozen=True)
class Delete:
    """A character of a line dropped from the reading (a line-break ը of a joined word)."""

    offset: int
    rule_id: str | None = None
    decision_id: str | None = None
    status: str = "auto"


SPACE = Boundary("space")


def build(
    unit_id: str,
    line_ids: list[str],
    text_of: Callable[[str], str],
    boundaries: dict[str, Boundary] | None = None,
    deletes: dict[str, list[Delete]] | None = None,
) -> Reading:
    """The reading of a unit: each line's text, with ``boundaries[line]`` after it (a
    space when none is given) and ``deletes[line]`` dropped from it."""
    boundaries = boundaries or {}
    deletes = deletes or {}
    parts: list[str] = []
    segs: list[Segment] = []
    pos = 0

    def emit(op: str, r: str, lid: str, a: int, b: int, rule: str | None = None,
             dec: str | None = None, status: str = "auto") -> None:
        nonlocal pos
        segs.append(Segment(len(segs), pos, pos + len(r), op, lid, a, b, rule, dec, status))
        parts.append(r)
        pos += len(r)

    for i, lid in enumerate(line_ids):
        t = text_of(lid)
        last = i == len(line_ids) - 1
        bd = SPACE if last else boundaries.get(lid, SPACE)
        if bd.kind not in ("space", "para", "join", "compound"):
            raise ValueError(f"{lid}: boundary {bd.kind!r}")
        end = len(t) - 1 if bd.kind in ("join", "compound") else len(t)
        at = 0
        for d in sorted(deletes.get(lid, []), key=lambda d: d.offset):
            if not at <= d.offset < end:
                raise ValueError(f"{lid}: delete at {d.offset} outside 0–{end}")
            if d.offset > at:
                emit("copy", t[at : d.offset], lid, at, d.offset)
            emit("delete", "", lid, d.offset, d.offset + 1, d.rule_id, d.decision_id, d.status)
            at = d.offset + 1
        if end > at:
            emit("copy", t[at:end], lid, at, end)
        if last:
            continue
        if bd.kind == "join":
            emit("join", "", lid, end, end + 1, bd.rule_id, bd.decision_id, bd.status)
        elif bd.kind == "compound":
            emit("copy", t[end:], lid, end, end + 1, bd.rule_id, bd.decision_id, bd.status)
        else:
            emit("break", " " if bd.kind == "space" else "\n", lid, len(t), len(t),
                 bd.rule_id, bd.decision_id, bd.status)
    return Reading(unit_id, "".join(parts), tuple(line_ids), tuple(segs))


def check(reading: Reading, text_of: Callable[[str], str]) -> list[str]:
    """Every way ``reading`` breaks the invariants, as messages; empty when it holds."""
    errs: list[str] = []
    u = reading.unit_id
    if len(set(reading.lines)) != len(reading.lines):
        errs.append(f"{u}: a line is listed twice")
    members = set(reading.lines)
    pos = 0
    consumed: dict[str, list[tuple[int, int]]] = {lid: [] for lid in reading.lines}
    order: list[str] = []
    hanging: Segment | None = None  # a break not yet followed by a read
    for i, s in enumerate(reading.segments):
        where = f"{u} segment {i}"
        if s.seq != i:
            errs.append(f"{where}: seq {s.seq}")
        if s.op not in OPS or s.status not in STATUSES:
            errs.append(f"{where}: op {s.op!r}, status {s.status!r}")
            continue
        if s.r_start != pos or s.r_end < s.r_start or s.r_end > len(reading.text):
            errs.append(f"{where}: reading span {s.r_start}–{s.r_end}, expected from {pos}")
        pos = max(pos, s.r_end)
        if s.line_id not in members:
            errs.append(f"{where}: line {s.line_id} is not the unit's")
            continue
        line = text_of(s.line_id)
        if not 0 <= s.l_start <= s.l_end <= len(line):
            errs.append(f"{where}: line span {s.l_start}–{s.l_end} outside {s.line_id}")
            continue
        r = reading.text[s.r_start : s.r_end]
        lspan = line[s.l_start : s.l_end]
        if (s.op in WRITES) != bool(r):
            errs.append(f"{where}: {s.op} with reading text {r!r}")
        if s.op == "copy" and r != lspan:
            errs.append(f"{where}: copy of {lspan!r} reads {r!r}")
        if s.op == "break":
            if r not in BREAKS or s.l_start != len(line) or s.l_end != len(line):
                errs.append(f"{where}: break {r!r} at {s.l_start}–{s.l_end} of {s.line_id}")
            # a break hangs on the end of the line just read, and a read follows it
            if not order or order[-1] != s.line_id or hanging is not None:
                errs.append(f"{where}: break on {s.line_id}, not after the line just read")
            hanging = s
        if s.op in ("join", "delete", "insert", "correct") and not lspan:
            errs.append(f"{where}: {s.op} with an empty line span")
        if s.op in READS:
            consumed[s.line_id].append((s.l_start, s.l_end))
            if not order or order[-1] != s.line_id:
                order.append(s.line_id)
            hanging = None
    if hanging is not None:
        errs.append(f"{u}: a break ends the reading")
    if pos != len(reading.text):
        errs.append(f"{u}: the segments end at {pos} of {len(reading.text)}")
    if order != list(reading.lines):
        errs.append(f"{u}: the lines are read out of order or more than once")
    for lid, spans in consumed.items():
        at = 0
        for a, b in spans:
            if a != at:
                errs.append(f"{u}: {lid} is read from {a}, expected {at}")
                break
            at = b
        else:
            if at != len(text_of(lid)):
                errs.append(f"{u}: {lid} is read to {at} of {len(text_of(lid))}")
    return errs


def resolve(reading: Reading, offset: int) -> Segment:
    """The segment a reading character comes from: for ``copy`` its line offset is
    ``l_start + (offset - r_start)``; for ``break``, ``insert`` and ``correct`` it is
    anchored to the whole line span."""
    # the first segment ending after `offset` (r_end never decreases, and a segment with
    # no reading text ends where it starts, so it is passed over)
    segs = reading.segments
    lo = bisect_right(segs, offset, key=lambda s: s.r_end)
    if offset < 0 or lo == len(segs) or not segs[lo].r_start <= offset:
        raise IndexError(f"{reading.unit_id}: no character at {offset}")
    return segs[lo]
