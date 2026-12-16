"""Write an edition out: the tables, and the files the reader loads.

``OUT/tables/<table>.jsonl``: the schema's tables (Phase 13, "Schema"), each a header
line, then one compact JSON object per row (AGENTS.md, "Data storage").

``OUT/reader/v/<edition>/``: what the reader fetches, all static and never changed once
published (a new build is a new edition id):

- ``index.json``: the edition, its licence and credit, and the units in order.
- ``units/<unit>.json``: a section's lines (id, page, text as printed), its reading text
  and its segments, each ``[r_start, r_end, op, line index, l_start, l_end]`` plus the
  rule, decision and status when a segment has them.
- ``pages/<page>.json``: a page's image path and render size, and each line's box and
  polygon in render pixels.

``OUT/report.json``: counts, and the lines left out of the reading.

Nothing is written into an existing folder: make a new one per build.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .build import Edition
from .units import file_name

TABLE_FORMAT = "grabar-edition table"
READER_FORMAT = "grabar-edition reader"
VERSION = 1


class BundleError(ValueError):
    """The output folder isn't new."""


def _dump(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _write_jsonl(path: Path, header: dict, rows: list[dict]) -> None:
    path.write_text("".join(_dump(r) + "\n" for r in [header, *rows]), encoding="utf-8")


def _write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump(obj) + "\n", encoding="utf-8")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def image_path(source_id: str, page: int) -> str:
    """A page image's path under the public image root (D4; uploaded in step 4)."""
    return f"images/{source_id}/page_{page}.webp"


def edition_record(ed: Edition, code_commit: str | None, inputs: dict[str, str]) -> dict:
    return {
        "edition_id": ed.edition_id,
        "base_source": ed.source["source_id"],
        "base_release": ed.release.release_id,
        "layout_id": ed.layout.layout_id,
        "lexicon_sha256": None,  # no normalization rules yet (steps 3, 5, 7)
        "inputs": inputs,
        "code_commit": code_commit,
    }


def _title(ed: Edition, unit_id: str) -> str | None:
    """A section's title for the index: its first line's text, until entries have titles."""
    r = ed.readings.get(unit_id)
    return ed.release.text(r.lines[0]) if r else None


