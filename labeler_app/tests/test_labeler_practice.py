"""Practice pages and trust (docs/phase_12_hosted_labeler.md, "Contributors" and
"Practice pages"; maintainer, 2026-12-07): loading the keys, the practice flow with its
feedback and plants, passing, a retry and the block, trust and its gate on real work,
practice pages out of the queue and the bound, and the schema applied over a database
that already holds work."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

import psycopg
import pytest
from grabar_shared import practice as shared_practice
from grabar_shared.text import fold, normalize
from labeler_fixtures import agree, as_, region

from labeler import adjudicate, admin, claims, cli, db, practice
from labeler.bundle import SeedError
from labeler.errors import Conflict, NotFound

PAGE = 530
# (prefill, the trio's readings or None for the prefill alone, the key)
LINES = [
    ("Չորս տէր։", None, "Չորս տէր։"),
    ("բձ. Օրհնեալ ես տէր։", None, "բձ. Օրհնեալ ես տէր։"),
    ("Զգեստ գեղեցիկ։", None, "Զգեստ գեղեցիկ։"),
    (
        "Աստուաժ մեր։",
        ("Աստուաժ մեր։", "Աստուած մեր։", "Աստուաժ մեր։"),
        "Աստուած մեր։",
    ),
    ("Եւ ասէ զայս։", None, "Եւ ասաց զայս։"),
]
REGS = [region(PAGE, n) for n in range(1, len(LINES) + 1)]
KEYS = dict(zip(REGS, (k for _, _, k in LINES)))


def put(client, aid: int, reg: str, who: str = "dora", **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.put(f"/api/practice/{aid}/lines/{reg}", headers=as_(who), json=body)


def key_files(
    root: Path,
    *,
    verdicts: dict | None = None,
    records: dict | None = None,
    worn: list[dict] | None = None,
) -> Path:
    """The private transcriptions with practice/page_530.json and its verify file
    (``grabar_shared.practice``), every line ``agree`` unless ``verdicts`` says otherwise,
    and with ``worn`` a worn file of those records."""
    folder = root / "priv" / "transcriptions" / "practice"
    folder.mkdir(parents=True, exist_ok=True)
    recs = {
        reg: {"text": k, "status": "done", "prefill": None, "typed_as": f"p{PAGE}.{n:03d}"}
        for n, (reg, k) in enumerate(KEYS.items(), 1)
    }
    recs.update(records or {})
    (folder / f"page_{PAGE}.json").write_text(json.dumps(recs, ensure_ascii=False))
    verdict = {reg: "agree" for reg in REGS} | (verdicts or {})
    rows = [shared_practice.header(PAGE)] + [
        {
            "region": reg,
            "key_sha256": shared_practice.key_version(recs[reg]["text"]),
            "verdict": verdict[reg],
            "note": "" if verdict[reg] == "agree" else "the print differs",
            "at": "2026-12-07T00:00:00+00:00",
        }
        for reg in REGS
    ]
    (folder / f"verify_{PAGE}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    )
    if worn is not None:
        (folder / f"worn_{PAGE}.jsonl").write_text(
            "".join(
                json.dumps(r, ensure_ascii=False) + "\n"
                for r in [shared_practice.worn_header(PAGE), *worn]
            )
        )
    return folder.parent


def worn_rec(reg: str, at: int, intended: str, looks_like: str, text: str | None = None) -> dict:
    """A worn record on ``reg``'s key (or ``text``) at offset ``at``."""
    return {
        "region": reg,
        "key_sha256": shared_practice.key_version(text or KEYS[reg]),
        "at": at,
        "intended": intended,
        "looks_like": looks_like,
        "note": "",
        "at_time": "2026-12-08T00:00:00+00:00",
    }


@pytest.fixture
def practice_page(pool, seeded: Path) -> Path:
    """Page 530 loaded as the practice page, with its keys; no blank lines; ``dora``, a
    new contributor (in practice), and ``andy``, an admin."""
    with pool.connection() as c:
        c.execute(
            "INSERT INTO page (page, page_number, layout, width, height, image) "
            "VALUES (%s, '526', 'review-2026', 100, 100, %s)",
            (PAGE, f"page_{PAGE}/render.png"),
        )
        for n, (pre, trio, _) in enumerate(LINES, 1):
            box = [[0, 10 * n], [100, 10 * n], [100, 10 * n + 9], [0, 10 * n + 9]]
            readings = (
                {}
                if trio is None
                else {"trio": {r: fold(t) for r, t in zip(("argon", "opus", "gpt"), trio)}}
            )
            c.execute(
                "INSERT INTO region (region, page, line_id, ord, boundary, bbox, "
                "prefill_engine, prefill_raw, prefill, grp, readings) VALUES "
                "(%s, %s, %s, %s, %s, %s, 'argon', %s, %s, 'consensus', %s)",
                (
                    REGS[n - 1],
                    PAGE,
                    f"p{PAGE}.{n:03d}",
                    n,
                    json.dumps(box),
                    json.dumps([0, 10 * n, 100, 10 * n + 9]),
                    pre,
                    fold(pre),
                    json.dumps(readings),
                ),
            )
        c.execute("UPDATE config SET value = '0' WHERE key = 'blank_rate'")
        cli.add_contributor(c, "dora", "Dora")
        cli.add_contributor(c, "andy", "Andy", role="admin")
        agree(c, "dora")
        agree(c, "andy")
        c.execute("UPDATE contributor SET trust = 'trained' WHERE uid = 'andy'")
        (seeded / f"page_{PAGE}").mkdir()
        (seeded / f"page_{PAGE}" / "render.png").write_bytes(b"\x89PNG fake")
        root = key_files(seeded)
        assert cli.load_practice(c, root, [PAGE]) == {"pages": 1, "keys": len(LINES)}
    return root


