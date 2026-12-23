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
  pass B, not an audit change waiting for its decision;
- no report on the line, no open adjudication item, no unanswered known-answer item;
- the text has no character outside the allowlist;
- it isn't gold, and its page isn't a practice page;
- the save has no typo mark: a decider who typed the intended form would be scored wrong
  on a convention, not a reading;
- it has two distinct wrong readings to show (``known.wrong_readings``).

**The answers** (``write``, ``labeler.cli grow-checks --transcriptions``) go in
``<transcriptions>/grown/page_<N>.json``, one file per page with a qualifying line,
holding those lines only, in the ``/transcribe`` records' shape with ``grown:
{submission, final_status}``, written through ``grabar_shared.jsonfmt`` as
``promote-practice`` writes a promoted key; region ids and ``typed_as`` unprefixed, in
the book's own form (``ids.own``). A page whose file is there but whose lines no longer
qualify gets an empty file, so loading again withdraws them. Each line is then checked on
its crop (``dev/line_review/practice --task grown``: the sheet, the verdicts in
``verify_<N>.jsonl``, poorly printed letters in ``worn_<N>.jsonl``, and the maintainer's
look).

**Loaded** (``load``, ``labeler.cli load-grown``) into ``grown_answer``, refused whole
unless every record is marked ``agree`` at its current text (``grabar_shared.practice``),
every poorly printed letter fits, and every line still qualifies with its final text and
its save the record's. Loading again replaces the set: a loaded line no longer in the
files is withdrawn, as ``practice`` when its page is a practice page now, else as
``changed``, and kept for the checks answered on it. ``wrong`` (an answer the maintainer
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

from . import adjudicate, known
from . import export as ex
from .bundle import SeedError

TASK = "grown"  # the task in the private transcriptions
BY = "grow-checks"
WITHDRAWN = ("practice", "changed", "wrong")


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
    out = []
    for o in opts:
        text, pos = o["text"], at.get(o["key"])
        planted = save["planted"]
        if pos is not None and planted is not None and text[pos : pos + len(planted)] == planted:
            text = text[:pos] + save["original"] + text[pos + len(planted) :]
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


def _refuse_public(transcriptions: Path, repo: Path) -> None:
    if transcriptions.resolve().is_relative_to(repo.resolve()):
        raise SeedError(
            f"{transcriptions} is inside this public repo: answers live in grabar-ocr-private"
        )


def write(
    conn: psycopg.Connection, transcriptions: Path, repo: Path, book: str
) -> tuple[list[dict], list[str]]:
    """Write ``<transcriptions>/grown/page_<N>.json`` for every page of ``book`` with a
    qualifying line, and an empty one for a page whose file is there but whose lines no
    longer qualify (module docstring). Returns the candidates and the paths written."""
    _refuse_public(transcriptions, repo)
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
    existing = {int(p.stem.removeprefix("page_")) for p in folder.glob("page_*.json")}
    written = []
    for page in sorted(set(by_page) | existing):
        path = folder / f"page_{page}.json"
        records = dict(sorted(by_page.get(page, {}).items()))
        path.write_text(jsonfmt.dumps(records), encoding="utf-8")
        written.append(str(path))
    return entries, written


def load(conn: psycopg.Connection, transcriptions: Path, repo: Path, book: str) -> dict:
    """Load ``book``'s verified grown answers from ``<transcriptions>/grown/`` into
    ``grown_answer`` (module docstring). Counts: pages, answers, withdrawn."""
    _refuse_public(transcriptions, repo)
    folder = transcriptions / TASK
    if not folder.is_dir():
        raise SeedError(f"no task {TASK!r} in {transcriptions}")
    entries = {e["region"]: e for e in candidates(conn, book)}
    line_ids = {
        r["region"]: r["line_id"]
        for r in conn.execute("SELECT region, line_id FROM region WHERE book = %s", (book,))
    }
    wrong = {
        r["region"]
        for r in conn.execute(
            "SELECT region FROM grown_answer WHERE book = %s AND withdrawn = 'wrong'", (book,)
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
        worn = [{**w, "region": ids.in_book(w["region"], book)} for w in worn]
        typed = {reg: rec.get("text") for reg, rec in records.items()
                 if isinstance(rec.get("text"), str)}
        stale = shared_practice.unverified(list(records), typed, verdicts)
        latest = shared_practice.current(verdicts)
        problems += [
            f"{line_ids.get(reg, reg)}: {why}"
            for reg, why in shared_practice.worn_problems(typed, worn)
        ]
        for reg, rec in records.items():
            lid, e = line_ids.get(reg, reg), entries.get(reg)
            if e is None or e["page"] != page:
                why = "no longer a candidate: its save matches a reading shown, or is gone"
            elif e["problems"]:
                why = f"no longer qualifies ({'; '.join(e['problems'])})"
            elif rec.get("status") != "done" or not isinstance(rec.get("text"), str):
                why = "not saved done"
            elif tx.normalize(rec["text"]) != e["text"]:
                why = "differs from the line's final text now: run grow-checks again"
            elif (rec.get(TASK) or {}).get("submission") != e["submission"]:
                why = "grown from another save: run grow-checks again"
            elif reg in stale:
                why = f"not verified ({stale[reg]})"
            elif reg in wrong:
                why = "withdrawn as wrong"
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
