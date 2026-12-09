"""The accuracy panel's numbers (docs/phase_12_hosted_labeler.md, "Accuracy panel";
maintainer, 2026-12-08): how many of the book's lines are right, what kind of line each
is, and the lines the team has still to check to reach each release bar.

**The same numbers as the export.** The estimate is ``export.certainty`` run on the
database as it stands, so the panel and ``certainty.json`` never disagree: the book's
point estimate, and its 95% upper bound only at complete looks, with the catch rate
pinned at each look's completion. Nothing is estimated from a round still in progress.

**A rough estimate meanwhile** (``machine``; maintainer, 2026-12-08): the machine draft's
book estimate (``export.certainty(..., machine=True)``), the machine text before any
review at the plan's stage-0 rates, as the machine draft's ``certainty.json`` has it. The
panel shows it, labelled rough, only while the live point estimate is missing; it has
no bound.

**The kinds of line** split the book's live lines, each in exactly one, by its final
text (``export.final``): practice keys; machine text, consensus or flagged, nobody has
reviewed; consensus audit lines reviewed; flagged lines reviewed once; lines settled by
two passes or a decision; and lines waiting (a change awaiting a decision, two passes
that differ, or marked illegible, bad crop or unlisted).

**Lines to each bar** (``grabar_shared.projection.project_from``): the lines still to
check, along the plan's order of rounds, until the book's projected bound first passes
the bar. It assumes the consensus group's wrong lines are its point estimate plus the
errors already found; the flagged lines left after pass B are (the reviewed lines' point
estimate + the unreviewed lines' stage-0 estimate × (1 − *c*<sub>A</sub>)) ×
(1 − *c*<sub>B</sub>) + the rate of right lines changed × the flagged lines, or the plan's
scenario A while any of those is unknown; and each stratum's true catch rate is its ĉ
once it has ``MIN_PLANTS`` plants, else ``projection.CATCH``. The team's work is assumed
split evenly among the active contributors (trained or admin, a done claim in the last
``ACTIVE_DAYS`` days); only their count is returned.

**Accuracy by purpose** (``tiers``; Phase 12, "Accuracy by purpose"; maintainer,
2026-12-08): the same estimate at the three tiers of ``grabar_shared.tiers`` (edition,
the exact one above; search and citation; reading and prayer), each by
``export.certainty`` with an ``export.Judge`` at the tier, and the rough estimate at the
tier from the stage-0 counts beside the plan (``<layout>-<cycle>-tiers.json``,
``dev/ocr_eval/tiers.py``). A tier's bound holds at 95% on its own, not jointly with the
release bound: it is no release bar.

**Aggregates only, for admins.** Nothing per line and nothing per contributor: counts, the
catch rate, the estimate. *u* is only read, as the export reads it; this module never draws
one. The route checks the role.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
from grabar_shared import bound
from grabar_shared import tiers as tr
from grabar_shared import projection as pj

from . import export as ex

REPO = Path(__file__).resolve().parents[3]  # a checkout's root (the plan's path in it)
ACTIVE_DAYS = 14  # an active contributor: a done claim in the last 14 days (DC7)
MIN_PLANTS = 30  # plants a stratum needs before its ĉ replaces the plan's 90% (DC6)
# The kinds of line, in the panel's order.
KINDS = (
    "consensus_machine",
    "flagged_machine",
    "consensus_audited",
    "flagged_reviewed",
    "settled",
    "waiting",
    "practice",
)


def admin_view(conn: psycopg.Connection, plans: Path) -> dict:
    """Everything the admin accuracy panel shows, from one snapshot: ``conn`` must be at
    the start of its transaction (this sets it REPEATABLE READ, READ ONLY). ``plans``:
    the folder of audit plans (``<layout>-<cycle>.json``)."""
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    as_of = datetime.now(UTC)
    st = ex.read_state(conn)
    finals = ex.finals_of(st)
    out: dict = {
        "as_of": as_of.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "lines": len(finals),
        "plan": None,
        "certainty": None,
        "machine": None,
        "categories": categories(st, finals),
        "missing": [],
        "projection": None,
        "tiers": None,
    }
    plan, raw, problem = _plan(conn, plans)
    if problem:
        out["missing"].append(problem)
        return out
    out["plan"] = {"path": plan["path"], "sha256": plan["sha256"], "stage0": plan["stage0"]}
    audit_open = ex.open_audit(conn)
    cert = ex.certainty(conn, st, finals, plan, audit_open=audit_open)
    out["certainty"] = cert
    out["machine"] = _machine(conn, st, plan, audit_open)
    out["missing"] += _missing(st, cert, plan, audit_open)
    out["projection"] = _projection(conn, st, cert, plan, raw, as_of)
    out["missing"] += out["projection"].pop("missing")
    counts, problem = _tier_counts(plans, plan)
    if problem:
        out["missing"].append(problem)
    else:
        out["tiers"] = tiers(conn, st, finals, plan, counts, cert, out["machine"], audit_open)
    return out


def _plan(conn: psycopg.Connection, plans: Path) -> tuple[dict | None, dict | None, str | None]:
    """The audit plan the database was loaded with (its fixed inputs in ``config``), read
    from ``plans``: (plan as ``export.read_plan`` gives it, the file's JSON, None), or a
    reason there is none."""
    row = conn.execute("SELECT value FROM config WHERE key = %s", (ex.PLAN_KEY,)).fetchone()
    if row is None:
        return None, None, "this database has no audit plan: load it with --plan"
    fixed = row["value"]
    path = plans / f"{fixed['layout']}-{fixed['cycle']}.json"
    if not path.is_file():
        return None, None, f"no audit plan file {path.name} beside the app"
    try:
        plan = ex.read_plan(path)
    except (ex.ExportError, ValueError, KeyError) as e:
        return None, None, f"the audit plan {path.name} can't be read: {e}"
    if plan["fixed"] != fixed:
        return None, None, (
            f"the audit plan {path.name} differs from the one this database was loaded with"
        )
    plan["path"] = str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path)
    return plan, json.loads(path.read_bytes()), None


def _machine(conn: psycopg.Connection, st: ex.State, plan: dict, audit_open: set[str]) -> dict:
    """The machine draft's book estimate, ``{lines, point}`` (module docstring):
    ``certainty`` with ``machine=True`` on ``export.machine_state``, as the export runs it."""
    m = ex.machine_state(st)
    book = ex.certainty(conn, m, ex.finals_of(m), plan, machine=True, audit_open=audit_open)["book"]
    return {"lines": book["lines"], "point": book["point"]}


# ------------------------------------------------------------------ the kinds of line


def categories(st: ex.State, finals: dict[str, dict]) -> list[dict]:
    """Each kind of line (``KINDS``) with its group (None for a kind of either) and its
    count; together they cover every live line once."""
    n = dict.fromkeys(KINDS, 0)
    for r in st.regions:
        if r["state"] != "live":
            continue
        n[_kind(r, st, finals[r["region"]]["status"])] += 1
    groups = {"consensus_machine": "consensus", "consensus_audited": "consensus",
              "flagged_machine": "flagged", "flagged_reviewed": "flagged"}
    return [{"key": k, "group": groups.get(k), "lines": n[k]} for k in KINDS]


def _kind(r: dict, st: ex.State, status: str) -> str:
    if r["region"] in st.keys:
        return "practice"
    if status in ("verified", "resolved"):
        return "settled"
    if status == "invalid":
        return "waiting"
    if status == "single":
        return "consensus_audited" if r["grp"] == "consensus" else "flagged_reviewed"
    # machine text: a done save that didn't become the text waits for a decision
    if any(s["claim_state"] == "done" for s in st.subs.get(r["region"], [])):
        return "waiting"
    return f"{r['grp']}_machine"


# ------------------------------------------------------------------ accuracy by purpose

TIER_FORMAT = "grabar-ocr accuracy tiers"


def _tier_counts(plans: Path, plan: dict) -> tuple[dict | None, str | None]:
    """The stage-0 counts per group and tier beside the plan
    (``<layout>-<cycle>-tiers.json``, ``dev/ocr_eval/tiers.py``), or why there are none:
    no file, another layout or cycle, or edition counts that don't give the plan's
    stage-0 rates."""
    fixed = plan["fixed"]
    path = plans / f"{fixed['layout']}-{fixed['cycle']}-tiers.json"
    why = "accuracy by purpose: "
    if not path.is_file():
        return None, why + f"no stage-0 tier counts {path.name} beside the plan"
    try:
        f = json.loads(path.read_bytes())
        head = (f["format"], f["version"], f["layout"], f["cycle"], f["tiers"])
        ok = head == (TIER_FORMAT, 1, fixed["layout"], fixed["cycle"], list(tr.TIERS))
        for g in pj.GROUPS:
            c, w = f["stage0"][g], f["stage0"][g]["wrong"]
            want = (plan["stage0"].get(g) or {}).get("wrong_rate")
            ok = ok and want is not None and round(w["edition"] / c["typed"], 4) == want
            ok = ok and c["typed"] >= w["edition"] >= w["search"] >= w["reading"] >= 0
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as e:
        return None, why + f"{path.name} can't be read: {e!r}"
    if not ok:
        return None, why + f"{path.name} doesn't give the plan's stage-0 rates"
    return f["stage0"], None


def _tier_plan(plan: dict, counts: dict, tier: str) -> dict:
    """``plan`` with each group's stage-0 rate at ``tier``: the plan's rate × (the typed
    lines wrong at the tier ÷ those wrong exactly), so the edition tier's is the plan's."""
    stage0 = {}
    for g in pj.GROUPS:
        w = counts[g]["wrong"]
        rate = plan["stage0"][g]["wrong_rate"]
        stage0[g] = {"wrong_rate": rate * w[tier] / w["edition"] if w["edition"] else 0.0}
    return {**plan, "stage0": stage0}


def tiers(
    conn: psycopg.Connection,
    st: ex.State,
    finals: dict[str, dict],
    plan: dict,
    counts: dict,
    cert: dict,
    machine: dict,
    audit_open: set[str],
) -> list[dict]:
    """Each tier (``grabar_shared.tiers.TIERS``): the book's lines, the rough point (the
    machine draft's at the tier's stage-0 rates), the live point and bound, each group's
    point, bound and fixes found, and the catch rate's plants and catches at the tier.
    The edition row is ``cert`` and ``machine`` as they are; the others are
    ``export.certainty`` with an ``export.Judge`` at the tier, the book's word forms from
    every live line's machine text. Only the edition tier is a release bar."""
    prefills = {r["region"]: r["prefill"] for r in st.regions if r["state"] == "live"}
    lexicon = tr.Lexicon(prefills.values())
    m = ex.machine_state(st)
    m_finals = ex.finals_of(m)
    out = []
    for tier in tr.TIERS:
        if tier == "edition":
            c, rough = cert, machine["point"]
        else:
            judge = ex.Judge(tier, lexicon, prefills)
            tplan = _tier_plan(plan, counts, tier)
            c = ex.certainty(conn, st, finals, tplan, audit_open=audit_open, judge=judge)
            rough = ex.certainty(
                conn, m, m_finals, tplan, machine=True, audit_open=audit_open, judge=judge
            )["book"]["point"]
        out.append({
            "tier": tier,
            "release_bar": tier == "edition",
            "lines": c["book"]["lines"],
            "rough": rough,
            "point": c["book"]["point"],
            "bound": c["book"]["bound"],
            "groups": {
                g: {"point": v["point"], "bound": v["bound"], "found": v["found"]}
                for g, v in c["groups"].items()
            },
            "catch": {s: {"plants": v["plants"], "caught": v["caught"]}
                      for s, v in c["catch_rate"].items()},
        })
    return out


