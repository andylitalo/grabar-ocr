"""The practice keys' verification file (docs/phase_12_hosted_labeler.md, "Practice
pages"): a Claude Code session compares every line of a practice key with its crop and
records a verdict per line; the key is loaded only when every line is marked ``agree`` at
the key's current version. The layout tools write and check the file
(``dev/line_review/practice.py``); the labeler's ``load-practice`` checks it again with
the same functions. Stdlib only.

**The file,** ``<private>/transcriptions/practice/verify_<N>.jsonl``: a header line, then
one verdict per line, appended in the order they were made::

    {"format": "practice-verify", "version": 1, "page": 530}
    {"region": "p530/0000000000000000", "key_sha256": "…", "verdict": "agree", "note": "", "at": "2026-12-08T10:02:11+00:00"}

- ``region``: the key line's region (``p<N>/<16 hex>``) on the header's page, of the
  page's book (the file names no book: its reader passes the page's, the Տօնացոյց's
  unless it says otherwise);
- ``key_sha256``: the version of the key the verdict was made on, ``key_version`` of the
  key line's text: a verdict on an earlier text of the line is stale;
- ``verdict``: ``agree`` (the key is the printed line, after the fold), ``key-wrong``
  (the note gives the reading the print shows) or ``unsure`` (the note says why);
- ``note``: a string, required (non-empty) unless the verdict is ``agree``;
- ``at``: when the verdict was made, ISO 8601 with a time zone.

A line's verdict is its last record in the file: a line re-verified after its key was
fixed gets a new record, and the old one stays as history.

**Poorly printed letters** (maintainer, 2026-12-08), ``worn_<N>.jsonl`` beside it: a key
keeps the letter the context makes clear where the print is faded or poorly inked and
looks like another letter (Phase 12, "Text rules"). Each such letter is recorded, so the
practice feedback can explain the convention to a contributor who typed the look-alike.
A header line, then one record per letter, at most one per place, sorted by region and
offset::

    {"format": "practice-worn", "version": 1, "page": 530}
    {"region": "p530/0000000000000000", "key_sha256": "…", "at": 5, "intended": "զ", "looks_like": "ղ", "note": "", "at_time": "2026-12-08T10:02:11+00:00"}

- ``region``, ``key_sha256``: as in the verify file; a record on an earlier text of the
  line is stale;
- ``at``: the letter's offset, from 0, in the key line as the labeler shows it
  (``text.normalize`` of the stored text), the text the feedback's ``diffs`` index;
- ``intended``: the key's letter there; ``looks_like``: the letter the print looks like.
  Each is one Armenian letter (``text.LETTERS``), and they differ;
- ``note``: a string, may be empty; ``at_time``: when it was recorded, ISO 8601 with a
  time zone.

``worn_problems`` checks the records against the key: not stale, and ``intended`` still
the key's letter at ``at`` under today's ``normalize`` (a new fold rule could move it).
The file is optional: none means no poorly printed letters on the page.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from datetime import datetime

from . import ids
from . import text as tx

FORMAT, VERSION = "practice-verify", 1
VERDICTS = ("agree", "key-wrong", "unsure")
FIELDS = ("region", "key_sha256", "verdict", "note", "at")
_SHA = re.compile(r"[0-9a-f]{64}")
WORN_FORMAT, WORN_VERSION = "practice-worn", 1
WORN_FIELDS = ("region", "key_sha256", "at", "intended", "looks_like", "note", "at_time")


def key_version(text: str) -> str:
    """The version of a key line: the sha256 of its text as stored (UTF-8, not folded),
    so any change to the stored text, even one the fold would undo, asks for a new
    verdict."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def header(page: int) -> dict:
    return {"format": FORMAT, "version": VERSION, "page": page}


def _common_errors(
    rec: dict, page: int, book: str, fields: tuple[str, ...], time: str
) -> list[str]:
    """The checks a verdict and a worn record share: the fields, the region (on ``book``'s
    page ``page``), the key version and the time (field ``time``)."""
    errors = []
    missing = [f for f in fields if f not in rec]
    extra = sorted(set(rec) - set(fields))
    if missing:
        errors.append(f"missing {', '.join(missing)}")
    if extra:
        errors.append(f"unknown field(s) {', '.join(extra)}")
    region = rec.get("region")
    try:
        parsed = ids.parse_region(region) if "region" in rec else None
    except ids.UnknownPrefix as e:
        parsed = None
        errors.append(f"region {region!r}: {e}")
    except ValueError:
        parsed = None
        errors.append(f"region {region!r} is not [<prefix>:]p<N>/<16 hex>")
    if parsed is not None and parsed.book != book:
        errors.append(f"region {region} is a {parsed.book} region, not {book}'s")
    elif parsed is not None and parsed.page != page:
        errors.append(f"region {region} is not on page {page}")
    sha = rec.get("key_sha256")
    if "key_sha256" in rec and not (isinstance(sha, str) and _SHA.fullmatch(sha)):
        errors.append(f"key_sha256 {sha!r} is not 64 lowercase hex digits")
    note = rec.get("note")
    if "note" in rec and not isinstance(note, str):
        errors.append("note is not a string")
    at = rec.get(time)
    if time in rec:
        try:
            if datetime.fromisoformat(at).tzinfo is None:
                errors.append(f"{time} {at!r} has no time zone")
        except (TypeError, ValueError):
            errors.append(f"{time} {at!r} is not an ISO 8601 time")
    return errors


