"""Claims, packages and saves (docs/phase_12_hosted_labeler.md, "Claims" and "The
labeling screen"). Every function runs inside the caller's transaction (``conn``).

**The save race.** A save names the region the page was shown, never a line id. In one
transaction it locks that region's row (``FOR SHARE``) and the claim's row (``FOR
UPDATE``), checks both, and inserts. Retiring a region (a bad-crop fix) locks the region
row ``FOR UPDATE``; releasing a claim, or lapsing it, locks the claim row. So a save and
a retire (or a release) are serialized: either the save commits first and its line stays
on the old region, where the doc wants it ("Lines and pages"), or the save waits, sees
the region retired or the claim gone, and is refused (409). There is no window between
the check and the write.

**Packages** ("Progressive review"): a pass-A claim's package is its page's flagged lines
and its audit lines (consensus lines whose *u* is below the round's share), a few shown
blank (*u* for blank below ``blank_rate``). Every other package line shows its readings
on the pick screen (``readings``: the options, shuffled, under opaque keys), and carries a
plant with probability ``plant_rate`` (``plant_rate_single`` on a line with one option),
drawn when the claim is made and put in the part every option shares. A line's kind,
blank draw, readings' sources and plant never leave the server; the end-of-page reveal
shows only the plants, once the page is done.

**Saves are read folded again** (``saved_text``): from their raw text with today's
rules, never from the stored ``text``, so a change to the fold (chapter numerals,
maintainer 2026-12-06) reaches saves made before it without rewriting them.
"""

from __future__ import annotations

import json
import logging
import random
import uuid
from collections.abc import Mapping
from datetime import timedelta

import psycopg
from grabar_shared import text as tx
from grabar_shared import catalogue
from grabar_shared import ids
from grabar_shared.ids import DEFAULT_BOOK

from . import plants
from . import readings as rd
from . import typos as ty
from .config import LEASE
from .errors import Conflict, Forbidden, Invalid, NotFound

log = logging.getLogger("labeler")
_RNG = random.SystemRandom()

PASS_A, PASS_B = "A", "B"
STATUSES = ("done", "illegible", "bad-crop", "invalid")


def saved_text(s: dict) -> str:
    """A save's (or a decision's, or a report's) text as read: its raw text folded
    again with today's rules (``grabar_shared.text.normalize``), so a save made before a
    rule changed reads like one made after. The stored ``text`` is what the rules gave
    when it was saved; it is never rewritten."""
    return tx.normalize(s["raw_text"])


def machine(prefill: str | None) -> str | None:
    """The machine text as read: folded again with today's rules (it is stored folded
    at ``load``, and ``labeler.cli refold`` folds it again after a fold change)."""
    return None if prefill is None else tx.normalize(prefill)


def lapse_expired(conn: psycopg.Connection) -> None:
    """Mark active claims whose lease has run out as lapsed."""
    conn.execute(
        "UPDATE claim SET state = 'lapsed', ended_at = now() "
        "WHERE state = 'active' AND lease_until < now()"
    )


def _active(conn: psycopg.Connection, me: dict) -> dict | None:
    return conn.execute(
        "SELECT * FROM claim WHERE contributor = %s AND state = 'active'", (me["id"],)
    ).fetchone()


def current(conn: psycopg.Connection, me: dict) -> tuple[dict | None, str | None]:
    """(my active claim or None, a notice). The notice says when my last claim lapsed
    and someone else has since claimed the page ("Taken over")."""
    lapse_expired(conn)
    mine = _active(conn, me)
    if mine:
        return mine, None
    last = conn.execute(
        "SELECT * FROM claim WHERE contributor = %s ORDER BY id DESC LIMIT 1", (me["id"],)
    ).fetchone()
    if last and last["state"] == "lapsed" and _taken_since(conn, last):
        return None, (
            f"page {last['page']} was released when its week ran out and is "
            "being labeled by someone else"
        )
    return None, None


def _taken_since(conn: psycopg.Connection, c: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM claim WHERE book = %s AND page = %s AND pass = %s AND id > %s",
            (c["book"], c["page"], c["pass"], c["id"]),
        ).fetchone()
        is not None
    )


def config(conn: psycopg.Connection) -> dict:
    """The settings fixed at seeding (``config`` table)."""
    return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM config")}


def config_key(book: str, key: str) -> str:
    """``key``'s name in ``config`` for ``book``: the Տօնացոյց's as it always was, another
    book's after its name (``chashots:seed``). ``labeler.export.BOOK_KEYS`` lists the keys
    each book has its own of."""
    return key if book == DEFAULT_BOOK else f"{book}:{key}"


def audit_share(conn: psycopg.Connection, book: str = DEFAULT_BOOK) -> float:
    """``book``'s audit share: a consensus line is an audit line of the round while its *u*
    is below it. The Տօնացոյց's is the schema's ``audit_share``; another book's is its
    own, written at its first load from its plan's round 1 (``labeler.cli.record_plan``),
    or copied from the Տօնացոյց's when its first page loads without a plan (a dev load,
    ``labeler.cli.load_page``), so the books' rounds move apart
    (docs/backlog/second_book.md, "Config and plan per book")."""
    row = conn.execute(
        "SELECT value FROM config WHERE key = %s", (config_key(book, "audit_share"),)
    ).fetchone()
    if row is None:
        raise NotFound(f"{book} has no audit share: load it with its audit plan")
    return row["value"]


def claim(
    conn: psycopg.Connection,
    me: dict,
    page: int | None = None,
    lease: timedelta = LEASE,
    rng: random.Random | None = None,
    book: str | None = None,
) -> dict:
    """Claim ``page`` of ``book`` (default: my chosen book, ``book_named``), or the next
    free page of my chosen book, for pass A; my active claim if I already hold that page,
    or if I name no page. One page at a time per person, across books. Returning to my own lapsed or
    released page that nobody has claimed since resumes my claim, lines and all;
    otherwise a claim starts fresh from the prefill. A page named is refused unless my
    page search would show it ``free`` (``page_state``), with the reason ``refusal``
    gives for its state: a page with a check drawn for me is refused as ``done``, as it
    looks while its pass A is done, so a requeue that frees it never shows a decider
    their check was on it; an admin is told every reason, a check included. My
    contributor row is locked first (``lock_person``), so a claim never runs beside my
    pick screen's next item, which draws a check only off the pages I have claimed
    (``known.draw``)."""
    lock_person(conn, me)
    lapse_expired(conn)
    held = held_claim(conn, me, page, book)
    if held:  # renewed only while its book is served to me (``serves``)
        return _renew(conn, held["id"], lease, serves(conn, me, held["book"]))
    mine = _active(conn, me)
    if mine:
        raise Conflict(f"finish or release page {mine['page']} first")
    book = book_named(conn, me, book)
    if page is None:
        page = _next_free(conn, me, book)
    else:
        if not conn.execute(
            "SELECT 1 FROM page WHERE book = %s AND page = %s FOR UPDATE", (book, page)
        ).fetchone():
            raise NotFound(f"no page {page}")
        flags = conn.execute(
            f"SELECT {PAGE_FLAGS} FROM page p WHERE p.book = %(book)s AND p.page = %(page)s",
            {"book": book, "page": page, "pass": PASS_A, "me": me["id"],
             "share": audit_share(conn, book)},
        ).fetchone()
        state, why = page_state(flags, is_admin(me))
        if state != "free":
            raise Conflict(refusal(page, state, why, is_admin(me)))
    last = conn.execute(
        "SELECT * FROM claim WHERE book = %s AND page = %s AND pass = %s ORDER BY id DESC LIMIT 1",
        (book, page, PASS_A),
    ).fetchone()
    # nobody has claimed it since: resume (never a requeued claim, refused above)
    if last and last["contributor"] == me["id"] and last["state"] in ("released", "lapsed"):
        conn.execute(
            "UPDATE claim SET state = 'active', ended_at = NULL WHERE id = %s", (last["id"],)
        )
        refresh_package(conn, last["id"])
        return _renew(conn, last["id"], lease)
    try:
        new = conn.execute(
            "INSERT INTO claim (book, page, pass, contributor, lease_until) "
            "VALUES (%s, %s, %s, %s, now() + %s) RETURNING *",
            (book, page, PASS_A, me["id"], lease),
        ).fetchone()
    except psycopg.errors.UniqueViolation:  # my own claim from another tab, at the same time
        raise Conflict("you already hold a page: reload") from None
    build_package(conn, new["id"], book, page, rng or _RNG)
    return new


