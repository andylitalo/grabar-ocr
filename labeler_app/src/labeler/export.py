"""The release export (docs/phase_12_hosted_labeler.md, "Seed and export"; maintainer,
2026-12-04). ``labeler.cli export`` runs it from the Mac. Every query runs in one
REPEATABLE READ transaction, so the public files, the private files and the release lock
describe one state of the database.

**Public** (``OUT``, e.g. ``data/corrections/review-2026/``): one ``page_<N>.jsonl`` per
page, a header and then one record per region of the page, retired ones included::

    {region, line_id, prefill: {engine, text}, final: {text, status},
     submissions: [{contributor, pass, text, raw_text, status, at, seconds}]}

``contributor`` is the contributor's random ``public_id``. The geometry isn't repeated:
the header names the region store's page file (``data/regions/page_<N>.json``). A retired
region (a bad-crop fix, or a line marked Not text: ``successor`` null) carries
``successor`` and no ``final``. The final release adds
each line's ``group``. Submissions are every save on a claim that isn't active (a page
being labeled is left for the next export) or requeued (``labeler.requeue``: the private
export keeps those). ``certainty.json`` beside them holds the
counts per status and the estimate per group (``certainty``). Lines with a practice key
are in no group: their final text is the key, so they add no wrong line; ``practice``
counts them (maintainer, 2026-12-07).

**The final text and status** of a live line, in this order: ``resolved`` (its practice
key, on a practice page; else a trusted labeler's decision, the latest), ``verified``
(the latest saves of pass A and pass B on done claims agree), ``single`` (one done
save), else ``machine`` (the prefill). A line whose latest save was marked illegible,
bad crop or unlisted is ``invalid`` until resolved. A change on an audit line, or passes
A and B that differ, keep the machine text until a decision confirms one. A report never
changes the final text by itself.

**Plants never reach the public files.** A submission whose text kept a missed plant
has the plant reverted in ``text`` and ``raw_text`` (``plants.unplant``), so the final
text is the reverted one too. The header says so.

**Texts are read with today's rules** (``grabar_shared.text.normalize``: the fold, then
the ``՚ի`` rule; maintainer, 2026-12-06): a submission's and a decision's ``text`` is
written as its raw text folded again (``claims.saved_text``), so a save made before a
rule changed (the ``՚ի`` rule on saves, chapter numerals in the fold) is published like
one made after; ``raw_text`` stays as the contributor gave it. The machine text and gold
answers are folded again the same way (``claims.machine``), and compared so.

**Private** (``--private DIR``, e.g. ``../grabar-ocr-private/labeler/<release>/``):
plants, the audit and blank lines of every package, each line's group (until the final
release), gold answers, alerts, the map from public id to credit name, the practice
keys and the practice attempts (internal analysis only), the requeues and the saves of
the claims requeued (``requeue.jsonl``, ``requeued_saves.jsonl``), and who accepted which version
of the contributor agreement (``agreements.jsonl``; maintainer, 2026-12-15), the licence's
provenance outside the database. It never writes the audit seed or an email (the labeler
stores none). The certainty score isn't built yet.

**A release** (``--release NAME``) records a ``release`` row with the pages whose human
text it includes (a done claim): a save on such a page's done claim is refused (409) and
it leaves "my finished pages". Its kind is ``final`` with ``--final``, else ``release``
once any page has a done claim, else ``draft``. Without ``--release`` the export is a dry
run and locks nothing.

**The machine draft** (``--draft NAME``; Phase 12, "Order of work", step 9; maintainer,
2026-12-04) is the draft-only export: every line's machine text, as if nobody had
reviewed it, recorded as a ``release`` row of kind ``draft`` that locks no page, even once
pages have human text. Each record's final text is its prefill (``machine``) and it has
no submissions; ``certainty.json`` has the stage-0 point estimates and no plant, audit or
review counts; the private export has no credit names (``agreements.jsonl`` keeps the
acceptances, under public ids only) and there is no credits list. It
refuses a database with a ``release`` or ``final`` row (a later machine draft is a new
review with its own database), a public folder whose export holds human text or a
release of it, and a private folder that holds a release's private export.

**One book** (docs/backlog/second_book.md, step 2): the export reads one book's pages,
lines, work, plants, gold, alerts and practice (``--book``, the Տօնացոյց by default), with
its catch rate from its own plants and its own audit plan, seed and groups in ``config``
(``config_key``). Contributors and their agreement acceptances are the database's: one
contributor works on every book. A database holding the Տօնացոյց alone exports as before,
byte for byte.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from grabar_shared import bound
from grabar_shared import catalogue
from grabar_shared.ids import DEFAULT_BOOK  # the book of a command that names none
from grabar_shared.projection import counts_letters
from grabar_shared.text import letters, normalize

from . import plants
from . import typos
from .adjudicate import catch_rate, items, plant_counts
from .claims import audit_share, config_key  # noqa: F401  (each book's config keys)
from .claims import machine as machine_text
from .errors import Conflict


class ExportError(Exception):
    """The export can't run as asked; nothing is written and no release is recorded."""


class TwoBooks(ExportError, Conflict):
    """The database holds more than one book, and what was asked reads only one
    (``one_book``): an ``ExportError`` to the command line, a 409 to the app."""


FORMAT = "grabar-ocr corrections"
VERSION = 1
CERTAINTY_FORMAT = "grabar-ocr certainty"
TYPOS_FORMAT = "grabar-ocr typos"
TYPOS_FILE = "typos.jsonl"
PRIVATE_FORMAT = "grabar-ocr labeler private export"
PLAN_FORMAT = "grabar-ocr audit plan"
PLAN_KEY = "audit_plan"  # config: the audit plan's fixed inputs, copied at load
# Each book's layout, title and parts are the registry's (books/books.toml, which the
# image carries: grabar_shared.catalogue). Its bundle's pages, audit seed and plan name its
# layout.


def layout_of(book: str) -> str:
    """``book``'s layout (the registry's ``layout``)."""
    return catalogue.book(book).layout


def title_of(book: str) -> str:
    """``book``'s title as printed (the registry's ``title``), for the book picker."""
    return catalogue.book(book).title


def parts_of(book: str) -> dict:
    """``{"parts": [[first, last, name], …]}`` for a book with parts (the registry's
    ``parts``: a book with two paginations, each part's first and last PDF page and its
    name, shown beside a printed number, which both parts repeat; maintainer, 2026-12-23),
    else ``{}``: what the screen and the admin page are sent to name a printed number's
    part."""
    parts = catalogue.book(book).parts
    return {"parts": [list(p) for p in parts]} if parts else {}


def part_of(book: str, page: int) -> str | None:
    """The name of the part PDF page ``page`` of ``book`` is in, or None for a book with
    one pagination (or a page outside its parts)."""
    return next(
        (name for first, last, name in catalogue.book(book).parts if first <= page <= last),
        None,
    )
