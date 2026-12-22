"""The committed data's text format (AGENTS.md, "Data storage"): JSON with one record per
line, so every file stays one JSON document (readers keep ``json.loads``) and a change to
one record changes one line of the file.

Every writer of committed line data goes through here, so a file written by a runner, the
transcribe page, ``migrate``, the region conversion or the labeler's ``promote-practice``
comes out byte-identical (``tests/test_jsonfmt.py``). It lives in the shared package so the
labeler's container, which installs only ``grabar_shared`` and the labeler, can write it;
``dev.line_review.jsonfmt`` re-exports it for the repo's tools.

Stdlib only: the OCR engine venvs load it too (by path: see ``dev/line_review/jsonfmt.py``).
"""

from __future__ import annotations

import json

# The fields written one entry per line, by kind of file.
PREDICTIONS = ("lines", "stale", "stale_settings", "no_reading", "fallback", "failures")
SAMPLE = ("picks", "dropped", "selected")
VERIFIED = ("lines",)
REGIONS = ("regions",)


def one(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def dumps(obj: dict | list, expand: tuple[str, ...] = ()) -> str:
    """A list as one item per line; a dict as one field per line, and the fields named in
    ``expand`` (a dict or list) as one entry per line."""
    if isinstance(obj, list):
        return "[\n" + ",\n".join(f" {one(x)}" for x in obj) + "\n]\n" if obj else "[]\n"
    if not obj:
        return "{}\n"
    parts = []
    for k, v in obj.items():
        if k in expand and isinstance(v, dict) and v:
            body = ",\n".join(f"  {one(kk)}: {one(vv)}" for kk, vv in v.items())
            parts.append(f"{one(k)}: {{\n{body}\n }}")
        elif k in expand and isinstance(v, list) and v:
            body = ",\n".join(f"  {one(x)}" for x in v)
            parts.append(f"{one(k)}: [\n{body}\n ]")
        else:
            parts.append(f"{one(k)}: {one(v)}")
    return "{\n " + ",\n ".join(parts) + "\n}\n"


def jsonl(rows: list[dict]) -> str:
    """JSON Lines, compact (the confidence records: one header row, then one per line)."""
    return "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows)
