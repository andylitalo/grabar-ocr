"""Maintainer commands for the labeler's database (``LABELER_DATABASE_URL``)::

    python -m labeler.cli dev-db runs/labeler_db      # local Postgres (pgserver), prints its URL
    python -m labeler.cli dev-db runs/labeler_db --stop
    python -m labeler.cli init-db                     # apply the schema (idempotent)
    python -m labeler.cli load runs/labeler_seed/ceiling --seed SEED.json [--pages 520-530] [--plan PLAN.json]
    python -m labeler.cli load runs/labeler_seed/ceiling --dev-seed      # LABELER_AUTH=dev only
    python -m labeler.cli load-gold ../grabar-ocr-private/transcriptions [--tasks ceiling,testset] [--no-exclude-docs]
    python -m labeler.cli refold runs/labeler_seed/cycle1 [--apply --log ../grabar-ocr-private/labeler/refold-DATE.jsonl]
    python -m labeler.cli load-practice ../grabar-ocr-private/transcriptions --pages 497,610
    python -m labeler.cli promote-practice PAGES --transcriptions ../grabar-ocr-private/transcriptions
    python -m labeler.cli promote-practice [PAGES] --check
    python -m labeler.cli load-practice ../grabar-ocr-private/transcriptions --pages N --add --rechecked "NOTE"
    python -m labeler.cli grow-checks --check
    python -m labeler.cli grow-checks --transcriptions ../grabar-ocr-private/transcriptions
    python -m labeler.cli load-grown ../grabar-ocr-private/transcriptions
    python -m labeler.cli withdraw-grown LINE --wrong [--book chashots]
    python -m labeler.cli practice-dispute list [--all] [--book chashots]
    python -m labeler.cli practice-dispute rule ID key-right|key-fixed [--note …] [--book chashots]
    python -m labeler.cli remove-practice PAGE [--book chashots]
    python -m labeler.cli add-contributor UID FIRST_NAME [--last-name …] [--role admin|contributor] [--credit]
    python -m labeler.cli trust UID practice|trained|paused [--note …] [--book chashots]
    python -m labeler.cli requeue-provisional --alert ID | --contributor UID [--book chashots] --by UID [--note …] [--execute]
    python -m labeler.cli export data/corrections/review-2026 --private ../grabar-ocr-private/labeler/NAME [--release NAME] [--final] [--credits FILE]
    python -m labeler.cli export data/corrections/review-2026 --private ../grabar-ocr-private/labeler/NAME --draft NAME
    python -m labeler.cli export ../grabar-books/books/chashots/data/corrections/chashots-2026 \
        --private ../grabar-ocr-private/books/chashots/labeler/NAME --book chashots [--release NAME] …

``load`` reads a seed bundle (``labeler_app/seed/build.py``) and adds its pages. A page
already loaded is left as it is if its lines are the same, and refused otherwise: the
layout is frozen once seeded, and a bad-crop fix retires a region instead. It draws each
line's audit numbers *u* (``grabar_shared.audit.audit_u``) from the audit seed in
``grabar-ocr-private`` (``bookwide seed``) and stores them only in the database. A bundle
grouped for development (``--dev-groups``) or a ``--dev-seed`` is recorded as such in
``config`` and loads only with ``LABELER_AUTH=dev``; the app then refuses any other sign-in.
It also copies the audit plan's fixed inputs (``--plan``, by default
``data/audit/review-2026-cycle1.json``: round shares, alphas, strata) into ``config``.

``load-gold`` adds the typed lines of the private transcriptions as gold lines, leaving
out every line whose answer was published beside its id ("Seed and export").

``load-practice`` loads the practice pages, in the order given (``--add``: after the
ones loaded), with their answer keys from ``practice/`` in the private transcriptions
(``load_practice``); a promoted page's key loads only with ``--rechecked``.

``promote-practice`` writes the key of a page reviewed in R0 from its final text, into
the private transcriptions, for the maintainer to recheck line by line and load
(``promote_practice``); ``--check`` says which pages qualify and writes nothing.

``grow-checks`` lists the lines that qualify as grown checks (``labeler.grown``; Phase 12,
"R1 design", Part 3): every line whose admin's pass-A save matched none of the readings
shown, by line id with why it doesn't qualify, never with text (``--check``); with
``--transcriptions`` it also writes the qualifying lines into ``grown/`` in the private
transcriptions, to be checked on their crops (``dev/line_review/practice --task grown``).
``load-grown`` loads the verified answers into ``grown_answer``, refused whole unless
every line is verified and still qualifies; a loaded line no longer in the files is
withdrawn. ``withdraw-grown LINE --wrong`` withdraws a loaded answer the maintainer found
wrong on the crop (``grown.withdraw``; maintainer, 2026-12-23): the checks answered on it
leave the admin page's count.

``practice-dispute`` lists the practice keys contributors flagged as wrong, and rules on
one (``labeler.practice.rule``): ``key-right``, or ``key-fixed`` once the fixed key is
loaded.

``remove-practice`` takes a practice page no one has tried, and in no open set, out of
the practice pages, with its keys (``labeler.practice.remove``).

``trust`` sets a contributor's trust on a book (``labeler.practice.set_trust``), recorded
with the note; a new contributor starts in ``practice`` on every book.

``requeue-provisional`` sends back the pages a failed provisional check lists
(``labeler.requeue``; docs/backlog/second_book.md, section 4 and step 5): the alert's
(``--alert``), or every failed check's of a contributor on ``--book`` (``--contributor``).
Their work on each page stops counting and the page is served again for its pass; a page
others have built on is refused and listed. A dry run unless ``--execute``; ``--by`` names
the admin running it, recorded with each page.

``refold`` folds the loaded prefills, readings and gold answers again after a change to
the fold (``grabar_shared.text.fold``), from the bundle the database was loaded from; a
dry run unless ``--apply``, which checks the log ``--log`` names first, writes it before
the commit and marks it committed after (``write_refold_log``). Saves are never
rewritten: every read folds them again from their raw text.

``--book`` (``load``, ``load-gold``, ``load-practice``, ``promote-practice``,
``grow-checks``, ``load-grown``, ``withdraw-grown``, ``refold``, ``export``;
docs/backlog/second_book.md, step 2; and ``practice-dispute``, ``remove-practice`` and ``trust``, step 3; ``requeue-provisional``, step 5) names the
book a command works on, the Տօնացոյց by default: its pages, its layout
(the registry's, ``export.layout_of``), its own seed, groups and audit plan in ``config`` (``export.config_key``), and its prefix on the ids read from
its own files (``grabar_shared.ids.in_book``). A book's audit plan is in its data root,
where the checkout's registry puts it (``plan_default``), unless ``--plan`` names another.
Each book has its own round's ``audit_share`` (``claims.audit_share``).

``export`` writes the public corrections and ``certainty.json``, and the private export
(``labeler.export``), from the plan at the default path (its fixed inputs must match
``config``'s; its sha256 is pinned in ``certainty.json``). A book's public export goes in
its data root, ``data/corrections/<its layout>/``: the Տօնացոյց's in this checkout, a
published book's in its folder in grabar-books (the Ճաշոց's since D3,
docs/backlog/multi_book_repo.md). No book's private export or credits list goes in a
grabar-books checkout (``check_export_paths``). With ``--release`` it records
the release and locks its pages; without, it is a dry run. ``--credits`` writes the release notes' credits list to a file
outside this repo, never committed. ``--draft`` writes the machine draft instead: every
line's machine text, recorded as a draft release that locks no page (not with
``--release``, ``--final`` or ``--credits``).
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from grabar_shared import capitals as caps
from grabar_shared import catalogue
from grabar_shared import ids
from grabar_shared.ids import DEFAULT_BOOK
from grabar_shared import jsonfmt
from grabar_shared import practice as shared_practice
from grabar_shared.audit import BLANK, CONSENSUS_AUDIT, ENGINE, audit_u, check_seed, seed_sha256
from grabar_shared import text as tx
from psycopg.rows import dict_row

from . import db
from . import export as ex
from . import grown, practice, requeue
from .bundle import (
    SeedError,
    groups_made_by,
    parse_pages,
    read_page,
    refuse_public_answers,
    refuse_public_transcriptions,
)
from .bundle import book as book_of_header
from .readings import capital_flagged, put_typed

REPO = Path(__file__).resolve().parents[3]  # a checkout (absent in the container)
LAYOUT = ex.layout_of(DEFAULT_BOOK)  # the Տօնացոյց's frozen layout (dev/line_review/layout.py)
# Each book's layout is the registry's (``export.layout_of``; docs/backlog/second_book.md,
# step 2): its bundle's pages, audit seed and plan must name it. ``--book`` takes any
# book in the registry (``grabar_shared.catalogue``).
DEV = "dev"
# Where answers were published beside their line ids ("Seed and export"): gold leaves
# these lines out. Test fixtures are scanned too.
PUBLISHED = (
    "reports/phase11_ceiling.md",
    "reports/phase11_consensus.md",
    "reports/phase11_routing.md",
    "reports/phase11_ocr_comparison.md",
)
# The typed tasks read as gold by default ("Audit: gold lines and plants"; maintainer,
# 2026-12-04): the ceiling and the test set, typed blank. More gold is typed as another
# task (say ``gold``) and loaded with ``--tasks``.
GOLD_TASKS = ("ceiling", "testset")
# The audit plan (Phase 11, "Fixed at the book-wide run"), copied into config at load:
# the Տօնացոյց's, and the default where there is no registry (``plan_default``).
PLAN = REPO / "data" / "audit" / f"{LAYOUT}-cycle1.json"
# Where a book's own answers were published with its ids unprefixed, as its own files
# write them (``published_line_ids``), is its ``published`` in the registry, and its
# folder in grabar-books once its root is there. The Տօնացոյց's: ``PUBLISHED``, ``docs/``
# and the tests. Elsewhere an unprefixed id is the Տօնացոյց's.
#
# A book's root in grabar-books (``books.public_check.PUBLIC_ROOT``; MR-6,
# docs/backlog/multi_book_repo.md) is public: every answer printed there is published.
PUBLIC_ROOT = "../grabar-books/books/{id}"
# What a public folder holds that prints no typed answer beside its ids, so gold doesn't
# read it: the layout (``data/``, every line's id beside its box; the public export, the
# reviewed text, is there too, as the Տօնացոյց's ``data/corrections/`` isn't read either),
# the machine draft (``draft/``, every line's machine text), the deliverable (``corpus/``),
# and what grabar-books' ``.gitignore`` keeps local (``runs/``, ``dev/``).
NOT_ANSWERS = ("data", "draft", "corpus", "runs", "dev")


@dataclass(frozen=True)
class Seed:
    """The audit seed: its value, and what ``config`` records (its sha256, or "dev")."""

    value: str
    label: str

    @classmethod
    def from_file(cls, path: Path, layout: str = LAYOUT) -> "Seed":
        if (REPO / "labeler_app").is_dir() and path.resolve().is_relative_to(REPO.resolve()):
            raise SeedError(
                f"{path} is inside this public repo: the seed lives in " "grabar-ocr-private"
            )
        try:
            seed = check_seed(json.loads(path.read_text(encoding="utf-8")), layout)
        except ValueError as e:
            raise SeedError(f"{path}: {e}") from None
        return cls(seed, seed_sha256(seed))

    @classmethod
    def dev(cls) -> "Seed":
        return cls("dev", DEV)


def _require_dev(what: str) -> None:
    if os.environ.get("LABELER_AUTH") != DEV:
        raise SeedError(f"{what} loads only with LABELER_AUTH=dev")


def _config_once(conn: psycopg.Connection, key: str, value: str) -> None:
    """Record ``key`` at the first load, and refuse a later load that differs: the u and
    the groups are fixed once seeded."""
    have = conn.execute("SELECT value FROM config WHERE key = %s", (key,)).fetchone()
    if have is None:
        conn.execute("INSERT INTO config (key, value) VALUES (%s, %s)", (key, json.dumps(value)))
    elif have["value"] != value:
        raise SeedError(f"this database was loaded with {key} {have['value']!r}, " f"not {value!r}")


def _priority(header: dict, lines: list[dict]) -> float:
    """Slice 1's stand-in for the expected wrong lines: lines whose correctors' readings
    aren't unanimous (folded), or have none."""
    n = 0
    for line in lines:
        texts = {
            None if t is None else tx.fold(t)
            for e, t in line["readings"].items()
            if e in header["engines"]
        }
        n += len(texts) != 1 or None in texts
    return float(n)