# config keys each book has its own of (``config_key``), fixed at its first load: its
# audit seed, the file its groups came from, its audit plan, and its round's audit share
# (``claims.audit_share``, its plan's round 1 at first). The rates stay the database's
# until each book has its own (second_book.md, "Config and plan per book").
BOOK_KEYS = ("seed", "groups_from", PLAN_KEY, "audit_share")
DEV = "dev"
STATUSES = ("machine", "single", "verified", "resolved", "invalid")
# The release bars, on the book's 95% bound (Phase 12, "Goal"; maintainer, 2026-11-26).
BARS = (0.01, 0.005, 0.001)
AUDIT_KINDS = ("audit", "flagged-audit")
PLANT_NOTE = (
    "A submission whose text kept a planted change (a hidden check, not the contributor's "
    "own) has it reverted in text and raw_text; the final text never holds one."
)
FINAL_NOTE = (
    "final.status: resolved (a trusted labeler decided, or a practice page's verified "
    "answer key), verified (two passes agree), "
    "single (one pass), invalid (marked illegible, bad crop or unlisted, until resolved), "
    "machine (the prefill, not reviewed or a change not yet confirmed)."
)
TYPOS_NOTE = (
    "Typos in the print that the maintainer confirmed: the line's final text keeps them "
    "as printed (at to end, code points from 0) where intended was meant (empty: the "
    "words shouldn't be there). class: consequential (changes a reading or a citation) "
    "or inconsequential (orthographic, or in the calendar apparatus), as corpus/TYPOS.md "
    "classes them."
)
AGREEMENTS_FILE = "agreements.jsonl"
PRIVATE_FILES = (
    "release.json",
    "plants.jsonl",
    "audit.jsonl",
    "groups.jsonl",
    "gold.jsonl",
    "alerts.jsonl",
    "contributors.json",
    "practice_keys.jsonl",
    "practice.jsonl",
    "typo_marks.jsonl",
    "requeue.jsonl",
    "requeued_saves.jsonl",
    AGREEMENTS_FILE,
)
AGREEMENTS_NOTE = (
    "One record per acceptance of a version of the contributor agreement, under the "
    "contributor's public id; first_name and last_name only for those credited by name "
    "(as contributors.json), else null. work_before_acceptance: each contributor with "
    "saves, decisions or reports on real pages (not practice) made before their first "
    "acceptance, or with none on record (accepted_at null), counted by kind: the agreement "
    "covers what is contributed after accepting it. An admin's decisions are flagged too, "
    "until they accept."
)


# ------------------------------------------------------------------ the audit plan


# The plan's catch-rate rule this code implements (Phase 11, "The bound"; maintainer,
# 2026-12-04): every bound, consensus and flagged, takes the lowest c_L over all strata.
BOUND_USES = "lowest over all strata"


def read_plan(path: Path, repo: Path | None = None) -> dict:
    """The audit plan (``data/audit/<layout>-<cycle>.json``, Phase 11, "Fixed at the
    book-wide run"): ``fixed``, the inputs fixed before any *u* is drawn (the round shares
    and α of each group, the catch rate's α, looks and strata, and the release bar of a
    plan that has one), which ``load`` copies into ``config``; the stage-0 estimates; and
    the file's path and sha256, which the export pins at export time (the file's group
    sizes and stage-0 estimates may be filled in after it lands). Inside the ``repo``
    checkout, a file with uncommitted changes is refused, and the commit it was read at is
    recorded."""
    raw = path.read_bytes()
    plan = json.loads(raw)
    if plan.get("format") != PLAN_FORMAT or plan.get("version") != 1:
        raise ExportError(f"{path}: not a {PLAN_FORMAT} v1")
    if plan["catch_rate"].get("bound_uses") != BOUND_USES:
        raise ExportError(f"{path}: this export's bound uses the {BOUND_USES}")
    shown, commit = path, None
    if repo is not None and path.resolve().is_relative_to(repo.resolve()):
        shown = path.resolve().relative_to(repo.resolve())
        commit = _committed(repo, shown)
    return {
        "path": str(shown),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "commit": commit,
        "fixed": {
            "layout": plan["layout"],
            "cycle": plan["cycle"],
            "alpha": plan["alpha"],
            "groups": {
                g: {k: v for k, v in spec.items() if k in ("rounds", "stretch", "alpha")}
                for g, spec in plan["groups"].items()
            },
            "catch_rate": {k: plan["catch_rate"][k] for k in ("alpha", "looks", "strata")},
        }
        # the Ճաշոց's (maintainer, 2026-12-23); the Տօնացոյց's plan has none, and its
        # config stays as it was loaded
        | ({"release_bar": plan["release_bar"]} if "release_bar" in plan else {}),
        "stage0": plan["stage0"],
    }


def _differs(letters_only: bool):
    """The comparison of a text with the machine text (or a gold answer): exact, or
    letters only (``grabar_shared.text.letters``)."""
    if not letters_only:
        return lambda a, b: a != b
    return lambda a, b: (a is None) != (b is None) or (
        a is not None and letters(a) != letters(b))


def _stage0(plan: dict, group: str, letters_only: bool) -> dict | None:
    s0 = (plan["stage0"] or {}).get(group)
    return (s0 or {}).get("letters") if letters_only else s0


def _committed(repo: Path, rel: Path) -> str:
    """The commit a file in ``repo`` is read at; ExportError if it has uncommitted changes
    (or isn't tracked)."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    if git("status", "--porcelain", "--", str(rel)) or not git("ls-files", "--", str(rel)):
        raise ExportError(f"{rel} has uncommitted changes: commit it first")
    return git("rev-parse", "HEAD")


def book_config(conn: psycopg.Connection, book: str) -> dict:
    """``config`` as ``book`` reads it: the database's keys, with ``BOOK_KEYS`` its own."""
    rows = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM config")}
    out = {k: v for k, v in rows.items() if ":" not in k and k not in BOOK_KEYS}
    for k in BOOK_KEYS:
        if config_key(book, k) in rows:
            out[k] = rows[config_key(book, k)]
    return out


def pin_plan(conn: psycopg.Connection, plan: dict, book: str = DEFAULT_BOOK) -> None:
    """Copy the plan's fixed inputs into ``config`` (``book``'s) the first time (at
    ``load``, or the first export), and refuse a plan for another layout than the book's
    or whose fixed inputs differ from the ones copied."""
    fixed, key = plan["fixed"], config_key(book, PLAN_KEY)
    if fixed["layout"] != layout_of(book):
        raise ExportError(
            f"{plan['path']}: a plan for layout {fixed['layout']}, not {book}'s "
            f"{layout_of(book)}"
        )
    have = conn.execute("SELECT value FROM config WHERE key = %s", (key,)).fetchone()
    if have is None:
        conn.execute("INSERT INTO config (key, value) VALUES (%s, %s)", (key, json.dumps(fixed)))
    elif have["value"] != fixed:
        raise ExportError(
            f"{plan['path']}: its round shares, alphas, strata or release bar differ from the "
            f"ones this database was loaded with (config {key}); they are fixed before any u is "
            "drawn"
        )


def plan_alpha(conn: psycopg.Connection, book: str = DEFAULT_BOOK) -> float | None:
    """The catch rate's α per look from ``book``'s audit plan copied at ``load`` (as the
    export's bound uses it), or None if it has no plan (a dev load without it)."""
    row = conn.execute(
        "SELECT value FROM config WHERE key = %s", (config_key(book, PLAN_KEY),)
    ).fetchone()
    return None if row is None else _looks(row["value"])["c"]


def _looks(fixed: dict) -> dict:
    """α per look: a group's α over its rounds, and the catch rate's over every look."""
    out = {g: spec["alpha"] / len(spec["rounds"]) for g, spec in fixed["groups"].items()}
    out["c"] = fixed["catch_rate"]["alpha"] / fixed["catch_rate"]["looks"]
    return out


