"""The book key's id helper (grabar_shared.ids; docs/backlog/second_book.md, step 1): its
prefixes name the registry's books, the labeler's schema checks regions with its
pattern, and no other code in the trees where books mix parses an id by hand."""

import re
from pathlib import Path

import books
from grabar_shared import ids

REPO = Path(__file__).resolve().parents[1]
# Where ids carry a book's prefix: the labeler, what it shares, and the export's reader
TREES = ("labeler_app/src", "grabar_shared/src", "edition/src")
HELPER = REPO / "grabar_shared/src/grabar_shared/ids.py"
SCHEMA = REPO / "labeler_app/src/labeler/schema.sql"
# A hand-written region or line id pattern, or a parse by slicing: `p\d`, `p[0-9]`, the
# 16 hex digits of a region's geometry, `[1:].split(...)`, `split("/", 1)[0]`, or a
# test of an id's page by its text (`startswith(f"p{n}.")`)
BY_HAND = re.compile(
    r"p\\d|p\(\\d|p\[0-9\]|p\(\[0-9\]|\[0-9a-f\]\{16\}|\[1:\]\.split\(|"
    r"\.split\(\"/\", 1\)\[0\]|startswith\(f\"p\{"
)


def test_the_prefixes_name_the_registry_books() -> None:
    assert sorted(ids.BOOKS.values()) == sorted(books.registry())
    assert ids.BOOKS[""] == books.DEFAULT  # the Տօնացոյց keeps its ids unprefixed


def test_the_schema_checks_regions_with_the_helpers_pattern() -> None:
    checks = re.findall(r"region ~ '([^']*)'", SCHEMA.read_text(encoding="utf-8"))
    assert checks and set(checks) == {ids.REGION_SQL}


def test_ids_are_parsed_only_by_the_helper() -> None:
    found = []
    for tree in TREES:
        for f in sorted((REPO / tree).rglob("*.py")):
            if f == HELPER:
                continue
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if BY_HAND.search(line):
                    found.append(f"{f.relative_to(REPO)}:{n}: {line.strip()}")
    assert not found, "parse ids with grabar_shared.ids:\n" + "\n".join(found)


def test_the_guard_catches_what_the_helper_replaced() -> None:
    for old in (
        'LINE_ID = re.compile(r"\\bp\\d{3}\\.\\d{3}\\b")',
        '_REGION = re.compile(r"p(\\d+)/[0-9a-f]{16}")',
        '_LINE = re.compile(r"^(p\\d+\\.\\d+)\\t(.*)$")',
        'page = int(region_id.split("/", 1)[0][1:])',
        'if not lid.startswith(f"p{n}."):',
        "region ~ '^p[0-9]+/[0-9a-f]{16}$'",
    ):
        assert BY_HAND.search(old), old
