"""Practice pages and trust (docs/phase_12_hosted_labeler.md, "Contributors" and
"Practice pages"; maintainer, 2026-12-07, and the rules of 2026-12-15; per book,
docs/backlog/second_book.md, section 4, maintainer 2026-12-23). Every function runs
inside the caller's transaction (``conn``).

**Trust, per book.** On each book a contributor is ``practice`` (new), ``provisional``,
``trained`` or ``paused`` (``trust_of``): the Տօնացոյց's on their row
(``contributor.trust``, ``trust_at``), another book's in ``book_trust``, ``practice``
since they joined while they have no row there. Trust doesn't carry over from one book to
another. The request's ``me`` carries the trust of the book I work on (``on_book``,
``claims.chosen_book``); a claim naming another book is gated by that book's. Only admins
and contributors ``trained`` or ``provisional`` on the book do real work there: claims,
saves on them and reports (``gate``). Deciding items, known-answer items among them, is
for admins and those ``trained`` on the item's book (``gate_decide``; maintainer,
2026-12-23). Passing a practice set makes a
contributor ``trained`` on its book, or ``provisional`` after a short set; the check that
follows makes them ``trained`` or sends them back to ``practice`` (``verify``); every
other change is the maintainer's (``set_trust``: the CLI or the admin route, ``practice``,
``trained`` or ``paused``), and each is recorded in ``trust_change`` with its book. A
change away from real work releases the person's active claim of that book, without
counting toward "released twice", and lets go any adjudication item of the book they
hold; any change stops an active or paused practice attempt and an open set of the book
(``stopped``). Setting ``practice`` again starts the book's sets afresh: failed sets
count from its ``trust_at``. A page someone has practised is never theirs again.

**The short set and the check** (maintainer, 2026-12-23: practising two full pages of a
second book would sap a trained labeler's motivation). A contributor's first set on a book
is ``SHORT_SET_PAGES`` (one page) when they are ``trained`` on another book and their
trust on this one has never been set (``set_size``); passing it makes them
``provisional``, which does real pages but decides no item. Their first ``VERIFY_PLANTS``
checked plants in real work on the book since then (``caught`` not null:
``claims.PERSON_PLANTS``; claims' plants, as they get no known-answer items) decide, at
the set's bar: at least half caught. Met at ``VERIFY_PLANTS``, they are ``trained``;
failed, or out of reach once too many are missed (3 of 4), they are ``practice`` again
there, the maintainer is alerted (``provisional check failed``, listing the pages they
finished while provisional: none is requeued automatically; the maintainer decides, and
``labeler.cli requeue-provisional`` sends them back, ``labeler.requeue``), and their next
set is the full one, as is every later set on the book: after a failed short set, a
failed check, or the maintainer setting ``practice`` again. While the check is open,
``PROVISIONAL_PAGES`` pages finished there alert the maintainer once per person and book
(``provisional check open``), and nothing else changes. The check is judged when a claim
is done (``claims.score_plants``) or a known-answer item is answered (``known.answer``).
Home shows only that it is under way; the admin report has its counts (maintainer,
2026-12-23).

**Sets.** A book's practice pages (``practice_page``, loaded with their keys by
``labeler.cli load-practice --book``) are served to the contributors who chose the book,
in sets of ``SET_PAGES`` (or the short set's one): the first pages in the book's order
that the contributor has never practised (any attempt with a save, ever), fewer when
fewer are left. A contributor has at most one open set per book and one open attempt in
all (``claims.choose`` refuses another book while one is open). An open attempt on a book
that stops being served to them (BA-11) pauses when they choose or practise on another
book (``claims.pause_unserved_practice``): ``paused``, kept as it was and the same try,
it takes no saves and no flags and holds up nothing, at most one per book; once the book
is served again, its practice card picks it up (``start``; a start on a book records it as
the chosen one, as choosing it does). A trust change, a ruling that reopens an older set
(stopping the newer set's pages), or its own set's verdict stops it, as each stops an open
attempt. A set is judged as one (``_judge``): it passes with **no new error** in its
first saves and **at least half its plants caught** (caught × 2 ≥ scored), over all its
pages. It fails as soon as one of its pages ends with a new error: its pages not yet
started stay unpractised and lead the next set. Each failed set alerts the maintainer
(``practice set failed``). After ``MAX_SETS`` failed sets since the book's ``trust_at`` the
contributor is blocked (they can do nothing until the maintainer sets their trust);
with no page left before that, they wait (``waiting``) for the maintainer to add pages.

**An attempt** is one page of a set. It shows every keyed line of its page as pass A
shows a package line: the line's options (``readings.compose``), or an empty box for
about ``blank_rate`` of them. Every save is ``done``: practice pages have no Illegible,
Bad crop or Unlisted (maintainer, 2026-12-15; a key never holds such a line). Saves are
answered at once with feedback: whether the line matches the key (both read with
``grabar_shared.text.normalize``), the key itself with every place they differ
(``differences``), each marked ``new`` or not (``new_errors``), and the plant on the
line, if any, found or slipped by. Only a line's first save is judged (``judged``);
later saves get feedback but change nothing. A difference at one of the key's poorly
printed letters (``practice_key.worn``), where the save has the letter the print looks
like, carries it (``worn``), so the screen can explain the convention: type the letter
the context makes clear (maintainer, 2026-12-08). Once every line has a first save the
attempt ends (``ended``) and its set is judged. A line counts only while its region is
live and keyed (``_COUNTED``): a line a bad-crop fix retires during an attempt drops out
of it, its saves and plant kept but no longer judged, so the attempt still ends
(``start`` ends one whose every remaining line has a first save).

**New errors** (maintainer, 2026-12-15). Picking a reading as shown is never a new
error: a reading the contributor leaves wrong is a missed OCR error, which doesn't fail
them; plants test catching. A new error is a difference from the key where the
contributor's own text is wrong: every difference on a line shown blank (or with no
reading at all), and, on a line with readings shown, each difference at a place where
the save differs from every reading shown too (``marked``): where the save keeps what a
reading has there, the error came from that reading. Each place is judged on its own,
so fixing one OCR error and leaving another is no new error (orchestrator, 2026-12-15).

**The key looks wrong** (``dispute``): a line whose first save differs from the key can
be flagged, which alerts the maintainer (``practice key disputed``). The line and its
plant then count for neither pass nor fail until the maintainer rules (``rule``:
``key-right``, or ``key-fixed`` once the fixed key is loaded, which judges the line's
saves again). A set whose outcome turns on such a line waits (``pending``). A flag on a
set that has failed (and alerted) doesn't reopen it; the ruling re-scores it as if the
key had been right from the start (maintainer, 2026-12-15): it may pass, or reopen and
go on, no longer a failed set, while a newer set the person began stops.

**Plants** (``PLANTS`` per page, so the rate stays no higher than in real work): drawn
on distinct types where the page allows (the types the contributor's latest attempt on
another page didn't use come first), each where every shown option and the key agree
(``plants.draw_shared`` with the key as an unshown last option), so undoing the plant
gives the key. A plant is scored on its line's first save. Practice plants count
neither in the plant-miss alert's window (``claims.PERSON_PLANTS``) nor in *c*
(``adjudicate.catch_rate`` counts only plants drawn at the rate).

**Removal** (``remove``, ``labeler.cli remove-practice``): a practice page no
contributor has tried, and in no open set, leaves the practice pages with its keys, back
to an ordinary page. A page with any attempt is refused, so no one's practice history is
discarded.

**Private.** A line's key leaves the server only in the feedback on that line, after its
first save (maintainer, 2026-12-07), and, as the page's final text, in the export.
"""

from __future__ import annotations

import difflib
import json
import random
import re
import uuid

import psycopg
from grabar_shared import practice as shared_practice
from grabar_shared import text as tx
from grabar_shared.ids import DEFAULT_BOOK

from . import claims, plants
from . import readings as rd
from .errors import Conflict, Forbidden, Invalid, NotFound

TRUSTS = ("practice", "provisional", "trained", "paused")
SETTABLE = ("practice", "trained", "paused")  # the maintainer's; provisional is a short set's
WORKING = ("trained", "provisional")  # real work (``gate``)
DECIDING = ("trained",)  # decisions and known-answer items (``gate_decide``)
SOURCES = ("cli", "admin", "practice", "verification")
PLANTS = 2  # per practice page: no higher a rate than real work (maintainer, 2026-12-15)
SET_PAGES = 2  # pages in a practice set
SHORT_SET_PAGES = 1  # for someone trained on another book (maintainer, 2026-12-23)
VERIFY_PLANTS = 4  # checked plants in real work that decide a provisional contributor
# pages finished while provisional on a book, the check still open, that alert the
# maintainer once (``provisional check open``; maintainer, 2026-12-23)
PROVISIONAL_PAGES = 6
MAX_SETS = 3  # failed sets since trust_at that block the contributor (no more pages)
OPEN = ("active", "paused")  # an attempt not yet ended: paused while its book isn't served
PAUSED = "this practice page is paused: open practice on its book to go on"  # a save, a flag
RULINGS = ("key-right", "key-fixed")
_RNG = random.SystemRandom()
# An attempt's lines that count (module docstring): live and keyed. ``{t}``: the alias of
# a table with ``region``. ``_COUNTED_AT``: as they stood at ``{at}`` (an attempt's
# ``ended_at``): live then, so a line retired after the attempt ended still counts in it.
_COUNTED = (
    "EXISTS (SELECT 1 FROM region cr JOIN practice_key ck ON ck.region = cr.region "
    "WHERE cr.region = {t}.region AND cr.state = 'live')"
)
_COUNTED_AT = (
    "EXISTS (SELECT 1 FROM region cr JOIN practice_key ck ON ck.region = cr.region "
    "WHERE cr.region = {t}.region AND (cr.state = 'live' OR cr.retired_at > {at}))"
)
# A line flagged "the key looks wrong" and not yet ruled on (``{t}``: a table with
# ``attempt`` and ``region``): it counts for neither pass nor fail.
_DISPUTED = (
    "EXISTS (SELECT 1 FROM practice_dispute d WHERE d.attempt = {t}.attempt "
    "AND d.region = {t}.region AND d.ruling IS NULL)"
)


