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
docs/backlog/second_book.md, step 1), and the Տօնացոյց's bundle stays v3.

v4 (docs/backlog/second_book.md, step 2), another book's: v3's fields, and

- ``book``: the book, one the registry names (``grabar_shared.catalogue``); its pages'
  region and line ids carry its prefix (``labeler.cli.load_page`` refuses a line that
  names another book or page);
- ``layout``: the book's layout (``chashots-2026``);
- ``groups``: ``{"from": rule, "file": path, "sha256", "seed_sha256"}``, the rule that
  made the groups (``GROUP_RULES``: ``freeze``, the book-wide run's frozen trio, or
  ``gemini-engine``, one Gemini reading's agreement with the raw engines) and the file
  it wrote; or ``{"from": "dev"}``;
- ``engines``, the correctors (one Gemini reading takes the trio's place), and ``raw``,
  the raw engines, each a list of names; a line's ``readings`` are keyed by them, as in
  v3, and stored under the same keys (``labeler.cli.stored_readings``).

Its writer is ``labeler_app/seed/build.py``'s too (step 4), with ``GRABAR_BOOK`` naming
the book; the bundle goes under the book's data root."""

from __future__ import annotations

import json
from pathlib import Path

from grabar_shared import catalogue
from grabar_shared.ids import DEFAULT_BOOK  # the book of a header that names none (v3)

# v3 (2026-12-04): raw engine readings, capitals; the Տօնացոյց's writer's (seed/build.py)
FORMAT, VERSION = "labeler-seed", 3
VERSIONS = (3, 4)  # what the reader reads: v4 names its book
BOOK_VERSION = 4  # another book's bundle (the Ճաշոց's; its writer is seed/build.py's too)
GROUP_RULES = ("freeze", "gemini-engine")  # v4's ``groups.from``, beside ``dev``
GROUP_KEYS = ("file", "sha256", "seed_sha256")  # v4's groups, beside ``from``
DEV = "dev"


class SeedError(ValueError):
    """A bundle that doesn't fit, or a tree that mustn't be seeded from."""


def read_page(path: Path) -> tuple[dict, list[dict]]:
    header, *lines = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if header.get("format") == FORMAT and header.get("version") in (1, 2):
        raise SeedError(
            f"{path}: a {FORMAT} v{header['version']} bundle, which has no raw engine "
            "readings: rebuild it with labeler_app/seed/build.py"
        )
    if header.get("format") != FORMAT or header.get("version") not in VERSIONS:
        raise SeedError(f"{path}: not a {FORMAT} v3 or v4 bundle")
    problem = header_problem(header) or next(
        (f"{ln.get('line_id')}: {why}" for ln in lines if (why := line_problem(header, ln))),
        None,
    )
    if problem:
        raise SeedError(f"{path}: {problem}")
    return header, lines


def header_problem(header: dict) -> str | None:
    """What is wrong with a v3 or v4 header's book, layout, groups and engines (None: nothing)."""
    if header["version"] == 3:
        if "book" in header:
            return "a v3 header names no book (every v3 bundle is the Տօնացոյց's): make it v4"
        return None
    registered = catalogue.books()
    if header.get("book") not in registered:
        return f"book {header.get('book')!r} is not one of {', '.join(sorted(registered))}"
    if not isinstance(header.get("layout"), str) or not header["layout"]:
        return "no layout"
    g = header.get("groups")
    if not isinstance(g, dict) or g.get("from") not in (*GROUP_RULES, DEV):
        return f"groups.from is not one of {', '.join((*GROUP_RULES, DEV))}"
    if g["from"] != DEV and not all(isinstance(g.get(k), str) for k in GROUP_KEYS):
        return f"groups from {g['from']} name no {', '.join(GROUP_KEYS)}"
    names = [header.get("engines"), header.get("raw")]
    if not all(isinstance(n, list) and all(isinstance(e, str) for e in n) for n in names):
        return "engines and raw are lists of engine names"
    every = header["engines"] + header["raw"]
    if not header["engines"] or len(set(every)) != len(every):
        return "engines names the correctors, raw the other engines, each once and none in both"
    return None



def line_problem(header: dict, line: dict) -> str | None:
    """A v4 line whose readings name an engine the header doesn't (None: none)."""
    if header["version"] == 3:
        return None
    extra = set(line.get("readings") or {}) - set(header["engines"]) - set(header["raw"])
    return f"readings of engines the header doesn't name: {sorted(extra)}" if extra else None


def book(header: dict) -> str:
    """The book of a bundle page: its header's ``book``, else ``DEFAULT_BOOK``."""
    return header.get("book", DEFAULT_BOOK)


def groups_made_by(header: dict) -> str:
    """What made a page's groups, as ``config`` records it at the first load (``dev``, or
    the sha256 of the file they were read from): v3's ``freeze_sha256``, v4's ``sha256``."""
    g = header["groups"]
    if g["from"] == DEV:
        return DEV
    return g["freeze_sha256"] if header["version"] == 3 else g["sha256"]


def parse_pages(spec: str) -> list[int]:
    """``520-530,545`` -> the pages."""
    pages: list[int] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        pages.extend(range(int(a), int(b or a) + 1))
    return pages


def refuse_public_transcriptions(transcriptions: Path, repo: Path) -> None:
    """Answers live in ``grabar-ocr-private``: a command that reads or writes the private
    transcriptions refuses a folder inside this public repo."""
    if transcriptions.resolve().is_relative_to(repo.resolve()):
        raise SeedError(
            f"{transcriptions} is inside this public repo: answers live in grabar-ocr-private"
        )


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