def group(line: dict) -> str:
    """A line's group: the bundle's, but ``flagged`` when its capital is (maintainer,
    2026-12-04, Phase 12 "Flagged capitals go with the body text": a line
    whose body the trio agree on, with only its capital flagged, is flagged)."""
    return "flagged" if capital_flagged(line.get("capital")) else line["group"]


def stored_readings(header: dict, line: dict) -> dict:
    """``region.readings``: the correctors' and the raw engines' readings, folded, with a
    typed capital put in (``readings.put_typed``: it wins over every reader)."""

    def f(t: str | None) -> str | None:
        return stored_text(t, line)

    rs = line["readings"]
    return {
        "trio": {e: f(rs.get(e)) for e in header["engines"]},
        "engines": {e: f(rs.get(e)) for e in header["raw"]},
    }


def stored_text(raw: str | None, line: dict) -> str | None:
    """A reading as stored: folded, with the line's typed capital put in."""
    return None if raw is None else put_typed(tx.fold(raw), line.get("capital"))


def _differences(
    conn: psycopg.Connection, header: dict, lines: list[dict], readings: bool = True
) -> list[str]:
    """What the database holds differently from the bundle for an already loaded page:
    the page's fields, each seeded region's line id, order, prefill, group, readings and
    capital, and regions the
    bundle lacks. A region added since as a bad-crop fix's successor isn't compared, and a
    retired seeded region still is. The readings are compared folded with today's fold;
    ``readings=False`` leaves them out (``refold``, which folds them again)."""
    book, page = book_of_header(header), header["page"]
    p = conn.execute("SELECT * FROM page WHERE book = %s AND page = %s", (book, page)).fetchone()
    out = [
        f"page {page}: {k} {p[k]!r} != {v!r}"
        for k, v in (
            ("page_number", header["page_number"]),
            ("layout", header["layout"]),
            ("width", header["render"]["width"]),
            ("height", header["render"]["height"]),
            ("section_titles", header["section_titles"]),
            ("image", header["image"]),
        )
        if p[k] != v
    ]
    have = {
        r["region"]: r
        for r in conn.execute(
            "SELECT region, line_id, ord, prefill_engine, prefill_raw, grp, readings, capital "
            "FROM region "
            "WHERE book = %s AND page = %s",
            (book, page),
        ).fetchall()
    }
    successors = {
        r["successor"]
        for r in conn.execute(
            "SELECT successor FROM region WHERE book = %s AND page = %s "
            "AND successor IS NOT NULL",
            (book, page),
        ).fetchall()
    }
    seeded = {ln["region"] for ln in lines}
    out += [
        f"{reg} ({r['line_id']}): in the database, not in the bundle"
        for reg, r in have.items()
        if reg not in seeded and reg not in successors
    ]
    for ln in lines:
        r = have.get(ln["region"])
        want = (
            ln["line_id"],
            ln["order"],
            ln["prefill_engine"],
            ln["prefill"],
            group(ln),
            stored_readings(header, ln) if readings else None,
            ln.get("capital"),
        )
        have_ = ("line_id", "ord", "prefill_engine", "prefill_raw", "grp", "readings", "capital")
        if r is not None and not readings:
            r = {**r, "readings": None}
        if r is None:
            out.append(f"{ln['region']} ({ln['line_id']}): not loaded")
        elif tuple(r[k] for k in have_) != want:
            out.append(
                f"{ln['region']} ({ln['line_id']}): line id, order, prefill, group, readings "
                "or capital differ"
            )
    return out


def load_page(conn: psycopg.Connection, header: dict, lines: list[dict], seed: Seed) -> bool:
    """Add one page; False if it was already loaded the same. A page loaded differently
    is refused (the layout and prefill are frozen once seeded): the error lists what
    differs. The page's book is its header's (``bundle.book``), and every line's region
    and line id must name that book and page (``grabar_shared.ids``)."""
    book, page = book_of_header(header), header["page"]
    if not lines:
        raise SeedError(f"page {page} has no lines")
    for ln in lines:
        try:
            r, lid = ids.parse_region(ln["region"]), ids.parse_line(ln["line_id"])
        except ValueError as e:
            raise SeedError(f"page {page}: {e}") from None
        if (r.book, r.page) != (book, page) or (lid.book, lid.page) != (book, page):
            raise SeedError(
                f"{ln['region']} ({ln['line_id']}) is not a line of {book} page {page}"
            )
    if (
        conn.execute("SELECT 1 FROM page WHERE book = %s AND page = %s", (book, page)).fetchone()
        is not None
    ):
        diff = _differences(conn, header, lines)
        if diff:
            raise SeedError(
                f"page {page} is already loaded differently: "
                + "; ".join(diff[:5])
                + (f"; and {len(diff) - 5} more" if len(diff) > 5 else "")
            )
        return False
    conn.execute(
        "INSERT INTO page (book, page, page_number, layout, width, height, section_titles, "
        "image, priority) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            book,
            page,
            header["page_number"],
            header["layout"],
            header["render"]["width"],
            header["render"]["height"],
            json.dumps(header["section_titles"]),
            header["image"],
            _priority(header, lines),
        ),
    )
    if book != DEFAULT_BOOK:  # loaded without its plan (a dev load): the Տօնացոյց's round
        _share_once(conn, book, ex.audit_share(conn))
    for ln in lines:
        raw = ln["prefill"]
        consensus = group(ln) == "consensus"
        conn.execute(
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, "
            "prefill_engine, prefill_raw, prefill, grp, u_audit, u_blank, u_engine, readings, "
            "capital) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                ln["region"],
                book,
                page,
                ln["line_id"],
                ln["order"],
                json.dumps(ln["boundary"]),
                json.dumps(ln["bbox"]),
                ln["prefill_engine"],
                raw,
                stored_text(raw, ln),
                group(ln),
                audit_u(seed.value, CONSENSUS_AUDIT, ln["region"]) if consensus else None,
                audit_u(seed.value, BLANK, ln["region"]),
                audit_u(seed.value, ENGINE, ln["region"]),
                json.dumps(stored_readings(header, ln)),
                None if ln.get("capital") is None else json.dumps(ln["capital"]),
            ),
        )
    return True


