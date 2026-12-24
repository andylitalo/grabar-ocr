"""Grown checks: which lines qualify, their verified answers loaded (G1), and their
serving on the pick screen (G2) (docs/phase_12_hosted_labeler.md, "R1 design", Part 3;
decided by the maintainer, 2026-12-23). Every function runs inside the caller's
transaction.

**A grown check** is a known-answer item with no plant: a line every reading of which
was wrong, its answer an admin's pass-A save (R0's are the maintainer's) verified on the
crop, as the practice keys were.

**Which lines qualify** (``candidates``). A candidate is a live line whose latest done
pass-A save (on a done claim, a missed plant reverted, read with today's rules, as the
export reads it) matches none of the options the line was shown, each with its plant
undone; a line shown blank, or with no options, is compared with all of its readings. It
qualifies when nothing in ``problems`` holds:

- the save is an admin's;
- the line's final text (``export.finals_of``) is that save, ``single``: no decision, no
  pass B (a line two passes agree on, ``verified``, is dropped too: orchestrator,
  2026-12-23), not an audit change waiting for its decision;
- no report on the line, no open adjudication item, no unanswered known-answer item;
- the text has no character outside the allowlist;
- it isn't gold, and its page isn't a practice page;
- the save has no typo mark: a decider who typed the intended form would be scored wrong
  on a convention, not a reading;
- it can make an item (``item_problems``, shared with ``make``): a machine text that is
  there, inside the allowlist and not the answer, and another wrong reading to show
  beside it (``known.wrong_readings``);
- no answer is loaded for it from another save (``grown_answer.submission``).

**The answers** (``write``, ``labeler.cli grow-checks --transcriptions``) go in
``<transcriptions>/grown/page_<N>.json``, one file per page with a qualifying line,
holding those lines only, in the ``/transcribe`` records' shape with ``grown:
{submission, final_status}``, written through ``grabar_shared.jsonfmt`` as
``promote-practice`` writes a promoted key; region ids and ``typed_as`` unprefixed, in
the book's own form (``ids.own``). A page whose file is there but whose lines no longer
qualify gets an empty file, so loading again withdraws them; a record whose text and save
are unchanged keeps its ``at``, and a file holding a line of another book is refused.
Each line is then checked on
its crop (``dev/line_review/practice --task grown``: the sheet, the verdicts in
``verify_<N>.jsonl``, poorly printed letters in ``worn_<N>.jsonl``, and the maintainer's
look).

**Loaded** (``load``, ``labeler.cli load-grown``) into ``grown_answer``, refused whole
unless every record is marked ``agree`` at its current text (``grabar_shared.practice``),
every poorly printed letter fits, and every line still qualifies with its final text and
its save the record's; a poorly printed letter on a line with no record is passed over,
as its verdicts are. A record is refused when its line's loaded answer grew from another
save, or was withdrawn as ``wrong``. Loading again replaces the set: a loaded line no longer in the
files is withdrawn, as ``practice`` when its page is a practice page now, else as
``changed``, and kept for the checks answered on it. So a line whose page is promoted,
or whose save changed, leaves by running ``grow-checks --transcriptions`` again, then
``load-grown``. ``wrong`` (``withdraw``, ``labeler.cli withdraw-grown LINE --wrong``;
maintainer, 2026-12-23, G2-D2: an answer the maintainer found wrong on the crop, after a
``grown disagreement``) leaves the count of the checks answered on it
(``labeler.admin.grown``), and ``load`` refuses its record from then on.

**Served** (G2), mixed in beside the planted checks (``labeler.known``) by
``adjudicate.next_item``: a check is drawn with probability ``known_rate``, only while a
real item is open to the decider, at most one unanswered of either kind; it is a grown
one with probability ``grown_share`` (``config``, 0.5) if one is open to them (``draw``),
else a planted one, and a grown one when no planted one can be made. ``draw`` takes a
loaded answer of the decider's chosen book (``claims.chosen_book``), not withdrawn, on a
live line of a page whose pass A someone else has done, as a planted check's line: never
on a page they have claimed (any pass, released or lapsed too), a practice page, or a
page a release has published (``claims.RELEASED``: its final texts are public); never a
line among the real items open to them (``skip``), and each line at most once per
decider (``UNIQUE (region, contributor)``). The line's latest save must still be the one
the answer grew from, with no decision on the line (``UNCHANGED``): a line whose final
text changed is neither drawn nor served, and is left until ``load-grown`` withdraws it as
``changed``. Afterwards the line never comes to
them as a real item (``adjudicate._mine``) and its page is never served to them for
review (``claims.CHECKED_PAGE``).

**The item** (``make``; maintainer, 2026-12-23, G2-D4): the line's machine text, which
every real item shows as one of its two and the public draft has, and the other wrong
reading nearest the answer (``known.wrong_readings``), shuffled under opaque keys, with no
plant, highlighted as any item's. A line whose machine text is missing or right, or with
no other wrong reading, makes no item. The lease (``pick_lease``, item ``grown:<id>``), payload and response are a real
item's (blind).

**Scored** (``answer``) right when the save, read with today's rules, equals the answer,
as the gold agreement compares (``admin._gold_agreement``): ``matched``, the pick or the
typed text, ``seconds``, and two edit distances to the answer (``plants.lev``), the
save's (``distance``) and the nearer reading's (``nearest``). Never a decision: the
answer stays in ``grown_item``, so the export and ``certainty.json`` are unchanged by it.
Silent for the person: not in home's checks, its Results, or the plant-miss window. A
save that isn't the answer raises a ``grown disagreement`` alert, which names the item
and its line, never a text.
"""