# ------------------------------------------------------------------ trust

# The trust of contributor ``{k}`` (an alias of ``contributor``) on the book in the query's
# ``%(book)s``, and when it was set, as ``trust_of`` reads them: the Տօնացոյց's on the
# contributor's row, another book's in ``book_trust`` (none: ``practice`` since they joined).
TRUST_SQL = (
    f"(CASE WHEN %(book)s = '{DEFAULT_BOOK}' THEN {{k}}.trust ELSE coalesce((SELECT bt.trust "
    "FROM book_trust bt WHERE bt.contributor = {k}.id AND bt.book = %(book)s), 'practice') END)"
)
TRUST_AT_SQL = (
    f"(CASE WHEN %(book)s = '{DEFAULT_BOOK}' THEN {{k}}.trust_at ELSE coalesce((SELECT "
    "bt.trust_at FROM book_trust bt WHERE bt.contributor = {k}.id AND bt.book = %(book)s), "
    "{k}.created_at) END)"
)


def trust_of(conn: psycopg.Connection, contributor: int, book: str) -> dict:
    """A contributor's trust on ``book`` and when it was set (``{trust, trust_at}``;
    module docstring, "Trust")."""
    row = conn.execute(
        f"SELECT {TRUST_SQL.format(k='c')} AS trust, {TRUST_AT_SQL.format(k='c')} AS trust_at "
        "FROM contributor c WHERE c.id = %(id)s",
        {"book": book, "id": contributor},
    ).fetchone()
    if row is None:
        raise NotFound(f"no contributor {contributor}")
    return dict(row)


def on_book(conn: psycopg.Connection, me: dict, book: str | None = None) -> dict:
    """``me`` with its ``trust`` and ``trust_at`` on ``book`` (default: my chosen book,
    ``claims.chosen_book``), and that book as ``trust_book``: the request's ``me``, so
    ``gate`` and every reader of ``me["trust"]`` are of the book I work on."""
    book = book or claims.chosen_book(conn, me)
    return {**me, **trust_of(conn, me["id"], book), "trust_book": book}


def gate(me: dict) -> None:
    """Real work (a claim, a save on one, a report) is for admins and for contributors
    trained, or provisional, on the book (``me`` from ``on_book``)."""
    if me["role"] == "admin" or me["trust"] in WORKING:
        return
    if me["trust"] == "paused":
        raise Forbidden("your labeling is paused: the maintainer will be in touch")
    raise Forbidden("the practice pages come first")


def may_decide(me: dict) -> bool:
    """Whether ``me`` (from ``on_book``) decides items of the book: admins, and
    contributors ``trained`` there (``DECIDING``). A provisional contributor does real
    pages but decides nothing until their check passes (maintainer, 2026-12-23)."""
    return me["role"] == "admin" or me["trust"] in DECIDING


def gate_decide(me: dict) -> None:
    """A decision, a known-answer item, and the pick screen's next item (``me`` from
    ``on_book``, of the item's book): ``gate``, then ``may_decide``."""
    gate(me)
    if not may_decide(me):
        raise Forbidden("deciding items waits until your check on this book is done")


def set_trust(
    conn: psycopg.Connection,
    contributor: int,
    trust: str,
    source: str,
    *,
    book: str,
    admin: int | None = None,
    note: str | None = None,
) -> dict:
    """Set a contributor's trust on ``book`` (module docstring, "Trust"): the Տօնացոյց's
    on their row, another book's in ``book_trust``. Record the change; on that book, release
    their active claim and let go any pick item they hold when they leave real work
    (``WORKING``: ``gate`` refuses them both), and stop an active or paused practice
    attempt and an open set. ``provisional`` comes only from passing a short set (source
    ``practice``).
    Their contributor row is locked either way (``FOR NO KEY UPDATE``, as
    ``claims.lock_person`` takes it).
    Returns the contributor's row with the book's ``trust``, ``trust_at`` and ``book``."""
    if trust not in TRUSTS:
        raise Invalid(f"unknown trust {trust!r}; expected one of {TRUSTS}")
    if source not in SOURCES:
        raise Invalid(f"unknown source {source!r}; expected one of {SOURCES}")
    if trust == "provisional" and source != "practice":
        raise Invalid("provisional comes only from passing a one-page practice set")
    if book == DEFAULT_BOOK:
        row = conn.execute(
            "UPDATE contributor SET trust = %s, trust_at = now() WHERE id = %s RETURNING *",
            (trust, contributor),
        ).fetchone()
        if row is None:
            raise NotFound(f"no contributor {contributor}")
    else:
        # their row locked as the Տօնացոյց's UPDATE locks it, so a change here waits for a
        # save or a decision of theirs under way (``claims.lock_person``), and its check
        row = conn.execute(
            "SELECT * FROM contributor WHERE id = %s FOR NO KEY UPDATE", (contributor,)
        ).fetchone()
        if row is None:
            raise NotFound(f"no contributor {contributor}")
        row = {
            **row,
            **conn.execute(
                "INSERT INTO book_trust (contributor, book, trust) VALUES (%s, %s, %s) "
                "ON CONFLICT (contributor, book) DO UPDATE SET trust = EXCLUDED.trust, "
                "trust_at = now() RETURNING trust, trust_at",
                (contributor, book, trust),
            ).fetchone(),
        }
    conn.execute(
        "INSERT INTO trust_change (contributor, book, trust, source, admin, note) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (contributor, book, trust, source, admin, note),
    )
    conn.execute(
        "UPDATE practice_attempt SET state = 'stopped', ended_at = now() "
        "WHERE contributor = %s AND book = %s AND state = ANY(%s)",
        (contributor, book, list(OPEN)),
    )
    conn.execute(
        "UPDATE practice_set SET state = 'stopped', ended_at = now() "
        "WHERE contributor = %s AND book = %s AND state IN ('active', 'pending')",
        (contributor, book),
    )
    if trust not in WORKING:
        for c in conn.execute(
            "UPDATE claim SET state = 'released', ended_at = now() "
            "WHERE contributor = %s AND book = %s AND state = 'active' RETURNING book, page",
            (contributor, book),
        ).fetchall():
            conn.execute(
                "UPDATE page SET requeued_at = now() WHERE book = %s AND page = %s",
                (c["book"], c["page"]),
            )
        # the next decider takes it at once, as when a role is set back (admin.set_role)
        conn.execute(
            "UPDATE pick_lease l SET until = NULL FROM region r WHERE r.region = l.region "
            "AND r.book = %s AND l.contributor = %s AND l.until IS NOT NULL",
            (book, contributor),
        )
    return {**row, "book": book}


def by_uid(conn: psycopg.Connection, uid: str) -> dict:
    row = conn.execute("SELECT * FROM contributor WHERE uid = %s", (uid,)).fetchone()
    if row is None:
        raise NotFound(f"no contributor with uid {uid!r}")
    return row


# ------------------------------------------------------------------ where a contributor stands


def pages(conn: psycopg.Connection, book: str) -> list[int]:
    """``book``'s practice pages, in the order they are taken."""
    return [
        r["page"]
        for r in conn.execute(
            "SELECT page FROM practice_page WHERE book = %s ORDER BY ord, page", (book,)
        )
    ]


def is_practice_page(conn: psycopg.Connection, book: str, page: int) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM practice_page WHERE book = %s AND page = %s", (book, page)
        ).fetchone()
        is not None
    )


def practised(conn: psycopg.Connection, contributor: int, book: str) -> set[int]:
    """The pages of ``book`` a contributor has practised, ever: any attempt with a save
    (its feedback showed them the key). Never theirs again."""
    return {
        r["page"]
        for r in conn.execute(
            "SELECT DISTINCT a.page FROM practice_attempt a WHERE a.contributor = %s "
            "AND a.book = %s "
            "AND EXISTS (SELECT 1 FROM practice_save s WHERE s.attempt = a.id)",
            (contributor, book),
        )
    }


def set_size(conn: psycopg.Connection, contributor: int, book: str) -> tuple[int, bool]:
    """The pages of a contributor's next set on ``book``, and whether it is short (module
    docstring, "Sets"): ``SHORT_SET_PAGES`` for their first on the book while they are
    trained on another book, and none of their trust on this book has been set yet; else
    ``SET_PAGES``."""
    row = conn.execute(
        f"""SELECT (EXISTS (SELECT 1 FROM contributor c WHERE c.id = %(c)s
                            AND c.trust = 'trained' AND %(book)s <> '{DEFAULT_BOOK}')
                    OR EXISTS (SELECT 1 FROM book_trust t WHERE t.contributor = %(c)s
                               AND t.book <> %(book)s AND t.trust = 'trained'))
                   AND NOT EXISTS (SELECT 1 FROM practice_set s WHERE s.contributor = %(c)s
                                   AND s.book = %(book)s)
                   AND NOT EXISTS (SELECT 1 FROM trust_change t WHERE t.contributor = %(c)s
                                   AND t.book = %(book)s) AS short""",
        {"c": contributor, "book": book},
    ).fetchone()
    return (SHORT_SET_PAGES, True) if row["short"] else (SET_PAGES, False)