# ------------------------------------------------------------------ reading the database


@dataclass
class State:
    """What the export reads, all from one snapshot."""

    config: dict
    pages: list[dict]
    regions: list[dict]
    subs: dict[str, list[dict]]  # region -> submissions on claims not active or requeued, by id
    decisions: dict[str, list[dict]]  # region -> decisions, by id
    package: dict[str, dict]  # region -> its line in its latest done pass-A claim, with
    # that claim's id and ended_at
    contributors: list[dict]
    keys: dict[str, str] = field(default_factory=dict)  # region -> its practice key, as read
    book: str | None = None  # the book read (None: no page loaded)


def one_book(conn: psycopg.Connection) -> str | None:
    """The one book the database holds (None: no page yet). The export, and what reads as
    it does (the accuracy panel, the snapshot, the typo queue), read a single book: a
    database holding two is refused until they take a book (docs/backlog/second_book.md,
    steps 2 and 3)."""
    books = [r["book"] for r in conn.execute("SELECT DISTINCT book FROM page ORDER BY book")]
    if len(books) > 1:
        raise TwoBooks(
            f"this database holds {len(books)} books ({', '.join(books)}): reading one "
            "of them is not built yet (docs/backlog/second_book.md, step 2)"
        )
    return books[0] if books else None


def read_state(conn: psycopg.Connection, book: str | None = None) -> State:
    """What the export reads (``State``) of ``book``, from ``conn``'s snapshot; the
    accuracy panel (``labeler.accuracy``) reads the same. ``book`` None: the one book the
    database holds (``one_book``), as the app reads it until it serves by book (step 3)."""
    if book is None:
        book = one_book(conn)
    cfg = book_config(conn, book or DEFAULT_BOOK)
    pages = conn.execute(
        "SELECT page, page_number, layout FROM page WHERE book = %s ORDER BY page", (book,)
    ).fetchall()
    stored = conn.execute(
        "SELECT region, page, line_id, ord, prefill_engine, prefill, grp, u_audit, state, "
        "successor FROM region WHERE book = %s ORDER BY page, ord, region",
        (book,),
    ).fetchall()
    regions = [{**r, "prefill": machine_text(r["prefill"])} for r in stored]
    # a retired region's plant is found again in its prefill as stored: the text its
    # places were drawn on (``claims._add_line``), not the one read with today's rules
    prefill = {r["region"]: r["prefill"] for r in stored}
    # each save keeps ``given``, its raw text as saved, before a missed plant is reverted
    # in ``raw_text``: its typo marks are anchored on it (``labeler.typos``)
    subs: dict[str, list[dict]] = defaultdict(list)
    for s in conn.execute(
        """SELECT s.id, s.claim, s.region, s.pass, s.raw_text, s.raw_text AS given,
                  s.status, s.at, s.seconds, s.pick, s.contributor, k.public_id,
                  c.state AS claim_state, cl.options, cl.kind, p.type AS plant_type,
                  p.original, p.planted, p.at AS plant_at, p.shown, p.shown_pos
           FROM submission s
           JOIN claim c ON c.id = s.claim
           JOIN contributor k ON k.id = s.contributor
           LEFT JOIN claim_line cl ON cl.claim = s.claim AND cl.region = s.region
           LEFT JOIN plant p ON p.claim = s.claim AND p.region = s.region
           WHERE c.state NOT IN ('active', 'requeued') AND c.book = %s
           ORDER BY s.id""",
        (book,),
    ):
        s["text"], s["raw_text"] = plants.unplant(s, prefill.get(s["region"]))
        s["text"] = normalize(s["text"])  # read with today's rules, whenever it was saved
        subs[s["region"]].append(s)
    decisions: dict[str, list[dict]] = defaultdict(list)
    for d in conn.execute(
        "SELECT d.id, d.item, d.region, d.contributor, d.raw_text, d.fix, d.stratum, d.at "
        "FROM decision d JOIN region r USING (region) WHERE r.book = %s ORDER BY d.id",
        (book,),
    ):
        decisions[d["region"]].append({**d, "text": normalize(d["raw_text"])})
    package = {
        r["region"]: r
        for r in conn.execute(
            """SELECT DISTINCT ON (cl.region) cl.region, cl.kind, cl.blank, cl.options,
                      c.id AS claim, c.ended_at
               FROM claim_line cl JOIN claim c ON c.id = cl.claim
               WHERE c.pass = 'A' AND c.state = 'done' AND c.book = %s
               ORDER BY cl.region, c.id DESC""",
            (book,),
        )
    }
    contributors = conn.execute(
        "SELECT id, public_id, first_name, last_name, credit FROM contributor ORDER BY id"
    ).fetchall()
    keys = {  # read as saves are: today's fold and the ``՚ի`` rule
        r["region"]: normalize(r["answer"])
        for r in conn.execute("SELECT region, answer FROM practice_key WHERE book = %s", (book,))
    }
    return State(cfg, pages, regions, subs, decisions, package, contributors, keys, book)


# ------------------------------------------------------------------ final text and status


def latest(subs: list[dict], pass_: str) -> dict | None:
    """The latest save of ``pass_`` on a done claim, if any."""
    done = [s for s in subs if s["pass"] == pass_ and s["claim_state"] == "done"]
    return done[-1] if done else None


def final(
    region: dict,
    subs: list[dict],
    decisions: list[dict],
    package: dict | None,
    key: str | None = None,
) -> dict:
    """A live line's final ``{text, status}`` (module docstring). ``key``: the line's
    practice key, which is its final text, ``resolved``."""
    # the prefill as read (``read_state``: folded again with today's rules)
    machine = {"text": region["prefill"], "status": "machine"}
    if key is not None:
        return {"text": key, "status": "resolved"}
    if decisions:
        return {"text": decisions[-1]["text"], "status": "resolved"}
    a, b = latest(subs, "A"), latest(subs, "B")
    got = [s for s in (a, b) if s is not None]
    if not got:
        return machine
    if any(s["status"] != "done" for s in got):
        return {"text": region["prefill"], "status": "invalid"}
    if a is not None and b is not None:
        return {"text": a["text"], "status": "verified"} if a["text"] == b["text"] else machine
    s = got[0]
    kind = s["kind"] or (package or {}).get("kind")
    if kind in AUDIT_KINDS and region["prefill"] is not None and s["text"] != region["prefill"]:
        return machine  # an audit line's change waits for its confirmation
    return {"text": s["text"], "status": "single"}


def machine_state(st: State) -> State:
    """``st`` as the machine draft reads it: the machine text alone, as if nobody had
    reviewed a line (no save, decision, package or practice key). The machine draft's
    export and the accuracy panel's rough estimate both read it."""
    return replace(st, subs={}, decisions={}, package={}, keys={})


def finals_of(st: State) -> dict[str, dict]:
    """Every live line's final ``{text, status}`` (``final``), by region."""
    return {
        r["region"]: final(
            r,
            st.subs.get(r["region"], []),
            st.decisions.get(r["region"], []),
            st.package.get(r["region"]),
            st.keys.get(r["region"]),
        )
        for r in st.regions
        if r["state"] == "live"
    }


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _record(r: dict, st: State, finals: dict[str, dict], with_group: bool) -> dict:
    rec: dict = {"region": r["region"], "line_id": r["line_id"]}
    if with_group:
        rec["group"] = r["grp"]
    rec["prefill"] = (
        None if r["prefill"] is None else {"engine": r["prefill_engine"], "text": r["prefill"]}
    )
    if r["state"] == "live":
        rec["final"] = finals[r["region"]]
    else:
        rec["successor"] = r["successor"]
    rec["submissions"] = [
        {
            "contributor": s["public_id"],
            "pass": s["pass"],
            "text": s["text"],
            "raw_text": s["raw_text"],
            "status": s["status"],
            "at": _iso(s["at"]),
            "seconds": s["seconds"],
        }
        for s in st.subs.get(r["region"], [])
    ]
    return rec


