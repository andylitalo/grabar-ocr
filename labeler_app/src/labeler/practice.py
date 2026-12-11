"""Practice pages and trust (docs/phase_12_hosted_labeler.md, "Contributors" and
"Practice pages"; maintainer, 2026-12-07). Every function runs inside the caller's
transaction (``conn``).

**Trust.** A contributor is ``practice`` (new), ``trained`` or ``paused``
(``contributor.trust``). Only ``trained`` contributors and admins do real work: claims,
saves on them, reports and decisions (``gate``). Passing every practice page makes a
contributor ``trained``; every other change is the maintainer's (``set_trust``: the CLI
or the admin route), and each is recorded in ``trust_change``. A change away from
``trained`` releases the person's active claim, without counting toward "released
twice", and lets go any adjudication item they hold; any change stops an active practice
attempt (``stopped``). Setting
``practice`` again starts the practice pages afresh: tries count from ``trust_at``.

**Practice.** The practice pages (``practice_page``, loaded with their keys by
``labeler.cli load-practice``) are taken in order, one attempt at a time. An attempt
shows every keyed line of its page as pass A shows a package line: the line's options
(``readings.compose``), or an empty box for about ``blank_rate`` of them. Saves are
answered at once with feedback: whether the line matches the key (both read with
``grabar_shared.text.normalize``), the key itself with every place they differ
(``differences``), and the plant on the line, if any, found or slipped by. Only a
line's first save is judged (``judged``); later saves get feedback but change nothing.
A difference at one of the key's poorly printed letters (``practice_key.worn``), where
the save has the letter the print looks like, carries it (``worn``), so the screen can
explain the convention: type the letter the context makes clear (maintainer,
2026-12-08). Such a line still differs from the key. Once every line has a first save
the attempt ends: ``passed`` when every first save matched and every plant was
caught, else ``failed``. A line counts only while its region is live and keyed
(``_COUNTED``): a line a bad-crop fix retires during an attempt drops out of it, its
saves and plant kept but no longer judged, so the attempt still ends (``start`` ends one
whose every remaining line has a first save). A failed page is tried again with the
plants moved to other lines; a page failed twice since ``trust_at`` blocks the
contributor (they can do nothing until the maintainer sets their trust) and alerts the
maintainer (``practice failed twice``). Passing the last page sets ``trained``.

**Plants** (``PLANTS`` per attempt, not the rate): drawn on distinct types where the
page allows (the types the contributor's latest attempt on another page didn't use come
first), each where every shown option and the key agree (``plants.draw_shared`` with
the key as an unshown last option), so undoing the plant gives the key. A retry draws on
lines that carried no plant in the contributor's earlier tries of the page when it can.
A plant is scored on its line's first save; a miss counts in the plant-miss alert's
window (``claims.recent_plants``), never in *c* (``adjudicate.catch_rate`` counts only
plants drawn at the rate).

**Removal** (``remove``, ``labeler.cli remove-practice``): a practice page no
contributor has tried leaves the practice pages with its keys, back to an ordinary page;
anyone in practice who has now passed every remaining page becomes ``trained``. A page
with any attempt is refused, so no one's practice history is discarded.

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
from grabar_shared import text as tx

from . import claims, plants
from . import readings as rd
from .errors import Conflict, Forbidden, Invalid, NotFound

TRUSTS = ("practice", "trained", "paused")
SOURCES = ("cli", "admin", "practice")
PLANTS = 3  # per practice attempt ("Contributors": ~3 each)
TRIES = 2  # a page failed this many times since trust_at blocks the contributor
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


# ------------------------------------------------------------------ trust


def gate(me: dict) -> None:
    """Real work (a claim, a save on one, a report, a decision) is for trained
    contributors and admins."""
    if me["role"] == "admin" or me["trust"] == "trained":
        return
    if me["trust"] == "paused":
        raise Forbidden("your labeling is paused: the maintainer will be in touch")
    raise Forbidden("the practice pages come first")


def set_trust(
    conn: psycopg.Connection,
    contributor: int,
    trust: str,
    source: str,
    *,
    admin: int | None = None,
    note: str | None = None,
) -> dict:
    """Set a contributor's trust (module docstring), record the change, release their
    active claim and let go any pick item they hold when they leave ``trained`` (``gate``
    refuses them both), and stop an active practice attempt."""
    if trust not in TRUSTS:
        raise Invalid(f"unknown trust {trust!r}; expected one of {TRUSTS}")
    if source not in SOURCES:
        raise Invalid(f"unknown source {source!r}; expected one of {SOURCES}")
    row = conn.execute(
        "UPDATE contributor SET trust = %s, trust_at = now() WHERE id = %s RETURNING *",
        (trust, contributor),
    ).fetchone()
    if row is None:
        raise NotFound(f"no contributor {contributor}")
    conn.execute(
        "INSERT INTO trust_change (contributor, trust, source, admin, note) "
        "VALUES (%s, %s, %s, %s, %s)",
        (contributor, trust, source, admin, note),
    )
    conn.execute(
        "UPDATE practice_attempt SET state = 'stopped', ended_at = now() "
        "WHERE contributor = %s AND state = 'active'",
        (contributor,),
    )
    if trust != "trained":
        for c in conn.execute(
            "UPDATE claim SET state = 'released', ended_at = now() "
            "WHERE contributor = %s AND state = 'active' RETURNING page",
            (contributor,),
        ).fetchall():
            conn.execute("UPDATE page SET requeued_at = now() WHERE page = %s", (c["page"],))
        # the next decider takes it at once, as when a role is set back (admin.set_role)
        conn.execute(
            "UPDATE pick_lease SET until = NULL WHERE contributor = %s AND until IS NOT NULL",
            (contributor,),
        )
    return row


def by_uid(conn: psycopg.Connection, uid: str) -> dict:
    row = conn.execute("SELECT * FROM contributor WHERE uid = %s", (uid,)).fetchone()
    if row is None:
        raise NotFound(f"no contributor with uid {uid!r}")
    return row


# ------------------------------------------------------------------ where a contributor stands


def pages(conn: psycopg.Connection) -> list[int]:
    """The practice pages, in the order they are taken."""
    return [r["page"] for r in conn.execute("SELECT page FROM practice_page ORDER BY ord, page")]


def is_practice_page(conn: psycopg.Connection, page: int) -> bool:
    return (
        conn.execute("SELECT 1 FROM practice_page WHERE page = %s", (page,)).fetchone() is not None
    )


def status(conn: psycopg.Connection, me: dict) -> dict | None:
    """Where a ``practice`` contributor stands (None for anyone else): ``state``
    ``active`` (an attempt open: ``attempt``), ``todo`` (``next`` is the page to try),
    ``blocked`` (a page failed ``TRIES`` times), ``passed`` (every page passed; trust is
    ``trained`` by then) or ``none`` (no practice pages loaded yet); and per page its
    tries since ``trust_at``, failed and passed. Admins never practise."""
    if me["trust"] != "practice" or me["role"] == "admin":
        return None
    rows = conn.execute(
        """SELECT pp.page, p.page_number,
                  count(a.id) FILTER (WHERE a.state IN ('passed', 'failed')) AS tries,
                  count(a.id) FILTER (WHERE a.state = 'failed') AS failed,
                  bool_or(a.state = 'passed') AS passed,
                  max(a.id) FILTER (WHERE a.state = 'active') AS active
           FROM practice_page pp JOIN page p ON p.page = pp.page
           LEFT JOIN practice_attempt a ON a.page = pp.page AND a.contributor = %s
                AND a.started_at >= %s
           GROUP BY pp.page, pp.ord, p.page_number ORDER BY pp.ord, pp.page""",
        (me["id"], me["trust_at"]),
    ).fetchall()
    out = [
        {
            "page": r["page"],
            "page_number": r["page_number"],
            "tries": r["tries"],
            "failed": r["failed"],
            "passed": bool(r["passed"]),
        }
        for r in rows
    ]
    active = next((r["active"] for r in rows if r["active"] is not None), None)
    nxt = next((p["page"] for p in out if not p["passed"]), None)
    if not out:
        state = "none"
    elif active is not None:
        state = "active"
    elif any(p["failed"] >= TRIES and not p["passed"] for p in out):
        state = "blocked"
    elif nxt is None:
        state = "passed"
    else:
        state = "todo"
    return {"state": state, "attempt": active, "next": nxt, "pages": out, "tries": TRIES}


def remove(conn: psycopg.Connection, page: int) -> dict:
    """Take practice page ``page`` out of the practice pages, with its keys (module
    docstring): its lines become ordinary lines again, served for review and in their
    groups. Refused when the page isn't a practice page, or when anyone has tried it
    (any attempt, in any state), so no practice history is discarded. Then everyone in
    practice who has passed every remaining page becomes ``trained`` (``source``
    ``practice``), as passing the last page does. Counts: ``keys`` removed, and the
    contributors made ``trained`` (``trained``: their ids)."""
    if (
        conn.execute("SELECT 1 FROM practice_page WHERE page = %s FOR UPDATE", (page,)).fetchone()
        is None
    ):  # locked: a start on it waits, then is refused (start: "the practice pages changed")
        raise NotFound(f"page {page} is not a practice page")
    tried = conn.execute(
        "SELECT count(*) AS n, count(DISTINCT contributor) AS people "
        "FROM practice_attempt WHERE page = %s",
        (page,),
    ).fetchone()
    if tried["n"]:
        raise Conflict(
            f"practice page {page} has {tried['n']} attempt(s) by {tried['people']} "
            "contributor(s): removing it would discard their practice history"
        )
    keys = conn.execute("DELETE FROM practice_key WHERE page = %s", (page,)).rowcount
    conn.execute("DELETE FROM practice_page WHERE page = %s", (page,))
    trained = []
    for who in conn.execute(
        "SELECT * FROM contributor WHERE trust = 'practice' AND role <> 'admin' ORDER BY id"
    ).fetchall():
        st = status(conn, who)
        if st is not None and st["state"] == "passed":
            set_trust(
                conn,
                who["id"],
                "trained",
                "practice",
                note=f"practice page {page} removed: every other practice page passed",
            )
            trained.append(who["id"])
    return {"page": page, "keys": keys, "trained": trained}


# ------------------------------------------------------------------ an attempt


def start(conn: psycopg.Connection, me: dict, rng: random.Random | None = None) -> dict:
    """My active attempt (its activity renewed), else a new one on the next page
    (module docstring)."""
    if me["trust"] != "practice" or me["role"] == "admin":
        raise Forbidden("practice is for contributors in practice")
    st = status(conn, me)
    if st["state"] == "active":
        a = conn.execute(
            "UPDATE practice_attempt SET last_active_at = now() WHERE id = %s RETURNING *",
            (st["attempt"],),
        ).fetchone()
        # a bad-crop fix may have retired its last unsaved line: then it ends here
        return _finish(conn, me, a)
    if st["state"] == "none":
        raise NotFound("no practice pages yet: the maintainer will let you know")
    if st["state"] == "blocked":
        raise Forbidden(
            "thank you for your work on the practice pages: the maintainer will "
            "be in touch about next steps"
        )
    if st["state"] == "passed":
        raise Conflict("you have passed the practice pages")
    page = next(p for p in st["pages"] if p["page"] == st["next"])
    try:
        new = conn.execute(
            "INSERT INTO practice_attempt (contributor, page, n) VALUES (%s, %s, %s) RETURNING *",
            (me["id"], page["page"], page["tries"] + 1),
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
           WHERE k.page = %s AND r.state = 'live' ORDER BY r.ord""",
        (attempt["page"],),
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
            "WHERE a.contributor = %s AND a.page = %s AND a.id <> %s",
            (attempt["contributor"], attempt["page"], attempt["id"]),
        )
    }
    used = {
        r["type"]
        for r in conn.execute(
            """SELECT p.type FROM practice_plant p WHERE p.attempt = (
                   SELECT max(id) FROM practice_attempt WHERE contributor = %s AND page <> %s
                     AND id <> %s)""",
            (attempt["contributor"], attempt["page"], attempt["id"]),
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
    }


def package(conn: psycopg.Connection, me: dict, attempt_id: int) -> dict:
    """What the practice screen shows: the page, and its lines in reading order. Each
    practice line carries its options (``[{key, text, marks}]``, shuffled, none for a
    blank line) and its latest save, with the feedback on it once it has a first save;
    a line with no key (none, today) shows its machine text in grey."""
    a = own(conn, me, attempt_id)
    p = conn.execute("SELECT * FROM page WHERE page = %s", (a["page"],)).fetchone()
    rows = conn.execute(
        """SELECT r.region, r.line_id, r.ord, r.boundary, r.bbox, r.prefill AS machine,
                  pl.region IS NOT NULL AS in_package, pl.options,
                  pp.at AS plant_at, pp.original AS plant_original, pp.planted
           FROM region r
           LEFT JOIN practice_line pl ON pl.attempt = %(a)s AND pl.region = r.region
           LEFT JOIN practice_plant pp ON pp.attempt = %(a)s AND pp.region = r.region
           WHERE r.page = %(page)s AND r.state = 'live'
           ORDER BY r.ord""",
        {"a": attempt_id, "page": a["page"]},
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
    return {
        "attempt": summary(a),
        "page": {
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
    refused, 422), and answer with the feedback (module docstring). A retry with the same
    ``client_id`` returns the first answer. The line's first save is judged, and its plant
    scored; when it is the attempt's last line to get one, the attempt ends."""
    if status not in claims.STATUSES:
        raise Invalid(f"unknown status {status!r}; expected one of {claims.STATUSES}")
    if (key is None) == (text is None):
        raise Invalid("send either key (an option picked) or text (typed)")
    if key is not None and status != "done":
        raise Invalid("a picked option is saved as done")
    try:
        client_id = str(uuid.UUID(client_id))
    except ValueError:
        raise Invalid("client_id must be a UUID") from None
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
    if a["state"] != "active":
        raise Conflict(f"this practice page is {a['state']}: reload")
    pl = conn.execute(
        "SELECT options FROM practice_line WHERE attempt = %s AND region = %s",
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
        if tx.unlisted(tx.fold(text)):
            status = "invalid"
    folded = tx.normalize(text)
    if status == "done" and not folded:
        raise Invalid("the line is empty: type it, or mark it Illegible or Bad crop")
    bad = tx.unlisted(folded)
    if status == "done" and bad:
        chars = ", ".join(tx.describe(ch) for ch in dict.fromkeys(ch for _, ch in bad))
        raise Invalid(f"not in the allowlist: {chars}. Fix it, or mark the line Unlisted character")
    answer = conn.execute(
        "SELECT answer FROM practice_key WHERE region = %s", (region,)
    ).fetchone()["answer"]
    judged = _latest(conn, attempt_id, region) is None
    row = conn.execute(
        "INSERT INTO practice_save (client_id, attempt, region, contributor, text, raw_text, "
        "status, pick, judged, correct, seconds) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (
            client_id,
            attempt_id,
            region,
            me["id"],
            folded,
            text,
            status,
            key,
            judged,
            status == "done" and folded == tx.normalize(answer),
            seconds,
        ),
    ).fetchone()
    conn.execute("UPDATE practice_attempt SET last_active_at = now() WHERE id = %s", (attempt_id,))
    if judged:
        _score(conn, a, row, pl["options"])
        a = _finish(conn, me, a)
    return _answer(conn, a, row)


def _score(conn: psycopg.Connection, a: dict, s: dict, options: list[dict]) -> None:
    """The plant on a line, scored on its first save as ``claims.score_plants`` scores
    one (against the option picked or, typed, the closest; the save folded, before the
    ``՚ի`` rule), and caught whenever the save matches the key; a miss may alert the
    maintainer."""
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
    got = None  # a line marked illegible, bad crop or unlisted wasn't checked
    if s["status"] == "done":  # the key itself always undoes the plant
        got = s["correct"] or plants.caught(o["text"], plant, submitted)
    conn.execute(
        "UPDATE practice_plant SET caught = %s, shown = %s, shown_pos = %s, scored_at = now() "
        "WHERE attempt = %s AND region = %s",
        (got, o["text"], pos, a["id"], s["region"]),
    )
    if got is False:
        claims.plant_misses(conn, a["contributor"], a["page"], {"practice_attempt": a["id"]})


def _finish(conn: psycopg.Connection, me: dict, a: dict) -> dict:
    """End an active attempt once every line that counts (``_COUNTED``) has a first
    save: passed or failed (module docstring). Passing the last page makes the
    contributor ``trained``; a page failed ``TRIES`` times alerts the maintainer."""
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
    t = conn.execute(
        f"""SELECT count(*) FILTER (WHERE NOT s.correct) AS wrong,
                  (SELECT count(*) FROM practice_plant p WHERE p.attempt = %(a)s
                     AND p.caught IS NOT TRUE AND {_COUNTED.format(t="p")}) AS missed
           FROM practice_save s WHERE s.attempt = %(a)s AND s.judged
             AND {_COUNTED.format(t="s")}""",
        {"a": a["id"]},
    ).fetchone()
    passed = t["wrong"] == 0 and t["missed"] == 0
    a = conn.execute(
        "UPDATE practice_attempt SET state = %s, ended_at = now() WHERE id = %s RETURNING *",
        ("passed" if passed else "failed", a["id"]),
    ).fetchone()
    me = conn.execute("SELECT * FROM contributor WHERE id = %s", (me["id"],)).fetchone()
    st = status(conn, me)
    if st["state"] == "passed":
        set_trust(conn, me["id"], "trained", "practice")
    elif st["state"] == "blocked":
        claims.alert(
            conn,
            "practice failed twice",
            me["id"],
            a["page"],
            {"practice_attempt": a["id"], "lines_wrong": t["wrong"], "plants_missed": t["missed"]},
        )
    return a


def _answer(conn: psycopg.Connection, a: dict, s: dict) -> dict:
    """A save as the screen gets it, with the feedback: whether it matches the key, the
    key (read with today's rules), every place a done save differs from it
    (``differences``, each with its poorly printed letter: ``worn``), and the line's plant
    once scored."""
    k = conn.execute(
        "SELECT answer, worn FROM practice_key WHERE region = %s", (s["region"],)
    ).fetchone()
    keyed = tx.normalize(k["answer"])
    saved = claims.saved_text(s)
    correct = s["status"] == "done" and saved == keyed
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
            "diffs": worn(differences(saved, keyed), saved, keyed, k["worn"])
            if s["status"] == "done"
            else [],
            "plant": None if p is None else claims.plant_view(p),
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


def result(conn: psycopg.Connection, me: dict, attempt_id: int) -> dict:
    """The end of a practice page, once its attempt has ended: its lines that counted
    when it ended (``_COUNTED_AT``, as ``_finish`` judged it) right on the first save,
    their plants found or slipped by, and where the contributor stands now (``status``;
    None once trained)."""
    a = own(conn, me, attempt_id)
    if a["state"] == "active":
        raise Conflict("the practice page isn't done yet")
    t = conn.execute(
        f"""SELECT count(*) AS lines, count(*) FILTER (WHERE correct) AS n_right,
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
    me = conn.execute("SELECT * FROM contributor WHERE id = %s", (me["id"],)).fetchone()
    return {
        "attempt": summary(a),
        "lines": t["lines"],
        "right": t["n_right"],
        "seconds": t["seconds"],
        "plants": found,
        "trust": me["trust"],
        "practice": status(conn, me),
    }


def report(conn: psycopg.Connection, contributor: int) -> dict:
    """Admins: a contributor's trust, its changes, the claim a change away from
    ``trained`` would release (``claim``: their active one, or None; the admin page asks
    before such a change), and every practice attempt with each line's first save against
    the key and its plant (the admin may see keys)."""
    me = conn.execute("SELECT * FROM contributor WHERE id = %s", (contributor,)).fetchone()
    if me is None:
        raise NotFound(f"no contributor {contributor}")
    held = conn.execute(  # what set_trust releases
        "SELECT c.id, c.page, p.page_number FROM claim c JOIN page p ON p.page = c.page "
        "WHERE c.contributor = %s AND c.state = 'active'",
        (contributor,),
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
            "SELECT * FROM trust_change WHERE contributor = %s ORDER BY id", (contributor,)
        )
    ]
    attempts = []
    for a in conn.execute(
        "SELECT * FROM practice_attempt WHERE contributor = %s ORDER BY id", (contributor,)
    ).fetchall():
        lines = []
        for r in conn.execute(
            """SELECT r.line_id, k.answer, s.raw_text, s.status, s.correct, s.seconds
               FROM practice_line pl JOIN region r ON r.region = pl.region
               JOIN practice_key k ON k.region = pl.region
               LEFT JOIN practice_save s ON s.attempt = pl.attempt AND s.region = pl.region
                    AND s.judged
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
                    "seconds": r["seconds"],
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
        "trust": me["trust"],
        "trust_at": me["trust_at"].isoformat(),
        "practice": status(conn, me),
        "claim": None if held is None else dict(held),
        "changes": changes,
        "attempts": attempts,
    }


def image_page(conn: psycopg.Connection, me: dict, attempt_id: int) -> int:
    return own(conn, me, attempt_id)["page"]