def start(client, who: str = "dora") -> dict:
    r = client.post("/api/practice", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def plants_of(pool, aid: int) -> dict[str, dict]:
    with pool.connection() as c:
        return {
            r["region"]: r
            for r in c.execute("SELECT * FROM practice_plant WHERE attempt = %s", (aid,))
        }


def contributor(pool, uid: str) -> dict:
    with pool.connection() as c:
        return c.execute("SELECT * FROM contributor WHERE uid = %s", (uid,)).fetchone()


def all_right(client, aid: int, who: str = "dora") -> list[dict]:
    return [put(client, aid, reg, who, text=KEYS[reg], seconds=1.0).json() for reg in REGS]


# ------------------------------------------------------------------ loading the keys


def test_load_practice_refuses_a_page_not_wholly_verified(
    pool, practice_page: Path, seeded
) -> None:
    cases = [
        ({"verdicts": {REGS[1]: "key-wrong"}}, "p530.002: not verified (key-wrong)"),
        (
            {"records": {REGS[2]: {"text": "x", "status": "done", "prefill": {"engine": "argon"}}}},
            "p530.003: key not typed blank",
        ),
        (
            {"records": {REGS[0]: {"text": "Չորս", "status": "illegible", "prefill": None}}},
            "p530.001: key saved 'illegible'",
        ),
        (
            {"records": {REGS[4]: {"text": "Եւ ասաց+", "status": "done", "prefill": None}}},
            "p530.005: key has a character outside the allowlist",
        ),
    ]
    for kw, why in cases:
        root = key_files(seeded / "case", **kw)
        with pool.connection() as c, pytest.raises(SeedError, match=re.escape(why)):
            cli.load_practice(c, root, [PAGE])
    # verified for another text: the key changed after its check
    root = key_files(seeded / "changed")
    recs = json.loads((root / "practice" / f"page_{PAGE}.json").read_text())
    recs[REGS[0]]["text"] = "Չորս տէրն։"
    (root / "practice" / f"page_{PAGE}.json").write_text(json.dumps(recs, ensure_ascii=False))
    with (
        pool.connection() as c,
        pytest.raises(SeedError, match=re.escape("p530.001: not verified (stale)")),
    ):
        cli.load_practice(c, root, [PAGE])
    # a verify file with a format error is refused whole
    verify = root / "practice" / f"verify_{PAGE}.jsonl"
    verify.write_text(verify.read_text().replace('"agree"', '"yes"', 1))
    with pool.connection() as c, pytest.raises(SeedError, match="verify_530.jsonl: line 2"):
        cli.load_practice(c, root, [PAGE])
    with pool.connection() as c, pytest.raises(SeedError, match="inside this public repo"):
        cli.load_practice(c, Path(__file__).resolve().parents[2] / "data", [PAGE])


def test_load_practice_refuses_a_page_being_labeled(client, pool, practice_page: Path) -> None:
    assert client.post("/api/claims", json={"page": 520}, headers=as_("alice")).status_code == 200
    with pool.connection() as c, pytest.raises(SeedError, match="p520: being labeled in pass A"):
        cli.load_practice(c, practice_page, [520])


def test_the_keys_are_stored_folded_with_their_verification(pool, practice_page) -> None:
    with pool.connection() as c:
        rows = {r["region"]: r for r in c.execute("SELECT * FROM practice_key")}
    assert rows[REGS[1]]["answer"] == fold(KEYS[REGS[1]]) and rows[REGS[1]]["raw"] == KEYS[REGS[1]]
    assert rows[REGS[0]]["verified"]["verdict"] == "agree"
    assert rows[REGS[0]]["verified"]["key_sha256"] == shared_practice.key_version(KEYS[REGS[0]])
    assert rows[REGS[0]]["source"] == f"practice/page_{PAGE}.json"


def test_loading_again_updates_the_keys_and_the_order(pool, practice_page, seeded) -> None:
    changed = "Եւ ասաց նոցա։"
    root = key_files(
        seeded / "again", records={REGS[4]: {"text": changed, "status": "done", "prefill": None}}
    )
    (root / "practice" / "page_531.json").write_text("{}")  # a page with no lines
    (root / "practice" / "verify_531.jsonl").write_text(
        json.dumps(shared_practice.header(531)) + "\n"
    )
    with pool.connection() as c:
        c.execute(
            "INSERT INTO page (page, page_number, layout, width, height, image) "
            "VALUES (531, '527', 'review-2026', 100, 100, 'page_531/render.png')"
        )
        assert cli.load_practice(c, root, [531, PAGE]) == {"pages": 2, "keys": len(LINES)}
        key = c.execute("SELECT * FROM practice_key WHERE region = %s", (REGS[4],)).fetchone()
        order = [r["page"] for r in c.execute("SELECT page FROM practice_page ORDER BY ord")]
        n = c.execute("SELECT count(*) AS n FROM practice_key").fetchone()["n"]
    assert key["raw"] == changed and key["answer"] == fold(changed)
    assert key["verified"]["key_sha256"] == shared_practice.key_version(changed)
    assert order == [531, PAGE] and n == len(LINES)  # p531 has no lines: no keys


def test_load_practice_checks_and_loads_the_poorly_printed_letters(
    pool, practice_page, seeded
) -> None:
    """worn_530.jsonl (maintainer, 2026-12-08): each record must fit its key line, at
    today's text; the places load with the key. No file is no places."""
    with pool.connection() as c:
        assert {r["worn"] for r in c.execute("SELECT worn::text FROM practice_key")} == {"[]"}
    cases = [
        (
            [worn_rec(REGS[4], 8, "զ", "ղ", text="Եւ ասէ զայս։")],
            "p530.005: worn letter at 8: stale",
        ),
        ([worn_rec(REGS[4], 9, "զ", "ղ")], "p530.005: worn letter at 9: the key has ա there"),
        ([{"region": REGS[4]}], "worn_530.jsonl: line 2: missing key_sha256"),
    ]
    for n, (worn, why) in enumerate(cases):
        root = key_files(seeded / f"worn{n}", worn=worn)
        with pool.connection() as c, pytest.raises(SeedError, match=re.escape(why)):
            cli.load_practice(c, root, [PAGE])
    root = key_files(
        seeded / "worn", worn=[worn_rec(REGS[4], 8, "զ", "ղ"), worn_rec(REGS[2], 0, "Զ", "Ջ")]
    )
    with pool.connection() as c:
        assert cli.load_practice(c, root, [PAGE]) == {"pages": 1, "keys": len(LINES)}
        rows = {r["region"]: r["worn"] for r in c.execute("SELECT region, worn FROM practice_key")}
    assert rows[REGS[4]] == [{"at": 8, "intended": "զ", "looks_like": "ղ"}]
    assert rows[REGS[2]] == [{"at": 0, "intended": "Զ", "looks_like": "Ջ"}]
    assert rows[REGS[0]] == []


def test_the_feedback_marks_a_look_alike_typed_at_a_poorly_printed_letter(
    client, pool, practice_page, seeded
) -> None:
    """The key keeps the intended letter (զ in զայս); a save with the look-alike (ղ)
    there gets the difference marked ``worn``, and the line still counts as wrong
    (maintainer, 2026-12-08). Another letter there, or the look-alike elsewhere, isn't."""
    root = key_files(seeded / "worn", worn=[worn_rec(REGS[4], 8, "զ", "ղ")])
    with pool.connection() as c:
        cli.load_practice(c, root, [PAGE])
    aid = start(client)["attempt"]["id"]
    got = put(client, aid, REGS[4], text="Եւ ասաց ղայս։").json()["feedback"]
    assert not got["correct"]
    assert got["diffs"] == [
        {
            "saved": [8, 9],
            "key": [8, 9],
            "words": [3, 3],
            "worn": {"intended": "զ", "looks_like": "ղ"},
        }
    ]
    again = put(client, aid, REGS[4], text="Եւ ասաց դայս։").json()["feedback"]
    assert [d["worn"] for d in again["diffs"]] == [None]
    pkg = client.get(f"/api/practice/{aid}", headers=as_("dora")).json()
    line = next(x for x in pkg["lines"] if x["region"] == REGS[4])
    assert line["saved"]["feedback"]["diffs"][0]["worn"] is None  # the latest save's
    for reg in REGS[:4]:
        put(client, aid, reg, text=KEYS[reg])
    assert (
        client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()["attempt"]["state"]
        == "failed"
    )


def test_worn_marks_only_the_look_alike_at_its_place() -> None:
    key = "Տէր մեր սրբոյն:"  # made up: մ at 4 is printed so it looks like ն
    places = [{"at": 4, "intended": "մ", "looks_like": "ն"}]

    def marks(saved: str, places: list[dict] = places) -> list:
        return [
            d["worn"] for d in practice.worn(practice.differences(saved, key), saved, key, places)
        ]

    hit = {"intended": "մ", "looks_like": "ն"}
    assert marks("Տէր ներ սրբոյն:") == [hit]
    assert marks("Տէր դեր սրբոյն:") == [None]  # another letter: a plain difference
    assert marks("Տէր մեր սրբյն:") == [None]  # a difference elsewhere
    assert marks("Տէր ներ սրբյն:") == [hit, None]
    assert marks("Տէր եր սրբոյն:") == [None]  # the letter left out
    # a place today's rules have moved (the key no longer has its letter there) is skipped
    assert marks("Տէր ներ սրբոյն:", [{"at": 4, "intended": "դ", "looks_like": "ն"}]) == [None]


# ------------------------------------------------------------------ the queue and the gate


def test_a_practice_page_is_never_served_for_review(client, pool, practice_page) -> None:
    r = client.post("/api/claims", json={"page": PAGE}, headers=as_("alice"))
    assert r.status_code == 409 and "practice page" in r.json()["detail"]
    with pool.connection() as c:  # make it the first page the queue would serve
        c.execute("UPDATE page SET priority = 100 WHERE page = %s", (PAGE,))
    assert client.post("/api/claims", json={}, headers=as_("alice")).json()["claim"]["page"] != PAGE
    progress = client.get("/api/progress", headers=as_("alice")).json()
    assert progress["book"]["pages"] == 3  # 520–522: the practice page has no package


def test_the_gate_holds_on_reports_and_picks(client, practice_page) -> None:
    """Reports and adjudication picks are real work too: refused before the contributor
    is trained, whatever the claim or lease named."""
    body = {"region": region(520, 2), "text": "Ս․ Ղուկ․ Բ․ 9․"}
    r = client.post("/api/claims/1/reports", json=body, headers=as_("dora"))
    assert r.status_code == 403 and "practice" in r.json()["detail"]
    body = {"client_id": str(uuid.uuid4()), "key": "a", "seconds": 1}
    r = client.post("/api/pick/1", json=body, headers=as_("dora"))
    assert r.status_code == 403 and "practice" in r.json()["detail"]


def _done_then_keyed(client, pool) -> None:
    """p520 done in pass A, with a change on its audit line R1 and a report on R2; then
    made a practice page, keyed (a page reviewed before it was chosen for practice)."""
    from test_labeler_d2 import AGREED, R1, R2, set_config

    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (AGREED, R1))
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    set_config(pool, plant_rate=0.0, plant_rate_single=0.0)
    cid = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    cid = cid["claim"]["id"]
    report = {"region": R2, "text": "Ս․ Ղուկ․ Բ․ 9․"}
    r = client.post(f"/api/claims/{cid}/reports", json=report, headers=as_("alice"))
    assert r.status_code == 200, r.text
    body = {"client_id": str(uuid.uuid4()), "text": "Չորս Տէր։"}
    r = client.put(f"/api/claims/{cid}/lines/{R1}", json=body, headers=as_("alice"))
    assert r.json()["claim_state"] == "done"
    with pool.connection() as c:
        assert {i["region"] for i in adjudicate.items(c)} == {R1, R2}
        assert client.get("/api/progress", headers=as_("alice")).json()["book"]["pages_done"] == 1
        c.execute("INSERT INTO practice_page (page, ord) VALUES (520, 1)")
        for reg in (R1, R2):
            c.execute(
                "INSERT INTO practice_key (region, page, answer, raw, source, verified) "
                "VALUES (%s, 520, 'x', 'x', 'practice/page_520.json', '{}')",
                (reg,),
            )


