"""E2: the release export (public files, certainty.json, the private export, the credits
list), the release lock on saves and on "my finished pages", contributors' public ids and
credit, and the audit plan copied into config."""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from grabar_shared import bound
from grabar_shared.text import fold
from labeler_fixtures import as_, open_pages, region

from labeler import cli
from labeler import export as ex
from labeler import plants
from labeler.bundle import SeedError
from labeler.export import ExportError

R1, R2, R3 = region(520, 1), region(520, 2), region(520, 3)
P1, P2 = fold("Սկիզբն աւետա-"), fold("Ս. Ղուկ. Բ. 8.")  # their prefills, as stored
PLAN = {
    "format": "grabar-ocr audit plan",
    "version": 1,
    "layout": "review-2026",
    "cycle": "cycle1",
    "alpha": 0.05,
    "groups": {
        "consensus": {"n": 3, "rounds": [0.10, 0.20, 0.35, 0.50, 0.70, 1.00], "alpha": 0.025},
        "flagged": {
            "n": 3,
            "rounds": [0.10, 0.25, 0.50, 0.70, 1.00],
            "stretch": [0.70, 1.00],
            "alpha": 0.015,
        },
    },
    "catch_rate": {
        "alpha": 0.01,
        "looks": 11,
        "strata": ["single", "multi"],
        "bound_uses": "lowest over all strata",
    },
    "plants": {"rates": {"single": 0.04, "multi": 0.04}, "changes": []},
    "stage0": {
        "consensus": {"wrong_rate": 0.012, "upper95": 0.037, "source": "test"},
        "flagged": None,
    },
}
PRIVATE_KEYS = {
    "kind",
    "options",
    "u_audit",
    "u_blank",
    "grp",
    "group",
    "pick",
    "needs_review",
    "uid",
    "first_name",
    "last_name",
    "answer",
    "plant",
    "blank",
    "id",
}


def put(client, cid, reg, who="alice", **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.put(f"/api/claims/{cid}/lines/{reg}", headers=as_(who), json=body)


def claim(client, who: str, page: int) -> dict:
    r = client.post("/api/claims", json={"page": page}, headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def set_config(pool, **cfg) -> None:
    with pool.connection() as c:
        for k, v in cfg.items():
            c.execute("UPDATE config SET value = %s WHERE key = %s", (json.dumps(v), k))


def plan_file(tmp_path: Path, **change) -> Path:
    p = tmp_path / "plan.json"
    p.write_text(json.dumps({**PLAN, **change}), encoding="utf-8")
    return p


@pytest.fixture
def planned(pool, seeded: Path, tmp_path: Path) -> Path:
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
    return tmp_path


def run(pool, tmp_path: Path, **kw) -> tuple[dict, Path, Path]:
    out, private = tmp_path / "public" / "review-2026", tmp_path / "private" / "rel"
    with pool.connection() as c:
        summary = ex.export(
            c, out, private, tmp_path / "plan.json", repo=Path(__file__).resolve().parents[2], **kw
        )
    return summary, out, private


def page(out: Path, n: int) -> tuple[dict, dict[str, dict]]:
    header, *rows = (json.loads(ln) for ln in (out / f"page_{n}.jsonl").read_text().splitlines())
    return header, {r["region"]: r for r in rows}


def keys(obj) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in keys(v)}
    return set()


def done_page_520(client, pool, who="alice", texts=("Սկիզբն աւետա", P2, "Ա")):
    cid = claim(client, who, 520)["claim"]["id"]
    for reg, t in zip((R1, R2, R3), texts):
        assert put(client, cid, reg, who=who, text=t, seconds=2.5).status_code == 200
    return cid


# ------------------------------------------------------------------ contributors


def test_contributors_get_a_random_public_id_and_credit_is_opt_in(pool, seeded) -> None:
    with pool.connection() as c:
        rows = c.execute("SELECT public_id, credit FROM contributor").fetchall()
        assert len({r["public_id"] for r in rows}) == 3
        assert all(len(r["public_id"]) == 12 and not r["credit"] for r in rows)
        new = cli.add_contributor(c, "dora", "Dora", "Lee", credit=True)
        assert new["credit"] and len(new["public_id"]) == 12
        again = cli.add_contributor(c, "dora", "Dora", "Lee", role="admin")
        assert again["credit"] and again["public_id"] == new["public_id"]  # unchanged
        assert not cli.add_contributor(c, "dora", "Dora", credit=False)["credit"]


# ------------------------------------------------------------------ the audit plan


def test_load_copies_the_plan_into_config_once(pool, seeded, tmp_path: Path) -> None:
    with pool.connection() as c:
        plan = cli.record_plan(c, plan_file(tmp_path))
        assert plan["sha256"] and plan["fixed"]["groups"]["consensus"]["rounds"][0] == 0.10
        cli.record_plan(c, plan_file(tmp_path))  # the same plan: fine
        with pytest.raises(SeedError, match="audit_plan"):
            cli.record_plan(c, plan_file(tmp_path, cycle="cycle2"))
    with pool.connection() as c:
        bad = {**PLAN["groups"], "consensus": {**PLAN["groups"]["consensus"], "rounds": [0.2]}}
        c.execute("DELETE FROM config WHERE key = 'audit_plan'")
        with pytest.raises(SeedError, match="audit_share"):
            cli.record_plan(c, plan_file(tmp_path, groups=bad))


def test_the_export_pins_the_plans_sha_and_refuses_other_fixed_inputs(pool, planned: Path) -> None:
    # the group sizes and stage-0 estimates may be filled in after load
    stage0 = {**PLAN["stage0"], "flagged": {"wrong_rate": 0.05, "upper95": 0.1, "source": "x"}}
    sized = {g: {**spec, "n": spec["n"] + 1} for g, spec in PLAN["groups"].items()}
    plan = plan_file(planned, stage0=stage0, groups=sized, n_basis="the capital check")
    _, out, _ = run(pool, planned)
    cert = json.loads((out / "certainty.json").read_text())
    assert cert["config"]["plan"]["sha256"] == ex.read_plan(plan)["sha256"]
    assert cert["config"]["stage0"]["flagged"]["wrong_rate"] == 0.05
    groups = {**PLAN["groups"], "flagged": {**PLAN["groups"]["flagged"], "alpha": 0.02}}
    plan_file(planned, groups=groups)
    with pytest.raises(ExportError, match="fixed before any u"):
        run(pool, planned)
    plan_file(planned, catch_rate={**PLAN["catch_rate"], "bound_uses": "lowest"})
    with pytest.raises(ExportError, match="lowest over all strata"):
        run(pool, planned)


# ------------------------------------------------------------------ the public export


def test_a_dry_run_writes_every_line_as_machine_text_and_locks_nothing(
    client, pool, planned: Path
) -> None:
    summary, out, private = run(pool, planned)
    assert summary["release"] is None and summary["counts"]["machine"] == 6
    header, rows = page(out, 520)
    assert header["format"] == ex.FORMAT and header["release"] is None
    assert header["geometry"] == "data/regions/page_520.json"
    assert "plant" in header["notes"]["plants"]
    assert [r["line_id"] for r in rows.values()] == ["p520.001", "p520.002", "p520.003"]
    assert rows[R1]["prefill"] == {"engine": "argon", "text": P1}
    assert rows[R1]["final"] == {"text": P1, "status": "machine"}
    assert rows[R3]["prefill"] is None and rows[R3]["final"]["text"] is None
    assert sorted(p.name for p in out.iterdir()) == [
        "certainty.json",
        "page_520.jsonl",
        "page_521.jsonl",
        "page_522.jsonl",
        "typos.jsonl",
    ]
    assert sorted(p.name for p in private.iterdir()) == sorted(ex.PRIVATE_FILES)
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM release").fetchone()["n"] == 0


def test_a_done_page_is_single_with_its_submissions_under_public_ids(
    client, pool, planned: Path
) -> None:
    done_page_520(client, pool)
    _, out, _ = run(pool, planned)
    _, rows = page(out, 520)
    with pool.connection() as c:
        pid = c.execute("SELECT public_id FROM contributor WHERE uid = 'alice'").fetchone()
    assert rows[R1]["final"] == {"text": "Սկիզբն աւետա", "status": "single"}
    (s,) = rows[R1]["submissions"]
    assert s["contributor"] == pid["public_id"] and s["pass"] == "A" and s["seconds"] == 2.5
    assert s["status"] == "done" and s["at"].endswith("Z")
    assert set(s) == {"contributor", "pass", "text", "raw_text", "status", "at", "seconds"}
    assert rows[R3]["final"] == {"text": "Ա", "status": "single"}  # typed, no prefill


def test_an_active_claims_saves_wait_for_the_next_export(client, pool, planned: Path) -> None:
    cid = claim(client, "alice", 520)["claim"]["id"]
    put(client, cid, R1, text="Սկիզբն")
    _, out, _ = run(pool, planned)
    _, rows = page(out, 520)
    assert rows[R1]["submissions"] == [] and rows[R1]["final"]["status"] == "machine"


def test_illegible_bad_crop_and_unlisted_are_invalid_until_resolved(
    client, pool, planned: Path
) -> None:
    cid = claim(client, "alice", 520)["claim"]["id"]
    put(client, cid, R1, text="x", status="illegible")
    put(client, cid, R2, text="", status="bad-crop")
    put(client, cid, R3, text="Ա")
    _, out, _ = run(pool, planned)
    _, rows = page(out, 520)
    assert rows[R1]["final"] == {"text": P1, "status": "invalid"}
    assert rows[R2]["final"]["status"] == "invalid"


def test_two_passes_that_agree_are_verified_and_differ_keep_the_machine_text(
    client, pool, planned: Path
) -> None:
    done_page_520(client, pool)
    with pool.connection() as c:
        b = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, lease_until, state) "
            "SELECT 'tonatsoyts', 520, 'B', id, now(), 'done' FROM contributor WHERE uid = 'bob' "
            "RETURNING *"
        ).fetchone()
        for reg, t in ((R1, "Սկիզբն աւետա"), (R2, fold("Ս. Ղուկ. Բ. 9."))):
            c.execute(
                "INSERT INTO submission (client_id, claim, region, contributor, pass, text, "
                "raw_text, status) VALUES (%s, %s, %s, %s, 'B', %s, %s, 'done')",
                (str(uuid.uuid4()), b["id"], reg, b["contributor"], t, t),
            )
    _, out, _ = run(pool, planned)
    _, rows = page(out, 520)
    assert rows[R1]["final"] == {"text": "Սկիզբն աւետա", "status": "verified"}
    assert rows[R2]["final"] == {"text": P2, "status": "machine"}
    assert [s["pass"] for s in rows[R2]["submissions"]] == ["A", "B"]


