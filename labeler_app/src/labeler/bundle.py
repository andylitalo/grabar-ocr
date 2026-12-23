"""The seed bundle's format, shared by its writer (``labeler_app/seed/build.py``, root
env) and its reader (``labeler.cli load``): one ``page_<N>.jsonl`` per page, a header
line, then one record per line. Scratch, never committed.

v2: the header's ``groups`` says where the lines' groups came from, ``{"from": "freeze",
"freeze": path, "freeze_sha256", "seed_sha256"}`` (the book-wide run's frozen
``signals-trio``) or ``{"from": "dev"}`` (the trio's agreement on the readings given, for
local runs only); each line record has ``group``, ``consensus`` or ``flagged``.

v3: the header's ``raw`` names the raw engines (``tess-calfa-n``, ``paddle-calfa-tiny``)
whose readings each line's ``readings`` carries beside the correctors' (``engines``), for
the pick screen (maintainer, 2026-12-04). A drop-cap line may carry ``capital``,
``{"pos": int, "letters": {reader: letter|null}}``, from the capital check (the
readers ``tess-calfa-n``, ``paddle-calfa-tiny`` and ``draft``, or ``typed`` and ``draft``), and
the header then names its file (``capitals: {file, sha256}``); both optional, so still
v3. A v3 header names no book: every v3 bundle is the Տօնացոյց's (``book``; the book key,
docs/backlog/second_book.md, step 1). Bundle v4, which names its book, is step 2."""

from __future__ import annotations

import json
from pathlib import Path

FORMAT, VERSION = "labeler-seed", 3  # v3 (2026-12-04): raw engine readings, capitals
V3_BOOK = "tonatsoyts"  # the book of a header that names none (every v3 bundle)


class SeedError(ValueError):
    """A bundle that doesn't fit, or a tree that mustn't be seeded from."""


def read_page(path: Path) -> tuple[dict, list[dict]]:
    header, *lines = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if header.get("format") == FORMAT and header.get("version") in (1, 2):
        raise SeedError(
            f"{path}: a {FORMAT} v{header['version']} bundle, which has no raw engine "
            "readings: rebuild it with labeler_app/seed/build.py"
        )
    if (header.get("format"), header.get("version")) != (FORMAT, VERSION):
        raise SeedError(f"{path}: not a {FORMAT} v{VERSION} bundle")
    return header, lines


def book(header: dict) -> str:
    """The book of a bundle page: its header's ``book``, else ``V3_BOOK``."""
    return header.get("book", V3_BOOK)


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
