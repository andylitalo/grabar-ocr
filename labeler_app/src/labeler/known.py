"""Known-answer items on the pick screen (docs/phase_12_hosted_labeler.md, "R1 design",
Part 1b; maintainer, 2026-12-11): D3's traps, moved into R1. Every function runs inside
the caller's transaction.

**The item.** A gold line (``gold``, with an answer) shown with two readings: the answer,
and the line's reading nearest to it that is wrong (``wrong_reading``: of the trio's and
the engines' readings, read with today's rules, by edit distance), so the item looks like
an ordinary change. Both carry the same plant in the part they share
(``plants.draw_shared``). A gold line whose readings are all right, or whose two readings
share no place for a plant, makes no item.

**Who gets one** (``draw``; orchestrator, 2026-12-11, beside the design). Any decider, but
only a gold line on a page whose pass A is done by someone else, as the lines of real
items are; never on a page they have claimed (any pass, released or lapsed too, as
``adjudicate._reviewers``), on a practice page (its key was shown as feedback), on a
page a release has published (``claims.RELEASED``: a gold line reviewed right has its
answer as its final text, public in the export; "R1 design", Part 3), or on a line they
decided; and each gold line at most once per decider (``known_item``'s
``UNIQUE (region, contributor)``). Afterwards the line never comes to them as a real item
(``adjudicate._mine``), its page is never served to them for review, in any pass
(``claims.CHECKED_PAGE``), and their Results name no line (``checks``).

**Blind** (orchestrator, 2026-12-11). ``adjudicate.next_item`` mixes them in: when a real
item is open to the decider, a known-answer item comes first with probability
``known_rate`` (``config``, 0.10), with at most one unanswered at a time (``pending``), of
either kind: a drawn check is a grown one (``labeler.grown``, "R1 design", Part 3) with
probability ``grown_share``. It
never comes when no real item is open, so the queue is never all checks. Home shows the
count of real items only, and names no line; the pick screen's item ``id`` is the lease's
random token, so nothing in the payload's fields or their order tells a check from an
item.

**Never a decision.** The export reads every ``decision`` row as the line's ``resolved``
text, so the answer stays in ``known_item``; the lease (``pick_lease``, item
``known:<id>``), the payload and the response look like any other item's. ``side`` records
which reading the answer was scored against (``answer`` or ``wrong``: the one picked, or
the one a typed line is closest to), beside whether the plant was undone.

**Scored like a plant** (``plants.caught``), against the option picked or, typed, the
one it is closest to (``readings.closest``), as ``claims.score_plants`` scores a pass-A
plant: picking either reading keeps the plant, typing the line can undo it, a tie is a
miss. A miss counts in the person's plant-miss window (``claims.PERSON_PLANTS``) and may
alert the maintainer (``claims.plant_misses``). Never in *c*: ``adjudicate.counted_plants``
reads ``plant`` only.
"""

from __future__ import annotations

import json
import random
from datetime import timedelta

import psycopg
from grabar_shared import text as tx

from . import plants, practice
from . import readings as rd
from .claims import RELEASED, chosen_book, config, plant_misses, plant_view
from .errors import Conflict

PREFIX = "known:"
SOURCES = ("answer", "wrong")  # an option's private src


def rate(conn: psycopg.Connection) -> float:
    """``known_rate`` from ``config`` (0 if the key is missing)."""
    return float(config(conn).get("known_rate", 0))


def wrong_readings(readings: dict, answer: str, n: int) -> list[str]:
    """The line's ``n`` distinct readings nearest the answer that are wrong: of the trio's
    readings, in corrector order, then the engines', each read with today's rules
    (``grabar_shared.text.normalize``), by edit distance (``plants.lev``) to ``answer``,
    the first on a tie. A reading with a character outside the allowlist is passed over:
    picking it would be refused. Fewer than ``n`` when the line has fewer; a grown check
    (``labeler.grown``) needs two."""
    seen: set[str] = set()
    ranked: list[tuple[int, int, str]] = []
    for group in ("trio", "engines"):
        for t in (readings.get(group) or {}).values():
            if not t:
                continue
            t = tx.normalize(t)
            if t == answer or t in seen or tx.unlisted(t):
                continue
            seen.add(t)
            ranked.append((plants.lev(t, answer), len(ranked), t))
    return [t for _, _, t in sorted(ranked)[:n]]


def wrong_reading(readings: dict, answer: str) -> str | None:
    """The line's reading nearest the answer that is wrong (``wrong_readings``), None if
    every reading is right."""
    got = wrong_readings(readings, answer, 1)
    return got[0] if got else None