# ------------------------------------------------------------------ certainty.json


def _stratum(options: list | None) -> str:
    n = len(options or [])
    return bound.NONE if n == 0 else "single" if n == 1 else "multi"


def certainty(
    conn: psycopg.Connection,
    st: State,
    finals: dict[str, dict],
    plan: dict,
    *,
    machine: bool = False,
    audit_open: set[str] | None = None,
) -> dict:
    """The published estimate (Phase 11, "Published estimate"): counts per status, and
    per group the lines, audited lines, errors found, point estimate and 95% bound, with
    the release bar the book's bound passes. A look counts only once its round is
    complete: every live line of the group with *u* below the round's share is audited (in
    a done pass-A package, saved done or decided) and no change on one awaits a decision.
    The bound takes the lowest stratum's *c*<sub>L</sub> at the catch rate's α per look
    over all strata (``grabar_shared.bound``), from the plants scored by the look's
    completion (``look``'s ``at`` and ``plants``; maintainer, 2026-12-08), and the
    effective share: the look's share times the share of its due lines that carry no
    plant (planted lines count toward *c*, not the audit). The look's point estimate uses
    the same pinned ĉ; ``catch_rate`` is the rate now, which the flagged group's point
    estimate (no look yet) uses. ``audit_open``: ``open_audit``'s, when the caller has
    it already. ``plan``:
    ``read_plan``'s, pinned by its sha256. ``machine``: the machine draft's, from the
    machine text alone: no plant, look or review counts, the stage-0 point estimates.

    **Letters only** (``counts_letters``: a plan whose pinned release bar counts letters, the
    Ճաշոց's): ``letters`` holds the same groups and book estimate with a line counted wrong
    only when its letters differ from the machine text's (``grabar_shared.text.letters``),
    at the plan's letters-only stage-0 rates, with its own ``catch_rate``, and
    ``release_bar`` whether the book's letters-only bound passes the plan's bar. The
    letters catch rate counts only the plants that change letters
    (``plants.LETTER_TYPES``; maintainer, 2026-12-23): a missing full stop is no letters
    error, so catching it says nothing of the letters a review catches. The exact bound
    keeps every plant. A plan without one (the Տօնացոյց's) adds neither."""
    alpha = _looks(plan["fixed"])

    def rates(types: tuple[str, ...] | None) -> dict:
        if machine:
            return {
                s: {"plants": 0, "caught": 0, "c": None, "c_lower": None}
                for s in plan["fixed"]["catch_rate"]["strata"]
            }
        return catch_rate(conn, alpha["c"], book=st.book, types=types)["strata"]

    def published(cr: dict) -> dict:
        return {s: {k: v[k] for k in ("plants", "caught", "c", "c_lower")} for s, v in cr.items()}

    cr = rates(None)
    live = [r for r in st.regions if r["state"] == "live"]
    by_region = {r["region"]: r for r in live}
    # lines with a practice key leave the groups: their final text is known (the key,
    # ``resolved``), so they add no wrong line (maintainer, 2026-12-07). The machine draft
    # publishes their machine text, so there they stay (``st.keys`` is empty).
    keyed = [r for r in live if r["region"] in st.keys]
    grouped = [r for r in live if r["region"] not in st.keys]

    counts = {s: 0 for s in STATUSES}
    for r in live:
        counts[finals[r["region"]]["status"]] += 1
    planted = _planted(conn, st.book)
    opened = open_audit(conn) if audit_open is None else audit_open
    n = len(live)

    def estimate(letters_only: bool, cr: dict) -> tuple[dict, dict]:
        differs = _differs(letters_only)
        c_hat = bound.c_hats({s: (v["caught"], v["plants"]) for s, v in cr.items()})
        # confirmed errors: a decision whose text differs from the machine text
        confirmed = {
            reg: ds
            for reg, ds in st.decisions.items()
            if reg in by_region and any(differs(d["text"], by_region[reg]["prefill"]) for d in ds)
        }
        groups = {
            "consensus": _consensus(
                conn,
                [r for r in grouped if r["grp"] == "consensus"],
                st,
                plan,
                alpha,
                planted,
                confirmed,
                opened,
                looks=not machine,
                letters_only=letters_only,
                types=plants.LETTER_TYPES if letters_only else None,
            ),
            "flagged": _flagged(
                [r for r in grouped if r["grp"] == "flagged"],
                st,
                plan,
                c_hat,
                confirmed,
                _broken_rate(conn, st, letters_only),
                letters_only=letters_only,
            ),
        }
        points = [g["point"] for g in groups.values()]
        bounds = [g["bound"] for g in groups.values()]
        book_bound = None if None in bounds else sum(bounds)
        book = {
            "lines": n,
            "point": None if None in points else round(sum(points), 1),
            "bound": book_bound,
            "bar": bar(book_bound, n),
        }
        return groups, book

    groups, book = estimate(False, cr)
    extra: dict = {}
    rb = plan["fixed"].get("release_bar")
    if counts_letters(rb):
        lcr = rates(plants.LETTER_TYPES)
        lgroups, lbook = estimate(True, lcr)
        extra = {
            "letters": {"groups": lgroups, "book": lbook, "catch_rate": published(lcr)},
            "release_bar": {
                "bar": rb["bar"],
                "counted_on": rb["counted_on"],
                "passes": None if lbook["bound"] is None else lbook["bound"] <= rb["bar"] * n,
            },
        }
    return {
        "format": CERTAINTY_FORMAT,
        "version": 1,
        "counts": counts,
        "groups": groups,
        "practice": {"pages": sorted({r["page"] for r in keyed}), "lines": len(keyed)},
        "book": book,
        **extra,
        "catch_rate": published(cr),
        "config": {
            "plan": {"path": plan["path"], "sha256": plan["sha256"], "commit": plan["commit"]},
            "alpha": plan["fixed"]["alpha"],
            "alpha_per_look": alpha,
            "rounds": {g: spec["rounds"] for g, spec in plan["fixed"]["groups"].items()},
            "stage0": plan["stage0"],
            "plant_rate": {
                "single": st.config["plant_rate_single"],
                "multi": st.config["plant_rate"],
            },
            "bars": list(BARS),
        },
    }


def bar(book_bound: int | None, lines: int) -> str | None:
    """The strictest release bar the book's bound passes (bound ≤ bar × lines), if any."""
    if book_bound is None:
        return None
    return next((f"{b:.1%}" for b in sorted(BARS) if book_bound <= b * lines), None)


def open_audit(conn: psycopg.Connection) -> set[str]:
    """Lines with an undecided change on an audit line (an open ``audit:`` item)."""
    return {it["region"] for it in items(conn) if it["item"].startswith("audit:")}


