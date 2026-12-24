"""The book key's id helper (grabar_shared.ids; docs/backlog/second_book.md, step 1): its
prefixes name the registry's books, the labeler's schema checks regions with its
pattern, and no other code in the trees where books mix parses an id by hand."""

import re
from pathlib import Path

import books
from grabar_shared import catalogue, ids
from labeler import export

REPO = Path(__file__).resolve().parents[1]
# Where ids carry a book's prefix: the labeler, what it shares, and the export's reader
TREES = ("labeler_app/src", "grabar_shared/src", "edition/src")
HELPER = REPO / "grabar_shared/src/grabar_shared/ids.py"
SCHEMA = REPO / "labeler_app/src/labeler/schema.sql"
# Region and line id names: `region`, `line_id`, `lid`, `rid`, alone or in a longer
# name (`region_id`, `old_lid`), or as a key (`r["region"]`)
_NAME = r"\b(?:\w+_)?(?:region|line_id|lid|rid)(?:_\w+)?\b[\"']?\]?"
# A hand-written id pattern or a parse of an id's text, the forms the helper replaced
# and those like them:
BY_HAND = re.compile(
    "|".join((
        # a `p` and a digit in a regex: `p\d`, `p[0-9]`, `p([1-9]`, `p(?P<page>\d`
        r"p(?:\((?:\?P<\w+>)?)?(?:\\d|\[[0-9]-9\])",
        # a region's 16 hex digits
        r"\[(?:0-9a-f|a-f0-9)\]\{16\}",
        # a split or partition of an id on "/" or ".", or of any text after its `p`
        _NAME + r"\.r?(?:split|partition)\(\s*[\"'][/.][\"']",
        r"\[1:\]\.r?(?:split|partition)\(",
        r"\.split\(\"/\", 1\)\[0\]",
        # a slice up to its "/" or ".": `[1:region.index("/")]`
        r"\[1:[^\]]*\.r?(?:index|find)\(\s*[\"'][/.][\"']",
        # its `p` or a book's prefix taken off
        r"removeprefix\(\s*[\"'](?:p|[a-z]+:)[\"']",
        # its page tested by its text: `startswith(f"p{n}.")`
        r"startswith\(f\"p\{",
    ))
)


def test_the_prefixes_name_the_registry_books() -> None:
    """Every book in the registry has its own prefix, read from the registry itself."""
    prefixes = ids.book_prefixes()
    assert sorted(prefixes.values()) == sorted(books.registry())
    assert prefixes[""] == ids.DEFAULT_BOOK == books.DEFAULT  # its ids carry no prefix
    for book in books.registry():
        assert ids.book_of_prefix(ids.prefix_of(book)) == book


def test_the_two_readers_of_the_registry_agree() -> None:
    """books/ (the pipeline's reader, for the engine venvs) and grabar_shared.catalogue
    (the labeler's and ids') read the same entries; the labeler keeps no copy of a book's
    layout, title or parts."""
    pipeline, shared = books.registry(), catalogue.books()
    assert list(pipeline) == list(shared)
    for b in pipeline.values():
        assert (b.title, b.layout) == (shared[b.id].title, shared[b.id].layout)
        assert b.parts == shared[b.id].parts, b.id
        assert b.root == (books.CODE_ROOT / shared[b.id].root).resolve()
        assert (export.layout_of(b.id), export.title_of(b.id)) == (b.layout, b.title)
    for gone in ("LAYOUTS", "TITLES", "PARTS"):
        assert not hasattr(export, gone)


def test_the_schema_checks_regions_with_the_helpers_patterns() -> None:
    """The table's own check and the migration's (in a quoted string, its quotes doubled)
    are the helper's pattern, and the region's prefix column is the helper's expression,
    which reads the prefix as the helper does."""
    text = SCHEMA.read_text(encoding="utf-8")
    plain = re.findall(r"region ~ '([^']+)'", text)
    quoted = re.findall(r"region ~ ''([^']+)''", text)
    assert len(plain) == 1 and len(quoted) == 1 and set(plain + quoted) == {ids.REGION_SQL}
    assert text.count(f"GENERATED ALWAYS AS ({ids.PREFIX_SQL}) STORED") == 1
    for prefix, book in ids.book_prefixes().items():
        region = ids.region_id(book, 7, "0123456789abcdef")
        assert re.fullmatch(ids.REGION_SQL, region)
        assert (re.match(r"([a-z]+):", region) or [None, ""])[1] == prefix


def test_the_schema_names_no_book_in_its_book_table() -> None:
    """No book is named in the region's checks or the book table's section: the rows
    come from the registry (``labeler.db.add_books``), so a new book needs no change
    there."""
    text = SCHEMA.read_text(encoding="utf-8")
    section = text[text.index("the book table\n"):]
    assert "-- @books\n" in section and "INSERT" not in section
    named = [b for b in books.registry() if f"'{b}'" in section or f"''{b}''" in section]
    assert not named
    assert not [b for b in books.registry() if b != ids.DEFAULT_BOOK and b in text]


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
        # and forms like them
        'page = int(region.split("/")[0][1:])',
        'head, _, geometry = r["region"].partition("/")',
        'page, n = line_id[1:].rsplit(".", 1)',
        'page, _, n = lid.partition(".")',
        'page = int(rid[1:rid.index("/")])',
        'page = int(region[1:].removeprefix("ch:").split("/")[0])',
        'n = int(line_id.removeprefix("p").split(".")[0])',
        'm = re.match(r"p([1-9][0-9]*)", s)',
        'm = re.match(r"p(?P<page>\\d+)", s)',
        "_GEOMETRY = '[a-f0-9]{16}'",
    ):
        assert BY_HAND.search(old), old


def test_the_guard_passes_what_is_no_id() -> None:
    for fine in (
        'lid, tab, text = row.partition("\\t")',
        'name, _, ext = path.name.partition(".")',
        'parts = grid.split(".")',
        "page = ids.parse_region(region).page",
    ):
        assert not BY_HAND.search(fine), fine
