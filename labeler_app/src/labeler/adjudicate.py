"""The adjudication queue on the pick screen, reports on lines outside a package, and
the catch rate (docs/phase_12_hosted_labeler.md, "The labeling screen" and "Audit";
D2, maintainer 2026-12-04). Every function runs inside the caller's transaction.

**Items are derived**, never stored: a query over the latest saves finds them each time.
- ``audit:<submission>``: an audit line whose latest done pass-A save (on a done claim)
  differs from the machine text. On a line decided already (an admin's correction made
  before the page was reviewed), the decided text is offered too, as ``decided``. A missed plant on the line is reverted first, as the
  export reverts it (``plants.unplant``: the plant judged again on the save as given,
  whatever its stored ``caught``); the line is an item only if more changed. A planted
  line's change is marked a fix, not an audit find.
- ``report:<report>``: a correction reported on a line outside a package, against the
  line's current text (its latest decision, as the export's final text takes it; else
  its latest done save, a missed plant reverted as the export reverts it). It never
  counts toward the audit; once confirmed it is a fix. An admin may also report on a
  line of any page, reviewed or not, with no claim (``admin_report``: a line corrected,
  such as a practice key fixed at its source before its page is promoted, or a known
  misreading on a page nobody has reviewed).

A line with a practice key is never an item: its key is its final text
(``labeler.practice``).

**Known-answer items** (``known:<id>``; "R1 design", maintainer 2026-12-11;
``labeler.known``): a gold line with two planted readings, mixed in by ``next_item``
while a real item is open, answered through ``decide`` like any item but stored in
``known_item``, never as a ``decision``, and never counted by ``waiting``. **Grown
checks** (``grown:<id>``; "R1 design", Part 3; ``labeler.grown``): a line every reading
of which was wrong, shown with two of those readings and no plant, mixed in the same way
(a drawn check is grown with probability ``grown_share``), answered through ``decide``
and stored in ``grown_item``.

An audit line's change counts whether the line was shown blank or with options (Phase
12, "Audit": any confirmed change on an audit line is a find).

Texts are compared as read with today's rules (``grabar_shared.text.normalize``: the
fold, then the ``՚ի`` rule; maintainer, 2026-12-06): saves and reports from their raw
text (``claims.saved_text``), the machine text folded again, so neither a ``՚`` the rule
puts back nor a chapter numeral's case the fold changes is ever a change, whenever the
save was made.

A decider (trusted or admin) takes the next item with a 5-minute lease (``pick_lease``,
``FOR UPDATE SKIP LOCKED``), sees the two texts shuffled under opaque keys, and picks one
or types the line. The first decision settles the item, if it is still open (a later
save may have changed or closed it: 409). Nobody decides an item they made, nor one on a
page whose pass-A or pass-B claim they hold or held, but for an admin's own correction
report (maintainer, 2026-12-21): a report is a fix, never an audit find, so an admin may
decide a report they filed, also on a page they reviewed, as a typo verdict's misread
corrects a line (``labeler.typo_review``). Audit items, and items anyone else made, keep
the rule. A decision records whether a
confirmed change is a fix or an audit find, and the line's stratum in pass A (one option
or several), for the audit correction per stratum.
"""

from __future__ import annotations

import difflib
import json
import random
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

import psycopg
from grabar_shared import text as tx
from grabar_shared.stats import clopper_pearson_lower

from . import grown, known, plants, practice
from . import readings as rd
from . import typos as ty
from .claims import (
    chosen_book,
    gate_on,
    lock_person,
    machine,
    own,
    saved_text,
    shown_options,
)
from .errors import Conflict, Forbidden, Invalid, NotFound

LEASE = timedelta(minutes=5)
QUEUES = ("adjudication",)
DECIDERS = ("trusted", "admin")
_RNG = random.SystemRandom()


