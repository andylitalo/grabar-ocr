"""The accuracy panel's numbers (docs/phase_12_hosted_labeler.md, "Accuracy panel";
maintainer, 2026-12-08): how many of the book's lines are right, what kind of line each
is, and the lines the team has still to check to reach each release bar. Admins see it
all (``admin_view``); contributors see a slim panel of aggregates (``team_view``), whose
estimate and catch rate move only at a look (``at_look``).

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
once it has ``MIN_PLANTS`` plants, else ``projection.CATCH``. A look at which a stratum
has plants and none caught has *c*<sub>L</sub> 0 and no bound (``project_from``), and
``missing`` says so. The team's work is assumed
split evenly among the active contributors (trained or admin, a done claim in the last
``ACTIVE_DAYS`` days); only their count is returned.

**Counted on letters** (maintainer, 2026-12-23): for a book whose release bar counts
letters (the Ճաշոց's), every figure a panel compares to the bars is the letters
estimate (``counted``: the export's ``letters`` groups, book and catch rate, which counts
only the plants that change letters), with ``counted_on`` ``"letters"`` and the exact
text's figures beside it (``exact``); the scenario the projection falls back on is the
plan's letters-only stage 0 (``projection.stage0_left``), not the Տօնացոյց's scenario A.
A book without one (the Տօնացոյց's) is shown as before, with neither key.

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
from grabar_shared import projection as pj

from . import export as ex
from . import plants as plants_mod
from .practice import TRUST_SQL, WORKING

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


def admin_view(conn: psycopg.Connection, plans: Path, book: str = ex.DEFAULT_BOOK) -> dict:
    """Everything the admin accuracy panel shows of ``book``, from one snapshot: ``conn``
    must be at the start of its transaction (this sets it REPEATABLE READ, READ ONLY).
    ``plans``: the folder of audit plans (``<layout>-<cycle>.json``)."""
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    as_of = datetime.now(UTC)
    st = ex.read_state(conn, book)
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
    }
    plan, raw, problem = _plan(conn, plans, book)
    if problem:
        out["missing"].append(problem)
        return out
    out["plan"] = {"path": plan["path"], "sha256": plan["sha256"], "stage0": plan["stage0"]}
    audit_open = ex.open_audit(conn)
    cert = counted(ex.certainty(conn, st, finals, plan, audit_open=audit_open))
    out["certainty"] = cert
    out["machine"] = _machine(conn, st, plan, audit_open)
    out["missing"] += _missing(st, cert, plan, audit_open)
    out["projection"] = _projection(conn, st, cert, plan, raw, as_of)
    out["missing"] += out["projection"].pop("missing")
    return out


def _plan(
    conn: psycopg.Connection, plans: Path, book: str
) -> tuple[dict | None, dict | None, str | None]:
    """The audit plan ``book`` was loaded with (its fixed inputs in ``config``), read
    from ``plans``: (plan as ``export.read_plan`` gives it, the file's JSON, None), or a
    reason there is none."""
    row = conn.execute(
        "SELECT value FROM config WHERE key = %s", (ex.config_key(book, ex.PLAN_KEY),)
    ).fetchone()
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


def counted(cert: dict) -> dict:
    """``export.certainty``'s estimate as the panels show it (module docstring): itself,
    or for a book whose release bar counts letters, its letters groups, book and catch
    rate, with ``counted_on`` ``"letters"`` and the exact ones in ``exact``."""
    if "letters" not in cert:
        return cert
    rest = {k: v for k, v in cert.items() if k != "letters"}
    return rest | cert["letters"] | {
        "counted_on": "letters",
        "exact": {k: cert[k] for k in ("groups", "book", "catch_rate")},
    }


def _machine(conn: psycopg.Connection, st: ex.State, plan: dict, audit_open: set[str]) -> dict:
    """The machine draft's book estimate, ``{lines, point}`` (module docstring):
    ``certainty`` with ``machine=True`` on ``export.machine_state``, as the export runs it;
    counted on letters with the exact point beside it (``exact``) where the book's bar
    counts letters (``counted``)."""
    m = ex.machine_state(st)
    cert = counted(ex.certainty(conn, m, ex.finals_of(m), plan, machine=True,
                                audit_open=audit_open))
    book = cert["book"]
    out = {"lines": book["lines"], "point": book["point"]}
    if "exact" in cert:
        out["exact"] = {"point": cert["exact"]["book"]["point"]}
    return out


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
        look = c["look"]
        missed = [s for s, v in look["plants"].items() if v["plants"] and not v["caught"]]
        if not look["f_effective"]:
            out.append(
                f"consensus bound: round {look['share']:.0%} is complete, but every one "
                "of its due audit lines carries a plant, so its effective share is 0"
            )
        elif missed:
            out.append(
                f"consensus bound: round {look['share']:.0%} is complete, but no "
                + " or ".join(missed)
                + " plant scored by then was caught, so the catch rate's lower limit is 0"
            )
        else:
            out.append(
                f"consensus bound: round {look['share']:.0%} is complete, but a "
                "stratum had no plants scored by then, so it has no catch rate"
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
        if k == 0 < m:  # c_L is 0: no bound at a look until one is caught
            missing.append(
                f"catch rate: no {s} plant has been caught yet (0 of {m:,}), so the catch "
                "rate's lower limit is 0 and a look has no bound until one is"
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

    letters = cert.get("counted_on") == "letters"
    s0 = {g: (plan["stage0"].get(g) or {}) for g in pj.GROUPS}
    counted, counted_from = None, None
    if letters:  # the plan's own letters-only stage 0, not the Տօնացոյց's scenario A
        s0 = {g: v.get("letters") or {} for g, v in s0.items()}
        rate = {g: s0[g].get("wrong_rate") for g in pj.GROUPS}
        left = pj.stage0_left(n, {g: r or 0.0 for g, r in rate.items()})
        scenario_a = {g: None if rate[g] is None else round(left[g]) for g in pj.GROUPS}
        fallback = "plan's stage 0, letters"
        # the future plants the letters catch rate counts: each stratum's measured share
        # of letter-changing plants once it has MIN_PLANTS, else the bundle's
        every = cert["exact"]["catch_rate"]
        counted, counted_from = {}, {}
        for s in bound.STRATA:
            if every[s]["plants"] >= MIN_PLANTS:
                counted[s] = cr[s]["plants"] / every[s]["plants"]
                counted_from[s] = "plants"
            else:
                counted[s], counted_from[s] = plants_mod.LETTER_SHARE[s], "bundle"
    else:
        scenario_a = dict(zip(pj.GROUPS, pj.SCENARIOS["A"]))
        fallback = "plan scenario A"
    wrong, wrong_from = {}, {}
    if c["point"] is not None:
        wrong["consensus"], wrong_from["consensus"] = c["point"] + c["found"], "estimate"
    else:
        wrong["consensus"], wrong_from["consensus"] = scenario_a["consensus"], fallback
    after_b = (0.0 if not f["lines"]
               else _flagged_after_b(f, s0["flagged"].get("wrong_rate"), catch,
                                     shown["flagged"]))
    if after_b is not None:
        wrong["flagged"], wrong_from["flagged"] = after_b, "estimate"
    else:
        wrong["flagged"], wrong_from["flagged"] = scenario_a["flagged"], fallback
        what = "letters-only stage 0" if letters else "scenario A"
        if scenario_a["flagged"] is not None:
            missing.append(
                f"projection: the flagged lines left after pass B are the plan's {what} "
                f"({scenario_a['flagged']}) until the flagged point estimate is known"
            )
    unknown = [g for g in pj.GROUPS if wrong[g] is None]
    for g in unknown:
        missing.append(
            f"projection: the plan has no letters-only stage-0 rate for {g} lines, so "
            "there are no lines to each bar until its estimate is known"
        )

    live = pj.Live(
        done=_done(st, rounds, f["reviewed"], looks["consensus"]),
        plants=plants,
        looks=looks,
        held=held,
        wrong=wrong,
        catch=catch,
        counted=counted,
    )
    bars = [] if unknown else pj.lines_to_bars(
        pj.project_from(live_plan, live, shown, rates, blank),
        cert["book"]["bound"], cert["book"]["lines"])
    inputs = {
        "consensus_wrong": None if wrong["consensus"] is None else round(wrong["consensus"], 1),
        "flagged_after_b": None if wrong["flagged"] is None else round(wrong["flagged"], 1),
        "wrong_from": wrong_from,
        "catch": catch,
        "catch_from": catch_from,
    }
    if counted is not None:  # a book counted on letters only
        inputs |= {"letters_share": counted, "letters_share_from": counted_from}
    return {
        "inputs": inputs,
        "checked": sum(_done(st, rounds, f["reviewed"], 0).values()),  # as checked
        "active": _active(conn, as_of, st.book),
        "bars": [{**b, "bar": f"{b['bar']:.1%}"} for b in bars],
        "missing": missing,
    }


def _flagged_after_b(
    f: dict, s0: float | None, catch: dict[str, float], shown: dict[str, float]
) -> float | None:
    """The flagged lines left wrong after pass B (DC6, maintainer, 2026-12-08): (the
    reviewed lines' point estimate + the unreviewed lines' stage-0 estimate × (1 − c_A))
    × (1 − c_B) + the rate of right lines changed × the flagged lines; c_A the catch rate
    over the strata pass A shows flagged lines in, c_B single's (pass B shows one text).
    None while the point estimate, the stage-0 rate or the rate of right lines changed is
    unknown. ``s0``: the plan's flagged stage-0 rate, on the measure the panel counts."""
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


def _active(conn: psycopg.Connection, as_of: datetime, book: str) -> int:
    """Admins and contributors doing real work on ``book`` (trained or provisional there:
    ``labeler.practice.WORKING``), not disabled, with a done claim of it in the last
    ``ACTIVE_DAYS`` days."""
    return conn.execute(
        f"""SELECT count(DISTINCT k.id) AS n FROM contributor k JOIN claim c
               ON c.contributor = k.id AND c.book = %(book)s AND c.state = 'done'
              AND c.ended_at >= %(since)s
           WHERE NOT k.disabled
             AND (k.role = 'admin' OR {TRUST_SQL.format(k="k")} = ANY(%(working)s))""",
        {"book": book, "since": as_of - timedelta(days=ACTIVE_DAYS), "working": list(WORKING)},
    ).fetchone()["n"]


# ------------------------------------------------------------------ the contributors' panel

# The contributors' kinds of line (DC1, the slim panel), each a sum of ``KINDS``.
TEAM_SLICES = {
    "machine": ("consensus_machine", "flagged_machine"),
    "reviewed": ("consensus_audited", "flagged_reviewed", "settled", "waiting"),
    "practice": ("practice",),
}
ROUND_TO = 100  # the team's lines to each bar, rounded up to this (Phase 12, "Accuracy
# panel", "Built (PR 2)")
HELD_KEY = "team_view_look"  # the ``config`` row the contributors' figures are held in


def look_key(view: dict) -> tuple | None:
    """The looks ``view``'s estimate stands on: each group's complete look, ``(group,
    share, at)``; None without an estimate."""
    cert = view["certainty"]
    if cert is None:
        return None
    key = []
    for g in sorted(cert["groups"]):
        look = cert["groups"][g]["look"] or {}
        key.append((g, look.get("share"), look.get("at")))
    return tuple(key)


def later(key: tuple | list | None, held: tuple | list | None) -> bool:
    """Whether the looks in ``key`` are later than those ``held`` (``look_key``'s, as
    stored): no group's share lower and one higher; any look is later than none. A round
    that falls incomplete again is never later."""
    if key is None:
        return False
    new = {g: share for g, share, _ in key}
    if held is None:
        return any(v is not None for v in new.values())
    old = {g: share for g, share, _ in held}
    pairs = [(-1 if new.get(g) is None else new[g], -1 if old.get(g) is None else old[g])
             for g in set(new) | set(old)]
    return all(n >= o for n, o in pairs) and any(n > o for n, o in pairs)


def at_look(view: dict) -> dict:
    """The contributors' figures held from one look to the next (DC1, DC9; Phase 12,
    "Accuracy panel", P1–P3), from the admin panel's ``view``:

    - ``estimate``: while the book's point is missing (before any complete look, or at
      one), the rough one (``basis`` ``"rough"``: the machine draft's, the stage-0 rates
      on the machine text; no bound, no look); at a look, the book's point and bound and
      the look they stand on (``"look"``).
    - ``catch_rate``: the plants caught of those scored by the latest look's completion,
      over all strata; None before any look.
    - ``bars``: the team's lines to each release bar, rounded up to ``ROUND_TO``; None
      before any look (left out: a projection is only held from a look).

    Where the book's bar counts letters (``counted``), the estimate is the letters one,
    with ``counted_on`` ``"letters"`` and the exact text's ``exact {point, bound}``."""
    cert = view["certainty"]
    if cert is None:
        return {"estimate": None, "catch_rate": None, "bars": None}
    looks = [g["look"] for g in cert["groups"].values() if g["look"]]
    last = max(looks, key=lambda lk: lk.get("at") or "", default=None)
    book, rough = cert["book"], view["machine"]
    if last is not None and book["point"] is not None:
        estimate = {"basis": "look", "point": book["point"], "bound": book["bound"],
                    "look": {"share": last["share"], "at": last.get("at")}}
    elif rough is not None and rough["point"] is not None:
        estimate = {"basis": "rough", "point": rough["point"], "bound": None, "look": None}
    else:
        estimate = None
    if estimate is not None and cert.get("counted_on") == "letters":
        exact = (cert["exact"]["book"] if estimate["basis"] == "look"
                 else {"point": rough["exact"]["point"], "bound": None})
        estimate |= {"counted_on": "letters",
                     "exact": {"point": exact["point"], "bound": exact["bound"]}}
    catch = None
    if last is not None and last.get("plants"):
        catch = {k: sum(v[k] for v in last["plants"].values()) for k in ("plants", "caught")}
    proj = view["projection"]
    bars = None
    if last is not None and proj is not None:
        bars = [
            {"bar": b["bar"],
             "lines": None if b["lines"] is None else -(-b["lines"] // ROUND_TO) * ROUND_TO}
            for b in proj["bars"]
        ]
    return {"estimate": estimate, "catch_rate": catch, "bars": bars}


def held(conn: psycopg.Connection, view: dict, book: str = ex.DEFAULT_BOOK) -> dict:
    """The contributors' figures as held for the latest look (maintainer, 2026-12-10,
    P1): ``at_look`` of the ``view`` the first contributor request at that look saw
    (only ``GET /api/accuracy`` calls this; the admin route never writes it), stored in
    ``config`` (``book``'s ``HELD_KEY``, ``export.config_key``: the look's key and its
    figures), so every instance and
    every cold start serves the same. The first writer wins; the row is replaced only at
    a later look (``later``), never when a round falls incomplete again. Before the first
    look nothing is stored: the rough estimate, which doesn't move, with no catch rate
    and no bars. ``conn``: a transaction that may write (the request's)."""
    held_key = ex.config_key(book, HELD_KEY)

    def stored() -> dict | None:
        row = conn.execute("SELECT value FROM config WHERE key = %s", (held_key,)).fetchone()
        return None if row is None else row["value"]

    row = stored()
    key = look_key(view)
    if later(key, None if row is None else row["look"]):
        new = json.dumps({"look": key, **at_look(view)})
        if row is None:
            conn.execute(
                "INSERT INTO config (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING",
                (held_key, new),
            )
        else:  # only if nobody replaced it since it was read
            conn.execute(
                "UPDATE config SET value = %s WHERE key = %s AND value = %s::jsonb",
                (new, held_key, json.dumps(row)),
            )
        row = stored()  # this request's, or the first writer's
    if row is None:
        return at_look(view)  # before any look: the rough estimate only
    return {k: row[k] for k in ("estimate", "catch_rate", "bars")}


def team_view(view: dict, figures: dict) -> dict:
    """What a contributor sees (``GET /api/accuracy``; DC1, DC8 as changed): the book's
    lines in three kinds (machine text, reviewed by people, practice keys) from ``view``
    (the admin panel's, reused for its TTL); the estimate, the catch rate and the team's
    lines to each bar as ``held`` at the latest look (``held``). Aggregates only: no
    contributor is named or counted, and the projection's even split among the active
    contributors is left out (DC7)."""
    n = {c["key"]: c["lines"] for c in view["categories"]}
    return {
        "as_of": view["as_of"],
        "lines": view["lines"],
        "slices": {k: sum(n.get(c, 0) for c in kinds) for k, kinds in TEAM_SLICES.items()},
        "estimate": figures["estimate"],
        "catch_rate": figures["catch_rate"],
        "bars": figures["bars"],
    }