def record_plan(conn: psycopg.Connection, path: Path, book: str = DEFAULT_BOOK) -> dict:
    """Copy ``book``'s audit plan's fixed inputs into ``config`` (``labeler.export.pin_plan``),
    once: a later load or export with other round shares, alphas or strata is refused.
    The plan is for the book's layout, and round 1's share must be the book's
    ``audit_share``: the Տօնացոյց's is the schema's, another book's is written here from
    its plan's round 1 at its first load (``claims.audit_share``)."""
    try:
        plan = ex.read_plan(path, REPO)
        fixed = plan["fixed"]
        first = fixed["groups"]["consensus"]["rounds"][0]
        if book != DEFAULT_BOOK:
            _share_once(conn, book, first)
        share = ex.audit_share(conn, book)
        if first != share:
            raise SeedError(
                f"{path}: round 1's share {first} is not the database's audit_share {share}"
                + ("" if book == DEFAULT_BOOK else f" for {book}")
            )
        ex.pin_plan(conn, plan, book)
    except ex.ExportError as e:
        raise SeedError(str(e)) from None
    return plan


def _share_once(conn: psycopg.Connection, book: str, share: float) -> None:
    """Write ``book``'s audit share (``claims.audit_share``) unless it has one: its
    round moves on from there, apart from the other books'."""
    conn.execute(
        "INSERT INTO config (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING",
        (ex.config_key(book, "audit_share"), json.dumps(share)),
    )


def load(
    conn: psycopg.Connection,
    bundle: Path,
    seed: Seed,
    pages: set[int] | None = None,
    plan: Path | None = None,
    book: str = DEFAULT_BOOK,
) -> dict:
    """Load a bundle directory of ``book`` with its audit ``seed`` (and copy its audit
    ``plan`` into ``config``); counts of pages added and pages already there. The book's
    row in the ``book`` table is added first if it is new (``db.add_books``), so a book
    added to the registry needs no ``init-db``. Refuses a book the registry lists as
    research only, or whose prefix differs from its row's; and refuses while answer files sit in a
    checkout's public tree, a page of another book or layout (a v3 bundle is the
    Տօնացոյց's), a seed, groups or a plan other than the ones the book
    was first loaded with (each book has its own: ``export.config_key``), a dev seed or
    dev groups without ``LABELER_AUTH=dev``, and groups made with another seed."""
    if catalogue.book(book).status == catalogue.RESEARCH:
        raise SeedError(
            f"{book} is research only in the registry (books/books.toml): its status must be "
            f"{catalogue.LOADED} or {catalogue.LIVE} before its pages are loaded"
        )
    db.add_books(conn, [catalogue.book(book)])  # its row in the book table, its prefix's
    if (REPO / "labeler_app").is_dir():
        refuse_public_answers(REPO)
    if seed.label == DEV:
        _require_dev("a dev seed")
    todo = []
    for path in sorted(bundle.glob("page_*.jsonl")):
        header, lines = read_page(path)
        if pages is not None and header["page"] not in pages:
            continue
        if book_of_header(header) != book:
            raise SeedError(f"{path}: a {book_of_header(header)} page, not {book}'s (--book)")
        if header["layout"] != ex.layout_of(book):
            raise SeedError(
                f"{path}: layout {header['layout']}, not {book}'s {ex.layout_of(book)}"
            )
        groups = header["groups"]
        if groups["from"] == DEV:
            _require_dev("a bundle with dev groups")
        elif groups.get("seed_sha256") != seed.label:
            raise SeedError(f"{path}: its groups were made with another audit seed")
        todo.append((header, lines))
    _config_once(conn, ex.config_key(book, "seed"), seed.label)
    if plan is not None:
        record_plan(conn, plan, book)
    added = same = 0
    for header, lines in todo:
        _config_once(conn, ex.config_key(book, "groups_from"), groups_made_by(header))
        if load_page(conn, header, lines, seed):
            added += 1
        else:
            same += 1
    return {"added": added, "unchanged": same}


REFOLD_LOG = "labeler refold log"


def _capital_drift(line: dict) -> bool:
    """Whether a bundle line's capital (``pos`` and the draft's letter, which
    ``labeler_app/seed/build.py`` reads off the folded prefill) differs from what today's
    fold gives. Such a bundle isn't folded again: stop and raise it with the maintainer
    (a bundle rebuilt from the predictions wouldn't load either, since the prefill's
    majority, its engine and raw text, can change with the fold)."""
    cap, raw = line.get("capital"), line.get("prefill")
    if cap is None:
        return False
    text = tx.fold(raw) if raw else ""
    return (caps.position(text) or 0, caps.letter(text)) != (
        cap["pos"],
        cap["letters"].get(caps.DRAFT),
    )


def refold(
    conn: psycopg.Connection, bundle: Path, apply: bool = False, book: str = DEFAULT_BOOK
) -> tuple[dict, list]:
    """Fold ``book``'s loaded prefills and readings again with today's fold (maintainer,
    2026-12-06; docs/backlog/bible_verse_lookup.md, decision 5): each seeded region's
    ``prefill`` and ``readings`` become what ``load`` stores from ``bundle`` today, a
    bad-crop fix's successor's are folded again from what it holds, and gold answers are
    folded again. Saves, decisions and reports are never rewritten (they are read folded
    again from their raw text), nor are the options a claim already showed. Returns the
    counts and the change records, ``{region, line_id, prefill?: [before, after],
    readings?: [before, after], gold?: true}`` (a gold answer's text is never logged).
    Without ``apply`` nothing is written.

    Refuses, before any write: a bundle of another book, or frozen from other groups
    than the book's; a loaded page of the book the bundle lacks (another book's pages
    are left alone); a page loaded differently (``_differences``, the
    readings aside); and a bundle line whose capital today's fold would place
    differently (``_capital_drift``: stop and raise it with the maintainer). Afterwards
    ``load`` accepts ``bundle`` as unchanged: it compares the raw prefill and the readings
    folded with today's fold."""
    groups_from = conn.execute(
        "SELECT value FROM config WHERE key = %s", (ex.config_key(book, "groups_from"),)
    ).fetchone()
    pages = []
    for path in sorted(bundle.glob("page_*.jsonl")):
        header, lines = read_page(path)
        if book_of_header(header) != book:
            raise SeedError(f"{path}: a {book_of_header(header)} page, not {book}'s (--book)")
        g = header["groups"]
        if g["from"] == DEV:
            _require_dev("a bundle with dev groups")
        if groups_from is None or groups_from["value"] != groups_made_by(header):
            raise SeedError(f"{path}: frozen from other groups than this database's")
        pages.append((header, lines))
    in_bundle = {h["page"] for h, _ in pages}
    loaded = {r["page"] for r in conn.execute("SELECT page FROM page WHERE book = %s", (book,))}
    missing = sorted(loaded - in_bundle)
    if missing:
        raise SeedError(
            f"the bundle lacks loaded pages {missing[:5]} of {book}: refold every page at once"
        )
    problems = []
    for header, lines in pages:
        if header["page"] in loaded:
            # everything load froze but the folded readings, which are what refold rewrites
            problems += _differences(conn, header, lines, readings=False)
            problems += [
                f"{ln['region']} ({ln['line_id']}): its capital was built with another fold: "
                "stop and raise it with the maintainer"
                for ln in lines
                if _capital_drift(ln)
            ]
    if problems:
        raise SeedError(
            "not folded again: "
            + "; ".join(problems[:5])
            + (f"; and {len(problems) - 5} more" if len(problems) > 5 else "")
        )
    counts = {"pages": 0, "not_loaded": 0, "regions": 0, "prefill": 0, "readings": 0, "gold": 0}
    changes: list[dict] = []
    for header, lines in pages:
        page = header["page"]
        if page not in loaded:
            counts["not_loaded"] += 1
            continue
        counts["pages"] += 1
        have = {
            r["region"]: r
            for r in conn.execute(
                "SELECT region, line_id, prefill_raw, prefill, readings, capital FROM region "
                "WHERE book = %s AND page = %s",
                (book, page),
            ).fetchall()
        }
        want = {
            ln["region"]: (stored_text(ln["prefill"], ln), stored_readings(header, ln))
            for ln in lines
        }
        for reg, r in have.items():  # a successor: folded again from what it holds
            if reg not in want:
                line = {"capital": r["capital"]}
                want[reg] = (
                    stored_text(r["prefill_raw"], line),
                    {
                        k: {e: stored_text(t, line) for e, t in v.items()}
                        for k, v in r["readings"].items()
                    },
                )
        for reg, (prefill, readings) in want.items():
            r = have[reg]
            counts["regions"] += 1
            rec: dict = {"region": reg, "line_id": r["line_id"]}
            if prefill != r["prefill"]:
                rec["prefill"] = [r["prefill"], prefill]
                counts["prefill"] += 1
            if readings != r["readings"]:
                rec["readings"] = [r["readings"], readings]
                counts["readings"] += 1
            if len(rec) > 2:
                changes.append(rec)
                if apply:
                    conn.execute(
                        "UPDATE region SET prefill = %s, readings = %s WHERE region = %s",
                        (prefill, json.dumps(readings), reg),
                    )
    for g in conn.execute(
        "SELECT g.region, g.answer, r.line_id FROM gold g JOIN region r USING (region) "
        "WHERE g.answer IS NOT NULL AND r.book = %s ORDER BY g.region",
        (book,),
    ).fetchall():
        new = tx.fold(g["answer"])
        if new != g["answer"]:
            counts["gold"] += 1
            changes.append({"region": g["region"], "line_id": g["line_id"], "gold": True})
            if apply:
                conn.execute("UPDATE gold SET answer = %s WHERE region = %s", (new, g["region"]))
    return counts, changes