def test_adjudication_skips_keyed_lines(client, pool, practice_page) -> None:
    """A keyed line's final text is its key: neither an audit change nor a report on it is
    an item to decide."""
    _done_then_keyed(client, pool)
    with pool.connection() as c:
        assert adjudicate.items(c) == []


def test_practice_pages_are_listed_as_practice_and_out_of_the_books_count(
    client, pool, practice_page
) -> None:
    def states() -> dict[int, str]:
        pages = client.get("/api/pages", headers=as_("alice")).json()
        return {p["page"]: p["state"] for p in pages}

    assert states()[PAGE] == "practice" and states()[521] == "free"  # never "free": a 409
    _done_then_keyed(client, pool)
    assert states()[520] == "practice"
    assert client.get("/api/progress", headers=as_("alice")).json()["book"]["pages_done"] == 0


def test_a_new_contributor_practises_first(client, practice_page) -> None:
    me = client.get("/api/me", headers=as_("dora")).json()
    assert me["trust"] == "practice"
    assert me["practice"]["state"] == "todo" and me["practice"]["next"] == PAGE
    for r in (
        client.post("/api/claims", json={}, headers=as_("dora")),
        client.get("/api/pick/next", headers=as_("dora")),
    ):
        assert r.status_code == 403 and "practice" in r.json()["detail"]
    # an admin is never gated, and never practises
    assert client.post("/api/claims", json={}, headers=as_("andy")).status_code == 200
    assert client.get("/api/me", headers=as_("andy")).json()["practice"] is None
    assert client.post("/api/practice", headers=as_("andy")).status_code == 403