# ------------------------------------------------------------------ the book

# Serving by book (docs/backlog/second_book.md, step 3): a contributor works on one book at
# a time, their chosen one (``contributor.book``, set by ``choose``). A request that names
# a page names its book too; one that doesn't is about the chosen book, so a screen that
# names none (the Տօնացոյց-only screen, or one cached from before) works as it did.


def served_books(conn: psycopg.Connection, admin: bool = False) -> list[str]:
    """The books I may choose: those with a page loaded whose registry status serves them
    (``catalogue.shown``: ``live``, and for an ``admin`` ``loaded`` too;
    docs/backlog/book_catalogue.md, decision 5 and BA-11), the Տօնացոյց first, then in the
    registry's order. A book with no page, or that the registry doesn't name, is never
    offered, to admins either (``unregistered_books``)."""
    loaded = {r["book"] for r in conn.execute("SELECT DISTINCT book FROM page")}
    shown = catalogue.shown(admin)
    books = [b.id for b in catalogue.books().values() if b.id in loaded and b.status in shown]
    return sorted(books, key=lambda b: b != DEFAULT_BOOK)


def unregistered_books(conn: psycopg.Connection) -> list[str]:
    """The books with pages in the database that the registry doesn't name: served to no
    one, and named on the admin page with a warning (BA-11)."""
    registered = catalogue.books()
    return [r["book"] for r in conn.execute("SELECT DISTINCT book FROM page ORDER BY book")
            if r["book"] not in registered]


def is_admin(me: dict) -> bool:
    return me.get("role") == "admin"


def serves(conn: psycopg.Connection, me: dict, book: str) -> bool:
    """Whether ``book`` is served to me (``served_books``)."""
    return book in served_books(conn, is_admin(me))


def held_claim(
    conn: psycopg.Connection, me: dict, page: int | None = None, book: str | None = None
) -> dict | None:
    """My active claim, when a claim request asks for it: one naming no page, or naming
    its page and book (no book: my chosen one). It is mine whether or not its book is
    still served to me: a book out of ``live`` hands out no new page, but the page I
    hold stays mine until its lease runs out, so no typing is lost (BA-11)."""
    mine = _active(conn, me)
    if mine is None or page is None:
        return mine
    named = chosen_book(conn, me) if book is None else book
    return mine if (named, page) == (mine["book"], mine["page"]) else None


def chosen_book(conn: psycopg.Connection, me: dict) -> str:
    """The book I work on: the one I chose while it is served to me, else the first served
    (the Տօնացոյց while it is loaded)."""
    books = served_books(conn, is_admin(me))
    if me.get("book") in books:
        return me["book"]
    return books[0] if books else DEFAULT_BOOK


def book_named(conn: psycopg.Connection, me: dict, book: str | None) -> str:
    """The book a request names, which must be served to me; my chosen one if it names
    none."""
    if book is None:
        return chosen_book(conn, me)
    if book not in served_books(conn, is_admin(me)):
        raise NotFound(f"no book {book!r} is served to you")
    return book


def pause_unserved_practice(conn: psycopg.Connection, me: dict) -> None:
    """My open practice page on a book no longer served to me pauses (BA-11): its
    attempt is ``paused``, kept as it was (its lines, plants and saves), the same try, and
    its set stays open, never failed. It takes no saves until I pick it up again from the
    book's practice card once the book is served to me again (``practice.start``). So it
    holds up neither my choice of another book nor my practice there (one open practice
    page in all, ``practice_attempt_one_active``; one paused per book)."""
    conn.execute(
        "UPDATE practice_attempt SET state = 'paused' "
        "WHERE contributor = %s AND state = 'active' AND NOT (book = ANY(%s))",
        (me["id"], served_books(conn, is_admin(me))),
    )


def choose(conn: psycopg.Connection, me: dict, book: str) -> str:
    """Choose the book I work on (home's book picker). Refused while I hold a page of
    another book, or have a practice page of another book open: one page at a time,
    across books (trust and practice are per book: ``labeler.practice``)."""
    book = book_named(conn, me, book)
    lapse_expired(conn)
    mine = _active(conn, me)
    if mine and mine["book"] != book:
        raise Conflict(f"finish or release page {mine['page']} first")
    pause_unserved_practice(conn, me)
    if conn.execute(
        "SELECT 1 FROM practice_attempt WHERE contributor = %s AND state = 'active' "
        "AND book <> %s",
        (me["id"], book),
    ).fetchone():
        raise Conflict("finish the practice page you have open first")
    conn.execute("UPDATE contributor SET book = %s WHERE id = %s", (book, me["id"]))
    me["book"] = book
    return book


# what a package line is built from
_LINE = "SELECT region, ord, grp, u_audit, u_blank, u_engine, readings, capital, prefill"


def build_package(
    conn: psycopg.Connection, claim_id: int, book: str, page: int, rng: random.Random
) -> None:
    """A new pass-A claim's package (module docstring): the page's flagged lines and its
    audit lines, some blank, the rest with their options and plants."""
    cfg = config(conn)
    share = audit_share(conn, book)
    rows = conn.execute(
        _LINE + " FROM region WHERE book = %s AND page = %s AND state = 'live' ORDER BY ord",
        (book, page),
    ).fetchall()
    for r in rows:
        if r["grp"] == "flagged":
            kind = "flagged"
        elif r["u_audit"] is not None and r["u_audit"] < share:
            kind = "audit"
        else:
            continue
        blank = r["u_blank"] is not None and r["u_blank"] < cfg["blank_rate"]
        _add_line(conn, claim_id, r, kind, blank, rng, cfg)


def _add_line(
    conn: psycopg.Connection,
    claim_id: int,
    r: dict,
    kind: str,
    blank: bool,
    rng: random.Random,
    cfg: dict | None = None,
) -> None:
    """One package line: its options (none if blank), with a plant drawn at the
    stratum's rate when ``cfg`` is given, then shuffled under opaque keys."""
    opts = [] if blank else rd.compose(r["readings"], r["prefill"], r["u_engine"], r["capital"])
    texts = [t for t, _ in opts]
    stratum = "single" if len(texts) == 1 else "multi"
    plant = at = None
    if texts and cfg is not None:
        rate = cfg["plant_rate_single"] if stratum == "single" else cfg["plant_rate"]
        if rng.random() < rate:
            drawn = plants.draw_shared(texts, rng)
            if drawn is None:  # no place in the shared part: logged, counted per stratum
                conn.execute(
                    "INSERT INTO plant_skip (claim, region, stratum) VALUES (%s, %s, %s)",
                    (claim_id, r["region"], stratum),
                )
                log.info(json.dumps({"plant_skip": r["region"], "stratum": stratum}))
            else:
                plant, at = drawn
                texts = [plants.apply_at(plant, t, i) for t, i in zip(texts, at)]
    shown = [{"key": rd.key(rng), "text": t, "src": s} for t, (_, s) in zip(texts, opts)]
    pos = {o["key"]: i for o, i in zip(shown, at or [])}
    rng.shuffle(shown)
    conn.execute(
        "INSERT INTO claim_line (claim, region, ord, kind, options, blank) "
        "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (claim_id, r["region"], r["ord"], kind, json.dumps(shown), blank),
    )
    if plant is not None:
        conn.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted) "
            "VALUES (%s, %s, 'rate', %s, %s, %s, %s, %s)",
            (
                claim_id,
                r["region"],
                stratum,
                plant.type,
                json.dumps(pos),
                plant.original,
                plant.planted,
            ),
        )


def refresh_package(conn: psycopg.Connection, claim_id: int) -> None:
    """On a resume or a reopen (an active claim, or my done page reopened to correct): a
    package line whose region was retired meanwhile (a bad-crop fix) drops out, its saves
    kept, and the live end of its chain of successors comes in as the same kind and blank
    draw, showing its own readings and with no plant. Lines that were never in the
    package stay out."""
    gone = conn.execute(
        "SELECT cl.kind, cl.blank, r.successor FROM claim_line cl JOIN region r USING (region) "
        "WHERE cl.claim = %s AND r.state <> 'live'",
        (claim_id,),
    ).fetchall()
    if not gone:
        return
    conn.execute(
        "DELETE FROM claim_line cl USING region r WHERE cl.claim = %s AND r.region = cl.region "
        "AND r.state <> 'live'",
        (claim_id,),
    )  # a plant on it stays, unscored
    for g in gone:
        s, seen = None, set()
        nxt = g["successor"]
        while nxt is not None and nxt not in seen:  # a line fixed twice: follow the chain
            seen.add(nxt)
            s = conn.execute(
                _LINE + ", state, successor FROM region WHERE region = %s", (nxt,)
            ).fetchone()
            nxt = s["successor"] if s is not None and s["state"] != "live" else None
        if s is not None and s["state"] == "live":
            _add_line(conn, claim_id, s, g["kind"], g["blank"], _RNG)