def check_refold_log(path: Path) -> None:
    """Refuse a refold log path before anything is folded: inside this public repo (the
    log holds private readings), in a folder that doesn't exist, or a file that does (a
    log is never overwritten)."""
    if (REPO / "labeler_app").is_dir() and path.resolve().is_relative_to(REPO.resolve()):
        raise SeedError(f"{path} is inside this public repo: the log holds private readings")
    if not path.parent.is_dir():
        raise SeedError(f"{path.parent} doesn't exist: make it first")
    if path.exists():
        raise SeedError(f"{path} exists: a log is never overwritten")


def _write_synced(f, recs: list[dict]) -> None:
    for rec in recs:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    f.flush()
    os.fsync(f.fileno())


def write_refold_log(path: Path, bundle: Path, counts: dict, changes: list[dict]) -> None:
    """The refold's log (``check_refold_log``; e.g.
    ``../grabar-ocr-private/labeler/refold-<date>.jsonl``), written and synced before the
    database commits: a header with the bundle, the time and the counts, then one change
    record per line. ``mark_refold_committed`` appends the last line once the commit is
    done; a log without it records a refold that may not have been applied (a dry run
    tells)."""
    check_refold_log(path)
    head = {
        "format": REFOLD_LOG,
        "version": 1,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "bundle": str(bundle),
        "counts": counts,
    }
    with path.open("x", encoding="utf-8") as f:
        _write_synced(f, [head, *changes])


def mark_refold_committed(path: Path) -> None:
    """The refold log's last line, appended once the database has committed."""
    with path.open("a", encoding="utf-8") as f:
        _write_synced(f, [{"committed": datetime.now(UTC).isoformat(timespec="seconds")}])


def _texts_of(files: list[Path]) -> list[str]:
    return [
        f.read_text(encoding="utf-8", errors="replace")
        for f in files
        if f.is_file() and f.suffix in (".py", ".json", ".jsonl", ".md", ".txt")
    ]


def _texts(root: Path) -> list[str]:
    return _texts_of(sorted(root.rglob("*")))


def public_folder(book: str, repo: Path = REPO) -> Path | None:
    """``book``'s folder in grabar-books beside ``repo``, when its registry root is there
    (``PUBLIC_ROOT``), else None."""
    root = catalogue.book(book).root
    if os.path.normpath(root) != PUBLIC_ROOT.format(id=book):
        return None
    return (repo / root).resolve()


def _public_texts(folder: Path) -> list[str]:
    """The texts of a book's public folder that may print answers (``NOT_ANSWERS``)."""
    return [t for d in sorted(folder.iterdir()) if d.name not in NOT_ANSWERS
            for t in (_texts(d) if d.is_dir() else _texts_of([d]))]


def published_line_ids(repo: Path = REPO, docs: bool = True, book: str = DEFAULT_BOOK) -> set[str]:
    """Line ids printed in the reports that published answers, in test files, and (with
    ``docs``) in ``docs/``, whose findings quote lines beside their ids. Another book's:
    its prefixed ids found there, and its unprefixed ones where its own answers were
    published (its ``published`` in the registry), given its prefix (``ids.in_book``).
    A book whose root is in grabar-books (``public_folder``) adds the ids its folder there
    prints, but for ``NOT_ANSWERS``; that folder must be here, or what it publishes can't
    be told and this refuses (``SeedError``)."""
    texts = [(repo / f).read_text(encoding="utf-8") for f in PUBLISHED if (repo / f).exists()]
    if docs:
        texts += [f.read_text(encoding="utf-8") for f in sorted((repo / "docs").rglob("*.md"))]
    for d in ("tests", "labeler_app/tests", "grabar_shared/tests"):
        texts += _texts(repo / d)
    found = {m for t in texts for m in ids.find_line_ids(t)}
    own_texts = [t for d in catalogue.book(book).published for t in _texts(repo / d)]
    if (folder := public_folder(book, repo)) is not None:
        if not folder.is_dir():
            raise SeedError(
                f"{book}'s root is in grabar-books, and {folder} isn't here: the answers "
                "published there can't be told (clone grabar-books beside this checkout)"
            )
        own_texts += _public_texts(folder)
    own = {m for t in own_texts for m in ids.find_line_ids(t)}
    if book == DEFAULT_BOOK:
        return found | own
    return {m for m in found | own if ids.parse_line(m).book == book} | {
        ids.in_book(m, book) for m in own if ids.parse_line(m).book == DEFAULT_BOOK
    }


def _keyed_regions(transcriptions: Path, book: str) -> set[str]:
    """The regions ``book``'s practice keys name, with its prefix."""
    out: set[str] = set()
    for path in sorted((transcriptions / PRACTICE_TASK).glob("page_*.json")):
        out |= {_in_book(r, book, path) for r in json.loads(path.read_text(encoding="utf-8"))}
    return out


def load_gold(
    conn: psycopg.Connection,
    transcriptions: Path,
    repo: Path = REPO,
    tasks: tuple[str, ...] = GOLD_TASKS,
    exclude_docs: bool = True,
    book: str = DEFAULT_BOOK,
) -> dict:
    """``book``'s gold lines from its private transcriptions (``<task>/page_<N>.json`` for
    each of ``tasks``, region-keyed records ``{text, status, typed_as}``, the ids
    unprefixed, as a book's own files write them: given ``book``'s prefix here,
    ``ids.in_book``): every ``done`` line typed blank on a loaded live region, its answer
    folded, but lines whose ids were published (``published_line_ids``); the book's gold
    rows the exclusion now leaves out are removed. A pick between machine
    readings (a record with a ``choice``, as the GPT check's) or a line typed over a
    prefill isn't independent of the OCR, so it isn't gold.

    **Gold and practice keys.** The Տօնացոյց's gold wins, as it always has: a gold line on
    a practice page stays gold, and ``load_practice`` leaves it out of the key. Another
    book's key wins: a line its page's key (``practice/page_<N>.json``) names isn't gold,
    since the typed lines start that page's key (the Ճաշոց's p.101 and p.520; maintainer,
    2026-12-22). Counts added, kept out as published, kept out as not typed blank, kept
    out as in a practice key (``practice``: another book's only), not loaded (their region
    isn't in the database), and removed."""
    missing = [t for t in tasks if not (transcriptions / t).is_dir()]
    if missing:
        raise SeedError(f"no task {missing[0]!r} in {transcriptions}")
    if not (repo / "labeler_app").is_dir():
        raise SeedError("load-gold runs from a checkout (it reads reports/ for published ids)")
    refuse_public_transcriptions(transcriptions, repo)
    published = published_line_ids(repo, docs=exclude_docs, book=book)
    counts = {
        "added": 0, "published": 0, "not_blank_typed": 0, "practice": 0, "not_loaded": 0,
        "removed": 0,
    }
    excluded: set[str] = set()
    keyed = set() if book == DEFAULT_BOOK else _keyed_regions(transcriptions, book)
    paths = [p for t in tasks for p in sorted((transcriptions / t).glob("page_*.json"))]
    for path in paths:
        for own_region, rec in json.loads(path.read_text(encoding="utf-8")).items():
            if rec.get("status") != "done":
                continue
            if "choice" in rec or rec.get("prefill") is not None:
                counts["not_blank_typed"] += 1
                continue
            region = _in_book(own_region, book, path)
            typed_as = _in_book(rec.get("typed_as"), book, path)
            if path.parent.name != PRACTICE_TASK and region in keyed:
                counts["practice"] += 1
                excluded.add(region)
                continue
            r = conn.execute(
                "SELECT line_id FROM region WHERE region = %s AND book = %s AND state = 'live'",
                (region, book),
            ).fetchone()
            if r is None:
                counts["not_loaded"] += 1
            elif r["line_id"] in published or typed_as in published:
                counts["published"] += 1
                excluded.add(region)
            else:
                conn.execute(
                    "INSERT INTO gold (region, answer, source) VALUES (%s, %s, %s) "
                    "ON CONFLICT (region) DO UPDATE SET answer = EXCLUDED.answer, "
                    "source = EXCLUDED.source",
                    (region, tx.fold(rec["text"]), path.parent.name),
                )
                counts["added"] += 1
    # Gold a run with a looser exclusion added (--no-exclude-docs) leaves again. Nothing
    # references gold yet; once something does, the foreign key stops this rather than
    # cascading, and the maintainer decides.
    try:
        counts["removed"] = len(
            conn.execute(
                "DELETE FROM gold g USING region r WHERE r.region = g.region AND r.book = %s "
                "AND (r.line_id = ANY(%s) OR g.region = ANY(%s)) RETURNING g.region",
                (book, sorted(published), sorted(excluded)),
            ).fetchall()
        )
    except psycopg.errors.ForeignKeyViolation as e:
        raise SeedError(f"a gold line to leave out is already in use: {e}") from None
    return counts