def _current(conn: psycopg.Connection, region: str) -> str | None:
    """A line's current text: its latest decision, as the export's final text takes it
    (``export.final``); else its latest done save on a done claim (as ``export.latest``
    takes it: never a requeued, released, lapsed or active claim's) with a missed plant
    taken out, as the export takes it out (``plants.unplant``: the plant judged again on
    the save as given); else the machine text; as read (``saved_text``, ``machine``)."""
    d = conn.execute(
        "SELECT raw_text FROM decision WHERE region = %s ORDER BY id DESC LIMIT 1", (region,)
    ).fetchone()
    if d is not None:
        return saved_text(d)
    row = conn.execute(
        """SELECT r.prefill, s.raw_text, s.pick, cl.options, p.type AS plant_type,
                  p.original, p.planted, p.at AS plant_at, p.shown, p.shown_pos
           FROM region r
           LEFT JOIN LATERAL (SELECT s.* FROM submission s
                              JOIN claim c ON c.id = s.claim AND c.state = 'done'
                              WHERE s.region = r.region AND s.status = 'done'
                              ORDER BY s.id DESC LIMIT 1) s ON true
           LEFT JOIN claim_line cl ON cl.claim = s.claim AND cl.region = s.region
           LEFT JOIN plant p ON p.claim = s.claim AND p.region = s.region
           WHERE r.region = %(r)s""",
        {"r": region},
    ).fetchone()
    if row is None:
        return None
    if row["raw_text"] is None:
        return machine(row["prefill"])
    # the stored prefill: the text the plant's places were drawn on
    return tx.normalize(plants.unplant(row, row["prefill"])[0])


def items(conn: psycopg.Connection) -> list[dict]:
    """Every open item, oldest first: ``{item, region, book, page, by, fix, stratum,
    options}``
    with ``options`` ``[(text, src)]`` before shuffling, ``fix`` whether a confirmed
    change counts as a fix rather than an audit find, and ``stratum`` the line's options
    in pass A (``single``, ``multi``, or ``none`` for an empty box: a blank-typed line or
    one with no reading; None for a report)."""
    out = []
    # A save whose stored text is the stored machine text made no change, whatever the
    # rules: skipped in SQL, so only the rest are read again. When both were stored with
    # older rules they also read the same with today's, but for one case: a standalone ի
    # before a verse (``ի․ 3․``), which today's fold reads as the chapter Ի where the
    # stored ``՚ի`` stays. Such a save changed nothing, and stays no item.
    rows = conn.execute("""SELECT s.id, s.region, s.raw_text, s.contributor, r.book, r.page,
                  r.prefill, s.pick, cl.options, p.type AS plant_type,
                  p.original, p.planted, p.at AS plant_at, p.shown, p.shown_pos,
                  CASE jsonb_array_length(cl.options) WHEN 0 THEN 'none'
                       WHEN 1 THEN 'single' ELSE 'multi' END AS stratum
           FROM claim c
           JOIN claim_line cl ON cl.claim = c.id AND cl.kind IN ('audit', 'flagged-audit')
           JOIN region r ON r.region = cl.region AND r.state = 'live'
           JOIN LATERAL (SELECT * FROM submission s WHERE s.claim = c.id
                         AND s.region = cl.region ORDER BY s.id DESC LIMIT 1) s ON true
           LEFT JOIN plant p ON p.claim = c.id AND p.region = cl.region
           WHERE c.pass = 'A' AND c.state = 'done' AND s.status = 'done'
             AND s.text IS DISTINCT FROM r.prefill
             AND NOT EXISTS (SELECT 1 FROM decision d WHERE d.item = 'audit:' || s.id)
             AND NOT EXISTS (SELECT 1 FROM practice_key k WHERE k.region = cl.region)
           ORDER BY s.id""").fetchall()
    # a line decided already (an admin's correction made before its page was reviewed):
    # its audit change is still an audit item, so the find counts, and it offers the
    # decided text beside the machine text and the change, so a decision on it can keep
    # the correction (maintainer, 2026-12-25)
    decided = {
        d["region"]: saved_text(d)
        for d in conn.execute(
            "SELECT DISTINCT ON (region) region, raw_text FROM decision "
            "WHERE region = ANY(%s) ORDER BY region, id DESC",
            ([r["region"] for r in rows],),
        )
    }
    for r in rows:
        # a missed plant put back, judged on the save as given with today's rule, as the
        # export judges it: also when its stored ``caught`` says otherwise, or is NULL (a
        # line marked illegible when the page was first done, fixed later with the plant
        # kept). The stored prefill: the text the plant's places were drawn on
        text = tx.normalize(plants.unplant(r, r["prefill"])[0])  # read with today's rules
        fix = r["plant_type"] is not None  # a planted line counts toward c, not the audit
        prefill = machine(r["prefill"])
        if prefill is None or text == prefill:
            continue
        out.append(
            {
                "item": f"audit:{r['id']}",
                "region": r["region"],
                "book": r["book"],
                "page": r["page"],
                "by": r["contributor"],
                "fix": fix,
                "stratum": r["stratum"],
                "options": [(prefill, "machine"), (text, "change")]
                + (
                    [(decided[r["region"]], "decided")]
                    if decided.get(r["region"]) not in (None, prefill, text)
                    else []
                ),
            }
        )
    for r in conn.execute(
        """SELECT rp.*, r.book, r.page FROM report rp JOIN region r ON r.region = rp.region
           AND r.state = 'live'
           WHERE NOT EXISTS (SELECT 1 FROM decision d WHERE d.item = 'report:' || rp.id)
             AND NOT EXISTS (SELECT 1 FROM practice_key k WHERE k.region = rp.region)
           ORDER BY rp.id"""
    ).fetchall():
        current = _current(conn, r["region"])
        reported = saved_text(r)  # read with today's rules, whenever it was made
        if current == reported:
            continue
        out.append(
            {
                "item": f"report:{r['id']}",
                "region": r["region"],
                "book": r["book"],
                "page": r["page"],
                "by": r["contributor"],
                "fix": True,
                "stratum": None,
                "options": ([(current, "current")] if current else []) + [(reported, "report")],
            }
        )
    return out