def _renew(conn: psycopg.Connection, claim_id: int, lease: timedelta, renew: bool = True) -> dict:
    """Any activity renews an active claim's lease ("Claims"), unless ``renew`` is false:
    a page of a book no longer served to me is kept until its lease runs out, never
    renewed (docs/backlog/book_catalogue.md, BA-11)."""
    return conn.execute(
        "UPDATE claim SET last_active_at = now(), "
        "lease_until = CASE WHEN %s THEN now() + %s ELSE lease_until END "
        "WHERE id = %s RETURNING *",
        (renew, lease, claim_id),
    ).fetchone()


def _held(conn: psycopg.Connection, book: str, page: int) -> str | None:
    """The state of the page's pass-A claim that holds it (active or done), if any."""
    row = conn.execute(
        "SELECT state FROM claim WHERE book = %s AND page = %s AND pass = %s "
        "AND state IN ('active', 'done')",
        (book, page, PASS_A),
    ).fetchone()
    return row["state"] if row else None


# A page with a check drawn for me, a known-answer item or a grown check ("R1 design",
# Parts 1b and 3; orchestrator, 2026-12-11): its line was shown to me with its answer
# among the readings, or its answer is a save on the page, so the page is never mine to
# review, in any pass. A condition on ``page p`` with the parameter ``me``. A check is
# drawn only on a page whose pass A is done (``known.draw``, ``grown.draw``), but a
# requeue (``labeler.requeue``) frees such a page for pass A again, so both the next free
# page and a claim by number check it; pass B's serving must use it when it is built.
CHECKED_PAGE = """(EXISTS (SELECT 1 FROM known_item k JOIN region kr ON kr.region = k.region
                          WHERE kr.book = p.book AND kr.page = p.page
                            AND k.contributor = %(me)s)
                  OR EXISTS (SELECT 1 FROM grown_item k JOIN region kr ON kr.region = k.region
                             WHERE kr.book = p.book AND kr.page = p.page
                               AND k.contributor = %(me)s))"""

# A page a release has published (``release.pages``; "R1 design", Part 3): its final
# texts are public in the export, the answers of the checks on it among them, so no
# check, planted or grown, is drawn or served there. A condition on ``region r``. A draft
# locks no page (its ``pages`` are empty).
RELEASED = """EXISTS (SELECT 1 FROM release rl WHERE rl.book = r.book AND r.page = ANY(rl.pages))"""


def gate_on(conn: psycopg.Connection, me: dict, book: str) -> None:
    """Work on a page of ``book`` (a save on a claim, a report) is gated by my trust on that
    book (``labeler.practice.gate``), not by my chosen book's: a claim keeps to its book
    whichever book I have chosen since. A decision or a known-answer item goes through
    ``labeler.practice.gate_decide`` instead (``trained`` on the item's book)."""
    from . import practice  # it imports this module

    practice.gate(practice.on_book(conn, me, book))


def lock_person(conn: psycopg.Connection, me: dict) -> None:
    """Lock my contributor row for the transaction (``FOR NO KEY UPDATE``, which a save's
    foreign key doesn't wait for): a claim, the pick screen's next item and a decision
    each take it first, so they run one at a time per person, always in that order."""
    conn.execute("SELECT 1 FROM contributor WHERE id = %s FOR NO KEY UPDATE", (me["id"],))


def _next_free(conn: psycopg.Connection, me: dict, book: str) -> int:
    """The next free page of ``book``, locked (never a practice page, nor one with a
    check drawn for me: ``CHECKED_PAGE``, nor one I released or that was requeued from me:
    ``labeler.requeue``). ``SKIP LOCKED`` passes over pages
    others are claiming right now; a page whose claim committed after this query's snapshot
    is locked but held, so it is skipped too and the next one tried."""
    skip_books: list[str] = []
    skip_pages: list[int] = []
    while True:
        row = conn.execute(
            f"""SELECT p.book, p.page FROM page p
               WHERE p.book = %(book)s AND NOT EXISTS (SELECT 1 FROM claim c WHERE c.book = p.book AND c.page = p.page
                                 AND c.pass = %(pass)s AND c.state IN ('active', 'done'))
                 AND NOT EXISTS (SELECT 1 FROM claim c WHERE c.book = p.book AND c.page = p.page
                                 AND c.pass = %(pass)s AND c.state IN ('released', 'requeued')
                                 AND c.contributor = %(me)s)
                 AND NOT EXISTS (SELECT 1 FROM unnest(%(skip_books)s::text[], %(skip_pages)s::int[])
                                 AS s(book, page) WHERE s.book = p.book AND s.page = p.page)
                 AND NOT EXISTS (SELECT 1 FROM practice_page pp
                                 WHERE pp.book = p.book AND pp.page = p.page)
                 AND NOT {CHECKED_PAGE}
                 AND NOT EXISTS (SELECT 1 FROM gold g JOIN region r USING (region)
                                 WHERE r.book = p.book AND r.page = p.page AND g.answer IS NULL)
                 AND EXISTS (SELECT 1 FROM region r WHERE r.book = p.book AND r.page = p.page
                             AND r.state = 'live'
                             AND (r.grp = 'flagged' OR r.u_audit < %(share)s))
               ORDER BY p.requeued_at DESC NULLS LAST, p.priority DESC, p.page, p.book
               LIMIT 1 FOR UPDATE SKIP LOCKED""",
            {
                "book": book,
                "pass": PASS_A,
                "me": me["id"],
                "skip_books": skip_books,
                "skip_pages": skip_pages,
                "share": audit_share(conn, book),
            },
        ).fetchone()
        if row is None:
            raise NotFound("no free page")
        if _held(conn, row["book"], row["page"]) is None:
            return row["page"]
        skip_books.append(row["book"])
        skip_pages.append(row["page"])


def own(conn: psycopg.Connection, me: dict, claim_id: int, for_update: bool = False) -> dict:
    """My claim ``claim_id`` (locked if ``for_update``); NotFound or Forbidden."""
    sql = (
        "SELECT * FROM claim WHERE id = %s FOR UPDATE"
        if for_update
        else ("SELECT * FROM claim WHERE id = %s")
    )
    c = conn.execute(sql, (claim_id,)).fetchone()
    if c is None:
        raise NotFound(f"no claim {claim_id}")
    if c["contributor"] != me["id"]:
        raise Forbidden("not your claim")
    return c