def _planted(conn: psycopg.Connection, book: str | None) -> set[str]:
    """``book``'s lines that carry a plant drawn at the rate in a done pass-A claim."""
    # `adjudicate.items` (whose audit finds this share divides) and this function must
    # count the same plants: if a plant source other than 'rate' ever reaches a package
    # line, give both the same source filter.
    return {
        r["region"]
        for r in conn.execute(
            "SELECT DISTINCT p.region FROM plant p JOIN claim c ON c.id = p.claim "
            "WHERE c.pass = 'A' AND c.state = 'done' AND p.source = 'rate' AND c.book = %s",
            (book,),
        )
    }


def _consensus(
    conn: psycopg.Connection,
    lines: list[dict],
    st: State,
    plan: dict,
    alpha: dict,
    planted: set[str],
    confirmed: dict,
    open_audit: set[str],
    *,
    looks: bool = True,
    letters_only: bool = False,
    types: tuple[str, ...] | None = None,
) -> dict:
    """The consensus group: at its last complete look (``certainty``), its point estimate
    and bound; before any, the stage-0 point estimate. ``open_audit``: lines with an
    undecided change on an audit line. ``looks=False``: no look counts (the machine
    draft). ``letters_only``: a find counts when its letters differ (``certainty``), and
    ``types``: the plant types its catch rate counts (all if None).

    **The catch rate is pinned at the look** (maintainer, 2026-12-08; Phase 12,
    "Accuracy panel"): ĉ and *c*<sub>L</sub> count only the plants scored by the time the
    look's round was complete (``look_completed``), so the bound doesn't move between
    looks as later plants are scored."""
    regs = {r["region"] for r in lines}
    audited = audited_lines(st, regs)
    found = len(regs & confirmed.keys())
    out = {
        "lines": len(lines),
        "audited": len(audited),
        "found": found,
        "look": None,
        "point": None,
        "bound": None,
    }
    if not lines:
        return {**out, "point": 0.0, "bound": 0}
    look = None
    rounds = plan["fixed"]["groups"]["consensus"]["rounds"]
    if not looks or any(r["u_audit"] is None for r in lines):  # not drawn: no audit line
        rounds = []
    done_due: set[str] = set()
    for f in rounds:  # a round is complete: every due line audited, and none undecided
        due = {r["region"] for r in lines if r["u_audit"] is not None and r["u_audit"] < f}
        if due <= audited and not due & open_audit:
            look, done_due = f, due
        else:
            break
    if look is None:
        s0 = _stage0(plan, "consensus", letters_only)
        if s0 is not None:
            out["point"] = round(max(0.0, s0["wrong_rate"] * len(lines) - found), 1)
        return out
    # audit finds at the look: confirmed changes on its audit lines, not fixes
    differs = _differs(letters_only)
    k: dict[str, int] = defaultdict(int)
    for r in lines:
        if r["u_audit"] is None or r["u_audit"] >= look:
            continue
        finds = [
            d
            for d in confirmed.get(r["region"], [])
            if d["item"].startswith("audit:") and not d["fix"] and differs(d["text"], r["prefill"])
        ]
        if finds:
            k[finds[-1]["stratum"] or bound.NONE] += 1
    at = look_completed(st, done_due)
    strata = plant_counts(conn, before=at, book=st.book, types=types)
    c_hat = bound.c_hats(strata)
    c_low = bound.c_lower_min(strata, alpha["c"])  # all strata, for every bound
    # planted lines count toward c, not the audit: the effective share is the look's share
    # times the share of its due lines that carry no plant
    due = {r["region"] for r in lines if r["u_audit"] is not None and r["u_audit"] < look}
    n_planted = len(due & planted)
    f_eff = look * (len(due) - n_planted) / len(due) if due else look
    out["look"] = {
        "share": look,
        "f_effective": f_eff,
        "due": len(due),
        "planted": n_planted,
        "alpha": alpha["consensus"],
        "k": dict(sorted(k.items())),
        "at": None if at is None else _iso(at),
        "plants": {s: {"plants": n, "caught": c} for s, (c, n) in strata.items()},
        "c_lower": c_low,
    }
    # every due line planted (f_eff 0): finds can't be scaled up, and there is no bound,
    # as with a c_L of 0
    point = bound.audit_point(k, f_eff, c_hat, found) if f_eff or not k else None
    out["point"] = None if point is None else round(point, 1)
    if c_low and f_eff:
        out["bound"] = bound.wrong_left_upper(
            sum(k.values()), f_eff, c_low, alpha["consensus"], found
        )
    return out


def audited_lines(st: State, regs: set[str]) -> set[str]:
    """Of ``regs``, the audit lines audited: an audit line is audited once its pass-A
    save is done, or once it is decided; a line marked illegible, bad crop or unlisted
    isn't, until it is resolved."""
    out = set()
    for reg in regs:
        if reg not in st.package or st.package[reg]["kind"] not in AUDIT_KINDS:
            continue
        a = latest(st.subs.get(reg, []), "A")
        if st.decisions.get(reg) or (a is not None and a["status"] == "done"):
            out.add(reg)
    return out


def look_completed(st: State, due: set[str]) -> datetime | None:
    """When a look's round was complete (maintainer, 2026-12-08): the latest of its due
    lines' moments of being audited, each the latest of its done pass-A claim's end and
    the decisions that gate the round: those on its audit items, and, for a line whose
    latest pass-A save at its first decision isn't done (marked illegible, bad crop or
    unlisted), that first decision, which resolved it, even when the line was corrected
    to done later. Nothing later moves it: a save on a done claim keeps the claim's end,
    and a report decided after the look isn't one of those decisions (a save that leaves
    a change to decide makes the round incomplete until it is decided). None for a round
    with no due line."""
    times = []
    for reg in due:
        pkg = st.package.get(reg) or {}
        ds = st.decisions.get(reg, [])
        gate = [d for d in ds if d["item"].startswith("audit:")]
        if ds:
            subs = st.subs.get(reg, [])
            prior = latest([s for s in subs if s["at"] <= ds[0]["at"]], "A")
            if prior is None or prior["status"] != "done":
                gate.append(ds[0])
        times += [t for t in [pkg.get("ended_at"), *(d["at"] for d in gate)] if t]
    return max(times, default=None)


def _flagged(
    lines: list[dict],
    st: State,
    plan: dict,
    c_hat: dict,
    confirmed: dict,
    broken_rate: float | None,
    *,
    letters_only: bool = False,
) -> dict:
    """Before its audit (not built yet), the flagged group has a point estimate only:
    pass A's changes × (1 − ĉ)/ĉ per stratum, plus the lines it broke (the rate at which
    pass A changed gold lines whose prefill was right, times the lines reviewed), plus the
    unreviewed lines at the stage-0 rate. None while any part is unknown. ``letters_only``:
    a change counts when its letters differ, at the letters-only stage-0 rate."""
    differs = _differs(letters_only)
    regs = {r["region"] for r in lines}
    changed: dict[str, int] = defaultdict(int)
    reviewed = 0
    for r in lines:
        a = latest(st.subs.get(r["region"], []), "A")
        if a is None:
            continue
        reviewed += 1
        if a["status"] == "done" and differs(a["text"], r["prefill"]):
            changed[_stratum((st.package.get(r["region"]) or {}).get("options"))] += 1
    out = {
        "lines": len(lines),
        "reviewed": reviewed,
        "audited": 0,
        "changed": dict(sorted(changed.items())),
        "found": len(regs & confirmed.keys()),
        "broken_rate": broken_rate,
        "look": None,
        "point": None,
        "bound": None,
    }
    if not lines:
        return {**out, "point": 0.0, "bound": 0}
    point = 0.0
    if reviewed:
        p = (
            None
            if broken_rate is None
            else bound.flagged_point(changed, c_hat, broken_rate * reviewed)
        )
        if p is None:
            return out
        point += p
    if reviewed < len(lines):
        s0 = _stage0(plan, "flagged", letters_only)
        if s0 is None:
            return out
        point += s0["wrong_rate"] * (len(lines) - reviewed)
    out["point"] = round(point, 1)
    return out


