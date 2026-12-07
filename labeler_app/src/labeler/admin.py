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
from .claims import MISS_ALERT, MISS_WINDOW, plant_view, recent_plants, saved_text
from .errors import Invalid
from .export import PLAN_KEY, _looks


def plan_alpha(conn: psycopg.Connection) -> float | None:
    """The catch rate's α per look from the audit plan copied at ``load`` (as the
    export's bound uses it), or None if the database has no plan (a dev load without it)."""
    row = conn.execute("SELECT value FROM config WHERE key = %s", (PLAN_KEY,)).fetchone()
    return None if row is None else _looks(row["value"])["c"]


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
    """Each contributor: done claims (``pages_done``), Can't Finish count, the lines
    saved (distinct lines per claim), the time of every save, their plants (every source:
    practice and recalibration plants count for the person, "Contributors") scored,
    caught, missed and not checked, *c* = caught ÷ (caught + missed), the plant-miss
    alert's window (the last ``MISS_WINDOW`` checked plants, alerting at ``MISS_ALERT``
    misses), their gold lines (the latest done save of each gold line in each claim)
    agreeing with the answer or not, and their alerts."""
    rows = conn.execute(
        """SELECT k.id, k.first_name, k.last_name, k.role, k.disabled,
                  (SELECT count(*) FROM claim WHERE contributor = k.id AND state = 'done')
                    AS pages_done,
                  (SELECT coalesce(sum(releases), 0) FROM claim WHERE contributor = k.id)
                    AS releases,
                  (SELECT count(*) FROM (SELECT DISTINCT claim, region FROM submission
                                         WHERE contributor = k.id) s) AS lines,
                  (SELECT coalesce(sum(seconds), 0) FROM submission WHERE contributor = k.id)
                    AS seconds,
                  (SELECT max(at) FROM submission WHERE contributor = k.id) AS last_save
           FROM contributor k ORDER BY k.id"""
    ).fetchall()
    plants = {
        r["contributor"]: r
        for r in conn.execute(
            """SELECT c.contributor, count(*) AS scored,
                      count(*) FILTER (WHERE p.caught) AS caught,
                      count(*) FILTER (WHERE NOT p.caught) AS missed,
                      count(*) FILTER (WHERE p.caught IS NULL) AS not_checked
               FROM plant p JOIN claim c ON c.id = p.claim
               WHERE p.scored_at IS NOT NULL GROUP BY c.contributor"""
        )
    }
    gold = _gold_agreement(conn)
    n_alerts: dict[int, int] = defaultdict(int)
    for a in alerts_:
        if a["contributor"] is not None:
            n_alerts[a["contributor"]] += 1
    out = []
    for r in rows:
        p = plants.get(r["id"], {})
        caught, missed = p.get("caught", 0), p.get("missed", 0)
        last = recent_plants(conn, r["id"])
        out.append(
            {
                "id": r["id"],
                "first_name": r["first_name"],
                "last_name": r["last_name"],
                "role": r["role"],
                "disabled": r["disabled"],
                "pages_done": r["pages_done"],
                "releases": r["releases"],
                "lines": r["lines"],
                "seconds": r["seconds"],
                "last_save": r["last_save"].isoformat() if r["last_save"] else None,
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
    """Every scored plant, newest first: who had it, where, its type, stratum and
    source, and the reveal's view of it (``claims.plant_view``: found, slipped by or not
    checked, the reading as shown and before the change)."""
    return [
        {
            "at": p["scored_at"].isoformat(),
            "contributor": p["contributor"],
            "first_name": p["first_name"],
            "claim": p["claim"],
            "pass": p["pass"],
            "page": p["page"],
            "page_number": p["page_number"],
            "type": p["type"],
            "stratum": p["stratum"],
            "source": p["source"],
            **plant_view(p),
        }
        for p in conn.execute(
            """SELECT p.*, r.line_id, r.page, pg.page_number, c.contributor, c.pass,
                      k.first_name, s.status
               FROM plant p
               JOIN claim c ON c.id = p.claim
               JOIN contributor k ON k.id = c.contributor
               JOIN region r ON r.region = p.region
               JOIN page pg ON pg.page = r.page
               LEFT JOIN LATERAL (SELECT status FROM submission s WHERE s.claim = p.claim
                    AND s.region = p.region ORDER BY s.id DESC LIMIT 1) s ON true
               WHERE p.scored_at IS NOT NULL
               ORDER BY p.scored_at DESC, p.claim DESC, r.ord"""
        )
    ]