def _in_book(own_id: str | None, book: str, where: Path) -> str | None:
    """An id from a book's own file ``where`` with the book's prefix (``ids.in_book``).
    SeedError for an id that carries a prefix already (a book's own files write none), or
    one no book has; anything that isn't an id is passed through as it is (it matches no
    loaded line)."""
    for parse in (ids.parse_region, ids.parse_line):
        try:
            parsed = parse(own_id)
        except ids.UnknownPrefix as e:
            raise SeedError(f"{where}: {own_id!r}: {e}") from None
        except ValueError:
            continue
        if parsed.book != DEFAULT_BOOK:
            raise SeedError(
                f"{where}: {own_id!r} carries a prefix: a book's own files write none"
            )
        return ids.in_book(own_id, book)
    return own_id


PRACTICE_TASK = "practice"  # the practice keys' task in the private transcriptions


def load_practice(
    conn: psycopg.Connection,
    transcriptions: Path,
    pages: list[int],
    repo: Path = REPO,
    *,
    add: bool = False,
    rechecked: str | None = None,
    book: str = DEFAULT_BOOK,
) -> dict:
    """Load ``book``'s practice pages ``pages``, in that order, with their answer keys
    (Phase 12, "Practice pages"; maintainer, 2026-12-07 and 2026-12-15). The keys are
    ``<transcriptions>/practice/page_<N>.json`` (the ``/transcribe`` records ``{region:
    {text, status, prefill, typed_as, …}}``, or ``promote_practice``'s), their verdicts
    ``verify_<N>.jsonl`` and their poorly printed letters ``worn_<N>.jsonl`` (optional),
    read and checked with ``grabar_shared.practice`` (``parse``, ``unverified``,
    ``parse_worn``, ``worn_problems``), as the layout tools check them. Their region ids
    are unprefixed, as a book's own files write them: they take ``book``'s prefix here
    (``ids.in_book``). Each book has its own practice pages, in its own order, served to
    the contributors who choose it (``labeler.practice``).

    A line marked anything but ``done`` (illegible, bad crop, unlisted), and a gold line,
    is left out of the key (``left_out``): practice pages have no such status, and a gold
    answer never leaves the server. Every other live line needs a key saved ``done``,
    with no character outside the allowlist, marked ``agree`` at the key's current text
    (``unverified``), typed blank (``prefill`` null, no ``choice``) or, on a promoted page
    (records with ``promoted``), on its first load equal to the line's live final text
    (``export.final``; a reload, say of a key fixed after "the key looks wrong", rests on
    the verdicts), and loaded with ``rechecked``, the maintainer's note that they rechecked it line by
    line. Every poorly printed letter recorded must fit its key line. A verify or worn
    file with any format error is refused whole, and so is a page with an active claim
    (being labeled in a pass), and a reload that would drop a key from a page someone has
    tried. Nothing is loaded unless every page passes.

    ``add``: the pages go after the practice pages already loaded (a page already loaded
    keeps its place); without it, the pages given are the order, from the first. Loading
    again updates the keys. Counts: pages, keys, left out."""
    refuse_public_transcriptions(transcriptions, repo)
    folder = transcriptions / PRACTICE_TASK
    if not folder.is_dir():
        raise SeedError(f"no task {PRACTICE_TASK!r} in {transcriptions}")
    if not pages or len(set(pages)) != len(pages):
        raise SeedError("name each practice page once, in the order they are taken")
    if rechecked is not None and not rechecked.strip():
        raise SeedError("--rechecked needs a note")
    problems: list[str] = []
    keys: list[tuple] = []
    sources: dict[int, str] = {}
    left_out = 0
    gold = {r["region"] for r in conn.execute("SELECT region FROM gold")}
    practising = {
        (r["book"], r["page"]) for r in conn.execute("SELECT book, page FROM practice_page")
    }
    finals: dict[str, dict] | None = None
    for page in pages:
        if conn.execute(
            "SELECT 1 FROM page WHERE book = %s AND page = %s", (book, page)
        ).fetchone() is None:
            problems.append(f"p{page}: not loaded" + ("" if book == DEFAULT_BOOK else f" ({book})"))
            continue
        # the page row locked first, as a claim locks it (claims.claim, _next_free), so no
        # claim is made on the page between this check and the commit
        conn.execute("SELECT 1 FROM page WHERE book = %s AND page = %s FOR UPDATE", (book, page))
        active = conn.execute(
            "SELECT id, pass FROM claim WHERE book = %s AND page = %s AND state = 'active'",
            (book, page),
        ).fetchone()
        if active is not None:
            problems.append(
                f"p{page}: being labeled in pass {active['pass']} (claim {active['id']})"
            )
        path, verify = folder / f"page_{page}.json", folder / f"verify_{page}.jsonl"
        if not path.exists():
            problems.append(f"p{page}: no {path.name}")
            continue
        if not verify.exists():
            problems.append(f"p{page}: no {verify.name}")
            continue
        verdicts, errors = shared_practice.parse(verify.read_text(encoding="utf-8"), page)
        verdicts = [{**v, "region": ids.in_book(v["region"], book)} for v in verdicts]
        if errors:
            problems.append(f"p{page}: {verify.name}: {'; '.join(errors[:3])}")
            continue
        worn_file = folder / f"worn_{page}.jsonl"
        worn, errors = (
            shared_practice.parse_worn(worn_file.read_text(encoding="utf-8"), page)
            if worn_file.exists()
            else ([], [])
        )
        worn = [{**w, "region": ids.in_book(w["region"], book)} for w in worn]
        if errors:
            problems.append(f"p{page}: {worn_file.name}: {'; '.join(errors[:3])}")
            continue
        records = {
            _in_book(reg, book, path): rec
            for reg, rec in json.loads(path.read_text(encoding="utf-8")).items()
        }
        promoted = {bool((rec or {}).get("promoted")) for rec in records.values()}
        if len(promoted) > 1:
            problems.append(f"p{page}: some records promoted and some typed")
            continue
        source = "promoted" if promoted == {True} else "typed"
        sources[page] = source
        if source == "promoted" and rechecked is None:
            problems.append(
                f"p{page}: a promoted key: load it with --rechecked NOTE once you have "
                "rechecked it line by line"
            )
        # a promoted page's first load: each key must be the line's final text. Once it
        # is a practice page its final text is its key, so a reload (a key fixed after
        # "the key looks wrong") rests on the verify verdicts and --rechecked
        first = source == "promoted" and (book, page) not in practising
        if first and finals is None:
            finals = ex.finals_of(ex.read_state(conn, book))
        lines = conn.execute(
            "SELECT region, line_id FROM region WHERE book = %s AND page = %s AND state = 'live' "
            "ORDER BY ord",
            (book, page),
        ).fetchall()
        out = {  # left out of the key: gold lines, and lines marked other than done
            r["region"]
            for r in lines
            if r["region"] in gold
            or (
                records.get(r["region"]) is not None
                and records[r["region"]].get("status") != "done"
            )
        }
        left_out += len(out)
        keyed = [r for r in lines if r["region"] not in out]
        typed = {  # the raw texts of the lines typed done, as the page file holds them
            r["region"]: records[r["region"]]["text"]
            for r in keyed
            if isinstance((records.get(r["region"]) or {}).get("text"), str)
        }
        stale = shared_practice.unverified([r["region"] for r in keyed], typed, verdicts)
        latest = shared_practice.current(verdicts)
        live = {r["region"]: r["line_id"] for r in lines}
        problems += [
            f"{live.get(reg, reg)}: {why}"
            for reg, why in shared_practice.worn_problems(typed, worn)
        ]
        places = shared_practice.worn_places(worn)
        page_keys = []
        for r in keyed:
            rec, why = records.get(r["region"]), None
            if rec is None:
                why = "no key"
            elif source == "typed" and (rec.get("prefill") is not None or "choice" in rec):
                why = "key not typed blank"
            elif not tx.normalize(rec.get("text") or ""):
                why = "key empty"
            elif tx.unlisted(tx.normalize(rec["text"])):
                why = "key has a character outside the allowlist"
            elif r["region"] in stale:
                why = f"not verified ({stale[r['region']]})"
            elif first and tx.normalize(rec["text"]) != (
                (finals or {}).get(r["region"]) or {}
            ).get("text"):
                why = "key differs from the line's final text now: promote the page again"
            if why:
                problems.append(f"{r['line_id']}: {why}")
            else:
                page_keys.append(
                    (
                        r["region"],
                        book,
                        page,
                        tx.fold(rec["text"]),
                        rec["text"],
                        f"{PRACTICE_TASK}/{path.name}",
                        json.dumps(latest[r["region"]]),
                        json.dumps(places.get(r["region"], []), ensure_ascii=False),
                    )
                )
        dropped = {
            k["region"]
            for k in conn.execute(
                "SELECT region FROM practice_key WHERE book = %s AND page = %s", (book, page)
            )
        } - {k[0] for k in page_keys}
        tried = conn.execute(
            "SELECT 1 FROM practice_attempt WHERE book = %s AND page = %s LIMIT 1", (book, page)
        ).fetchone()
        if dropped and tried:
            problems.append(
                f"p{page}: {len(dropped)} key(s) would be dropped from a page someone has tried"
            )
        keys += page_keys
    if problems:
        more = f"; and {len(problems) - 20} more" if len(problems) > 20 else ""
        raise SeedError(f"practice pages not loaded: {'; '.join(problems[:20])}{more}")
    loaded = {
        (r["book"], r["page"]): r["ord"]
        for r in conn.execute("SELECT book, page, ord FROM practice_page")
    }
    after = max(loaded.values(), default=-1) + 1
    for i, page in enumerate(pages):
        ord_ = (loaded.get((book, page), after + i)) if add else i
        conn.execute(
            "INSERT INTO practice_page (book, page, ord, source, rechecked) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (book, page) DO UPDATE SET ord = EXCLUDED.ord, "
            "source = EXCLUDED.source, "
            "rechecked = coalesce(EXCLUDED.rechecked, practice_page.rechecked)",
            (
                book,
                page,
                ord_,
                sources[page],
                json.dumps({"note": rechecked.strip(), "at": datetime.now(UTC).isoformat()})
                if sources[page] == "promoted"
                else None,
            ),
        )
        conn.execute(
            "DELETE FROM practice_key WHERE book = %s AND page = %s AND NOT region = ANY(%s)",
            (book, page, [k[0] for k in keys if k[1:3] == (book, page)]),
        )
    for k in keys:
        conn.execute(
            "INSERT INTO practice_key (region, book, page, answer, raw, source, verified, worn) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (region) DO UPDATE SET "
            "book = EXCLUDED.book, page = EXCLUDED.page, answer = EXCLUDED.answer, "
            "raw = EXCLUDED.raw, "
            "source = EXCLUDED.source, verified = EXCLUDED.verified, worn = EXCLUDED.worn, "
            "loaded_at = now()",
            k,
        )
    return {"pages": len(pages), "keys": len(keys), "left_out": left_out}


