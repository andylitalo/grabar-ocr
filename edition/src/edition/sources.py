"""The printings the edition links to: ``data/edition/sources.json``, hand-written
(Phase 13, "More than one source"). Every page, layout, line id and release belongs to
one source; a bare line id (``p458.003``) is the default source's."""

from __future__ import annotations

import json
from pathlib import Path

FORMAT = "grabar-edition sources"
FIELDS = ("source_id", "title", "layout", "license", "credit")


class SourceError(ValueError):
    """The sources file is malformed."""


def load(path: Path) -> dict[str, dict]:
    """The sources by id, in file order. Exactly one is the default."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("format") != FORMAT or doc.get("version") != 1:
        raise SourceError(f"{path} is not a {FORMAT} v1 file")
    out: dict[str, dict] = {}
    for s in doc["sources"]:
        missing = [f for f in FIELDS if not s.get(f)]
        if missing:
            raise SourceError(f"source {s.get('source_id')!r} lacks {', '.join(missing)}")
        if s["source_id"] in out:
            raise SourceError(f"source {s['source_id']} is listed twice")
        if ":" in s["source_id"]:
            raise SourceError(f"source id {s['source_id']!r} has a ':'")
        out[s["source_id"]] = s
    if sum(1 for s in out.values() if s.get("default")) != 1:
        raise SourceError(f"{path} must mark exactly one source as the default")
    return out


def default(sources: dict[str, dict]) -> dict:
    return next(s for s in sources.values() if s.get("default"))


def qualify(source_id: str, line_id: str) -> str:
    """A line's id across sources: ``J1915:p458.003``."""
    return f"{source_id}:{line_id}"


def split(ref: str, sources: dict[str, dict]) -> tuple[str, str]:
    """``(source id, line id)`` of a qualified or bare line id."""
    if ":" in ref:
        source_id, line_id = ref.split(":", 1)
        if source_id not in sources:
            raise SourceError(f"unknown source {source_id!r} in {ref!r}")
        return source_id, line_id
    return default(sources)["source_id"], ref