def _broken_rate(
    conn: psycopg.Connection, st: State, letters_only: bool = False
) -> float | None:
    """Of the gold lines whose prefill was right and that pass A saved done, the share
    whose save differs from the answer: pass A's rate of breaking a right line.
    ``letters_only``: right and differing by their letters."""
    differs = _differs(letters_only)
    gold = {  # read as saves are: today's fold and the ``՚ի`` rule
        r["region"]: normalize(r["answer"])
        for r in conn.execute(
            "SELECT g.region, g.answer FROM gold g JOIN region r USING (region) "
            "WHERE g.answer IS NOT NULL AND r.book = %s",
            (st.book,),
        )
    }
    right = broken = 0
    for r in st.regions:
        ans = gold.get(r["region"])
        if r["state"] != "live" or ans is None or differs(r["prefill"], ans):
            continue
        a = latest(st.subs.get(r["region"], []), "A")
        if a is None or a["status"] != "done":
            continue
        right += 1
        broken += differs(a["text"], ans)
    return broken / right if right else None


# ------------------------------------------------------------------ the export


def _refuse_public(path: Path, repo: Path | None, what: str) -> None:
    if repo is not None and path.resolve().is_relative_to(repo.resolve()):
        raise ExportError(f"{path} is inside this public repo: {what} never goes in it")


def _refuse_others(out: Path) -> None:
    """``out`` holds only an export's files (it is replaced whole)."""
    if not out.exists():
        return
    others = [
        f.name
        for f in out.iterdir()
        if not (
            f.name in ("certainty.json", TYPOS_FILE)
            or (f.name.startswith("page_") and f.suffix == ".jsonl")
        )
    ]
    if others:
        raise ExportError(f"{out} holds files that aren't an export's: {sorted(others)[:5]}")


def _refuse_reviewed(out: Path) -> None:
    """A machine draft never replaces human text: ``out`` may hold no release or final
    export, and no dry run with a reviewed line or a submission."""
    if not out.exists():
        return
    for f in sorted(out.glob("page_*.jsonl")):
        header, *rows = (json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines())
        kind = (header.get("release") or {}).get("kind")
        human = any(
            r.get("submissions") or (r.get("final") or {}).get("status", "machine") != "machine"
            for r in rows
        )
        if kind not in (None, "draft") or human:
            raise ExportError(
                f"{out} holds human text ({f.name}: release {kind or 'none, a dry run'}): "
                "a machine draft never replaces it"
            )


def _refuse_released_private(private: Path) -> None:
    """A machine draft never overwrites a release's private export: ``private`` may hold
    a draft's or a dry run's, whose files it replaces."""
    head = private / "release.json"
    if not head.exists():
        return
    kind = (json.loads(head.read_text(encoding="utf-8")).get("release") or {}).get("kind")
    if kind not in (None, "draft"):
        raise ExportError(
            f"{private} holds the private export of a {kind}: a machine draft never replaces it"
        )


def _swap_in(staged: Path, out: Path) -> None:
    """Put the staged export in place of ``out``. If the swap fails, the old export is put
    back; the caller removes the staged folder."""
    old = None
    if out.exists():
        old = out.with_name(f".{out.name}.old-{os.getpid()}")
        out.rename(old)
    try:
        staged.rename(out)
    except BaseException:
        if old is not None:
            old.rename(out)
        raise
    if old is not None:
        shutil.rmtree(old)


