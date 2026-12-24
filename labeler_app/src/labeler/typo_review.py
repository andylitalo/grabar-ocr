"""The maintainer's typo queue (docs/phase_12_hosted_labeler.md, "Typos in the print";
maintainer, 2026-12-08). Every function runs inside the caller's
transaction; the routes check the caller is an admin.

The queue lists each place of a line's final text, as the export computes it, where a
contributor marked a typo or the maintainer gave a verdict (``typos.placed``): the
printed words, each intended reading with who gave it, and the latest verdict. A line
with a change waiting for a decision (an open adjudication item) is ``waiting``: its
final text isn't settled, so no verdict is taken on it until the item is decided.

A verdict (``judge``) is ``typo`` (with its class, as ``corpus/TYPOS.md`` classes typos:
it goes on the public list), ``not-typo`` (printed so, rightly), or ``misread`` (the print
has the intended reading). A ``misread`` corrects the line: a decision with the intended
words in place of the printed ones (item ``typo:<client id>``, a fix, never an audit
find), so the line is ``resolved``; on the maintainer's own page too, a fix exempt from
adjudication's rule that nobody decides their own change. It is taken only on a reviewed
line (``single``, ``verified`` or ``resolved``): on any other, a decision would count an
audit line as audited without its review, and never when it would leave the line empty
(422). The maintainer may give a verdict on any live line, marked or not (the typos
``corpus/TYPOS.md`` already lists, or one outside a package), and on a line they
reviewed themselves. The verdict's note is public: it is published in ``typos.jsonl``.

Gold answers are never read here, and the queue never says whether a line is gold.
"""

from __future__ import annotations

import uuid

import psycopg

from grabar_shared import text as tx

from . import adjudicate
from . import export as ex
from . import typos as ty
from .errors import Conflict, Invalid, NotFound

REVIEWED = ("single", "verified", "resolved")


def _held(conn: psycopg.Connection) -> set[str]:
    """Lines with an open adjudication item."""
    return {it["region"] for it in adjudicate.items(conn)}


def _geometry(conn: psycopg.Connection, regions: list[str]) -> dict[str, dict]:
    """Each region's ``bbox`` and ``boundary``, for its line image on the admin page."""
    return {
        r["region"]: r
        for r in conn.execute(
            "SELECT region, bbox, boundary FROM region WHERE region = ANY(%s)", (regions,)
        )
    }


def _row(
    r: dict,
    final: dict,
    p: ty.Place,
    names: dict[int, str],
    page_number: str | None,
    geo: dict,
    held: bool,
) -> dict:
    """A place as the queue lists it: region ``r``'s line, its final text, the place's
    words (``at``, ``end``: their code points in the text, ``typos.span``), each intended
    reading with who gave it, the verdict, and whether it waits."""
    readings: dict[str, list[dict]] = {}
    for m in p.marks:
        readings.setdefault(m["intended"], []).append(
            {"by": names[m["contributor"]], "pass": m["pass"], "at": m["at"].isoformat()}
        )
    v = p.verdict
    at, end = ty.span(final["text"], ty.Mark(p.word, p.printed, ""))
    return {
        "region": r["region"],
        "line_id": r["line_id"],
        "page": r["page"],
        "page_number": page_number,
        "bbox": geo["bbox"],
        "boundary": geo["boundary"],
        "text": final["text"],
        "status": final["status"],
        "word": p.word,
        "count": p.count,
        "printed": p.printed,
        "at": at,
        "end": end,
        "intended": [{"text": t, "marks": ms} for t, ms in readings.items()],
        "verdict": None
        if v is None
        else {
            "verdict": v["verdict"],
            "class": v["class"],
            "intended": v["intended"],
            "note": v["note"],
            "by": names[v["admin"]],
            "at": v["at"].isoformat(),
        },
        "waiting": held,
    }


def queue(conn: psycopg.Connection, book: str) -> list[dict]:
    """Every marked or judged place on ``book``'s final texts: places with no verdict first,
    then in page and line order. Each row carries its line's ``bbox`` and ``boundary``
    for the line image (the page image: ``GET /api/admin/pages/{page}/image``)."""
    st = ex.read_state(conn, book)
    finals = ex.finals_of(st)
    places = ty.placed(conn, st.subs, finals)
    held = _held(conn)
    geo = _geometry(conn, list(places))
    printed_as = {p["page"]: p["page_number"] for p in st.pages}
    names = {c["id"]: c["first_name"] for c in st.contributors}
    out = [
        _row(r, finals[r["region"]], p, names, printed_as[r["page"]], geo[r["region"]], reg in held)
        for r in st.regions
        if (reg := r["region"]) in places
        for p in places[reg]
    ]
    out.sort(key=lambda e: e["verdict"] is not None)  # stable: page and line order kept
    return out