def _audit_page(client, pool, text: str) -> int:
    """p520's R1 a consensus audit line (one option), saved as ``text``; the rest of the
    page consensus and not audited."""
    with pool.connection() as c:
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    cid = claim(client, "alice", 520)["claim"]["id"]
    assert put(client, cid, R1, text=text).json()["claim_state"] == "done"
    return cid


def test_an_audit_lines_change_keeps_the_machine_text_until_it_is_confirmed(
    client, pool, planned: Path
) -> None:
    _audit_page(client, pool, "Սկիզբն աւետայ")
    _, out, _ = run(pool, planned)
    assert page(out, 520)[1][R1]["final"]["status"] == "machine"
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    change = next(o for o in item["options"] if o["text"] == "Սկիզբն աւետայ")
    body = {"client_id": str(uuid.uuid4()), "key": change["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200
    _, out, _ = run(pool, planned)
    assert page(out, 520)[1][R1]["final"] == {"text": "Սկիզբն աւետայ", "status": "resolved"}


def test_an_audit_line_left_as_it_was_is_single(client, pool, planned: Path) -> None:
    _audit_page(client, pool, P1)
    _, out, _ = run(pool, planned)
    assert page(out, 520)[1][R1]["final"] == {"text": P1, "status": "single"}


def test_a_missed_plant_is_reverted_in_the_submission_and_the_final_text(
    client, pool, planned: Path
) -> None:
    set_config(pool, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
    pkg = claim(client, "alice", 520)
    (opt,) = next(ln for ln in pkg["lines"] if ln["region"] == R1)["options"]
    assert opt["text"] != P1  # planted
    cid = pkg["claim"]["id"]
    assert put(client, cid, R1, key=opt["key"]).json()["claim_state"] == "done"
    with pool.connection() as c:
        assert c.execute("SELECT caught FROM plant").fetchone()["caught"] is False
    _, out, private = run(pool, planned)
    (s,) = page(out, 520)[1][R1]["submissions"]
    assert s["text"] == s["raw_text"] == P1
    assert page(out, 520)[1][R1]["final"] == {"text": P1, "status": "single"}
    planted = [json.loads(ln) for ln in (private / "plants.jsonl").read_text().splitlines()[1:]]
    assert [(p["line_id"], p["caught"]) for p in planted] == [("p520.001", False)]


def test_a_missed_plant_is_reverted_in_a_typed_raw_text(client, pool, planned: Path) -> None:
    set_config(pool, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
    pkg = claim(client, "alice", 520)
    (opt,) = next(ln for ln in pkg["lines"] if ln["region"] == R1)["options"]
    cid = pkg["claim"]["id"]
    # typed: the planted reading with one more change of the contributor's own
    put(client, cid, R1, text=opt["text"].replace("֊", ""))
    _, out, _ = run(pool, planned)
    (s,) = page(out, 520)[1][R1]["submissions"]
    assert s["text"] == s["raw_text"] == "Սկիզբն աւետա"


def test_the_apostrophe_i_rule_reaches_saves_made_before_it_and_no_old_plant_leaks(
    client, pool, planned: Path
) -> None:
    """A save stored before the ``՚ի`` rule moved to saves is published with it, its raw
    text as typed; an old dropped-apostrophe plant the contributor missed is reverted in
    both before the rule runs, so neither keeps it (maintainer, 2026-12-06)."""
    agreed = "՚ի տէր։"
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (agreed, R1))
    pkg = claim(client, "alice", 520)
    cid = pkg["claim"]["id"]
    (opt,) = next(ln for ln in pkg["lines"] if ln["region"] == R1)["options"]
    with pool.connection() as c:  # as a claim placed before the type was retired had it
        c.execute(
            "UPDATE claim_line SET options = jsonb_set(options, '{0,text}', %s) "
            "WHERE claim = %s AND region = %s",
            (json.dumps("ի տէր։"), cid, R1),
        )
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted) "
            "VALUES (%s, %s, 'rate', 'single', 'dropped-apostrophe', %s, '՚', '')",
            (cid, R1, json.dumps({opt["key"]: 0})),
        )
    assert put(client, cid, R1, key=opt["key"]).json()["claim_state"] == "done"
    with pool.connection() as c:
        assert c.execute("SELECT caught FROM plant").fetchone()["caught"] is False
        assert c.execute("SELECT text, raw_text FROM submission").fetchone() == {
            "text": agreed,  # the rule put the ՚ back
            "raw_text": "ի տէր։",  # the plant, as picked
        }
    for stored in (agreed, "ի տէր։"):  # saved since the rule moved to saves, or before
        with pool.connection() as c:
            c.execute("UPDATE submission SET text = %s WHERE region = %s", (stored, R1))
        _, out, _ = run(pool, planned)
        rec = page(out, 520)[1][R1]
        (s,) = rec["submissions"]
        assert s["text"] == s["raw_text"] == agreed
        assert rec["final"] == {"text": agreed, "status": "single"}
    # a pre-rule save with no plant: published with the rule, raw as typed
    with pool.connection() as c:
        c.execute("DELETE FROM plant")
        c.execute("UPDATE submission SET text = 'ի տէր։', raw_text = 'ի տէր:'")
    _, out, _ = run(pool, planned)
    (s,) = page(out, 520)[1][R1]["submissions"]
    assert (s["text"], s["raw_text"]) == (agreed, "ի տէր:")


def test_a_retired_region_carries_its_successor_and_no_final(client, pool, planned: Path) -> None:
    from labeler import claims

    new = "p520/" + "f" * 16
    with pool.connection() as c:
        c.execute(
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, prefill) "
            "VALUES (%s, 'tonatsoyts', 520, 'p520.002x', 2, '[]', '[]', NULL)",
            (new,),
        )
        claims.retire_region(c, R2, new)
    _, out, _ = run(pool, planned)
    _, rows = page(out, 520)
    assert rows[R2]["successor"] == new and "final" not in rows[R2]
    assert rows[new]["final"]["status"] == "machine"