def _set_pages(conn: psycopg.Connection, s: dict) -> list[int | None]:
    """Set ``s``'s pages as the person takes them now: a page they haven't begun in the
    set (no save in it, no attempt open or paused) but have practised since, in a newer set (a set
    reopened by a ruling), is swapped for the next page they have never practised, in the
    pages' order; None where none is left (maintainer, 2026-12-15: never a page again)."""
    done = practised(conn, s["contributor"], s["book"])
    mine = {
        r["page"]
        for r in conn.execute(
            "SELECT a.page FROM practice_attempt a WHERE a.set_id = %s AND (a.state = ANY(%s) "
            "OR EXISTS (SELECT 1 FROM practice_save x WHERE x.attempt = a.id))",
            (s["id"], list(OPEN)),
        )
    }
    fresh = [p for p in pages(conn, s["book"]) if p not in done and p not in s["pages"]]
    return [
        (fresh.pop(0) if fresh else None) if p in done and p not in mine else p
        for p in s["pages"]
    ]


def _open_set(conn: psycopg.Connection, contributor: int, book: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM practice_set WHERE contributor = %s AND book = %s "
        "AND state IN ('active', 'pending')",
        (contributor, book),
    ).fetchone()


def _numbers(conn: psycopg.Connection, book: str, page_list: list[int]) -> dict[int, str | None]:
    return {
        r["page"]: r["page_number"]
        for r in conn.execute(
            "SELECT page, page_number FROM page WHERE book = %s AND page = ANY(%s)",
            (book, page_list),
        )
    }


def status(conn: psycopg.Connection, me: dict, book: str | None = None) -> dict | None:
    """Where a contributor ``practice`` on ``book`` (default: my chosen book) stands there
    (None for anyone else). ``state``:
    ``active`` (an attempt open: ``attempt``; ``paused`` when it paused while the book
    wasn't served to me, BA-11, and a start picks it up again), ``todo`` (``next`` is the
    page to start: in the open set, or the first of the set a start makes), ``pending``
    (the open set's outcome waits on the maintainer's ruling on a key they flagged),
    ``waiting`` (no page left they haven't practised), ``blocked`` (``MAX_SETS`` sets
    failed), ``passed`` (a set passed; trust is ``trained`` by then) or ``none`` (no
    practice pages loaded).
    ``set``: the open set (``{id, n}``), or None; ``pages``: its pages, or the next
    set's, each ``{page, page_number, done}``; ``failed_sets`` since the book's
    ``trust_at``, with ``max_sets``, ``set_pages`` (the open set's pages, else the next
    set's: ``set_size``), ``short`` (that set is short) and ``plants`` (per page).
    ``last``: the verdict of the latest set judged since ``trust_at`` (``{n, state,
    new_errors, plants, caught}``), or None. ``book``: the book. Admins never practise."""
    book = book or claims.chosen_book(conn, me)
    t = trust_of(conn, me["id"], book)
    if t["trust"] != "practice" or me["role"] == "admin":
        return None
    order = pages(conn, book)
    sets = conn.execute(
        "SELECT * FROM practice_set WHERE contributor = %s AND book = %s AND started_at >= %s "
        "AND state <> 'stopped' ORDER BY id",
        (me["id"], book, t["trust_at"]),
    ).fetchall()
    failed = sum(1 for s in sets if s["state"] == "failed")
    judged = [s for s in sets if s["state"] in ("passed", "failed")]
    last = (
        None
        if not judged
        else {"n": judged[-1]["n"], "state": judged[-1]["state"], **(judged[-1]["verdict"] or {})}
    )
    open_ = _open_set(conn, me["id"], book)
    size, short = (
        set_size(conn, me["id"], book)
        if open_ is None
        else (len(open_["pages"]), open_["short"])
    )
    out = {
        "book": book,
        "state": "none",
        "attempt": None,
        "paused": False,
        "next": None,
        "set": None,
        "pages": [],
        "failed_sets": failed,
        "max_sets": MAX_SETS,
        "set_pages": size,
        "short": short,
        "plants": PLANTS,
        "last": last,
    }
    if not order:
        return out
    if open_ is not None:
        tries = {
            r["page"]: r
            for r in conn.execute(
                "SELECT DISTINCT ON (page) * FROM practice_attempt WHERE set_id = %s "
                "AND state <> 'stopped' ORDER BY page, id DESC",
                (open_["id"],),
            )
        }
        taken = [p for p in _set_pages(conn, open_) if p is not None]
        numbers = _numbers(conn, book, taken)
        out["set"] = {"id": open_["id"], "n": open_["n"]}
        out["pages"] = [
            {
                "page": p,
                "page_number": numbers.get(p),
                "done": p in tries and tries[p]["state"] not in OPEN,
            }
            for p in taken
        ]
        active = next((a for a in tries.values() if a["state"] in OPEN), None)
        out["next"] = next((p["page"] for p in out["pages"] if not p["done"]), None)
        if open_["state"] == "pending":
            out["state"] = "pending"
        elif active is not None:
            out["state"], out["attempt"] = "active", active["id"]
            out["paused"] = active["state"] == "paused"
        elif out["next"] is None:  # its page left to take was practised since: none left
            out["state"] = "waiting"
        else:
            out["state"] = "todo"
        return out
    if any(s["state"] == "passed" for s in sets):
        out["state"] = "passed"
        return out
    if failed >= MAX_SETS:
        out["state"] = "blocked"
        return out
    done = practised(conn, me["id"], book)
    fresh = [p for p in order if p not in done][:size]
    if not fresh:
        out["state"] = "waiting"
        return out
    numbers = _numbers(conn, book, fresh)
    out["state"], out["next"] = "todo", fresh[0]
    out["pages"] = [{"page": p, "page_number": numbers.get(p), "done": False} for p in fresh]
    return out


def paused_elsewhere(conn: psycopg.Connection, me: dict, book: str) -> list[dict]:
    """My practice pages kept on books other than ``book`` (whose ``status`` says it):
    those paused (BA-11), and one still open on a book no longer served to me, which
    pauses as soon as I choose or practise on another. Each ``{book, page, page_number,
    served}``: ``served``, whether the book is served to me again, so that choosing it
    offers the page's pick-up button on its practice card (choosing alone resumes
    nothing)."""
    served = claims.served_books(conn, claims.is_admin(me))
    return [
        {**r, "served": r["book"] in served}
        for r in conn.execute(
            "SELECT a.book, a.page, p.page_number FROM practice_attempt a "
            "LEFT JOIN page p ON p.book = a.book AND p.page = a.page "
            "WHERE a.contributor = %s AND a.book <> %s AND (a.state = 'paused' "
            "OR (a.state = 'active' AND NOT (a.book = ANY(%s)))) ORDER BY a.book",
            (me["id"], book, served),
        )
    ]


def remove(conn: psycopg.Connection, page: int, book: str) -> dict:
    """Take practice page ``page`` out of the practice pages, with its keys (module
    docstring): its lines become ordinary lines again, served for review and in their
    groups. Refused when the page isn't a practice page, when anyone has tried it (any
    attempt, in any state), so no practice history is discarded, or when it is in an
    open set. Counts: ``keys`` removed. ``page`` is ``book``'s."""
    if (
        conn.execute(
            "SELECT 1 FROM practice_page WHERE book = %s AND page = %s FOR UPDATE", (book, page)
        ).fetchone()
        is None
    ):  # locked: a start on it waits, then is refused (start: "the practice pages changed")
        raise NotFound(f"page {page} is not a practice page")
    tried = conn.execute(
        "SELECT count(*) AS n, count(DISTINCT contributor) AS people "
        "FROM practice_attempt WHERE book = %s AND page = %s",
        (book, page),
    ).fetchone()
    if tried["n"]:
        raise Conflict(
            f"practice page {page} has {tried['n']} attempt(s) by {tried['people']} "
            "contributor(s): removing it would discard their practice history"
        )
    held = conn.execute(
        "SELECT count(*) AS n FROM practice_set WHERE book = %s AND %s = ANY(pages) "
        "AND state IN ('active', 'pending')",
        (book, page),
    ).fetchone()["n"]
    if held:
        raise Conflict(f"practice page {page} is in {held} open practice set(s)")
    keys = conn.execute(
        "DELETE FROM practice_key WHERE book = %s AND page = %s", (book, page)
    ).rowcount
    conn.execute("DELETE FROM practice_page WHERE book = %s AND page = %s", (book, page))
    return {"page": page, "keys": keys}


# ------------------------------------------------------------------ an attempt