def record_errors(rec: object, page: int, book: str = ids.BOOKS[""]) -> list[str]:
    """What is wrong with one verdict record of ``book``'s page ``page``'s file (empty if
    nothing)."""
    if not isinstance(rec, dict):
        return ["not a JSON object"]
    errors = _common_errors(rec, page, book, FIELDS, "at")
    verdict = rec.get("verdict")
    if "verdict" in rec and verdict not in VERDICTS:
        errors.append(f"verdict {verdict!r} is not one of {', '.join(VERDICTS)}")
    note = rec.get("note")
    bad_note = "note" in rec and not isinstance(note, str)  # already reported
    if verdict in VERDICTS and verdict != "agree" and not bad_note and not (note or "").strip():
        errors.append(f"verdict {verdict} needs a note")
    return errors


def _parse(text: str, head: dict, check) -> tuple[list[dict], list[str]]:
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
            if obj != head:
                errors.append(f"line {n}: header {obj!r} is not {head!r}")
            continue
        if errs := check(obj):
            errors += [f"line {n}: {e}" for e in errs]
        else:
            records.append(obj)
    return records, errors


def parse(text: str, page: int, book: str = ids.BOOKS[""]) -> tuple[list[dict], list[str]]:
    """``(records, errors)`` of a verify file's ``text`` for page ``page``: the verdict
    records that pass ``record_errors``, in file order, and every format error, each
    naming its line number. A file with any error is not to be trusted at all: callers
    refuse it (the records returned are only safe to read, never to load from)."""
    return _parse(text, header(page), lambda obj: record_errors(obj, page, book))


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


# --- poorly printed letters (worn_<N>.jsonl) --------------------------------------------


def worn_header(page: int) -> dict:
    return {"format": WORN_FORMAT, "version": WORN_VERSION, "page": page}


def worn_record_errors(rec: object, page: int, book: str = ids.BOOKS[""]) -> list[str]:
    """What is wrong with one record of ``book``'s page ``page``'s worn file (empty if
    nothing)."""
    if not isinstance(rec, dict):
        return ["not a JSON object"]
    errors = _common_errors(rec, page, book, WORN_FIELDS, "at_time")
    at = rec.get("at")
    if "at" in rec and not (type(at) is int and at >= 0):
        errors.append(f"at {at!r} is not an offset (an integer from 0)")
    for f in ("intended", "looks_like"):
        if f in rec and not (isinstance(rec[f], str) and rec[f] in tx.LETTERS):
            errors.append(f"{f} {rec[f]!r} is not one Armenian letter")
    if rec.get("intended") is not None and rec.get("intended") == rec.get("looks_like"):
        errors.append("looks_like is the intended letter")
    return errors


def parse_worn(
    text: str, page: int, book: str = ids.BOOKS[""]
) -> tuple[list[dict], list[str]]:
    """``(records, errors)`` of a worn file's ``text`` for page ``page``, as ``parse``
    reads a verify file; two records on one place (region and ``at``) are an error too.
    Callers refuse a file with any error."""
    records, errors = _parse(
        text, worn_header(page), lambda obj: worn_record_errors(obj, page, book)
    )
    seen = set()
    for r in records:
        if (r["region"], r["at"]) in seen:
            errors.append(f"two records at {r['region']} offset {r['at']}")
        seen.add((r["region"], r["at"]))
    return records, errors


def worn_problems(key: Mapping[str, str], records: Iterable[Mapping]) -> list[tuple[str, str]]:
    """``(region, why)`` for each worn record that doesn't fit the key, in order.
    ``key``: region -> the key's text as typed (as ``unverified`` takes it); ``records``:
    from a ``parse_worn`` with no errors. Why: ``not typed``, ``stale`` (recorded on
    another text of the line), or ``the key has X at N, not Y`` (the offset no longer
    names the intended letter). Empty: every record fits."""
    out = []
    for r in records:
        text = key.get(r["region"])
        if text is None:
            out.append((r["region"], f"worn letter at {r['at']}: not typed"))
        elif r["key_sha256"] != key_version(text):
            out.append((r["region"], f"worn letter at {r['at']}: stale"))
        else:
            shown = tx.normalize(text)
            got = shown[r["at"]] if r["at"] < len(shown) else None
            if got != r["intended"]:
                out.append((r["region"], f"worn letter at {r['at']}: the key has "
                            f"{got or 'nothing'} there, not {r['intended']}"))
    return out


def worn_places(records: Iterable[Mapping]) -> dict[str, list[dict]]:
    """Each region's poorly printed letters as the labeler loads them, in offset order:
    ``[{at, intended, looks_like}]``."""
    out: dict[str, list[dict]] = {}
    for r in sorted(records, key=lambda r: (r["region"], r["at"])):
        out.setdefault(r["region"], []).append(
            {"at": r["at"], "intended": r["intended"], "looks_like": r["looks_like"]})
    return out
