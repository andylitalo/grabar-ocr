"""The seed bundle's format, shared by its writer (``labeler_app/seed/build.py``, root
env) and its reader (``labeler.cli load``): one ``page_<N>.jsonl`` per page, a header
line, then one record per line. Scratch, never committed."""

from __future__ import annotations

import json
from pathlib import Path

FORMAT, VERSION = "labeler-seed", 1


class SeedError(ValueError):
    """A bundle that doesn't fit, or a tree that mustn't be seeded from."""


def read_page(path: Path) -> tuple[dict, list[dict]]:
    header, *lines = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if (header.get("format"), header.get("version")) != (FORMAT, VERSION):
        raise SeedError(f"{path}: not a {FORMAT} v{VERSION} bundle")
    return header, lines


def parse_pages(spec: str) -> list[int]:
    """``520-530,545`` -> the pages."""
    pages: list[int] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        pages.extend(range(int(a), int(b or a) + 1))
    return pages


def refuse_public_answers(repo: Path) -> None:
    """Phase 12, "Seed and export": the seed refuses to run while answer files are in the
    public tree (``data/transcriptions/``, which left this repo at the region migration's
    step 4b for ``grabar-ocr-private``)."""
    found = sorted((repo / "data" / "transcriptions").rglob("*.json"))
    if found:
        raise SeedError(
            f"answer files in the public tree ({found[0]}, …): move them to "
            "grabar-ocr-private before seeding"
        )