def tables(ed: Edition, edition: dict) -> dict[str, list[dict]]:
    src = ed.source["source_id"]
    lay = ed.layout
    rel = ed.release
    page_volume: dict[int, str] = {}
    for unit in ed.units:
        if unit.kind == "section":
            for lid in ed.members[unit.unit_id]:
                page_volume.setdefault(lay.lines[lid].page, unit.parent_id)
    return {
        "source": [{k: v for k, v in ed.source.items() if k != "default"}],
        "page": [
            {"source_id": src, "page": p.page, "printed": p.printed,
             "volume": page_volume.get(p.page), "image_path": image_path(src, p.page),
             "render_w": p.render_w, "render_h": p.render_h, "render_sha256": None}
            for p in lay.pages.values()
        ],
        "layout": [{"source_id": src, "layout_id": lay.layout_id, "sha256": lay.sha256}],
        "region": [
            {"source_id": src, "region_id": ln.region, "page": ln.page,
             "boundary": [list(pt) for pt in ln.boundary], "bbox": list(ln.bbox)}
            for ln in lay.lines.values()
        ],
        "layout_line": [
            {"source_id": src, "layout_id": lay.layout_id, "line_id": ln.line_id,
             "region_id": ln.region, "page": ln.page, "ord": ln.ord, "kind": "body"}
            for ln in lay.lines.values()
        ],
        # splits and merges: none recorded in review-2026's files (Phase 9 keeps
        # `superseded_by` in the review files); filled when a layout records them
        "line_lineage": [],
        "release": [
            {"source_id": src, "release_id": rel.release_id, "kind": rel.kind,
             "layout_id": rel.layout_id, "exported_at": rel.at, "sha256": rel.sha256}
        ],
        "line_text": [
            {"source_id": src, "release_id": rel.release_id, "line_id": lid,
             "text": lt.text, "sha256": _sha(lt.text), "status": lt.status}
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
        "segment": [
            {"edition_id": ed.edition_id, "unit_id": uid, "seq": s.seq,
             "r": [s.r_start, s.r_end], "op": s.op, "source_id": src, "line_id": s.line_id,
             "l": [s.l_start, s.l_end], "rule_id": s.rule_id, "decision_id": s.decision_id,
             "status": s.status}
            for uid, r in ed.readings.items()
            for s in r.segments
        ],
    }


def reader_files(ed: Edition, edition: dict) -> dict[str, object]:
    """The reader's files, by path under ``reader/v/<edition>/``."""
    src = ed.source["source_id"]
    lay = ed.layout
    rel = ed.release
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
            title=_title(ed, u.unit_id),
            file=f"units/{file_name(u.unit_id)}.json" if r else None,
            pages=[pages[0], pages[-1]] if pages else None,
            lines=len(r.lines) if r else 0,
        )
        index_units.append(entry)
        if not r:
            continue
        line_index = {lid: i for i, lid in enumerate(r.lines)}
        out[entry["file"]] = {
            "format": READER_FORMAT, "kind": "unit", "version": VERSION,
            "edition": ed.edition_id, "source": src, "release": rel.release_id,
            "unit": {"id": u.unit_id, "parent": u.parent_id, "key": u.key},
            "lines": [[lid, lay.lines[lid].page, rel.text(lid)] for lid in r.lines],
            "text": r.text,
            "segments": [
                [s.r_start, s.r_end, s.op, line_index[s.line_id], s.l_start, s.l_end]
                + ([s.rule_id, s.decision_id, s.status]
                   if s.rule_id or s.decision_id or s.status != "auto" else [])
                for s in r.segments
            ],
            "pages": pages,
        }
    shown = {lid for r in ed.readings.values() for lid in r.lines}
    for p in lay.pages.values():
        lines = {ln.line_id: {"bbox": list(ln.bbox), "boundary": [list(pt) for pt in ln.boundary]}
                 for ln in lay.lines.values() if ln.page == p.page}
        if not shown & set(lines):
            continue
        out[f"pages/{p.page}.json"] = {
            "format": READER_FORMAT, "kind": "page", "version": VERSION,
            "edition": ed.edition_id, "source": src, "page": p.page, "printed": p.printed,
            "image": image_path(src, p.page), "width": p.render_w, "height": p.render_h,
            "lines": lines,
        }
    out["index.json"] = {
        "format": READER_FORMAT, "kind": "index", "version": VERSION,
        "edition": edition,
        "source": {k: ed.source.get(k) for k in ("source_id", "title", "place", "printed_year",
                                                 "printing", "license", "credit")},
        "release": {"id": rel.release_id, "kind": rel.kind, "at": rel.at,
                    "book": rel.certainty.get("book")},
        "units": index_units,
    }
    return out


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
                     for op in ("copy", "break", "join", "insert", "delete", "correct")},
        "without_text": {u: {"lines": len(lids), "first": lids[0], "last": lids[-1]}
                         for u, lids in ed.without_text.items()},
    }


def write(ed: Edition, out: Path, code_commit: str | None, inputs: dict[str, str]) -> dict:
    """Write the bundle into ``out``, a new or empty folder. Returns the report."""
    if out.exists() and any(out.iterdir()):
        raise BundleError(f"{out} is not empty: write each build to a new folder")
    edition = edition_record(ed, code_commit, inputs)
    (out / "tables").mkdir(parents=True)
    for name, rows in tables(ed, edition).items():
        header = {"format": TABLE_FORMAT, "table": name, "version": VERSION,
                  "edition": ed.edition_id, "rows": len(rows)}
        _write_jsonl(out / "tables" / f"{name}.jsonl", header, rows)
    base = out / "reader" / "v" / ed.edition_id
    for rel, obj in reader_files(ed, edition).items():
        _write_json(base / rel, obj)
    rep = report(ed)
    (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n",
                                     encoding="utf-8")
    return rep
