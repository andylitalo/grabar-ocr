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
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import psycopg
from grabar_shared import text as tx

from .config import LEASE
from .errors import Conflict, Forbidden, Invalid, NotFound

PASS_A, PASS_B = "A", "B"
STATUSES = ("done", "illegible", "bad-crop", "invalid")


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
            "SELECT 1 FROM claim WHERE page = %s AND pass = %s AND id > %s",
            (c["page"], c["pass"], c["id"]),
        ).fetchone()
        is not None
    )


def claim(
    conn: psycopg.Connection, me: dict, page: int | None = None, lease: timedelta = LEASE
) -> dict:
    """Claim ``page``, or the next free page, for pass A; my active claim if I already
    hold that page. One page at a time per person. Returning to my own lapsed or
    released page that nobody has claimed since resumes my claim, lines and all;
    otherwise a claim starts fresh from the prefill."""
    lapse_expired(conn)
    mine = _active(conn, me)
    if mine:
        if page is None or page == mine["page"]:
            return _renew(conn, mine["id"], lease)
        raise Conflict(f"finish or release page {mine['page']} first")
    if page is None:
        page = _next_free(conn, me)
    else:
        if (
            conn.execute("SELECT 1 FROM page WHERE page = %s FOR UPDATE", (page,)).fetchone()
            is None
        ):
            raise NotFound(f"no page {page}")
        held = _held(conn, page)
        if held:
            raise Conflict(f"page {page} is {'being labeled' if held == 'active' else 'done'}")
    last = conn.execute(
        "SELECT * FROM claim WHERE page = %s AND pass = %s ORDER BY id DESC LIMIT 1", (page, PASS_A)
    ).fetchone()
    if last and last["contributor"] == me["id"]:  # nobody has claimed it since: resume
        conn.execute(
            "UPDATE claim SET state = 'active', ended_at = NULL WHERE id = %s", (last["id"],)
        )
        _refresh_package(conn, last["id"], page)
        return _renew(conn, last["id"], lease)
    try:
        new = conn.execute(
            "INSERT INTO claim (page, pass, contributor, lease_until) "
            "VALUES (%s, %s, %s, now() + %s) RETURNING *",
            (page, PASS_A, me["id"], lease),
        ).fetchone()
    except psycopg.errors.UniqueViolation:  # my own claim from another tab, at the same time
        raise Conflict("you already hold a page: reload") from None
    _refresh_package(conn, new["id"], page)
    return new


def _refresh_package(conn: psycopg.Connection, claim_id: int, page: int) -> None:
    """Slice 1: the package is every live line of the page, prefilled with its reading.
    On a resume, lines whose regions were retired meanwhile drop out (their saves stay)
    and their successors come in. PR D replaces this once a package is a subset of the
    page (flagged, audit and blank lines, plants): it must not add every live line."""
    conn.execute(
        "DELETE FROM claim_line cl USING region r WHERE cl.claim = %s AND r.region = cl.region "
        "AND r.state <> 'live'",
        (claim_id,),
    )
    conn.execute(
        "INSERT INTO claim_line (claim, region, ord, kind, prefill) "
        "SELECT %s, region, ord, 'flagged', prefill FROM region "
        "WHERE page = %s AND state = 'live' ON CONFLICT DO NOTHING",
        (claim_id, page),
    )


def _renew(conn: psycopg.Connection, claim_id: int, lease: timedelta) -> dict:
    """Any activity renews an active claim's lease ("Claims")."""
    return conn.execute(
        "UPDATE claim SET last_active_at = now(), lease_until = now() + %s "
        "WHERE id = %s RETURNING *",
        (lease, claim_id),
    ).fetchone()


def _held(conn: psycopg.Connection, page: int) -> str | None:
    """The state of the page's pass-A claim that holds it (active or done), if any."""
    row = conn.execute(
        "SELECT state FROM claim WHERE page = %s AND pass = %s AND state IN ('active', 'done')",
        (page, PASS_A),
    ).fetchone()
    return row["state"] if row else None