def line(conn: psycopg.Connection, line_id: str) -> dict:
    """A live line as the queue would show it, for a verdict on a place nobody marked
    (module docstring): its final text and status, its geometry, whether it waits for a
    decision, and its marked or judged places (``places``, the queue's rows)."""
    r = conn.execute(
        "SELECT region, book FROM region WHERE line_id = %s AND state = 'live'", (line_id,)
    ).fetchone()
    if r is None:
        raise NotFound(f"no live line {line_id}")
    reg = r["region"]
    st = ex.read_state(conn, r["book"])  # a line id names its book (its prefix)
    finals = ex.finals_of(st)
    places = ty.placed(conn, st.subs, finals)
    region = next(x for x in st.regions if x["region"] == reg)
    page_number = next(p["page_number"] for p in st.pages if p["page"] == region["page"])
    geo = _geometry(conn, [reg])[reg]
    names = {c["id"]: c["first_name"] for c in st.contributors}
    held = reg in _held(conn)
    return {
        "region": reg,
        "line_id": line_id,
        "page": region["page"],
        "page_number": page_number,
        "bbox": geo["bbox"],
        "boundary": geo["boundary"],
        "text": finals[reg]["text"],
        "status": finals[reg]["status"],
        "waiting": held,
        "places": [
            _row(region, finals[reg], p, names, page_number, geo, held) for p in places.get(reg, [])
        ],
    }


def judge(
    conn: psycopg.Connection,
    me: dict,
    *,
    line_id: str,
    text: str,
    word: int,
    printed: str,
    intended: str,
    verdict: str,
    typo_class: str | None = None,
    note: str | None = None,
) -> dict:
    """The maintainer's verdict on words ``word``.. (``printed``) of the line ``line_id``,
    whose final text the queue showed as ``text`` (module docstring). Refused (409) when
    the line changed since, is marked illegible, bad crop or unlisted, or waits for a
    decision; a ``misread`` also when the line isn't reviewed."""
    if verdict not in ty.VERDICTS:
        raise Invalid(f"unknown verdict {verdict!r}; expected one of {ty.VERDICTS}")
    if (verdict == "typo") != (typo_class is not None):
        raise Invalid("a typo has a class, and only a typo")
    if typo_class is not None and typo_class not in ty.CLASSES:
        raise Invalid(f"unknown class {typo_class!r}; expected one of {ty.CLASSES}")
    # the line's page first, shared, as a decision takes it (``adjudicate.decide``): a
    # requeue locks it (``labeler.requeue``), so either it sees this verdict and refuses
    # the page, or this reads the line's text after it
    conn.execute(
        "SELECT 1 FROM page p JOIN region r ON r.book = p.book AND r.page = p.page "
        "WHERE r.line_id = %s AND r.state = 'live' FOR SHARE OF p",
        (line_id,),
    )
    # serialized with saves on the line (they take its row FOR SHARE) and with a retire
    r = conn.execute(
        "SELECT * FROM region WHERE line_id = %s AND state = 'live' FOR UPDATE", (line_id,)
    ).fetchone()
    if r is None:
        raise NotFound(f"no live line {line_id}")
    st = ex.read_state(conn, r["book"])
    final = ex.finals_of(st)[r["region"]]
    if final["status"] == "invalid" or not final["text"]:
        raise Conflict("this line is marked illegible, bad crop or unlisted: resolve it first")
    if final["text"] != text:
        raise Conflict("this line changed since it was shown: reload")
    if r["region"] in _held(conn):
        raise Conflict("this line has a change waiting for a decision: decide it first")
    try:
        m = ty.make(text, word, printed, intended)
    except ty.MarkError as e:
        raise Invalid(f"typo: {e}") from None
    decision = None
    if verdict == "misread":
        if final["status"] not in REVIEWED:
            raise Conflict(
                "a misread corrects a reviewed line only: this one hasn't been reviewed yet"
            )
        toks = ty.tokens(text)
        raw = " ".join(toks[: m.word] + intended.split() + toks[m.word + m.count :])
        new = tx.normalize(raw)
        if not new:
            raise Invalid("the correction leaves the line empty: mark it in the line instead")
        pkg = st.package.get(r["region"])
        stratum = ex._stratum(pkg["options"]) if pkg else None  # as adjudication records it
        client_id = uuid.uuid4()
        decision = conn.execute(
            "INSERT INTO decision (client_id, item, region, contributor, pick, choice, text, "
            "raw_text, capital, fix, stratum) "
            "VALUES (%s, %s, %s, %s, NULL, 'typed', %s, %s, %s, true, %s) RETURNING id",
            (
                client_id,
                f"typo:{client_id}",
                r["region"],
                me["id"],
                new,
                raw,
                adjudicate.capital_change(r["capital"], text, new),
                stratum,
            ),
        ).fetchone()["id"]
    row = conn.execute(
        "INSERT INTO typo_verdict (region, text, word, count, printed, intended, verdict, "
        "class, note, admin, decision) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "RETURNING *",
        (
            r["region"],
            text,
            m.word,
            m.count,
            m.printed,
            m.intended,
            verdict,
            typo_class,
            note or None,
            me["id"],
            decision,
        ),
    ).fetchone()
    return {
        "line_id": line_id,
        "word": row["word"],
        "count": row["count"],
        "printed": row["printed"],
        "intended": row["intended"],
        "verdict": row["verdict"],
        "class": row["class"],
        "note": row["note"],
        "decision": decision is not None,
        "at": row["at"].isoformat(),
    }