from __future__ import annotations

import json
import logging
import random
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from grabar_shared import ids, jsonfmt
from grabar_shared import practice as shared_practice
from grabar_shared import text as tx

from . import known, plants
from . import readings as rd
from .bundle import SeedError, refuse_public_transcriptions
from .claims import RELEASED, alert, chosen_book, config, machine
from .errors import Conflict, Invalid, NotFound

log = logging.getLogger("labeler")

TASK = "grown"  # the task in the private transcriptions
BY = "grow-checks"
PREFIX = "grown:"  # a grown check's pick_lease item
SOURCE = "wrong"  # an option's private src: every reading shown is wrong


def _shown(save: dict, readings: dict) -> list[str]:
    """What the line was shown in pass A, read with today's rules: the options of the
    save's claim with their plant undone, or, for a line shown blank or with no options,
    all of its readings."""
    opts = save["options"] or []
    if not opts:
        return [
            tx.normalize(t)
            for group in ("trio", "engines")
            for t in (readings.get(group) or {}).values()
            if t
        ]
    at = save["plant_at"] or {}
    planted = save["planted"]
    out = []
    for o in opts:
        text, pos = o["text"], at.get(o["key"])
        if pos is not None and planted is not None and text[pos : pos + len(planted)] == planted:
            plant = plants.Plant(save["plant_type"], pos, save["original"], planted)
            text = plants._unplanted(text, plant)
        out.append(tx.normalize(text))
    return out