def _reviewers(conn: psycopg.Connection, book: str, page: int) -> set[int]:
    """Who holds or held a pass-A or pass-B claim on the page (released or lapsed too)."""
    return {
        r["contributor"]
        for r in conn.execute(
            "SELECT contributor FROM claim WHERE book = %s AND page = %s", (book, page)
        )
    }


def _mine(conn: psycopg.Connection, me: dict) -> list[dict]:
    """The open items I may decide, on my chosen book (``claims.chosen_book``): not my own
    change or report, not on a page I review or reviewed, and not on a line I had as a
    check, a known-answer item (its answer was among the readings I saw) or a grown check
    (I saw its readings; ``known.draw`` and ``grown.draw`` skip the other order, a line I
    decided). The one
    exception (maintainer, 2026-12-21): an admin may decide a correction report they
    filed, also on a page they reviewed (module docstring)."""
    checked = {
        r["region"]
        for r in conn.execute(
            "SELECT region FROM known_item WHERE contributor = %(me)s "
            "UNION SELECT region FROM grown_item WHERE contributor = %(me)s",
            {"me": me["id"]},
        )
    }

    def free(it: dict) -> bool:
        if _own_report(me, it):
            return True  # my own correction: a fix, never an audit find
        return it["by"] != me["id"] and me["id"] not in _reviewers(conn, it["book"], it["page"])

    book = chosen_book(conn, me)
    return [
        it for it in items(conn)
        if it["book"] == book and it["region"] not in checked and free(it)
    ]


def _own_report(me: dict, it: dict) -> bool:
    """Whether item ``it`` is a correction report I filed, as an admin: the one kind of
    item I may decide though I made it (maintainer, 2026-12-21)."""
    return me["role"] == "admin" and it["item"].startswith("report:") and it["by"] == me["id"]


def waiting(conn: psycopg.Connection, me: dict) -> dict | None:
    """For the home page (maintainer, 2026-12-06): how many items I may decide now (not
    held by someone else's live lease); None if I'm not a decider. Read-only: no lease is
    taken, and no line is named (orchestrator, 2026-12-11: a line on home that never came
    up on the pick screen would mark the one that did as a check). Real items only:
    known-answer items are never counted, and ``checks`` (``{found, of}``, "R1 design")
    says how many of mine I have answered and undone (``known.counts``). None too while
    I may not decide my chosen book's items (``practice.may_decide``: provisional there)."""
    if me["role"] not in DECIDERS or not practice.may_decide(practice.on_book(conn, me)):
        return None
    open_ = _mine(conn, me)
    held = {
        r["item"]
        for r in conn.execute(
            "SELECT item FROM pick_lease WHERE item = ANY(%s) AND until >= now() "
            "AND contributor <> %s",
            ([it["item"] for it in open_], me["id"]),
        )
    }
    count = sum(it["item"] not in held for it in open_)
    return {"count": count, "checks": known.counts(conn, me["id"])}


def _decider(me: dict) -> None:
    if me["role"] not in DECIDERS:
        raise Forbidden("trusted labelers only")


