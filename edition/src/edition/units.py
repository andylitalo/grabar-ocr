"""The work's units: volumes, then sections (``data/sections/sections.csv``,
``dev/line_review/sections.py``). Entries replace sections as the reading units when
docs/backlog/book_structure.md's enumeration is built (Phase 13, step 9).

A section is a run of lines in book order, from ``first_line`` to ``last_line``. Its id
is the section's own (the region that opens it, ``p456/87affe0d65bb8eb6``): stable when
another section is added, unlike a number.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

# the volume column's values -> the parent unit
PARTS = {
    "I": ("vol1", "Volume I"),
    "II": ("vol2", "Volume II"),
    "back_matter": ("back", "Back matter"),
}


class UnitError(ValueError):
    """The sections don't cut the book's lines into runs."""


@dataclass(frozen=True)
class Unit:
    unit_id: str
    parent_id: str | None
    kind: str  # volume | section
    ord: int
    title: str | None
    key: str | None  # a section's natural key, when it has one (a taregir letter, ...)


def file_name(unit_id: str) -> str:
    """A unit's id as a file name: ``p456/87affe0d65bb8eb6`` -> ``p456-87affe0d65bb8eb6``."""
    return unit_id.replace("/", "-")


def load(path: Path, book_order: list[str]) -> tuple[list[Unit], dict[str, list[str]]]:
    """The units in order, and each section's line ids in book order. Every line in
    ``book_order`` falls in exactly one section."""
    index = {lid: i for i, lid in enumerate(book_order)}
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    units: list[Unit] = []
    parts: dict[str, Unit] = {}
    members: dict[str, list[str]] = {}
    covered = 0
    for row in rows:
        part = PARTS.get(row["volume"])
        if part is None:
            raise UnitError(f"section {row['section']}: unknown volume {row['volume']!r}")
        if part[0] not in parts:
            parts[part[0]] = Unit(part[0], None, "volume", len(parts), part[1], None)
            units.append(parts[part[0]])
        for end in ("first_line", "last_line"):
            if row[end] not in index:
                raise UnitError(f"section {row['section']}: {end} {row[end]} is not in the layout")
        lo, hi = index[row["first_line"]], index[row["last_line"]]
        if lo != covered:
            gap = book_order[covered] if lo > covered else row["first_line"]
            raise UnitError(f"section {row['section']} starts at {row['first_line']}: "
                            f"the sections leave out or overlap at {gap}")
        if hi < lo:
            raise UnitError(f"section {row['section']} ends before it starts")
        lids = book_order[lo : hi + 1]
        if row.get("lines") and int(row["lines"]) != len(lids):
            raise UnitError(f"section {row['section']} has {len(lids)} lines, the file {row['lines']}")
        covered = hi + 1
        unit = Unit(row["section"], part[0], "section", len(members), None, row["key"] or None)
        units.append(unit)
        members[unit.unit_id] = lids
    if covered != len(book_order):
        raise UnitError(f"no section holds {book_order[covered]} and the lines after it")
    return units, members