def candidates(conn: psycopg.Connection, book: str) -> list[dict]:
    """Every candidate line of ``book`` (module docstring), in page order: ``{page,
    line_id, region, submission, text, prefill, final_status, problems}``; it qualifies
    when ``problems`` is empty. ``text`` is the save as read: it never leaves the private
    files."""
    # imported here, not at the top: adjudicate imports this module (the pick screen
    # serves grown checks), so a top-level import would make a cycle, grown → adjudicate
    # → grown, and grown → export → adjudicate → grown
    from . import adjudicate
    from . import export as ex

    st = ex.read_state(conn, book)
    finals = ex.finals_of(st)
    admins = {r["id"] for r in conn.execute("SELECT id FROM contributor WHERE role = 'admin'")}
    readings = {
        r["region"]: r["readings"] or {}
        for r in conn.execute("SELECT region, readings FROM region WHERE book = %s", (book,))
    }
    gold = {r["region"] for r in conn.execute("SELECT region FROM gold")}
    practice_pages = {
        r["page"] for r in conn.execute("SELECT page FROM practice_page WHERE book = %s", (book,))
    }
    reported = {r["region"] for r in conn.execute("SELECT DISTINCT region FROM report")}
    open_items = {it["region"] for it in adjudicate.items(conn) if it["book"] == book}
    unanswered = {
        r["region"]
        for r in conn.execute("SELECT region FROM known_item WHERE answered_at IS NULL")
    }
    marked = {r["submission"] for r in conn.execute("SELECT DISTINCT submission FROM typo_mark")}
    loaded = {
        r["region"]: r["submission"]
        for r in conn.execute(
            "SELECT region, submission FROM grown_answer WHERE book = %s", (book,)
        )
    }
    out = []
    for r in st.regions:
        reg = r["region"]
        if r["state"] != "live":
            continue
        a = ex.latest(st.subs.get(reg, []), "A")
        if a is None or a["status"] != "done":
            continue
        if a["text"] in _shown(a, readings.get(reg, {})):
            continue
        f = finals[reg]
        problems = []
        if a["contributor"] not in admins:
            problems.append("not an admin's save")
        if st.decisions.get(reg):
            problems.append("a decision on the line")
        elif f["status"] != "single" or f["text"] != a["text"]:
            problems.append(f"its final text is not the save ({f['status']})")
        if reg in reported:
            problems.append("a report on the line")
        if reg in open_items:
            problems.append("an open adjudication item")
        if reg in unanswered:
            problems.append("an unanswered known-answer item")
        if tx.unlisted(a["text"]):
            problems.append("a character outside the allowlist")
        if reg in gold:
            problems.append("gold")
        if r["page"] in practice_pages:
            problems.append("on a practice page")
        if a["id"] in marked:
            problems.append("a typo mark")
        problems += item_problems(a["text"], machine(r["prefill"]), readings.get(reg, {}))
        if loaded.get(reg, a["id"]) != a["id"]:
            problems.append("its loaded answer grew from another save")
        out.append(
            {
                "page": r["page"],
                "line_id": r["line_id"],
                "region": reg,
                "submission": a["id"],
                "text": a["text"],
                "prefill": r["prefill"],
                "final_status": f["status"],
                "problems": problems,
            }
        )
    return out


def report(entries: list[dict]) -> list[dict]:
    """``candidates`` as ``grow-checks`` prints them: by line id and reason, never with
    text."""
    return [
        {"page": e["page"], "line_id": e["line_id"], "problems": e["problems"]} for e in entries
    ]


def write(
    conn: psycopg.Connection, transcriptions: Path, repo: Path, book: str
) -> tuple[list[dict], list[str]]:
    """Write ``<transcriptions>/grown/page_<N>.json`` for every page of ``book`` with a
    qualifying line, and an empty one for a page whose file is there but whose lines no
    longer qualify (module docstring). A record whose text and save are unchanged keeps
    its ``at``. A file that holds a line not of ``book`` is refused, before anything is
    written: the files of two books' same page number share a name. Returns the
    candidates and the paths written."""
    refuse_public_transcriptions(transcriptions, repo)
    if not transcriptions.is_dir():
        raise SeedError(f"no private transcriptions at {transcriptions}")
    folder = transcriptions / TASK
    folder.mkdir(exist_ok=True)
    entries = candidates(conn, book)
    by_page: dict[int, dict] = defaultdict(dict)
    now = datetime.now(UTC).isoformat()
    for e in entries:
        if e["problems"]:
            continue
        by_page[e["page"]][ids.own(e["region"])[1]] = {
            "text": e["text"],
            "status": "done",
            "at": now,
            "by": BY,
            "prefill": e["prefill"],
            "typed_as": ids.own(e["line_id"])[1],
            TASK: {"submission": e["submission"], "final_status": e["final_status"]},
        }
    regions = {
        r["region"] for r in conn.execute("SELECT region FROM region WHERE book = %s", (book,))
    }
    existing: dict[int, dict] = {}
    for path in sorted(folder.glob("page_*.json")):
        had = json.loads(path.read_text(encoding="utf-8"))
        other = [reg for reg in had if ids.in_book(reg, book) not in regions]
        if other:
            raise SeedError(
                f"{path} holds {len(other)} line(s) that aren't {book}'s: nothing written"
            )
        existing[int(path.stem.removeprefix("page_"))] = had
    written = []
    for page in sorted(set(by_page) | set(existing)):
        path = folder / f"page_{page}.json"
        records = dict(sorted(by_page.get(page, {}).items()))
        for reg, rec in records.items():
            old = existing.get(page, {}).get(reg) or {}
            if (old.get("text"), old.get(TASK)) == (rec["text"], rec[TASK]) and old.get("at"):
                rec["at"] = old["at"]
        path.write_text(jsonfmt.dumps(records), encoding="utf-8")
        written.append(str(path))
    return entries, written