# ------------------------------------------------------------------ an attempt


def test_a_practice_page_shows_every_line_with_three_plants_of_distinct_types(
    client, pool, practice_page
) -> None:
    pkg = start(client)
    assert all(x["in_package"] and x["options"] for x in pkg["lines"])
    assert [x["region"] for x in pkg["lines"]] == REGS
    plants_ = plants_of(pool, pkg["attempt"]["id"])
    assert len(plants_) == practice.PLANTS == len({p["type"] for p in plants_.values()})
    # each plant sits where the options and the key agree: undoing it gives the key there
    for reg, p in plants_.items():
        line = next(x for x in pkg["lines"] if x["region"] == reg)
        for o in line["options"]:
            pos = p["at"][o["key"]]
            assert o["text"][pos : pos + len(p["planted"])] == p["planted"]
    # the key of a line no option gives is nowhere in the package before it is saved
    assert normalize(KEYS[REGS[4]]) not in json.dumps(pkg, ensure_ascii=False)
    # reopening returns the same attempt
    assert start(client)["attempt"]["id"] == pkg["attempt"]["id"]


def test_every_line_right_passes_and_makes_the_contributor_trained(
    client, pool, practice_page
) -> None:
    aid = start(client)["attempt"]["id"]
    planted = plants_of(pool, aid)
    answers = all_right(client, aid)
    for a in answers:
        f = a["feedback"]
        assert a["judged"] and f["correct"] and f["first_correct"]
        assert f["key"] == normalize(KEYS[a["region"]])
        assert (f["plant"] is not None) == (a["region"] in planted)
        if f["plant"]:
            assert f["plant"]["found"] is True and f["plant"]["note"]
    assert answers[-1]["attempt"]["state"] == "passed"
    assert contributor(pool, "dora")["trust"] == "trained"
    result = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert result["right"] == result["lines"] == len(LINES) and result["trust"] == "trained"
    assert client.post("/api/claims", json={}, headers=as_("dora")).status_code == 200
    with pool.connection() as c:
        change = c.execute("SELECT * FROM trust_change ORDER BY id DESC LIMIT 1").fetchone()
    assert (change["trust"], change["source"]) == ("trained", "practice")


