"""Slice 2, D1: packages (flagged, audit and blank lines), plants and the end-of-page
reveal, the gold gate, alerts, the review queue, rate limits, my finished pages, and
where the groups and the audit numbers come from."""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from grabar_shared.audit import BLANK, CONSENSUS_AUDIT, SEED_FORMAT, audit_u
from labeler_fixtures import as_, open_pages, region, texts

from labeler import claims, cli, plants
from labeler.app import create_app
from labeler.config import Settings
from labeler.limits import Limiter, Rate, TooMany

R1, R2, R3 = region(520, 1), region(520, 2), region(520, 3)


def save(
    client: TestClient, claim: int, reg: str, text: str, who: str = "alice", status: str = "done"
):
    return client.put(
        f"/api/claims/{claim}/lines/{reg}",
        headers=as_(who),
        json={"client_id": str(uuid.uuid4()), "text": text, "status": status},
    )


def set_lines(pool, **cfg) -> None:
    """p520's lines: 1 consensus (u_audit 0.05: an audit line), 2 consensus (u_audit 0.5:
    out of the package), 3 flagged; and the config values given."""
    with pool.connection() as c:
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = 0.05, u_blank = 0.9 "
            "WHERE region = %s",
            (R1,),
        )
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = 0.5, u_blank = 0.9 "
            "WHERE region = %s",
            (R2,),
        )
        c.execute("UPDATE region SET u_blank = 0.9 WHERE region = %s", (R3,))
        for k, v in cfg.items():
            c.execute("UPDATE config SET value = %s WHERE key = %s", (json.dumps(v), k))


# ---------------------------------------------------------------------------- plants


def test_a_plant_goes_only_where_its_type_applies() -> None:
    rng = random.Random(0)
    assert plants.draw("Աաա", rng) is None  # nothing to plant on
    seen = set()
    for _ in range(200):
        p = plants.draw("՚ի տէր։ բձ․", rng)
        seen.add(p.type)
        shown = p.apply("՚ի տէր։ բձ․")
        assert shown != "՚ի տէր։ բձ․"
    assert seen == set(plants.TYPES)  # uniform over the four that apply
    assert {plants.draw("Աաա։", rng).type for _ in range(20)} == {"missing-full-stop"}
    # a capital second letter is a tone code too, and swaps within its case
    capital = {plants.draw("Հարց աԿ․", rng) for _ in range(50)}
    assert {p.planted for p in capital if p.type == "tone-code" and p.pos == 6} <= set("ՁՉԶ")
    assert any(p.type == "tone-code" for p in capital)


@pytest.mark.parametrize(
    "original, plant, submitted, want",
    [
        ("Չորս", plants.Plant("confusable", 0, "Չ", "Ձ"), "Չորս", True),
        ("Չորս", plants.Plant("confusable", 0, "Չ", "Ձ"), "Ձորս", False),
        ("Չորս", plants.Plant("confusable", 0, "Չ", "Ձ"), "Զորս", False),
        ("՚ի տէր", plants.Plant("dropped-apostrophe", 0, "՚", ""), "՚ի տէր", True),
        ("՚ի տէր", plants.Plant("dropped-apostrophe", 0, "՚", ""), "ի տէր", False),
        ("տէր։ Ամէն", plants.Plant("missing-full-stop", 3, "։", ""), "տէր։ Ամէն", True),
        ("տէր։ Ամէն", plants.Plant("missing-full-stop", 3, "։", ""), "տէր Ամէն", False),
        ("Հարց դկ․", plants.Plant("tone-code", 5, "դ", "գ"), "Հարց դկ․", True),
        ("Հարց դկ․", plants.Plant("tone-code", 5, "դ", "գ"), "Հարց գկ․", False),
        ("Հարց դԿ․", plants.Plant("tone-code", 6, "Կ", "Ձ"), "Հարց դԿ․", True),
        # undone while another part of the line changed too
        ("Չորս տէր", plants.Plant("confusable", 0, "Չ", "Ձ"), "Չորս Տէր", True),
    ],
)
def test_a_plant_is_caught_when_undone(original, plant, submitted, want) -> None:
    shown = plant.apply(original)
    assert plants.caught(shown, plant, submitted) is want


# ---------------------------------------------------------------------------- packages