def _write_jsonl(path: Path, header: dict, rows: list[dict]) -> None:
    lines = [json.dumps(header, ensure_ascii=False)]
    lines += [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _credit_name(c: dict) -> str:
    return " ".join(x for x in (c["first_name"], c["last_name"]) if x)


def export(
    conn: psycopg.Connection,
    out: Path,
    private: Path,
    plan: Path,
    *,
    release: str | None = None,
    final_release: bool = False,
    draft: str | None = None,
    credits: Path | None = None,
    repo: Path | None = None,
    book: str = DEFAULT_BOOK,
) -> dict:
    """Write ``book``'s public export to ``out`` and its private one to ``private``, and, with
    ``release``, record the release and lock its pages; with ``draft``, write the machine
    draft and record it as a draft release of that name, locking no page (module
    docstring). ``plan`` is the audit plan file: its fixed inputs must be the ones
    ``load`` copied into ``config`` (copied now if it didn't), and ``certainty.json`` pins
    its sha256. ``conn`` must be at
    the start of its transaction: the export sets its isolation level. ``repo`` is the
    public checkout, which the private export and the credits list never go into."""
    if draft is not None and (release is not None or final_release or credits is not None):
        raise ExportError(
            "the machine draft (--draft) is a release of its own, with no credits: "
            "not with --release, --final or --credits"
        )
    if final_release and release is None:
        raise ExportError("a final export is a release: name it with --release")
    machine = draft is not None
    name = draft if machine else release
    _refuse_public(private, repo, "the private export")
    if credits is not None:
        _refuse_public(credits, repo, "the credits list")
    if private.resolve() == out.resolve() or private.resolve().is_relative_to(out.resolve()):
        raise ExportError("the private export can't go into the public one")
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    if name is not None:
        # before the snapshot: waits for saves on done claims in flight, and holds new
        # ones until this commits (claims.released_in)
        conn.execute("LOCK TABLE release IN SHARE ROW EXCLUSIVE MODE")
    audit_plan = read_plan(plan, repo)
    pin_plan(conn, audit_plan, book)
    share = audit_share(conn, book)
    if share not in audit_plan["fixed"]["groups"]["consensus"]["rounds"]:
        raise ExportError(f"the database's audit_share {share} is not one of the plan's rounds")
    st = read_state(conn, book)
    if machine:
        st = machine_state(st)
    dev = DEV in (st.config.get("seed"), st.config.get("groups_from"))
    if name is not None:
        if dev:
            raise ExportError("this database was loaded with dev groups or a dev seed: no release")
        if conn.execute("SELECT 1 FROM release WHERE name = %s", (name,)).fetchone():
            raise ExportError(f"release {name!r} already exists")
    if machine:  # under the release lock: no release is recorded meanwhile
        done = conn.execute(
            "SELECT name, kind FROM release WHERE kind <> 'draft' AND book = %s "
            "ORDER BY id LIMIT 1",
            (book,),
        ).fetchone()
        if done is not None:
            raise ExportError(
                f"this database has {done['kind']} {done['name']!r}: the machine draft comes "
                "before any release (a later machine draft is a new review with its own "
                "database)"
            )
    finals = finals_of(st)
    cert = certainty(conn, st, finals, audit_plan, machine=machine)

    locked = (
        []
        if machine
        else sorted(
            r["page"]
            for r in conn.execute(
                "SELECT DISTINCT page FROM claim WHERE book = %s AND state = 'done'", (book,)
            )
        )
    )
    rel = None
    if name is not None:
        if not st.pages:
            raise ExportError(f"no page of {book} is loaded: there is nothing to release")
        kind = "final" if final_release else ("release" if locked else "draft")
        row = conn.execute(
            "INSERT INTO release (name, kind, pages, book) VALUES (%s, %s, %s, %s) RETURNING *",
            (name, kind, locked, book),
        ).fetchone()
        rel = {"name": row["name"], "kind": row["kind"], "at": _iso(row["at"])}

    _refuse_others(out)
    if machine:  # after the release lock: no release is written meanwhile
        _refuse_reviewed(out)
        _refuse_released_private(private)
    out.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=f".{out.name}.", dir=out.parent))
    try:
        by_page: dict[int, list[dict]] = defaultdict(list)
        for r in st.regions:
            by_page[r["page"]].append(r)
        for p in st.pages:
            header = {
                "format": FORMAT,
                "version": VERSION,
                "layout": p["layout"],
                "page": p["page"],
                "page_number": p["page_number"],
                "release": rel,
                "geometry": f"data/regions/page_{p['page']}.json",
                "notes": {"final": FINAL_NOTE, "plants": PLANT_NOTE},
            }
            if dev:
                header["dev"] = True
            rows = [_record(r, st, finals, final_release) for r in by_page[p["page"]]]
            _write_jsonl(staged / f"page_{p['page']}.jsonl", header, rows)
        typo_head = {"format": TYPOS_FORMAT, "version": 1, "release": rel, "note": TYPOS_NOTE}
        if dev:
            typo_head["dev"] = True
        # the machine draft publishes machine text only: no typo list
        places = {} if machine else typos.placed(conn, st.subs, finals)
        typo_rows = typos.public_rows(places, st.regions, finals)
        _write_jsonl(staged / TYPOS_FILE, typo_head, typo_rows)
        cert["release"] = rel
        (staged / "certainty.json").write_text(
            json.dumps(cert, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        # the private export and the credits first: the public folder goes in last
        _private(conn, st, private, rel, final_release, credit_names=not machine)
        people = _contributed(st)
        if credits is not None:
            named = sorted(_credit_name(c) for c in people if c["credit"])
            anon = sum(1 for c in people if not c["credit"])
            body = [f"Credits ({release or 'dry run'})", ""] + [f"- {n}" for n in named]
            body += ["", f"and {anon} anonymous contributor{'s' if anon != 1 else ''}"]
            credits.parent.mkdir(parents=True, exist_ok=True)
            credits.write_text("\n".join(body) + "\n", encoding="utf-8")
        _swap_in(staged, out)
    finally:
        if staged.exists():  # not swapped in: a failure left it
            shutil.rmtree(staged)
    return {
        "pages": len(st.pages),
        "lines": cert["book"]["lines"],
        "counts": cert["counts"],
        "release": rel,
        "locked": locked if rel else [],
        "contributors": len(people),
    }


def _practice_rows(
    conn: psycopg.Connection, line_id: dict, public: dict, book: str | None
) -> list[dict]:
    """One record per practice attempt on ``book``: its saves (each judged or not, right
    or not) and its plants."""
    saves: dict[int, list] = defaultdict(list)
    for s in conn.execute(
        "SELECT s.* FROM practice_save s JOIN practice_attempt a ON a.id = s.attempt "
        "WHERE a.book = %s ORDER BY s.id",
        (book,),
    ):
        saves[s["attempt"]].append(
            {
                "line_id": line_id[s["region"]],
                "text": normalize(s["raw_text"]),
                "raw_text": s["raw_text"],
                "status": s["status"],
                "picked": s["pick"] is not None,
                "judged": s["judged"],
                "correct": s["correct"],
                "at": _iso(s["at"]),
                "seconds": s["seconds"],
            }
        )
    planted: dict[int, list] = defaultdict(list)
    for p in conn.execute(
        "SELECT p.* FROM practice_plant p JOIN practice_attempt a ON a.id = p.attempt "
        "WHERE a.book = %s ORDER BY p.attempt, p.region",
        (book,),
    ):
        planted[p["attempt"]].append(
            {
                "line_id": line_id[p["region"]],
                "type": p["type"],
                "original": p["original"],
                "planted": p["planted"],
                "caught": p["caught"],
            }
        )
    return [
        {
            "attempt": a["id"],
            "contributor": public[a["contributor"]],
            "page": a["page"],
            "try": a["n"],
            "state": a["state"],
            "started_at": _iso(a["started_at"]),
            "ended_at": None if a["ended_at"] is None else _iso(a["ended_at"]),
            "saves": saves[a["id"]],
            "plants": planted[a["id"]],
        }
        for a in conn.execute("SELECT * FROM practice_attempt WHERE book = %s ORDER BY id", (book,))
    ]


def _contributed(st: State) -> list[dict]:
    """Contributors with a submission or a decision in the export."""
    ids = {s["contributor"] for subs in st.subs.values() for s in subs}
    ids |= {d["contributor"] for ds in st.decisions.values() for d in ds}
    return [c for c in st.contributors if c["id"] in ids]


def _private(
    conn: psycopg.Connection,
    st: State,
    private: Path,
    rel: dict | None,
    final_release: bool,
    *,
    credit_names: bool = True,
) -> None:
    private.mkdir(parents=True, exist_ok=True)
    line_id = {r["region"]: r["line_id"] for r in st.regions}
    public = {c["id"]: c["public_id"] for c in st.contributors}
    head = {"format": PRIVATE_FORMAT, "version": 1, "release": rel}
    (private / "release.json").write_text(
        json.dumps(head, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    plant_rows = [
        {
            "region": p["region"],
            "line_id": line_id[p["region"]],
            "page": p["page"],
            "claim": p["claim"],
            "pass": p["pass"],
            "contributor": public[p["contributor"]],
            "source": p["source"],
            "stratum": p["stratum"],
            "type": p["type"],
            "original": p["original"],
            "planted": p["planted"],
            "caught": p["caught"],
            "scored_at": None if p["scored_at"] is None else _iso(p["scored_at"]),
            "state": p["state"],
        }
        for p in conn.execute(
            "SELECT p.*, c.page, c.pass, c.contributor, c.state FROM plant p "
            "JOIN claim c ON c.id = p.claim WHERE c.book = %s ORDER BY p.claim, p.region",
            (st.book,),
        )
    ]
    _write_jsonl(private / "plants.jsonl", {**head, "what": "plants"}, plant_rows)
    audit_rows = [
        {
            "region": r["region"],
            "line_id": line_id[r["region"]],
            "page": r["page"],
            "claim": r["claim"],
            "pass": r["pass"],
            "kind": r["kind"],
            "blank": r["blank"],
            "state": r["state"],
        }
        for r in conn.execute(
            "SELECT cl.region, cl.claim, cl.kind, cl.blank, c.page, c.pass, c.state "
            "FROM claim_line cl "
            "JOIN claim c ON c.id = cl.claim WHERE c.book = %s "
            "AND (cl.kind IN ('audit', 'flagged-audit') OR cl.blank) ORDER BY cl.claim, cl.ord",
            (st.book,),
        )
    ]
    _write_jsonl(
        private / "audit.jsonl", {**head, "what": "audit and blank package lines"}, audit_rows
    )
    groups = private / "groups.jsonl"
    if final_release:  # published with the final release
        groups.unlink(missing_ok=True)
    else:
        _write_jsonl(
            groups,
            {**head, "what": "each line's group"},
            [
                {"region": r["region"], "line_id": r["line_id"], "group": r["grp"]}
                for r in st.regions
            ],
        )
    gold_rows = [
        {
            "region": g["region"],
            "line_id": line_id[g["region"]],
            "answer": g["answer"],
            "source": g["source"],
        }
        for g in conn.execute(
            "SELECT g.region, g.answer, g.source FROM gold g JOIN region r USING (region) "
            "WHERE r.book = %s ORDER BY g.region",
            (st.book,),
        )
    ]
    _write_jsonl(private / "gold.jsonl", {**head, "what": "gold answers"}, gold_rows)
    alert_rows = [
        {
            "id": a["id"],
            "kind": a["kind"],
            "contributor": None if a["contributor"] is None else public[a["contributor"]],
            "page": a["page"],
            "detail": a["detail"],
            "at": _iso(a["at"]),
        }
        # every alert names its book (a failed practice set's: the set's)
        for a in conn.execute("SELECT * FROM alert WHERE book = %s ORDER BY id", (st.book,))
    ]
    _write_jsonl(private / "alerts.jsonl", {**head, "what": "alerts"}, alert_rows)
    key_rows = [
        {
            "region": k["region"],
            "line_id": line_id[k["region"]],
            "page": k["page"],
            "answer": k["answer"],
            "raw": k["raw"],
            "source": k["source"],
            "verified": k["verified"],
        }
        for k in conn.execute(
            "SELECT * FROM practice_key WHERE book = %s ORDER BY page, region", (st.book,)
        )
    ]
    _write_jsonl(private / "practice_keys.jsonl", {**head, "what": "practice keys"}, key_rows)
    _write_jsonl(
        private / "practice.jsonl",
        {**head, "what": "practice attempts, for internal analysis only"},
        _practice_rows(conn, line_id, public, st.book),
    )
    _write_jsonl(
        private / "typo_marks.jsonl",
        {**head, "what": "typo marks on saves, and the maintainer's verdicts"},
        typos.private_rows(conn, line_id, public, _iso),
    )
    _write_jsonl(
        private / "requeue.jsonl",
        {**head, "what": "claims requeued after a failed provisional check (labeler.requeue)"},
        [
            {
                "id": q["id"],
                "claim": q["claim"],
                "page": q["page"],
                "pass": q["pass"],
                "contributor": public[q["contributor"]],
                "alert": q["alert"],
                "admin": public[q["admin"]],
                "note": q["note"],
                "at": _iso(q["at"]),
            }
            for q in conn.execute(
                "SELECT q.*, c.page, c.pass, c.contributor FROM requeue q "
                "JOIN claim c ON c.id = q.claim WHERE c.book = %s ORDER BY q.id",
                (st.book,),
            )
        ],
    )
    _write_jsonl(
        private / "requeued_saves.jsonl",
        {
            **head,
            "what": "the saves of the claims requeued, as saved (a missed plant kept: "
            "plants.jsonl has it); in no public file, and no line's text",
        },
        [
            {
                "region": s["region"],
                "line_id": line_id[s["region"]],
                "page": s["page"],
                "claim": s["claim"],
                "pass": s["pass"],
                "contributor": public[s["contributor"]],
                "text": normalize(s["raw_text"]),
                "raw_text": s["raw_text"],
                "status": s["status"],
                "at": _iso(s["at"]),
                "seconds": s["seconds"],
            }
            for s in conn.execute(
                "SELECT s.*, c.page FROM submission s JOIN claim c ON c.id = s.claim "
                "WHERE c.state = 'requeued' AND c.book = %s ORDER BY s.id",
                (st.book,),
            )
        ],
    )
    _write_jsonl(
        private / AGREEMENTS_FILE,
        {
            **head,
            "what": "contributor agreement acceptances",
            "note": AGREEMENTS_NOTE,
            "work_before_acceptance": _work_before_acceptance(conn, public, st.book),
        },
        _agreement_rows(conn, st, credit_names=credit_names),
    )
    if not credit_names:  # the machine draft names nobody
        (private / "contributors.json").unlink(missing_ok=True)
        return
    names = {c["public_id"]: (_credit_name(c) if c["credit"] else None) for c in st.contributors}
    (private / "contributors.json").write_text(
        json.dumps({**head, "credit_names": names}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )


def _agreement_rows(conn: psycopg.Connection, st: State, *, credit_names: bool) -> list[dict]:
    """One record per acceptance (``agreement_acceptance``), in the order they were made.
    Names only where ``contributors.json`` carries them: credited contributors, and none
    in the machine draft."""
    who = {c["id"]: c for c in st.contributors}
    rows = []
    for a in conn.execute(
        "SELECT contributor, version, agreed_at FROM agreement_acceptance "
        "ORDER BY agreed_at, contributor, version"
    ):
        c = who[a["contributor"]]
        named = credit_names and c["credit"]
        rows.append(
            {
                "contributor": c["public_id"],
                "first_name": c["first_name"] if named else None,
                "last_name": c["last_name"] if named else None,
                "version": a["version"],
                "agreed_at": _iso(a["agreed_at"]),
            }
        )
    return rows


def _work_before_acceptance(
    conn: psycopg.Connection, public: dict, book: str | None
) -> list[dict]:
    """Each contributor whose saves, decisions or reports on ``book``'s real pages (any
    claim) include
    some made before their first acceptance of any version, or who has none on record:
    how many of each, the first and last, and when they first accepted (null: never). A
    flag for the maintainer, not a refusal: R0's work began before the agreement step
    (maintainer, 2026-12-15). These three are the work whose text can reach the export
    (a report's through a decision). Left out: practice saves (internal analysis only),
    known-item answers (a check on a gold line, never a decision or a line's text), and
    typo marks and verdicts (a mark belongs to its save, counted here; a misread verdict's
    correction is a decision, counted here)."""
    return [
        {
            "contributor": public[r["contributor"]],
            "saves": r["saves"],
            "decisions": r["decisions"],
            "reports": r["reports"],
            "first": _iso(r["first"]),
            "last": _iso(r["last"]),
            "accepted_at": None if r["accepted_at"] is None else _iso(r["accepted_at"]),
        }
        for r in conn.execute(
            """WITH work AS (SELECT s.contributor, s.at, 'save' AS kind FROM submission s
                               JOIN claim c ON c.id = s.claim WHERE c.book = %(book)s
                             UNION ALL SELECT d.contributor, d.at, 'decision' FROM decision d
                               JOIN region r USING (region) WHERE r.book = %(book)s
                             UNION ALL SELECT p.contributor, p.at, 'report' FROM report p
                               JOIN region r USING (region) WHERE r.book = %(book)s),
                    accepted AS (SELECT contributor, min(agreed_at) AS at
                                 FROM agreement_acceptance GROUP BY contributor)
               SELECT w.contributor,
                      count(*) FILTER (WHERE w.kind = 'save') AS saves,
                      count(*) FILTER (WHERE w.kind = 'decision') AS decisions,
                      count(*) FILTER (WHERE w.kind = 'report') AS reports,
                      min(w.at) AS first, max(w.at) AS last, a.at AS accepted_at
               FROM work w LEFT JOIN accepted a USING (contributor)
               WHERE a.at IS NULL OR w.at < a.at
               GROUP BY w.contributor, a.at
               ORDER BY w.contributor""",
            {"book": book},
        )
    ]