def pending(conn: psycopg.Connection, me: dict) -> dict | None:
    """My unanswered known-answer item of my chosen book (``claims.chosen_book``), as
    ``draw`` draws them: its lease (at most one per book: ``adjudicate.next_item`` draws a
    new one only when there is none), served before anything new. One of another book
    waits until I choose that book again, where I may decide it (``practice.gate_decide``
    by its book). One whose line a bad-crop fix has retired, or whose page I have claimed
    since it was drawn (a pass-B claim, once built), or which a release has published
    since (``claims.RELEASED``), is never served: it stays unanswered, counted nowhere,
    and a new one may be drawn. ``adjudicate.next_item`` serves it before my unanswered
    grown check (``grown.pending``), if any."""
    return conn.execute(
        f"""SELECT l.* FROM known_item k JOIN pick_lease l ON l.id = k.lease
           JOIN region r ON r.region = k.region AND r.state = 'live'
           WHERE k.contributor = %(me)s AND k.answered_at IS NULL AND r.book = %(book)s
             AND (r.book, r.page) NOT IN (SELECT book, page FROM claim WHERE contributor = %(me)s)
             AND NOT {RELEASED}
           ORDER BY k.id LIMIT 1""",
        {"me": me["id"], "book": chosen_book(conn, me)},
    ).fetchone()


def draw(
    conn: psycopg.Connection, me: dict, rng: random.Random, skip: set[str] = frozenset()
) -> dict | None:
    """A new known-answer item for me, as a ``pick_lease`` row with no holder yet (the
    caller leases it), or None when no gold line can make one. The gold lines of my chosen
    book (``claims.chosen_book``) open to me
    are tried in a random order until one makes an item (``make``). ``skip``: the
    regions of the real items open to me (``adjudicate.next_item``), never drawn, so a
    line never comes as a check and as a real item at once."""
    rows = conn.execute(
        f"""SELECT g.region, g.answer, r.readings FROM gold g
           JOIN region r ON r.region = g.region AND r.state = 'live'
           WHERE g.answer IS NOT NULL AND r.book = %(book)s
             AND (r.book, r.page) NOT IN (SELECT book, page FROM claim WHERE contributor = %(me)s)
             AND (r.book, r.page) NOT IN (SELECT book, page FROM practice_page)
             AND NOT {RELEASED}
             AND EXISTS (SELECT 1 FROM claim c WHERE c.book = r.book AND c.page = r.page
                         AND c.pass = 'A' AND c.state = 'done' AND c.contributor <> %(me)s)
             AND NOT EXISTS (SELECT 1 FROM known_item k WHERE k.region = g.region
                             AND k.contributor = %(me)s)
             AND NOT EXISTS (SELECT 1 FROM decision d WHERE d.region = g.region
                             AND d.contributor = %(me)s)
           ORDER BY g.region""",
        {"me": me["id"], "book": chosen_book(conn, me)},
    ).fetchall()
    rows = [r for r in rows if r["region"] not in skip]
    rng.shuffle(rows)
    for r in rows:
        made = make(tx.normalize(r["answer"]), r["readings"] or {}, rng)
        if made is None:
            continue
        opts, plant, at = made
        k = conn.execute(
            "INSERT INTO known_item (region, contributor, type, at, original, planted) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (r["region"], me["id"], plant.type, json.dumps(at), plant.original, plant.planted),
        ).fetchone()
        lease = conn.execute(
            "INSERT INTO pick_lease (item, region, options) VALUES (%s, %s, %s) RETURNING *",
            (f"{PREFIX}{k['id']}", r["region"], json.dumps(opts)),
        ).fetchone()
        conn.execute("UPDATE known_item SET lease = %s WHERE id = %s", (lease["id"], k["id"]))
        return lease
    return None


def make(
    answer: str, readings: dict, rng: random.Random
) -> tuple[list[dict], plants.Plant, dict[str, int]] | None:
    """A gold line's item: its two options ``[{key, text, src}]``, shuffled under opaque
    keys (``src`` private: ``answer`` or ``wrong``), each with the same plant in their
    shared part, the plant, and where it is in each (``{key: pos}``). None when every
    reading is right, the answer has a character outside the allowlist, or the two
    share no place for a plant."""
    if not answer or tx.unlisted(answer):
        return None
    wrong = wrong_reading(readings, answer)
    if wrong is None:
        return None
    drawn = plants.draw_shared([answer, wrong], rng)
    if drawn is None:
        return None
    plant, pos = drawn
    opts = [
        {"key": rd.key(rng), "text": plants.apply_at(plant, t, p), "src": s}
        for t, p, s in zip((answer, wrong), pos, SOURCES, strict=True)
    ]
    at = {o["key"]: p for o, p in zip(opts, pos, strict=True)}
    rng.shuffle(opts)
    return opts, plant, at