def test_the_package_is_flagged_and_audit_lines_and_hides_their_kind(client, pool) -> None:
    set_lines(pool)
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    lines = {ln["region"]: ln for ln in pkg["lines"]}
    assert [lines[r]["in_package"] for r in (R1, R2, R3)] == [True, False, True]
    assert "text" in lines[R2] and "prefill" not in lines[R2]  # grey, "checked separately"
    for ln in pkg["lines"]:
        assert not {"kind", "blank", "group", "u_audit", "planted"} & set(ln)
    with pool.connection() as c:
        kinds = {r["region"]: r["kind"] for r in c.execute("SELECT region, kind FROM claim_line")}
    assert kinds == {R1: "audit", R3: "flagged"}


def test_blank_lines_show_an_empty_box_and_carry_no_plant(client, pool) -> None:
    set_lines(pool, plant_rate=1.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET u_blank = 0.01 WHERE region = %s", (R1,))
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    line = next(ln for ln in pkg["lines"] if ln["region"] == R1)
    assert line["options"] == []
    with pool.connection() as c:
        planted = {r["region"] for r in c.execute("SELECT region FROM plant")}
    assert R1 not in planted


def test_plants_are_scored_once_and_revealed_when_the_page_is_done(client, pool) -> None:
    set_lines(pool, plant_rate=1.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = 'Չորս տէր։' WHERE region IN (%s, %s)", (R1, R3))
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    cid = pkg["claim"]["id"]
    shown = {ln["region"]: texts(ln)[0] for ln in pkg["lines"] if ln["in_package"]}
    assert all(t != "Չորս տէր։" for t in shown.values())  # both planted
    assert client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).status_code == 409
    save(client, cid, R1, "Չորս տէր։")  # undone
    r = save(client, cid, R3, shown[R3])  # left as shown
    assert r.json()["claim_state"] == "done"
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    assert rev["lines"] == 2
    assert [(p["line_id"], p["found"]) for p in rev["plants"]] == [
        ("p520.001", True),
        ("p520.003", False),
    ]
    slipped = rev["plants"][1]
    assert slipped["shown"] == shown[R3] and slipped["original"] == "Չորս տէր։"
    assert slipped["note"] in plants.NOTES.values()
    # fixing it after the reveal doesn't change the score
    save(client, cid, R3, "Չորս տէր։")
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    assert [p["found"] for p in rev["plants"]] == [True, False]
    assert client.get(f"/api/claims/{cid}/reveal", headers=as_("bob")).status_code == 403


def test_the_reveal_says_where_each_plants_line_is(client, pool) -> None:
    """The same words can stand on two lines of a page (p488.071 and p488.036; maintainer,
    2026-12-07), so each plant says its line's place among the page's live lines and
    carries the line's box, for the screen to cut its image from the page."""
    set_lines(pool, plant_rate=1.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = 'Չորս տէր։' WHERE region IN (%s, %s)", (R1, R3))
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    cid = pkg["claim"]["id"]
    save(client, cid, R1, "Չորս տէր։")
    save(client, cid, R3, "Չորս տէր։")
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    geometry = {ln["line_id"]: (ln["bbox"], ln["boundary"]) for ln in pkg["lines"]}
    assert [(p["line_id"], p["place"]) for p in rev["plants"]] == [
        ("p520.001", {"n": 1, "of": 3}),
        ("p520.003", {"n": 3, "of": 3}),
    ]
    for p in rev["plants"]:
        assert (p["bbox"], p["boundary"]) == geometry[p["line_id"]]
    # the place counts live lines only: a retired line before p520.003 drops out
    with pool.connection() as c:
        claims.retire_region(c, R2)
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    assert [p["place"] for p in rev["plants"]] == [{"n": 1, "of": 2}, {"n": 2, "of": 2}]


def test_a_retired_package_line_brings_in_its_successor_and_no_other(client, pool) -> None:
    set_lines(pool)
    cid = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()["claim"]["id"]
    new1, new2 = "p520/" + "a" * 16, "p520/" + "b" * 16
    with pool.connection() as c:
        for new, old, ord_ in ((new1, R1, 1), (new2, R2, 2)):
            c.execute(
                "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, prefill) "
                "VALUES (%s, 'tonatsoyts', 520, %s, %s, '[]', '[]', 'Ա')",
                (new, f"p520.00{ord_}x", ord_),
            )
            claims.retire_region(c, old, new)
    pkg = client.get(f"/api/claims/{cid}", headers=as_("alice")).json()
    inside = [ln["region"] for ln in pkg["lines"] if ln["in_package"]]
    assert inside == [new1, R3]  # R1's successor in, as an audit line; R2's stays out
    with pool.connection() as c:
        assert (
            c.execute("SELECT kind FROM claim_line WHERE region = %s", (new1,)).fetchone()["kind"]
            == "audit"
        )


def test_a_plant_on_a_line_marked_illegible_isnt_counted(client, pool) -> None:
    set_lines(pool, plant_rate=1.0, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = 'Չորս տէր։' WHERE region IN (%s, %s)", (R1, R3))
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    cid = pkg["claim"]["id"]
    save(client, cid, R1, "Չորս տէր։")
    save(client, cid, R3, "", status="illegible")
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    assert [(p["found"], p["status"]) for p in rev["plants"]] == [
        (True, "done"),
        (None, "illegible"),
    ]
    with pool.connection() as c:
        assert (
            c.execute(
                "SELECT count(*) AS n FROM plant WHERE scored_at IS NOT NULL " "AND caught IS NULL"
            ).fetchone()["n"]
            == 1
        )


def test_a_line_fixed_twice_stays_in_the_package_also_on_a_done_page(client, pool) -> None:
    set_lines(pool)
    cid = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()["claim"]["id"]
    save(client, cid, R1, "Ա")
    save(client, cid, R3, "Գ")  # done
    mid, end = "p520/" + "c" * 16, "p520/" + "d" * 16
    with pool.connection() as c:
        for new, old, lid in ((mid, R1, "p520.001x"), (end, mid, "p520.001y")):
            c.execute(
                "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, prefill) "
                "VALUES (%s, 'tonatsoyts', 520, %s, 1, '[]', '[]', 'Ա')",
                (new, lid),
            )
            claims.retire_region(c, old, new)
    pkg = client.get(f"/api/claims/{cid}", headers=as_("alice")).json()  # my done page
    assert pkg["claim"]["state"] == "done"
    assert [ln["region"] for ln in pkg["lines"] if ln["in_package"]] == [end, R3]


# ---------------------------------------------------------------------------- gold


def test_a_page_with_an_untyped_gold_line_isnt_served(client, pool) -> None:
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region) VALUES (%s)", (region(520, 1),))
    assert client.post("/api/claims", json={"page": 520}, headers=as_("alice")).status_code == 409
    pkg = client.post("/api/claims", json={}, headers=as_("alice")).json()
    assert pkg["page"]["page"] != 520
    with pool.connection() as c:
        c.execute("UPDATE gold SET answer = 'Ա'")
    assert client.post("/api/claims", json={"page": 520}, headers=as_("bob")).status_code == 200


def test_load_gold_leaves_out_published_lines_and_picks(pool, seeded, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "labeler_app").mkdir(parents=True)
    (repo / "reports").mkdir()
    (repo / "reports" / "phase11_ceiling.md").write_text("- p520.002: wrong, ref: Բ\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "phase_11.md").write_text("`p521.001` reads Ա\n")
    private = tmp_path / "private"
    for task, recs in {
        "ceiling": {
            region(520, 1): {"text": "Ս. Ղուկ.", "status": "done", "typed_as": "p520.001"},
            region(520, 2): {"text": "Բ", "status": "done", "typed_as": "p520.002"},
            region(520, 3): {"text": "", "status": "skipped"},
            "p520/" + "f" * 16: {"text": "Գ", "status": "done"},
        },
        "testset": {},
        "gold": {region(521, 1): {"text": "Ա", "status": "done", "prefill": None}},
        "gpt-check": {region(521, 2): {"text": "Բ", "status": "done", "choice": "2"}},
    }.items():
        (private / task).mkdir(parents=True)
        (private / task / "page_520.json").write_text(json.dumps(recs))
    with pool.connection() as c:
        counts = cli.load_gold(c, private, repo)
        assert counts == {
            "added": 1,
            "published": 1,
            "not_blank_typed": 0,
            "practice": 0,
            "not_loaded": 1,
            "removed": 0,
        }
        assert c.execute("SELECT region, answer, source FROM gold").fetchall() == [
            {"region": region(520, 1), "answer": "Ս․ Ղուկ․", "source": "ceiling"}
        ]
        # a newly typed task loads without a code change; a pick never is gold; ids named
        # in docs/ are left out unless asked
        counts = cli.load_gold(c, private, repo, tasks=("gold", "gpt-check"))
        assert counts == {
            "added": 0,
            "published": 1,
            "not_blank_typed": 1,
            "practice": 0,
            "not_loaded": 0,
            "removed": 0,
        }
        counts = cli.load_gold(c, private, repo, tasks=("gold",), exclude_docs=False)
        assert counts == {
            "added": 1,
            "published": 0,
            "not_blank_typed": 0,
            "practice": 0,
            "not_loaded": 0,
            "removed": 0,
        }
        # a default run afterwards takes the docs-named line out again
        counts = cli.load_gold(c, private, repo)
        assert counts["removed"] == 1
        assert [r["region"] for r in c.execute("SELECT region FROM gold")] == [region(520, 1)]
        with pytest.raises(cli.SeedError, match="no task"):
            cli.load_gold(c, private, repo, tasks=("nope",))
        with pytest.raises(cli.SeedError):  # answers never come from inside the repo
            cli.load_gold(c, repo, repo)


# ---------------------------------------------------------------------------- alerts, review


def test_a_page_released_twice_alerts_the_maintainer(client, pool) -> None:
    for who in ("alice", "bob"):
        cid = client.post("/api/claims", json={"page": 522}, headers=as_(who)).json()["claim"]["id"]
        client.post(f"/api/claims/{cid}/release", headers=as_(who))
    with pool.connection() as c:
        rows = c.execute("SELECT kind, page, detail FROM alert").fetchall()
    assert rows == [
        {"kind": "page released twice", "page": 522, "detail": {"pass": "A", "releases": 2}}
    ]


def test_the_same_person_releasing_a_page_twice_alerts_too(client, pool) -> None:
    for _ in range(2):
        cid = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()
        client.post(f"/api/claims/{cid['claim']['id']}/release", headers=as_("alice"))
    with pool.connection() as c:
        assert [r["kind"] for r in c.execute("SELECT kind FROM alert")] == ["page released twice"]


def test_needs_review_is_stored_and_listed_for_admins(client, pool) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    cid = client.post("/api/claims", json={"page": 521}, headers=as_("alice")).json()["claim"]["id"]
    assert save(client, cid, region(521, 1), "Ա՟").json()["needs_review"] is True
    save(client, cid, region(521, 2), "Բ")
    assert client.get("/api/admin/queue", headers=as_("alice")).status_code == 403
    queue = client.get("/api/admin/queue", headers=as_("carol")).json()
    assert [(q["line_id"], q["text"]) for q in queue] == [("p521.001", "Ա՟")]
    save(client, cid, region(521, 1), "Ա")  # corrected: off the queue
    assert client.get("/api/admin/queue", headers=as_("carol")).json() == []


# ---------------------------------------------------------------------------- rate limits


def test_a_token_bucket_refills_at_its_rate() -> None:
    now = [0.0]
    lim = Limiter(clock=lambda: now[0])
    for _ in range(3):
        lim.take("save", 1, Rate(10, 3))
    with pytest.raises(TooMany):
        lim.take("save", 1, Rate(10, 3))
    lim.take("save", 2, Rate(10, 3))  # per contributor
    now[0] = 0.1
    lim.take("save", 1, Rate(10, 3))  # one token back after 0.1 s


def test_claims_are_rate_limited(pool, seeded, monkeypatch) -> None:
    monkeypatch.delenv("K_SERVICE", raising=False)
    client = TestClient(
        create_app(Settings(database_url="unused", auth="dev", images_dir=seeded), pool=pool)
    )
    codes = [
        client.post("/api/claims", json={"page": 522}, headers=as_("alice")).status_code
        for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]


# ---------------------------------------------------------------------------- my done pages


def test_my_done_page_stays_editable_until_pass_b(client, pool) -> None:
    cid = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()["claim"]["id"]
    save(client, cid, region(522, 1), "Գ")
    me = client.get("/api/me", headers=as_("alice")).json()
    assert me["claim"] is None and "editable" not in me
    assert open_pages(client, "alice") == [522]
    assert client.get(f"/api/claims/{cid}", headers=as_("alice")).status_code == 200
    assert save(client, cid, region(522, 1), "Գա").status_code == 200
    with pool.connection() as c:
        c.execute(
            "INSERT INTO claim (book, page, pass, contributor, lease_until) "
            "SELECT 'tonatsoyts', 522, 'B', id, now() + interval '1 day' FROM contributor "
            "WHERE uid = 'bob'"
        )
    assert open_pages(client, "alice") == []


# ---------------------------------------------------------------------------- the seed


def test_dev_groups_and_a_dev_seed_are_labeled_and_need_dev_sign_in(
    pool, seeded, monkeypatch, tmp_path: Path
) -> None:
    from labeler_app.seed import build

    monkeypatch.delenv("LABELER_AUTH", raising=False)
    with pytest.raises(SystemExit):
        build.dev_groups({"argon": {}})
    with pool.connection() as c, pytest.raises(cli.SeedError, match="LABELER_AUTH=dev"):
        cli.load(c, tmp_path, cli.Seed.dev())
    monkeypatch.setenv("LABELER_AUTH", "dev")
    with pool.connection() as c:
        cli.load(c, tmp_path, cli.Seed.dev())  # an empty bundle: records the seed
        assert claims.config(c)["seed"] == "dev"
        with pytest.raises(cli.SeedError, match="loaded with seed"):
            cli.load(c, tmp_path, cli.Seed("other", "abc"))
    with pytest.raises(RuntimeError, match="LABELER_AUTH=dev"):
        create_app(Settings(database_url="unused"), pool=pool)


def test_the_bundle_takes_its_groups_from_the_freeze(pool, tmp_path: Path, monkeypatch) -> None:
    """A frozen book-wide run (a signals-trio page in a local bucket, and its freeze):
    the bundle's groups are the frozen ones, and load draws u from the freeze's seed."""
    from dev.line_review import layout
    from dev.ocr_eval import bookwide
    from dev.ocr_eval.outputs import LocalBucket, Outputs
    from labeler_app.seed import build

    out = Outputs(
        LocalBucket(tmp_path / "bucket"),
        tmp_path / "data",
        tmp_path / "cache",
        commit=lambda: ("c0ffee", False),
        worktree=lambda: False,
    )
    regions = [r for _, r in layout.lines(522)]
    groups = {r: "consensus" if i % 2 else "flagged" for i, r in enumerate(regions)}
    rec = out.publish(
        layout=layout.LAYOUT_ID,
        engine=bookwide.SIGNALS,
        settings={"t": 1},
        page=522,
        lines={r: "Ա" for r in regions},
        extras={r: {"group": g} for r, g in groups.items()},
    )
    seed = "f" * 64
    manifest = out.manifest_path.read_text(encoding="utf-8")
    freeze = {
        "manifest": {
            "records": len(manifest.splitlines()) - 1,
            "sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        },
        "signals": {"files": {"522": {"path": rec.path, "sha256": rec.sha256}}},
        "seed_sha256": hashlib.sha256(seed.encode()).hexdigest(),
    }
    path = bookwide.freeze_path(out)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(freeze))
    frozen = build.frozen_groups(out)
    assert frozen.header["from"] == "freeze"
    build.write_bundle(tmp_path / "b", [522], {"argon": {r: "Ա" for r in regions}}, frozen)
    lines = [json.loads(s) for s in (tmp_path / "b" / "page_522.jsonl").read_text().splitlines()]
    assert {ln["region"]: ln["group"] for ln in lines[1:]} == groups
    seed_file = tmp_path / "seed.json"
    seed_file.write_text(json.dumps({"format": SEED_FORMAT, "layout": "review-2026", "seed": seed}))
    with pool.connection() as c, pytest.raises(cli.SeedError, match="another audit seed"):
        cli.load(c, tmp_path / "b", cli.Seed("0" * 64, "0" * 64))
    with pool.connection() as c:
        assert cli.load(c, tmp_path / "b", cli.Seed.from_file(seed_file))["added"] == 1
        rows = c.execute("SELECT region, grp, u_audit, u_blank FROM region").fetchall()
    for r in rows:
        assert r["grp"] == groups[r["region"]]
        assert r["u_blank"] == audit_u(seed, BLANK, r["region"])
        assert r["u_audit"] == (
            audit_u(seed, CONSENSUS_AUDIT, r["region"]) if r["grp"] == "consensus" else None
        )


def test_a_page_with_nothing_to_check_isnt_served(client, pool) -> None:
    with pool.connection() as c:  # p522: one consensus line, not an audit line
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.5 WHERE page = 522")
    assert client.post("/api/claims", json={"page": 522}, headers=as_("alice")).status_code == 409
    served = set()
    for who in ("alice", "bob", "carol"):
        r = client.post("/api/claims", json={}, headers=as_(who))
        if r.status_code == 200:
            served.add(r.json()["page"]["page"])
    assert served == {520, 521}