def test_only_the_first_save_of_a_line_is_judged(client, pool, practice_page) -> None:
    aid = start(client)["attempt"]["id"]
    wrong = put(client, aid, REGS[4], text="Եւ ասէ զայս։").json()
    assert wrong["judged"] and not wrong["feedback"]["correct"]
    assert wrong["feedback"]["key"] == normalize(KEYS[REGS[4]])  # shown after the save
    # where the key differs from the save: է where the key has աց, in word 2 (ասէ)
    assert wrong["feedback"]["diffs"] == [
        {"saved": [5, 6], "key": [5, 7], "words": [2, 2], "worn": None}
    ]
    again = put(client, aid, REGS[4], text=KEYS[REGS[4]]).json()
    assert not again["judged"] and again["feedback"]["correct"]
    assert again["feedback"]["first_correct"] is False
    for reg in REGS[:4]:
        put(client, aid, reg, text=KEYS[reg])
    assert (
        client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()["attempt"]["state"]
        == "failed"
    )
    assert contributor(pool, "dora")["trust"] == "practice"
    # an ended attempt takes no more saves
    assert put(client, aid, REGS[0], text=KEYS[REGS[0]]).status_code == 409


def _diffs(saved: str, key: str) -> list[tuple[str, str, list[int]]]:
    """practice.differences as (the save's run, the key's run, words)."""
    return [
        (saved[slice(*d["saved"])], key[slice(*d["key"])], d["words"])
        for d in practice.differences(saved, key)
    ]


def test_differences_name_a_substitution_a_letter_left_out_and_one_extra() -> None:
    """Every place a save differs from the key, each with its span on both sides; a gap
    (an empty span) where a run is missing from one side (maintainer, 2026-12-08)."""
    key = "Տէր մեր սրբոյն:"
    assert practice.differences(key, key) == []
    # substitution: both sides marked, one letter each
    assert practice.differences("Տէր ներ սրբոյն:", key) == [
        {"saved": [4, 5], "key": [4, 5], "words": [2, 2]}
    ]
    # a letter left out: a gap in the save at its place, the letter in the key
    assert practice.differences("Տէր մեր սրբյն:", key) == [
        {"saved": [11, 11], "key": [11, 12], "words": [3, 3]}
    ]
    # a letter extra: marked in the save, a gap in the key
    assert practice.differences("Տէրա մեր սրբոյն:", key) == [
        {"saved": [3, 4], "key": [3, 3], "words": [1, 1]}
    ]
    # an extra letter at a word's start counts in that word, at its end in the word before
    assert _diffs("Տէր ամեր սրբոյն:", key) == [("ա", "", [2, 2])]
    # a space left out: in the word before it
    assert _diffs("Տէրմեր սրբոյն:", key) == [("", " ", [1, 1])]


def test_differences_list_a_substitution_and_a_dropped_letter() -> None:
    """A made-up line with a substitution in word 2 and a letter left out of word 3.
    Both show: the ե/է on both sides, and a gap where ո was left out, never on a letter
    beside it (the spans marked before marked the letters either side of a gap)."""
    key = "ամէն տէր սրբոյն։ երգ"
    saved = "ամէն տեր սրբյն։ երգ"
    assert _diffs(saved, key) == [("ե", "է", [2, 2]), ("", "ո", [3, 3])]
    for d in practice.differences(saved, key):
        a, b = d["saved"]
        assert a == b or saved[a:b] != key[slice(*d["key"])]  # nothing marked matches


def test_a_missed_plant_fails_the_page_and_counts_in_the_alert_window(
    client, pool, practice_page
) -> None:
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    planted = plants_of(pool, aid)
    for line in pkg["lines"]:
        if line["region"] in planted:  # keep the plant: pick an option as shown
            r = put(client, aid, line["region"], key=line["options"][0]["key"]).json()
            assert r["feedback"]["plant"]["found"] is False
        else:
            put(client, aid, line["region"], text=KEYS[line["region"]])
    with pool.connection() as c:
        assert claims.recent_plants(c, contributor(pool, "dora")["id"]).count(False) == 3
        kinds = [a["kind"] for a in c.execute("SELECT kind FROM alert ORDER BY id")]
    assert "plant misses" in kinds
    st = client.get("/api/me", headers=as_("dora")).json()["practice"]
    assert st["state"] == "todo" and st["pages"][0]["failed"] == 1


def test_practice_plants_count_in_the_admin_stats_and_history(client, pool, practice_page) -> None:
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    planted = plants_of(pool, aid)
    missed = next(iter(planted))
    for line in pkg["lines"]:
        if line["region"] == missed:  # keep one plant
            put(client, aid, line["region"], key=line["options"][0]["key"])
        else:
            put(client, aid, line["region"], text=KEYS[line["region"]])
    dora = contributor(pool, "dora")["id"]
    with pool.connection() as c:
        me = next(p for p in admin.contributors(c, []) if p["id"] == dora)
        window = admin.recent_windows(c)[dora]
        history = [h for h in admin.plant_history(c) if h["contributor"] == dora]
    assert me["plants"] | {"c": None} == {
        "scored": 3,
        "caught": 2,
        "missed": 1,
        "not_checked": 0,
        "c": None,
    }
    assert me["recent"]["plants"] == 3 and me["recent"]["misses"] == 1
    assert sorted(window) == [False, True, True]
    assert len(history) == 3
    assert {(h["source"], h["attempt"], h["claim"], h["pass"], h["stratum"]) for h in history} == {
        ("practice", aid, None, None, None)
    }
    assert {h["page"] for h in history} == {PAGE}
    assert sum(h["found"] is False for h in history) == 1