def test_a_retired_regions_missed_plant_is_found_again_in_the_prefill_as_stored(
    client, pool, planned: Path
) -> None:
    """A plant's places are drawn on the options as composed at load (folded, no ``՚ի``
    rule). A retired region's package line is gone, so its plant is found again in the
    prefill as stored; read with the rule, a standalone ``ի`` before it gains a ``՚`` and
    every place after it moves by one, and the plant would stay in the export."""
    from labeler import claims

    stored = fold("ի Սկիզբն աւետա-")  # the rule would make it ՚ի Սկիզբն…
    pos = stored.index("զ")
    planted = stored[:pos] + "ղ" + stored[pos + 1 :]
    with pool.connection() as c:  # no plant drawn (``seeded``): the one below is placed
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (stored, R1))
    cid = claim(client, "alice", 520)["claim"]["id"]
    with pool.connection() as c:  # a confusable plant on its one option, as drawn
        (key,) = [
            o["key"]
            for o in c.execute(
                "SELECT options FROM claim_line WHERE claim = %s AND region = %s", (cid, R1)
            ).fetchone()["options"]
        ]
        c.execute(
            "UPDATE claim_line SET options = jsonb_set(options, '{0,text}', %s) "
            "WHERE claim = %s AND region = %s",
            (json.dumps(planted), cid, R1),
        )
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted) "
            "VALUES (%s, %s, 'rate', 'single', 'confusable', %s, 'զ', 'ղ')",
            (cid, R1, json.dumps({key: pos})),
        )
    assert put(client, cid, R1, key=key).status_code == 200  # kept: missed, not yet scored
    new = "p520/" + "f" * 16
    with pool.connection() as c:  # a bad-crop fix while the claim is open
        c.execute(
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, prefill) "
            "VALUES (%s, 'tonatsoyts', 520, 'p520.001x', 1, '[]', '[]', NULL)",
            (new,),
        )
        claims.retire_region(c, R1, new)
        claims.refresh_package(c, cid)  # the package line goes; the plant stays unscored
    for reg, t in ((new, stored), (R2, P2), (R3, "Ա")):
        assert put(client, cid, reg, text=t).status_code == 200, (reg, t)
    with pool.connection() as c:
        state = c.execute("SELECT state FROM claim WHERE id = %s", (cid,)).fetchone()["state"]
        assert state == "done"
        assert c.execute("SELECT shown FROM plant").fetchone()["shown"] is None
    _, out, _ = run(pool, planned)
    rec = page(out, 520)[1][R1]
    assert rec["prefill"]["text"] == "՚" + stored  # published as read, with the rule
    (s,) = rec["submissions"]
    assert (s["text"], s["raw_text"]) == ("՚" + stored, stored)


def test_the_public_export_holds_no_private_field(client, pool, planned: Path) -> None:
    set_config(pool, plant_rate_single=1.0)
    done_page_520(client, pool)
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, %s)", (R2, P2))
    _, out, _ = run(pool, planned)
    for f in out.glob("page_*.jsonl"):
        for ln in f.read_text().splitlines():
            assert not keys(json.loads(ln)) & PRIVATE_KEYS, f
    text = "".join(f.read_text() for f in out.iterdir())
    assert "Alice" not in text and "alice" not in text


def test_the_final_release_publishes_each_lines_group(client, pool, planned: Path) -> None:
    _, out, private = run(pool, planned, release="final", final_release=True)
    _, rows = page(out, 520)
    assert {r["group"] for r in rows.values()} == {"flagged"}
    assert not (private / "groups.jsonl").exists()
    with pytest.raises(ExportError, match="--release"):
        run(pool, planned, final_release=True)


# ------------------------------------------------------------------ the private export


def test_the_private_export_holds_the_draw_groups_gold_alerts_and_credit_names(
    client, pool, planned: Path
) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET u_blank = 0.0 WHERE region = %s", (R1,))
        c.execute("INSERT INTO gold (region, answer, source) VALUES (%s, 'Բ', 'ceiling')", (R3,))
        c.execute("UPDATE contributor SET credit = true, last_name = 'Smith' WHERE uid = 'alice'")
    done_page_520(client, pool)
    _, _, private = run(pool, planned)

    def rows(name):
        return [json.loads(ln) for ln in (private / name).read_text().splitlines()[1:]]

    assert [(r["line_id"], r["kind"], r["blank"]) for r in rows("audit.jsonl")] == [
        ("p520.001", "flagged", True)
    ]
    assert {r["group"] for r in rows("groups.jsonl")} == {"flagged"}
    assert rows("gold.jsonl") == [
        {"region": R3, "line_id": "p520.003", "answer": "Բ", "source": "ceiling"}
    ]
    assert [a["kind"] for a in rows("alerts.jsonl")] == ["gold disagreement"]
    names = json.loads((private / "contributors.json").read_text())["credit_names"]
    assert sorted(v for v in names.values() if v) == ["Alice Smith"]
    assert list(names.values()).count(None) == 2
    assert "seed.json" not in {p.name for p in private.iterdir()}


def test_the_private_export_and_the_credits_never_go_into_the_public_repo(
    pool, planned: Path
) -> None:
    repo, plan = Path(__file__).resolve().parents[2], planned / "plan.json"
    with pool.connection() as c:
        with pytest.raises(ExportError, match="public repo"):
            ex.export(c, planned / "out", repo / "runs" / "private", plan, repo=repo)
    assert not (repo / "runs" / "private" / ex.AGREEMENTS_FILE).exists()  # nothing written
    with pool.connection() as c:
        with pytest.raises(ExportError, match="public repo"):
            ex.export(
                c, planned / "out", planned / "p", plan, credits=repo / "credits.md", repo=repo
            )
    with pool.connection() as c:
        with pytest.raises(ExportError, match="public one"):
            ex.export(c, planned / "out", planned / "out" / "p", plan, repo=repo)
    assert not (planned / "out").exists()


def private_rows(private: Path, name: str) -> tuple[dict, list[dict]]:
    header, *rows = (json.loads(ln) for ln in (private / name).read_text().splitlines())
    return header, rows


def test_the_private_export_records_each_agreement_acceptance(client, pool, planned: Path) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET credit = true, last_name = 'Smith' WHERE uid = 'alice'")
        c.execute(
            "INSERT INTO agreement_acceptance (contributor, version, agreed_at) "
            "SELECT id, 99, now() + interval '1 day' FROM contributor WHERE uid = 'alice'"
        )
        public = {
            r["uid"]: r["public_id"] for r in c.execute("SELECT uid, public_id FROM contributor")
        }
    done_page_520(client, pool)
    _, out, private = run(pool, planned)
    header, rows = private_rows(private, ex.AGREEMENTS_FILE)
    assert header["format"] == ex.PRIVATE_FORMAT and header["release"] is None
    assert header["work_before_acceptance"] == []  # everyone agreed before working
    current = rows[0]["version"]
    # in the order they were made: the seed's three at once (by contributor), then v99
    assert [(r["contributor"], r["version"]) for r in rows] == [
        *((public[u], current) for u in ("alice", "bob", "carol")),
        (public["alice"], 99),
    ]
    named = {(r["first_name"], r["last_name"]) for r in rows if r["contributor"] == public["alice"]}
    assert named == {("Alice", "Smith")}  # credited: named, as in contributors.json
    assert all(
        (r["first_name"], r["last_name"]) == (None, None)
        for r in rows
        if r["contributor"] != public["alice"]
    )
    fields = {"contributor", "first_name", "last_name", "version", "agreed_at"}
    assert all(set(r) == fields for r in rows)
    assert "@" not in (private / ex.AGREEMENTS_FILE).read_text()  # no email, ever
    # the public folder gets nothing new: no file, no acceptance, no name
    assert sorted(f.name for f in out.iterdir()) == sorted(
        ["certainty.json", "typos.jsonl", *(f"page_{n}.jsonl" for n in (520, 521, 522))]
    )
    text = "".join(f.read_text() for f in out.iterdir())
    assert "agreed_at" not in text and "agreement" not in text and "Smith" not in text