def next_item(
    conn: psycopg.Connection,
    me: dict,
    queue: str,
    lease: timedelta = LEASE,
    rng: random.Random | None = None,
) -> dict | None:
    """The next item I may decide, leased to me (my own live lease first); None if there
    is none. Checks ("R1 design": known-answer items, ``labeler.known``, and grown checks,
    ``labeler.grown``) are mixed in only while a real item is open to me: my unanswered
    one of either kind first, else a new one with probability ``known_rate``
    (``_draw_check``), else the real item. After my live lease, an admin's own correction
    reports come first (``_own_report``; orchestrator, 2026-12-21), so a key being fixed
    at its source isn't kept waiting behind the queue. Only for admins and deciders
    ``trained`` on my chosen book, whose items these are (``practice.gate_decide``)."""
    _decider(me)
    practice.gate_decide(practice.on_book(conn, me))
    if queue not in QUEUES:
        raise Invalid(f"unknown queue {queue!r}; expected one of {QUEUES}")
    rng = rng or _RNG
    lock_person(conn, me)  # one at a time per decider: two requests never draw two checks
    mine, regions, own = [], set(), []
    for it in _mine(conn, me):
        mine.append(it["item"])
        regions.add(it["region"])
        if _own_report(me, it):
            own.append(it["item"])
        opts = [{"key": rd.key(rng), "text": t, "src": s} for t, s in it["options"]]
        rng.shuffle(opts)
        conn.execute(
            "INSERT INTO pick_lease (item, region, options) VALUES (%s, %s, %s) "
            "ON CONFLICT (item) DO NOTHING",
            (it["item"], it["region"], json.dumps(opts)),
        )
        # a lease written before the item's options changed (a decision since, which a
        # later audit item offers as ``decided``) is written again, unless someone else
        # holds it now: ``decide`` refuses a stale lease anyway
        stale = conn.execute(
            "SELECT options FROM pick_lease WHERE item = %s "
            "AND (until IS NULL OR until < now() OR contributor = %s)",
            (it["item"], me["id"]),
        ).fetchone()
        if stale is not None and _texts(stale["options"]) != _texts(opts):
            conn.execute(  # checked again: another decider may have taken it meanwhile
                "UPDATE pick_lease SET options = %s WHERE item = %s "
                "AND (until IS NULL OR until < now() OR contributor = %s)",
                (json.dumps(opts), it["item"], me["id"]),
            )
    row = conn.execute(
        """SELECT id, contributor = %(me)s AND until >= now() AS held FROM pick_lease
           WHERE item = ANY(%(items)s)
             AND (until IS NULL OR until < now() OR contributor = %(me)s)
           ORDER BY (contributor = %(me)s AND until >= now()) IS TRUE DESC,
                    item = ANY(%(own)s) DESC, id
           LIMIT 1 FOR UPDATE SKIP LOCKED""",
        {"items": mine, "me": me["id"], "own": own},
    ).fetchone()
    if row is None:  # no real item open to me: never a check alone
        return None
    if not row["held"]:
        check = known.pending(conn, me) or grown.pending(conn, me)
        if check is None and rng.random() < known.rate(conn):
            check = _draw_check(conn, me, rng, regions)
        if check is not None:
            return _shown(conn, known.lease(conn, check["id"], me, lease))
    lease_row = conn.execute(
        "UPDATE pick_lease SET contributor = %s, until = now() + %s WHERE id = %s RETURNING *",
        (me["id"], lease, row["id"]),
    ).fetchone()
    return _shown(conn, lease_row)


def _texts(options: Sequence[dict]) -> list[tuple[str, str]]:
    """A lease's options as ``(text, src)``, in a fixed order: whether two leases offer the
    same readings, whatever their keys and order."""
    return sorted((o["text"], o["src"]) for o in options)


def _draw_check(
    conn: psycopg.Connection, me: dict, rng: random.Random, skip: set[str]
) -> dict | None:
    """A new check for me ("R1 design", Part 3: the mix): a grown check with probability
    ``grown_share`` if one is open to me, else a planted one (a known-answer item); and a
    grown one when no planted one can be made. ``skip``: the regions of the real items
    open to me."""
    if rng.random() < grown.share(conn):
        return grown.draw(conn, me, rng, skip) or known.draw(conn, me, rng, skip)
    return known.draw(conn, me, rng, skip) or grown.draw(conn, me, rng, skip)