def package(conn: psycopg.Connection, me: dict, claim_id: int, lease: timedelta = LEASE) -> dict:
    """What the labeling screen shows for a claim: the page, and its lines in reading
    order. Package lines carry this claim's options (``[{key, text, marks}]``, in the
    shuffled order shown, each marked where it differs from the others; none for a line
    typed in the box) and its latest save; the others show their text in grey. A line's
    kind (flagged, audit) and its options' sources never leave the server. Opening an
    active claim renews its lease."""
    lapse_expired(conn)
    c = own(conn, me, claim_id)
    if c["state"] in ("active", "done"):
        refresh_package(conn, claim_id)
    if c["state"] == "active":
        c = _renew(conn, claim_id, lease, serves(conn, me, c["book"]))
    p = conn.execute(
        "SELECT * FROM page WHERE book = %s AND page = %s", (c["book"], c["page"])
    ).fetchone()
    rows = conn.execute(
        """SELECT r.region, r.line_id, r.ord, r.boundary, r.bbox, r.prefill AS machine,
                  cl.region IS NOT NULL AS in_package, cl.options,
                  s.id AS sub_id, s.client_id, s.raw_text, s.status, s.at, s.pick,
                  pl.at AS plant_at, pl.original AS plant_original, pl.planted
           FROM region r
           LEFT JOIN claim_line cl ON cl.claim = %(c)s AND cl.region = r.region
           LEFT JOIN plant pl ON pl.claim = %(c)s AND pl.region = r.region
           LEFT JOIN LATERAL (SELECT * FROM submission s WHERE s.claim = %(c)s
                              AND s.region = r.region ORDER BY s.id DESC LIMIT 1) s ON true
           WHERE r.book = %(book)s AND r.page = %(page)s AND r.state = 'live'
           ORDER BY r.ord""",
        {"c": claim_id, "book": c["book"], "page": c["page"]},
    ).fetchall()
    marks = ty.views(conn, {r["sub_id"]: r["raw_text"] for r in rows if r["sub_id"] is not None})
    lines = []
    for r in rows:
        line = {
            "region": r["region"],
            "line_id": r["line_id"],
            "order": r["ord"],
            "boundary": r["boundary"],
            "bbox": r["bbox"],
            "in_package": r["in_package"],
        }
        if r["in_package"]:
            line["options"] = shown_options(r["options"], r)
            line["saved"] = (
                None
                if r["client_id"] is None
                else {
                    "client_id": str(r["client_id"]),
                    "text": saved_text(r),
                    "status": r["status"],
                    "pick": r["pick"],
                    "at": r["at"].isoformat(),
                    "typos": marks[r["sub_id"]],
                }
            )
        else:
            line["text"] = machine(r["machine"])
        lines.append(line)
    return {
        "claim": summary(c),
        "page": {
            "book": p["book"],
            "page": p["page"],
            "page_number": p["page_number"],
            "width": p["width"],
            "height": p["height"],
            "section_titles": p["section_titles"],
        },
        "lines": lines,
    }


def shown_options(options: list[dict], plant: dict | None = None) -> list[dict]:
    """Options as the browser gets them: key, text and marks, never the source. With the
    line's ``plant`` (``plant_at``, ``plant_original``, ``planted``), the marks are those
    of the options as read, so a plant never moves one."""
    texts = [o["text"] for o in options]
    if plant is not None and plant.get("plant_at"):
        pos = [plant["plant_at"][o["key"]] for o in options]
        marks = rd.planted_marks(texts, pos, plant["plant_original"], plant["planted"])
    else:
        marks = rd.marks(texts)
    return [{"key": o["key"], "text": o["text"], "marks": m} for o, m in zip(options, marks)]


def summary(c: dict) -> dict:
    return {
        "id": c["id"],
        "book": c["book"],
        "page": c["page"],
        "pass": c["pass"],
        "state": c["state"],
        "lease_until": c["lease_until"].isoformat(),
    }


def release(conn: psycopg.Connection, me: dict, claim_id: int) -> dict:
    """Can't Finish: the page goes back to the front of its queue, and isn't served
    again automatically to me."""
    c = own(conn, me, claim_id, for_update=True)
    if c["state"] != "active":
        raise Conflict(f"claim {claim_id} is {c['state']}")
    c = conn.execute(
        "UPDATE claim SET state = 'released', ended_at = now(), releases = releases + 1 "
        "WHERE id = %s RETURNING *",
        (claim_id,),
    ).fetchone()
    conn.execute(
        "UPDATE page SET requeued_at = now() WHERE book = %s AND page = %s", (c["book"], c["page"])
    )
    # every release counts, the same person's too (a resume reuses the claim row)
    n = conn.execute(
        "SELECT sum(releases) AS n FROM claim WHERE book = %s AND page = %s AND pass = %s",
        (c["book"], c["page"], c["pass"]),
    ).fetchone()["n"]
    if n >= 2:
        alert(
            conn, "page released twice", me["id"], c["book"], c["page"],
            {"pass": c["pass"], "releases": n},
        )
    return summary(c)


def alert(
    conn: psycopg.Connection,
    kind: str,
    contributor: int | None,
    book: str,
    page: int | None,
    detail: dict,
) -> None:
    """An alert to the maintainer ("Contributors"): a row, and a log line with the ids,
    ``detail`` and a ``summary``, one sentence saying what happened (``alert_summary``),
    which the log-based alert policy puts in its email's subject
    (``deploy/alert_log_policy.json``). The person is named by first name and id, never
    an email (maintainer, 2026-12-08); the labeler stores no email. ``book``: the page's
    book, or with no page the one the alert is about (a failed practice set's)."""
    conn.execute(
        "INSERT INTO alert (kind, contributor, book, page, detail) VALUES (%s, %s, %s, %s, %s)",
        (kind, contributor, book, page, json.dumps(detail)),
    )
    names = conn.execute(
        """SELECT (SELECT first_name FROM contributor WHERE id = %(c)s) AS first_name,
                  (SELECT page_number FROM page WHERE book = %(b)s AND page = %(p)s)
                    AS page_number,
                  (SELECT line_id FROM region WHERE region = %(r)s) AS line_id""",
        {"c": contributor, "b": book, "p": page, "r": detail.get("region")},
    ).fetchone()
    summary = alert_summary(
        kind, contributor, names["first_name"], page, names["page_number"], detail,
        line_id=names["line_id"],
    )
    log.warning(
        json.dumps(
            {"alert": kind, "summary": summary, "contributor": contributor, "page": page, **detail}
        )
    )


NAME_CHARS = 24  # a first name in a summary, at most: the subject stays well under 255 bytes