def promote_practice(
    conn: psycopg.Connection,
    transcriptions: Path | None,
    pages: list[int] | None = None,
    repo: Path = REPO,
    book: str = DEFAULT_BOOK,
) -> list[dict]:
    """Promote ``book``'s pages reviewed in R0 to practice pages, step one (Phase 12, "Practice
    pages", "Promoted pages"; maintainer, 2026-12-15): write each page's key,
    ``<transcriptions>/practice/page_<N>.json``, from its lines' final text as the export
    reads it (``export.finals_of``), in the ``/transcribe`` records' shape with
    ``promoted: {final_status}``. Reads the database and writes nothing to it. Without
    ``transcriptions`` it is a check: nothing is written. ``pages`` None: every page with
    a done pass-A claim that isn't a practice page.

    A page is refused (``problems``) when it is a practice page already, has no done
    pass-A claim, has an active claim, an open adjudication item (an audit change waiting
    for its decision, or a report: keyed lines leave adjudication, so the change would be
    lost), an unanswered known-answer item, or an unanswered grown check whose answer isn't
    withdrawn (the page's key would give its answer away), a line with no final text or one outside
    the allowlist, or a key file typed blank already. Left out of the key (``left_out``):
    gold lines (no record: their answers never leave the server) and lines whose final
    text is ``invalid`` (their record keeps the status the line was marked). The key is
    then rechecked line by line (``dev.line_review.practice check``, verdicts, the
    maintainer's look) and loaded with ``load-practice --add --rechecked``. The key file is
    in the book's own form: its region ids and ``typed_as`` unprefixed (``ids.own``). One
    entry per page: ``{page, lines, keys, left_out, problems, written}``."""
    from . import adjudicate

    if transcriptions is not None:
        refuse_public_transcriptions(transcriptions, repo)
        if not (transcriptions / PRACTICE_TASK).is_dir():
            raise SeedError(f"no task {PRACTICE_TASK!r} in {transcriptions}")
    practice_pages = set(practice.pages(conn, book))
    done = {
        r["page"]
        for r in conn.execute(
            "SELECT DISTINCT page FROM claim WHERE book = %s AND pass = 'A' AND state = 'done'",
            (book,),
        )
    }
    if pages is None:
        pages = sorted(done - practice_pages)
    st = ex.read_state(conn, book)
    finals = ex.finals_of(st)
    gold = {r["region"] for r in conn.execute("SELECT region FROM gold")}
    items: dict[int, int] = {}
    for it in adjudicate.items(conn):
        if it["book"] == book:
            items[it["page"]] = items.get(it["page"], 0) + 1
    now = datetime.now(UTC).isoformat()
    out = []
    for page in pages:
        problems: list[str] = []
        if page in practice_pages:
            problems.append("already a practice page")
        if page not in done:
            problems.append("no done pass-A claim")
        active = conn.execute(
            "SELECT id, pass FROM claim WHERE book = %s AND page = %s AND state = 'active'",
            (book, page),
        ).fetchone()
        if active is not None:
            problems.append(f"being labeled in pass {active['pass']} (claim {active['id']})")
        if items.get(page):
            problems.append(f"{items[page]} open adjudication item(s)")
        known = conn.execute(
            "SELECT count(*) AS n FROM known_item k JOIN region r ON r.region = k.region "
            "WHERE r.book = %s AND r.page = %s AND k.answered_at IS NULL",
            (book, page),
        ).fetchone()["n"]
        if known:
            problems.append(f"{known} unanswered known-answer item(s)")
        grown_ = conn.execute(  # one on a withdrawn answer is never served
            "SELECT count(*) AS n FROM grown_item k JOIN grown_answer g ON g.region = k.region "
            "WHERE g.book = %s AND g.page = %s AND k.answered_at IS NULL AND g.withdrawn IS NULL",
            (book, page),
        ).fetchone()["n"]
        if grown_:
            problems.append(f"{grown_} unanswered grown check(s)")
        lines = [r for r in st.regions if r["page"] == page and r["state"] == "live"]
        records: dict[str, dict] = {}
        left: dict[str, int] = {}
        for r in lines:
            reg = r["region"]
            if reg in gold:
                left["gold"] = left.get("gold", 0) + 1
                continue
            f = finals[reg]
            base = {"at": now, "by": "promote-practice", "prefill": r["prefill"],
                    "typed_as": ids.own(r["line_id"])[1]}
            if f["status"] == "invalid":
                subs = st.subs.get(reg, [])
                last = ex.latest(subs, "B") or ex.latest(subs, "A")
                why = last["status"] if last else "invalid"
                left[why] = left.get(why, 0) + 1
                records[reg] = {"text": None, "status": why, **base,
                                "promoted": {"final_status": f["status"]}}
                continue
            if not f["text"]:
                problems.append(f"{r['line_id']}: no final text")
            elif tx.unlisted(f["text"]):
                problems.append(f"{r['line_id']}: a character outside the allowlist")
            records[reg] = {"text": f["text"], "status": "done", **base,
                            "promoted": {"final_status": f["status"]}}
        path = None if transcriptions is None else (
            transcriptions / PRACTICE_TASK / f"page_{page}.json"
        )
        if path is not None and path.exists():
            had = json.loads(path.read_text(encoding="utf-8"))
            if any(not (rec or {}).get("promoted") for rec in had.values()):
                problems.append(f"{path.name} holds a key typed blank")
        written = None
        if path is not None and not problems:
            # the transcriptions' format, byte for byte (transcribe._write_page)
            own = {ids.own(reg)[1]: rec for reg, rec in records.items()}
            path.write_text(jsonfmt.dumps(dict(sorted(own.items()))), encoding="utf-8")
            written = str(path)
        out.append(
            {
                "page": page,
                "lines": len(lines),
                "keys": sum(1 for x in records.values() if x["status"] == "done"),
                "left_out": left,
                "problems": problems,
                "written": written,
            }
        )
    return out