def test_a_retry_moves_the_plants_and_a_second_fail_blocks_and_alerts(
    client, pool, practice_page
) -> None:
    first = start(client)["attempt"]["id"]
    put(client, first, REGS[4], text="Եւ ասէ զայս։")  # wrong
    for reg in REGS[:4]:
        put(client, first, reg, text=KEYS[reg])
    second = start(client)["attempt"]
    assert second["try"] == 2
    fresh = set(REGS) - set(plants_of(pool, first))
    assert fresh <= set(plants_of(pool, second["id"]))  # the lines that had none first
    put(client, second["id"], REGS[4], text="Եւ ասէ զայս։")  # wrong again
    for reg in REGS[:4]:
        put(client, second["id"], reg, text=KEYS[reg])
    st = client.get("/api/me", headers=as_("dora")).json()["practice"]
    assert st["state"] == "blocked"
    r = client.post("/api/practice", headers=as_("dora"))
    assert r.status_code == 403 and "maintainer will be in touch" in r.json()["detail"]
    with pool.connection() as c:
        alert = c.execute("SELECT * FROM alert WHERE kind = 'practice failed twice'").fetchone()
    assert alert["page"] == PAGE and alert["detail"]["lines_wrong"] == 1
    # the maintainer sends them back to practice: the tries start afresh
    with pool.connection() as c:
        practice.set_trust(c, contributor(pool, "dora")["id"], "practice", "cli", note="talked")
    assert client.get("/api/me", headers=as_("dora")).json()["practice"]["state"] == "todo"
    assert start(client)["attempt"]["try"] == 1


def test_a_save_is_refused_on_someone_elses_practice(client, practice_page) -> None:
    aid = start(client)["attempt"]["id"]
    assert put(client, aid, REGS[0], who="alice", text="x").status_code == 403
    assert client.get(f"/api/practice/{aid}", headers=as_("alice")).status_code == 403
    assert client.get(f"/api/practice/{aid}/image", headers=as_("dora")).status_code == 200


def test_a_retried_save_returns_the_first_answer(client, practice_page) -> None:
    aid = start(client)["attempt"]["id"]
    body = {"client_id": str(uuid.uuid4()), "text": KEYS[REGS[0]]}
    a = client.put(f"/api/practice/{aid}/lines/{REGS[0]}", headers=as_("dora"), json=body)
    b = client.put(f"/api/practice/{aid}/lines/{REGS[0]}", headers=as_("dora"), json=body)
    assert a.json() == b.json() and b.json()["judged"]


# ------------------------------------------------------------------ trust


def test_the_maintainer_pauses_and_trains(
    client, pool, practice_page, pg_url, monkeypatch, capsys
) -> None:
    cid = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()["claim"]["id"]
    alice = contributor(pool, "alice")["id"]
    report = client.get(f"/api/admin/contributors/{alice}/practice", headers=as_("andy")).json()
    assert report["claim"] == {"id": cid, "page": 520, "page_number": "516"}  # what a pause releases
    r = client.post(
        f"/api/admin/contributors/{alice}/trust", headers=as_("alice"), json={"trust": "paused"}
    )
    assert r.status_code == 403  # admins only
    r = client.post(
        f"/api/admin/contributors/{alice}/trust",
        headers=as_("andy"),
        json={"trust": "paused", "note": "a break"},
    )
    assert r.status_code == 200 and r.json()["trust"] == "paused"
    with pool.connection() as c:
        held = c.execute("SELECT state, releases FROM claim WHERE id = %s", (cid,)).fetchone()
        change = c.execute("SELECT * FROM trust_change ORDER BY id DESC LIMIT 1").fetchone()
    assert held == {"state": "released", "releases": 0}  # not a Can't Finish
    assert (change["source"], change["admin"], change["note"]) == (
        "admin",
        contributor(pool, "andy")["id"],
        "a break",
    )
    r = client.post("/api/claims", json={}, headers=as_("alice"))
    assert r.status_code == 403 and "paused" in r.json()["detail"]
    assert (
        client.post(
            f"/api/admin/contributors/{alice}/trust", headers=as_("andy"), json={"trust": "boss"}
        ).status_code
        == 422
    )
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["trust", "alice", "trained", "--note", "back"])
    assert "is now trained" in capsys.readouterr().out
    assert client.post("/api/claims", json={}, headers=as_("alice")).status_code == 200
    report = client.get(f"/api/admin/contributors/{alice}/practice", headers=as_("andy")).json()
    assert [c["trust"] for c in report["changes"]] == ["paused", "trained"]
    assert report["claim"]["id"] != cid  # the paused claim was released; the new one is held


def test_a_trust_change_stops_an_open_practice_page(client, pool, practice_page) -> None:
    aid = start(client)["attempt"]["id"]
    with pool.connection() as c:
        practice.set_trust(c, contributor(pool, "dora")["id"], "trained", "cli")
        state = c.execute("SELECT state FROM practice_attempt WHERE id = %s", (aid,)).fetchone()
    assert state["state"] == "stopped"


# ------------------------------------------------------------------ a retired line, and removal


def test_a_line_retired_mid_attempt_drops_out_and_the_attempt_still_ends(
    client, pool, practice_page
) -> None:
    """A bad-crop fix retiring a practice line while an attempt is open: the line (and a
    plant on it) no longer counts, a save on it is refused, and the attempt ends once
    every remaining line has a first save, here on the next POST /api/practice."""
    aid = start(client)["attempt"]["id"]
    gone, succ = REGS[-1], region(PAGE, 99)  # its successor: live, with no key
    for reg in REGS[:-1]:
        assert put(client, aid, reg, text=KEYS[reg]).json()["attempt"]["state"] == "active"
    with pool.connection() as c:
        c.execute(
            "INSERT INTO region (region, page, line_id, ord, boundary, bbox, prefill_engine, "
            "prefill_raw, prefill, grp, readings) SELECT %s, page, line_id || 'b', ord, "
            "boundary, bbox, prefill_engine, prefill_raw, prefill, grp, '{}' FROM region "
            "WHERE region = %s",
            (succ, gone),
        )
        claims.retire_region(c, gone, succ)
    r = put(client, aid, gone, text=KEYS[gone])
    assert r.status_code == 409 and "replaced" in r.json()["detail"]
    pkg = start(client)  # the screen's reopen ends it: nothing is left to save
    assert pkg["attempt"] == {"id": aid, "page": PAGE, "try": 1, "state": "passed"}
    assert [x["region"] for x in pkg["lines"] if x["in_package"]] == REGS[:-1]
    assert contributor(pool, "dora")["trust"] == "trained"
    result = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert result["right"] == result["lines"] == len(LINES) - 1
    assert all(p["line_id"] != f"p{PAGE}.{len(LINES):03d}" for p in result["plants"])