def _shown(conn: psycopg.Connection, lease_row: dict) -> dict:
    r = conn.execute(
        "SELECT r.line_id, r.page, r.boundary, r.bbox, p.width, p.height, p.page_number "
        "FROM region r JOIN page p USING (book, page) WHERE r.region = %s",
        (lease_row["region"],),
    ).fetchone()
    return {
        # the lease's random token, not its serial id, whose order would tell a check
        # (leased when drawn) from a real item (leased when first listed)
        "id": lease_row["token"],
        "region": lease_row["region"],
        "line_id": r["line_id"],
        "page": {
            "page": r["page"],
            "page_number": r["page_number"],
            "width": r["width"],
            "height": r["height"],
        },
        "boundary": r["boundary"],
        "bbox": r["bbox"],
        "options": [
            {**o, "typos": t}
            for o, t in zip(
                shown_options(lease_row["options"], known.plant_of(conn, lease_row["item"])),
                _typos(conn, lease_row),
                strict=True,
            )
        ],
        "until": lease_row["until"].isoformat(),
    }


def _typos(conn: psycopg.Connection, lease_row: dict) -> list[list[dict]]:
    """For each option of the lease, the typo marks of the change's save that hold on its
    text (``typos.carry``), as ``{at, end, printed, intended}`` (``typos.span``): the pick
    screen says a word was marked as a typo in the print (maintainer, 2026-12-08). A
    report has no marks; a mark on a planted word, which the item reverts, holds on
    neither option."""
    opts = lease_row["options"]
    kind, _, ref = lease_row["item"].partition(":")
    if kind != "audit":
        return [[] for _ in opts]
    s = conn.execute("SELECT raw_text FROM submission WHERE id = %s", (int(ref),)).fetchone()
    marks = ty.read(s["raw_text"], ty.stored(conn, [int(ref)]).get(int(ref), []))
    source = tx.normalize(s["raw_text"])
    out = []
    for o in opts:
        held = ty.carry(source, marks, o["text"]) if marks else []
        out.append(
            [
                dict(zip(("at", "end"), ty.span(o["text"], m)))
                | {"printed": m.printed, "intended": m.intended}
                for m in held
            ]
        )
    return out


def held(conn: psycopg.Connection, me: dict, token: str, for_update: bool = False) -> dict:
    """My live lease, by its token (the item's ``id`` on the pick screen); Conflict once
    it has run out or passed to someone."""
    _decider(me)
    row = conn.execute(
        "SELECT *, until < now() AS expired FROM pick_lease WHERE token = %s"
        + (" FOR UPDATE" if for_update else ""),
        (token,),
    ).fetchone()
    if row is None:
        raise NotFound("no such item")
    if row["contributor"] != me["id"] or row["until"] is None or row["expired"]:
        raise Conflict("this item's 5 minutes ran out: take the next one")
    return row


