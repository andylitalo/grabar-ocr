"""The admin page's numbers (docs/phase_12_hosted_labeler.md, "Contributors" and "Audit:
gold lines and plants"; maintainer, 2026-12-07): per contributor their work, plants and
gold agreement; every alert; every scored plant; and the catch rate. Every function runs
inside the caller's transaction; the route checks the caller is an admin.

Plant answers are shown here (the admin may see them); **gold answers never leave the
server**, even to an admin: a contributor's gold agreement is a count, compared here.
"""

from __future__ import annotations

from collections import defaultdict

import psycopg
from grabar_shared import bound
from grabar_shared import text as tx

from . import adjudicate
from .claims import MISS_ALERT, MISS_WINDOW, PERSON_PLANTS, plant_view, saved_text, typo_on_plant
from .errors import Invalid
from .export import plan_alpha


def stats(conn: psycopg.Connection, alpha: float | None = None) -> dict:
    """Everything the admin page shows: the catch rate at ``alpha`` (default: the plan's
    α per look), the contributors, the alerts and the plants."""
    source = "query"
    if alpha is None:
        alpha, source = plan_alpha(conn), "plan"
        if alpha is None:
            raise Invalid("this database has no audit plan: pass alpha")
    alerts_ = alerts(conn)
    return {
        "alpha": alpha,
        "alpha_from": source,
        "catch_rate": catch_rate(conn, alpha),
        "contributors": contributors(conn, alerts_),
        "alerts": alerts_,
        "plants": plant_history(conn),
    }


def catch_rate(conn: psycopg.Connection, alpha: float) -> dict:
    """``adjudicate.catch_rate`` (per stratum, plants drawn at the rate only), plus the
    two strata pooled with its own lower limit, and the limit every bound uses: the
    lowest over the strata (``grabar_shared.bound.c_lower_min``)."""
    cr = adjudicate.catch_rate(conn, alpha)
    strata = {s: (v["caught"], v["plants"]) for s, v in cr["strata"].items()}
    k = sum(c for c, _ in strata.values())
    n = sum(p for _, p in strata.values())
    cr["pooled"] = {"plants": n, "caught": k, "c": k / n if n else None,
                    "c_lower": bound.c_lower(k, n, alpha)}
    cr["c_lower_min"] = bound.c_lower_min(strata, alpha)
    return cr


def contributors(conn: psycopg.Connection, alerts_: list[dict]) -> list[dict]:
    """Each contributor: their trust and when it was set, done claims (``pages_done``), Can't Finish
    count, the lines saved (distinct lines per claim), the time of every save, their plants (every
    source: practice and recalibration plants count for the person, "Contributors") scored, caught,
    missed and not checked, *c* = caught ÷ (caught + missed), the plant-miss alert's window (the
    last ``MISS_WINDOW`` checked plants, alerting at ``MISS_ALERT`` misses), their gold lines (the
    latest done save of each gold line in each claim) agreeing with the answer or not, and their
    alerts."""
    people = conn.execute(
        "SELECT id, first_name, last_name, role, disabled, trust, trust_at FROM contributor "
        "ORDER BY id"
    ).fetchall()
    claims_ = {
        r["contributor"]: r
        for r in conn.execute(
            """SELECT contributor, count(*) FILTER (WHERE state = 'done') AS pages_done,
                      sum(releases)::int AS releases
               FROM claim GROUP BY contributor"""
        )
    }
    saves = {
        r["contributor"]: r
        for r in conn.execute(
            """SELECT contributor, count(DISTINCT (claim, region)) AS lines,
                      coalesce(sum(seconds), 0) AS seconds, max(at) AS last_save
               FROM submission GROUP BY contributor"""
        )
    }
    plants = {
        r["contributor"]: r
        for r in conn.execute(
            f"""SELECT contributor, count(*) AS scored,
                      count(*) FILTER (WHERE caught) AS caught,
                      count(*) FILTER (WHERE NOT caught) AS missed,
                      count(*) FILTER (WHERE caught IS NULL) AS not_checked
               FROM {PERSON_PLANTS} w
               WHERE scored_at IS NOT NULL GROUP BY contributor"""
        )
    }
    recent = recent_windows(conn)
    gold = _gold_agreement(conn)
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
                "pages_done": k.get("pages_done", 0),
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


def _gold_agreement(conn: psycopg.Connection) -> dict[int, dict]:
    """Per contributor, ``{lines, agree}``: the latest save of each gold line (with an
    answer) in each claim, if done, compared as read with today's rules, as the
    gold-disagreement alert compares it. Only the counts leave this function."""
    out: dict[int, dict] = defaultdict(lambda: {"lines": 0, "agree": 0})
    for r in conn.execute(
        """SELECT DISTINCT ON (s.claim, s.region) s.contributor, s.raw_text, s.status,
                  g.answer
           FROM submission s JOIN gold g ON g.region = s.region AND g.answer IS NOT NULL
           ORDER BY s.claim, s.region, s.id DESC"""
    ):
        if r["status"] != "done":
            continue
        o = out[r["contributor"]]
        o["lines"] += 1
        o["agree"] += saved_text(r) == tx.normalize(r["answer"])
    return dict(out)


def alerts(conn: psycopg.Connection) -> list[dict]:
    """Every alert, newest first, with the person's name, the page's printed number and,
    when the alert names a region, its line id."""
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
               LEFT JOIN page p ON p.page = a.page
               LEFT JOIN region r ON r.region = a.detail->>'region'
               ORDER BY a.at DESC, a.id DESC"""
        )
    ]


def plant_history(conn: psycopg.Connection) -> list[dict]:
    """Every scored plant, newest first, practice plants included: who had it, where,
    its type, stratum and source, and the reveal's view of it (``claims.plant_view``:
    found, slipped by or not checked, the reading as shown and before the change). A
    practice plant has ``source`` ``practice`` and its ``attempt``, and no claim, pass or
    stratum; a claim's plant has no attempt. Its status is that of the save it was scored
    on: the line's first practice save. ``typo_marked``: a claim's plant slipped by on a
    word the contributor marked as a typo, as the reveal says."""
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
                p["source"] != "practice" and p["caught"] is False and typo_on_plant(conn, p)
            ),
        }
        for p in conn.execute(
            """SELECT x.*, k.first_name, pg.page_number FROM (
                 SELECT p.scored_at, p.type, p.stratum, p.source, p.shown, p.shown_pos,
                        p.original, p.planted, p.caught, p.claim, NULL::bigint AS attempt,
                        c.pass, c.contributor, r.line_id, r.page, r.ord, s.status,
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
                        NULL, a.contributor, r.line_id, r.page, r.ord, s.status,
                        p.at, NULL, NULL, NULL, NULL, NULL
                 FROM practice_plant p
                 JOIN practice_attempt a ON a.id = p.attempt
                 JOIN region r ON r.region = p.region
                 LEFT JOIN practice_save s ON s.attempt = p.attempt AND s.region = p.region
                      AND s.judged
                 WHERE p.scored_at IS NOT NULL) x
               JOIN contributor k ON k.id = x.contributor
               JOIN page pg ON pg.page = x.page
               ORDER BY x.scored_at DESC, x.claim DESC NULLS LAST, x.attempt DESC, x.ord"""
        )
    ]