def load(conn: psycopg.Connection, transcriptions: Path, repo: Path, book: str) -> dict:
    """Load ``book``'s verified grown answers from ``<transcriptions>/grown/`` into
    ``grown_answer`` (module docstring). A poorly printed letter recorded on a line with
    no record (one a rerun of ``grow-checks`` dropped) is passed over, as its verdicts
    are. Counts: pages, answers, withdrawn."""
    refuse_public_transcriptions(transcriptions, repo)
    folder = transcriptions / TASK
    if not folder.is_dir():
        raise SeedError(f"no task {TASK!r} in {transcriptions}")
    entries = {e["region"]: e for e in candidates(conn, book)}
    line_ids = {
        r["region"]: r["line_id"]
        for r in conn.execute("SELECT region, line_id FROM region WHERE book = %s", (book,))
    }
    loaded = {
        r["region"]: r
        for r in conn.execute(
            "SELECT region, submission, withdrawn FROM grown_answer WHERE book = %s", (book,)
        )
    }
    problems: list[str] = []
    rows: list[tuple] = []
    pages = sorted(int(p.stem.removeprefix("page_")) for p in folder.glob("page_*.json"))
    for page in pages:
        path = folder / f"page_{page}.json"
        records = {
            ids.in_book(reg, book): rec
            for reg, rec in json.loads(path.read_text(encoding="utf-8")).items()
        }
        if not records:
            continue
        verify, worn_file = folder / f"verify_{page}.jsonl", folder / f"worn_{page}.jsonl"
        if not verify.exists():
            problems.append(f"p{page}: no {verify.name}")
            continue
        verdicts, errors = shared_practice.parse(verify.read_text(encoding="utf-8"), page)
        if errors:
            problems.append(f"p{page}: {verify.name}: {'; '.join(errors[:3])}")
            continue
        verdicts = [{**v, "region": ids.in_book(v["region"], book)} for v in verdicts]
        worn, errors = (
            shared_practice.parse_worn(worn_file.read_text(encoding="utf-8"), page)
            if worn_file.exists()
            else ([], [])
        )
        if errors:
            problems.append(f"p{page}: {worn_file.name}: {'; '.join(errors[:3])}")
            continue
        worn = [
            {**w, "region": ids.in_book(w["region"], book)}
            for w in worn
            if ids.in_book(w["region"], book) in records
        ]
        typed = {reg: rec.get("text") for reg, rec in records.items()
                 if isinstance(rec.get("text"), str)}
        stale = shared_practice.unverified(list(records), typed, verdicts)
        latest = shared_practice.current(verdicts)
        problems += [
            f"{line_ids.get(reg, reg)}: {why}"
            for reg, why in shared_practice.worn_problems(typed, worn)
        ]
        again = "run grow-checks --transcriptions again to drop it"
        for reg, rec in records.items():
            lid, e, row = line_ids.get(reg, reg), entries.get(reg), loaded.get(reg) or {}
            if row.get("withdrawn") == "wrong":
                why = "withdrawn as wrong"
            elif row and row["submission"] != (rec.get(TASK) or {}).get("submission"):
                why = (
                    "its loaded answer grew from another save: drop the line from the file "
                    "(grow-checks --transcriptions does), and it is withdrawn as changed"
                )
            elif e is None or e["page"] != page:
                why = (
                    "no longer a candidate: its save matches a reading shown, or is gone: "
                    + again
                )
            elif e["problems"]:
                why = f"no longer qualifies ({'; '.join(e['problems'])}): {again}"
            elif rec.get("status") != "done" or not isinstance(rec.get("text"), str):
                why = "not saved done"
            elif tx.normalize(rec["text"]) != e["text"]:
                why = "differs from the line's final text now: run grow-checks again"
            elif (rec.get(TASK) or {}).get("submission") != e["submission"]:
                why = "grown from another save: run grow-checks again"
            elif reg in stale:
                why = f"not verified ({stale[reg]})"
            else:
                why = None
            if why:
                problems.append(f"{lid}: {why}")
                continue
            rows.append(
                (reg, book, page, tx.fold(rec["text"]), rec["text"], e["submission"],
                 f"{TASK}/{path.name}", json.dumps(latest[reg]))
            )
    if problems:
        more = f"; and {len(problems) - 20} more" if len(problems) > 20 else ""
        raise SeedError(f"grown answers not loaded: {'; '.join(problems[:20])}{more}")
    for row in rows:
        conn.execute(
            "INSERT INTO grown_answer (region, book, page, answer, raw, submission, source, "
            "verified) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (region) DO UPDATE "
            "SET answer = EXCLUDED.answer, raw = EXCLUDED.raw, "
            "submission = EXCLUDED.submission, source = EXCLUDED.source, "
            "verified = EXCLUDED.verified, loaded_at = now(), withdrawn = NULL, "
            "withdrawn_at = NULL",
            row,
        )
    withdrawn = conn.execute(
        """UPDATE grown_answer g SET withdrawn_at = now(),
                  withdrawn = CASE WHEN EXISTS (SELECT 1 FROM practice_page p
                                                WHERE p.book = g.book AND p.page = g.page)
                              THEN 'practice' ELSE 'changed' END
           WHERE g.book = %s AND g.withdrawn IS NULL AND NOT g.region = ANY(%s)
           RETURNING g.region""",
        (book, [r[0] for r in rows]),
    ).fetchall()
    return {
        "pages": len({r[2] for r in rows}),
        "answers": len(rows),
        "withdrawn": len(withdrawn),
    }