def test_a_line_retired_after_the_attempt_ended_still_counts_in_its_result(
    client, pool, practice_page
) -> None:
    """The result reads the lines as they stood when the attempt ended (_COUNTED_AT): a
    wrong first save fails the page 4 of 5, and retiring that line afterwards changes
    neither the count nor the outcome, which agree with the admin report."""
    aid = start(client)["attempt"]["id"]
    wrong = REGS[0]
    put(client, aid, wrong, text="Չորս տէր")  # the key ends in ։
    for reg in REGS[1:]:
        put(client, aid, reg, text=KEYS[reg])
    before = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert before["attempt"]["state"] == "failed"
    assert (before["right"], before["lines"]) == (len(LINES) - 1, len(LINES))
    with pool.connection() as c:
        claims.retire_region(c, wrong)
    after = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert after == before
    dora = contributor(pool, "dora")["id"]
    report = client.get(f"/api/admin/contributors/{dora}/practice", headers=as_("andy")).json()
    lines = next(a for a in report["attempts"] if a["id"] == aid)["lines"]
    assert len(lines) == after["lines"]
    assert sum(1 for x in lines if x["correct"]) == after["right"]
    assert next(a for a in report["attempts"] if a["id"] == aid)["state"] == "failed"


def test_a_line_retired_before_its_save_ends_the_attempt_on_the_last_save(
    client, pool, practice_page
) -> None:
    aid = start(client)["attempt"]["id"]
    with pool.connection() as c:
        claims.retire_region(c, REGS[0])
    answers = [put(client, aid, reg, text=KEYS[reg]).json() for reg in REGS[1:]]
    assert [a["attempt"]["state"] for a in answers] == ["active"] * 3 + ["passed"]


def _second_practice_page(pool) -> None:
    """p522 (one line) loaded after PAGE as a second practice page, keyed."""
    with pool.connection() as c:
        c.execute("INSERT INTO practice_page (page, ord) VALUES (522, 1)")
        c.execute(
            "INSERT INTO practice_key (region, page, answer, raw, source, verified) "
            "VALUES (%s, 522, 'Գ', 'Գ', 'practice/page_522.json', '{}')",
            (region(522, 1),),
        )


def test_removing_an_untried_practice_page_returns_it_to_the_review(
    client, pool, practice_page, pg_url, monkeypatch, capsys
) -> None:
    def states() -> dict[int, str]:
        pages = client.get("/api/pages", headers=as_("alice")).json()
        return {p["page"]: p["state"] for p in pages}

    assert states()[PAGE] == "practice"
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["remove-practice", str(PAGE)])
    assert json.loads(capsys.readouterr().out) == {"page": PAGE, "keys": len(LINES), "trained": []}
    assert states()[PAGE] == "free"
    with pool.connection() as c:
        assert practice.pages(c) == []
        assert c.execute("SELECT count(*) AS n FROM practice_key").fetchone()["n"] == 0
    # no practice pages left: dora waits, as before any were loaded
    assert client.get("/api/me", headers=as_("dora")).json()["practice"]["state"] == "none"
    with pool.connection() as c, pytest.raises(NotFound):
        practice.remove(c, PAGE)  # not a practice page any more


def test_a_practice_page_anyone_has_tried_is_not_removed(client, pool, practice_page) -> None:
    aid = start(client)["attempt"]["id"]
    with pool.connection() as c:
        c.execute("UPDATE practice_attempt SET state = 'stopped' WHERE id = %s", (aid,))
    with pool.connection() as c, pytest.raises(Conflict, match="1 attempt.*history"):
        practice.remove(c, PAGE)
    with pool.connection() as c:
        assert practice.pages(c) == [PAGE]
        assert c.execute("SELECT count(*) AS n FROM practice_key").fetchone()["n"] == len(LINES)


def test_removing_the_last_page_left_trains_whoever_passed_the_rest(
    client, pool, practice_page
) -> None:
    """dora passed PAGE and has p522 still to do; carol, in practice, has tried nothing.
    Removing p522 leaves dora with every page passed: she is trained, never stuck on a
    "passed" she can't leave. carol still has PAGE to do."""
    _second_practice_page(pool)
    with pool.connection() as c:
        c.execute("UPDATE contributor SET trust = 'practice' WHERE uid = 'carol'")
    aid = start(client)["attempt"]["id"]
    assert all_right(client, aid)[-1]["attempt"]["state"] == "passed"
    me = client.get("/api/me", headers=as_("dora")).json()
    assert me["trust"] == "practice" and me["practice"]["next"] == 522
    with pool.connection() as c:
        out = practice.remove(c, 522)
    dora = contributor(pool, "dora")
    assert out == {"page": 522, "keys": 1, "trained": [dora["id"]]}
    assert dora["trust"] == "trained"
    assert contributor(pool, "carol")["trust"] == "practice"
    with pool.connection() as c:
        change = c.execute("SELECT * FROM trust_change ORDER BY id DESC LIMIT 1").fetchone()
    assert (change["trust"], change["source"]) == ("trained", "practice")
    assert "522 removed" in change["note"]
    assert client.post("/api/claims", json={}, headers=as_("dora")).status_code == 200


