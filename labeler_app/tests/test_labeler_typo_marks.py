"""Typo marks on the server (maintainer, 2026-12-08; Phase 12, "Typos in the print"): a
save carries its marks, the maintainer's queue shows them on each line's final text, a
verdict puts a typo on the public list (or corrects a misread line), and a planted change
marked as a typo is still a miss, with the reveal saying so."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from labeler import cli
from labeler_fixtures import as_, region
from test_labeler_export import P1, P2, claim, page, plan_file, put, run, set_config

R1, R2, R3 = region(520, 1), region(520, 2), region(520, 3)
TYPED = "Սկիզբն աւետարանի"  # the line as printed, its second word a typo
MARK = {"word": 1, "printed": "աւետարանի", "intended": "աւետարանին"}


@pytest.fixture
def planned(pool, seeded: Path, tmp_path: Path) -> Path:
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
    return tmp_path


def admin(pool, uid: str = "carol") -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = %s", (uid,))


def done_520(client, who="alice", typos=(MARK,), text=TYPED) -> int:
    cid = claim(client, who, 520)["claim"]["id"]
    r = put(client, cid, R1, who=who, text=text, typos=list(typos))
    assert r.status_code == 200, r.text
    assert put(client, cid, R2, who=who, text=P2).status_code == 200
    assert put(client, cid, R3, who=who, text="Ա").json()["claim_state"] == "done"
    return cid


def queue(client, who="carol") -> list[dict]:
    r = client.get("/api/admin/typos", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def judge(client, who="carol", **body):
    body = {"line_id": "p520.001", "text": TYPED, **MARK, **body}
    return client.post("/api/admin/typos", json=body, headers=as_(who))


def typo_rows(out: Path) -> tuple[dict, list[dict]]:
    header, *rows = (json.loads(ln) for ln in (out / "typos.jsonl").read_text().splitlines())
    return header, rows


# ------------------------------------------------------------------ the save


def test_a_save_carries_its_marks_back_and_on_the_page(client, pool) -> None:
    cid = claim(client, "alice", 520)["claim"]["id"]
    body = {"client_id": str(uuid.uuid4()), "text": TYPED, "typos": [MARK]}
    r = client.put(f"/api/claims/{cid}/lines/{R1}", json=body, headers=as_("alice"))
    want = [{"word": 1, "count": 1, "printed": "աւետարանի", "intended": "աւետարանին"}]
    assert r.json()["typos"] == want
    again = client.put(f"/api/claims/{cid}/lines/{R1}", json=body, headers=as_("alice"))
    assert again.json()["typos"] == want  # a retry returns the first save, its marks too
    pkg = client.get(f"/api/claims/{cid}", headers=as_("alice")).json()
    line = next(ln for ln in pkg["lines"] if ln["region"] == R1)
    assert line["saved"]["typos"] == want
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM typo_mark").fetchone()["n"] == 1


def test_a_mark_that_doesnt_fit_the_line_is_refused_with_the_save(client, pool) -> None:
    cid = claim(client, "alice", 520)["claim"]["id"]
    bad = {**MARK, "word": 0}
    r = put(client, cid, R1, text=TYPED, typos=[bad])
    assert r.status_code == 422 and "typo" in r.json()["detail"]
    r = put(client, cid, R1, text=TYPED, status="illegible", typos=[MARK])
    assert r.status_code == 422 and "saved as done" in r.json()["detail"]
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM submission").fetchone()["n"] == 0


def test_a_picked_reading_can_carry_a_mark(client, pool) -> None:
    pkg = claim(client, "alice", 520)
    cid = pkg["claim"]["id"]
    (opt,) = next(ln for ln in pkg["lines"] if ln["region"] == R1)["options"]
    mark = {"word": 0, "printed": "Սկիզբն", "intended": "Սկիզբ"}
    r = put(client, cid, R1, key=opt["key"], typos=[mark])
    assert r.status_code == 200 and r.json()["typos"][0]["printed"] == "Սկիզբն"


# ------------------------------------------------------------------ the queue and verdicts


def test_the_queue_is_for_admins_and_shows_a_finished_pages_marks(client, pool) -> None:
    admin(pool)
    cid = claim(client, "alice", 520)["claim"]["id"]
    put(client, cid, R1, text=TYPED, typos=[MARK])
    assert queue(client) == []  # the page is in progress
    put(client, cid, R2, text=P2)
    put(client, cid, R3, text="Ա")
    (e,) = queue(client)
    assert (e["line_id"], e["word"], e["printed"], e["text"]) == (
        "p520.001",
        1,
        "աւետարանի",
        TYPED,
    )
    assert [i["text"] for i in e["intended"]] == ["աւետարանին"]
    assert e["intended"][0]["marks"][0]["by"] == "Alice"
    assert e["verdict"] is None and e["waiting"] is False
    assert client.get("/api/admin/typos", headers=as_("bob")).status_code == 403


def test_a_line_saved_again_without_the_mark_drops_it(client, pool) -> None:
    admin(pool)
    cid = done_520(client)
    put(client, cid, R1, text=TYPED)
    assert queue(client) == []


def test_a_confirmed_typo_is_published_with_its_offsets(client, pool, planned: Path) -> None:
    admin(pool)
    done_520(client)
    assert judge(client, verdict="typo").status_code == 422  # a typo needs its class
    r = judge(client, verdict="typo", **{"class": "inconsequential", "note": "a slip"})
    assert r.status_code == 200, r.text
    assert queue(client)[0]["verdict"]["verdict"] == "typo"
    _, out, private = run(pool, planned)
    header, rows = typo_rows(out)
    assert header["format"] == "grabar-ocr typos" and "TYPOS.md" in header["note"]
    assert rows == [
        {
            "region": R1,
            "line_id": "p520.001",
            "page": 520,
            "at": 7,
            "end": 16,
            "printed": "աւետարանի",
            "intended": "աւետարանին",
            "class": "inconsequential",
            "note": "a slip",
        }
    ]
    assert TYPED[7:16] == "աւետարանի"
    recs = [json.loads(ln) for ln in (private / "typo_marks.jsonl").read_text().splitlines()[1:]]
    assert [r["record"] for r in recs] == ["mark", "verdict"]
    assert "Alice" not in (out / "typos.jsonl").read_text()


def test_not_a_typo_stays_off_the_list(client, pool, planned: Path) -> None:
    admin(pool)
    done_520(client)
    assert judge(client, verdict="not-typo").status_code == 200
    _, out, _ = run(pool, planned)
    assert typo_rows(out)[1] == []


def test_a_misread_corrects_the_line_by_a_decision(client, pool, planned: Path) -> None:
    admin(pool)
    done_520(client)
    assert judge(client, verdict="misread", text="Սկիզբն").status_code == 409  # changed
    assert judge(client, verdict="misread").status_code == 200
    _, out, _ = run(pool, planned)
    assert page(out, 520)[1][R1]["final"] == {"text": "Սկիզբն աւետարանին", "status": "resolved"}
    assert typo_rows(out)[1] == []
    assert queue(client) == []  # the printed words are no longer in the final text
    with pool.connection() as c:
        d = c.execute("SELECT item, fix, contributor FROM decision").fetchone()
    assert d["item"].startswith("typo:") and d["fix"] is True


def test_the_maintainer_can_judge_an_unmarked_unreviewed_line(client, pool, planned: Path) -> None:
    admin(pool)
    body = {"line_id": "p520.002", "text": P2, "word": 2, "printed": "Բ․", "intended": "Գ․"}
    r = client.post("/api/admin/typos", json={**body, "verdict": "misread"}, headers=as_("carol"))
    assert r.status_code == 409  # a misread corrects a reviewed line only
    r = client.post(
        "/api/admin/typos",
        json={**body, "verdict": "typo", "class": "consequential"},
        headers=as_("carol"),
    )
    assert r.status_code == 200, r.text
    _, out, _ = run(pool, planned)
    (row,) = typo_rows(out)[1]
    assert (row["line_id"], row["printed"], row["intended"]) == ("p520.002", "Բ․", "Գ․")


def test_a_line_waiting_for_a_decision_is_held(client, pool) -> None:
    admin(pool)
    with pool.connection() as c:
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    cid = claim(client, "alice", 520)["claim"]["id"]
    put(client, cid, R1, text=TYPED, typos=[MARK])
    r = judge(
        client,
        verdict="typo",
        text=P1,
        word=0,
        printed="Սկիզբն",
        intended="Սկիզբ",
        **{"class": "inconsequential"},
    )
    assert r.status_code == 409 and "waiting" in r.json()["detail"]


def test_the_machine_draft_has_no_typo_list(client, pool, planned: Path) -> None:
    admin(pool)
    body = {"line_id": "p520.002", "text": P2, "word": 2, "printed": "Բ․", "intended": "Գ․"}
    client.post(
        "/api/admin/typos",
        json={**body, "verdict": "typo", "class": "consequential"},
        headers=as_("carol"),
    )
    _, out, _ = run(pool, planned, draft="machine-draft")
    assert typo_rows(out)[1] == []


# ------------------------------------------------------------------ plants


def test_a_planted_change_marked_as_a_typo_is_a_miss_and_the_reveal_says_so(
    client, pool, planned: Path
) -> None:
    admin(pool)
    set_config(pool, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
    pkg = claim(client, "alice", 520)
    (opt,) = next(ln for ln in pkg["lines"] if ln["region"] == R1)["options"]
    shown, orig = opt["text"].split(" "), P1.split(" ")
    i = next(n for n, (a, b) in enumerate(zip(shown, orig)) if a != b)
    mark = {"word": i, "printed": shown[i], "intended": orig[i]}
    r = put(client, pkg["claim"]["id"], R1, key=opt["key"], typos=[mark])
    assert r.json()["claim_state"] == "done"
    rev = client.get(f"/api/claims/{pkg['claim']['id']}/reveal", headers=as_("alice")).json()
    (p,) = rev["plants"]
    assert p["found"] is False and p["typo_marked"] is True
    stats = client.get("/api/admin/stats?alpha=0.05", headers=as_("carol")).json()
    assert stats["plants"][0]["typo_marked"] is True
    assert queue(client) == []  # the export reverts the plant, so the mark doesn't hold
    _, out, _ = run(pool, planned)
    assert typo_rows(out)[1] == []


# ------------------------------------------------------------------ review fixes


def test_a_misread_that_leaves_the_line_empty_is_refused(client, pool) -> None:
    admin(pool)
    done_520(client)
    r = judge(client, verdict="misread", word=0, printed=TYPED, intended="")
    assert r.status_code == 422 and "empty" in r.json()["detail"]
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM decision").fetchone()["n"] == 0


def test_a_released_claims_marks_dont_reach_the_queue(client, pool, planned: Path) -> None:
    admin(pool)
    cid = claim(client, "alice", 520)["claim"]["id"]
    put(client, cid, R1, text=TYPED, typos=[MARK])
    assert client.post(f"/api/claims/{cid}/release", headers=as_("alice")).status_code == 200
    done_520(client, who="bob", typos=())  # the same text, unmarked
    assert queue(client) == []
    _, _, private = run(pool, planned)
    recs = [json.loads(ln) for ln in (private / "typo_marks.jsonl").read_text().splitlines()[1:]]
    assert [(r["record"], r["printed"]) for r in recs] == [("mark", "աւետարանի")]


def test_the_practice_route_refuses_typo_marks(client, pool) -> None:
    body = {"client_id": str(uuid.uuid4()), "text": TYPED, "typos": [MARK]}
    r = client.put(f"/api/practice/1/lines/{R1}", json=body, headers=as_("alice"))
    assert r.status_code == 422 and "practice" in r.json()["detail"]


# ------------------------------------------------------------------ the admin page's reads


def test_the_queue_gives_each_line_its_geometry_and_the_page_image(client, pool) -> None:
    admin(pool)
    done_520(client)
    (e,) = queue(client)
    with pool.connection() as c:
        r = c.execute("SELECT bbox, boundary FROM region WHERE region = %s", (R1,)).fetchone()
    assert (e["bbox"], e["boundary"]) == (r["bbox"], r["boundary"])
    assert e["text"][e["at"] : e["end"]] == e["printed"] == "աւետարանի"
    assert client.get("/api/admin/pages/520/image", headers=as_("carol")).status_code == 200
    assert client.get("/api/admin/pages/520/image", headers=as_("bob")).status_code == 403
    assert client.get("/api/admin/pages/9999/image", headers=as_("carol")).status_code == 404


def test_a_line_looked_up_by_id_has_its_final_text_and_places(client, pool) -> None:
    admin(pool)
    done_520(client)
    r = client.get("/api/admin/typos/lines/p520.002", headers=as_("carol"))
    assert r.status_code == 200, r.text
    ln = r.json()
    assert (ln["text"], ln["status"], ln["places"], ln["waiting"]) == (P2, "single", [], False)
    assert ln["bbox"] and ln["boundary"] and ln["page"] == 520
    (p,) = client.get("/api/admin/typos/lines/p520.001", headers=as_("carol")).json()["places"]
    assert p == queue(client)[0]
    assert client.get("/api/admin/typos/lines/p520.002", headers=as_("bob")).status_code == 403
    assert client.get("/api/admin/typos/lines/p999.001", headers=as_("carol")).status_code == 404


def test_the_pick_screen_shows_the_changes_marks_on_each_reading_they_hold_on(client, pool) -> None:
    """A decider sees which words the change's contributor marked as a typo in the print,
    on every reading whose words are still there (``adjudicate._typos``)."""
    agreed = "Չորս տէր։"
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (agreed, R1))
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    set_config(pool, plant_rate=0.0, plant_rate_single=0.0)
    cid = claim(client, "alice", 520)["claim"]["id"]
    marks = [
        {"word": 0, "printed": "Չորս", "intended": "Չորք"},
        {"word": 1, "printed": "Տէր։", "intended": "Տեր։"},
    ]
    r = put(client, cid, R1, text="Չորս Տէր։", typos=marks)
    assert r.json()["claim_state"] == "done", r.text
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    by_text = {o["text"]: o["typos"] for o in item["options"]}
    shared = {"at": 0, "end": 4, "printed": "Չորս", "intended": "Չորք"}
    assert by_text[agreed] == [shared]  # the changed word isn't there
    assert by_text["Չորս Տէր։"] == [
        shared,
        {"at": 5, "end": 9, "printed": "Տէր։", "intended": "Տեր։"},
    ]