# ------------------------------------------------------------------ serving (G2)


# The line's final text is still its answer's save: its latest save is the one the answer
# grew from, on a claim still done (not requeued: ``labeler.requeue``), and no decision is
# on the line. A condition on ``grown_answer g``. A line that fails it is left until
# ``load-grown`` withdraws it as ``changed``. Its latest save of any claim, not only of a
# done one: a later save, even in a claim in progress, is stricter, and only holds a
# check back.
UNCHANGED = """NOT EXISTS (SELECT 1 FROM decision d WHERE d.region = g.region)
              AND g.submission = (SELECT s.id FROM submission s WHERE s.region = g.region
                                  ORDER BY s.id DESC LIMIT 1)
              AND EXISTS (SELECT 1 FROM submission s JOIN claim c ON c.id = s.claim
                          WHERE s.id = g.submission AND c.state = 'done')"""


def share(conn: psycopg.Connection) -> float:
    """``grown_share`` from ``config`` (0 if the key is missing)."""
    return float(config(conn).get("grown_share", 0))


def pending(conn: psycopg.Connection, me: dict) -> dict | None:
    """My unanswered grown check of my chosen book: its lease, served before anything
    new, as ``known.pending`` serves a planted one. One whose answer is withdrawn, whose
    line a bad-crop fix has retired or whose final text has changed since (``UNCHANGED``),
    whose page I have claimed since, or which is a practice page or published by a
    release now, is never served: it stays unanswered, counted nowhere, and a new check
    may be drawn."""
    return conn.execute(
        f"""SELECT l.* FROM grown_item k JOIN pick_lease l ON l.id = k.lease
            JOIN grown_answer g ON g.region = k.region AND g.withdrawn IS NULL
            JOIN region r ON r.region = k.region AND r.state = 'live'
            WHERE k.contributor = %(me)s AND k.answered_at IS NULL AND r.book = %(book)s
              AND (r.book, r.page) NOT IN (SELECT book, page FROM claim
                                           WHERE contributor = %(me)s)
              AND (r.book, r.page) NOT IN (SELECT book, page FROM practice_page)
              AND NOT {RELEASED}
              AND {UNCHANGED}
            ORDER BY k.id LIMIT 1""",
        {"me": me["id"], "book": chosen_book(conn, me)},
    ).fetchone()


