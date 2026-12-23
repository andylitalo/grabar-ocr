"""A release's line text: what the edition is built from.

Two readers, one result:

- ``from_export``: the labeler's export folder (``labeler.cli export``; Phase 12, "Seed
  and export"): ``page_<N>.jsonl`` per page (a ``grabar-ocr corrections`` v1 header, then
  one record per region) and ``certainty.json``. A retired region has a ``successor`` and
  no ``final``; it is not a line of the release. Each line keeps the region its text was
  read from: after a bad-crop fix it is not the layout's. Another book's export carries
  its prefix on every id (``ch:p101.035``), and its layout, in the book's own repo, none:
  the release's ids are read in the layout's form (``grabar_shared.ids.own``), so the
  two join, and an export of two books is refused.
- ``from_draft_book``: the committed machine draft, ``corpus/book.grabar.draft.md`` with
  ``corpus/book.grabar.draft.certainty.json`` (``pipeline.draft_book``), since the
  draft's per-page export was not kept. Every line is ``machine``, on the layout's region
  (the book names none).

Exports only, never the labeler's live state: a live view would show the plants and the
known-answer checks' answers (Phase 13, "What can start now").
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from grabar_shared import ids

STATUSES = ("machine", "single", "verified", "resolved")
KINDS = ("draft", "release", "final")
EXPORT_FORMAT = "grabar-ocr corrections"  # labeler.export.FORMAT
EXPORT_VERSION = 1
_RELEASE = re.compile(r"^Release `([^`]+)`")


class ReleaseError(ValueError):
    """The input isn't a release the edition can be built from."""


@dataclass(frozen=True)
class LineText:
    text: str
    status: str
    region: str | None = None  # the region read; None: the layout's
    provenance: str | None = None  # the engine of a machine line, else "labeler"; None: unknown


@dataclass(frozen=True)
class Release:
    release_id: str
    kind: str  # draft | release | final
    at: str
    layout_id: str
    lines: dict[str, LineText]  # by line id
    certainty: dict
    sha256: str  # of the files read

    def text(self, line_id: str) -> str:
        return self.lines[line_id].text


def _status(line_id: str, status: str) -> str:
    if status not in STATUSES:
        # `invalid` lines are resolved before a release; the edition never shows one
        raise ReleaseError(f"line {line_id} has status {status!r}")
    return status


def _kind(release: dict) -> str:
    if release.get("kind") not in KINDS:
        raise ReleaseError(f"release {release.get('name')!r} has kind {release.get('kind')!r}")
    return release["kind"]


def from_export(export: Path) -> Release:
    certainty_path = export / "certainty.json"
    if not certainty_path.exists():
        raise ReleaseError(f"{export} has no certainty.json")
    certainty = json.loads(certainty_path.read_text(encoding="utf-8"))
    release = certainty.get("release")
    if not release:
        raise ReleaseError(f"{export}: certainty.json names no release (a dry run?)")
    _kind(release)
    files = sorted(export.glob("page_*.jsonl"), key=lambda p: int(p.stem.split("_")[1]))
    if not files:
        raise ReleaseError(f"{export} has no page_<N>.jsonl files")
    digest = hashlib.sha256(certainty_path.read_bytes())
    lines: dict[str, LineText] = {}
    layouts, books = set(), set()
    for f in files:
        raw = f.read_bytes()
        digest.update(f.name.encode() + b"\0" + raw)
        rows = [json.loads(r) for r in raw.decode("utf-8").splitlines() if r]
        if not rows:
            raise ReleaseError(f"{f.name} is empty")
        header, records = rows[0], rows[1:]
        if header.get("format") != EXPORT_FORMAT or header.get("version") != EXPORT_VERSION:
            raise ReleaseError(f"{f.name} is not a {EXPORT_FORMAT} v{EXPORT_VERSION} file")
        if header.get("dev"):
            raise ReleaseError(f"{f.name} is a dev export")
        if header["release"] != release:
            raise ReleaseError(f"{f.name} is from another export")
        layouts.add(header["layout"])
        for r in records:
            if "final" not in r:
                continue  # a retired region
            final = r["final"]
            if not isinstance(final.get("text"), str):
                raise ReleaseError(f"line {r['line_id']} has no text")
            try:  # as the layout writes them: unprefixed
                book, lid = ids.own(r["line_id"])
                region_book, region = ids.own(r["region"])
            except ValueError as e:
                raise ReleaseError(f"{f.name}: {e}") from None
            if region_book != book:
                raise ReleaseError(f"line {r['line_id']} is on region {r['region']}, another book's")
            books.add(book)
            if len(books) > 1:  # before the twice check: two books' lines share own ids
                raise ReleaseError(f"the export's lines are of {len(books)} books: {sorted(books)}")
            if lid in lines:
                raise ReleaseError(f"line {r['line_id']} is in the export twice")
            status = _status(r["line_id"], final["status"])
            engine = (r.get("prefill") or {}).get("engine")
            lines[lid] = LineText(
                final["text"], status, region, engine if status == "machine" else "labeler"
            )
    if len(layouts) != 1:
        raise ReleaseError(f"the export's pages name {len(layouts)} layouts: {sorted(layouts)}")
    return Release(
        release["name"], release["kind"], release["at"], layouts.pop(), lines, certainty,
        digest.hexdigest(),
    )


def from_draft_book(book: Path, certainty_path: Path, layout_id: str) -> Release:
    certainty = json.loads(certainty_path.read_text(encoding="utf-8"))
    release = certainty.get("release")
    if not release or _kind(release) != "draft":
        raise ReleaseError(f"{certainty_path} is not a machine draft's")
    raw = book.read_bytes()
    named = None
    lines: dict[str, LineText] = {}
    for row in raw.decode("utf-8").splitlines():
        m = _RELEASE.match(row)
        if m and named is None:
            named = m.group(1)
        lid, tab, text = row.partition("\t")
        if tab and ids.is_line(lid):
            if lid in lines:
                raise ReleaseError(f"line {lid} is in {book.name} twice")
            lines[lid] = LineText(text, "machine")
    if named != release["name"]:
        raise ReleaseError(f"{book.name} is release {named!r}, its certainty {release['name']!r}")
    if len(lines) != certainty["book"]["lines"]:
        raise ReleaseError(f"{book.name} has {len(lines)} lines, its certainty {certainty['book']['lines']}")
    digest = hashlib.sha256(certainty_path.read_bytes())
    digest.update(b"\0" + raw)
    return Release(
        release["name"], release["kind"], release["at"], layout_id, lines, certainty,
        digest.hexdigest(),
    )