def test_work_before_any_acceptance_is_flagged_not_refused(client, pool, planned: Path) -> None:
    done_page_520(client, pool)  # alice, after agreeing
    cid = claim(client, "bob", 521)["claim"]["id"]
    put(client, cid, region(521, 1), who="bob", text="Ա")
    put(client, cid, region(521, 2), who="bob", text="Բ")
    early = "now() - interval '2 hours'"
    with pool.connection() as c:
        public = {
            r["uid"]: r["public_id"] for r in c.execute("SELECT uid, public_id FROM contributor")
        }
        who = {r["uid"]: r["id"] for r in c.execute("SELECT uid, id FROM contributor")}
        # bob's and carol's acceptances are gone (R0 work predates the agreement step);
        # alice's came after her first two saves
        c.execute(
            "DELETE FROM agreement_acceptance WHERE contributor IN (%s, %s)",
            (who["bob"], who["carol"]),
        )
        c.execute(
            f"UPDATE submission SET at = {early} WHERE id IN (SELECT id FROM submission "
            "WHERE contributor = %s ORDER BY id LIMIT 2)",
            (who["alice"],),
        )
        c.execute(
            "UPDATE agreement_acceptance SET agreed_at = now() - interval '1 hour' "
            "WHERE contributor = %s",
            (who["alice"],),
        )
        # alice's practice save before she accepted: not work on a real page
        c.execute("INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 522, 1)")
        attempt = c.execute(
            "INSERT INTO practice_attempt (contributor, book, page, n) "
            "VALUES (%s, 'tonatsoyts', 522, 1) RETURNING id",
            (who["alice"],),
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO practice_save (client_id, attempt, region, contributor, text, raw_text, "
            f"status, judged, correct, at) VALUES (%s, %s, %s, %s, 'Գ', 'Գ', 'done', true, "
            f"true, {early})",
            (str(uuid.uuid4()), attempt, region(522, 1), who["alice"]),
        )
        # carol, who never accepted: a report and a decision, no save; the report sits
        # under no claim, as an admin's on a page not reviewed yet does
        c.execute(
            "INSERT INTO report (claim, region, contributor, text, raw_text, at) "
            f"VALUES (NULL, %s, %s, 'Գ', 'Գ', {early})",
            (region(522, 1), who["carol"]),
        )
        c.execute(
            "INSERT INTO decision (client_id, item, region, contributor, choice, text, raw_text, "
            f"fix, stratum, at) VALUES (%s, 'report:0', %s, %s, 'typed', 'Գ', 'Գ', true, NULL, "
            f"{early})",
            (str(uuid.uuid4()), region(522, 1), who["carol"]),
        )
    summary, _, private = run(pool, planned)  # the export runs: a flag, not a refusal
    assert summary["contributors"] == 3
    header, rows = private_rows(private, ex.AGREEMENTS_FILE)
    flags = {
        f["contributor"]: (f["saves"], f["decisions"], f["reports"], f["accepted_at"] is None)
        for f in header["work_before_acceptance"]
    }
    assert flags == {
        public["alice"]: (2, 0, 0, False),  # her practice save isn't counted
        public["bob"]: (2, 0, 0, True),
        public["carol"]: (0, 1, 1, True),
    }
    assert {r["contributor"] for r in rows} == {public["alice"]}


def test_the_machine_draft_records_the_acceptances_under_public_ids_only(
    client, pool, planned: Path
) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET credit = true")
    done_page_520(client, pool)
    _, _, private = run(pool, planned, draft="machine-draft")
    _, rows = private_rows(private, ex.AGREEMENTS_FILE)
    assert len(rows) == 3
    assert all(r["first_name"] is None and r["last_name"] is None for r in rows)
    text = (private / ex.AGREEMENTS_FILE).read_text()
    assert "Alice" not in text and "Bob" not in text


def test_the_credits_list_names_who_opted_in_and_counts_the_rest(
    client, pool, planned: Path
) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET credit = true WHERE uid = 'bob'")
    done_page_520(client, pool)
    cid = claim(client, "bob", 521)["claim"]["id"]
    put(client, cid, region(521, 1), who="bob", text="Ա")
    put(client, cid, region(521, 2), who="bob", text="Բ")  # done
    credits = planned / "notes" / "credits.md"
    run(pool, planned, credits=credits)
    body = credits.read_text()
    assert "- Bob" in body and "Alice" not in body and "Carol" not in body
    assert "and 1 anonymous contributor" in body


# ------------------------------------------------------------------ the release lock


def test_a_release_locks_its_done_pages_against_saves_and_editing(
    client, pool, planned: Path
) -> None:
    cid = done_page_520(client, pool)
    other = claim(client, "bob", 521)["claim"]["id"]
    put(client, other, region(521, 1), who="bob", text="Ա")  # active: not locked
    assert open_pages(client, "alice") == [520]
    summary, out, _ = run(pool, planned, release="r1")
    assert summary["release"]["kind"] == "release" and summary["locked"] == [520]
    assert page(out, 520)[0]["release"]["name"] == "r1"
    r = put(client, cid, R1, text="Սկիզբն")
    assert r.status_code == 409 and "r1" in r.json()["detail"]
    assert open_pages(client, "alice") == []
    assert put(client, other, region(521, 2), who="bob", text="Բ").status_code == 200
    with pytest.raises(ExportError, match="already exists"):
        run(pool, planned, release="r1")


def test_a_release_with_no_human_text_is_a_draft(client, pool, planned: Path) -> None:
    summary, _, _ = run(pool, planned, release="machine-draft")
    assert summary["release"]["kind"] == "draft" and summary["locked"] == []


def test_a_dev_load_makes_no_release(client, pool, planned: Path) -> None:
    with pool.connection() as c:
        c.execute("INSERT INTO config (key, value) VALUES ('seed', '\"dev\"')")
    with pytest.raises(ExportError, match="dev"):
        run(pool, planned, release="r1")
    _, out, _ = run(pool, planned)
    assert page(out, 520)[0]["dev"] is True


def test_a_save_on_a_done_page_waits_for_a_release_in_progress_and_is_refused(
    client, pool, planned: Path
) -> None:
    cid = done_page_520(client, pool)
    got = {}
    with pool.connection() as c:
        c.execute("LOCK TABLE release IN SHARE ROW EXCLUSIVE MODE")
        c.execute("INSERT INTO release (name, kind, book, pages) "
            "VALUES ('r1', 'release', 'tonatsoyts', '{520}')")
        t = threading.Thread(target=lambda: got.update(r=put(client, cid, R1, text="Սկիզբն")))
        t.start()
        time.sleep(0.5)
        assert t.is_alive()  # held until the release commits
    t.join(10)
    assert got["r"].status_code == 409


# ------------------------------------------------------------------ certainty.json


def test_certainty_before_round_1_has_the_stage_0_point_only(client, pool, planned: Path) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.05")
    _, out, _ = run(pool, planned)
    cert = json.loads((out / "certainty.json").read_text())
    g = cert["groups"]["consensus"]
    assert g["lines"] == 6 and g["found"] == 0 and g["audited"] == 0
    assert g["look"] is None and g["bound"] is None and g["point"] == round(0.012 * 6, 1)
    assert cert["config"]["plan"]["sha256"] == ex.read_plan(planned / "plan.json")["sha256"]
    assert cert["config"]["alpha_per_look"] == pytest.approx(
        {"consensus": 0.025 / 6, "flagged": 0.015 / 5, "c": 0.01 / 11}
    )
    assert cert["config"]["stage0"]["consensus"]["wrong_rate"] == 0.012
    assert cert["counts"] == {"machine": 6, "single": 0, "verified": 0, "resolved": 0, "invalid": 0}
    assert cert["book"]["bound"] is None and cert["book"]["bar"] is None


def _look_page(client, pool, texts=(P1, P2, "Ա"), status="done") -> None:
    """Every p520 line a consensus audit line at 10%, saved as ``texts`` (R1 with
    ``status``); the other pages consensus at u 0.15, so round 1 is p520 alone. Plant
    stand-ins on other lines (no option shows them): 2 single and 1 multi, all caught,
    scored before the round was complete (the look counts only those)."""
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.15")
        c.execute("UPDATE region SET u_audit = 0.05 WHERE page = 520")
    cid = claim(client, "alice", 520)["claim"]["id"]
    put(client, cid, R1, text=texts[0], status=status)
    for reg, t in zip((R2, R3), texts[1:]):
        put(client, cid, reg, text=t)
    with pool.connection() as c:
        for reg, stratum in (
            (region(521, 1), "single"),
            (region(522, 1), "single"),
            (region(521, 2), "multi"),
        ):
            c.execute(
                "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
                "caught, scored_at) VALUES (%s, %s, 'rate', %s, 'confusable', '{}', 'ա', "
                "'բ', true, now() - interval '1 day')",
                (cid, reg, stratum),
            )


def _certainty(pool, planned: Path) -> dict:
    _, out, _ = run(pool, planned)
    return json.loads((out / "certainty.json").read_text())


C_LOW = bound.c_lower(1, 1, 0.01 / 11)  # multi's: the lowest over all strata


def test_certainty_at_a_complete_look_uses_the_lowest_c_lower_over_all_strata(
    client, pool, planned: Path
) -> None:
    _look_page(client, pool)
    cert = _certainty(pool, planned)
    g = cert["groups"]["consensus"]
    assert g["audited"] == 3 and g["look"]["share"] == 0.10  # 0.15 lines aren't reviewed
    assert C_LOW == bound.c_lower_min({"single": (2, 2), "multi": (1, 1)}, 0.01 / 11)
    assert g["look"]["c_lower"] == pytest.approx(C_LOW)
    f_eff = 0.10  # no due line carries a plant
    assert g["look"]["f_effective"] == pytest.approx(f_eff)
    assert (g["look"]["due"], g["look"]["planted"]) == (3, 0)
    assert g["bound"] == bound.wrong_left_upper(0, f_eff, C_LOW, 0.025 / 6, 0)
    assert cert["groups"]["flagged"]["lines"] == 0 and cert["groups"]["flagged"]["bound"] == 0
    assert cert["book"]["bound"] == g["bound"]
    assert cert["book"]["bar"] == ex.bar(g["bound"], 6)


def test_the_looks_catch_rate_counts_only_the_plants_scored_by_its_completion(
    client, pool, planned: Path
) -> None:
    """Maintainer, 2026-12-08: a plant scored after the look's round was complete moves
    the catch rate now, not the look's c_L or bound."""
    _look_page(client, pool)
    before = _certainty(pool, planned)
    with pool.connection() as c:  # a missed multi plant on a later page, after the round
        later = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until, ended_at) "
            "SELECT 'tonatsoyts', 521, 'A', id, 'done', now(), now() + interval '1 minute' "
            "FROM contributor WHERE uid = 'bob' RETURNING id"
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) VALUES (%s, %s, 'rate', 'multi', 'confusable', '{}', 'ա', "
            "'բ', false, now() + interval '1 minute')",
            (later, region(521, 1)),
        )
    with pool.connection() as c:
        cid = c.execute("SELECT id FROM claim WHERE page = 520").fetchone()["id"]
    assert put(client, cid, R2, text=P2).status_code == 200  # the finished page saved again
    after = _certainty(pool, planned)
    look = after["groups"]["consensus"]["look"]
    assert look == before["groups"]["consensus"]["look"]
    assert look["plants"] == {
        "single": {"plants": 2, "caught": 2},
        "multi": {"plants": 1, "caught": 1},
    }
    assert look["at"] is not None
    assert after["groups"]["consensus"]["bound"] == before["groups"]["consensus"]["bound"]
    assert after["catch_rate"]["multi"]["plants"] == 2  # the rate now counts it


