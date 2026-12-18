"""Write an edition out: the tables, and the files the reader loads.

``OUT/tables/<table>.jsonl``: the schema's tables (Phase 13, "Schema"), each a header
line, then one compact JSON object per row (AGENTS.md, "Data storage"). A segment's
spans are written as pairs, ``r: [r_start, r_end]`` and ``l: [l_start, l_end]``.

``OUT/reader/v/<edition>/``: what the reader (``reader_web/``) fetches, all static and
never changed once published (a new build is a new edition id). Version 2, the format
step 4 settled; the reader refuses any other. No file names a host: the data and image
roots are in ``reader_web/editions.json``.

- ``index.json``: the edition, its source with licence and credit, the release and its
  estimate, every page of the layout (``[page, printed, volume]``) in book order, the
  units in order, the rules a segment can name (``{rule_id: {kind, action, note}}``),
  the retired line ids and their successors, and ``translations`` (none yet).
- ``units/<unit>.json``: a section's lines, each ``[id, page, text as printed, kind,
  side]`` (kind ``body`` or ``title``; side ``l``, ``r``, ``w`` or ``s``:
  ``paragraphs.sides``), its reading text and its sha256, its segments, each
  ``[r_start, r_end, op, line index, l_start, l_end]`` plus the rule, decision and
  status when a segment has them, and the decisions those name.
- ``pages/<page>.json``, for every page of the layout: its render size, its images
  (``[[width, height, path], ...]``, smallest first, the path under the image root) and
  each line's box, polygon in render pixels, and the unit whose reading holds it (null
  for a line without text, as p.641's).

``OUT/report.json``: counts, the lines left out of the reading, the lines a release moved
to another region, and the layout's lines retired without a successor.

Nothing is written into an existing folder: make a new one per build. The bundle is
staged in a folder beside ``OUT`` and renamed into place, so a failed build leaves
nothing behind.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import joins, paragraphs, segments
from .build import Edition
from .layout import lineage
from .units import file_name

TABLE_FORMAT = "grabar-edition table"
READER_FORMAT = "grabar-edition reader"
VERSION = 1  # the tables'
READER_VERSION = 2  # the reader files' (step 4); the reader accepts only this one
IMAGE_WIDTHS = (1100,)  # the public images' widths below the render's own (D4; step 4)


class BundleError(ValueError):
    """The output folder isn't new."""


def _dump(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def write_jsonl(path: Path, header: dict, rows: list[dict]) -> None:
    path.write_text("".join(_dump(r) + "\n" for r in [header, *rows]), encoding="utf-8")


def _write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump(obj) + "\n", encoding="utf-8")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def image_files(source_id: str, page: int, render_w: int, render_h: int) -> list[list]:
    """A page's public images (D4), smallest first, as ``[width, height, path]`` with the
    path under the image root: each of ``IMAGE_WIDTHS`` narrower than the render, then
    the render's own size. ``edition images`` writes them; their sizes follow from the
    render's, so a build needs no image."""
    out = [[w, round(render_h * w / render_w), f"{source_id}/p{page}-{w}.webp"]
           for w in IMAGE_WIDTHS if w < render_w]
    return out + [[render_w, render_h, f"{source_id}/p{page}-{render_w}.webp"]]


def image_path(source_id: str, page: int, render_w: int, render_h: int) -> str:
    """A page's full-size public image, under the image root (the ``page`` table's)."""
    return image_files(source_id, page, render_w, render_h)[-1][2]


def edition_record(ed: Edition, code_commit: str | None, inputs: dict[str, str]) -> dict:
    return {
        "edition_id": ed.edition_id,
        "base_source": ed.source["source_id"],
        "base_release": ed.release.release_id,
        "layout_id": ed.layout.layout_id,
        "lexicon_sha256": ed.rulings.sha256,  # the join rulings (steps 5 and 7 add theirs)
        "inputs": inputs,
        "code_commit": code_commit,
    }