# ------------------------------------------------------------------ what is missing


def _missing(st: ex.State, cert: dict, plan: dict, audit_open: set[str]) -> list[str]:
    """Why a number isn't there yet, one line each, in counts only. ``audit_open``: the
    lines with an undecided change on an audit line (``export.open_audit``)."""
    out = []
    groups = cert["groups"]
    c, f = groups["consensus"], groups["flagged"]
    if c["look"] is None and c["lines"]:
        first = plan["fixed"]["groups"]["consensus"]["rounds"][0]
        lines = [r for r in st.regions if r["state"] == "live" and r["grp"] == "consensus"
                 and r["region"] not in st.keys]
        due = {r["region"] for r in lines if r["u_audit"] is not None and r["u_audit"] < first}
        audited = ex.audited_lines(st, due)
        waiting = len(due & audit_open)
        out.append(
            f"consensus bound: round C1 ({first:.0%}) isn't complete: {len(audited):,} of "
            f"{len(due):,} due audit lines audited, {waiting:,} awaiting a decision"
        )
    if c["look"] is not None and c["bound"] is None:
        out.append(
            f"consensus bound: round {c['look']['share']:.0%} is complete, but a stratum "
            "had no plants scored by then, so it has no catch rate"
        )
    if f["bound"] is None and f["lines"]:
        out.append("flagged bound: none until the flagged audit's first round, after pass B")
    if f["point"] is None and f["lines"]:
        if plan["stage0"].get("flagged") is None:
            out.append("flagged point: the plan has no stage-0 estimate for flagged lines")
        elif f["reviewed"] and f["broken_rate"] is None:
            out.append(
                "flagged point: no gold line with a right prefill has been reviewed yet "
                "(the rate of right lines changed)"
            )
        else:
            out.append("flagged point: a stratum with changes has no plants yet")
    return out


