"""Requeue the pages a failed provisional check lists (docs/backlog/second_book.md,
section 4, "Provisional rules", and "Order of work", step 5; maintainer, 2026-12-23):
``labeler.cli requeue-provisional``. Every function runs inside the caller's transaction.

**Which pages.** A failed check's alert (``provisional check failed``, raised by
``labeler.practice.verify``) lists the pages the person finished while provisional on its
book (``detail.pages``: page, printed number and pass). The command takes one alert by
id, or a contributor and a book, which takes every failed check's alert of theirs on the
book. Each page listed is mapped to the person's claim of it in that pass, done or
requeued: a done claim holds its page and pass, and a requeued page is never served to
its person again, nor claimed by them by number (``claims.claim``), so there is at most
one.

**What a requeue does** to a page's done claim: its state becomes ``requeued``, a
``requeue`` row records it (the claim, the alert, the admin who ran it, the note, when),
and the page goes to the front of its queue (``page.requeued_at``, as Can't Finish puts
it). Nothing else is written: no save, plant or line is changed or deleted. The reads
that take a page's work (its text, its audit, its items, the catch rate) take only done
claims, so a requeued claim's work stops counting where a released one's never did; the
reads of a person's own record (saves, time, plants) keep it:

- its saves stay recorded, in the private export's ``requeued_saves.jsonl`` and not in
  the public page files (maintainer, 2026-12-23), and give no line its text
  (``export.latest``, ``adjudicate._current``); their typo marks leave the public list;
- the page is free for its pass again (``claims._next_free``: no active or done claim),
  served first, and never to the person requeued, by number neither;
- its plants stay in the person's record (``claims.PERSON_PLANTS``: the failed check
  and the miss window keep them) but leave the book's catch rate
  (``adjudicate.counted_plants``: done claims only);
- its audit lines are drawn again by the page's next claim, from the same audit numbers
  (``region.u_audit``), so the audit sample is unchanged; the claim's own package lines
  leave the audit (``export.read_state``'s ``package``);
- the adjudication items opened from its saves close (``adjudicate.items``: done claims
  only); a lease held on one is refused at decision as changed (409).

**What is refused.** A page someone has built on since the person's claim: a pass-B
claim on it, a release that locked it (its text is published), a decision on one of its
lines, or a typo verdict on one. Each is listed with its reasons and nothing is done to
it: its lines are corrected through the admin's reports (#164). A page listed for pass B
is refused too: what pass B work by a provisional labeler means is decided when pass B
is built. Reports on its lines that no one has decided stay open, now against the line's
text without the person's work.

**A dry run by default.** ``execute`` False writes nothing and says what would be done;
a second run changes nothing (a requeued claim is reported as such).

**Locks.** The person's contributor row first (``claims.lock_person``: their claims and
saves wait), then each page row (``FOR NO KEY UPDATE``), before its claim and what was
built on it are read: a decision and a typo verdict take the page shared first
(``adjudicate.decide``, ``typo_review.judge``), so either the requeue sees them and
refuses the page, or they read the page after it (a decision finds its item gone, 409).
A dry run takes the same locks, held until its transaction ends.

**Run it once the revision that has it serves all traffic.** The revision before it
doesn't know the state: its ``claims.claim`` would resume a requeued claim by number,
and its next free page would serve the page back to the person requeued."""

from __future__ import annotations

import psycopg

from . import adjudicate, claims
from .errors import Invalid, NotFound

FAILED = "provisional check failed"
PASS_A, PASS_B = claims.PASS_A, claims.PASS_B


def _alerts(
    conn: psycopg.Connection, alert: int | None, contributor: int | None, book: str | None
) -> list[dict]:
    """The failed check's alert ``alert``, or every one of ``contributor`` on ``book``,
    oldest first; Invalid for an alert of another kind, NotFound for none."""
    if alert is not None:
        row = conn.execute("SELECT * FROM alert WHERE id = %s", (alert,)).fetchone()
        if row is None:
            raise NotFound(f"no alert {alert}")
        if row["kind"] != FAILED:
            raise Invalid(f"alert {alert} is a {row['kind']!r} alert, not a {FAILED!r} one")
        if book is not None and row["book"] != book:
            raise Invalid(f"alert {alert} is about {row['book']}, not {book} (--book)")
        return [row]
    rows = conn.execute(
        "SELECT * FROM alert WHERE kind = %s AND contributor = %s AND book = %s ORDER BY id",
        (FAILED, contributor, book),
    ).fetchall()
    if not rows:
        raise NotFound(f"no {FAILED!r} alert for contributor {contributor} on {book}")
    return rows