def tables(ed: Edition, edition: dict) -> dict[str, list[dict]]:
    src = ed.source["source_id"]
    lay = ed.layout
    rel = ed.release
    page_volume = _page_volumes(ed)
    return {
        "source": [{k: v for k, v in ed.source.items() if k != "default"}],
        "page": [
            {"source_id": src, "page": p.page, "printed": p.printed,
             "volume": page_volume.get(p.page),
             "image_path": image_path(src, p.page, p.render_w, p.render_h),
             "render_w": p.render_w, "render_h": p.render_h, "render_sha256": None}
            for p in lay.pages.values()
        ],
        "layout": [{"source_id": src, "layout_id": lay.layout_id, "sha256": lay.sha256}],
        # the layout's regions, then those a release moved a line to
        "region": list({
            r["region_id"]: r
            for r in [
                {"source_id": src, "region_id": ln.region, "page": ln.page,
                 "boundary": [list(pt) for pt in ln.boundary], "bbox": list(ln.bbox)}
                for ln in lay.lines.values()
            ] + [
                {"source_id": src, "region_id": b.region, "page": lay.lines[lid].page,
                 "boundary": [list(pt) for pt in b.boundary], "bbox": list(b.bbox)}
                for lid, b in ed.moved.items()
            ]
        }.values()),
        "layout_line": [
            {"source_id": src, "layout_id": lay.layout_id, "line_id": ln.line_id,
             "region_id": ln.region, "page": ln.page, "ord": ln.ord, "kind": ln.kind}
            for ln in lay.lines.values()
        ],
        # the layout's retired lines with successors; one retired with none (deleted)
        # gives no row, and is listed in the report
        "line_lineage": [
            {"source_id": src, "old_line_id": old, "new_line_id": new, "relation": rel_}
            for old, new, rel_ in lineage(lay)
        ],
        "release": [
            {"source_id": src, "release_id": rel.release_id, "kind": rel.kind,
             "layout_id": rel.layout_id, "exported_at": rel.at, "certainty": rel.certainty,
             "sha256": rel.sha256}
        ],
        "line_text": [
            {"source_id": src, "release_id": rel.release_id, "line_id": lid,
             "region_id": ed.box(lid).region, "text": lt.text, "sha256": _sha(lt.text),
             "status": lt.status, "provenance": lt.provenance}
            for lid, lt in rel.lines.items()
        ],
        "unit": [
            {"unit_id": u.unit_id, "parent_id": u.parent_id, "kind": u.kind, "ord": u.ord,
             "title": u.title, "key": u.key}
            for u in ed.units
        ],
        "unit_line": [
            {"unit_id": uid, "source_id": src, "line_id": lid, "ord": i}
            for uid, lids in ed.members.items()
            for i, lid in enumerate(lids)
        ],
        "edition": [edition],
        "reading": [
            {"edition_id": ed.edition_id, "unit_id": uid, "text": r.text, "sha256": _sha(r.text)}
            for uid, r in ed.readings.items()
        ],
        "norm_rule": _norm_rules(ed),
        "norm_decision": _norm_decisions(ed),
        "segment": [
            {"edition_id": ed.edition_id, "unit_id": uid, "seq": s.seq,
             "r": [s.r_start, s.r_end], "op": s.op, "source_id": src, "line_id": s.line_id,
             "l": [s.l_start, s.l_end], "rule_id": s.rule_id, "decision_id": s.decision_id,
             "status": s.status}
            for uid, r in ed.readings.items()
            for s in r.segments
        ],
    }


def _page_volumes(ed: Edition) -> dict[int, str]:
    out: dict[int, str] = {}
    for unit in ed.units:
        if unit.kind == "section":
            for lid in ed.members[unit.unit_id]:
                out.setdefault(ed.layout.lines[lid].page, unit.parent_id)
    return out


def _reader_rules(ed: Edition) -> dict[str, dict]:
    """The rules a segment can name, for the reader's hovers: ``{id: {kind, action,
    note}}`` (``norm_rule``'s rows)."""
    return {r["rule_id"]: {"kind": r["kind"], "action": r["action"], "note": r["note"]}
            for r in _norm_rules(ed)}