def test_a_report_decided_after_the_look_doesnt_move_it(client, pool, planned: Path) -> None:
    """Only the decisions that gate the round (its audit items, the first resolving a line
    not saved done) date the look (maintainer, 2026-12-08)."""
    _look_page(client, pool)
    before = _certainty(pool, planned)["groups"]["consensus"]["look"]
    with pool.connection() as c:  # a later plant, then a report on a due line decided
        later = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until, ended_at) "
            "SELECT 'tonatsoyts', 521, 'A', id, 'done', now(), now() + interval '1 minute' "
            "FROM contributor WHERE uid = 'bob' RETURNING id"
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) VALUES (%s, %s, 'rate', 'multi', 'confusable', '{}', 'ա', "
            "'բ', false, now() + interval '1 minute')",
            (later, region(521, 1)),
        )
        c.execute(
            "INSERT INTO decision (client_id, item, region, contributor, choice, text, "
            "raw_text, fix, at) SELECT gen_random_uuid(), 'report:1', %s, id, 'typed', %s, "
            "%s, true, now() + interval '2 minutes' FROM contributor WHERE uid = 'carol'",
            (R2, P2, P2),
        )
    after = _certainty(pool, planned)["groups"]["consensus"]["look"]
    assert after == before


def test_the_effective_share_leaves_out_the_looks_planted_lines(
    client, pool, planned: Path
) -> None:
    _look_page(client, pool)
    with pool.connection() as c:  # R2, a due line, carried a plant (a stand-in, caught)
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) SELECT id, %s, 'rate', 'single', 'confusable', '{}', 'ա', "
            "'բ', true, now() FROM claim",
            (R2,),
        )
    look = _certainty(pool, planned)["groups"]["consensus"]["look"]
    assert (look["share"], look["due"], look["planted"]) == (0.10, 3, 1)
    assert look["f_effective"] == pytest.approx(0.10 * 2 / 3)


