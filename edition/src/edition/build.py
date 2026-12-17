"""Build an edition: a release of one source, its layout and the work's units, turned
into a reading text per unit with its segments, checked against the invariants.

The build is deterministic: the same inputs and code give the same edition. It reads
nothing live (Phase 13, "What can start now").
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from . import joins, paragraphs, segments
from .layout import Layout, RegionStore, bbox_of
from .release import Release
from .units import Unit


class BuildError(ValueError):
    """The inputs don't fit together, or the reading breaks an invariant."""


@dataclass(frozen=True)
class Box:
    """The region a line's text was read from, and its polygon: the layout's, or the
    release's after a bad-crop fix moved the line."""

    region: str
    bbox: tuple[float, float, float, float]
    boundary: tuple[tuple[float, float], ...]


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
    moved: dict[str, Box] = field(default_factory=dict)  # line -> the release's region, when not the layout's
    rulings: joins.Rulings = field(default_factory=joins.Rulings)
    join_plans: dict[str, joins.Plan] = field(default_factory=dict)  # unit -> what its joins did
    paragraphs: Counter = field(default_factory=Counter)  # paragraph rule -> breaks

    def line_unit(self) -> dict[str, str]:
        return {lid: u for u, r in self.readings.items() for lid in r.lines}

    def box(self, line_id: str) -> Box:
        """The region and polygon the viewer boxes for a line."""
        if line_id in self.moved:
            return self.moved[line_id]
        ln = self.layout.lines[line_id]
        return Box(ln.region, ln.bbox, ln.boundary)

    def title(self, unit_id: str) -> str | None:
        """A section's title: the text of its first run of heading lines (a season's
        heading follows the epigraph that opens its section), else of its first line."""
        r = self.readings.get(unit_id)
        if not r:
            return None
        heads: list[str] = []
        for lid in r.lines:
            if self.layout.lines[lid].kind == "title":
                heads.append(self.release.text(lid))
            elif heads:
                break
        return " ".join(heads) if heads else self.release.text(r.lines[0])


def build(
    edition_id: str,
    source: dict,
    layout: Layout,
    release: Release,
    units: list[Unit],
    members: dict[str, list[str]],
    regions: RegionStore | None = None,
    rulings: joins.Rulings | None = None,
) -> Edition:
    """``regions`` gives the boundary of a region the release moved a line to; a build
    whose release moved a line refuses to run without it. ``rulings``: the join rulings
    (``data/edition/joins.jsonl``); none, every line-end hyphen is joined."""
    if release.layout_id != layout.layout_id:
        raise BuildError(f"release {release.release_id} is on layout {release.layout_id}, "
                         f"not {layout.layout_id}")
    unknown = sorted(set(release.lines) - set(layout.lines))
    if unknown:
        raise BuildError(f"{len(unknown)} release lines are not in the layout: {unknown[:5]}")
    ed = Edition(edition_id, source, layout, release, units, members,
                 rulings=rulings or joins.Rulings())
    cols = paragraphs.columns(layout)
    for lid, lt in release.lines.items():
        if lt.region is None or lt.region == layout.lines[lid].region:
            continue
        b = regions.boundary(lt.region) if regions else None
        if not b:
            raise BuildError(f"{lid} is on region {lt.region} in the release, which the "
                             "region store lacks")
        ed.moved[lid] = Box(lt.region, bbox_of(b), b)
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
        jp = joins.plan(have, release.text, ed.rulings)
        ed.join_plans[unit.unit_id] = jp
        bounds = dict(jp.boundaries)
        for p, n in zip(have, have[1:]):
            if p in bounds:
                continue
            rule = paragraphs.rule(layout, cols, release.text, p, n)
            if rule:
                bounds[p] = segments.Boundary("para", rule)
                ed.paragraphs[rule] += 1
        reading = segments.build(unit.unit_id, have, release.text, bounds, jp.deletes)
        errs += segments.check(reading, release.text)
        ed.readings[unit.unit_id] = reading
    placed = ed.line_unit()
    for lid, lt in release.lines.items():
        if lt.text and lid not in placed:
            errs.append(f"{lid} has text but is in no unit's reading")
    if errs:
        raise BuildError(f"{len(errs)} invariant failures, first: " + "; ".join(errs[:5]))
    return ed