def draw(
    conn: psycopg.Connection, me: dict, rng: random.Random, skip: set[str] = frozenset()
) -> dict | None:
    """A new grown check for me (module docstring, "Served"), as a ``pick_lease`` row with
    no holder yet (the caller leases it), or None when no loaded answer is open to me.
    The open ones are tried in a random order until one makes an item (``make``).
    ``skip``: the regions of the real items open to me (``adjudicate.next_item``)."""
    rows = conn.execute(
        f"""SELECT g.region, g.answer, r.readings, r.prefill FROM grown_answer g
            JOIN region r ON r.region = g.region AND r.state = 'live'
            WHERE g.withdrawn IS NULL AND g.book = %(book)s
              AND (r.book, r.page) NOT IN (SELECT book, page FROM claim
                                           WHERE contributor = %(me)s)
              AND (r.book, r.page) NOT IN (SELECT book, page FROM practice_page)
              AND NOT {RELEASED}
              AND EXISTS (SELECT 1 FROM claim c WHERE c.book = r.book AND c.page = r.page
                          AND c.pass = 'A' AND c.state = 'done' AND c.contributor <> %(me)s)
              AND NOT EXISTS (SELECT 1 FROM grown_item k WHERE k.region = g.region
                              AND k.contributor = %(me)s)
              AND {UNCHANGED}
            ORDER BY g.region""",
        {"me": me["id"], "book": chosen_book(conn, me)},
    ).fetchall()
    rows = [r for r in rows if r["region"] not in skip]
    rng.shuffle(rows)
    for r in rows:
        opts = make(tx.normalize(r["answer"]), machine(r["prefill"]), r["readings"] or {}, rng)
        if opts is None:
            continue
        k = conn.execute(
            "INSERT INTO grown_item (region, contributor) VALUES (%s, %s) RETURNING id",
            (r["region"], me["id"]),
        ).fetchone()
        lease = conn.execute(
            "INSERT INTO pick_lease (item, region, options) VALUES (%s, %s, %s) RETURNING *",
            (f"{PREFIX}{k['id']}", r["region"], json.dumps(opts)),
        ).fetchone()
        conn.execute("UPDATE grown_item SET lease = %s WHERE id = %s", (lease["id"], k["id"]))
        return lease
    return None


def make(
    answer: str, prefill: str | None, readings: dict, rng: random.Random
) -> list[dict] | None:
    """A grown check's two options ``[{key, text, src}]`` (maintainer, 2026-12-23, G2-D4):
    the line's machine text (``prefill``, as read: ``claims.machine``), as every real
    item shows it and the public draft has it, and the other wrong reading nearest
    ``answer`` (``known.wrong_readings``), shuffled under opaque keys, with no plant
    (``src`` private: ``machine``, ``wrong``). None when the machine text is missing,
    right, or has a character outside the allowlist, or when no other wrong reading is
    left."""
    if item_problems(answer, prefill, readings):
        return None
    opts = [{"key": rd.key(rng), "text": t, "src": src}
            for t, src in ((prefill, "machine"), (_others(answer, prefill, readings)[0], SOURCE))]
    rng.shuffle(opts)
    return opts


def item_problems(answer: str, prefill: str | None, readings: dict) -> list[str]:
    """Why a line with ``answer`` can't make a grown check (``make``), as ``candidates``
    reports it; empty when it can. ``prefill``: the machine text as read
    (``claims.machine``). A machine text missing, outside the allowlist or the answer
    itself has its own reason; "fewer than two distinct wrong readings" when no wrong
    reading is left beside the machine text."""
    out = []
    if not prefill:
        out.append("no machine text")
    elif tx.unlisted(prefill):
        out.append("a machine text outside the allowlist")
    elif prefill == answer:
        out.append("its machine text is the answer")
    if not _others(answer, prefill, readings):
        out.append("fewer than two distinct wrong readings")
    return out


