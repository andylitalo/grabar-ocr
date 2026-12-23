"""Grown checks, G1: which lines qualify, and their verified answers loaded
(docs/phase_12_hosted_labeler.md, "R1 design", Part 3; decided by the maintainer,
2026-12-23). Serving them on the pick screen is G2. Every function runs inside the
caller's transaction.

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
- it has two distinct wrong readings to show (``known.wrong_readings``);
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
``load-grown``. ``wrong`` (an answer the maintainer
found wrong) is G2's.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from grabar_shared import ids, jsonfmt
from grabar_shared import practice as shared_practice
from grabar_shared import text as tx

from . import adjudicate, known, plants
from . import export as ex
from .bundle import SeedError, refuse_public_transcriptions

TASK = "grown"  # the task in the private transcriptions
BY = "grow-checks"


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
        if len(known.wrong_readings(readings.get(reg, {}), a["text"], 2)) < 2:
            problems.append("fewer than two distinct wrong readings")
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