def decide(
    conn: psycopg.Connection,
    me: dict,
    token: str,
    *,
    client_id: str,
    key: str | None = None,
    text: str | None = None,
    seconds: float | None = None,
) -> dict:
    """Decide an item: an option picked (``key``) or the line typed (``text``, stored
    like a save: ``grabar_shared.text.normalize``, and checked). A retry with the same
    ``client_id`` returns the first decision.

    My contributor row is locked first (``claims.lock_person``), then the lease, the order
    ``next_item`` takes them in: a retry that waited for the first request finds its
    decision or answer, and returns it. A real item's page is then shared, so a requeue
    of the page (``labeler.requeue``) and the decision run one after the other. A decision or an answer is gated by my trust on
    the item's book: ``trained`` there (``practice.gate_decide``)."""
    if (key is None) == (text is None):
        raise Invalid("send either key (an option picked) or text (typed)")
    try:
        client_id = str(uuid.UUID(client_id))
    except ValueError:
        raise Invalid("client_id must be a UUID") from None
    lock_person(conn, me)
    first = conn.execute("SELECT * FROM decision WHERE client_id = %s", (client_id,)).fetchone()
    if first is None:
        first = known.by_client_id(conn, client_id) or grown.by_client_id(conn, client_id)
    if first is not None:
        if first["contributor"] != me["id"]:
            raise Conflict("client_id already used")
        return _decision(first)
    lease = held(conn, me, token, for_update=True)
    book = conn.execute(
        "SELECT book FROM region WHERE region = %s", (lease["region"],)
    ).fetchone()["book"]
    # trained on the item's book, whichever book I have chosen since (``practice.gate_decide``)
    practice.gate_decide(practice.on_book(conn, me, book))
    if lease["item"].startswith(known.PREFIX):
        raw, _, _ = _chosen(lease, key, text)
        row = known.answer(conn, me, lease, client_id=client_id, key=key, raw=raw,
                           seconds=seconds)
        conn.execute("UPDATE pick_lease SET until = NULL WHERE id = %s", (lease["id"],))
        return _decision(row)
    if lease["item"].startswith(grown.PREFIX):
        raw, _, _ = _chosen(lease, key, text)
        row = grown.answer(conn, me, lease, client_id=client_id, key=key, raw=raw,
                           seconds=seconds)
        conn.execute("UPDATE pick_lease SET until = NULL WHERE id = %s", (lease["id"],))
        return _decision(row)
    if conn.execute("SELECT 1 FROM decision WHERE item = %s", (lease["item"],)).fetchone():
        raise Conflict("this item is already decided")
    # the line's page, shared, before its items are read: a requeue locks it for update
    # (``labeler.requeue``), so either it sees this decision and refuses the page, or this
    # reads the items after it and finds the item gone
    conn.execute(
        "SELECT 1 FROM page p JOIN region r ON r.book = p.book AND r.page = p.page "
        "WHERE r.region = %s FOR SHARE OF p",
        (lease["region"],),
    )
    item = next((it for it in items(conn) if it["item"] == lease["item"]), None)
    if item is None or _texts(lease["options"]) != _texts(
        [{"text": t, "src": src} for t, src in item["options"]]
    ):
        raise Conflict("this item changed since it was shown: take the next one")
    raw, choice, folded = _chosen(lease, key, text)
    region = conn.execute(
        "SELECT capital FROM region WHERE region = %s", (lease["region"],)
    ).fetchone()
    before = lease["options"][0]["text"]
    for o in lease["options"]:
        if o["src"] in ("machine", "current"):
            before = o["text"]
    row = conn.execute(
        "INSERT INTO decision (client_id, item, region, contributor, pick, choice, text, "
        "raw_text, capital, fix, stratum, seconds) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (
            client_id,
            lease["item"],
            lease["region"],
            me["id"],
            key,
            choice,
            folded,
            raw,
            capital_change(region["capital"], before, folded),
            item["fix"],
            item["stratum"],
            seconds,
        ),
    ).fetchone()
    conn.execute("UPDATE pick_lease SET until = NULL WHERE id = %s", (lease["id"],))
    return _decision(row)


def _chosen(lease: dict, key: str | None, text: str | None) -> tuple[str, str, str]:
    """What a decision gives: the option picked (``key``) or the typed ``text``, as
    ``(raw, choice, folded)``: ``choice`` the option's private src or ``typed``, ``folded``
    as a save is stored (``grabar_shared.text.normalize``), checked: not empty, and
    every character in the allowlist."""
    if key is not None:
        o = next((o for o in lease["options"] if o["key"] == key), None)
        if o is None:
            raise Invalid(f"no option {key!r} on this item")
        raw, choice = o["text"], o["src"]
    else:
        raw, choice = text, "typed"
    folded = tx.normalize(raw)
    if not folded:
        raise Invalid("the line is empty: type it")
    bad = tx.unlisted(folded)
    if bad:
        chars = ", ".join(tx.describe(ch) for ch in dict.fromkeys(ch for _, ch in bad))
        raise Invalid(f"not in the allowlist: {chars}")
    return raw, choice, folded


def capital_change(capital: dict | None, before: str, after: str) -> bool:
    """Whether a change touches a drop-cap line's capital letter (maintainer, 2026-12-04, Phase 12
    "Flagged capitals go with the body text": capitals go with
    the body, and a change to the first letter counts as a capital fix)."""
    if not capital or before == after:
        return False
    pos = capital["pos"]
    for tag, i1, i2, _, _ in difflib.SequenceMatcher(
        None, before, after, autojunk=False
    ).get_opcodes():
        if tag != "equal" and (i1 <= pos < i2 or i1 == i2 == pos):
            return True
    return False


def _decision(d: dict) -> dict:
    """A decision as the route returns it; a check's answer (``known_item``,
    ``grown_item``) returns the same fields, so the response never tells a check from an
    item. The rows differ only in where their time is: a ``decision`` has ``at``, a
    check ``answered_at`` (a ``known_item``'s ``at`` is the plant's places)."""
    return {
        "client_id": str(d["client_id"]),
        "region": d["region"],
        "text": saved_text(d),
        "at": (d["at"] if "answered_at" not in d else d["answered_at"]).isoformat(),
    }