def start(conn: psycopg.Connection, me: dict, rng: random.Random | None = None) -> dict:
    """My active attempt (its activity renewed; a paused one picked up again, as it was),
    else a new one on the next page of my open set, or of a new set (module docstring),
    on my chosen book."""
    book = claims.chosen_book(conn, me)
    if me["role"] == "admin" or trust_of(conn, me["id"], book)["trust"] != "practice":
        raise Forbidden("practice is for contributors in practice")
    # one at a time per person, as a save, a flag and a ruling (claims.lock_person)
    claims.lock_person(conn, me)
    # a start counts as choosing the book (BA-11, PP-2): one served in place of my chosen
    # one, while that one isn't, stays mine once it is served again, so a page paused on it
    # doesn't come back as my book with this book's page open
    if me.get("book") != book:
        conn.execute("UPDATE contributor SET book = %s WHERE id = %s", (book, me["id"]))
    # an open page on a book no longer served to me pauses (claims.pause_unserved_practice)
    claims.pause_unserved_practice(conn, me)
    # an attempt open from before sets (none since the schema stopped them; the deploy
    # window) counts as no try
    conn.execute(
        "UPDATE practice_attempt SET state = 'stopped', ended_at = now() "
        "WHERE contributor = %s AND state = 'active' AND set_id IS NULL",
        (me["id"],),
    )
    st = status(conn, me, book)
    if st is None:  # trained or paused meanwhile
        raise Forbidden("practice is for contributors in practice")
    if st["state"] == "active":
        try:  # paused (BA-11): picked up again
            a = conn.execute(
                "UPDATE practice_attempt SET state = 'active', last_active_at = now() "
                "WHERE id = %s RETURNING *",
                (st["attempt"],),
            ).fetchone()
        except psycopg.errors.UniqueViolation:  # a page of another book open meanwhile
            raise Conflict("you already have a practice page open: reload") from None
        # a bad-crop fix may have retired its last unsaved line: then it ends here
        return _finish(conn, a)
    if st["state"] == "none":
        raise NotFound("no practice pages yet: the maintainer will let you know")
    if st["state"] == "waiting":
        raise NotFound("no new practice pages are ready yet: the maintainer will let you know")
    if st["state"] == "blocked":
        raise Forbidden(
            "thank you for your work on the practice pages: the maintainer will "
            "be in touch about next steps"
        )
    if st["state"] == "pending":
        raise Conflict(
            "your practice result waits for the maintainer to check a key you flagged"
        )
    if st["state"] == "passed":
        raise Conflict("you have passed the practice pages")
    since = trust_of(conn, me["id"], book)["trust_at"]
    try:
        if st["set"] is None:
            # after the highest since the trust was set, stopped sets included, so a set
            # stopped while a newer one exists never makes a number repeat
            n = 1 + conn.execute(
                "SELECT coalesce(max(n), 0) AS n FROM practice_set WHERE contributor = %s "
                "AND book = %s AND started_at >= %s",
                (me["id"], book, since),
            ).fetchone()["n"]
            set_id = conn.execute(
                "INSERT INTO practice_set (contributor, n, book, pages, short) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (me["id"], n, book, [p["page"] for p in st["pages"]], st["short"]),
            ).fetchone()["id"]
        else:
            set_id = st["set"]["id"]
            s = conn.execute("SELECT * FROM practice_set WHERE id = %s", (set_id,)).fetchone()
            now = [p if q is None else q for p, q in zip(s["pages"], _set_pages(conn, s))]
            if now != s["pages"]:  # a page practised since swapped for a fresh one
                conn.execute("UPDATE practice_set SET pages = %s WHERE id = %s", (now, set_id))
        tries = conn.execute(
            "SELECT count(*) AS n FROM practice_attempt WHERE contributor = %s AND book = %s "
            "AND page = %s AND started_at >= %s AND state <> 'stopped'",
            (me["id"], book, st["next"], since),
        ).fetchone()["n"]
        new = conn.execute(
            "INSERT INTO practice_attempt (contributor, book, page, n, set_id) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING *",
            (me["id"], book, st["next"], tries + 1, set_id),
        ).fetchone()
    except psycopg.errors.UniqueViolation:  # my own start from another tab, at the same time
        raise Conflict("you already have a practice page open: reload") from None
    except psycopg.errors.ForeignKeyViolation:  # the page removed (remove) as it started
        raise Conflict("the practice pages changed: reload") from None
    _build(conn, new, rng or _RNG)
    return new


def _build(conn: psycopg.Connection, attempt: dict, rng: random.Random) -> None:
    """An attempt's lines and plants (module docstring)."""
    blank_rate = claims.config(conn)["blank_rate"]
    rows = conn.execute(
        """SELECT r.region, r.ord, r.readings, r.prefill, r.u_engine, r.capital, k.answer
           FROM practice_key k JOIN region r ON r.region = k.region
           WHERE k.book = %s AND k.page = %s AND r.state = 'live' ORDER BY r.ord""",
        (attempt["book"], attempt["page"]),
    ).fetchall()
    lines = []
    for r in rows:
        blank = rng.random() < blank_rate
        opts = [] if blank else rd.compose(r["readings"], r["prefill"], r["u_engine"], r["capital"])
        lines.append({**r, "blank": blank, "opts": opts, "key": tx.normalize(r["answer"])})
    earlier = {
        r["region"]
        for r in conn.execute(
            "SELECT p.region FROM practice_plant p JOIN practice_attempt a ON a.id = p.attempt "
            "WHERE a.contributor = %s AND a.book = %s AND a.page = %s AND a.id <> %s",
            (attempt["contributor"], attempt["book"], attempt["page"], attempt["id"]),
        )
    }
    used = {
        r["type"]
        for r in conn.execute(
            """SELECT p.type FROM practice_plant p WHERE p.attempt = (
                   SELECT max(id) FROM practice_attempt WHERE contributor = %s
                     AND (book, page) <> (%s, %s) AND id <> %s)""",
            (attempt["contributor"], attempt["book"], attempt["page"], attempt["id"]),
        )
    }
    drawn = draw(lines, earlier, used, rng)
    for line in lines:
        texts = [t for t, _ in line["opts"]]
        d = drawn.get(line["region"])
        if d is not None:
            plant, at = d
            texts = [plants.apply_at(plant, t, i) for t, i in zip(texts, at)]
        shown = [
            {"key": rd.key(rng), "text": t, "src": s} for t, (_, s) in zip(texts, line["opts"])
        ]
        pos = {o["key"]: i for o, i in zip(shown, d[1] if d else [])}
        rng.shuffle(shown)
        conn.execute(
            "INSERT INTO practice_line (attempt, region, ord, options, blank) "
            "VALUES (%s, %s, %s, %s, %s)",
            (attempt["id"], line["region"], line["ord"], json.dumps(shown), line["blank"]),
        )
        if d is not None:
            conn.execute(
                "INSERT INTO practice_plant (attempt, region, type, at, original, planted) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    attempt["id"],
                    line["region"],
                    d[0].type,
                    json.dumps(pos),
                    d[0].original,
                    d[0].planted,
                ),
            )


def draw(
    lines: list[dict], earlier: set[str], used: set[str], rng: random.Random, n: int = PLANTS
) -> dict[str, tuple[plants.Plant, list[int]]]:
    """``n`` plants on distinct lines of an attempt (``lines``: ``{region, opts, key}``,
    blank lines with no ``opts``), as the module docstring says: distinct types first,
    those not in ``used`` before the rest; lines not in ``earlier`` before those that
    were. Each is ``(plant, its position in each option)``, placed where the options and
    the key agree. Fewer if the page has no more places."""
    fresh = [t for t in plants.TYPES if t not in used]
    stale = [t for t in plants.TYPES if t in used]
    rng.shuffle(fresh)
    rng.shuffle(stale)
    pools = [
        [x for x in lines if x["opts"] and x["region"] not in earlier],
        [x for x in lines if x["opts"] and x["region"] in earlier],
    ]
    out: dict[str, tuple[plants.Plant, list[int]]] = {}

    def place(pool: list[dict], types: tuple[str, ...] | None) -> bool:
        for line in rng.sample(pool, len(pool)):
            if line["region"] in out:
                continue
            got = plants.draw_shared([t for t, _ in line["opts"]] + [line["key"]], rng, types)
            if got is not None:
                out[line["region"]] = (got[0], got[1][:-1])  # the key's position isn't shown
                return True
        return False

    for pool in pools:
        for t in fresh + stale:  # one of each type, while it lasts
            if len(out) == n:
                break
            if t not in {p.type for p, _ in out.values()}:
                place(pool, (t,))
        while len(out) < n and place(pool, None):  # then any type
            pass
    return out


def own(conn: psycopg.Connection, me: dict, attempt_id: int, for_update: bool = False) -> dict:
    sql = "SELECT * FROM practice_attempt WHERE id = %s" + (" FOR UPDATE" if for_update else "")
    a = conn.execute(sql, (attempt_id,)).fetchone()
    if a is None:
        raise NotFound(f"no practice attempt {attempt_id}")
    if a["contributor"] != me["id"]:
        raise Forbidden("not your practice page")
    return a


def summary(a: dict) -> dict:
    return {
        "id": a["id"],
        "page": a["page"],
        "try": a["n"],
        "state": a["state"],
        "set": a.get("set_id"),
    }