def alert_summary(
    kind: str,
    contributor: int | None,
    first_name: str | None,
    page: int | None,
    page_number: str | None,
    detail: dict,
    *,
    line_id: str | None = None,
) -> str:
    """One plain sentence for an alert's email subject (maintainer, 2026-12-08): the
    person's first name and id (never an email), the page as the admin page shows it (the
    PDF page, with its printed number), and the counts from ``detail``. For example
    ``Andy (contributor 1) missed 3 of the last 6 plants — p521 (printed 517)``."""
    name = " ".join((first_name or "").split())[:NAME_CHARS].rstrip()
    who = (
        "Someone" if contributor is None
        else f"{name} (contributor {contributor})" if name
        else f"Contributor {contributor}"
    )
    where = "" if page is None else f"p{page}"
    if where and page_number:
        where += f" (printed {page_number})"
    at = f" — {where}" if where else ""
    if kind == "plant misses":
        check = ", a check in the queue" if "known_item" in detail else ""
        return (
            f"{who} missed {detail['misses']} of the last {_count(detail['of'], 'plant')}"
            f"{at}{check}"
        )
    if kind == "gold disagreement":
        line = f", line {line_id}" if line_id else ""
        return f"{who}: a save disagrees with a gold line{at}{line}"
    if kind == "page released twice":
        n = detail["releases"]
        times = "twice" if n == 2 else f"{n} times"
        return f"{who} released {where or 'a page'}, now released {times} in pass {detail['pass']}"
    if kind == "practice set failed":
        then = (
            f"; blocked after {_count(detail['n'], 'set')}" if detail.get("blocked")
            else "; no practice pages left for a new set" if detail.get("no_pages_left")
            else "; a new set comes next"
        )
        return (
            f"{who} didn't pass practice set {detail['n']} "
            f"({_count(detail['new_errors'], 'new error')}, "
            f"{detail['caught']} of {_count(detail['plants'], 'planted mistake')} found){then}"
        )
    if kind == "provisional check failed":
        done = len(detail.get("pages", []))
        return (
            f"{who} failed the check on {detail['book']} ({detail['caught']} of "
            f"{_count(detail['checked'], 'plant')} found); full set next; "
            f"{_count(done, 'page')} done provisionally: requeue-provisional"
        )
    if kind == "provisional check open":
        return (
            f"{who} has done {_count(detail['pages'], 'page')} on {detail['book']} while "
            f"provisional, check open ({detail['checked']} of {detail['of']} plants checked, "
            f"{detail['caught']} found)"
        )
    if kind == "grown disagreement":
        line = f", line {line_id}" if line_id else ""
        return f"{who}: a check in the queue disagrees with its grown answer{at}{line}"
    if kind == "practice key disputed":
        line = f", line {line_id}" if line_id else ""
        return f"{who} flagged a practice key as wrong{at}{line}"
    return f"{who}: {kind}{at}"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def save(
    conn: psycopg.Connection,
    me: dict,
    claim_id: int,
    region: str,
    *,
    client_id: str,
    text: str | None = None,
    status: str = "done",
    key: str | None = None,
    seconds: float | None = None,
    lease: timedelta = LEASE,
    typos: list[dict] | None = None,
) -> dict:
    """Save one line of a claim (module docstring: the save race): an option picked
    (``key``, saved ``done`` with its text as shown) or ``text`` typed in the box.
    ``typos``: the line's typo marks (``[{word, printed, intended}]``, ``labeler.typos``),
    stored with the save; only on a ``done`` line, and each must name the line's words.
    ``text`` is stored folded with the ``՚ի`` rule (``grabar_shared.text.normalize``;
    maintainer, 2026-12-06) and kept raw beside it, exactly as sent; a ``done`` line with
    a character outside the allowlist is refused (422, naming it). A retry with
    the same ``client_id`` returns the first save. A done save on a gold line that differs
    from its answer alerts the maintainer (the answer is never shown). My contributor row
    is locked first (``lock_person``), as a claim and a decision lock it, since the save
    that finishes a page scores its plants, which can change my trust
    (``labeler.practice.verify``). The save is gated by my trust on the claim's book
    (``gate_on``)."""
    if status not in STATUSES:
        raise Invalid(f"unknown status {status!r}; expected one of {STATUSES}")
    if (key is None) == (text is None):
        raise Invalid("send either key (an option picked) or text (typed)")
    if key is not None and status != "done":
        raise Invalid("a picked option is saved as done")
    typos = typos or []
    try:
        client_id = str(uuid.UUID(client_id))
    except ValueError:
        raise Invalid("client_id must be a UUID") from None
    lock_person(conn, me)
    first = _by_client_id(conn, client_id)
    if first is not None:
        return _retry(conn, first, me, claim_id, region)
    r = conn.execute("SELECT state FROM region WHERE region = %s FOR SHARE", (region,)).fetchone()
    if r is None:
        raise NotFound(f"no region {region}")
    if r["state"] != "live":
        raise Conflict("this line changed shape since it was shown: reload the page")
    c = own(conn, me, claim_id, for_update=True)
    gate_on(conn, me, c["book"])
    if c["state"] == "active" and c["lease_until"] < _now(conn):
        raise Conflict("this page's claim ran out: reload")
    if c["state"] not in ("active", "done"):
        raise Conflict(f"this page's claim was {c['state']}: reload")
    if (
        c["state"] == "done"
        and conn.execute(
            "SELECT 1 FROM claim WHERE book = %s AND page = %s AND pass = %s",
            (c["book"], c["page"], PASS_B),
        ).fetchone()
    ):
        raise Conflict("pass B has started on this page: it can't be changed now")
    if c["state"] == "done":
        released = released_in(conn, c["book"], c["page"])
        if released is not None:
            raise Conflict(f"this page is published in release {released}: it can't be changed now")
    cl = conn.execute(
        "SELECT options FROM claim_line WHERE claim = %s AND region = %s", (claim_id, region)
    ).fetchone()
    if cl is None:
        raise NotFound(f"{region} is not a line of this page's package")
    if key is not None:
        text = next((o["text"] for o in cl["options"] if o["key"] == key), None)
        if text is None:
            raise Invalid(f"no option {key!r} on this line")
        if tx.unlisted(tx.fold(text)):  # a trio reading with an unlisted character
            status = "invalid"
    if typos and status != "done":
        raise Invalid("a typo is marked only on a line saved as done")
    try:
        marks = ty.make_all(text, typos)
    except ty.MarkError as e:
        raise Invalid(f"typo: {e}") from None
    folded = tx.normalize(text)
    if status == "done" and not folded:
        raise Invalid("the line is empty: type it, or mark it Illegible or Bad crop")
    bad = tx.unlisted(folded)
    if status == "done" and bad:
        chars = ", ".join(tx.describe(ch) for ch in dict.fromkeys(ch for _, ch in bad))
        raise Invalid(
            f"not in the allowlist: {chars}. Fix it, or mark the line " "Unlisted character"
        )
    row = conn.execute(
        "INSERT INTO submission (client_id, claim, region, contributor, pass, text, raw_text, "
        "status, seconds, needs_review, pick) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (client_id) DO NOTHING RETURNING *",
        (
            client_id,
            claim_id,
            region,
            me["id"],
            c["pass"],
            folded,
            text,
            status,
            seconds,
            tx.needs_review(folded),
            key,
        ),
    ).fetchone()
    if row is None:  # the same client_id committed meanwhile
        return _retry(conn, _by_client_id(conn, client_id), me, claim_id, region)
    ty.store(conn, row["id"], marks, typos)
    if status == "done":
        _check_gold(conn, me, c, region, folded)
    if c["state"] == "active":
        left = conn.execute(
            "SELECT count(*) AS n FROM claim_line cl JOIN region r USING (region) "
            "WHERE cl.claim = %s AND r.state = 'live' AND NOT EXISTS "
            "(SELECT 1 FROM submission s WHERE s.claim = cl.claim AND s.region = cl.region)",
            (claim_id,),
        ).fetchone()["n"]
        # a page of a book no longer served to me is saved, its lease not renewed
        c = conn.execute(
            "UPDATE claim SET last_active_at = now(), "
            "lease_until = CASE WHEN %s THEN now() + %s ELSE lease_until END, "
            "state = CASE WHEN %s = 0 THEN 'done' ELSE state END, "
            "ended_at = CASE WHEN %s = 0 THEN now() ELSE ended_at END "
            "WHERE id = %s RETURNING *",
            (serves(conn, me, c["book"]), lease, left, left, claim_id),
        ).fetchone()
        if c["state"] == "done":
            score_plants(conn, claim_id)
    return _record(conn, row, c["state"])


def score_plants(conn: psycopg.Connection, claim_id: int) -> None:
    """When a claim is first done: each plant on a package line is caught or not, by its
    line's latest save, against the option picked or, for a typed line, the option it is
    closest to. Later edits don't change it (the reveal has shown it). A plant on a line
    not saved as ``done`` (illegible, bad crop, unlisted) stays ``caught`` NULL: scored,
    but out of the catch rate and of plant-miss alerts. A miss may alert the maintainer
    (``_plant_misses``). The save is scored as the contributor gave it, folded but
    before the ``՚ի`` rule, so the rule never undoes a plant for them (a dropped-apostrophe
    plant placed before the rule moved to saves keeps scoring as it did). Then a
    provisional contributor's check is judged (``labeler.practice.verify``), plants or
    none: the page is one more finished while provisional."""
    from . import practice  # it imports this module

    rows = conn.execute(
        """SELECT p.*, cl.options, s.raw_text, s.status, s.pick, s.contributor
           FROM plant p
           JOIN claim_line cl ON cl.claim = p.claim AND cl.region = p.region
           JOIN LATERAL (SELECT * FROM submission s WHERE s.claim = p.claim
                         AND s.region = p.region ORDER BY s.id DESC LIMIT 1) s ON true
           WHERE p.claim = %s AND p.scored_at IS NULL""",
        (claim_id,),
    ).fetchall()
    missed = None
    for r in rows:
        opts = r["options"]
        submitted = tx.fold(r["raw_text"])
        o = next((o for o in opts if o["key"] == r["pick"]), None) or rd.closest(opts, submitted)
        pos = r["at"][o["key"]]
        plant = plants.Plant(r["type"], pos, r["original"], r["planted"])
        # a line marked illegible or bad-crop wasn't checked: scored, but not counted
        got = plants.caught(o["text"], plant, submitted) if r["status"] == "done" else None
        conn.execute(
            "UPDATE plant SET caught = %s, shown = %s, shown_pos = %s, scored_at = now() "
            "WHERE claim = %s AND region = %s",
            (got, o["text"], pos, claim_id, r["region"]),
        )
        if got is False:
            missed = r["contributor"]
    # judged with no plant too: a finished page counts toward the open-check alert
    c = conn.execute(
        "SELECT book, page, contributor FROM claim WHERE id = %s", (claim_id,)
    ).fetchone()
    if missed is not None:
        plant_misses(conn, missed, c["book"], c["page"], {"claim": claim_id})
    practice.verify(conn, c["contributor"], c["book"])


# Plant-miss alert (maintainer, 2026-12-04; window and threshold 2026-12-15): 3 or more
# misses among a person's last 6 scored plants (half of them; 2 in 20 asked for a 90%
# catch rate, too hard), on each new miss while that holds.
MISS_WINDOW, MISS_ALERT = 6, 3

