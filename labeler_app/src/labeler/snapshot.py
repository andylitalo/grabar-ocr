"""A working snapshot of the book's text, to download, for admins only
(docs/phase_12_hosted_labeler.md, "Download a snapshot"; maintainer, 2026-12-15).

**The text is the export's.** Each live line's final text as the export reads it
(``export.read_state`` and ``export.finals_of``): missed plants are reverted, and a change
on an audit line waiting for its decision keeps the machine text; practice pages carry
their keys. Nothing is written: no release is recorded and no page is locked. ``take``
reads it all in one REPEATABLE READ, READ ONLY transaction, so a snapshot is one state of
the database and a save never waits for it.

**Two formats**, each opening with a header that says it is a working snapshot, not a
release and not certified, as of the snapshot's time (UTC), and names the code (``code``):

- ``txt``: the pages in printed order, each under a heading naming the page and its
  printed number, then its lines in reading order, one row each; no status;
- ``jsonl``: a header object, then one object per line in reading order, ``{page,
  line_id, text, status}`` (``export.final``: machine, single, verified, resolved,
  invalid).

**Not for contributors, for now** (maintainer, 2026-12-15): a contributor's file would
point to the plants and give away the known-answer checks' answers, making *c* and the
checks meaningless.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from . import export as ex

FORMAT = "grabar-ocr snapshot"
VERSION = 1
MEDIA = {"txt": "text/plain; charset=utf-8", "jsonl": "application/x-ndjson; charset=utf-8"}
FORMATS = tuple(MEDIA)


@dataclass(frozen=True)
class Line:
    page: int
    line_id: str
    text: str | None
    status: str


@dataclass(frozen=True)
class Snapshot:
    as_of: datetime  # the transaction's start: the moment the snapshot describes
    code: str | None
    pages: list[dict]  # {page, page_number}, in printed order
    lines: list[Line]  # live lines, in reading order
    book: str = ex.DEFAULT_BOOK


def take(
    conn: psycopg.Connection, code: str | None = None, book: str = ex.DEFAULT_BOOK
) -> Snapshot:
    """Every live line of ``book``: its final text and status from one snapshot: ``conn`` must be at the
    start of its transaction (this sets it REPEATABLE READ, READ ONLY). ``code``: what
    the header names (``code()``, taken once by the app)."""
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    as_of = conn.execute("SELECT now() AS t").fetchone()["t"]
    st = ex.read_state(conn, book)
    finals = ex.finals_of(st)
    lines = [
        Line(
            r["page"],
            r["line_id"],
            finals[r["region"]]["text"],
            finals[r["region"]]["status"],
        )
        for r in st.regions
        if r["state"] == "live"
    ]
    pages = [{"page": p["page"], "page_number": p["page_number"]} for p in st.pages]
    return Snapshot(as_of.astimezone(UTC), code, pages, lines, book)


def code() -> str | None:
    """The code the snapshot ran from, if known: the checkout's commit (local runs), else
    the Cloud Run revision (``K_REVISION``), whose ``commit`` label names the commit."""
    here = Path(__file__).resolve().parent
    try:
        p = subprocess.run(
            ["git", "-C", str(here), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        p = None
    if p is not None and p.returncode == 0 and p.stdout.strip():
        return f"commit {p.stdout.strip()}"
    rev = os.environ.get("K_REVISION")
    return f"revision {rev}" if rev else None


def note(snap: Snapshot) -> str:
    """The header's first sentence."""
    t = snap.as_of.strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"Working snapshot as of {t}, not a release, not certified."


def filename(snap: Snapshot, fmt: str) -> str:
    book = "" if snap.book == ex.DEFAULT_BOOK else f"{snap.book}-"  # the Տօնացոյց's as it was
    return f"grabar-ocr-snapshot-{book}{snap.as_of.strftime('%Y-%m-%d')}.{fmt}"


def render(snap: Snapshot, fmt: str) -> str:
    """The file for ``fmt``, one of ``FORMATS`` (module docstring)."""
    return _jsonl(snap) if fmt == "jsonl" else _txt(snap)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds").replace("+00:00", "Z")


def _jsonl(snap: Snapshot) -> str:
    head = {
        "format": FORMAT,
        "version": VERSION,
        "note": note(snap),
        "as_of": _iso(snap.as_of),
        "code": snap.code,
    }
    rows = [json.dumps(head, ensure_ascii=False)]
    for ln in snap.lines:
        rec = {"page": ln.page, "line_id": ln.line_id, "text": ln.text, "status": ln.status}
        rows.append(json.dumps(rec, ensure_ascii=False))
    return "\n".join(rows) + "\n"


def _txt(snap: Snapshot) -> str:
    out = [f"Grabar OCR labeler. {note(snap)}"]
    out.append(f"Code: {snap.code}." if snap.code else "Code: unrecorded.")
    out.append(
        "Each page in printed order, under a heading with its printed number, then its "
        "lines in reading order, one per row. Practice pages carry their keys."
    )
    by_page: dict[int, list[Line]] = {}
    for ln in snap.lines:
        by_page.setdefault(ln.page, []).append(ln)
    for p in snap.pages:
        if p["page"] not in by_page:
            continue
        # the part too, in a book with two paginations (the Ճաշոց's): "(Part 1, printed 95)"
        part = ex.part_of(snap.book, p["page"])
        printed = (f" ({f'{part}, ' if part else ''}printed {p['page_number']})"
                   if p["page_number"] else "")
        out += ["", f"== Page {p['page']}{printed} ==", ""]
        out += [ln.text or "" for ln in by_page[p["page"]]]
    return "\n".join(out) + "\n"