def package(conn: psycopg.Connection, me: dict, attempt_id: int) -> dict:
    """What the practice screen shows: the page, and its lines in reading order. Each
    practice line carries its options (``[{key, text, marks}]``, shuffled, none for a
    blank line) and its latest save, with the feedback on it once it has a first save;
    a line with no key (a gold line, or one left out of a promoted page's key) shows its
    machine text in grey. ``set``: the attempt's set, ``{id, n, pages}``."""
    a = own(conn, me, attempt_id)
    p = conn.execute(
        "SELECT * FROM page WHERE book = %s AND page = %s", (a["book"], a["page"])
    ).fetchone()
    rows = conn.execute(
        """SELECT r.region, r.line_id, r.ord, r.boundary, r.bbox, r.prefill AS machine,
                  pl.region IS NOT NULL AS in_package, pl.options,
                  pp.at AS plant_at, pp.original AS plant_original, pp.planted
           FROM region r
           LEFT JOIN practice_line pl ON pl.attempt = %(a)s AND pl.region = r.region
           LEFT JOIN practice_plant pp ON pp.attempt = %(a)s AND pp.region = r.region
           WHERE r.book = %(book)s AND r.page = %(page)s AND r.state = 'live'
           ORDER BY r.ord""",
        {"a": attempt_id, "book": a["book"], "page": a["page"]},
    ).fetchall()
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
            line["options"] = claims.shown_options(r["options"], r)
            last = _latest(conn, attempt_id, r["region"])
            line["saved"] = None if last is None else _answer(conn, a, last)
        else:
            line["text"] = claims.machine(r["machine"])
        lines.append(line)
    s = (
        None
        if a["set_id"] is None
        else conn.execute(
            "SELECT id, n, pages FROM practice_set WHERE id = %s", (a["set_id"],)
        ).fetchone()
    )
    return {
        "attempt": summary(a),
        "set": None if s is None else dict(s),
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


def _latest(conn: psycopg.Connection, attempt_id: int, region: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM practice_save WHERE attempt = %s AND region = %s ORDER BY id DESC LIMIT 1",
        (attempt_id, region),
    ).fetchone()


def save(
    conn: psycopg.Connection,
    me: dict,
    attempt_id: int,
    region: str,
    *,
    client_id: str,
    text: str | None = None,
    status: str = "done",
    key: str | None = None,
    seconds: float | None = None,
) -> dict:
    """Save one line of my active attempt, as ``claims.save`` takes it (an option
    ``key`` picked, or ``text`` typed; a line with a character outside the allowlist is
    refused, 422), and answer with the feedback (module docstring). Every practice save
    is ``done``: another status is refused (422), and so is picking a reading with a
    character outside the allowlist. A retry with the same ``client_id`` returns the
    first answer. The line's first save is judged, and its plant scored; when it is the
    attempt's last line to get one, the attempt ends and its set is judged."""
    if status != "done":
        raise Invalid(
            "practice lines are saved as done: every line of a practice page can be read"
        )
    if (key is None) == (text is None):
        raise Invalid("send either key (an option picked) or text (typed)")
    try:
        client_id = str(uuid.UUID(client_id))
    except ValueError:
        raise Invalid("client_id must be a UUID") from None
    claims.lock_person(conn, me)
    a = own(conn, me, attempt_id, for_update=True)
    first = conn.execute(
        "SELECT * FROM practice_save WHERE client_id = %s", (client_id,)
    ).fetchone()
    if first is not None:
        if (
            first["contributor"] != me["id"]
            or first["attempt"] != attempt_id
            or (first["region"] != region)
        ):
            raise Conflict("client_id already used for another line")
        return _answer(conn, a, first)
    if a["state"] == "paused":
        raise Conflict(PAUSED)
    if a["state"] != "active":
        raise Conflict(f"this practice page has {_ENDED.get(a['state'], a['state'])}: reload")
    pl = conn.execute(
        "SELECT options, blank FROM practice_line WHERE attempt = %s AND region = %s",
        (attempt_id, region),
    ).fetchone()
    if pl is None:
        raise NotFound(f"{region} is not a line of this practice page")
    counted = conn.execute(
        "SELECT " + _COUNTED.format(t="x") + " AS ok FROM (SELECT %s::text AS region) x",
        (region,),
    ).fetchone()["ok"]
    if not counted:  # retired by a bad-crop fix since the attempt began
        raise Conflict(f"{region} has been replaced on this page: reload")
    if key is not None:
        text = next((o["text"] for o in pl["options"] if o["key"] == key), None)
        if text is None:
            raise Invalid(f"no option {key!r} on this line")
    folded = tx.normalize(text)
    if not folded:
        raise Invalid("the line is empty: type it")
    bad = tx.unlisted(folded)
    if bad:
        chars = ", ".join(tx.describe(ch) for ch in dict.fromkeys(ch for _, ch in bad))
        raise Invalid(f"not in the allowlist: {chars}. Type the line without it")
    keyed = tx.normalize(
        conn.execute("SELECT answer FROM practice_key WHERE region = %s", (region,)).fetchone()[
            "answer"
        ]
    )
    judged = _latest(conn, attempt_id, region) is None
    row = conn.execute(
        "INSERT INTO practice_save (client_id, attempt, region, contributor, text, raw_text, "
        "status, pick, judged, correct, seconds, new_errors) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'done', %s, %s, %s, %s, %s) RETURNING *",
        (
            client_id,
            attempt_id,
            region,
            me["id"],
            folded,
            text,
            key,
            judged,
            folded == keyed,
            seconds,
            new_errors(folded, keyed, _starts(pl), picked=key is not None),
        ),
    ).fetchone()
    conn.execute("UPDATE practice_attempt SET last_active_at = now() WHERE id = %s", (attempt_id,))
    if judged:
        _score(conn, a, row, pl["options"])
        a = _finish(conn, a)
    return _answer(conn, a, row)


_ENDED = {"ended": "ended", "stopped": "been stopped", "passed": "ended", "failed": "ended"}


def _starts(pl: dict) -> list[str]:
    """The readings a line showed, as shown (a plant included), read with today's rules:
    none on a line shown blank."""
    return [] if pl["blank"] else [tx.normalize(o["text"]) for o in pl["options"]]


def _touches(a: int, b: int, j: list[int]) -> bool:
    """Whether span ``[a, b)`` meets span ``j``: overlapping, for two runs; touching
    counts where either is a gap (an empty span)."""
    if a < b and j[0] < j[1]:
        return a < j[1] and j[0] < b
    return a <= j[1] and j[0] <= b


def marked(saved: str, key: str, starts: list[str], *, picked: bool = False) -> list[dict]:
    """``differences(saved, key)``, each with ``new``: whether it is a new error (module
    docstring). Compared in the save's own positions (orchestrator, 2026-12-15): a
    difference is new only where the save also differs from every reading in ``starts``
    (its span in the save meets one of the save's differences from each reading), so
    where the save keeps what some reading has, it is not. With no reading (a line shown
    blank, or none to show), every difference is new; a reading picked as shown
    (``picked``) makes none. Where an alignment is ambiguous (a run of repeated letters),
    this errs toward no new error: a change there beside a reading's own error can be
    read as kept from it."""
    per = [[d["saved"] for d in differences(saved, r)] for r in starts]

    def new(d: dict) -> bool:
        return not picked and all(
            any(_touches(a, b, d["saved"]) for a, b in spans) for spans in per
        )

    return [{**d, "new": new(d)} for d in differences(saved, key)]


def new_errors(saved: str, key: str, starts: list[str], *, picked: bool = False) -> int:
    """The new errors in ``saved`` against ``key`` (``marked``)."""
    return sum(d["new"] for d in marked(saved, key, starts, picked=picked))


def _score(conn: psycopg.Connection, a: dict, s: dict, options: list[dict]) -> None:
    """The plant on a line, scored on its first save as ``claims.score_plants`` scores
    one (against the option picked or, typed, the closest; the save folded, before the
    ``՚ի`` rule), and caught whenever the save matches the key. A practice miss alerts no
    one: it counts in the person's set, not in the plant-miss window."""
    p = conn.execute(
        "SELECT * FROM practice_plant WHERE attempt = %s AND region = %s",
        (a["id"], s["region"]),
    ).fetchone()
    if p is None:
        return
    submitted = tx.fold(s["raw_text"])
    o = next((o for o in options if o["key"] == s["pick"]), None) or rd.closest(options, submitted)
    pos = p["at"][o["key"]]
    plant = plants.Plant(p["type"], pos, p["original"], p["planted"])
    got = s["correct"] or plants.caught(o["text"], plant, submitted)
    conn.execute(
        "UPDATE practice_plant SET caught = %s, shown = %s, shown_pos = %s, scored_at = now() "
        "WHERE attempt = %s AND region = %s",
        (got, o["text"], pos, a["id"], s["region"]),
    )


def _finish(conn: psycopg.Connection, a: dict) -> dict:
    """End an active attempt once every line that counts (``_COUNTED``) has a first
    save, and judge its set (``_judge``)."""
    if a["state"] != "active":
        return a
    left = conn.execute(
        "SELECT count(*) AS n FROM practice_line pl WHERE pl.attempt = %s AND "
        + _COUNTED.format(t="pl")
        + " AND NOT EXISTS (SELECT 1 FROM practice_save s WHERE s.attempt = pl.attempt "
        "AND s.region = pl.region)",
        (a["id"],),
    ).fetchone()["n"]
    if left:
        return a
    a = conn.execute(
        "UPDATE practice_attempt SET state = 'ended', ended_at = now() WHERE id = %s RETURNING *",
        (a["id"],),
    ).fetchone()
    if a["set_id"] is not None:
        _judge(conn, a["set_id"])
    return a


def _tally(conn: psycopg.Connection, set_id: int, *, best: bool = False) -> dict:
    """A set's counts over its ended attempts, the lines that counted when each ended:
    new errors in first saves, plants scored and caught. ``best``: the best case for the
    lines flagged and not ruled on, their new errors left out and their plants caught (as
    ``key-fixed`` could make them); else every line as it was judged."""
    skip = " AND NOT " + _DISPUTED.format(t="x") if best else ""
    new = conn.execute(
        f"""SELECT coalesce(sum(x.new_errors), 0) AS n FROM practice_save x
            JOIN practice_attempt a ON a.id = x.attempt
            WHERE a.set_id = %s AND a.state = 'ended' AND x.judged
              AND {_COUNTED_AT.format(t="x", at="a.ended_at")}{skip}""",
        (set_id,),
    ).fetchone()["n"]
    caught = f"x.caught OR {_DISPUTED.format(t='x')}" if best else "x.caught"
    p = conn.execute(
        f"""SELECT count(*) AS scored, count(*) FILTER (WHERE {caught}) AS caught
            FROM practice_plant x JOIN practice_attempt a ON a.id = x.attempt
            WHERE a.set_id = %s AND a.state = 'ended' AND x.scored_at IS NOT NULL
              AND {_COUNTED_AT.format(t="x", at="a.ended_at")}""",
        (set_id,),
    ).fetchone()
    return {"new_errors": int(new), "plants": p["scored"], "caught": p["caught"]}


def passes(t: dict) -> bool:
    """A set's rule (maintainer, 2026-12-15): no new error, and at least half the plants
    caught over the set (caught × 2 ≥ scored)."""
    return t["new_errors"] == 0 and 2 * t["caught"] >= t["plants"]


def _judge(conn: psycopg.Connection, set_id: int, *, ruled: bool = False) -> dict:
    """Judge a set on what it holds now (module docstring): ``failed`` as soon as a new
    error not in dispute is in it; else ``active`` while a page of it hasn't ended; else
    ``passed`` when it passes with the disputed lines as they are, ``failed`` when it
    fails even in their best case (their new errors left out, their plants caught), and
    ``pending`` (the maintainer's ruling decides) otherwise. A flag never reopens a set
    that has failed; a ruling (``ruled``) re-scores it as if the key had been right from
    the start (maintainer, 2026-12-15): it may pass, or, with no new error left even
    counting the flags still unruled as judged, reopen (``active``), with no alert, the person's newer open set stopped, and it no longer
    counts as failed; failing again alerts again. Passing makes the contributor
    ``trained``; a set failing alerts the maintainer once (``practice set failed``,
    saying whether it blocks them or no page is left). A set that ends stops its pages
    still open or paused (a ruling can end it while the next page is open). A set passed or stopped
    (an admin's trust change) stays so. A short set passed makes them ``provisional``
    instead (module docstring, "Trust"). All of it on the set's book."""
    s = conn.execute("SELECT * FROM practice_set WHERE id = %s FOR UPDATE", (set_id,)).fetchone()
    if s["state"] in ("passed", "stopped"):
        return s
    ended = {
        r["page"]
        for r in conn.execute(
            "SELECT page FROM practice_attempt WHERE set_id = %s AND state = 'ended'", (set_id,)
        )
    }
    strict, lenient = _tally(conn, set_id), _tally(conn, set_id, best=True)
    if lenient["new_errors"]:
        state = "failed"
    elif not set(s["pages"]) <= ended:
        state = "active"
    elif passes(strict):
        state = "passed"
    elif not passes(lenient):
        state = "failed"
    else:
        state = "pending"
    # a failed set reopens only on a ruling, and only when it holds no new error with every
    # flag still unruled counted as judged (``strict``): one whose result still turns on
    # an unruled flag stays failed until that flag is ruled (#154 review). A flag alone
    # never reopens it. It may also pass, which ``strict`` decides too.
    reopened = ruled and s["state"] == "failed" and state == "active" and not strict["new_errors"]
    if s["state"] == "failed" and state != "passed" and not reopened:
        state = "failed"
    if reopened:
        # re-scored as if the key had been right: the person carries on with this set,
        # and a newer one they began meanwhile stops (no try), as a pass stops it
        conn.execute(
            "UPDATE practice_attempt SET state = 'stopped', ended_at = now() "
            "WHERE state = ANY(%s) AND set_id IN (SELECT id FROM practice_set "
            "WHERE contributor = %s AND book = %s AND id <> %s "
            "AND state IN ('active', 'pending'))",
            (list(OPEN), s["contributor"], s["book"], set_id),
        )
        conn.execute(
            "UPDATE practice_set SET state = 'stopped', ended_at = now() "
            "WHERE contributor = %s AND book = %s AND id <> %s AND state IN ('active', 'pending')",
            (s["contributor"], s["book"], set_id),
        )
    verdict = {**strict, "pages": sorted(ended)}  # the counts with every line as it is
    s = conn.execute(
        "UPDATE practice_set SET state = %s, verdict = %s, "
        "ended_at = CASE WHEN %s = 'active' THEN NULL "
        "ELSE coalesce(ended_at, now()) END, alerted = alerted AND NOT %s "
        "WHERE id = %s RETURNING *",
        (state, json.dumps(verdict), state, reopened, set_id),
    ).fetchone()
    if state in ("passed", "failed"):
        conn.execute(
            "UPDATE practice_attempt SET state = 'stopped', ended_at = now() "
            "WHERE set_id = %s AND state = ANY(%s)",
            (set_id, list(OPEN)),
        )
    if state == "passed":  # a short set: provisional, until real work decides (``verify``)
        trust = "provisional" if s["short"] else "trained"
        set_trust(conn, s["contributor"], trust, "practice", book=s["book"])
    elif state == "failed" and not s["alerted"]:
        me = conn.execute("SELECT * FROM contributor WHERE id = %s", (s["contributor"],)).fetchone()
        st = status(conn, me, s["book"])
        claims.alert(
            conn,
            "practice set failed",
            me["id"],
            s["book"],
            None,
            {
                "practice_set": s["id"],
                "n": s["n"],
                **{k: strict[k] for k in ("new_errors", "plants", "caught")},
                "blocked": st["state"] == "blocked",
                "no_pages_left": st["state"] == "waiting",
            },
        )
        s = conn.execute(
            "UPDATE practice_set SET alerted = true WHERE id = %s RETURNING *", (set_id,)
        ).fetchone()
    return s


def _answer(conn: psycopg.Connection, a: dict, s: dict) -> dict:
    """A save as the screen gets it, with the feedback: whether it matches the key, the
    key (read with today's rules), every place the save differs from it (``diffs``,
    each with ``new``, a new error, and its poorly printed letter: ``worn``), the new
    errors counted (``new_errors``), the line's plant once scored, and the line's dispute
    (``dispute``: ``{ruling}``, or None; ``can_dispute``: its first save differs from the
    key and it can still be flagged)."""
    k = conn.execute(
        "SELECT answer, worn FROM practice_key WHERE region = %s", (s["region"],)
    ).fetchone()
    keyed = tx.normalize(k["answer"])
    saved = claims.saved_text(s)
    correct = s["status"] == "done" and saved == keyed
    pl = conn.execute(
        "SELECT options, blank FROM practice_line WHERE attempt = %s AND region = %s",
        (s["attempt"], s["region"]),
    ).fetchone()
    diffs = worn(
        marked(saved, keyed, _starts(pl), picked=s["pick"] is not None), saved, keyed, k["worn"]
    )
    p = conn.execute(
        "SELECT p.*, r.line_id, %s::text AS status FROM practice_plant p "
        "JOIN region r ON r.region = p.region "
        "WHERE p.attempt = %s AND p.region = %s AND p.scored_at IS NOT NULL",
        (s["status"], s["attempt"], s["region"]),
    ).fetchone()
    first = conn.execute(
        "SELECT correct FROM practice_save WHERE attempt = %s AND region = %s AND judged",
        (s["attempt"], s["region"]),
    ).fetchone()
    d = conn.execute(
        "SELECT ruling FROM practice_dispute WHERE attempt = %s AND region = %s",
        (s["attempt"], s["region"]),
    ).fetchone()
    return {
        "client_id": str(s["client_id"]),
        "region": s["region"],
        "text": saved,
        "raw_text": s["raw_text"],
        "status": s["status"],
        "pick": s["pick"],
        "at": s["at"].isoformat(),
        "judged": s["judged"],
        "feedback": {
            "correct": correct,
            "first_correct": first["correct"],
            "key": keyed,
            "diffs": diffs,
            "new_errors": sum(x["new"] for x in diffs),
            "plant": None if p is None else claims.plant_view(p),
            "dispute": None if d is None else {"ruling": d["ruling"]},
            "can_dispute": d is None and not first["correct"] and _open_to(conn, a),
        },
        "attempt": summary(a),
    }


def differences(saved: str, key: str) -> list[dict]:
    """Every place ``saved`` differs from ``key``, in order: each changed run of
    characters as difflib's opcodes give it (the readings' differ, ``readings.marks``),
    with its span ``[start, end)`` in the save (``saved``) and in the key (``key``), and
    the key's words it falls in (``words``: first and last, counted from 1). An empty span
    is a gap: the run is missing from that side, so ``saved`` empty is a letter left out
    and ``key`` empty a letter the save has extra. The two sides of a run share no
    character (difflib matches any one they share), so nothing marked is a letter both
    have. A gap in the key counts in the word it touches, the word before it at a space."""
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, saved, key, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            continue
        words = (_word(key, j1), _word(key, max(j1, j2 - 1)))
        out.append({"saved": [i1, i2], "key": [j1, j2], "words": list(words)})
    return out


def worn(diffs: list[dict], saved: str, key: str, places: list[dict]) -> list[dict]:
    """``diffs`` (``differences(saved, key)``), each with ``worn``: the key's poorly
    printed letter ``{intended, looks_like}`` the run is, or None. A run is one when it
    is that one letter in the key, at its offset ``at``, and the save has the look-alike
    in its place; a place whose letter today's rules have moved (the key no longer has
    ``intended`` at ``at``) is skipped."""
    by_at = {p["at"]: p for p in places}
    out = []
    for d in diffs:
        (i1, i2), (j1, j2) = d["saved"], d["key"]
        p = by_at.get(j1) if j2 == j1 + 1 and i2 == i1 + 1 else None
        hit = p is not None and key[j1] == p["intended"] and saved[i1] == p["looks_like"]
        out.append(
            {
                **d,
                "worn": {"intended": p["intended"], "looks_like": p["looks_like"]} if hit else None,
            }
        )
    return out


def _word(text: str, i: int) -> int:
    """The word of ``text`` at index ``i``, counted from 1: the last word starting at or
    before it (so a space counts with the word before it)."""
    return max(1, sum(1 for m in re.finditer(r"\S+", text) if m.start() <= i))


# ------------------------------------------------------------------ "the key looks wrong"


def _open_to(conn: psycopg.Connection, a: dict) -> bool:
    """Whether a line of attempt ``a`` can still be flagged: it isn't paused (BA-11: it
    takes no flag until it is picked up), its set is the contributor's latest on its book,
    not passed or stopped, and they are still in practice there."""
    if a["set_id"] is None or a["state"] == "paused":
        return False
    row = conn.execute(
        """SELECT s.state, s.id = (SELECT max(id) FROM practice_set WHERE
                                   contributor = s.contributor AND book = s.book) AS latest
           FROM practice_set s WHERE s.id = %s""",
        (a["set_id"],),
    ).fetchone()
    trust = trust_of(conn, a["contributor"], a["book"])["trust"]
    return row["latest"] and trust == "practice" and row["state"] in (
        "active",
        "pending",
        "failed",
    )


def dispute(conn: psycopg.Connection, me: dict, attempt_id: int, region: str) -> dict:
    """Flag a line's key as looking wrong (module docstring): only a line whose first
    save differs from the key, while its set is still open to it (``_open_to``); again,
    the same answer. The maintainer is alerted (``practice key disputed``), and the set is
    judged again: the line counts for neither pass nor fail until the ruling. Answers
    with the line's latest save and its feedback."""
    claims.lock_person(conn, me)
    a = own(conn, me, attempt_id, for_update=True)
    first = conn.execute(
        "SELECT * FROM practice_save WHERE attempt = %s AND region = %s AND judged",
        (attempt_id, region),
    ).fetchone()
    if first is None:
        raise NotFound(f"{region} has no save on this practice page")
    had = conn.execute(
        "SELECT 1 FROM practice_dispute WHERE attempt = %s AND region = %s", (attempt_id, region)
    ).fetchone()
    if had is None:
        if first["correct"]:
            raise Invalid("your first save of this line matches the key")
        if a["state"] == "paused":
            raise Conflict(PAUSED)
        if not _open_to(conn, a):
            raise Conflict("this practice set has ended: its keys can't be flagged any more")
        raw = conn.execute(
            "SELECT raw FROM practice_key WHERE region = %s", (region,)
        ).fetchone()["raw"]
        d = conn.execute(
            "INSERT INTO practice_dispute (attempt, region, contributor, key_sha256) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (attempt_id, region, me["id"], shared_practice.key_version(raw)),
        ).fetchone()
        claims.alert(
            conn,
            "practice key disputed",
            me["id"],
            a["book"],
            a["page"],
            {"practice_attempt": attempt_id, "region": region, "dispute": d["id"]},
        )
        if a["state"] == "ended":
            _judge(conn, a["set_id"])
    return _answer(conn, a, _latest(conn, attempt_id, region))


def disputes(
    conn: psycopg.Connection, *, open_only: bool = True, book: str | None = None
) -> list[dict]:
    """The flagged keys, oldest first (``open_only``: not yet ruled on; ``book``: of that
    book only): ``{id, line_id, book, page, contributor, attempt, set, at, ruling, note,
    key_changed}`` (``key_changed``: the key has been reloaded with another text since it
    was flagged). No key text."""
    out = []
    for r in conn.execute(
        """SELECT d.*, r.line_id, r.book, r.page, a.set_id, k.raw FROM practice_dispute d
           JOIN region r ON r.region = d.region
           JOIN practice_attempt a ON a.id = d.attempt
           LEFT JOIN practice_key k ON k.region = d.region
           WHERE (NOT %(open)s OR d.ruling IS NULL)
             AND (%(book)s::text IS NULL OR r.book = %(book)s) ORDER BY d.id""",
        {"open": open_only, "book": book},
    ):
        out.append(
            {
                "id": r["id"],
                "line_id": r["line_id"],
                "book": r["book"],
                "page": r["page"],
                "contributor": r["contributor"],
                "attempt": r["attempt"],
                "set": r["set_id"],
                "at": r["at"].isoformat(),
                "ruling": r["ruling"],
                "note": r["note"],
                "key_changed": r["raw"] is not None
                and shared_practice.key_version(r["raw"]) != r["key_sha256"],
            }
        )
    return out


def rule(
    conn: psycopg.Connection,
    dispute_id: int,
    ruling: str,
    note: str | None = None,
    *,
    book: str | None = None,
) -> dict:
    """The maintainer's ruling on a flagged key: ``key-right`` (the line counts as it
    was judged), or ``key-fixed``, refused until the key has been reloaded with another
    text (``load-practice``), which judges the line's saves in that attempt again against
    the key as it is now (right or not, the new errors, its plant). Then the set is judged
    again (``_judged_now``). The contributor's row is locked first, as a start, a save
    and a flag lock it (``claims.lock_person``). ``book``: refused unless the dispute is
    of that book (the command line names the book it means)."""
    if ruling not in RULINGS:
        raise Invalid(f"unknown ruling {ruling!r}; expected one of {RULINGS}")
    who = conn.execute(
        "SELECT d.contributor, a.book FROM practice_dispute d "
        "JOIN practice_attempt a ON a.id = d.attempt WHERE d.id = %s",
        (dispute_id,),
    ).fetchone()
    if who is None:
        raise NotFound(f"no practice dispute {dispute_id}")
    if book is not None and who["book"] != book:
        raise Conflict(f"dispute {dispute_id} is on a {who['book']} practice page, not {book}")
    claims.lock_person(conn, {"id": who["contributor"]})
    d = conn.execute(
        "SELECT * FROM practice_dispute WHERE id = %s FOR UPDATE", (dispute_id,)
    ).fetchone()
    if d["ruling"] is not None:
        raise Conflict(f"dispute {dispute_id} was ruled {d['ruling']} already")
    a = conn.execute("SELECT * FROM practice_attempt WHERE id = %s", (d["attempt"],)).fetchone()
    if ruling == "key-fixed":
        k = conn.execute(
            "SELECT answer, raw FROM practice_key WHERE region = %s", (d["region"],)
        ).fetchone()
        if k is None or shared_practice.key_version(k["raw"]) == d["key_sha256"]:
            raise Conflict(
                "the key is the one flagged: fix it in the private key file, verify it and "
                "load it again (load-practice), then rule key-fixed"
            )
        keyed = tx.normalize(k["answer"])
        pl = conn.execute(
            "SELECT options, blank FROM practice_line WHERE attempt = %s AND region = %s",
            (d["attempt"], d["region"]),
        ).fetchone()
        for s in conn.execute(
            "SELECT * FROM practice_save WHERE attempt = %s AND region = %s ORDER BY id",
            (d["attempt"], d["region"]),
        ).fetchall():
            saved = claims.saved_text(s)
            s = conn.execute(
                "UPDATE practice_save SET correct = %s, new_errors = %s WHERE id = %s "
                "RETURNING *",
                (
                    saved == keyed,
                    new_errors(saved, keyed, _starts(pl), picked=s["pick"] is not None),
                    s["id"],
                ),
            ).fetchone()
            if s["judged"]:
                _score(conn, a, s, pl["options"])
    conn.execute(
        "UPDATE practice_dispute SET ruling = %s, note = %s, ruled_at = now() WHERE id = %s",
        (ruling, note, dispute_id),
    )
    out = {"dispute": dispute_id, "ruling": ruling, "set": a["set_id"], "set_state": None}
    if a["set_id"] is not None and _judged_now(conn, a["set_id"]):
        out["set_state"] = _judge(conn, a["set_id"], ruled=True)["state"]
    return out


def _judged_now(conn: psycopg.Connection, set_id: int) -> bool:
    """Whether a ruling judges set ``set_id`` again: its contributor is in practice on
    its book and the set began since their trust there was last set. A failed set that is
    no longer their latest can still pass this way, which makes them trained (or
    provisional) and stops their newer set."""
    s = conn.execute("SELECT * FROM practice_set WHERE id = %s", (set_id,)).fetchone()
    t = trust_of(conn, s["contributor"], s["book"])
    return t["trust"] == "practice" and s["started_at"] >= t["trust_at"]


# ------------------------------------------------------------------ the end of a page


def result(conn: psycopg.Connection, me: dict, attempt_id: int) -> dict:
    """The end of a practice page, once its attempt has ended: its lines that counted
    when it ended (``_COUNTED_AT``, as its set was judged) right on the first save, its
    new errors, their plants found or slipped by, its set (``{id, n, state, pages,
    new_errors, plants, caught, needed}``: ``needed``, the plants to catch for half of
    the set's, counting ``PLANTS`` for each page not yet ended), and where the
    contributor stands now (``status``, on the attempt's book; None once trained or
    provisional), with ``trust`` there."""
    a = own(conn, me, attempt_id)
    if a["state"] in OPEN:
        raise Conflict("the practice page isn't done yet")
    t = conn.execute(
        f"""SELECT count(*) AS lines, count(*) FILTER (WHERE correct) AS n_right,
                  coalesce(sum(new_errors), 0) AS new_errors,
                  coalesce(sum(seconds), 0) AS seconds
           FROM practice_save s WHERE attempt = %(a)s AND judged
             AND {_COUNTED_AT.format(t="s", at="%(ended)s")}""",
        {"a": attempt_id, "ended": a["ended_at"]},
    ).fetchone()
    found = [
        claims.plant_view(p)
        for p in conn.execute(
            f"""SELECT p.*, r.line_id, s.status FROM practice_plant p
               JOIN region r ON r.region = p.region
               LEFT JOIN practice_save s ON s.attempt = p.attempt AND s.region = p.region
                    AND s.judged
               WHERE p.attempt = %(a)s AND p.scored_at IS NOT NULL
                 AND {_COUNTED_AT.format(t="p", at="%(ended)s")}
               ORDER BY r.ord""",
            {"a": attempt_id, "ended": a["ended_at"]},
        )
    ]
    s = None
    if a["set_id"] is not None:
        row = conn.execute("SELECT * FROM practice_set WHERE id = %s", (a["set_id"],)).fetchone()
        tally = _tally(conn, row["id"])
        ended = {
            r["page"]
            for r in conn.execute(
                "SELECT page FROM practice_attempt WHERE set_id = %s AND state = 'ended'",
                (row["id"],),
            )
        }
        planned = tally["plants"] + PLANTS * len(set(row["pages"]) - ended)
        s = {
            "id": row["id"],
            "n": row["n"],
            "state": row["state"],
            "pages": row["pages"],
            **tally,
            "needed": (planned + 1) // 2,
        }
    me = conn.execute("SELECT * FROM contributor WHERE id = %s", (me["id"],)).fetchone()
    return {
        "attempt": summary(a),
        "lines": t["lines"],
        "right": t["n_right"],
        "new_errors": int(t["new_errors"]),
        "seconds": t["seconds"],
        "plants": found,
        "set": s,
        "trust": trust_of(conn, me["id"], a["book"])["trust"],
        "practice": status(conn, me, a["book"]),
    }


def report(conn: psycopg.Connection, contributor: int, book: str) -> dict:
    """Admins: a contributor's trust on ``book``, its changes, the claim of the book a
    change away from real work would release (``claim``: their active one, or None; the
    admin page asks before such a change), where a provisional contributor's check stands
    (``verification``), their practice sets on the book with their verdicts, every
    practice attempt there with each line's first save against the key (its new errors,
    and whether its key was flagged) and its plant (the admin may see keys), and their
    flagged keys there."""
    me = conn.execute("SELECT * FROM contributor WHERE id = %s", (contributor,)).fetchone()
    if me is None:
        raise NotFound(f"no contributor {contributor}")
    t = trust_of(conn, contributor, book)
    held = conn.execute(  # what set_trust releases
        "SELECT c.id, c.page, p.page_number FROM claim c "
        "JOIN page p ON p.book = c.book AND p.page = c.page "
        "WHERE c.contributor = %s AND c.book = %s AND c.state = 'active'",
        (contributor, book),
    ).fetchone()
    changes = [
        {
            "trust": r["trust"],
            "source": r["source"],
            "admin": r["admin"],
            "note": r["note"],
            "at": r["at"].isoformat(),
        }
        for r in conn.execute(
            "SELECT * FROM trust_change WHERE contributor = %s AND book = %s ORDER BY id",
            (contributor, book),
        )
    ]
    sets = [
        {
            "id": s["id"],
            "n": s["n"],
            "pages": s["pages"],
            "state": s["state"],
            "verdict": s["verdict"],
            "short": s["short"],
            "started_at": s["started_at"].isoformat(),
            "ended_at": None if s["ended_at"] is None else s["ended_at"].isoformat(),
        }
        for s in conn.execute(
            "SELECT * FROM practice_set WHERE contributor = %s AND book = %s ORDER BY id",
            (contributor, book),
        )
    ]
    attempts = []
    for a in conn.execute(
        "SELECT * FROM practice_attempt WHERE contributor = %s AND book = %s ORDER BY id",
        (contributor, book),
    ).fetchall():
        lines = []
        for r in conn.execute(
            """SELECT r.line_id, k.answer, s.raw_text, s.status, s.correct, s.new_errors,
                      s.seconds, d.id IS NOT NULL AS disputed, d.ruling
               FROM practice_line pl JOIN region r ON r.region = pl.region
               JOIN practice_key k ON k.region = pl.region
               LEFT JOIN practice_save s ON s.attempt = pl.attempt AND s.region = pl.region
                    AND s.judged
               LEFT JOIN practice_dispute d ON d.attempt = pl.attempt AND d.region = pl.region
               WHERE pl.attempt = %s ORDER BY pl.ord""",
            (a["id"],),
        ):
            lines.append(
                {
                    "line_id": r["line_id"],
                    "key": tx.normalize(r["answer"]),
                    "first": None if r["raw_text"] is None else tx.normalize(r["raw_text"]),
                    "status": r["status"],
                    "correct": r["correct"],
                    "new_errors": r["new_errors"],
                    "seconds": r["seconds"],
                    "disputed": r["disputed"],
                    "ruling": r["ruling"],
                }
            )
        plants_ = [
            {
                "line_id": p["line_id"],
                "type": p["type"],
                "original": p["original"],
                "planted": p["planted"],
                "caught": p["caught"],
            }
            for p in conn.execute(
                "SELECT p.*, r.line_id FROM practice_plant p JOIN region r USING (region) "
                "WHERE p.attempt = %s ORDER BY r.ord",
                (a["id"],),
            )
        ]
        attempts.append(
            {
                **summary(a),
                "started_at": a["started_at"].isoformat(),
                "ended_at": None if a["ended_at"] is None else a["ended_at"].isoformat(),
                "lines": lines,
                "plants": plants_,
            }
        )
    return {
        "contributor": contributor,
        "book": book,
        "trust": t["trust"],
        "trust_at": t["trust_at"].isoformat(),
        "practice": status(conn, me, book),
        "verification": verification(conn, contributor, book),
        "claim": None if held is None else dict(held),
        "changes": changes,
        "sets": sets,
        "attempts": attempts,
        "disputes": [
            d
            for d in disputes(conn, open_only=False, book=book)
            if d["contributor"] == contributor
        ],
    }


# ------------------------------------------------------------------ the check after a short set


def provisional_pages(conn: psycopg.Connection, contributor: int, book: str) -> list[dict]:
    """The pages of ``book`` a contributor provisional there has finished since: their
    claims of it taken since its ``trust_at`` and done, in the order finished, each
    ``{page, page_number, pass}``: a page released or lapsed is not finished. Either pass:
    pass-B pages, once pass B is built, would count toward ``PROVISIONAL_PAGES`` and be
    listed, to be decided then. None are requeued on a failed check; the maintainer
    decides (maintainer, 2026-12-23), with ``labeler.cli requeue-provisional``
    (``labeler.requeue``). A requeued page is not done, so it leaves this list."""
    return [
        dict(r)
        for r in conn.execute(
            f"""SELECT c.page, p.page_number, c.pass FROM claim c
                JOIN page p ON p.book = c.book AND p.page = c.page
                JOIN contributor k ON k.id = c.contributor
                WHERE c.contributor = %(c)s AND c.book = %(book)s AND c.state = 'done'
                  AND c.claimed_at >= {TRUST_AT_SQL.format(k='k')}
                ORDER BY c.ended_at, c.id""",
            {"c": contributor, "book": book},
        )
    ]


def verification(conn: psycopg.Connection, contributor: int, book: str) -> dict | None:
    """Where a contributor ``provisional`` on ``book`` stands (None for anyone else):
    their first ``VERIFY_PLANTS`` checked plants in real work on the book since its
    ``trust_at`` (claims' plants and answered known-answer items, ``caught`` not null:
    ``claims.PERSON_PLANTS``), ``{book, checked, caught, of, needed, pages}``
    (``needed``: the plants to catch, half of ``of``; ``pages``: how many pages they have
    finished there since, ``provisional_pages``). For admins: home shows the person only
    that a check is under way (maintainer, 2026-12-23)."""
    t = trust_of(conn, contributor, book)
    if t["trust"] != "provisional":
        return None
    got = [
        r["caught"]
        for r in conn.execute(
            f"""SELECT w.caught FROM {claims.PERSON_PLANTS} w
                JOIN region g ON g.region = w.region
                WHERE w.contributor = %s AND g.book = %s AND w.caught IS NOT NULL
                  AND w.scored_at >= %s
                ORDER BY w.scored_at, w.claim, w.region LIMIT %s""",
            (contributor, book, t["trust_at"], VERIFY_PLANTS),
        )
    ]
    return {
        "book": book,
        "checked": len(got),
        "caught": sum(got),
        "of": VERIFY_PLANTS,
        "needed": (VERIFY_PLANTS + 1) // 2,
        "pages": len(provisional_pages(conn, contributor, book)),
    }


def verify(conn: psycopg.Connection, contributor: int, book: str) -> dict | None:
    """Judge a provisional contributor's check on ``book`` (module docstring, "Trust"),
    when a claim of theirs is done (``claims.score_plants``) or a known-answer item is
    answered (``known.answer``; their row locked by then, ``claims.lock_person``). At
    ``VERIFY_PLANTS`` checked, the set's bar (``passes``: caught × 2 ≥ checked) makes
    them ``trained``; failing it, or once too many misses make it unreachable, sends them
    back to ``practice`` on the book (their active claim there released, as any change
    away from real work), with an alert (``provisional check failed``) that lists the
    pages they finished while provisional (``provisional_pages``: none is requeued, the
    maintainer decides: ``labeler.requeue``), and their next set is the full one (``set_size``). Both changes
    are recorded with source ``verification``. While it is open, once they have finished
    ``PROVISIONAL_PAGES`` pages there, the maintainer is alerted, once per person and
    book (``provisional check open``); nothing else changes. Returns the check
    (``verification``) with ``state`` ``passed``, ``failed`` or ``open``; None when they
    aren't provisional."""
    v = verification(conn, contributor, book)
    if v is None:
        return None
    # the bar over all VERIFY_PLANTS, were every plant still to come caught
    best = VERIFY_PLANTS - (v["checked"] - v["caught"])
    reachable = passes({"new_errors": 0, "plants": VERIFY_PLANTS, "caught": best})
    if reachable and v["checked"] < VERIFY_PLANTS:
        if v["pages"] >= PROVISIONAL_PAGES and not conn.execute(
            "SELECT 1 FROM alert WHERE kind = 'provisional check open' AND contributor = %s "
            "AND book = %s",
            (contributor, book),
        ).fetchone():
            claims.alert(
                conn,
                "provisional check open",
                contributor,
                book,
                None,
                {**{k: v[k] for k in ("book", "pages", "checked", "caught", "of")},
                 "bound": PROVISIONAL_PAGES},
            )
        return {**v, "state": "open"}
    if reachable:  # all checked: the bar is met
        set_trust(conn, contributor, "trained", "verification", book=book)
        return {**v, "state": "passed"}
    pages = provisional_pages(conn, contributor, book)  # before trust_at moves
    set_trust(conn, contributor, "practice", "verification", book=book)
    claims.alert(
        conn,
        "provisional check failed",
        contributor,
        book,
        None,
        {**{k: v[k] for k in ("book", "checked", "caught", "of")}, "pages": pages},
    )
    return {**v, "state": "failed"}


def image_page(conn: psycopg.Connection, me: dict, attempt_id: int) -> tuple[str, int]:
    a = own(conn, me, attempt_id)
    return a["book"], a["page"]
