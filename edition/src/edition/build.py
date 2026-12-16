"""Build an edition: a release of one source, its layout and the work's units, turned
into a reading text per unit with its segments, checked against the invariants.

The build is deterministic: the same inputs and code give the same edition. It reads
nothing live (Phase 13, "What can start now").
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import segments
from .layout import Layout
from .release import Release
from .units import Unit


class BuildError(ValueError):
    """The inputs don't fit together, or the reading breaks an invariant."""


@dataclass
class Edition:
    edition_id: str
    source: dict
    layout: Layout
    release: Release
    units: list[Unit]
    members: dict[str, list[str]]  # section -> its lines in book order (with or without text)
    readings: dict[str, segments.Reading] = field(default_factory=dict)
    without_text: dict[str, list[str]] = field(default_factory=dict)  # unit -> its lines the release lacks

    def line_unit(self) -> dict[str, str]:
        return {lid: u for u, r in self.readings.items() for lid in r.lines}


def build(
    edition_id: str,
    source: dict,
    layout: Layout,
    release: Release,
    units: list[Unit],
    members: dict[str, list[str]],
) -> Edition:
    if release.layout_id != layout.layout_id:
        raise BuildError(f"release {release.release_id} is on layout {release.layout_id}, "
                         f"not {layout.layout_id}")
    unknown = sorted(set(release.lines) - set(layout.lines))
    if unknown:
        raise BuildError(f"{len(unknown)} release lines are not in the layout: {unknown[:5]}")
    ed = Edition(edition_id, source, layout, release, units, members)
    errs: list[str] = []
    for unit in units:
        if unit.kind != "section":
            continue
        lids = members[unit.unit_id]
        # a line the release lacks (p.641, a later page) or has empty is left out of the
        # reading and listed
        have = [lid for lid in lids if release.lines.get(lid) and release.text(lid)]
        missing = [lid for lid in lids if lid not in have]
        if missing:
            ed.without_text[unit.unit_id] = missing
        if not have:
            continue
        reading = segments.build(unit.unit_id, have, release.text)
        errs += segments.check(reading, release.text)
        ed.readings[unit.unit_id] = reading
    placed = ed.line_unit()
    for lid, lt in release.lines.items():
        if lt.text and lid not in placed:
            errs.append(f"{lid} has text but is in no unit's reading")
    if errs:
        raise BuildError(f"{len(errs)} invariant failures, first: " + "; ".join(errs[:5]))
    return ed