def report(conn: psycopg.Connection, me: dict, claim_id: int, region: str, text: str) -> dict:
    """Report a correction on a line of my claim's page outside its package: it becomes
    an adjudication item. Never counted toward the audit. Gated by my trust on the claim's
    book (``claims.gate_on``)."""
    c = own(conn, me, claim_id)
    gate_on(conn, me, c["book"])
    if c["state"] not in ("active", "done"):
        raise Conflict(f"this page's claim was {c['state']}: reload")
    r = conn.execute(
        "SELECT book, page, state FROM region WHERE region = %s", (region,)
    ).fetchone()
    if r is None or (r["book"], r["page"]) != (c["book"], c["page"]):
        raise NotFound(f"{region} is not a line of this page")
    if r["state"] != "live":
        raise Conflict("this line changed shape since it was shown: reload the page")
    if conn.execute(
        "SELECT 1 FROM claim_line WHERE claim = %s AND region = %s", (claim_id, region)
    ).fetchone():
        raise Invalid("this line is in your package: correct it there")
    return _file(conn, me, claim_id, region, text)


def admin_report(conn: psycopg.Connection, me: dict, line_id: str, text: str) -> dict:
    """An admin's report (the route checks the role): a correction of the live line
    ``line_id``, with no claim of their own, on any page, reviewed or not (maintainer,
    2026-12-25). It becomes an adjudication item like any report, which the admin may
    decide themselves (``_mine``); once decided, the line's final text is the decision's
    (``export.final``): a later save alone doesn't change it, and a later audit change
    offers the decided text (``items``). The report row names the
    page's latest done pass-A claim, the review it corrects, or none on a page not
    reviewed yet. 409 on a line of a practice page (a keyed line's final text is its key,
    so correct the key; a line left out of the key, gold or marked invalid, isn't in the
    practice either); 404 for no live line; then ``_file``'s checks."""
    r = conn.execute(
        "SELECT region, book, page FROM region WHERE line_id = %s AND state = 'live' FOR SHARE",
        (line_id,),
    ).fetchone()
    if r is None:
        raise NotFound(f"no live line {line_id}")
    if conn.execute(
        "SELECT 1 FROM practice_page WHERE book = %s AND page = %s", (r["book"], r["page"])
    ).fetchone():
        raise Conflict(f"page {r['page']} is a practice page: correct its key instead")
    c = conn.execute(
        "SELECT id FROM claim WHERE book = %s AND page = %s AND pass = 'A' AND state = 'done' "
        "ORDER BY id DESC LIMIT 1",
        (r["book"], r["page"]),
    ).fetchone()
    claim_id = None if c is None else c["id"]
    return {"line_id": line_id, **_file(conn, me, claim_id, r["region"], text)}


def _file(
    conn: psycopg.Connection, me: dict, claim_id: int | None, region: str, text: str
) -> dict:
    """Record a report on ``region`` under ``claim_id`` (None: an admin's, on a page not
    reviewed yet) once its text passes: stored as a
    save is (``grabar_shared.text.normalize``), not empty, every character in the
    allowlist, not the line's current text (422), and no identical correction open on
    the line (409)."""
    folded = tx.normalize(text)
    if not folded:
        raise Invalid("the correction is empty")
    bad = tx.unlisted(folded)
    if bad:
        chars = ", ".join(tx.describe(ch) for ch in dict.fromkeys(ch for _, ch in bad))
        raise Invalid(f"not in the allowlist: {chars}")
    if folded == _current(conn, region):
        raise Invalid("that is the line's text already")
    if any(  # read with today's rules: a report made before a rule changed
        saved_text(rp) == folded
        for rp in conn.execute(
            """SELECT rp.raw_text FROM report rp WHERE rp.region = %s
                 AND NOT EXISTS (SELECT 1 FROM decision d WHERE d.item = 'report:' || rp.id)""",
            (region,),
        )
    ):
        raise Conflict("this correction is already reported and waiting to be checked")
    row = conn.execute(
        "INSERT INTO report (claim, region, contributor, text, raw_text) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id, at",
        (claim_id, region, me["id"], folded, text),
    ).fetchone()
    return {"id": row["id"], "region": region, "text": folded, "at": row["at"].isoformat()}