def lease(conn: psycopg.Connection, lease_id: int, me: dict, length: timedelta) -> dict:
    """Lease a check's ``pick_lease`` row to me for ``length``: a known-answer item's
    (``draw``) or a grown check's (``grown.draw``); ``adjudicate.next_item`` leases both."""
    return conn.execute(
        "UPDATE pick_lease SET contributor = %s, until = now() + %s WHERE id = %s RETURNING *",
        (me["id"], length, lease_id),
    ).fetchone()


def plant_of(conn: psycopg.Connection, item: str) -> dict | None:
    """For the pick screen's marks (``claims.shown_options``): a known-answer item's
    plant, so a plant never moves a mark; None for any other item."""
    if not item.startswith(PREFIX):
        return None
    k = conn.execute(
        "SELECT at, original, planted FROM known_item WHERE id = %s", (int(item[len(PREFIX) :]),)
    ).fetchone()
    return {"plant_at": k["at"], "plant_original": k["original"], "planted": k["planted"]}


def by_client_id(conn: psycopg.Connection, client_id: str) -> dict | None:
    """The known-answer item a ``client_id`` answered, if any."""
    return conn.execute("SELECT * FROM known_item WHERE client_id = %s", (client_id,)).fetchone()


def answer(
    conn: psycopg.Connection,
    me: dict,
    lease: dict,
    *,
    client_id: str,
    key: str | None,
    raw: str,
    seconds: float | None,
) -> dict:
    """Answer my leased known-answer item: scored like a plant (module docstring) and
    stored in ``known_item``, never in ``decision``; a miss enters my plant-miss window.
    ``raw`` the option's text or the typed line, already checked as a decision is; it is
    read back with today's rules (``claims.saved_text``). Returns the row. The row is
    locked and checked again here, after the lease's lock: a second answer is refused.
    Then a provisional decider's check is judged (``labeler.practice.verify``)."""
    k = conn.execute(
        "SELECT * FROM known_item WHERE lease = %s FOR UPDATE", (lease["id"],)
    ).fetchone()
    if k["answered_at"] is not None:
        raise Conflict("this item is already decided")
    opts = lease["options"]
    submitted = tx.fold(raw)  # before the ՚ի rule, as claims.score_plants scores a save
    o = next((o for o in opts if o["key"] == key), None) or rd.closest(opts, submitted)
    pos = k["at"][o["key"]]
    got = plants.caught(
        o["text"], plants.Plant(k["type"], pos, k["original"], k["planted"]), submitted
    )
    row = conn.execute(
        """UPDATE known_item SET client_id = %s, pick = %s, raw_text = %s, seconds = %s,
                  answered_at = now(), caught = %s, shown = %s, shown_pos = %s, side = %s
           WHERE id = %s RETURNING *""",
        (client_id, key, raw, seconds, got, o["text"], pos, o["src"], k["id"]),
    ).fetchone()
    r = conn.execute("SELECT book, page FROM region WHERE region = %s", (k["region"],)).fetchone()
    if not got:
        plant_misses(conn, me["id"], r["book"], r["page"], {"known_item": k["id"]})
    practice.verify(conn, me["id"], r["book"])
    return row


def counts(conn: psycopg.Connection, contributor: int) -> dict:
    """My checks on home: ``{found, of}``, the known-answer items I answered and the
    plants I undid among them."""
    r = conn.execute(
        """SELECT count(*) FILTER (WHERE caught) AS found, count(*) AS of FROM known_item
           WHERE contributor = %s AND answered_at IS NOT NULL""",
        (contributor,),
    ).fetchone()
    return {"found": r["found"], "of": r["of"]}


def checks(conn: psycopg.Connection, me: dict) -> list[dict]:
    """My answered known-answer items, newest first, each as the reveal shows a plant
    (``claims.plant_view``: found or slipped by, the reading as it was scored against
    with the change marked, that reading before the change, and the note), with ``at``.
    Nothing names the line (orchestrator, 2026-12-11): a line id would mark it as gold.
    ``original`` is the reading scored against with the plant undone: the reading picked,
    or the one a typed line is closest to, which may be the gold answer. Nothing says
    whether it is, and the decider saw both readings already."""
    out = []
    for k in conn.execute(
        """SELECT * FROM known_item WHERE contributor = %s AND answered_at IS NOT NULL
           ORDER BY answered_at DESC, id DESC""",
        (me["id"],),
    ):
        view = plant_view({**k, "line_id": None, "status": "done"})
        del view["line_id"]
        out.append({**view, "at": k["answered_at"].isoformat()})
    return out