# ------------------------------------------------------------------ lines to each bar


def _projection(
    conn: psycopg.Connection, st: ex.State, cert: dict, plan: dict, raw: dict, as_of: datetime
) -> dict:
    """``project_from`` on where the review stands (module docstring)."""
    missing: list[str] = []
    groups = cert["groups"]
    n = {g: groups[g]["lines"] for g in pj.GROUPS}
    live_plan = {**raw, "groups": {g: {**raw["groups"][g], "n": n[g]} for g in pj.GROUPS}}
    shown = {  # the plan's strata, scaled to the groups' live sizes
        g: {s: v * (n[g] or total) / total for s, v in pj.SHOWN[g].items()}
        for g in pj.GROUPS
        for total in [sum(pj.SHOWN[g].values())]
    }
    cfg = st.config
    rates = {"single": float(cfg["plant_rate_single"]), "multi": float(cfg["plant_rate"])}
    blank = float(cfg.get("blank_rate", pj.BLANK_RATE))

    cr = cert["catch_rate"]
    plants = {s: (cr[s]["caught"], cr[s]["plants"]) for s in bound.STRATA}
    catch, catch_from = {}, {}
    for s in bound.STRATA:
        k, m = plants[s]
        if m >= MIN_PLANTS:
            catch[s], catch_from[s] = k / m, "plants"
        else:
            catch[s], catch_from[s] = pj.CATCH, "plan"
            missing.append(
                f"catch rate: {s} has {m:,} plants; the projection assumes "
                f"{pj.CATCH:.0%} until {MIN_PLANTS}"
            )

    rounds = plan["fixed"]["groups"]["consensus"]["rounds"]
    c, f = groups["consensus"], groups["flagged"]
    # a group with no lines has nothing to audit: every look of it is done, its bound 0
    looks = {"consensus": 0 if c["look"] is None else rounds.index(c["look"]["share"]) + 1,
             "flagged": 0}
    held = {"consensus": c["bound"] if c["look"] else None, "flagged": None}
    for g in pj.GROUPS:
        if not n[g]:
            looks[g], held[g] = len(plan["fixed"]["groups"][g]["rounds"]), 0

    scenario_a = dict(zip(pj.GROUPS, pj.SCENARIOS["A"]))
    wrong, wrong_from = {}, {}
    if c["point"] is not None:
        wrong["consensus"], wrong_from["consensus"] = c["point"] + c["found"], "estimate"
    else:
        wrong["consensus"], wrong_from["consensus"] = scenario_a["consensus"], "plan scenario A"
    after_b = 0.0 if not f["lines"] else _flagged_after_b(f, plan, catch, shown["flagged"])
    if after_b is not None:
        wrong["flagged"], wrong_from["flagged"] = after_b, "estimate"
    else:
        wrong["flagged"], wrong_from["flagged"] = scenario_a["flagged"], "plan scenario A"
        missing.append(
            f"projection: the flagged lines left after pass B are the plan's scenario A "
            f"({scenario_a['flagged']}) until the flagged point estimate is known"
        )

    live = pj.Live(
        done=_done(st, rounds, f["reviewed"], looks["consensus"]),
        plants=plants,
        looks=looks,
        held=held,
        wrong=wrong,
        catch=catch,
    )
    ahead = pj.project_from(live_plan, live, shown, rates, blank)
    bars = pj.lines_to_bars(ahead, cert["book"]["bound"], cert["book"]["lines"])
    return {
        "inputs": {
            "consensus_wrong": round(wrong["consensus"], 1),
            "flagged_after_b": round(wrong["flagged"], 1),
            "wrong_from": wrong_from,
            "catch": catch,
            "catch_from": catch_from,
        },
        "checked": sum(_done(st, rounds, f["reviewed"], 0).values()),  # as checked
        "active": _active(conn, as_of),
        "bars": [{**b, "bar": f"{b['bar']:.1%}"} for b in bars],
        "missing": missing,
    }