# Every plant a person had in real work, from claims and from known-answer items on the
# pick screen ("R1 design": a known-answer item's counts): ``contributor, caught,
# scored_at``, and ``claim, region`` to break ties on the time (a known-answer item,
# answered alone in its transaction, has none). Practice plants are left out (maintainer,
# 2026-12-15): practice lets half of them slip, and has its own alert.
PERSON_PLANTS = """(SELECT c.contributor, p.caught, p.scored_at, p.claim, p.region
                    FROM plant p JOIN claim c ON c.id = p.claim
                    UNION ALL
                    SELECT k.contributor, k.caught, k.answered_at, NULL::bigint, k.region
                    FROM known_item k WHERE k.answered_at IS NOT NULL)"""
# The same columns for practice plants (a practice attempt's id negated as ``claim``),
# which the admin page's per-person totals add to ``PERSON_PLANTS``.
PRACTICE_PLANTS = """(SELECT a.contributor, pp.caught, pp.scored_at, -pp.attempt, pp.region
                      FROM practice_plant pp JOIN practice_attempt a ON a.id = pp.attempt)"""


def recent_plants(conn: psycopg.Connection, contributor: int) -> list[bool]:
    """Whether each of a person's last ``MISS_WINDOW`` checked plants in real work
    (``caught`` not null; claims and known-answer items, not practice) was caught, newest
    first: the plant-miss alert's window."""
    return [
        r["caught"]
        for r in conn.execute(
            f"""SELECT caught FROM {PERSON_PLANTS} w
                WHERE contributor = %s AND caught IS NOT NULL
                ORDER BY scored_at DESC, claim DESC, region LIMIT %s""",
            (contributor, MISS_WINDOW),
        )
    ]


def plant_misses(
    conn: psycopg.Connection, contributor: int, book: str, page: int, detail: dict
) -> None:
    """After a miss: alert the maintainer when the person's window holds ``MISS_ALERT``
    misses or more. ``detail`` names the claim (or known-answer item)."""
    last = recent_plants(conn, contributor)
    misses = last.count(False)
    if misses >= MISS_ALERT:
        detail = {**detail, "misses": misses, "of": len(last)}
        alert(conn, "plant misses", contributor, book, page, detail)


def _check_gold(conn: psycopg.Connection, me: dict, c: dict, region: str, text: str) -> None:
    """A done save on a gold line whose text differs from the answer: an alert (the
    answer stays private; the reference could be wrong). Both sides are compared as a
    save is stored (``grabar_shared.text.normalize``: today's fold and the ``՚ի`` rule)."""
    g = conn.execute("SELECT answer FROM gold WHERE region = %s", (region,)).fetchone()
    if g is not None and g["answer"] is not None and tx.normalize(g["answer"]) != text:
        alert(
            conn, "gold disagreement", me["id"], c["book"], c["page"],
            {"claim": c["id"], "region": region},
        )


def reveal(conn: psycopg.Connection, me: dict, claim_id: int) -> dict:
    """The end-of-page reveal ("Audit: gold lines and plants"), once the claim is done:
    lines done, time taken, and each plant found, slipped by, or not checked (its line
    marked illegible, bad crop or unlisted), with its change (and where it is, in the
    reading it was scored against) and a note on what to look for. Each plant also says
    where its line is (``place``: ``{n, of}``, its place among the page's live lines in
    reading order) with the line's ``bbox`` and ``boundary``, so the screen shows the
    line's image cut from the page as the label screen does: the same words can stand on
    two lines of a page (maintainer, 2026-12-07). A plant that slipped by on a word the
    contributor marked as a typo in the print says so (``typo_marked``; maintainer,
    2026-12-08: the mark isn't a catch, and the hint says to check the page before
    marking a typo). Gold answers are never revealed. Any
    done claim of mine, a page locked by a release or past pass B too: the reveal only
    reads."""
    c = own(conn, me, claim_id)
    if c["state"] != "done":
        raise Conflict("the page isn't done yet")
    t = conn.execute(
        """SELECT count(*) AS lines, coalesce(sum(s.seconds), 0) AS seconds
           FROM claim_line cl JOIN LATERAL (SELECT * FROM submission s WHERE s.claim = cl.claim
                AND s.region = cl.region ORDER BY s.id DESC LIMIT 1) s ON true
           WHERE cl.claim = %s""",
        (claim_id,),
    ).fetchone()
    found = []
    for p in conn.execute(
        """SELECT p.*, r.line_id, r.bbox, r.boundary, r.prefill, s.status, s.id AS sub_id,
                  s.raw_text, s.pick, cl.options,
                  (SELECT count(*) FROM region q WHERE q.book = r.book AND q.page = r.page
                     AND q.state = 'live' AND q.ord <= r.ord) AS n,
                  (SELECT count(*) FROM region q WHERE q.book = r.book AND q.page = r.page
                     AND q.state = 'live') AS of
           FROM plant p JOIN region r USING (region)
           LEFT JOIN claim_line cl ON cl.claim = p.claim AND cl.region = p.region
           LEFT JOIN LATERAL (SELECT * FROM submission s WHERE s.claim = p.claim
                AND s.region = p.region ORDER BY s.id DESC LIMIT 1) s ON true
           WHERE p.claim = %s AND p.scored_at IS NOT NULL ORDER BY r.ord""",
        (claim_id,),
    ):
        found.append(
            {
                **plant_view(p),
                "place": {"n": p["n"], "of": p["of"]},
                "bbox": p["bbox"],
                "boundary": p["boundary"],
                "typo_marked": p["caught"] is False and typo_on_plant(conn, p),
            }
        )
    return {"claim": summary(c), "lines": t["lines"], "seconds": t["seconds"], "plants": found}


def typo_on_plant(conn: psycopg.Connection, p: dict) -> bool:
    """Whether the save that kept plant ``p`` marked its word as a typo: a mark the
    plant's revert drops (``typos.carry``), since the revert changes only the plant's
    word. ``p``: a plant row with its line's latest save (``sub_id``, ``raw_text``,
    ``pick``), the claim line's ``options`` and the region's stored ``prefill``."""
    rows = ty.stored(conn, [p["sub_id"]]).get(p["sub_id"])
    if not rows:
        return False
    saved = tx.normalize(p["raw_text"])
    marks = ty.read(p["raw_text"], rows)
    s = {**p, "plant_type": p["type"], "plant_at": p["at"]}
    unplanted = tx.normalize(plants.unplant(s, p["prefill"])[0])
    return len(ty.carry(saved, marks, unplanted)) < len(marks)


def plant_view(p: dict) -> dict:
    """A scored plant as the reveal shows it (and the admin page): found, slipped by or
    not checked, the reading it was scored against with the change, and that reading
    before the change. ``p``: a ``plant`` row with its region's ``line_id`` and its
    line's latest save's ``status``."""
    plant = plants.Plant(p["type"], p["shown_pos"], p["original"], p["planted"])
    return {
        "line_id": p["line_id"],
        "found": p["caught"],  # None: not checked (the line was marked `status`)
        "status": p["status"],
        "shown": p["shown"],
        "original": _undo(p["shown"], plant),
        # the changed span, to mark: shown[pos:pos+len(planted)] was original
        "pos": p["shown_pos"],
        "planted": p["planted"],
        "was": p["original"],
        "note": plants.NOTES[p["type"]],
    }


def _undo(shown: str, plant: plants.Plant) -> str:
    return shown[: plant.pos] + plant.original + shown[plant.pos + len(plant.planted) :]


def released_in(conn: psycopg.Connection, book: str, page: int) -> str | None:
    """The first release that locked ``page``, if any. Takes the ``release`` table in
    SHARE mode first, so a save on a done claim and an export that makes a release are
    serialized (``labeler.export``): the export waits for saves in flight, and a save
    made meanwhile waits for the export and then sees its release."""
    conn.execute("LOCK TABLE release IN SHARE MODE")
    row = conn.execute(
        "SELECT name FROM release WHERE book = %s AND %s = ANY(pages) ORDER BY id LIMIT 1",
        (book, page),
    ).fetchone()
    return None if row is None else row["name"]


def editable(conn: psycopg.Connection, me: dict) -> list[dict]:
    """My done pass-A pages I can still correct: until pass B claims the page or a
    release publishes it ("Claims"; "Seed and export")."""
    rows = conn.execute(
        """SELECT c.* FROM claim c WHERE c.contributor = %s AND c.pass = %s AND c.state = 'done'
             AND NOT EXISTS (SELECT 1 FROM claim b WHERE b.book = c.book AND b.page = c.page
                             AND b.pass = %s)
             AND NOT EXISTS (SELECT 1 FROM release r WHERE r.book = c.book
                             AND c.page = ANY(r.pages))
           ORDER BY c.ended_at DESC""",
        (me["id"], PASS_A, PASS_B),
    ).fetchall()
    return [summary(r) for r in rows]