def _next_free(conn: psycopg.Connection, me: dict) -> int:
    """The next free page, locked. ``SKIP LOCKED`` passes over pages others are claiming
    right now; a page whose claim committed after this query's snapshot is locked but
    held, so it is skipped too and the next one tried."""
    skip: list[int] = []
    while True:
        row = conn.execute(
            """SELECT p.page FROM page p
               WHERE NOT EXISTS (SELECT 1 FROM claim c WHERE c.page = p.page AND c.pass = %(pass)s
                                 AND c.state IN ('active', 'done'))
                 AND NOT EXISTS (SELECT 1 FROM claim c WHERE c.page = p.page AND c.pass = %(pass)s
                                 AND c.state = 'released' AND c.contributor = %(me)s)
                 AND p.page <> ALL(%(skip)s)
               ORDER BY p.requeued_at DESC NULLS LAST, p.priority DESC, p.page
               LIMIT 1 FOR UPDATE SKIP LOCKED""",
            {"pass": PASS_A, "me": me["id"], "skip": skip},
        ).fetchone()
        if row is None:
            raise NotFound("no free page")
        if _held(conn, row["page"]) is None:
            return row["page"]
        skip.append(row["page"])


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
    order. Package lines carry this claim's prefill and its latest save; the others show
    their text in grey. A line's kind (flagged, audit) never leaves the server. Opening
    an active claim renews its lease."""
    lapse_expired(conn)
    c = own(conn, me, claim_id)
    if c["state"] == "active":
        _refresh_package(conn, claim_id, c["page"])
        c = _renew(conn, claim_id, lease)
    p = conn.execute("SELECT * FROM page WHERE page = %s", (c["page"],)).fetchone()
    rows = conn.execute(
        """SELECT r.region, r.line_id, r.ord, r.boundary, r.bbox, r.prefill AS machine,
                  cl.region IS NOT NULL AS in_package, cl.prefill,
                  s.client_id, s.text, s.status, s.at
           FROM region r
           LEFT JOIN claim_line cl ON cl.claim = %(c)s AND cl.region = r.region
           LEFT JOIN LATERAL (SELECT * FROM submission s WHERE s.claim = %(c)s
                              AND s.region = r.region ORDER BY s.id DESC LIMIT 1) s ON true
           WHERE r.page = %(page)s AND r.state = 'live'
           ORDER BY r.ord""",
        {"c": claim_id, "page": c["page"]},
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
            line["prefill"] = r["prefill"]
            line["saved"] = (
                None
                if r["client_id"] is None
                else {
                    "client_id": str(r["client_id"]),
                    "text": r["text"],
                    "status": r["status"],
                    "at": r["at"].isoformat(),
                }
            )
        else:
            line["text"] = r["machine"]
        lines.append(line)
    return {
        "claim": summary(c),
        "page": {
            "page": p["page"],
            "page_number": p["page_number"],
            "width": p["width"],
            "height": p["height"],
            "section_titles": p["section_titles"],
        },
        "lines": lines,
    }


def summary(c: dict) -> dict:
    return {
        "id": c["id"],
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
        "UPDATE claim SET state = 'released', ended_at = now() WHERE id = %s " "RETURNING *",
        (claim_id,),
    ).fetchone()
    conn.execute("UPDATE page SET requeued_at = now() WHERE page = %s", (c["page"],))
    return summary(c)


def save(
    conn: psycopg.Connection,
    me: dict,
    claim_id: int,
    region: str,
    *,
    client_id: str,
    text: str,
    status: str,
    seconds: float | None = None,
    lease: timedelta = LEASE,
) -> dict:
    """Save one line of a claim (module docstring: the save race). ``text`` is folded
    (``grabar_shared.text.fold``) and kept raw beside it; a ``done`` line with a
    character outside the allowlist is refused (422, naming it). A retry with the same
    ``client_id`` returns the first save."""
    if status not in STATUSES:
        raise Invalid(f"unknown status {status!r}; expected one of {STATUSES}")
    try:
        client_id = str(uuid.UUID(client_id))
    except ValueError:
        raise Invalid("client_id must be a UUID") from None
    first = _by_client_id(conn, client_id)
    if first is not None:
        return _retry(first, me, claim_id, region)
    r = conn.execute("SELECT state FROM region WHERE region = %s FOR SHARE", (region,)).fetchone()
    if r is None:
        raise NotFound(f"no region {region}")
    if r["state"] != "live":
        raise Conflict("this line changed shape since it was shown: reload the page")
    c = own(conn, me, claim_id, for_update=True)
    if c["state"] == "active" and c["lease_until"] < _now(conn):
        raise Conflict("this page's claim ran out: reload")
    if c["state"] not in ("active", "done"):
        raise Conflict(f"this page's claim was {c['state']}: reload")
    if (
        c["state"] == "done"
        and conn.execute(
            "SELECT 1 FROM claim WHERE page = %s AND pass = %s", (c["page"], PASS_B)
        ).fetchone()
    ):
        raise Conflict("pass B has started on this page: it can't be changed now")
    if (
        conn.execute(
            "SELECT 1 FROM claim_line WHERE claim = %s AND region = %s", (claim_id, region)
        ).fetchone()
        is None
    ):
        raise NotFound(f"{region} is not a line of this page's package")
    folded = tx.fold(text)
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
        "status, seconds) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (client_id) DO NOTHING RETURNING *",
        (client_id, claim_id, region, me["id"], c["pass"], folded, text, status, seconds),
    ).fetchone()
    if row is None:  # the same client_id committed meanwhile
        return _retry(_by_client_id(conn, client_id), me, claim_id, region)
    if c["state"] == "active":
        left = conn.execute(
            "SELECT count(*) AS n FROM claim_line cl JOIN region r USING (region) "
            "WHERE cl.claim = %s AND r.state = 'live' AND NOT EXISTS "
            "(SELECT 1 FROM submission s WHERE s.claim = cl.claim AND s.region = cl.region)",
            (claim_id,),
        ).fetchone()["n"]
        c = conn.execute(
            "UPDATE claim SET last_active_at = now(), lease_until = now() + %s, "
            "state = CASE WHEN %s = 0 THEN 'done' ELSE state END, "
            "ended_at = CASE WHEN %s = 0 THEN now() ELSE ended_at END "
            "WHERE id = %s RETURNING *",
            (lease, left, left, claim_id),
        ).fetchone()
    return _record(row, c["state"])


def _now(conn: psycopg.Connection):
    return conn.execute("SELECT now() AS t").fetchone()["t"]


def _by_client_id(conn: psycopg.Connection, client_id: str) -> dict | None:
    return conn.execute(
        "SELECT s.*, c.state AS claim_state FROM submission s "
        "JOIN claim c ON c.id = s.claim WHERE s.client_id = %s",
        (client_id,),
    ).fetchone()


def _retry(first: dict, me: dict, claim_id: int, region: str) -> dict:
    if first["contributor"] != me["id"] or first["claim"] != claim_id or first["region"] != region:
        raise Conflict("client_id already used for another line")
    return _record(first, first["claim_state"])


def _record(s: dict, claim_state: str) -> dict:
    return {
        "client_id": str(s["client_id"]),
        "region": s["region"],
        "text": s["text"],
        "raw_text": s["raw_text"],
        "status": s["status"],
        "at": s["at"].isoformat(),
        "seconds": s["seconds"],
        "needs_review": tx.needs_review(s["text"]),
        "claim_state": claim_state,
    }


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


def search_pages(conn: psycopg.Connection, q: str = "", limit: int = 50) -> list[dict]:
    """Pages by PDF page, printed page number or section title, with whether each is
    free for pass A."""
    q = q.strip()
    rows = conn.execute(
        """SELECT p.page, p.page_number, p.section_titles,
                  (SELECT c.state FROM claim c WHERE c.page = p.page AND c.pass = %(pass)s
                   AND c.state IN ('active', 'done') LIMIT 1) AS held
           FROM page p
           WHERE %(q)s = '' OR p.page::text = %(q)s OR p.page_number = %(q)s
              OR p.section_titles::text ILIKE '%%' || %(q)s || '%%'
           ORDER BY p.page LIMIT %(limit)s""",
        {"q": q, "pass": PASS_A, "limit": limit},
    ).fetchall()
    return [
        {
            "page": r["page"],
            "page_number": r["page_number"],
            "section_titles": r["section_titles"],
            "state": {"active": "claimed", "done": "done"}.get(r["held"], "free"),
        }
        for r in rows
    ]