def _flagged_after_b(
    f: dict, plan: dict, catch: dict[str, float], shown: dict[str, float]
) -> float | None:
    """The flagged lines left wrong after pass B (DC6, maintainer, 2026-12-08): (the
    reviewed lines' point estimate + the unreviewed lines' stage-0 estimate × (1 − c_A))
    × (1 − c_B) + the rate of right lines changed × the flagged lines; c_A the catch rate
    over the strata pass A shows flagged lines in, c_B single's (pass B shows one text).
    None while the point estimate, the stage-0 rate or the rate of right lines changed is
    unknown."""
    s0 = (plan["stage0"].get("flagged") or {}).get("wrong_rate")
    if f["point"] is None or f["broken_rate"] is None or s0 is None:
        return None
    unreviewed = f["lines"] - f["reviewed"]
    reviewed_point = f["point"] - s0 * unreviewed
    c_a = sum(catch[s] * v for s, v in shown.items()) / sum(shown.values())
    c_b = catch["single"]
    return (reviewed_point + s0 * unreviewed * (1 - c_a)) * (1 - c_b) + f[
        "broken_rate"
    ] * f["lines"]


def _done(
    st: ex.State, rounds: list[float], flagged_reviewed: int, complete: int
) -> dict[str, int]:
    """Lines checked so far in each step of ``projection.STEPS``: pass A's flagged lines
    reviewed and the consensus audit lines audited, by the round their *u* falls in (a
    round among the first ``complete``, whose look is complete, counts its planned lines,
    as ``project_from`` asks); pass B's flagged lines with a done save. The flagged audit
    isn't built: none."""
    consensus = [r for r in st.regions if r["state"] == "live" and r["grp"] == "consensus"
                 and r["region"] not in st.keys and r["u_audit"] is not None]
    audited = ex.audited_lines(st, {r["region"] for r in consensus})
    per_round = [0] * len(rounds)
    for r in consensus:
        if r["region"] in audited:
            i = next((i for i, f in enumerate(rounds) if r["u_audit"] < f), None)
            if i is not None:
                per_round[i] += 1
    n = len([r for r in st.regions if r["state"] == "live" and r["grp"] == "consensus"
             and r["region"] not in st.keys])
    for i in range(complete):
        per_round[i] = round(n * rounds[i]) - round(n * (rounds[i - 1] if i else 0.0))
    pass_b = sum(
        1
        for r in st.regions
        if r["state"] == "live" and r["grp"] == "flagged" and r["region"] not in st.keys
        and (b := ex.latest(st.subs.get(r["region"], []), "B")) is not None
        and b["status"] == "done"
    )
    done = {}
    for label, g, i in pj.STEPS:
        if i is None:
            done[label] = pass_b
        elif g == "consensus":
            done[label] = per_round[i] + (flagged_reviewed if i == 0 else 0)
        else:
            done[label] = 0
    return done


def _active(conn: psycopg.Connection, as_of: datetime) -> int:
    """Trained contributors and admins, not disabled, with a done claim in the last
    ``ACTIVE_DAYS`` days."""
    return conn.execute(
        """SELECT count(DISTINCT k.id) AS n FROM contributor k JOIN claim c
               ON c.contributor = k.id AND c.state = 'done' AND c.ended_at >= %s
           WHERE NOT k.disabled AND (k.role = 'admin' OR k.trust = 'trained')""",
        (as_of - timedelta(days=ACTIVE_DAYS),),
    ).fetchone()["n"]