def _others(answer: str, prefill: str | None, readings: dict) -> list[str]:
    """The line's wrong readings other than its machine text, nearest ``answer`` first."""
    return [t for t in known.wrong_readings(readings, answer, len(_texts(readings)))
            if t != prefill]


def _texts(readings: dict) -> list[str]:
    """Every reading of the line, of the trio's and the engines'."""
    return [t for group in ("trio", "engines") for t in (readings.get(group) or {}).values()]


def by_client_id(conn: psycopg.Connection, client_id: str) -> dict | None:
    """The grown check a ``client_id`` answered, if any."""
    return conn.execute("SELECT * FROM grown_item WHERE client_id = %s", (client_id,)).fetchone()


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
    """Answer my leased grown check (module docstring, "Scored"), stored in
    ``grown_item``, never in ``decision``. ``raw``: the option's text or the typed line,
    already checked as a decision is. The row is locked and checked again here, after the
    lease's lock: a second answer is refused. A save that isn't the answer raises a
    ``grown disagreement`` alert. Returns the row."""
    k = conn.execute(
        "SELECT * FROM grown_item WHERE lease = %s FOR UPDATE", (lease["id"],)
    ).fetchone()
    if k["answered_at"] is not None:
        raise Conflict("this item is already decided")
    g = conn.execute(
        "SELECT answer, book, page FROM grown_answer WHERE region = %s", (k["region"],)
    ).fetchone()
    want, saved = tx.normalize(g["answer"]), tx.normalize(raw)
    nearest = min(plants.lev(tx.normalize(o["text"]), want) for o in lease["options"])
    row = conn.execute(
        """UPDATE grown_item SET client_id = %s, pick = %s, raw_text = %s, seconds = %s,
                  answered_at = now(), matched = %s, distance = %s, nearest = %s
           WHERE id = %s RETURNING *""",
        (client_id, key, raw, seconds, saved == want, plants.lev(saved, want), nearest, k["id"]),
    ).fetchone()
    if not row["matched"]:
        alert(
            conn, "grown disagreement", me["id"], g["book"], g["page"],
            {"grown_item": k["id"], "region": k["region"]},
        )
    return row


def withdraw(conn: psycopg.Connection, line_id: str, book: str) -> dict:
    """Withdraw a loaded grown answer as ``wrong`` (module docstring; G2-D2): the line
    ``line_id`` as the labeler holds it (the admin page and the alerts name it so), of
    ``book``. Refused unless its answer is loaded (404) and not withdrawn as ``wrong``
    already (409); one withdrawn as ``practice`` or ``changed`` becomes ``wrong``, so the
    checks answered on it leave the count. Sets ``withdrawn_at`` and logs one JSON line
    with the ids, never the text. Returns ``{line_id, region, withdrawn, was}``."""
    try:
        of = ids.own(line_id)[0]
    except ValueError as e:
        raise Invalid(str(e)) from None
    if of != book:
        raise Invalid(f"{line_id} is a {of} line, not {book}'s (--book)")
    g = conn.execute(
        """SELECT g.region, g.withdrawn FROM grown_answer g JOIN region r ON r.region = g.region
           WHERE r.line_id = %s AND g.book = %s FOR UPDATE OF g""",
        (line_id, book),
    ).fetchone()
    if g is None:
        raise NotFound(f"no grown answer is loaded for {line_id}")
    if g["withdrawn"] == "wrong":
        raise Conflict(f"{line_id}'s grown answer is withdrawn as wrong already")
    conn.execute(
        "UPDATE grown_answer SET withdrawn = 'wrong', withdrawn_at = now() WHERE region = %s",
        (g["region"],),
    )
    out = {"line_id": line_id, "region": g["region"], "withdrawn": "wrong", "was": g["withdrawn"]}
    # WARNING: the "labeler" logger has no handler under uvicorn, and Python's last-resort
    # handler writes WARNING and above only. Not an alert: no ``alert`` key.
    log.warning(json.dumps({"grown_withdrawn": g["region"], **out}))
    return out