# The roles add-contributor sets; ``trusted`` comes from the admin page only.
CLI_ROLES = ("contributor", "admin")


def add_contributor(
    conn: psycopg.Connection,
    uid: str,
    first_name: str,
    last_name: str | None = None,
    role: str | None = None,
    credit: bool | None = None,
) -> dict:
    """Add a contributor, or update one: ``role`` and ``credit`` None leave theirs as they
    are (``contributor`` and off for a new one). ``role`` is ``contributor`` or
    ``admin``: a trusted labeler is made on the admin page, where each change is recorded
    (``admin.set_role``, ``role_change``; R1, orchestrator 2026-12-11). Their
    ``public_id`` is drawn once, at insert, and never changes."""
    if role not in (None, *CLI_ROLES):
        raise ValueError(
            f"role {role!r} isn't set here: one of {CLI_ROLES} (a trusted labeler is made "
            "on the admin page)"
        )
    return conn.execute(
        "INSERT INTO contributor (uid, first_name, last_name, role, credit) "
        "VALUES (%s, %s, %s, coalesce(%s, 'contributor'), coalesce(%s, false)) "
        "ON CONFLICT (uid) DO UPDATE SET first_name = EXCLUDED.first_name, "
        "last_name = EXCLUDED.last_name, role = coalesce(%s, contributor.role), "
        "credit = coalesce(%s, contributor.credit) RETURNING *",
        (uid, first_name, last_name, role, credit, role, credit),
    ).fetchone()


def _connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["LABELER_DATABASE_URL"], row_factory=dict_row)


def _pages(spec: str | None) -> set[int] | None:
    return set(parse_pages(spec)) if spec else None


def _book_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--book",
        choices=list(catalogue.books()),
        default=DEFAULT_BOOK,
        help="the book (default: %(default)s)",
    )


def _main_checkout(repo: Path) -> Path:
    """The main checkout ``repo`` is a worktree of (its ``.git`` file names
    ``<main>/.git/worktrees/<name>``), else ``repo`` itself."""
    git = repo / ".git"
    if git.is_file():
        text = git.read_text(encoding="utf-8").strip()
        if text.startswith("gitdir:"):
            gitdir = (repo / text[len("gitdir:"):].strip()).resolve()
            if gitdir.parent.name == "worktrees" and gitdir.parents[1].name == ".git":
                return gitdir.parents[2]
    return repo


def grabar_books_checkouts(repo: Path = REPO) -> set[Path]:
    """Where grabar-books may be: beside ``repo``, beside the main checkout it is a worktree
    of (``.claude/worktrees/<name>``, say), and wherever a book's root in grabar-books puts
    it (``public_folder``)."""
    out = {(c.parent / "grabar-books").resolve() for c in (repo, _main_checkout(repo))}
    for book_id in catalogue.books():
        if (folder := public_folder(book_id, repo)) is not None:
            out.add(folder.parents[1])
    return out


def check_export_paths(book: str, private: Path | None, credits: Path | None,
                       repo: Path = REPO) -> None:
    """Refuse a private export or a credits list inside a grabar-books checkout
    (``grabar_books_checkouts``), whatever the book: only a public export goes there. (The
    export refuses them in this checkout, ``export._refuse_public``.) ``book`` names the
    export's book, for the message."""
    for path, what in ((private, "the private export"), (credits, "the credits list")):
        if path is None:
            continue
        for books_repo in grabar_books_checkouts(repo):
            if path.resolve().is_relative_to(books_repo):
                raise SeedError(
                    f"{path} is inside grabar-books ({books_repo}): {what} of {book} "
                    "never goes in it"
                )


def plan_default(book: str, repo: Path | None = None) -> Path | None:
    """Where ``book``'s audit plan is by default: ``<its data root>/data/audit/<its
    layout>-cycle1.json``, its root and layout read from the checkout's registry
    (``books/books.toml``, the checkout's: the container has no data root, so there it is
    the Տօնացոյց's ``PLAN``). ``GRABAR_BOOK_ROOT`` doesn't move it: name a plan elsewhere
    with ``--plan``. None for a book the registry doesn't name."""
    repo = REPO if repo is None else repo
    registry = repo / "books" / "books.toml"
    if not registry.is_file():
        return PLAN if book == DEFAULT_BOOK else None
    entry = catalogue.load(registry).get(book)
    if entry is None:
        return None
    return (repo / entry.root).resolve() / "data" / "audit" / f"{entry.layout}-cycle1.json"