FINISHED_SHOWN = 50  # home lists my latest closed finished pages, up to this many


def book_progress(conn: psycopg.Connection, me: dict, book: str) -> dict:
    """How far ``book``'s pass A has gone, as home's tile and the catalogue show it:
    ``pages_done``, its pages whose pass A is done (and, for anyone but an admin, those with
    a check drawn for me, as ``page_state`` shows them: a requeue that frees one doesn't
    lower my count), out of ``pages``, its pages that have a package (only those are ever
    served; never a practice page), and ``total``, every page of it loaded."""
    return dict(conn.execute(
        f"""SELECT (SELECT count(*) FROM page p WHERE p.book = %(book)s
                     AND (p.book, p.page) NOT IN (SELECT book, page FROM practice_page)
                     AND (EXISTS (SELECT 1 FROM claim c WHERE c.book = p.book
                                  AND c.page = p.page AND c.pass = %(a)s AND c.state = 'done')
                          OR (%(hide)s AND {CHECKED_PAGE}))) AS pages_done,
                  (SELECT count(DISTINCT page) FROM region WHERE book = %(book)s
                     AND state = 'live' AND (grp = 'flagged' OR u_audit < %(share)s)
                     AND (book, page) NOT IN (SELECT book, page FROM practice_page)) AS pages,
                  (SELECT count(*) FROM page WHERE book = %(book)s) AS total""",
        {"book": book, "a": PASS_A, "share": audit_share(conn, book), "me": me["id"],
         "hide": not is_admin(me)},
    ).fetchone())


def progress(conn: psycopg.Connection, me: dict) -> dict:
    """The home page's dashboard (maintainer, 2026-12-06): counts the contributor may see, and
    nothing about a line's kind, plants, gold or *u*. ``mine``: my done claims and the lines I have
    saved, in every book; ``current``: my page in progress, its package lines saved out of all of
    them, or None; ``book``: my chosen book (``id``, ``chosen_book``), its pages whose pass A is
    done (and, for anyone but an admin, those with a check drawn for me, as ``page_state``
    shows them: a requeue that frees one doesn't lower my count), out of its pages that
    have a package (only those are ever served; never a practice page), and every page of
    it loaded (``total``), so the tile shows how far through the book
    the work reaches (maintainer, 2026-12-06); ``finished``: my done claims in every book,
    the latest first, as ``{id, book, page, page_number, ended_at, editable}`` (``ended_at``
    when I finished it, ISO 8601, for home's "finished today, 12:15 PM"), so home's list can
    show a finished page's reveal again: every one I can still correct (``editable``, as
    ``editable()`` has it: a pass-A page before pass B and any release), so it stays reachable,
    and my latest ``FINISHED_SHOWN`` of the others, read-only (maintainer, 2026-12-07;
    orchestrator, 2026-12-10). ``mine.pages_done`` counts them all, so the screen says how
    many aren't listed."""
    claim, _ = current(conn, me)
    mine = conn.execute(
        """SELECT (SELECT count(*) FROM claim WHERE contributor = %(me)s AND state = 'done')
                    AS pages_done,
                  (SELECT count(*) FROM (SELECT DISTINCT claim, region FROM submission
                                         WHERE contributor = %(me)s) s) AS lines_saved""",
        {"me": me["id"]},
    ).fetchone()
    now = None
    if claim:
        row = conn.execute(
            """SELECT p.page_number,
                      (SELECT count(*) FROM claim_line WHERE claim = %(c)s) AS lines,
                      (SELECT count(DISTINCT s.region) FROM submission s
                       JOIN claim_line cl ON cl.claim = s.claim AND cl.region = s.region
                       WHERE s.claim = %(c)s) AS saved
               FROM page p WHERE p.book = %(book)s AND p.page = %(page)s""",
            {"c": claim["id"], "book": claim["book"], "page": claim["page"]},
        ).fetchone()
        now = {"book": claim["book"], "page": claim["page"], "page_number": row["page_number"],
               "saved": row["saved"], "lines": row["lines"]}
    chosen = chosen_book(conn, me)
    book = book_progress(conn, me, chosen)
    open_ = [c["id"] for c in editable(conn, me)]
    finished = [
        {
            "id": r["id"],
            "book": r["book"],
            "page": r["page"],
            "page_number": r["page_number"],
            "ended_at": r["ended_at"].isoformat() if r["ended_at"] else None,
            "editable": r["id"] in open_,
        }
        for r in conn.execute(
            """SELECT c.id, c.book, c.page, p.page_number, c.ended_at
               FROM claim c JOIN page p USING (book, page)
               WHERE c.contributor = %(me)s AND c.state = 'done'
                 AND (c.id = ANY(%(open)s::bigint[]) OR c.id IN (
                      SELECT id FROM claim WHERE contributor = %(me)s AND state = 'done'
                        AND NOT id = ANY(%(open)s::bigint[])
                      ORDER BY ended_at DESC, id DESC LIMIT %(n)s))
               ORDER BY c.ended_at DESC, c.id DESC""",
            {"me": me["id"], "open": open_, "n": FINISHED_SHOWN},
        )
    ]
    return {
        "mine": dict(mine),
        "current": now,
        "book": {"id": chosen, **book},
        "finished": finished,
    }


def admin_queue(conn: psycopg.Connection, book: str, limit: int = 200) -> list[dict]:
    """Admins: each line of ``book`` whose latest save in a claim needs the maintainer,
    newest first, with why: ``needs-review`` (stored at save: ``grabar_shared.text.needs_review``, a
    pativ), ``bad-crop`` or ``invalid`` (an unlisted character). A requeued claim's saves
    are left out: they never count again (``labeler.requeue``); an active, released or
    lapsed claim's may, once it is done or resumed."""
    rows = conn.execute(
        """SELECT x.*, r.line_id, r.book, r.page, k.first_name FROM (
               SELECT DISTINCT ON (claim, region) * FROM submission
               WHERE (claim, region) IN (SELECT claim, region FROM submission
                                         WHERE needs_review OR status IN ('bad-crop', 'invalid'))
               ORDER BY claim, region, id DESC) x
           JOIN claim c ON c.id = x.claim AND c.state <> 'requeued'
           JOIN region r USING (region) JOIN contributor k ON k.id = x.contributor
           WHERE r.book = %s AND (x.needs_review OR x.status IN ('bad-crop', 'invalid'))
           ORDER BY x.at DESC LIMIT %s""",
        (book, limit),
    ).fetchall()
    return [
        {
            "why": "needs-review" if r["needs_review"] else r["status"],
            "line_id": r["line_id"],
            "region": r["region"],
            "book": r["book"],
            "page": r["page"],
            "claim": r["claim"],
            "pass": r["pass"],
            "text": saved_text(r),
            "raw_text": r["raw_text"],
            "status": r["status"],
            "contributor": r["first_name"],
            "at": r["at"].isoformat(),
        }
        for r in rows
    ]


def _now(conn: psycopg.Connection):
    return conn.execute("SELECT now() AS t").fetchone()["t"]


def _by_client_id(conn: psycopg.Connection, client_id: str) -> dict | None:
    return conn.execute(
        "SELECT s.*, c.state AS claim_state FROM submission s "
        "JOIN claim c ON c.id = s.claim WHERE s.client_id = %s",
        (client_id,),
    ).fetchone()


def _retry(conn: psycopg.Connection, first: dict, me: dict, claim_id: int, region: str) -> dict:
    if first["contributor"] != me["id"] or first["claim"] != claim_id or first["region"] != region:
        raise Conflict("client_id already used for another line")
    return _record(conn, first, first["claim_state"])


def _record(conn: psycopg.Connection, s: dict, claim_state: str) -> dict:
    return {
        "client_id": str(s["client_id"]),
        "region": s["region"],
        "text": saved_text(s),
        "raw_text": s["raw_text"],
        "status": s["status"],
        "at": s["at"].isoformat(),
        "seconds": s["seconds"],
        "needs_review": s["needs_review"],
        "claim_state": claim_state,
        "typos": ty.views(conn, {s["id"]: s["raw_text"]})[s["id"]],
    }