def reader_files(ed: Edition, edition: dict) -> dict[str, object]:
    """The reader's files, by path under ``reader/v/<edition>/`` (version 2)."""
    src = ed.source["source_id"]
    lay = ed.layout
    rel = ed.release
    side = paragraphs.sides(lay)
    decisions = {d["decision_id"]: d for d in _norm_decisions(ed)}
    head = {"format": READER_FORMAT, "version": READER_VERSION}
    out: dict[str, object] = {}
    index_units = []
    for u in ed.units:
        entry: dict = {"id": u.unit_id, "parent": u.parent_id, "kind": u.kind, "key": u.key}
        if u.kind == "volume":
            entry["title"] = u.title
            index_units.append(entry)
            continue
        r = ed.readings.get(u.unit_id)
        pages = sorted({lay.lines[lid].page for lid in r.lines}) if r else []
        entry.update(
            title=ed.title(u.unit_id),
            file=f"units/{file_name(u.unit_id)}.json" if r else None,
            pages=[pages[0], pages[-1]] if pages else None,
            lines=len(r.lines) if r else 0,
        )
        index_units.append(entry)
        if not r:
            continue
        line_index = {lid: i for i, lid in enumerate(r.lines)}
        named = sorted({s.decision_id for s in r.segments if s.decision_id})
        out[entry["file"]] = {
            **head, "kind": "unit",
            "edition": ed.edition_id, "source": src, "release": rel.release_id,
            "unit": {"id": u.unit_id, "parent": u.parent_id, "key": u.key,
                     "title": entry["title"]},
            "lines": [[lid, lay.lines[lid].page, rel.text(lid), lay.lines[lid].kind, side[lid]]
                      for lid in r.lines],
            "text": r.text,
            "sha256": _sha(r.text),
            "segments": [
                [s.r_start, s.r_end, s.op, line_index[s.line_id], s.l_start, s.l_end]
                + ([s.rule_id, s.decision_id, s.status]
                   if s.rule_id or s.decision_id or s.status != "auto" else [])
                for s in r.segments
            ],
            "pages": pages,
            "decisions": {
                d: {k: decisions[d][k] for k in ("action", "quoted", "replacement", "note",
                                                 "decided_by", "decided_at")}
                for d in named if d in decisions
            },
        }
    read = ed.line_unit()
    by_page: dict[int, list[str]] = {}
    for ln in lay.lines.values():
        by_page.setdefault(ln.page, []).append(ln.line_id)
    for p in lay.pages.values():
        lines = {}
        for lid in by_page.get(p.page, []):
            b = ed.box(lid)
            lines[lid] = {"bbox": list(b.bbox), "boundary": [list(pt) for pt in b.boundary],
                          "unit": read.get(lid)}
        out[f"pages/{p.page}.json"] = {
            **head, "kind": "page",
            "edition": ed.edition_id, "source": src, "page": p.page, "printed": p.printed,
            "width": p.render_w, "height": p.render_h,
            "images": image_files(src, p.page, p.render_w, p.render_h),
            "lines": lines,
        }
    volumes = _page_volumes(ed)
    out["index.json"] = {
        **head, "kind": "index",
        "edition": edition,
        "source": {k: ed.source.get(k) for k in ("source_id", "title", "place", "printed_year",
                                                 "printing", "license", "license_url",
                                                 "credit")},
        "release": {"id": rel.release_id, "kind": rel.kind, "at": rel.at,
                    "book": rel.certainty.get("book")},
        "pages": [[p.page, p.printed, volumes.get(p.page)] for p in lay.pages.values()],
        "units": index_units,
        "rules": _reader_rules(ed),
        "retired": {old: list(new) for old, new in sorted(lay.retired.items())},
        "translations": [],
    }
    return out


_PARA_NOTES = {
    "para:short": f"the line stops {paragraphs.SHORT:.1%} or more of its column short",
    "para:title": "a heading line (section_heads) stands alone",
    "para:wide": "a line spanning both columns, or with no column to measure, stands alone",
    "para:initial": "the next line opens with a drop capital",
    "para:entry": "the next line starts a dated entry at the column's left edge",
    "para:heading": "the next line is a centred heading without punctuation",
}


def _norm_rules(ed: Edition) -> list[dict]:
    """The rules a build applies: the default join, the paragraph rules, each form
    ruling, and ``join:token`` for the token rulings (each a ``norm_decision``)."""
    rows = [{"rule_id": joins.DEFAULT, "kind": "join", "action": "join", "pattern": None,
             "replacement": None, "scope": "form", "decided_by": None, "decided_at": None,
             "note": "a line ending in ֊ after a letter joins the next line's first word"}]
    rows += [{"rule_id": r, "kind": "paragraph", "action": None, "pattern": None,
              "replacement": None, "scope": "form", "decided_by": None, "decided_at": None,
              "note": _PARA_NOTES[r]} for r in paragraphs.RULES]
    if any(r.scope == "token" for r in ed.rulings.rulings):
        rows.append({"rule_id": "join:token", "kind": "join", "action": None, "pattern": None,
                     "replacement": None, "scope": "token", "decided_by": None,
                     "decided_at": None, "note": "a ruling on one line's hyphen"})
    rows += [{"rule_id": r.rule_id, "kind": "join", "action": r.action, "pattern": r.quoted,
              "replacement": r.reading, "scope": "form", "decided_by": r.decided_by,
              "decided_at": r.decided_at, "note": r.note}
             for r in ed.rulings.rulings if r.scope == "form"]
    return rows