def counted_plants(
    before: datetime | None = None,
    book: str | None = None,
    types: Sequence[str] | None = None,
) -> tuple[str, dict]:
    """The SQL condition (on ``plant p`` and its ``claim c``) for the plants the catch rate
    counts, and its parameters: drawn at the rate (``source`` 'rate') on a done claim, and
    with ``before``, scored by then (a look's catch rate is pinned at the look's
    completion; maintainer, 2026-12-08, Phase 12 "Accuracy panel"); with ``book``, on its
    pages only (a book's bound never pools another's plants: the export's); with
    ``types``, of those types only (the letters bound's: ``plants.LETTER_TYPES``). Every
    count of *c* goes through here, so a rule on which plants count is added in one place."""
    cond = ["c.state = 'done'", "p.source = 'rate'"]
    params: dict = {}
    if before is not None:
        cond.append("p.scored_at <= %(before)s")
        params["before"] = before
    if book is not None:
        cond.append("c.book = %(book)s")
        params["book"] = book
    if types is not None:
        cond.append("p.type = ANY(%(types)s)")
        params["types"] = list(types)
    return " AND ".join(cond), params


def plant_counts(
    conn: psycopg.Connection,
    before: datetime | None = None,
    book: str | None = None,
    types: Sequence[str] | None = None,
) -> dict[str, tuple[int, int]]:
    """Per stratum, (caught, plants) of the plants the catch rate counts
    (``counted_plants``): what a bound needs, and nothing else."""
    plants, params = counted_plants(before, book, types)
    rows = conn.execute(
        f"""SELECT p.stratum, count(*) FILTER (WHERE caught) AS caught,
                   count(*) FILTER (WHERE caught IS NOT NULL) AS checked
            FROM plant p JOIN claim c ON c.id = p.claim
            WHERE {plants} AND p.stratum IN ('single', 'multi')
            GROUP BY p.stratum""",
        params,
    ).fetchall()
    out = {s: (0, 0) for s in ("single", "multi")}
    for r in rows:
        out[r["stratum"]] = (r["caught"], r["checked"])
    return out


def catch_rate(
    conn: psycopg.Connection,
    alpha: float,
    before: datetime | None = None,
    book: str | None = None,
    types: Sequence[str] | None = None,
) -> dict:
    """The catch rate *c* per stratum (lines shown with one option, or several;
    maintainer, 2026-12-04), each with its one-sided Clopper–Pearson lower limit at
    ``alpha`` (Phase 11, "Catch rate"). Only plants drawn at the rate (``source`` 'rate')
    and scored ``caught`` not null count (``counted_plants``).
    Beside each: the package lines on done pass-A claims that could carry a plant, the
    plants placed on them (the realized rate) and the lines drawn but skipped for want of
    a shared place. With ``before``, as it stood then: plants scored by then, and lines
    and skips on claims ended by then. With ``book``, on its pages only (``None``: every
    book's, as the app's panels count them until they serve by book). With ``types``,
    the plants of those types only (``counted_plants``)."""
    if not 0 < alpha < 1:
        raise Invalid("alpha must be between 0 and 1")
    plants, params = counted_plants(before, book, types)
    scope = "" if before is None else " AND c.ended_at <= %(before)s"
    if book is not None:
        scope += " AND c.book = %(book)s"
    out = {}
    for stratum, cond in (("single", "= 1"), ("multi", "> 1")):
        lines = conn.execute(
            f"""SELECT count(*) AS n FROM claim_line cl JOIN claim c ON c.id = cl.claim
                WHERE c.state = 'done' AND NOT cl.blank
                  AND jsonb_array_length(cl.options) {cond}{scope}""",
            params,
        ).fetchone()["n"]
        p = conn.execute(
            f"""SELECT count(*) AS placed,
                      count(*) FILTER (WHERE caught IS NOT NULL) AS checked,
                      count(*) FILTER (WHERE caught) AS caught
               FROM plant p JOIN claim c ON c.id = p.claim
               WHERE {plants} AND p.stratum = %(stratum)s""",
            {**params, "stratum": stratum},
        ).fetchone()
        skipped = conn.execute(
            "SELECT count(*) AS n FROM plant_skip k JOIN claim c ON c.id = k.claim "
            f"WHERE c.state = 'done' AND k.stratum = %(stratum)s{scope}",
            {**params, "stratum": stratum},
        ).fetchone()["n"]
        n, k = p["checked"], p["caught"]
        out[stratum] = {
            "plants": n,
            "caught": k,
            "c": k / n if n else None,
            "c_lower": clopper_pearson_lower(k, n, alpha) if n else None,
            "lines": lines,
            "placed": p["placed"],
            "realized_rate": p["placed"] / lines if lines else None,
            "skipped": skipped,
        }
    return {"alpha": alpha, "strata": out}