def _plan_of(book: str, given: Path | None) -> Path:
    """The audit plan a command reads: ``--plan``, else the book's (``plan_default``),
    refused by name when it isn't there (a book whose root isn't here yet: name its plan
    with ``--plan``)."""
    plan = given if given is not None else plan_default(book)
    if plan is None:
        raise SeedError(f"name {book}'s audit plan with --plan")
    if not plan.is_file():
        raise SeedError(f"no audit plan at {plan}: name {book}'s with --plan")
    return plan


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m labeler.cli", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dev-db", help="start a local Postgres (pgserver) and print its URL")
    d.add_argument("dir", type=Path)
    d.add_argument("--stop", action="store_true", help="stop the server instead")
    sub.add_parser("init-db", help="apply the schema")
    lo = sub.add_parser("load", help="load a seed bundle")
    lo.add_argument("bundle", type=Path)
    lo.add_argument("--pages")
    sd = lo.add_mutually_exclusive_group(required=True)
    sd.add_argument("--seed", type=Path, help="the audit seed (grabar-ocr-private)")
    sd.add_argument("--dev-seed", action="store_true", help="a fixed dev seed (LABELER_AUTH=dev)")
    lo.add_argument(
        "--plan",
        type=Path,
        help="the audit plan to copy into config (default: the book's, <its data root>/data/"
        "audit/<its layout>-cycle1.json; skipped on a dev load when absent)",
    )
    _book_arg(lo)
    lg = sub.add_parser("load-gold", help="load gold lines from the private transcriptions")
    lg.add_argument("transcriptions", type=Path)
    lg.add_argument(
        "--tasks",
        default=",".join(GOLD_TASKS),
        help="the typed tasks to read, comma-separated (default: %(default)s)",
    )
    lg.add_argument(
        "--exclude-docs",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="also leave out line ids named in docs/ (default: on)",
    )
    _book_arg(lg)
    lp = sub.add_parser(
        "load-practice", help="load the practice pages and their verified answer keys"
    )
    lp.add_argument("transcriptions", type=Path, help="the private transcriptions")
    lp.add_argument(
        "--pages", required=True, help="the practice pages, comma-separated, in order (497,610)"
    )
    lp.add_argument(
        "--add",
        action="store_true",
        help="put the pages after the practice pages already loaded (default: the pages "
        "given are the whole order)",
    )
    lp.add_argument(
        "--rechecked",
        metavar="NOTE",
        help="for a promoted page's key: your note that you rechecked it line by line",
    )
    _book_arg(lp)
    pp = sub.add_parser(
        "promote-practice",
        help="write a reviewed page's key from its final text, to recheck and load",
    )
    pp.add_argument(
        "pages", nargs="?", help="pages, comma-separated (default with --check: every "
        "page with a done pass-A claim)"
    )
    pp_out = pp.add_mutually_exclusive_group(required=True)
    pp_out.add_argument("--transcriptions", type=Path, help="the private transcriptions")
    pp_out.add_argument("--check", action="store_true", help="say what qualifies; write nothing")
    _book_arg(pp)
    gc = sub.add_parser(
        "grow-checks", help="the lines that qualify as grown checks, written to be verified"
    )
    gc_out = gc.add_mutually_exclusive_group(required=True)
    gc_out.add_argument("--transcriptions", type=Path, help="the private transcriptions")
    gc_out.add_argument("--check", action="store_true", help="say what qualifies; write nothing")
    _book_arg(gc)
    lgr = sub.add_parser("load-grown", help="load the verified answers of the grown checks")
    lgr.add_argument("transcriptions", type=Path, help="the private transcriptions")
    _book_arg(lgr)
    wg = sub.add_parser("withdraw-grown", help="withdraw a loaded grown answer found wrong")
    wg.add_argument("line", help="the line id, as the admin page and the alerts name it")
    wg.add_argument("--wrong", action="store_true", required=True,
                    help="the answer is wrong (the one reason this command takes)")
    _book_arg(wg)
    pd = sub.add_parser("practice-dispute", help="the practice keys flagged as wrong")
    pd_sub = pd.add_subparsers(dest="action", required=True)
    pdl = pd_sub.add_parser("list", help="the flagged keys not yet ruled on")
    pdl.add_argument("--all", action="store_true", help="the ruled ones too")
    _book_arg(pdl)
    pdr = pd_sub.add_parser("rule", help="rule on a flagged key")
    pdr.add_argument("id", type=int)
    pdr.add_argument("ruling", choices=practice.RULINGS)
    pdr.add_argument("--note")
    _book_arg(pdr)
    rp = sub.add_parser(
        "remove-practice", help="take a practice page no one has tried out, with its keys"
    )
    rp.add_argument("page", type=int)
    _book_arg(rp)
    tr_ = sub.add_parser("trust", help="set a contributor's trust on a book")
    tr_.add_argument("uid")
    tr_.add_argument("trust", choices=practice.SETTABLE)
    tr_.add_argument("--note", help="why, kept with the change")
    _book_arg(tr_)
    rq = sub.add_parser(
        "requeue-provisional", help="send back the pages a failed provisional check lists"
    )
    rq_of = rq.add_mutually_exclusive_group(required=True)
    rq_of.add_argument("--alert", type=int, help="the failed check's alert id")
    rq_of.add_argument("--contributor", metavar="UID", help="every failed check of theirs")
    rq.add_argument(
        "--book",
        choices=list(catalogue.books()),
        help="with --contributor: the book (default: %s); with --alert: the alert's" % DEFAULT_BOOK,
    )
    rq.add_argument("--by", metavar="UID", required=True, help="the admin running it")
    rq.add_argument("--note", help="why, kept with each page requeued")
    rq.add_argument("--execute", action="store_true", help="write (default: a dry run)")
    ac = sub.add_parser("add-contributor", help="add (or update) an invited contributor")
    ac.add_argument("uid")
    ac.add_argument("first_name")
    ac.add_argument("--last-name")
    ac.add_argument(
        "--role",
        choices=CLI_ROLES,
        help="default: unchanged (contributor for a new one); a trusted labeler is made on "
        "the admin page",
    )
    ac.add_argument(
        "--credit",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="named in the release notes' credits (default: unchanged; off for a new one)",
    )
    rf = sub.add_parser(
        "refold", help="fold the loaded prefills and readings again with today's fold"
    )
    rf.add_argument("bundle", type=Path, help="the seed bundle the database was loaded from")
    rf.add_argument("--apply", action="store_true", help="write (default: a dry run)")
    rf.add_argument(
        "--log",
        type=Path,
        help="with --apply: the log to write, a new file outside this repo "
        "(../grabar-ocr-private/labeler/refold-DATE.jsonl)",
    )
    _book_arg(rf)
    ex_ = sub.add_parser("export", help="the public and private export, and a release")
    ex_.add_argument("out", type=Path, help="the public export (data/corrections/review-2026)")
    ex_.add_argument("--private", type=Path, required=True, help="the private export's folder")
    ex_.add_argument("--release", help="record a release of this name and lock its pages")
    ex_.add_argument("--final", action="store_true", help="the final release: groups go public")
    ex_.add_argument(
        "--draft",
        metavar="NAME",
        help="the machine draft: every line's machine text only, recorded as a draft "
        "release of this name that locks no page",
    )
    ex_.add_argument("--credits", type=Path, help="write the credits list here (not committed)")
    ex_.add_argument(
        "--plan", type=Path,
        help="the book's audit plan (default: <its data root>/data/audit/<its layout>-cycle1.json)",
    )
    _book_arg(ex_)
    args = ap.parse_args(argv)

    if args.cmd == "dev-db":
        import pgserver  # dev only (the root env's dev extra)

        if args.stop:
            pgserver.get_server(args.dir.resolve(), cleanup_mode="stop").cleanup()
            print("stopped")
            return
        args.dir.parent.mkdir(parents=True, exist_ok=True)
        server = pgserver.get_server(args.dir.resolve(), cleanup_mode=None)
        print(server.get_uri())
        return
    with _connect() as conn:
        if args.cmd == "init-db":
            db.apply_schema(conn)
            print("schema applied")
        elif args.cmd == "load":
            layout = ex.layout_of(args.book)
            seed = Seed.dev() if args.dev_seed else Seed.from_file(args.seed, layout)
            plan = args.plan or plan_default(args.book)
            if plan is None or not plan.exists():
                if os.environ.get("LABELER_AUTH") != DEV:
                    _plan_of(args.book, plan)  # names the plan to give
                    raise SeedError(f"no audit plan at {plan}")
                plan = None
            counts = load(conn, args.bundle, seed, _pages(args.pages), plan, args.book)
            if (
                seed.label == DEV
                or conn.execute(
                    "SELECT 1 FROM config WHERE key = %s AND value = '\"dev\"'",
                    (ex.config_key(args.book, "groups_from"),),
                ).fetchone()
            ):
                counts["dev"] = (
                    "DEV LOAD: dev groups or a dev seed; runs only with LABELER_AUTH=dev"
                )
            print(json.dumps(counts))
        elif args.cmd == "load-gold":
            tasks = tuple(t for t in args.tasks.split(",") if t)
            counts = load_gold(
                conn, args.transcriptions, tasks=tasks, exclude_docs=args.exclude_docs,
                book=args.book,
            )
            print(json.dumps(counts))
        elif args.cmd == "load-practice":
            pages = [int(p) for p in args.pages.split(",") if p.strip()]
            print(
                json.dumps(
                    load_practice(
                        conn, args.transcriptions, pages, add=args.add,
                        rechecked=args.rechecked, book=args.book,
                    )
                )
            )
        elif args.cmd == "promote-practice":
            if args.pages is None and not args.check:
                raise SeedError("name the pages to promote")
            pages = None if args.pages is None else [
                int(p) for p in args.pages.split(",") if p.strip()
            ]
            got = promote_practice(
                conn, None if args.check else args.transcriptions, pages, book=args.book
            )
            for entry in got:
                print(json.dumps(entry, ensure_ascii=False))
            if not args.check and any(e["problems"] for e in got):
                raise SeedError("not written: see each page's problems")
        elif args.cmd == "grow-checks":
            if args.check:
                entries, written = grown.candidates(conn, args.book), []
            else:
                entries, written = grown.write(conn, args.transcriptions, REPO, args.book)
            for entry in grown.report(entries):
                print(json.dumps(entry, ensure_ascii=False))
            qualify = sum(not e["problems"] for e in entries)
            print(json.dumps({"candidates": len(entries), "qualify": qualify, "written": written}))
        elif args.cmd == "load-grown":
            print(json.dumps(grown.load(conn, args.transcriptions, REPO, args.book)))
        elif args.cmd == "withdraw-grown":
            print(json.dumps(grown.withdraw(conn, args.line, args.book)))
        elif args.cmd == "practice-dispute":
            if args.action == "list":
                for d in practice.disputes(conn, open_only=not args.all, book=args.book):
                    print(json.dumps(d))
            else:
                print(
                    json.dumps(
                        practice.rule(conn, args.id, args.ruling, args.note, book=args.book)
                    )
                )
        elif args.cmd == "remove-practice":
            print(json.dumps(practice.remove(conn, args.page, args.book)))
        elif args.cmd == "trust":
            who = practice.by_uid(conn, args.uid)
            row = practice.set_trust(
                conn, who["id"], args.trust, "cli", book=args.book, note=args.note
            )
            print(f"contributor {row['id']}: {row['uid']} is now {row['trust']} on {args.book}")
        elif args.cmd == "requeue-provisional":
            got = requeue.requeue(
                conn,
                by=practice.by_uid(conn, args.by)["id"],
                alert=args.alert,
                contributor=None if args.contributor is None
                else practice.by_uid(conn, args.contributor)["id"],
                book=args.book or (DEFAULT_BOOK if args.contributor is not None else None),
                note=args.note,
                execute=args.execute,
            )
            for entry in got.pop("pages"):
                print(json.dumps(entry, ensure_ascii=False))
            if not args.execute:
                got["dry_run"] = "nothing written: --execute to write"
            print(json.dumps(got, ensure_ascii=False))
        elif args.cmd == "refold":
            if args.apply and args.log is None:
                raise SeedError("--apply needs --log")
            if args.apply:
                check_refold_log(args.log)  # before anything is folded
            counts, changes = refold(conn, args.bundle, apply=args.apply, book=args.book)
            if args.apply:  # the log is on disk before the commit, marked after it
                write_refold_log(args.log, args.bundle, counts, changes)
                conn.commit()
                mark_refold_committed(args.log)
            else:
                counts["dry_run"] = "nothing written: --apply --log FILE to write"
            print(json.dumps(counts))
        elif args.cmd == "add-contributor":
            row = add_contributor(
                conn, args.uid, args.first_name, args.last_name, args.role, args.credit
            )
            print(
                f"contributor {row['id']}: {row['uid']} ({row['role']}, {row['trust']}, "
                f"public id {row['public_id']}, credit {'on' if row['credit'] else 'off'})"
            )
        elif args.cmd == "export":
            check_export_paths(args.book, args.private, args.credits)
            summary = ex.export(
                conn,
                args.out,
                args.private,
                _plan_of(args.book, args.plan),
                release=args.release,
                final_release=args.final,
                draft=args.draft,
                credits=args.credits,
                repo=REPO if (REPO / "labeler_app").is_dir() else None,
                book=args.book,
            )
            print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
