"""The practice keys' verification file (docs/phase_12_hosted_labeler.md, "Practice
pages"): a Claude Code session compares every line of a practice key with its crop and
records a verdict per line; the key is loaded only when every line is marked ``agree`` at
the key's current version. The layout tools write and check the file
(``dev/line_review/practice.py``); the labeler's ``load-practice`` checks it again with
the same functions. Stdlib only.

**The file,** ``<private>/transcriptions/practice/verify_<N>.jsonl``: a header line, then
one verdict per line, appended in the order they were made::

    {"format": "practice-verify", "version": 1, "page": 497}
    {"region": "p497/1744a78f7105cf16", "key_sha256": "…", "verdict": "agree", "note": "", "at": "2026-12-08T10:02:11+00:00"}

- ``region``: the key line's region (``p<N>/<16 hex>``) on the header's page;
- ``key_sha256``: the version of the key the verdict was made on, ``key_version`` of the
  key line's text: a verdict on an earlier text of the line is stale;
- ``verdict``: ``agree`` (the key is the printed line, after the fold), ``key-wrong``
  (the note gives the reading the print shows) or ``unsure`` (the note says why);
- ``note``: a string, required (non-empty) unless the verdict is ``agree``;
- ``at``: when the verdict was made, ISO 8601 with a time zone.

A line's verdict is its last record in the file: a line re-verified after its key was
fixed gets a new record, and the old one stays as history.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from datetime import datetime

FORMAT, VERSION = "practice-verify", 1
VERDICTS = ("agree", "key-wrong", "unsure")
FIELDS = ("region", "key_sha256", "verdict", "note", "at")
_REGION = re.compile(r"p(\d+)/[0-9a-f]{16}")
_SHA = re.compile(r"[0-9a-f]{64}")


def key_version(text: str) -> str:
    """The version of a key line: the sha256 of its text as stored (UTF-8, not folded),
    so any change to the stored text, even one the fold would undo, asks for a new
    verdict."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def header(page: int) -> dict:
    return {"format": FORMAT, "version": VERSION, "page": page}


def record_errors(rec: object, page: int) -> list[str]:
    """What is wrong with one verdict record of page ``page``'s file (empty if nothing)."""
    if not isinstance(rec, dict):
        return ["not a JSON object"]
    errors = []
    missing = [f for f in FIELDS if f not in rec]
    extra = sorted(set(rec) - set(FIELDS))
    if missing:
        errors.append(f"missing {', '.join(missing)}")
    if extra:
        errors.append(f"unknown field(s) {', '.join(extra)}")
    region = rec.get("region")
    m = _REGION.fullmatch(region) if isinstance(region, str) else None
    if "region" in rec and not m:
        errors.append(f"region {region!r} is not p<N>/<16 hex>")
    elif m and int(m.group(1)) != page:
        errors.append(f"region {region} is not on page {page}")
    sha = rec.get("key_sha256")
    if "key_sha256" in rec and not (isinstance(sha, str) and _SHA.fullmatch(sha)):
        errors.append(f"key_sha256 {sha!r} is not 64 lowercase hex digits")
    verdict = rec.get("verdict")
    if "verdict" in rec and verdict not in VERDICTS:
        errors.append(f"verdict {verdict!r} is not one of {', '.join(VERDICTS)}")
    note = rec.get("note")
    if "note" in rec and not isinstance(note, str):
        errors.append("note is not a string")
    elif verdict in VERDICTS and verdict != "agree" and not (note or "").strip():
        errors.append(f"verdict {verdict} needs a note")
    at = rec.get("at")
    if "at" in rec:
        try:
            if datetime.fromisoformat(at).tzinfo is None:
                errors.append(f"at {at!r} has no time zone")
        except (TypeError, ValueError):
            errors.append(f"at {at!r} is not an ISO 8601 time")
    return errors


def parse(text: str, page: int) -> tuple[list[dict], list[str]]:
    """``(records, errors)`` of a verify file's ``text`` for page ``page``: the verdict
    records that pass ``record_errors``, in file order, and every format error, each
    naming its line number. A file with any error is not to be trusted at all: callers
    refuse it (the records returned are only safe to read, never to load from)."""
    rows = [(n, s) for n, s in enumerate(text.splitlines(), start=1) if s.strip()]
    if not rows:
        return [], ["empty file: no header"]
    records, errors = [], []
    for n, s in rows:
        try:
            obj = json.loads(s)
        except json.JSONDecodeError as e:
            errors.append(f"line {n}: not JSON ({e.msg})")
            continue
        if n == rows[0][0]:
            if obj != header(page):
                errors.append(f"line {n}: header {obj!r} is not {header(page)!r}")
            continue
        if errs := record_errors(obj, page):
            errors += [f"line {n}: {e}" for e in errs]
        else:
            records.append(obj)
    return records, errors


def current(records: Iterable[Mapping]) -> dict[str, Mapping]:
    """Each region's verdict: its last record."""
    return {r["region"]: r for r in records}


def unverified(regions: Iterable[str], key: Mapping[str, str],
               records: Iterable[Mapping]) -> dict[str, str]:
    """The lines of a practice page not ready to load, each with why. ``regions``: every
    line of the page (the layout's regions); ``key``: region -> the key's text as typed,
    the raw text of the private page file (``transcriptions/practice/page_<N>.json``)
    before ``text.normalize``, for the lines typed with status ``done``; ``records``: the
    verify file's records, from a ``parse`` with no errors. Why: ``not typed`` (a region
    missing from ``key``), ``no verdict``, ``stale`` (the verdict was made on another text
    of the line), ``key-wrong`` or ``unsure``. Empty: the page's key is complete and
    verified. Records on regions outside ``regions`` (a line reshaped since) are
    ignored."""
    latest = current(records)
    out = {}
    for region in regions:
        text = key.get(region)
        rec = latest.get(region)
        if text is None:
            out[region] = "not typed"
        elif rec is None:
            out[region] = "no verdict"
        elif rec["key_sha256"] != key_version(text):
            out[region] = "stale"
        elif rec["verdict"] != "agree":
            out[region] = rec["verdict"]
    return out
