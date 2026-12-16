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

Step 2 builds ``copy`` and ``break`` only; the joins, expansions and corrections come in
steps 3, 5 and 7.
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


def build(unit_id: str, line_ids: list[str], text_of: Callable[[str], str]) -> Reading:
    """The plain reading of a unit: each line's text as is, a space between two lines."""
    parts: list[str] = []
    segs: list[Segment] = []
    pos = 0
    prev: str | None = None
    for lid in line_ids:
        t = text_of(lid)
        if prev is not None:
            end = len(text_of(prev))
            segs.append(Segment(len(segs), pos, pos + 1, "break", prev, end, end))
            parts.append(" ")
            pos += 1
        segs.append(Segment(len(segs), pos, pos + len(t), "copy", lid, 0, len(t)))
        parts.append(t)
        pos += len(t)
        prev = lid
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