def line_as_typed(conn: psycopg.Connection, me: dict, line_id: str) -> str:
    """A line id as an admin types it (Correct a line; maintainer, 2026-12-25): one with a
    book prefix stands as it is; an unprefixed one names a line of my chosen book
    (``p653.088`` is ``ch:p653.088`` while I work on the Ճաշոց), so a Տօնացոյց line is
    reached by choosing the Տօնացոյց. Anything else is returned unchanged, for the caller's
    404."""
    try:
        book, own = ids.own(line_id)
    except ValueError:
        return line_id
    if book != DEFAULT_BOOK:
        return line_id
    return ids.in_book(own, chosen_book(conn, me))


def not_text(conn: psycopg.Connection, me: dict, line_id: str) -> dict:
    """Admins (the route checks the role): the live line ``line_id`` holds no text, such
    as an ornament or a second box over a line that has its own (maintainer, 2026-12-25),
    so it leaves the layout: retired with no successor (``retire_region``). It leaves
    packages and the audit draw, which read live lines only, and the export carries it
    with no final text. 404 for no live line; 409 for a line of a practice page (its key
    is its final text), a gold line (its answer is typed text), a page someone is
    labeling (their package would keep a line it no longer has: mark it once the page is
    done or released), a line with an open adjudication item (decide it first, or the
    item would vanish undecided), or a grown check's answer not withdrawn (verified text;
    a known-answer item is on a gold line, refused already). Returns ``{line_id, region, retired_at}``."""
    from . import adjudicate  # it imports this module

    r = conn.execute(
        "SELECT region, book, page FROM region WHERE line_id = %s AND state = 'live' FOR UPDATE",
        (line_id,),
    ).fetchone()
    if r is None:
        raise NotFound(f"no live line {line_id}")
    if conn.execute(
        "SELECT 1 FROM practice_page WHERE book = %s AND page = %s", (r["book"], r["page"])
    ).fetchone():
        raise Conflict(f"page {r['page']} is a practice page: its key is its final text")
    if conn.execute("SELECT 1 FROM gold WHERE region = %s", (r["region"],)).fetchone():
        raise Conflict(f"{line_id} is a gold line: its answer is typed text")
    if conn.execute(
        "SELECT 1 FROM claim WHERE book = %s AND page = %s AND state = 'active'",
        (r["book"], r["page"]),
    ).fetchone():
        raise Conflict(f"page {r['page']} is being labeled: mark it once the page is done")
    if any(it["region"] == r["region"] for it in adjudicate.items(conn)):
        raise Conflict(f"{line_id} has a change waiting for a decision: decide it first")
    if conn.execute(
        "SELECT 1 FROM grown_answer WHERE region = %s AND withdrawn IS NULL", (r["region"],)
    ).fetchone():
        raise Conflict(f"{line_id} is a grown check's answer: its answer is typed text")
    retire_region(conn, r["region"])
    at = conn.execute(
        "SELECT retired_at FROM region WHERE region = %s", (r["region"],)
    ).fetchone()["retired_at"]
    log.info(json.dumps({"not_text": line_id, "region": r["region"], "by": me["id"]}))
    return {"line_id": line_id, "region": r["region"], "retired_at": at.isoformat()}


def retire_region(conn: psycopg.Connection, region: str, successor: str | None = None) -> None:
    """A bad-crop fix: the region leaves the layout (``successor``, if given, is its new
    region, already inserted). Its submissions stay where they are."""
    r = conn.execute("SELECT state FROM region WHERE region = %s FOR UPDATE", (region,)).fetchone()
    if r is None:
        raise NotFound(f"no region {region}")
    if r["state"] != "live":
        raise Conflict(f"{region} is already retired")
    conn.execute(
        "UPDATE region SET state = 'retired', retired_at = now(), successor = %s "
        "WHERE region = %s",
        (successor, region),
    )


# What a page is to me for pass A, as columns of ``page p`` (parameters ``pass``, ``me``,
# ``share``): ``page_state`` reads them, for my page search and my claim by number alike.
PAGE_FLAGS = f"""p.book, p.page,
    EXISTS (SELECT 1 FROM practice_page pp
            WHERE pp.book = p.book AND pp.page = p.page) AS practice,
    (SELECT c.state FROM claim c WHERE c.book = p.book AND c.page = p.page
     AND c.pass = %(pass)s AND c.state IN ('active', 'done') LIMIT 1) AS held,
    EXISTS (SELECT 1 FROM claim c WHERE c.book = p.book AND c.page = p.page
            AND c.pass = %(pass)s AND c.state = 'requeued'
            AND c.contributor = %(me)s) AS requeued,
    {CHECKED_PAGE} AS checked,
    EXISTS (SELECT 1 FROM gold g JOIN region r USING (region)
            WHERE r.book = p.book AND r.page = p.page AND g.answer IS NULL) AS gold,
    NOT EXISTS (SELECT 1 FROM region r WHERE r.book = p.book
                AND r.page = p.page AND r.state = 'live'
                AND (r.grp = 'flagged' OR r.u_audit < %(share)s)) AS nothing"""

# Why a page no claim holds is closed to an admin, in the order they are checked.
CLOSED_WHY = {
    "requeued": "requeued from you",
    "checked": "a check of yours is on it",
    "gold": "its gold lines aren't typed yet",
    "nothing": "nothing to check this round",
}


def page_state(flags: Mapping, admin: bool) -> tuple[str, list[str]]:
    """A page's state to me (``flags``: ``PAGE_FLAGS``) and, when ``closed``, its reasons
    (``CLOSED_WHY``'s keys, in its order): ``practice``; ``done`` with a check drawn for
    me there (``CHECKED_PAGE``), unless I am an admin, as it is while its pass A is done,
    which it always is when the check is drawn, so a requeue that frees it never shows
    it apart; ``claimed`` or ``done`` while a pass-A claim holds it; ``closed`` when a
    claim of it by me would be refused (a check of mine among the reasons for an admin
    only); else ``free``."""
    if flags["practice"]:
        return "practice", []
    if flags["checked"] and not admin:
        return "done", []
    if flags["held"]:
        return {"active": "claimed", "done": "done"}[flags["held"]], []
    why = [key for key in CLOSED_WHY if flags[key]]
    return ("closed", why) if why else ("free", [])


def refusal(page: int, state: str, why: list[str], admin: bool) -> str:
    """Why a claim of ``page`` by number is refused, for its ``page_state``. An admin is
    given every reason (``CLOSED_WHY``); anyone else the first, worded so it never says
    the page has gold lines (``isn't ready yet``) or a check of theirs (``done``)."""
    if state == "practice":
        return f"page {page} is a practice page"
    if state in ("claimed", "done"):
        return f"page {page} is {'being labeled' if state == 'claimed' else 'done'}"
    if admin:
        return f"page {page} isn't open to you: " + "; ".join(CLOSED_WHY[k] for k in why)
    return {
        "requeued": f"page {page} was sent back from you: it goes to someone else",
        "gold": f"page {page} isn't ready yet",
        "nothing": f"page {page} has no lines to check in this round",
    }[why[0]]


def search_pages(
    conn: psycopg.Connection, me: dict, book: str, q: str = "", limit: int = 50
) -> list[dict]:
    """``book``'s pages by PDF page, printed page number or section title, each with its
    state to me (``page_state``): ``free`` for pass A, ``claimed``, ``done``, ``practice``
    (a practice page, never served for review) or ``closed``, which to an admin carries
    ``why``, its reasons (``CLOSED_WHY``'s texts), as ``refusal`` gives them."""
    q = q.strip()
    rows = conn.execute(
        f"""SELECT {PAGE_FLAGS}, p.page_number, p.section_titles
           FROM page p
           WHERE p.book = %(book)s
             AND (%(q)s = '' OR p.page::text = %(q)s OR p.page_number = %(q)s
                  OR p.section_titles::text ILIKE '%%' || %(q)s || '%%')
           ORDER BY p.page LIMIT %(limit)s""",
        {"book": book, "q": q, "pass": PASS_A, "limit": limit, "me": me["id"],
         "share": audit_share(conn, book)},
    ).fetchall()
    admin = is_admin(me)
    out = []
    for r in rows:
        row = {k: r[k] for k in ("book", "page", "page_number", "section_titles")}
        row["state"], why = page_state(r, admin)
        if why and admin:
            row["why"] = [CLOSED_WHY[k] for k in why]
        out.append(row)
    return out