def _built_on(conn: psycopg.Connection, c: dict) -> list[str]:
    """Why claim ``c``'s page can't be requeued: what others have built on it since."""
    why = []
    if conn.execute(
        "SELECT 1 FROM claim WHERE book = %s AND page = %s AND pass = %s",
        (c["book"], c["page"], PASS_B),
    ).fetchone():
        why.append("pass B has started on it")
    released = claims.released_in(conn, c["book"], c["page"])
    if released is not None:
        why.append(f"published in release {released}")
    since = {"book": c["book"], "page": c["page"], "at": c["claimed_at"]}
    n = conn.execute(
        """SELECT count(*) AS n FROM decision d JOIN region r USING (region)
           WHERE r.book = %(book)s AND r.page = %(page)s AND d.at >= %(at)s""",
        since,
    ).fetchone()["n"]
    if n:
        why.append(f"{n} decision{'s' if n != 1 else ''} on its lines")
    n = conn.execute(
        """SELECT count(*) AS n FROM typo_verdict v JOIN region r USING (region)
           WHERE r.book = %(book)s AND r.page = %(page)s AND v.at >= %(at)s""",
        since,
    ).fetchone()["n"]
    if n:
        why.append(f"{n} typo verdict{'s' if n != 1 else ''} on its lines")
    return why


def _open_reports(conn: psycopg.Connection, book: str, page: int) -> int:
    """Reports on the page's lines no one has decided: they stay open."""
    return conn.execute(
        """SELECT count(*) AS n FROM report rp JOIN region r USING (region)
           WHERE r.book = %s AND r.page = %s
             AND NOT EXISTS (SELECT 1 FROM decision d WHERE d.item = 'report:' || rp.id)""",
        (book, page),
    ).fetchone()["n"]


def requeue(
    conn: psycopg.Connection,
    *,
    by: int,
    alert: int | None = None,
    contributor: int | None = None,
    book: str | None = None,
    note: str | None = None,
    execute: bool = False,
) -> dict:
    """Requeue the pages of a failed check (module docstring): ``alert``'s, or those of
    every failed check of ``contributor`` on ``book``. ``by``: the admin running it,
    recorded with each page requeued. Returns ``{alerts, contributor, book, executed,
    pages, counts}``, ``pages`` one entry per page listed, in the alerts' order:
    ``{alert, page, page_number, pass, claim, outcome}``, ``outcome`` ``requeued`` (or
    ``to requeue`` in a dry run, with ``open_items``, the adjudication items it closes,
    and ``open_reports``, the reports that stay open), ``already requeued``, ``refused``
    (with ``reasons``) or ``no done claim``."""
    if (alert is None) == (contributor is None):
        raise Invalid("name a failed check's alert, or a contributor and a book")
    admin = conn.execute("SELECT id, role FROM contributor WHERE id = %s", (by,)).fetchone()
    if admin is None or admin["role"] != "admin":
        raise Invalid("a requeue is run by an admin (--by)")
    found = _alerts(conn, alert, contributor, book)
    who, of = found[0]["contributor"], found[0]["book"]
    claims.lock_person(conn, {"id": who})
    items = None  # the open adjudication items, read once if a page is to be requeued
    pages, seen = [], set()
    for a in found:
        for p in a["detail"].get("pages", []):
            entry = {"alert": a["id"], **{k: p[k] for k in ("page", "page_number", "pass")}}
            key = (p["page"], p["pass"])
            if key in seen:  # listed again by a later check's alert: one entry is enough
                continue
            seen.add(key)
            pages.append(entry)
            conn.execute(
                "SELECT 1 FROM page WHERE book = %s AND page = %s FOR NO KEY UPDATE",
                (of, p["page"]),
            )
            c = conn.execute(
                "SELECT * FROM claim WHERE contributor = %s AND book = %s AND page = %s "
                "AND pass = %s AND state IN ('done', 'requeued') FOR UPDATE",
                (who, of, p["page"], p["pass"]),
            ).fetchone()
            entry["claim"] = None if c is None else c["id"]
            if c is None:
                entry["outcome"] = "no done claim"
                continue
            if c["state"] == "requeued":
                entry["outcome"] = "already requeued"
                continue
            reasons = (
                ["pass B work: decided when pass B is built"] if c["pass"] != PASS_A
                else _built_on(conn, c)
            )
            if reasons:
                entry.update(outcome="refused", reasons=reasons)
                continue
            if items is None:
                items = adjudicate.items(conn)
            entry["open_items"] = sum(
                1 for it in items
                if it["by"] == who and it["book"] == of and it["page"] == c["page"]
                and it["item"].startswith("audit:")
            )
            entry["open_reports"] = _open_reports(conn, of, c["page"])
            if not execute:
                entry["outcome"] = "to requeue"
                continue
            conn.execute("UPDATE claim SET state = 'requeued' WHERE id = %s", (c["id"],))
            conn.execute(
                "INSERT INTO requeue (claim, alert, admin, note) VALUES (%s, %s, %s, %s)",
                (c["id"], a["id"], by, note),
            )
            conn.execute(
                "UPDATE page SET requeued_at = now() WHERE book = %s AND page = %s",
                (of, c["page"]),
            )
            entry["outcome"] = "requeued"
    counts: dict[str, int] = {}
    for e in pages:
        counts[e["outcome"]] = counts.get(e["outcome"], 0) + 1
    return {
        "alerts": [a["id"] for a in found],
        "contributor": who,
        "book": of,
        "executed": execute,
        "pages": pages,
        "counts": counts,
    }