def _join_orphans(ed: Edition) -> list[str]:
    """Token rulings whose words are no longer at their line, or whose line no reading
    holds (gone from the release, or without text)."""
    read = ed.line_unit()
    out = {o for p in ed.join_plans.values() for o in p.orphans}
    out |= {r.id for r in ed.rulings.rulings if r.scope == "token" and r.line not in read}
    return sorted(out)


def _norm_decisions(ed: Edition) -> list[dict]:
    """A row per token ruling whose line the release holds (``word``: the index of the
    line's last word, the one before its ``֊``); one whose line is gone is only listed
    among the report's orphans."""
    src = ed.source["source_id"]
    out = []
    for r in ed.rulings.rulings:
        if r.scope != "token" or r.line not in ed.release.lines:
            continue
        words = joins.WORD.findall(ed.release.lines[r.line].text)
        if not words:
            continue
        out.append({"decision_id": r.id, "source_id": src, "line_id": r.line,
                    "word": len(words) - 1, "count": 1, "quoted": r.quoted,
                    "rule_id": r.rule_id, "action": r.action, "replacement": r.reading,
                    "decided_by": r.decided_by, "decided_at": r.decided_at, "note": r.note})
    return out


def _joins_report(ed: Edition) -> dict:
    plans = ed.join_plans.values()
    applied = sum((p.applied for p in plans), start=Counter())
    orphans = _join_orphans(ed)
    return {
        "actions": dict(sum((p.actions for p in plans), start=Counter())),
        "rulings": len(ed.rulings.rulings),
        "applied": dict(sorted(applied.items())),
        "unused": sorted(r.id for r in ed.rulings.rulings
                         if r.id not in applied and r.id not in orphans),
        "orphans": orphans,
        # the line ends ruled `keep`: lines for the labeler to correct (C2)
        "kept": sorted(lid for p in plans for lid, b in p.boundaries.items() if b.kind == "space"),
        "hyphen_at_unit_end": sorted(lid for p in plans for lid in p.at_end),
    }


def report(ed: Edition) -> dict:
    return {
        "edition": ed.edition_id,
        "release": ed.release.release_id,
        "units": sum(1 for u in ed.units if u.kind == "section"),
        "readings": len(ed.readings),
        "lines_in_layout": len(ed.layout.lines),
        "lines_in_release": len(ed.release.lines),
        "lines_read": sum(len(r.lines) for r in ed.readings.values()),
        "characters": sum(len(r.text) for r in ed.readings.values()),
        "segments": {op: sum(1 for r in ed.readings.values() for s in r.segments if s.op == op)
                     for op in segments.OPS},
        "without_text": {u: {"lines": len(lids), "first": lids[0], "last": lids[-1]}
                         for u, lids in ed.without_text.items()},
        "moved": {lid: {"layout": ed.layout.lines[lid].region, "release": b.region}
                  for lid, b in ed.moved.items()},
        "retired_without_successor": sorted(o for o, s in ed.layout.retired.items() if not s),
        "joins": _joins_report(ed),
        "paragraphs": dict(sorted(ed.paragraphs.items())),
    }


@contextmanager
def staged(out: Path) -> Iterator[Path]:
    """A folder to write into, renamed to ``out`` (a new or empty folder) when the block
    ends without an error, and removed when it fails, so a failed run leaves nothing."""
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise BundleError(f"{out} is not empty: write each run to a new folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".{out.name}.", dir=out.parent))
    try:
        yield tmp
        if out.exists():
            out.rmdir()  # empty, checked above
        tmp.rename(out)
    finally:
        if tmp.exists():  # not renamed into place: a failure left it
            shutil.rmtree(tmp)


def write(ed: Edition, out: Path, code_commit: str | None, inputs: dict[str, str]) -> dict:
    """Write the bundle into ``out``, a new or empty folder. Returns the report."""
    with staged(out) as tmp:
        edition = edition_record(ed, code_commit, inputs)
        (tmp / "tables").mkdir()
        for name, rows in tables(ed, edition).items():
            header = {"format": TABLE_FORMAT, "table": name, "version": VERSION,
                      "edition": ed.edition_id, "rows": len(rows)}
            write_jsonl(tmp / "tables" / f"{name}.jsonl", header, rows)
        base = tmp / "reader" / "v" / ed.edition_id
        for rel, obj in reader_files(ed, edition).items():
            _write_json(base / rel, obj)
        rep = report(ed)
        (tmp / "report.json").write_text(
            json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return rep
