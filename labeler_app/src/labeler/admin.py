"""The admin page's numbers (docs/phase_12_hosted_labeler.md, "Contributors" and "Audit:
gold lines and plants"; maintainer, 2026-12-07): per contributor their work, plants,
gold agreement and decisions; every alert; every scored plant; the catch rate; and how
often both readings on the pick screen are wrong ("R1 design", Part 2(a)); and how
often deciders catch real errors there, on the grown checks (Part 3). Every
function runs inside the caller's transaction; the route checks the caller is an admin.

**Roles** ("R1 design", Part 1b; maintainer, 2026-12-11): the admin page makes a
contributor a trusted labeler, who decides the adjudication queue, or sets them back
(``set_role``). Admins are set by ``labeler.cli add-contributor`` only.

Plant answers are shown here (the admin may see them); **gold answers never leave the
server**, even to an admin: a contributor's gold agreement is a count, compared here.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict

import psycopg
from grabar_shared import bound
from grabar_shared import text as tx
from grabar_shared.stats import clopper_pearson_lower, clopper_pearson_upper

from . import adjudicate
from .claims import (
    MISS_ALERT,
    MISS_WINDOW,
    PERSON_PLANTS,
    PRACTICE_PLANTS,
    plant_view,
    saved_text,
    served_books,
    typo_on_plant,
    unregistered_books,
)
from .errors import Conflict, Invalid, NotFound
from .export import parts_of, plan_alpha, title_of
from .practice import TRUST_AT_SQL, TRUST_SQL

log = logging.getLogger("labeler")

# The roles the admin page sets ("R1 design": an admin's row has no control).
ROLES = ("contributor", "trusted")

# Part 2(a)'s rule (maintainer, 2026-12-11): of the shared plants scored on the pick
# screen, call k the undone of n. With one-sided 95% Clopper–Pearson limits, the
# whole-line confirm is needed when the upper limit is below 0.90 (the catch rate the
# plan's projections assume), not needed when the lower limit is at least 0.75 (about the
# c_L the plan projects at the first consensus look); otherwise collect more.
BOTH_WRONG_ALPHA = 0.05
CONFIRM_NEEDED_BELOW = 0.90
CONFIRM_NOT_NEEDED_AT = 0.75

# Part 2(b)'s rule (maintainer, 2026-12-11) on the grown checks (Part 3, 2026-12-23):
# plants are easier than real errors when the grown checks' rate has a one-sided 95%
# upper limit below the planted checks' ĉ; 14 real errors show a 15-point gap.
GROWN_ALPHA = 0.05
GROWN_TARGET = 14


def stats(conn: psycopg.Connection, book: str, alpha: float | None = None) -> dict:
    """Everything the admin page shows of ``book``: the catch rate at ``alpha`` (default:
    the book's plan's α per look), both readings wrong (``both_wrong``), the contributors'
    numbers on it, its alerts and its plants, and the grown checks (``grown``)."""
    source = "query"
    if alpha is None:
        alpha, source = plan_alpha(conn, book), "plan"
        if alpha is None:
            raise Invalid(f"{book} has no audit plan in this database: pass alpha")
    alerts_ = alerts(conn, book)
    cr = catch_rate(conn, alpha, book)
    return {
        "book": book,
        "title": title_of(book),
        **parts_of(book),  # a printed number's part, for a book with two paginations
        # the books an admin may choose: the admin page names the book when there are two
        "books": served_books(conn, admin=True),
        # pages of books the registry doesn't name: served to no one (decision 8)
        "unregistered": unregistered_books(conn),
        "alpha": alpha,
        "alpha_from": source,
        "catch_rate": cr,
        "both_wrong": both_wrong(conn, book),
        "grown": grown(conn, book, cr["pooled"]["c"]),
        "contributors": contributors(conn, alerts_, book),
        "alerts": alerts_,
        "plants": plant_history(conn, book),
    }


def catch_rate(conn: psycopg.Connection, alpha: float, book: str) -> dict:
    """``adjudicate.catch_rate`` (per stratum, plants drawn at the rate only), plus the
    two strata pooled with its own lower limit, and the limit every bound uses: the
    lowest over the strata (``grabar_shared.bound.c_lower_min``)."""
    cr = adjudicate.catch_rate(conn, alpha, book=book)
    strata = {s: (v["caught"], v["plants"]) for s, v in cr["strata"].items()}
    k = sum(c for c, _ in strata.values())
    n = sum(p for _, p in strata.values())
    cr["pooled"] = {"plants": n, "caught": k, "c": k / n if n else None,
                    "c_lower": bound.c_lower(k, n, alpha)}
    cr["c_lower_min"] = bound.c_lower_min(strata, alpha)
    return cr


def contributors(conn: psycopg.Connection, alerts_: list[dict], book: str) -> list[dict]:
    """Each contributor, with their numbers on ``book`` (the plant-miss window is the
    alert's own, across books): their role, trust on the book and when it was set
    (``labeler.practice.trust_of``), done claims (``pages_done``), claims requeued
    (``requeued``: ``labeler.requeue``, no longer done),
    Can't Finish count, the lines saved (distinct lines per claim), the time of every save, their
    plants of every source (claims', known-answer items' and practice pages') scored, caught,
    missed and not checked, *c* = caught ÷ (caught + missed), the plant-miss alert's window
    (the last ``MISS_WINDOW`` checked plants in real work, practice left out, alerting at
    ``MISS_ALERT`` misses),
    their gold lines (the latest done save of each gold line in each claim) agreeing with the
    answer or not, their decisions on the adjudication queue (``audit:`` and ``report:``
    items; a typo verdict's correction is not one), their known-answer items answered
    (``checks``: ``{found, of}``, as home shows them; they are among the plants too),
    their alerts, the latest version of the contributor agreement they accepted and when
    (``agreement``, null before any; ``labeler.agreement``), and their credit choice."""
    people = conn.execute(
        f"""SELECT id, first_name, last_name, role, disabled, credit,
                  {TRUST_SQL.format(k="contributor")} AS trust,
                  {TRUST_AT_SQL.format(k="contributor")} AS trust_at,
                  a.version AS agreement_version, a.agreed_at
           FROM contributor LEFT JOIN LATERAL (
               SELECT version, agreed_at FROM agreement_acceptance
               WHERE contributor = contributor.id ORDER BY version DESC LIMIT 1
           ) a ON true
           ORDER BY id""",
        {"book": book},
    ).fetchall()
    claims_ = {
        r["contributor"]: r
        for r in conn.execute(
            """SELECT contributor, count(*) FILTER (WHERE state = 'done') AS pages_done,
                      count(*) FILTER (WHERE state = 'requeued') AS requeued,
                      sum(releases)::int AS releases
               FROM claim WHERE book = %s GROUP BY contributor""",
            (book,),
        )
    }
    saves = {
        r["contributor"]: r
        for r in conn.execute(
            """SELECT s.contributor, count(DISTINCT (s.claim, s.region)) AS lines,
                      coalesce(sum(s.seconds), 0) AS seconds, max(s.at) AS last_save
               FROM submission s JOIN claim c ON c.id = s.claim
               WHERE c.book = %s GROUP BY s.contributor""",
            (book,),
        )
    }
    plants = {
        r["contributor"]: r
        for r in conn.execute(
            f"""SELECT contributor, count(*) AS scored,
                      count(*) FILTER (WHERE caught) AS caught,
                      count(*) FILTER (WHERE NOT caught) AS missed,
                      count(*) FILTER (WHERE caught IS NULL) AS not_checked
               FROM (SELECT * FROM {PERSON_PLANTS} r UNION ALL SELECT * FROM {PRACTICE_PLANTS} q) w
               WHERE scored_at IS NOT NULL
                 AND EXISTS (SELECT 1 FROM region g WHERE g.region = w.region AND g.book = %s)
               GROUP BY contributor""",
            (book,),
        )
    }
    decisions = {
        r["contributor"]: r["n"]
        for r in conn.execute(
            """SELECT d.contributor, count(*) AS n FROM decision d JOIN region r USING (region)
               WHERE r.book = %s AND split_part(d.item, ':', 1) IN ('audit', 'report')
               GROUP BY d.contributor""",
            (book,),
        )
    }
    checks = {
        r["contributor"]: {"found": r["found"], "of": r["of"]}
        for r in conn.execute(
            """SELECT k.contributor, count(*) FILTER (WHERE k.caught) AS found, count(*) AS of
               FROM known_item k JOIN region r USING (region)
               WHERE r.book = %s AND k.answered_at IS NOT NULL GROUP BY k.contributor""",
            (book,),
        )
    }
    recent = recent_windows(conn)
    gold = _gold_agreement(conn, book)
    n_alerts: dict[int, int] = defaultdict(int)
    for a in alerts_:
        if a["contributor"] is not None:
            n_alerts[a["contributor"]] += 1
    out = []
    for r in people:
        k = claims_.get(r["id"], {})
        sv = saves.get(r["id"], {})
        p = plants.get(r["id"], {})
        caught, missed = p.get("caught", 0), p.get("missed", 0)
        last = recent.get(r["id"], [])
        out.append(
            {
                "id": r["id"],
                "first_name": r["first_name"],
                "last_name": r["last_name"],
                "role": r["role"],
                "disabled": r["disabled"],
                "trust": r["trust"],
                "trust_at": r["trust_at"].isoformat(),
                "agreement": (
                    {"version": r["agreement_version"], "agreed_at": r["agreed_at"].isoformat()}
                    if r["agreement_version"] is not None
                    else None
                ),
                "credit": r["credit"],
                "pages_done": k.get("pages_done", 0),
                "requeued": k.get("requeued", 0),
                "releases": k.get("releases", 0),
                "lines": sv.get("lines", 0),
                "seconds": sv.get("seconds", 0),
                "last_save": sv["last_save"].isoformat() if sv.get("last_save") else None,
                "plants": {
                    "scored": p.get("scored", 0),
                    "caught": caught,
                    "missed": missed,
                    "not_checked": p.get("not_checked", 0),
                    "c": caught / (caught + missed) if caught + missed else None,
                },
                "recent": {
                    "window": MISS_WINDOW,
                    "plants": len(last),
                    "misses": last.count(False),
                    "alert_at": MISS_ALERT,
                },
                "gold": gold.get(r["id"], {"lines": 0, "agree": 0}),
                "decisions": decisions.get(r["id"], 0),
                "checks": checks.get(r["id"], {"found": 0, "of": 0}),
                "alerts": n_alerts[r["id"]],
            }
        )
    return out


def recent_windows(conn: psycopg.Connection) -> dict[int, list[bool]]:
    """``claims.recent_plants`` for every contributor in one query: whether each of their
    last ``MISS_WINDOW`` checked plants was caught, newest first, in the same order."""
    out: dict[int, list[bool]] = defaultdict(list)
    for r in conn.execute(
        f"""SELECT contributor, caught FROM (
               SELECT contributor, caught, scored_at, claim, region,
                      row_number() OVER (PARTITION BY contributor
                                         ORDER BY scored_at DESC, claim DESC, region) AS n
               FROM {PERSON_PLANTS} pp
               WHERE caught IS NOT NULL) w
           WHERE n <= %s
           ORDER BY contributor, scored_at DESC, claim DESC, region""",
        (MISS_WINDOW,),
    ):
        out[r["contributor"]].append(r["caught"])
    return dict(out)


def _gold_agreement(conn: psycopg.Connection, book: str) -> dict[int, dict]:
    """Per contributor, ``{lines, agree}``: the latest save of each gold line of ``book`` (with an
    answer) in each claim, if done, compared as read with today's rules, as the
    gold-disagreement alert compares it. Only the counts leave this function."""
    out: dict[int, dict] = defaultdict(lambda: {"lines": 0, "agree": 0})
    for r in conn.execute(
        """SELECT DISTINCT ON (s.claim, s.region) s.contributor, s.raw_text, s.status,
                  g.answer
           FROM submission s JOIN gold g ON g.region = s.region AND g.answer IS NOT NULL
           JOIN region r ON r.region = s.region
           WHERE r.book = %s
           ORDER BY s.claim, s.region, s.id DESC""",
        (book,),
    ):
        if r["status"] != "done":
            continue
        o = out[r["contributor"]]
        o["lines"] += 1
        o["agree"] += saved_text(r) == tx.normalize(r["answer"])
    return dict(out)


def alerts(conn: psycopg.Connection, book: str) -> list[dict]:
    """Every alert about ``book``, newest first, with the person's name, the page's
    printed number and, when the alert names a region, its line id."""
    return [
        {
            "id": a["id"],
            "kind": a["kind"],
            "contributor": a["contributor"],
            "first_name": a["first_name"],
            "page": a["page"],
            "page_number": a["page_number"],
            "line_id": a["line_id"],
            "detail": a["detail"],
            "at": a["at"].isoformat(),
        }
        for a in conn.execute(
            """SELECT a.*, k.first_name, p.page_number, r.line_id FROM alert a
               LEFT JOIN contributor k ON k.id = a.contributor
               LEFT JOIN page p ON p.book = a.book AND p.page = a.page
               LEFT JOIN region r ON r.region = a.detail->>'region'
               WHERE a.book = %s
               ORDER BY a.at DESC, a.id DESC""",
            (book,),
        )
    ]


def plant_history(conn: psycopg.Connection, book: str) -> list[dict]:
    """Every scored plant on ``book``, newest first, practice plants and known-answer items included:
    who had it, where, its type, stratum and source, and the reveal's view of it
    (``claims.plant_view``: found, slipped by or not checked, the reading as shown and
    before the change). A practice plant has ``source`` ``practice`` and its ``attempt``,
    and no claim, pass or stratum; a claim's plant has no attempt. Its status is that of
    the save it was scored on: the line's first practice save. A known-answer item ("R1
    design") has ``source`` ``known``, status ``done`` (an answer is always a done line),
    and no claim, attempt, pass or stratum. ``typo_marked``: a claim's plant slipped by on
    a word the contributor marked as a typo, as the reveal says."""
    return [
        {
            "at": p["scored_at"].isoformat(),
            "contributor": p["contributor"],
            "first_name": p["first_name"],
            "claim": p["claim"],
            "attempt": p["attempt"],
            "pass": p["pass"],
            "page": p["page"],
            "page_number": p["page_number"],
            "type": p["type"],
            "stratum": p["stratum"],
            "source": p["source"],
            **plant_view(p),
            "typo_marked": (
                p["source"] not in ("practice", "known")
                and p["caught"] is False
                and typo_on_plant(conn, p)
            ),
        }
        for p in conn.execute(
            """SELECT x.*, k.first_name, pg.page_number FROM (
                 SELECT p.scored_at, p.type, p.stratum, p.source, p.shown, p.shown_pos,
                        p.original, p.planted, p.caught, p.claim, NULL::bigint AS attempt,
                        c.pass, c.contributor, r.line_id, r.book, r.page, r.ord, s.status,
                        p.at, r.prefill, s.id AS sub_id, s.raw_text, s.pick, cl.options
                 FROM plant p
                 JOIN claim c ON c.id = p.claim
                 JOIN region r ON r.region = p.region
                 LEFT JOIN claim_line cl ON cl.claim = p.claim AND cl.region = p.region
                 LEFT JOIN LATERAL (SELECT * FROM submission s WHERE s.claim = p.claim
                      AND s.region = p.region ORDER BY s.id DESC LIMIT 1) s ON true
                 WHERE p.scored_at IS NOT NULL
                 UNION ALL
                 SELECT p.scored_at, p.type, NULL, 'practice', p.shown, p.shown_pos,
                        p.original, p.planted, p.caught, NULL, p.attempt,
                        NULL, a.contributor, r.line_id, r.book, r.page, r.ord, s.status,
                        p.at, NULL, NULL, NULL, NULL, NULL
                 FROM practice_plant p
                 JOIN practice_attempt a ON a.id = p.attempt
                 JOIN region r ON r.region = p.region
                 LEFT JOIN practice_save s ON s.attempt = p.attempt AND s.region = p.region
                      AND s.judged
                 WHERE p.scored_at IS NOT NULL
                 UNION ALL
                 SELECT k.answered_at, k.type, NULL, 'known', k.shown, k.shown_pos,
                        k.original, k.planted, k.caught, NULL, NULL,
                        NULL, k.contributor, r.line_id, r.book, r.page, r.ord, 'done',
                        k.at, NULL, NULL, NULL, NULL, NULL
                 FROM known_item k
                 JOIN region r ON r.region = k.region
                 WHERE k.answered_at IS NOT NULL) x
               JOIN contributor k ON k.id = x.contributor
               JOIN page pg ON pg.book = x.book AND pg.page = x.page
               WHERE x.book = %s
               ORDER BY x.scored_at DESC, x.claim DESC NULLS LAST, x.attempt DESC, x.ord""",
            (book,),
        )
    ]


# ------------------------------------------------------------------ roles


def set_role(
    conn: psycopg.Connection, contributor: int, role: str, *, admin: int, note: str
) -> dict:
    """Make a contributor a trusted labeler, or set them back (``ROLES``), with the
    admin's required note: recorded in ``role_change`` and logged as one JSON line with
    the ids and the role (never the note, nor an email: the labeler stores none). An
    admin's row is refused (409): admins are set by ``labeler.cli add-contributor``. Set
    back, any item they hold on the pick screen is let go at once, so another decider
    can take it."""
    if role not in ROLES:
        raise Invalid(f"role must be one of {ROLES}, not {role!r}")
    note = (note or "").strip()
    if not note:
        raise Invalid("a note is required: why the change")
    row = conn.execute(
        "SELECT id, role FROM contributor WHERE id = %s FOR UPDATE", (contributor,)
    ).fetchone()
    if row is None:
        raise NotFound(f"no contributor {contributor}")
    if row["role"] == "admin":
        raise Conflict("an admin's role is set by labeler.cli add-contributor, not here")
    conn.execute("UPDATE contributor SET role = %s WHERE id = %s", (role, contributor))
    change = conn.execute(
        "INSERT INTO role_change (contributor, role, admin, note) VALUES (%s, %s, %s, %s) "
        "RETURNING id",
        (contributor, role, admin, note),
    ).fetchone()
    if role not in adjudicate.DECIDERS:
        conn.execute(
            "UPDATE pick_lease SET until = NULL WHERE contributor = %s AND until IS NOT NULL",
            (contributor,),
        )
    # WARNING: the "labeler" logger has no handler under uvicorn, and Python's last-resort
    # handler writes WARNING and above only. Not an alert: no ``alert`` key.
    log.warning(
        json.dumps(
            {"role_change": change["id"], "contributor": contributor, "role": role, "admin": admin}
        )
    )
    return {"contributor": contributor, "role": role}


def role_report(conn: psycopg.Connection, contributor: int) -> dict:
    """For the trust control's report (``GET …/practice``): the contributor's role and
    every change of it, oldest first."""
    me = conn.execute("SELECT role FROM contributor WHERE id = %s", (contributor,)).fetchone()
    if me is None:
        raise NotFound(f"no contributor {contributor}")
    return {
        "role": me["role"],
        "role_changes": [
            {"role": r["role"], "admin": r["admin"], "note": r["note"], "at": r["at"].isoformat()}
            for r in conn.execute(
                "SELECT * FROM role_change WHERE contributor = %s ORDER BY id", (contributor,)
            )
        ],
    }


# ------------------------------------------------------------------ both readings wrong


def confirm_reading(undone: int, n: int) -> dict:
    """Part 2(a)'s rule on ``undone`` of ``n`` shared plants: the one-sided limits
    at ``BOTH_WRONG_ALPHA`` and the reading, ``needed`` (upper limit below
    ``CONFIRM_NEEDED_BELOW``), ``not needed`` (lower limit at least
    ``CONFIRM_NOT_NEEDED_AT``) or ``collect more``; with no plant, no limits and
    ``collect more``."""
    if not n:
        return {"lower": None, "upper": None, "reading": "collect more"}
    lower = clopper_pearson_lower(undone, n, BOTH_WRONG_ALPHA)
    upper = clopper_pearson_upper(undone, n, BOTH_WRONG_ALPHA)
    reading = (
        "needed" if upper < CONFIRM_NEEDED_BELOW
        else "not needed" if lower >= CONFIRM_NOT_NEEDED_AT
        else "collect more"
    )
    return {"lower": lower, "upper": upper, "reading": reading}


def both_wrong(conn: psycopg.Connection, book: str) -> dict:
    """Both readings wrong on the pick screen ("R1 design", Part 2(a); maintainer,
    2026-12-11): pass A's plants on lines shown with several options, among those the
    catch rate counts (``adjudicate.counted_plants``: drawn at the rate, on done claims),
    checked (``caught`` not null). Every reading there carries the plant in its shared
    part, so the plant is undone only when the line is typed or corrected. ``undone`` of
    ``plants`` and the rule's reading of them (``confirm_reading``); of the undone, how
    the line's first done save was made (``typed_first``, ``picked_first``: picked, then
    corrected); the pages with a plant kept, of the done pass-A pages; and beside them,
    the one-option lines' plants (no part of the rule).

    Known-answer items answered (``known_item``, R1-2) join the rule's count: both their
    readings carry the plant, so one is undone only when typed. ``known`` gives them
    apart (``{plants, undone}``); their undone count as ``typed_first``, and their pages
    are no part of ``kept_pages`` or ``pages`` (pass A's). Of ``book`` only."""
    counted, params = adjudicate.counted_plants(book=book)
    rows = conn.execute(
        f"""SELECT p.stratum, p.caught, c.book, c.page, f.pick AS first_pick
            FROM plant p JOIN claim c ON c.id = p.claim
            LEFT JOIN LATERAL (SELECT pick FROM submission s WHERE s.claim = p.claim
                               AND s.region = p.region AND s.status = 'done'
                               ORDER BY s.id LIMIT 1) f ON true
            WHERE {counted} AND c.pass = 'A' AND p.caught IS NOT NULL""",
        params,
    ).fetchall()
    multi = [r for r in rows if r["stratum"] == "multi"]
    single = [r for r in rows if r["stratum"] == "single"]
    undone = [r for r in multi if r["caught"]]
    typed = sum(r["first_pick"] is None for r in undone)
    pages = conn.execute(
        "SELECT count(DISTINCT page) AS n FROM claim "
        "WHERE book = %s AND pass = 'A' AND state = 'done'",
        (book,),
    ).fetchone()["n"]
    k = conn.execute(
        """SELECT count(*) AS plants, count(*) FILTER (WHERE caught) AS undone
           FROM known_item k JOIN region r USING (region)
           WHERE r.book = %s AND k.answered_at IS NOT NULL AND k.caught IS NOT NULL""",
        (book,),
    ).fetchone()
    n, done = len(multi) + k["plants"], len(undone) + k["undone"]
    return {
        "plants": n,
        "undone": done,
        "kept": n - done,
        "typed_first": typed + k["undone"],
        "picked_first": len(undone) - typed,
        "kept_pages": len({(r["book"], r["page"]) for r in multi if not r["caught"]}),
        "pages": pages,
        "known": {"plants": k["plants"], "undone": k["undone"]},
        "single": {"plants": len(single), "undone": sum(bool(r["caught"]) for r in single)},
        **confirm_reading(done, n),
    }


# ------------------------------------------------------------------ real errors


def grown(conn: psycopg.Connection, book: str, pass_a_c: float | None = None) -> dict:
    """Real errors on the pick screen ("R1 design", Part 3, 4; maintainer, 2026-12-23):
    the grown checks of ``book`` answered, set against the planted checks of the same
    weeks. Shown, and fed to no bound.

    ``answered`` (*n*: answers, each line once per decider) and ``matched`` (*k*), leaving
    out answers withdrawn as ``wrong`` (``left_out``), with the ``lines`` they fall on
    (several deciders on one line aren't independent errors) and *k*'s one-sided
    Clopper–Pearson ``upper`` limit at ``GROWN_ALPHA``; ``planted``, the planted checks
    of the same weeks (maintainer, 2026-12-23, G2-D1): the known-answer items of ``book``
    answered and checked by the deciders with a grown check of ``book`` answered (one
    withdrawn as ``wrong`` left out, as in *n*), each from when their first such grown
    check was drawn, ``{deciders, checks, undone, c}``; ``pass_a_c``: pass A's pooled ĉ,
    beside them; the ``reading`` (G2-D5): ``collect more`` while *n* is below ``target``
    (14, the *n* a 15-point gap shows by), then ``plants easier`` (``upper`` below the
    planted checks' ĉ) or ``not shown``; and ``items``, every
    grown check answered, newest first, with its line, the save and the answer as read,
    for the maintainer to look at (admins see checks' answers already, Part 1b)."""
    rows = conn.execute(
        """SELECT k.*, g.answer, g.withdrawn, r.line_id, r.page, p.page_number, c.first_name
           FROM grown_item k JOIN grown_answer g ON g.region = k.region
           JOIN region r ON r.region = k.region
           JOIN page p ON p.book = r.book AND p.page = r.page
           JOIN contributor c ON c.id = k.contributor
           WHERE g.book = %s AND k.answered_at IS NOT NULL
           ORDER BY k.answered_at DESC, k.id DESC""",
        (book,),
    ).fetchall()
    counted = [r for r in rows if r["withdrawn"] != "wrong"]
    n, k = len(counted), sum(bool(r["matched"]) for r in counted)
    q = conn.execute(
        """WITH first AS (
               SELECT k.contributor, min(k.drawn_at) AS at
               FROM grown_item k JOIN grown_answer g ON g.region = k.region
               WHERE g.book = %(book)s AND k.answered_at IS NOT NULL
                 AND g.withdrawn IS DISTINCT FROM 'wrong'
               GROUP BY k.contributor)
           SELECT (SELECT count(*) FROM first) AS deciders, count(k.id) AS checks,
                  count(k.id) FILTER (WHERE k.caught) AS undone
           FROM first f
           JOIN known_item k ON k.contributor = f.contributor AND k.answered_at >= f.at
                AND k.caught IS NOT NULL
           JOIN region r ON r.region = k.region AND r.book = %(book)s""",
        {"book": book},
    ).fetchone()
    planted = {
        "deciders": q["deciders"],
        "checks": q["checks"],
        "undone": q["undone"],
        "c": q["undone"] / q["checks"] if q["checks"] else None,
    }
    upper = clopper_pearson_upper(k, n, GROWN_ALPHA) if n else None
    easier = upper is not None and planted["c"] is not None and upper < planted["c"]
    reading = (
        "collect more" if n < GROWN_TARGET else "plants easier" if easier else "not shown"
    )
    return {
        "answered": n,
        "matched": k,
        "lines": len({r["region"] for r in counted}),
        "left_out": len(rows) - n,
        "alpha": GROWN_ALPHA,
        "upper": upper,
        "planted": planted,
        "pass_a_c": pass_a_c,
        "reading": reading,
        "target": GROWN_TARGET,
        "items": [
            {
                "at": r["answered_at"].isoformat(),
                "contributor": r["contributor"],
                "first_name": r["first_name"],
                "line_id": r["line_id"],
                "page": r["page"],
                "page_number": r["page_number"],
                "picked": r["pick"] is not None,
                "save": saved_text(r),
                "answer": tx.normalize(r["answer"]),
                "matched": r["matched"],
                "distance": r["distance"],
                "nearest": r["nearest"],
                "seconds": r["seconds"],
                "withdrawn": r["withdrawn"],
            }
            for r in rows
        ],
    }