# ------------------------------------------------------------------ the export and the bound


def test_keys_are_the_final_text_and_leave_the_groups(
    client, pool, practice_page, tmp_path
) -> None:
    from test_labeler_export import plan_file, run

    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
        c.execute("UPDATE region SET grp = 'consensus' WHERE page = 520")
    aid = start(client)["attempt"]["id"]
    all_right(client, aid)
    _, out, private = run(pool, tmp_path)
    rows = [json.loads(x) for x in (out / f"page_{PAGE}.jsonl").read_text().splitlines()[1:]]
    assert {r["region"]: r["final"] for r in rows} == {
        reg: {"text": normalize(k), "status": "resolved"} for reg, k in KEYS.items()
    }
    assert all(r["submissions"] == [] for r in rows)  # practice work is never public
    cert = json.loads((out / "certainty.json").read_text())
    assert cert["practice"] == {"pages": [PAGE], "lines": len(LINES)}
    assert cert["groups"]["consensus"]["lines"] == 3  # page 520's, not the practice page's
    assert cert["book"]["lines"] == 3 + 2 + 1 + len(LINES)
    keys_ = [json.loads(x) for x in (private / "practice_keys.jsonl").read_text().splitlines()[1:]]
    assert {k["region"] for k in keys_} == set(REGS)
    tries = [json.loads(x) for x in (private / "practice.jsonl").read_text().splitlines()[1:]]
    assert tries[0]["state"] == "passed" and len(tries[0]["saves"]) == len(LINES)


def test_the_machine_draft_keeps_practice_lines_as_machine_text(
    pool, practice_page, tmp_path
) -> None:
    from test_labeler_export import plan_file, run

    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
    _, out, _ = run(pool, tmp_path, draft="machine-1")
    rows = [json.loads(x) for x in (out / f"page_{PAGE}.jsonl").read_text().splitlines()[1:]]
    assert {r["final"]["status"] for r in rows} == {"machine"}
    cert = json.loads((out / "certainty.json").read_text())
    assert cert["practice"] == {"pages": [], "lines": 0}
    assert cert["groups"]["consensus"]["lines"] == len(LINES)


# ------------------------------------------------------------------ the schema, applied over work


def test_the_worn_column_reaches_a_practice_key_table_holding_keys(pool, practice_page) -> None:
    """``practice_key.worn`` arrived after the table (maintainer, 2026-12-08): applying the
    schema to a table with keys and no ``worn`` adds it as ``[]`` on every row and changes
    nothing else."""
    cols = "region, page, answer, raw, source, verified, loaded_at"
    with pool.connection() as c:
        c.execute("ALTER TABLE practice_key DROP COLUMN worn")
        before = c.execute(f"SELECT {cols} FROM practice_key ORDER BY region").fetchall()
        db.apply_schema(c)
        after = c.execute(f"SELECT {cols}, worn FROM practice_key ORDER BY region").fetchall()
    assert len(before) == len(LINES)
    assert [{k: v for k, v in r.items() if k != "worn"} for r in after] == before
    assert [r["worn"] for r in after] == [[]] * len(LINES)


def test_the_schema_applies_over_a_database_holding_work(pg_url: str) -> None:
    """The be9e295 schema with a contributor, a page, a claim and a save; then today's
    schema, twice: no existing row changes, the existing contributor is trained, a new one
    starts in practice."""
    old = (Path(__file__).parent / "data" / "schema_be9e295.sql").read_text(encoding="utf-8")
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.execute(old)
        c.execute(
            "INSERT INTO contributor (uid, first_name, role) VALUES ('andy', 'Andy', 'admin')"
        )
        c.execute(
            "INSERT INTO page (page, layout, width, height, image) "
            "VALUES (497, 'review-2026', 1, 1, 'p.png')"
        )
        c.execute(
            "INSERT INTO region (region, page, line_id, ord, boundary, bbox, prefill) "
            "VALUES ('p497/0123456789abcdef', 497, 'p497.001', 1, '[]', '[]', 'Ա')"
        )
        c.execute(
            "INSERT INTO claim (page, pass, contributor, lease_until) "
            "VALUES (497, 'A', 1, now() + interval '1 day')"
        )
        c.execute(
            "INSERT INTO submission (client_id, claim, region, contributor, pass, text, "
            "raw_text, status) VALUES (gen_random_uuid(), 1, 'p497/0123456789abcdef', 1, 'A', "
            "'Ա', 'Ա', 'done')"
        )
        tables = ("contributor", "page", "region", "claim", "submission", "config")
        before = {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in tables}
        db.apply_schema(c)
        db.apply_schema(c)  # idempotent
        after = {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in tables}
        # the one row added: R1's known_rate ("R1 design"), seeded where it is missing
        assert ("known_rate", 0.1) in after["config"]
        after["config"].remove(("known_rate", 0.1))
        assert {t: len(v) for t, v in after.items()} == {t: len(v) for t, v in before.items()}
        for t in tables:
            if t != "contributor":
                assert after[t] == before[t], t
        andy = c.execute("SELECT * FROM contributor WHERE uid = 'andy'").fetchone()
        cols = [d.name for d in c.execute("SELECT * FROM contributor LIMIT 0").description]
        assert dict(zip(cols, andy))["trust"] == "trained"
        assert tuple(andy)[: len(before["contributor"][0])] == tuple(before["contributor"][0])
        c.execute("INSERT INTO contributor (uid, first_name) VALUES ('dora', 'Dora')")
        assert c.execute("SELECT trust FROM contributor WHERE uid = 'dora'").fetchone()[0] == (
            "practice"
        )