def test_a_look_waits_for_its_audit_changes_to_be_decided(client, pool, planned: Path) -> None:
    _look_page(client, pool, texts=("Սկիզբն աւետայ", P2, "Ա"))
    g = _certainty(pool, planned)["groups"]["consensus"]
    assert g["audited"] == 3 and g["look"] is None and g["bound"] is None  # an open item
    assert g["point"] == round(0.012 * 6, 1)  # stage 0
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    change = next(o for o in item["options"] if o["text"] == "Սկիզբն աւետայ")
    body = {"client_id": str(uuid.uuid4()), "key": change["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200
    g = _certainty(pool, planned)["groups"]["consensus"]
    assert g["look"]["share"] == 0.10 and g["look"]["k"] == {"single": 1} and g["found"] == 1
    assert g["bound"] == bound.wrong_left_upper(1, 0.10, C_LOW, 0.025 / 6, 1)


LETTERS_PLAN = {
    "release_bar": {"bar": 0.005, "counted_on": "letters"},
    "stage0": {
        "consensus": {"wrong_rate": 0.012, "upper95": 0.037, "source": "test",
                      "letters": {"wrong_rate": 0.002, "upper95": 0.02}},
        "flagged": None,
    },
}
# certainty.json's keys for a plan whose bar isn't counted on letters (the Տօնացոյց's)
EXACT_KEYS = {"format", "version", "counts", "groups", "practice", "book", "catch_rate", "config",
              "release"}


def _decided_change(client, pool, text: str) -> None:
    """R1, a consensus audit line at 10%, saved as ``text`` and the change confirmed."""
    _look_page(client, pool, texts=(text, P2, "Ա"))
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    change = next(o for o in item["options"] if o["text"] == fold(text))
    body = {"client_id": str(uuid.uuid4()), "key": change["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200


def test_the_tonatsoyts_certainty_has_no_letters_estimate(client, pool, planned: Path) -> None:
    _decided_change(client, pool, "Սկիզբն աւետա")
    cert = _certainty(pool, planned)
    assert set(cert) == EXACT_KEYS and "release_bar" not in ex.read_plan(planned / "plan.json")


def test_a_bar_counted_on_letters_adds_the_letters_only_estimate(
    client, pool, seeded: Path, tmp_path: Path
) -> None:
    """The Ճաշոց's release bar (maintainer, 2026-12-23): a change of marks alone (the
    word break dropped) is an error of the exact text, not of its letters."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, **LETTERS_PLAN))
    with pool.connection() as c:  # before any look: each estimate at its own stage-0 rate
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.05")
    before = _certainty(pool, tmp_path)
    assert before["groups"]["consensus"]["point"] == round(0.012 * 6, 1)
    assert before["letters"]["groups"]["consensus"]["point"] == round(0.002 * 6, 1)
    assert before["release_bar"] == {"bar": 0.005, "counted_on": "letters", "passes": None}
    _decided_change(client, pool, "Սկիզբն աւետա")
    cert = _certainty(pool, tmp_path)
    exact, lett = cert["groups"]["consensus"], cert["letters"]["groups"]["consensus"]
    assert (exact["found"], exact["look"]["k"]) == (1, {"single": 1})
    assert (lett["found"], lett["look"]["k"]) == (0, {})
    assert exact["bound"] == bound.wrong_left_upper(1, 0.10, C_LOW, 0.025 / 6, 1)
    assert lett["bound"] == bound.wrong_left_upper(0, 0.10, C_LOW, 0.025 / 6, 0)
    book = cert["letters"]["book"]
    assert book["bound"] == lett["bound"] and book["lines"] == 6
    assert cert["release_bar"]["passes"] == (book["bound"] <= 0.005 * 6)
    assert set(cert) == EXACT_KEYS | {"letters", "release_bar"}


def _pinned(pool, book: str = "tonatsoyts") -> dict:
    with pool.connection() as c:
        row = c.execute("SELECT value FROM config WHERE key = %s",
                        (ex.config_key(book, ex.PLAN_KEY),)).fetchone()
    return row["value"]


def test_the_tonatsoyts_pinned_plan_has_no_release_bar(pool, planned: Path) -> None:
    """Its config holds the inputs it held before release bars were pinned."""
    assert _pinned(pool) == {
        "layout": "review-2026", "cycle": "cycle1", "alpha": 0.05,
        "groups": {"consensus": {"rounds": PLAN["groups"]["consensus"]["rounds"], "alpha": 0.025},
                   "flagged": {"rounds": [0.10, 0.25, 0.50, 0.70, 1.00],
                               "stretch": [0.70, 1.00], "alpha": 0.015}},
        "catch_rate": {"alpha": 0.01, "looks": 11, "strata": ["single", "multi"]},
    }


def test_a_release_bar_is_pinned_at_load(pool, seeded: Path, tmp_path: Path) -> None:
    """The bar is fixed before any u is drawn: copied into config with the plan, and a plan
    whose bar changed after is refused, at load and at export."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, **LETTERS_PLAN))
    assert _pinned(pool)["release_bar"] == {"bar": 0.005, "counted_on": "letters"}
    moved = {**LETTERS_PLAN, "release_bar": {"bar": 0.01, "counted_on": "letters"}}
    with pool.connection() as c, pytest.raises(cli.SeedError, match="release bar"):
        cli.record_plan(c, plan_file(tmp_path, **moved))
    with pytest.raises(ExportError, match="release bar"):
        run(pool, tmp_path)


def test_the_flagged_letters_estimate_counts_changes_and_breaks_of_letters(
    client, pool, seeded: Path, tmp_path: Path
) -> None:
    """Pass A drops R1's word-break hyphen and types R3, which had no reading: two changes
    of the exact text, one of its letters. R1's prefill was its gold answer, so the exact
    broken rate counts it broken (1 of 2 right gold lines), the letters one doesn't."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, **LETTERS_PLAN))
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE page <> 520")
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, %s), (%s, %s)", (R1, P1, R2, P2))
    done_page_520(client, pool)  # R1 "Սկիզբն աւետա", R2 kept, R3 typed "Ա"
    with pool.connection() as c:
        cid = c.execute("SELECT id FROM claim").fetchone()["id"]
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) VALUES (%s, %s, 'rate', 'single', 'confusable', '{}', 'ա', "
            "'բ', true, now())",
            (cid, R2),
        )
        st = ex.read_state(c)
        assert (ex._broken_rate(c, st), ex._broken_rate(c, st, letters_only=True)) == (0.5, 0.0)
    cert = _certainty(pool, tmp_path)
    exact, lett = cert["groups"]["flagged"], cert["letters"]["groups"]["flagged"]
    assert (exact["reviewed"], lett["reviewed"]) == (3, 3)
    assert exact["changed"] == {"none": 1, "single": 1} and exact["broken_rate"] == 0.5
    assert lett["changed"] == {"none": 1} and lett["broken_rate"] == 0.0
    assert lett["point"] is not None and lett["point"] < exact["point"]


def test_the_letters_catch_rate_counts_only_letter_changing_plants(
    client, pool, seeded: Path, tmp_path: Path
) -> None:
    """A missed missing-full-stop plant lowers the exact catch rate and the exact look's
    c_L; the letters ones count the confusable plants alone (maintainer, 2026-12-23)."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, **LETTERS_PLAN))
    _look_page(client, pool)
    with pool.connection() as c:  # on another done claim, scored before the look
        other = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until, ended_at) "
            "SELECT 'tonatsoyts', 521, 'A', id, 'done', now(), now() - interval '2 days' "
            "FROM contributor WHERE uid = 'bob' RETURNING id"
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) VALUES (%s, %s, 'rate', 'multi', 'missing-full-stop', '{}', "
            "'։', '', false, now() - interval '1 day')",
            (other, region(521, 1)),
        )
    cert = _certainty(pool, tmp_path)
    assert cert["catch_rate"]["multi"]["plants"] == 2 and cert["catch_rate"]["multi"]["caught"] == 1
    lcr = cert["letters"]["catch_rate"]
    assert (lcr["multi"]["plants"], lcr["multi"]["caught"]) == (1, 1)
    assert (lcr["single"]["plants"], lcr["single"]["caught"]) == (2, 2)
    exact = cert["groups"]["consensus"]["look"]
    lett = cert["letters"]["groups"]["consensus"]["look"]
    assert exact["plants"]["multi"] == {"plants": 2, "caught": 1}
    assert lett["plants"]["multi"] == {"plants": 1, "caught": 1}
    assert lett["c_lower"] == pytest.approx(C_LOW)  # as before the mark-only plant
    assert exact["c_lower"] == pytest.approx(bound.c_lower(1, 2, 0.01 / 11))


def test_every_letter_type_changes_letters_and_no_other_does() -> None:
    """``plants.LETTER_TYPES`` is exactly the types whose plants change the letters."""
    import random

    from grabar_shared.text import letters

    text = fold("ՉԶ բձ․ Եւ ասէ զայն, որ գրեալ է։")
    seen: dict[str, set[bool]] = {}
    rng = random.Random(1)
    for _ in range(500):
        p = plants.draw(text, rng)
        seen.setdefault(p.type, set()).add(letters(p.original) != letters(p.planted))
    assert set(seen) == set(plants.TYPES)
    assert {t for t, v in seen.items() if v == {True}} == set(plants.LETTER_TYPES)
    assert all(v == {False} for t, v in seen.items() if t not in plants.LETTER_TYPES)


def test_the_letters_flagged_point_uses_the_letters_catch_rate(
    client, pool, seeded: Path, tmp_path: Path
) -> None:
    """R1 shown with two readings (multi), its letters changed in pass A; two multi
    plants, a confusable caught and a missing full stop missed. The exact ĉ is 1 of 2,
    the letters ĉ 1 of 1 (``none``'s, pooled, the same): the letters point adds nothing
    for R1's change or R3's, the exact one (1 − ½) ÷ ½ = 1 for each."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, **LETTERS_PLAN))
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE page <> 520")
        c.execute("UPDATE region SET readings = %s, u_engine = 0.1 WHERE region = %s",
                  (json.dumps({"trio": {"a": P1, "b": "Սկիզբն աւետայ-"}, "engines": {}}), R1))
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, %s)", (R2, P2))
    done_page_520(client, pool, texts=("Սկիզբն աւետայ", P2, "Ա"))
    with pool.connection() as c:
        cid = c.execute("SELECT id FROM claim").fetchone()["id"]
        for reg, kind, got in ((R2, "confusable", True), (region(521, 1), "missing-full-stop", False)):
            c.execute(
                "INSERT INTO plant (claim, region, source, stratum, type, at, original, "
                "planted, caught, scored_at) VALUES (%s, %s, 'rate', 'multi', %s, '{}', 'ա', "
                "'բ', %s, now())",
                (cid, reg, kind, got),
            )
    cert = _certainty(pool, tmp_path)
    exact, lett = cert["groups"]["flagged"], cert["letters"]["groups"]["flagged"]
    assert exact["changed"] == lett["changed"] == {"multi": 1, "none": 1}
    assert (exact["broken_rate"], lett["broken_rate"]) == (0.0, 0.0)
    c_exact = bound.c_hats({"single": (0, 0), "multi": (1, 2)})
    c_lett = bound.c_hats({"single": (0, 0), "multi": (1, 1)})
    assert exact["point"] == round(bound.flagged_point(exact["changed"], c_exact, 0), 1) == 2.0
    assert lett["point"] == round(bound.flagged_point(lett["changed"], c_lett, 0), 1) == 0.0


def test_a_change_of_letters_counts_in_both_estimates(
    client, pool, seeded: Path, tmp_path: Path
) -> None:
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path, **LETTERS_PLAN))
    _decided_change(client, pool, "Սկիզբն աւետայ")
    cert = _certainty(pool, tmp_path)
    assert cert["groups"]["consensus"]["found"] == 1
    assert cert["letters"]["groups"]["consensus"]["found"] == 1


def test_an_audit_line_marked_illegible_isnt_audited_until_resolved(
    client, pool, planned: Path
) -> None:
    _look_page(client, pool, texts=("x", P2, "Ա"), status="illegible")
    g = _certainty(pool, planned)["groups"]["consensus"]
    assert g["audited"] == 2 and g["look"] is None and g["bound"] is None


def _look_dated(saves: list[tuple[str, int]], decided: int, ended: int = 11) -> int:
    """One due line: pass-A ``saves`` (status, hour) on a claim that ended at ``ended``
    o'clock, and a report decided at ``decided``; the hour ``look_completed`` dates the
    round at."""
    t = datetime(2026, 12, 8, tzinfo=UTC)
    h = timedelta(hours=1)
    st = ex.State(
        config={},
        pages=[],
        regions=[],
        subs={R1: [{"pass": "A", "claim_state": "done", "status": status, "at": t + n * h}
                   for status, n in saves]},
        decisions={R1: [{"item": "report:1", "at": t + decided * h}]},
        package={R1: {"ended_at": t + ended * h}},
        contributors=[],
    )
    return (ex.look_completed(st, {R1}) - t) // h


def test_a_line_resolved_by_its_first_decision_dates_the_look_even_if_corrected_later() -> None:
    """The first decision dates the look when the line's latest pass-A save at it wasn't
    done: it resolved the line, and a later correction to done doesn't make it audited
    earlier. Saves are otherwise left out (a correction never moves a look)."""
    assert _look_dated([("illegible", 10), ("done", 13)], decided=12) == 12
    # saved done before the decision: audited when the claim ended, whatever came later
    assert _look_dated([("done", 10), ("illegible", 13)], decided=12) == 11
    assert _look_dated([("done", 10), ("done", 13)], decided=12) == 11
    # marked illegible, then corrected to done before a report was decided: the report
    # resolved nothing, so the claim's end dates the look
    assert _look_dated([("illegible", 11), ("done", 12)], decided=15) == 11


def test_the_bar_is_the_strictest_one_the_books_bound_passes() -> None:
    assert ex.bar(None, 14127) is None
    assert ex.bar(142, 14127) is None
    assert ex.bar(141, 14127) == "1.0%"
    assert ex.bar(71, 14127) == "1.0%"  # 0.5% is 70.6 lines
    assert ex.bar(70, 14127) == "0.5%"
    assert ex.bar(14, 14127) == "0.1%"


def test_a_look_doesnt_count_until_its_round_is_complete(client, pool, planned: Path) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.05")
    done_page_520(client, pool)  # p521 and p522's audit lines aren't reviewed
    _, out, _ = run(pool, planned)
    g = json.loads((out / "certainty.json").read_text())["groups"]["consensus"]
    assert g["audited"] == 3 and g["look"] is None and g["bound"] is None
    assert g["point"] == pytest.approx(round(0.012 * 6, 1))  # stage 0


def test_the_flagged_point_needs_the_rate_of_broken_gold_lines(client, pool, planned: Path) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE page <> 520")
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, %s)", (R2, P2))
    done_page_520(client, pool)  # R1 changed, R2 kept (right), R3 typed
    with pool.connection() as c:
        cid = c.execute("SELECT id FROM claim").fetchone()["id"]
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) VALUES (%s, %s, 'rate', 'single', 'confusable', '{}', 'ա', "
            "'բ', true, now())",
            (cid, R2),
        )
    _, out, _ = run(pool, planned)
    f = json.loads((out / "certainty.json").read_text())["groups"]["flagged"]
    assert f["reviewed"] == 3 and f["broken_rate"] == 0.0
    assert f["changed"] == {"none": 1, "single": 1}  # R3: no reading, typed in the box
    assert f["point"] == pytest.approx(0.0)  # c = 1 caught of 1, nothing broken
    assert f["bound"] is None


def test_the_export_command_runs_a_dry_run_and_a_release(
    pool, planned: Path, pg_url: str, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    monkeypatch.setattr(cli, "PLAN", planned / "plan.json")
    out, private = planned / "out", planned / "private"
    cli.main(["export", str(out), "--private", str(private)])
    assert json.loads(capsys.readouterr().out)["release"] is None
    cli.main(["export", str(out), "--private", str(private), "--release", "draft-1"])
    assert json.loads(capsys.readouterr().out)["release"]["kind"] == "draft"
    assert (out / "certainty.json").exists() and (private / "release.json").exists()


def test_the_export_needs_audit_share_to_be_one_of_the_plans_rounds(pool, planned: Path) -> None:
    set_config(pool, audit_share=0.20)
    run(pool, planned)  # round 2: fine
    set_config(pool, audit_share=0.15)
    with pytest.raises(ExportError, match="audit_share 0.15"):
        run(pool, planned)


def test_a_plan_with_uncommitted_changes_is_refused_and_its_commit_recorded(
    tmp_path: Path,
) -> None:
    import subprocess

    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    plan = repo / "data" / "plan.json"
    plan.write_text(json.dumps(PLAN), encoding="utf-8")

    def git(*a: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *a], capture_output=True, text=True, check=True
        ).stdout.strip()

    git("init", "-q")
    with pytest.raises(ExportError, match="uncommitted"):  # untracked
        ex.read_plan(plan, repo)
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "plan")
    got = ex.read_plan(plan, repo)
    assert got["commit"] == git("rev-parse", "HEAD") and got["path"] == "data/plan.json"
    plan.write_text(json.dumps({**PLAN, "cycle": "x"}), encoding="utf-8")
    with pytest.raises(ExportError, match="uncommitted"):
        ex.read_plan(plan, repo)


def test_an_export_replaces_its_folder_whole_and_refuses_one_with_other_files(
    client, pool, planned: Path
) -> None:
    _, out, _ = run(pool, planned)
    (out / "page_999.jsonl").write_text("stale\n")
    run(pool, planned)
    assert not (out / "page_999.jsonl").exists()
    assert [p.name for p in out.parent.iterdir()] == [out.name]  # nothing staged is left
    (out / "README.md").write_text("mine\n")
    with pytest.raises(ExportError, match="README.md"):
        run(pool, planned)


def _sub(**kw) -> dict:
    base = {
        "text": "",
        "raw_text": "",
        "plant_type": "confusable",
        "shown": None,
        "shown_pos": None,
        "options": None,
        "pick": None,
        "plant_at": {},
        "original": "զ",
        "planted": "ղ",
    }
    return {**base, **kw}


def test_a_retired_regions_plant_is_found_again_from_the_prefill() -> None:
    # the package line is gone (options None, not scored): the prefill with the plant put
    # back in is what was shown
    s = _sub(text="Սկիղբն", raw_text="Սկիղբն", plant_at={"k1": 3})
    assert plants._shown(s, "Սկիզբն") == ("Սկիղբն", 3)
    assert plants.unplant(s, "Սկիզբն") == ("Սկիզբն", "Սկիզբն")
    assert plants._shown(_sub(plant_at={"k1": 0}), "Սկիզբն") is None  # no place: left as is


def test_a_raw_text_the_plant_cant_be_reverted_in_takes_the_reverted_text() -> None:
    # a dropped ։ after a typed ASCII "." (folded to ․) and a trailing space: the raw
    # text doesn't line up with the shown text where the ։ goes back, so the reverted
    # folded text stands for it
    s = _sub(
        plant_type="missing-full-stop",
        original="։",
        planted="",
        text="ա․",
        raw_text="ա. ",
        shown="ա․",
        shown_pos=2,
    )
    assert plants.unplant(s, None) == ("ա․։", "ա․։")
    # without the space, the ։ goes back at the edge of the edit that ends at its place
    # (the "." typed for ․), in the raw text too
    assert plants.unplant({**s, "raw_text": "ա."}, None) == ("ա․։", "ա.։")


def test_a_failed_private_export_leaves_the_public_folder_as_it_was(
    client, pool, planned: Path, monkeypatch
) -> None:
    _, out, _ = run(pool, planned)
    before = {f.name: f.read_bytes() for f in out.iterdir()}
    done_page_520(client, pool)

    def fail(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(ex, "_private", fail)
    with pytest.raises(OSError, match="disk full"):
        run(pool, planned, release="r1")
    assert {f.name: f.read_bytes() for f in out.iterdir()} == before
    assert [p.name for p in out.parent.iterdir()] == [out.name]  # no staged folder left
    with pool.connection() as c:  # the transaction rolled back: no release
        assert c.execute("SELECT count(*) AS n FROM release").fetchone()["n"] == 0


# ------------------------------------------------------------------ the machine draft


def export_to(pool, planned: Path, out: Path, private: str = "x", **kw) -> dict:
    with pool.connection() as c:
        return ex.export(
            c,
            out,
            planned / "private" / private,
            planned / "plan.json",
            repo=Path(__file__).resolve().parents[2],
            **kw,
        )


def public_files(out: Path) -> dict[str, object]:
    """The public export, with each file's release left out."""
    got: dict[str, object] = {}
    for f in sorted(out.iterdir()):
        if f.suffix == ".jsonl":
            header, *rows = (json.loads(ln) for ln in f.read_text().splitlines())
            got[f.name] = [{**header, "release": None}, *rows]
        else:
            got[f.name] = {**json.loads(f.read_text()), "release": None}
    return got


def test_the_machine_draft_is_the_machine_text_as_before_any_review(
    client, pool, planned: Path
) -> None:
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.15")
        c.execute("UPDATE region SET u_audit = 0.05 WHERE page = 520")
    _, out, _ = run(pool, planned)  # before any review
    before = public_files(out)
    # a complete look: p520 reviewed, its audit change decided by a trusted labeler
    _look_page(client, pool, texts=("Սկիզբն աւետայ", P2, "Ա"))
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    change = next(o for o in item["options"] if o["text"] == "Սկիզբն աւետայ")
    body = {"client_id": str(uuid.uuid4()), "key": change["key"]}
    assert client.post(f"/api/pick/{item['id']}", json=body, headers=as_("bob")).status_code == 200
    reviewed = export_to(pool, planned, planned / "dry")
    assert reviewed["counts"]["resolved"] == 1
    assert json.loads((planned / "dry" / "certainty.json").read_text())["groups"]["consensus"][
        "look"
    ]

    summary, out, _ = run(pool, planned, draft="machine-draft")
    assert summary["release"]["kind"] == "draft" and summary["locked"] == []
    assert summary["counts"]["machine"] == 6 and summary["contributors"] == 0
    assert public_files(out) == before  # the machine text, as if nobody had reviewed it
    assert page(out, 520)[0]["release"]["name"] == "machine-draft"
    cert = json.loads((out / "certainty.json").read_text())
    assert cert["release"]["kind"] == "draft"
    g = cert["groups"]["consensus"]
    assert g["look"] is None and g["point"] == round(0.012 * 6, 1) and g["bound"] is None
    assert all(v["plants"] == 0 for v in cert["catch_rate"].values())


def test_the_machine_draft_locks_no_page(client, pool, planned: Path) -> None:
    cid = done_page_520(client, pool)
    run(pool, planned, draft="machine-draft")
    with pool.connection() as c:
        row = c.execute("SELECT kind, pages FROM release").fetchone()
    assert (row["kind"], row["pages"]) == ("draft", [])
    assert put(client, cid, R1, text="Սկիզբն").status_code == 200  # still editable
    assert open_pages(client, "alice") == [520]
    summary = export_to(pool, planned, planned / "release", release="r1")
    assert summary["release"]["kind"] == "release" and summary["locked"] == [520]
    with pytest.raises(ExportError, match="already exists"):
        run(pool, planned, draft="r1")


def test_the_machine_draft_holds_no_plant_gold_human_text_or_credit(
    client, pool, planned: Path
) -> None:
    set_config(pool, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE contributor SET credit = true")
    pkg = claim(client, "alice", 520)
    (opt,) = next(ln for ln in pkg["lines"] if ln["region"] == R1)["options"]
    assert opt["text"] != P1  # planted
    cid = pkg["claim"]["id"]
    put(client, cid, R1, key=opt["key"])  # the plant missed
    put(client, cid, R2, text="Համար Ժամու")
    put(client, cid, R3, text="Ա")
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, 'Ոսկի տող')", (region(521, 1),))
        public = [r["public_id"] for r in c.execute("SELECT public_id FROM contributor")]
    export_to(pool, planned, planned / "dry", private="rel")  # it left the credit names
    assert (planned / "private" / "rel" / "contributors.json").exists()
    _, out, private = run(pool, planned, draft="machine-draft")
    for f in out.glob("page_*.jsonl"):
        _, *rows = (json.loads(ln) for ln in f.read_text().splitlines())
        for r in rows:
            assert not keys(r) & PRIVATE_KEYS and r["submissions"] == []
            assert r["final"] == {"text": (r["prefill"] or {}).get("text"), "status": "machine"}
    text = "".join(f.read_text() for f in out.iterdir())
    for leak in (opt["text"], "Համար Ժամու", "Ոսկի տող", "Alice", "Bob", *public):
        assert fold(leak) not in text and leak not in text, leak
    assert not (private / "contributors.json").exists()  # nobody named
    assert (private / "plants.jsonl").exists()


def test_the_machine_draft_isnt_a_release_final_or_credited_export(pool, planned: Path) -> None:
    for kw in (
        {"release": "r1"},
        {"final_release": True},
        {"credits": planned / "credits.md"},
    ):
        with pytest.raises(ExportError, match="--draft"):
            run(pool, planned, draft="machine-draft", **kw)
    with pool.connection() as c:
        c.execute("INSERT INTO config (key, value) VALUES ('seed', '\"dev\"')")
    with pytest.raises(ExportError, match="dev"):
        run(pool, planned, draft="machine-draft")


def test_the_machine_draft_never_replaces_human_text(client, pool, planned: Path) -> None:
    _, out, _ = run(pool, planned, draft="d1")
    run(pool, planned, draft="d2")  # a draft over a draft: fine
    done_page_520(client, pool)
    run(pool, planned)  # a dry run with a reviewed page
    with pytest.raises(ExportError, match="human text"):
        run(pool, planned, draft="d3")
    run(pool, planned, release="r1")
    with pool.connection() as c:  # a release's folder, as if from another database
        c.execute("DELETE FROM release")
    with pytest.raises(ExportError, match="human text"):
        run(pool, planned, draft="d3")
    assert page(out, 520)[0]["release"]["name"] == "r1"
    export_to(pool, planned, planned / "elsewhere", draft="d3")


def test_the_machine_draft_never_replaces_a_releases_private_export(
    client, pool, planned: Path
) -> None:
    export_to(pool, planned, planned / "dry", private="rel")  # a dry run's: replaced
    export_to(pool, planned, planned / "d0", private="rel", draft="d0")
    done_page_520(client, pool)
    _, _, private = run(pool, planned, release="r1")
    with pool.connection() as c:  # a release's folder, as if from another database
        c.execute("DELETE FROM release")
    before = {f.name: f.read_bytes() for f in private.iterdir()}
    assert "contributors.json" in before
    with pytest.raises(ExportError, match="private export of a release"):
        export_to(pool, planned, planned / "d1", private="rel", draft="d1")
    assert {f.name: f.read_bytes() for f in private.iterdir()} == before
    assert not (planned / "d1").exists()
    with pool.connection() as c:  # rolled back: no draft recorded
        assert c.execute("SELECT 1 FROM release WHERE name = 'd1'").fetchone() is None


def test_the_machine_draft_comes_before_any_release_of_the_database(
    client, pool, planned: Path
) -> None:
    run(pool, planned, release="machine-only")  # no human text yet: kind draft
    export_to(pool, planned, planned / "d1", draft="d1")  # drafts don't block a draft
    done_page_520(client, pool)
    export_to(pool, planned, planned / "rel", private="rel", release="r1")
    for out in (planned / "public" / "review-2026", planned / "fresh"):  # whatever OUT holds
        with pytest.raises(ExportError, match="release 'r1'.*its own database"):
            export_to(pool, planned, out, draft="d2")
    assert not (planned / "fresh").exists()
    with pool.connection() as c:
        assert c.execute("SELECT 1 FROM release WHERE name = 'd2'").fetchone() is None
    with pool.connection() as c:
        c.execute("UPDATE release SET kind = 'final' WHERE name = 'r1'")
    with pytest.raises(ExportError, match="final 'r1'"):
        export_to(pool, planned, planned / "fresh", draft="d2")


def test_the_export_command_writes_the_machine_draft(
    client, pool, planned: Path, pg_url: str, monkeypatch, capsys
) -> None:
    done_page_520(client, pool)
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    monkeypatch.setattr(cli, "PLAN", planned / "plan.json")
    out, private = planned / "out", planned / "private"
    cli.main(["export", str(out), "--private", str(private), "--draft", "machine-draft"])
    got = json.loads(capsys.readouterr().out)
    assert got["release"]["kind"] == "draft" and got["locked"] == []
    assert got["counts"]["single"] == 0
    with pytest.raises(ExportError, match="--draft"):
        cli.main(["export", str(out), "--private", str(private), "--draft", "d", "--final"])


def test_gold_and_decisions_are_read_with_the_apostrophe_i_rule(client, pool, planned) -> None:
    """A gold answer typed without the ՚ of ՚ի matches a right prefill and a save that has
    it (the broken rate counts it right, not broken), and a decision stored before the
    rule moved to saves is read with it (maintainer, 2026-12-06)."""
    agreed = "՚ի տէր։"
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE page <> 520")
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (agreed, R2))
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, 'ի տէր։')", (R2,))
    done_page_520(client, pool, texts=("Սկիզբն աւետա", "ի տէր։", "Ա"))
    with pool.connection() as c:
        assert c.execute(
            "SELECT text, raw_text FROM submission WHERE region = %s", (R2,)
        ).fetchone() == {"text": agreed, "raw_text": "ի տէր։"}
        alice = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        c.execute(
            "INSERT INTO decision (client_id, item, region, contributor, choice, text, raw_text, "
            "fix, stratum) VALUES (%s, 'report:0', %s, %s, 'typed', 'ի տէր։', 'ի տէր։', true, "
            "NULL)",
            (str(uuid.uuid4()), R2, alice),
        )
        st = ex.read_state(c)
        assert ex._broken_rate(c, st) == 0.0  # right: no gold line broken
        assert [d["text"] for d in st.decisions[R2]] == [agreed]
        r2 = next(r for r in st.regions if r["region"] == R2)
        assert ex.final(r2, st.subs[R2], st.decisions[R2], None) == {
            "text": agreed,
            "status": "resolved",
        }
