"""Practice pages and trust (docs/phase_12_hosted_labeler.md, "Contributors" and
"Practice pages"; maintainer, 2026-12-07, and the rules of 2026-12-15): loading the keys,
the practice flow with its feedback and plants, sets judged on new errors and half their
plants, a failed set and the block after ``MAX_SETS``, "the key looks wrong", promoted
pages, trust and its gate on real work, practice pages out of the queue and the bound,
and the schema applied over a database that already holds work.

Every key here is made up for the tests; none is a practice page's real key."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

import psycopg
import pytest
from grabar_shared import jsonfmt
from grabar_shared import practice as shared_practice
from grabar_shared.text import fold, normalize
from labeler_fixtures import agree, as_, region

from labeler import adjudicate, admin, claims, cli, db, practice
from labeler.bundle import SeedError
from labeler.errors import Conflict, NotFound

PAGE = 530
TON = "tonatsoyts"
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


def regs(page: int = PAGE) -> list[str]:
    return [region(page, n) for n in range(1, len(LINES) + 1)]


REGS = regs()
KEYS = dict(zip(REGS, (k for _, _, k in LINES)))


def key_of(reg: str) -> str:
    """The made-up key of a line of any practice page here (``p<N>/…``)."""
    return LINES[regs(int(reg[1:4])).index(reg)][2]


def put(client, aid: int, reg: str, who: str = "dora", **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.put(f"/api/practice/{aid}/lines/{reg}", headers=as_(who), json=body)


def key_files(
    root: Path,
    *,
    page: int = PAGE,
    verdicts: dict | None = None,
    records: dict | None = None,
    worn: list[dict] | None = None,
) -> Path:
    """The private transcriptions with practice/page_<page>.json and its verify file
    (``grabar_shared.practice``), every line ``agree`` unless ``verdicts`` says otherwise,
    and with ``worn`` a worn file of those records."""
    folder = root / "priv" / "transcriptions" / "practice"
    folder.mkdir(parents=True, exist_ok=True)
    recs = {
        reg: {"text": k, "status": "done", "prefill": None, "typed_as": f"p{page}.{n:03d}"}
        for n, (reg, (_, _, k)) in enumerate(zip(regs(page), LINES), 1)
    }
    recs.update(records or {})
    (folder / f"page_{page}.json").write_text(json.dumps(recs, ensure_ascii=False))
    write_verify(folder, page, recs, verdicts)
    if worn is not None:
        (folder / f"worn_{page}.jsonl").write_text(
            "".join(
                json.dumps(r, ensure_ascii=False) + "\n"
                for r in [shared_practice.worn_header(page), *worn]
            )
        )
    return folder.parent


def write_verify(folder: Path, page: int, recs: dict, verdicts: dict | None = None) -> None:
    """A verify file with a verdict on every record with a text (``agree`` unless
    ``verdicts`` says otherwise)."""
    verdict = {reg: "agree" for reg in recs} | (verdicts or {})
    rows = [shared_practice.header(page)] + [
        {
            "region": reg,
            "key_sha256": shared_practice.key_version(rec["text"]),
            "verdict": verdict[reg],
            "note": "" if verdict[reg] == "agree" else "the print differs",
            "at": "2026-12-07T00:00:00+00:00",
        }
        for reg, rec in recs.items()
        if isinstance(rec.get("text"), str)
    ]
    (folder / f"verify_{page}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    )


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


def add_page(c, page: int) -> None:
    """Page ``page`` with the made-up ``LINES``."""
    c.execute(
        "INSERT INTO page (book, page, page_number, layout, width, height, image) "
        "VALUES ('tonatsoyts', %s, %s, 'review-2026', 100, 100, %s)",
        (page, str(page - 4), f"page_{page}/render.png"),
    )
    for n, (pre, trio, _) in enumerate(LINES, 1):
        box = [[0, 10 * n], [100, 10 * n], [100, 10 * n + 9], [0, 10 * n + 9]]
        readings = (
            {}
            if trio is None
            else {"trio": {r: fold(t) for r, t in zip(("argon", "opus", "gpt"), trio)}}
        )
        c.execute(
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, "
            "prefill_engine, prefill_raw, prefill, grp, readings) VALUES "
            "(%s, 'tonatsoyts', %s, %s, %s, %s, %s, 'argon', %s, %s, 'consensus', %s)",
            (
                region(page, n),
                page,
                f"p{page}.{n:03d}",
                n,
                json.dumps(box),
                json.dumps([0, 10 * n, 100, 10 * n + 9]),
                pre,
                fold(pre),
                json.dumps(readings),
            ),
        )


@pytest.fixture
def practice_page(pool, seeded: Path) -> Path:
    """Page 530 loaded as the practice page, with its keys; no blank lines; ``dora``, a
    new contributor (in practice), and ``andy``, an admin. With one page, a set is that
    page alone."""
    with pool.connection() as c:
        add_page(c, PAGE)
        c.execute("UPDATE config SET value = '0' WHERE key = 'blank_rate'")
        cli.add_contributor(c, "dora", "Dora")
        cli.add_contributor(c, "andy", "Andy", role="admin")
        agree(c, "dora")
        agree(c, "andy")
        c.execute("UPDATE contributor SET trust = 'trained' WHERE uid = 'andy'")
        (seeded / f"page_{PAGE}").mkdir()
        (seeded / f"page_{PAGE}" / "render.png").write_bytes(b"\x89PNG fake")
        root = key_files(seeded)
        got = cli.load_practice(c, root, [PAGE])
        assert got == {"pages": 1, "keys": len(LINES), "left_out": 0}
    return root


def more_pages(pool, seeded: Path, *pages: int) -> None:
    """``pages`` added after PAGE as practice pages, each with ``LINES`` and their keys."""
    with pool.connection() as c:
        for page in pages:
            add_page(c, page)
            (seeded / f"page_{page}").mkdir()
            (seeded / f"page_{page}" / "render.png").write_bytes(b"\x89PNG fake")
            cli.load_practice(c, key_files(seeded / f"k{page}", page=page), [page], add=True)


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


def me(client, who: str = "dora") -> dict:
    return client.get("/api/me", headers=as_(who)).json()["practice"]


def all_right(client, pkg: dict, who: str = "dora") -> list[dict]:
    aid = pkg["attempt"]["id"]
    return [
        put(client, aid, x["region"], who, text=key_of(x["region"]), seconds=1.0).json()
        for x in pkg["lines"]
        if x["in_package"]
    ]


def clean(pool, pkg: dict) -> str:
    """A line of the page whose one reading is its key, with no plant: leaving out its
    final ։ is a new error, whatever the plants drawn."""
    planted = plants_of(pool, pkg["attempt"]["id"])
    return next(x["region"] for x in pkg["lines"][:3] if x["region"] not in planted)


def broken(reg: str) -> str:
    """``reg``'s key with its final ։ left out: a new error on a ``clean`` line."""
    return key_of(reg)[:-1]


def with_new_error(client, pool, pkg: dict, who: str = "dora") -> str:
    """A new error on a clean line, every other line right; the clean line."""
    aid = pkg["attempt"]["id"]
    bad = clean(pool, pkg)
    put(client, aid, bad, who, text=broken(bad))
    for x in pkg["lines"]:
        if x["in_package"] and x["region"] != bad:
            put(client, aid, x["region"], who, text=key_of(x["region"]))
    return bad


def set_state(pool, aid: int) -> str:
    with pool.connection() as c:
        return c.execute(
            "SELECT s.state FROM practice_set s JOIN practice_attempt a ON a.set_id = s.id "
            "WHERE a.id = %s",
            (aid,),
        ).fetchone()["state"]


def alerts(pool, kind: str) -> list[dict]:
    with pool.connection() as c:
        return c.execute("SELECT * FROM alert WHERE kind = %s ORDER BY id", (kind,)).fetchall()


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


def test_lines_marked_other_than_done_and_gold_lines_are_left_out_of_the_key(
    client, pool, practice_page: Path, seeded
) -> None:
    """Practice pages have no Illegible, Bad crop or Unlisted (maintainer, 2026-12-15): a
    key line marked so is left out, and so is a gold line, whose answer never leaves the
    server. Both show as machine text, outside the practice."""
    illegible = {"text": "Չորս", "status": "illegible", "prefill": None}
    root = key_files(seeded / "out", records={REGS[0]: illegible})
    with pool.connection() as c:
        c.execute(
            "INSERT INTO gold (region, answer, source) VALUES (%s, 'x', 'ceiling')", (REGS[1],)
        )
        got = cli.load_practice(c, root, [PAGE])
        keyed = {r["region"] for r in c.execute("SELECT region FROM practice_key")}
    assert got == {"pages": 1, "keys": len(LINES) - 2, "left_out": 2}
    assert keyed == set(REGS[2:])
    shown = {x["region"]: x for x in start(client)["lines"]}
    assert not shown[REGS[0]]["in_package"] and not shown[REGS[1]]["in_package"]
    assert shown[REGS[1]]["text"] == normalize(LINES[1][0])  # machine text, never the answer


def test_load_practice_refuses_a_page_being_labeled(client, pool, practice_page: Path) -> None:
    assert client.post("/api/claims", json={"page": 520}, headers=as_("alice")).status_code == 200
    with pool.connection() as c, pytest.raises(SeedError, match="p520: being labeled in pass A"):
        cli.load_practice(c, practice_page, [520])


def test_the_keys_are_stored_folded_with_their_verification(pool, practice_page) -> None:
    with pool.connection() as c:
        rows = {r["region"]: r for r in c.execute("SELECT * FROM practice_key")}
        page = c.execute("SELECT source, rechecked FROM practice_page").fetchone()
    assert rows[REGS[1]]["answer"] == fold(KEYS[REGS[1]]) and rows[REGS[1]]["raw"] == KEYS[REGS[1]]
    assert rows[REGS[0]]["verified"]["verdict"] == "agree"
    assert rows[REGS[0]]["verified"]["key_sha256"] == shared_practice.key_version(KEYS[REGS[0]])
    assert rows[REGS[0]]["source"] == f"practice/page_{PAGE}.json"
    assert page == {"source": "typed", "rechecked": None}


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
            "INSERT INTO page (book, page, page_number, layout, width, height, image) "
            "VALUES ('tonatsoyts', 531, '527', 'review-2026', 100, 100, 'page_531/render.png')"
        )
        got = cli.load_practice(c, root, [531, PAGE])
        key = c.execute("SELECT * FROM practice_key WHERE region = %s", (REGS[4],)).fetchone()
        order = [r["page"] for r in c.execute("SELECT page FROM practice_page ORDER BY ord")]
        n = c.execute("SELECT count(*) AS n FROM practice_key").fetchone()["n"]
    assert got == {"pages": 2, "keys": len(LINES), "left_out": 0}
    assert key["raw"] == changed and key["answer"] == fold(changed)
    assert key["verified"]["key_sha256"] == shared_practice.key_version(changed)
    assert order == [531, PAGE] and n == len(LINES)  # p531 has no lines: no keys


def test_load_practice_add_puts_pages_after_those_loaded(pool, practice_page, seeded) -> None:
    more_pages(pool, seeded, 532, 531)
    with pool.connection() as c:
        assert practice.pages(c, TON) == [PAGE, 532, 531]
        # adding a page already loaded keeps its place
        cli.load_practice(c, key_files(seeded / "re532", page=532), [532], add=True)
        assert practice.pages(c, TON) == [PAGE, 532, 531]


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
        assert cli.load_practice(c, root, [PAGE])["keys"] == len(LINES)
        rows = {r["region"]: r["worn"] for r in c.execute("SELECT region, worn FROM practice_key")}
    assert rows[REGS[4]] == [{"at": 8, "intended": "զ", "looks_like": "ղ"}]
    assert rows[REGS[2]] == [{"at": 0, "intended": "Զ", "looks_like": "Ջ"}]
    assert rows[REGS[0]] == []


def test_the_feedback_marks_a_look_alike_typed_at_a_poorly_printed_letter(
    client, pool, practice_page, seeded
) -> None:
    """The key keeps the intended letter (զ in զայս); a save with the look-alike (ղ)
    there gets the difference marked ``worn``, and the line still differs from the key
    (maintainer, 2026-12-08). Another letter there, or the look-alike elsewhere, isn't."""
    root = key_files(seeded / "worn", worn=[worn_rec(REGS[4], 8, "զ", "ղ")])
    with pool.connection() as c:
        cli.load_practice(c, root, [PAGE])
    aid = start(client)["attempt"]["id"]
    got = put(client, aid, REGS[4], text="Եւ ասաց ղայս։").json()["feedback"]
    assert not got["correct"]
    assert [{k: v for k, v in d.items() if k != "new"} for d in got["diffs"]] == [
        {"saved": [8, 9], "key": [8, 9], "words": [3, 3], "worn": {"intended": "զ", "looks_like": "ղ"}}
    ]
    if REGS[4] not in plants_of(pool, aid):  # the reading has զ there: the ղ is the save's own
        assert got["new_errors"] == 1 and got["diffs"][0]["new"] is True
    again = put(client, aid, REGS[4], text="Եւ ասաց դայս։").json()["feedback"]
    assert [d["worn"] for d in again["diffs"]] == [None]
    pkg = client.get(f"/api/practice/{aid}", headers=as_("dora")).json()
    line = next(x for x in pkg["lines"] if x["region"] == REGS[4])
    assert line["saved"]["feedback"]["diffs"][0]["worn"] is None  # the latest save's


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


# ------------------------------------------------------------------ new errors


def test_a_reading_picked_or_typed_as_shown_is_never_a_new_error() -> None:
    """A reading the contributor keeps, picked or typed as it is, is a missed OCR error at
    most: only plants test catching (maintainer, 2026-12-15)."""
    key = "Եւ ասաց զայս։"
    reading = "Եւ ասէ զայս։"
    assert practice.new_errors(reading, key, [reading], picked=True) == 0
    assert practice.new_errors(reading, key, [reading]) == 0
    # another wrong text there, different from the reading: the contributor's own error
    assert practice.new_errors("Եւ ասո զայս։", key, [reading]) == 1
    # where every reading agrees with the key, a change of the contributor's is new
    assert [d["new"] for d in practice.marked("Եւ ասէ զայ։", key, [reading])] == [False, True]
    # several readings: a place any of them has wrong is no new error
    readings = ["Աստուաժ մեր։", "Աստուած մեր։"]
    assert practice.new_errors("Աստուաժ մեր։", "Աստուած մեր։", readings) == 0
    assert practice.new_errors("Աստուած մերը։", "Աստուած մեր։", readings) == 1


def test_on_a_line_shown_blank_every_difference_is_a_new_error() -> None:
    key = "Եւ ասաց զայս։"
    assert practice.new_errors("Եւ ասէ զայս։", key, []) == 1
    assert practice.new_errors("Եւ ասէ զայ։", key, []) == 2
    assert practice.new_errors(key, key, []) == 0


def test_each_place_is_judged_on_its_own_in_the_saves_positions() -> None:
    """A difference is new only where the save differs from every reading too
    (orchestrator, 2026-12-15): fixing one OCR error and leaving another is no new
    error; removing a wrong letter without typing the right one leaves the save unlike
    the reading there, so it is."""
    key = "աբգդ"
    assert practice.new_errors("աբքդ", key, ["աբքդ"]) == 0  # the reading's ք kept
    assert practice.new_errors("աբդ", key, ["աբքդ"]) == 1  # ք dropped, գ not typed
    assert practice.new_errors("աբգ", key, ["աբքդ"]) == 1  # դ dropped: the reading had it
    # two OCR errors, one fixed and one left: no new error
    assert practice.new_errors("աբգդե", "աբգդէ", ["աբքդե"]) == 0
    # several readings: kept from any of them is no new error
    assert practice.new_errors("աբքդ", key, ["աբգդ", "աբքդ"]) == 0
    # the reviewer's case: a run of repeated letters, an OCR error fixed and one kept
    assert practice.new_errors("յջժժօլլ ոպզ", "յջժօլլ ոպզ", ["յջժժօլ ոպզր"]) == 0


def test_no_false_new_errors_when_only_reading_errors_are_kept() -> None:
    """Seeded cases: a save made from a reading by fixing some of its differences from
    the key and keeping the rest never has a new error (the reviewer's fuzz of #154 found
    44 in 20,000 under the rule before). A letter changed where every reading agrees with
    the key is a new error but for a rare ambiguous alignment (a run of repeated letters
    beside a reading's error), which errs toward the contributor."""
    import difflib
    import random

    letters = "աբգդեզէըթժիլխծկհձղճմյնշոչպջռսվտրցւփքօֆ"
    rng = random.Random(154)

    def mutate(s: str) -> str:
        out = list(s)
        for _ in range(rng.randint(1, 3)):
            i = rng.randrange(len(out) + 1)
            op = rng.choice("sdi")
            if op == "s" and i < len(out):
                out[i] = rng.choice(letters)
            elif op == "d" and i < len(out):
                del out[i]
            else:
                out.insert(i, rng.choice(letters))
        return "".join(out)

    false_new = missed = checked = 0
    for _ in range(400):
        key = "".join(rng.choice(letters + " ") for _ in range(rng.randint(5, 25))).strip() or "ա"
        readings = [mutate(key) for _ in range(rng.randint(1, 3))]
        ops = difflib.SequenceMatcher(None, readings[0], key, autojunk=False).get_opcodes()
        save = "".join(
            readings[0][i1:i2] if tag == "equal" or rng.random() < 0.5 else key[j1:j2]
            for tag, i1, i2, j1, j2 in ops
        )
        false_new += practice.new_errors(save, key, readings) > 0
        # a letter changed where every reading agrees with the key
        agree = [
            j
            for j in range(len(key))
            if all(
                any(t == "equal" and j1 <= j < j2 for t, _, _, j1, j2 in
                    difflib.SequenceMatcher(None, r, key, autojunk=False).get_opcodes())
                for r in readings
            )
        ]
        if agree:
            checked += 1
            j = rng.choice(agree)
            wrong = key[:j] + rng.choice([c for c in letters if c != key[j]]) + key[j + 1 :]
            missed += practice.new_errors(wrong, key, readings) == 0
    assert false_new == 0 and missed <= 4 and checked > 300


def test_a_practice_save_must_be_done(client, practice_page) -> None:
    """No Illegible, Bad crop or Unlisted on a practice page (maintainer, 2026-12-15)."""
    aid = start(client)["attempt"]["id"]
    for status in ("illegible", "bad-crop", "invalid"):
        r = put(client, aid, REGS[0], text="", status=status)
        assert r.status_code == 422 and "saved as done" in r.json()["detail"]
    r = put(client, aid, REGS[0], text="Չորս տէր+")
    assert r.status_code == 422 and "allowlist" in r.json()["detail"]


# ------------------------------------------------------------------ the queue and the gate


def test_a_practice_page_is_never_served_for_review(client, pool, practice_page) -> None:
    r = client.post("/api/claims", json={"page": PAGE}, headers=as_("alice"))
    assert r.status_code == 409 and "practice page" in r.json()["detail"]
    with pool.connection() as c:  # make it the first page the queue would serve
        c.execute("UPDATE page SET priority = 100 WHERE page = %s", (PAGE,))
    assert client.post("/api/claims", json={}, headers=as_("alice")).json()["claim"]["page"] != PAGE
    progress = client.get("/api/progress", headers=as_("alice")).json()
    assert progress["book"]["pages"] == 3  # 520–522: the practice page has no package


def test_the_gate_holds_on_reports_and_picks(client, pool, practice_page) -> None:
    """Reports and adjudication picks are real work too: a report on a done page of hers
    is refused while the contributor is in practice on its book (the claim's book gates
    it: ``claims.gate_on``), and the pick screen's next item while she is in practice on
    her chosen book."""
    with pool.connection() as c:
        cid = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
            "SELECT 'tonatsoyts', 520, 'A', id, 'done', now() FROM contributor "
            "WHERE uid = 'dora' RETURNING id"
        ).fetchone()["id"]
    body = {"region": region(520, 2), "text": "Ս․ Ղուկ․ Բ․ 9․"}
    r = client.post(f"/api/claims/{cid}/reports", json=body, headers=as_("dora"))
    assert r.status_code == 403 and "practice" in r.json()["detail"]
    r = client.get("/api/pick/next", headers=as_("dora"))
    assert r.status_code == 403 and "practice" in r.json()["detail"]


def _p520_with_items(client, pool) -> None:
    """p520 done in pass A, with a change on its audit line R1 and a report on R2: two
    items waiting for a decision."""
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


def _done_then_keyed(client, pool) -> None:
    """``_p520_with_items``, then p520 made a practice page, keyed (a page reviewed before
    it was chosen for practice)."""
    from test_labeler_d2 import R1, R2

    _p520_with_items(client, pool)
    assert client.get("/api/progress", headers=as_("alice")).json()["book"]["pages_done"] == 1
    with pool.connection() as c:
        c.execute("INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 520, 1)")
        for reg in (R1, R2):
            c.execute(
                "INSERT INTO practice_key (region, book, page, answer, raw, source, verified) "
                "VALUES (%s, 'tonatsoyts', 520, 'x', 'x', 'practice/page_520.json', '{}')",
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
    st = me(client)
    assert client.get("/api/me", headers=as_("dora")).json()["trust"] == "practice"
    assert (st["state"], st["next"], st["set"], st["last"]) == ("todo", PAGE, None, None)
    assert [p["page"] for p in st["pages"]] == [PAGE]  # the set a start makes
    assert (st["max_sets"], st["set_pages"], st["plants"]) == (3, 2, 2)
    for r in (
        client.post("/api/claims", json={}, headers=as_("dora")),
        client.get("/api/pick/next", headers=as_("dora")),
    ):
        assert r.status_code == 403 and "practice" in r.json()["detail"]
    # an admin is never gated, and never practises
    assert client.post("/api/claims", json={}, headers=as_("andy")).status_code == 200
    assert client.get("/api/me", headers=as_("andy")).json()["practice"] is None
    assert client.post("/api/practice", headers=as_("andy")).status_code == 403


# ------------------------------------------------------------------ an attempt and its set


def test_a_practice_page_shows_every_line_with_its_plants_of_distinct_types(
    client, pool, practice_page
) -> None:
    pkg = start(client)
    assert all(x["in_package"] and x["options"] for x in pkg["lines"])
    assert [x["region"] for x in pkg["lines"]] == REGS
    plants_ = plants_of(pool, pkg["attempt"]["id"])
    assert len(plants_) == practice.PLANTS == 2 == len({p["type"] for p in plants_.values()})
    # each plant sits where the options and the key agree: undoing it gives the key there
    for reg, p in plants_.items():
        line = next(x for x in pkg["lines"] if x["region"] == reg)
        for o in line["options"]:
            pos = p["at"][o["key"]]
            assert o["text"][pos : pos + len(p["planted"])] == p["planted"]
    # the key of a line no option gives is nowhere in the package before it is saved
    assert normalize(KEYS[REGS[4]]) not in json.dumps(pkg, ensure_ascii=False)
    assert (pkg["set"]["n"], pkg["set"]["pages"]) == (1, [PAGE])
    # reopening returns the same attempt
    assert start(client)["attempt"]["id"] == pkg["attempt"]["id"]


def test_every_line_right_passes_the_set_and_makes_the_contributor_trained(
    client, pool, practice_page
) -> None:
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    planted = plants_of(pool, aid)
    answers = all_right(client, pkg)
    for a in answers:
        f = a["feedback"]
        assert a["judged"] and f["correct"] and f["first_correct"] and f["new_errors"] == 0
        assert f["key"] == normalize(KEYS[a["region"]]) and f["can_dispute"] is False
        assert (f["plant"] is not None) == (a["region"] in planted)
        if f["plant"]:
            assert f["plant"]["found"] is True and f["plant"]["note"]
    assert answers[-1]["attempt"]["state"] == "ended"
    assert set_state(pool, aid) == "passed"
    assert contributor(pool, "dora")["trust"] == "trained"
    result = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert result["right"] == result["lines"] == len(LINES) and result["trust"] == "trained"
    assert result["set"] | {"id": None} == {
        "id": None,
        "n": 1,
        "state": "passed",
        "pages": [PAGE],
        "new_errors": 0,
        "plants": 2,
        "caught": 2,
        "needed": 1,
    }
    assert client.post("/api/claims", json={}, headers=as_("dora")).status_code == 200
    with pool.connection() as c:
        change = c.execute("SELECT * FROM trust_change ORDER BY id DESC LIMIT 1").fetchone()
    assert (change["trust"], change["source"]) == ("trained", "practice")


def test_a_missed_ocr_error_does_not_fail_the_set(client, pool, practice_page) -> None:
    """Line 5's reading has է where the key has աց: picking it leaves the OCR's error, no
    new error. With the other lines right and at least half the plants caught, the set
    passes (maintainer, 2026-12-15)."""
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    line = next(x for x in pkg["lines"] if x["region"] == REGS[4])
    got = put(client, aid, REGS[4], key=line["options"][0]["key"]).json()["feedback"]
    assert not got["correct"] and got["new_errors"] == 0
    assert got["diffs"] and all(not d["new"] for d in got["diffs"])
    for reg in REGS[:4]:
        put(client, aid, reg, text=KEYS[reg])
    assert set_state(pool, aid) == "passed"  # line 5's plant, if any, kept: 1 of 2 caught


def test_only_the_first_save_of_a_line_is_judged(client, pool, practice_page) -> None:
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    bad = clean(pool, pkg)
    wrong = put(client, aid, bad, text=broken(bad)).json()
    assert wrong["judged"] and not wrong["feedback"]["correct"]
    assert wrong["feedback"]["key"] == normalize(key_of(bad))  # shown after the save
    # the ։ left out at the line's end: a gap in the save, a new error
    n = len(key_of(bad))
    (d,) = wrong["feedback"]["diffs"]
    assert (d["saved"], d["key"], d["new"]) == ([n - 1, n - 1], [n - 1, n], True)
    assert wrong["feedback"]["new_errors"] == 1 and wrong["feedback"]["can_dispute"] is True
    again = put(client, aid, bad, text=key_of(bad)).json()
    assert not again["judged"] and again["feedback"]["correct"]
    assert again["feedback"]["first_correct"] is False
    for reg in REGS:
        if reg != bad:
            put(client, aid, reg, text=KEYS[reg])
    assert set_state(pool, aid) == "failed"
    assert contributor(pool, "dora")["trust"] == "practice"
    # an ended attempt takes no more saves
    assert put(client, aid, REGS[0], text=KEYS[REGS[0]]).status_code == 409


def _differences(saved: str, key: str) -> list[tuple[str, str, list[int]]]:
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
    assert _differences("Տէր ամեր սրբոյն:", key) == [("ա", "", [2, 2])]
    # a space left out: in the word before it
    assert _differences("Տէրմեր սրբոյն:", key) == [("", " ", [1, 1])]


def test_differences_list_a_substitution_and_a_dropped_letter() -> None:
    """A made-up line with a substitution in word 2 and a letter left out of word 3.
    Both show: the ե/է on both sides, and a gap where ո was left out, never on a letter
    beside it (the spans marked before marked the letters either side of a gap)."""
    key = "ամէն տէր սրբոյն։ երգ"
    saved = "ամէն տեր սրբյն։ երգ"
    assert _differences(saved, key) == [("ե", "է", [2, 2]), ("", "ո", [3, 3])]
    for d in practice.differences(saved, key):
        a, b = d["saved"]
        assert a == b or saved[a:b] != key[slice(*d["key"])]  # nothing marked matches


def _keep_plants(client, pool, pkg: dict, keep: int) -> int:
    """Every line right but ``keep`` of the planted lines, saved as shown (the plant
    kept); the attempt's id."""
    aid = pkg["attempt"]["id"]
    planted = sorted(plants_of(pool, aid))
    for line in pkg["lines"]:
        if line["region"] in planted[:keep]:
            r = put(client, aid, line["region"], key=line["options"][0]["key"]).json()
            assert r["feedback"]["plant"]["found"] is False and r["feedback"]["new_errors"] == 0
        else:
            put(client, aid, line["region"], text=key_of(line["region"]))
    return aid


def test_half_the_plants_caught_passes_and_fewer_fails(client, pool, practice_page) -> None:
    """2 plants a page: 0 of 2 caught fails (maintainer, 2026-12-15: half over the set).
    Practice misses stay out of the plant-miss window; the failed set alerts."""
    aid = _keep_plants(client, pool, start(client), keep=2)
    assert set_state(pool, aid) == "failed"
    (alert,) = alerts(pool, "practice set failed")
    assert alert["detail"] | {"practice_set": None} == {
        "practice_set": None,
        "n": 1,
        "new_errors": 0,
        "plants": 2,
        "caught": 0,
        "blocked": False,
        "no_pages_left": True,  # PAGE was the only page
    }
    with pool.connection() as c:
        assert claims.recent_plants(c, contributor(pool, "dora")["id"]) == []
    assert alerts(pool, "plant misses") == []
    assert me(client)["state"] == "waiting"
    r = client.post("/api/practice", headers=as_("dora"))
    assert r.status_code == 404 and "maintainer will let you know" in r.json()["detail"]


def test_one_plant_kept_of_two_still_passes(client, pool, practice_page) -> None:
    aid = _keep_plants(client, pool, start(client), keep=1)
    assert set_state(pool, aid) == "passed"
    assert contributor(pool, "dora")["trust"] == "trained"


def test_practice_plants_count_in_the_admin_totals_not_the_window(
    client, pool, practice_page
) -> None:
    aid = _keep_plants(client, pool, start(client), keep=1)
    dora = contributor(pool, "dora")["id"]
    with pool.connection() as c:
        row = next(p for p in admin.contributors(c, [], "tonatsoyts") if p["id"] == dora)
        window = admin.recent_windows(c).get(dora, [])
        history = [h for h in admin.plant_history(c, "tonatsoyts") if h["contributor"] == dora]
    assert row["plants"] | {"c": None} == {
        "scored": 2,
        "caught": 1,
        "missed": 1,
        "not_checked": 0,
        "c": None,
    }
    assert row["recent"] == {"window": 6, "plants": 0, "misses": 0, "alert_at": 3}
    assert window == []
    assert len(history) == 2
    assert {(h["source"], h["attempt"], h["claim"], h["pass"], h["stratum"]) for h in history} == {
        ("practice", aid, None, None, None)
    }
    assert sum(h["found"] is False for h in history) == 1


def test_a_set_of_two_pages_fails_at_a_new_error_and_its_untried_page_leads_the_next(
    client, pool, practice_page, seeded
) -> None:
    more_pages(pool, seeded, 531, 532)
    assert [p["page"] for p in me(client)["pages"]] == [PAGE, 531]
    first = start(client)
    assert first["set"]["pages"] == [PAGE, 531]
    with_new_error(client, pool, first)
    assert set_state(pool, first["attempt"]["id"]) == "failed"
    result = client.get(f"/api/practice/{first['attempt']['id']}/result", headers=as_("dora"))
    assert result.json()["new_errors"] == 1 and result.json()["set"]["state"] == "failed"
    st = me(client)
    assert (st["state"], st["next"], st["failed_sets"]) == ("todo", 531, 1)
    assert [p["page"] for p in st["pages"]] == [531, 532]  # PAGE is never theirs again
    assert (st["last"]["state"], st["last"]["new_errors"]) == ("failed", 1)
    second = start(client)
    assert (second["set"]["n"], second["attempt"]["page"]) == (2, 531)
    all_right(client, second)
    st = me(client)
    # the set waits for its second page: a page alone isn't judged
    assert (st["state"], st["next"]) == ("todo", 532)
    assert [p["done"] for p in st["pages"]] == [True, False]
    third = start(client)
    assert (third["set"]["id"], third["attempt"]["page"]) == (second["set"]["id"], 532)
    all_right(client, third)
    assert set_state(pool, third["attempt"]["id"]) == "passed"
    assert contributor(pool, "dora")["trust"] == "trained"


def test_plants_are_counted_over_the_whole_set(client, pool, practice_page, seeded) -> None:
    """Both plants kept on page 1 (0 of 2) and both caught on page 2: 2 of 4, half, a pass
    (maintainer, 2026-12-15: 50% over the whole set)."""
    more_pages(pool, seeded, 531)
    one = start(client)
    _keep_plants(client, pool, one, keep=2)
    assert set_state(pool, one["attempt"]["id"]) == "active"
    two = start(client)
    all_right(client, two)
    assert set_state(pool, two["attempt"]["id"]) == "passed"


def test_three_failed_sets_block_and_alert(client, pool, practice_page, seeded) -> None:
    more_pages(pool, seeded, 531, 532)
    for n in range(1, practice.MAX_SETS + 1):
        pkg = start(client)
        assert pkg["set"]["n"] == n
        with_new_error(client, pool, pkg)
    st = me(client)
    assert (st["state"], st["failed_sets"]) == ("blocked", 3)
    r = client.post("/api/practice", headers=as_("dora"))
    assert r.status_code == 403 and "maintainer will be in touch" in r.json()["detail"]
    got = alerts(pool, "practice set failed")
    assert [a["detail"]["blocked"] for a in got] == [False, False, True]
    assert [a["detail"]["n"] for a in got] == [1, 2, 3]
    # the maintainer sends them back to practice: the sets start afresh, but every page
    # has been practised, so they wait for new pages
    with pool.connection() as c:
        dora = contributor(pool, "dora")["id"]
        practice.set_trust(c, dora, "practice", "cli", book=TON, note="talked")
    assert me(client)["state"] == "waiting"


def test_a_page_opened_but_never_saved_is_not_practised(client, pool, practice_page) -> None:
    aid = start(client)["attempt"]["id"]
    with pool.connection() as c:
        practice.set_trust(c, contributor(pool, "dora")["id"], "practice", "cli", book=TON)
        assert practice.practised(c, contributor(pool, "dora")["id"], TON) == set()
        state = c.execute("SELECT state FROM practice_attempt WHERE id = %s", (aid,)).fetchone()
    assert state["state"] == "stopped" and set_state(pool, aid) == "stopped"
    assert me(client)["state"] == "todo" and start(client)["set"]["n"] == 1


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


# ------------------------------------------------------------------ the key looks wrong


def dispute(client, aid: int, reg: str, who: str = "dora"):
    return client.post(f"/api/practice/{aid}/lines/{reg}/dispute", headers=as_(who))


def test_a_flagged_key_waits_for_the_ruling_and_key_right_fails_the_set(
    client, pool, practice_page
) -> None:
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    bad = clean(pool, pkg)
    put(client, aid, bad, text=broken(bad))
    r = dispute(client, aid, bad)
    assert r.status_code == 200
    f = r.json()["feedback"]
    assert f["dispute"] == {"ruling": None} and f["can_dispute"] is False
    assert dispute(client, aid, bad).status_code == 200  # again: the same answer
    (alert,) = alerts(pool, "practice key disputed")
    assert alert["page"] == PAGE and alert["detail"]["region"] == bad
    # a line right on its first save can't be flagged; nor can someone else's
    good = next(reg for reg in REGS if reg != bad)
    put(client, aid, good, text=KEYS[good])
    assert dispute(client, aid, good).status_code == 422
    assert dispute(client, aid, bad, who="alice").status_code == 403
    for reg in REGS:
        if reg not in (bad, good):
            put(client, aid, reg, text=KEYS[reg])
    # passed without the flagged line, failed with it: the ruling decides
    assert set_state(pool, aid) == "pending"
    assert me(client)["state"] == "pending"
    r = client.post("/api/practice", headers=as_("dora"))
    assert r.status_code == 409 and "key you flagged" in r.json()["detail"]
    with pool.connection() as c:
        (d,) = practice.disputes(c)
        assert d["line_id"] == f"p530.{REGS.index(bad) + 1:03d}" and d["key_changed"] is False
        with pytest.raises(Conflict, match="the key is the one flagged"):
            practice.rule(c, d["id"], "key-fixed")
    with pool.connection() as c:
        got = practice.rule(c, d["id"], "key-right", "the print has ։")
    assert got["set_state"] == "failed"
    assert len(alerts(pool, "practice set failed")) == 1
    with pool.connection() as c, pytest.raises(Conflict, match="ruled key-right already"):
        practice.rule(c, d["id"], "key-right")


def test_key_fixed_judges_the_line_again_and_can_pass_the_set(
    client, pool, practice_page, seeded, pg_url, monkeypatch, capsys
) -> None:
    """The last save of the page is the disputed line: the page has ended and the set
    failed at once (and alerted), and flagging it then keeps it failed. The maintainer
    fixes the key, reloads it and rules key-fixed: the line is right, and the set
    passes."""
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    bad = clean(pool, pkg)
    for reg in REGS:
        if reg != bad:
            put(client, aid, reg, text=KEYS[reg])
    put(client, aid, bad, text=broken(bad))
    assert set_state(pool, aid) == "failed"
    assert dispute(client, aid, bad).status_code == 200
    assert set_state(pool, aid) == "failed"
    fixed = {"text": broken(bad), "status": "done", "prefill": None}
    with pool.connection() as c:
        cli.load_practice(c, key_files(seeded / "fixed", records={bad: fixed}), [PAGE])
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["practice-dispute", "list"])
    (listed,) = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert listed["key_changed"] is True
    cli.main(["practice-dispute", "rule", str(listed["id"]), "key-fixed", "--note", "no ։"])
    assert json.loads(capsys.readouterr().out)["set_state"] == "passed"
    assert contributor(pool, "dora")["trust"] == "trained"
    with pool.connection() as c:
        s = c.execute(
            "SELECT correct, new_errors FROM practice_save WHERE attempt = %s AND region = %s",
            (aid, bad),
        ).fetchone()
    assert s == {"correct": True, "new_errors": 0}
    assert len(alerts(pool, "practice set failed")) == 1  # alerted once, when it failed


def test_a_finished_set_takes_no_flag_once_a_new_set_began(
    client, pool, practice_page, seeded
) -> None:
    more_pages(pool, seeded, 531)
    first = start(client)
    bad = with_new_error(client, pool, first)
    assert start(client)["set"]["n"] == 2
    r = dispute(client, first["attempt"]["id"], bad)
    assert r.status_code == 409 and "can't be flagged" in r.json()["detail"]


def _pause(pool, aid: int, paused: bool) -> None:
    """The attempt paused, as its book leaving ``live`` pauses it (BA-11:
    ``claims.pause_unserved_practice``), when ``paused``."""
    if paused:
        with pool.connection() as c:
            c.execute("UPDATE practice_attempt SET state = 'paused' WHERE id = %s", (aid,))


@pytest.mark.parametrize("paused", [False, True])
def test_a_ruling_that_ends_a_set_stops_its_open_page(
    client, pool, practice_page, seeded, paused: bool
) -> None:
    """#154 review: a line flagged on page 1, page 1 finished, page 2 opened; the ruling
    key-right fails the set, which stops page 2, so the next start opens a new set
    instead of a 409 on a page left open. Page 2 paused (BA-11) is stopped the same."""
    more_pages(pool, seeded, 531, 532)
    one = start(client)
    aid = one["attempt"]["id"]
    bad = clean(pool, one)
    put(client, aid, bad, text=broken(bad))
    assert dispute(client, aid, bad).status_code == 200
    for x in one["lines"]:
        if x["in_package"] and x["region"] != bad:
            put(client, aid, x["region"], text=key_of(x["region"]))
    assert set_state(pool, aid) == "active"
    two = start(client)
    aid2 = two["attempt"]["id"]
    first = two["lines"][0]["region"]
    put(client, aid2, first, text=key_of(first))
    _pause(pool, aid2, paused)
    with pool.connection() as c:
        (d,) = practice.disputes(c)
        assert practice.rule(c, d["id"], "key-right")["set_state"] == "failed"
        state = c.execute("SELECT state FROM practice_attempt WHERE id = %s", (aid2,)).fetchone()
    assert state["state"] == "stopped"
    assert put(client, aid2, two["lines"][1]["region"], text="x").status_code == 409
    st = me(client)
    assert (st["state"], st["next"], st["failed_sets"]) == ("todo", 532, 1)  # 531 was saved on
    assert start(client)["set"]["n"] == 2


@pytest.mark.parametrize("paused", [False, True])
def test_a_ruling_can_pass_an_older_failed_set_and_stops_the_newer_one(
    client, pool, practice_page, seeded, paused: bool
) -> None:
    """#154 review: set 1 fails at its last page's last line, which is then flagged (the
    set stays failed); set 2 begins. The key is fixed and ruled key-fixed: set 1 passes,
    the person is trained, and set 2 and its open page are stopped. A stopped set's
    number is never given again. Set 2's page paused (BA-11) is stopped the same."""
    more_pages(pool, seeded, 531, 532, 533)
    one = start(client)
    all_right(client, one)
    two = start(client)
    assert (two["set"]["n"], two["attempt"]["page"]) == (1, 531)
    aid = two["attempt"]["id"]
    bad = clean(pool, two)
    for x in two["lines"]:
        if x["in_package"] and x["region"] != bad:
            put(client, aid, x["region"], text=key_of(x["region"]))
    put(client, aid, bad, text=broken(bad))
    assert set_state(pool, aid) == "failed"
    assert dispute(client, aid, bad).status_code == 200
    assert set_state(pool, aid) == "failed"  # a flag doesn't reopen it
    newer = start(client)
    assert (newer["set"]["n"], newer["attempt"]["page"]) == (2, 532)
    _pause(pool, newer["attempt"]["id"], paused)
    fixed = {"text": broken(bad), "status": "done", "prefill": None}
    with pool.connection() as c:
        cli.load_practice(c, key_files(seeded / "fix531", page=531, records={bad: fixed}), [531])
        (d,) = practice.disputes(c)
        assert practice.rule(c, d["id"], "key-fixed")["set_state"] == "passed"
        state = c.execute(
            "SELECT state FROM practice_attempt WHERE id = %s", (newer["attempt"]["id"],)
        ).fetchone()["state"]
    assert contributor(pool, "dora")["trust"] == "trained"
    assert (set_state(pool, newer["attempt"]["id"]), state) == ("stopped", "stopped")
    assert len(alerts(pool, "practice set failed")) == 1


@pytest.mark.parametrize("paused", [False, True])
def test_a_ruling_reopens_a_set_that_failed_early_and_stops_the_newer_one(
    client, pool, practice_page, seeded, paused: bool
) -> None:
    """Maintainer, 2026-12-15: a ruling re-scores a set as if the key had been right from
    the start. Set 1 fails at its first page's last line, which is flagged; set 2 begins.
    key-fixed reopens set 1 (no new alert, no longer a failed set), stops set 2, and the
    person carries on with set 1's second page. Failing it again alerts again. Set 2's
    page paused (BA-11) is stopped the same."""
    more_pages(pool, seeded, 531, 532)
    one = start(client)
    aid = one["attempt"]["id"]
    bad = clean(pool, one)
    for x in one["lines"]:
        if x["in_package"] and x["region"] != bad:
            put(client, aid, x["region"], text=key_of(x["region"]))
    put(client, aid, bad, text=broken(bad))
    assert set_state(pool, aid) == "failed"
    assert dispute(client, aid, bad).status_code == 200
    newer = start(client)
    assert (newer["set"]["n"], newer["attempt"]["page"]) == (2, 531)
    _pause(pool, newer["attempt"]["id"], paused)
    fixed = {"text": broken(bad), "status": "done", "prefill": None}
    with pool.connection() as c:
        cli.load_practice(c, key_files(seeded / "fix530", records={bad: fixed}), [PAGE])
        (d,) = practice.disputes(c)
        assert practice.rule(c, d["id"], "key-fixed")["set_state"] == "active"
        state = c.execute(
            "SELECT state FROM practice_attempt WHERE id = %s", (newer["attempt"]["id"],)
        ).fetchone()["state"]
    assert (set_state(pool, newer["attempt"]["id"]), state) == ("stopped", "stopped")
    assert len(alerts(pool, "practice set failed")) == 1
    st = me(client)
    assert (st["state"], st["set"]["n"], st["next"], st["failed_sets"]) == ("todo", 1, 531, 0)
    again = start(client)
    assert (again["set"]["n"], again["attempt"]["page"]) == (1, 531)
    with_new_error(client, pool, again)
    assert set_state(pool, again["attempt"]["id"]) == "failed"
    assert [a["detail"]["n"] for a in alerts(pool, "practice set failed")] == [1, 1]
    assert start(client)["set"]["n"] == 3  # after the stopped set 2


def test_a_ruling_on_one_flag_never_reopens_a_set_another_flag_still_fails(
    client, pool, practice_page, seeded
) -> None:
    """#154 review: line X has a new error and line Y keeps an OCR error; both flagged on
    the failed set, and set 2 begins. Ruling Y key-right leaves set 1 failed (X, unruled,
    counts as judged) and set 2 open; ruling X key-fixed then reopens set 1."""
    more_pages(pool, seeded, 531, 532, 533)
    one = start(client)
    aid = one["attempt"]["id"]
    x, y = clean(pool, one), REGS[4]  # y's reading has է where the key has աց
    put(client, aid, x, text=broken(x))
    assert put(client, aid, y, text="Եւ ասէ զայս։").json()["feedback"]["new_errors"] == 0
    for line in one["lines"]:
        if line["in_package"] and line["region"] not in (x, y):
            put(client, aid, line["region"], text=key_of(line["region"]))
    assert set_state(pool, aid) == "failed"
    assert dispute(client, aid, x).status_code == 200
    assert dispute(client, aid, y).status_code == 200
    two = start(client)
    with pool.connection() as c:
        flags = {d["line_id"]: d for d in practice.disputes(c)}
        dx, dy = (flags[f"p530.{REGS.index(r) + 1:03d}"] for r in (x, y))
        assert practice.rule(c, dy["id"], "key-right")["set_state"] == "failed"
    assert set_state(pool, two["attempt"]["id"]) == "active"
    assert me(client)["failed_sets"] == 1
    fixed = {"text": broken(x), "status": "done", "prefill": None}
    with pool.connection() as c:
        cli.load_practice(c, key_files(seeded / "fixx", records={x: fixed}), [PAGE])
        assert practice.rule(c, dx["id"], "key-fixed")["set_state"] == "active"
    assert set_state(pool, two["attempt"]["id"]) == "stopped"
    assert me(client)["failed_sets"] == 0


def _reopen_after_page_two_practised(client, pool, seeded) -> None:
    """Set 1 ([PAGE, 531]) fails at PAGE's last line, flagged; set 2 begins on 531 and a
    line of it is saved (531 practised); key-fixed reopens set 1."""
    one = start(client)
    aid = one["attempt"]["id"]
    bad = clean(pool, one)
    for x in one["lines"]:
        if x["in_package"] and x["region"] != bad:
            put(client, aid, x["region"], text=key_of(x["region"]))
    put(client, aid, bad, text=broken(bad))
    assert dispute(client, aid, bad).status_code == 200
    newer = start(client)
    assert newer["attempt"]["page"] == 531
    first = newer["lines"][0]["region"]
    put(client, newer["attempt"]["id"], first, text=key_of(first))
    fixed = {"text": broken(bad), "status": "done", "prefill": None}
    with pool.connection() as c:
        cli.load_practice(c, key_files(seeded / "fix530", records={bad: fixed}), [PAGE])
        (d,) = practice.disputes(c)
        assert practice.rule(c, d["id"], "key-fixed")["set_state"] == "active"


def test_a_reopened_sets_page_practised_since_is_swapped_for_a_fresh_one(
    client, pool, practice_page, seeded
) -> None:
    """Never a page again (maintainer, 2026-12-15): 531, set 1's page not begun, was
    practised in set 2 meanwhile, so the reopened set takes 532 instead."""
    more_pages(pool, seeded, 531, 532)
    _reopen_after_page_two_practised(client, pool, seeded)
    st = me(client)
    assert (st["state"], st["set"]["n"], st["next"]) == ("todo", 1, 532)
    assert [p["page"] for p in st["pages"]] == [PAGE, 532]
    pkg = start(client)
    assert (pkg["set"]["n"], pkg["attempt"]["page"], pkg["set"]["pages"]) == (1, 532, [PAGE, 532])
    all_right(client, pkg)
    assert set_state(pool, pkg["attempt"]["id"]) == "passed"


def test_a_reopened_set_with_no_fresh_page_waits(client, pool, practice_page, seeded) -> None:
    more_pages(pool, seeded, 531)
    _reopen_after_page_two_practised(client, pool, seeded)
    st = me(client)
    assert (st["state"], st["set"]["n"], st["next"]) == ("waiting", 1, None)
    r = client.post("/api/practice", headers=as_("dora"))
    assert r.status_code == 404 and "maintainer will let you know" in r.json()["detail"]
    more_pages(pool, seeded, 532)  # new pages loaded: the set takes one
    assert me(client)["state"] == "todo"
    assert start(client)["attempt"]["page"] == 532


def test_a_new_set_is_numbered_after_a_stopped_one(client, pool, practice_page, seeded) -> None:
    """Numbers follow the highest since the trust was set, stopped sets included."""
    more_pages(pool, seeded, 531)
    first = start(client)
    with pool.connection() as c:
        c.execute(
            "UPDATE practice_set SET state = 'stopped' WHERE id = %s", (first["set"]["id"],)
        )
        c.execute(
            "UPDATE practice_attempt SET state = 'stopped' WHERE id = %s",
            (first["attempt"]["id"],),
        )
    assert start(client)["set"]["n"] == 2


def test_a_flagged_plant_counts_as_caught_in_the_best_case(client, pool, practice_page) -> None:
    """#154 review: whether a set fails even without its flagged lines counts their plants
    caught, as key-fixed could make them. Both plants kept, one of them on a flagged line:
    0 of 2 as judged, 1 of 2 at best, so the set waits for the ruling."""
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    planted = sorted(plants_of(pool, aid))
    lines = {x["region"]: x for x in pkg["lines"]}
    flagged = planted[0]
    put(client, aid, flagged, key=lines[flagged]["options"][0]["key"])
    assert dispute(client, aid, flagged).status_code == 200
    for reg, x in lines.items():
        if reg == planted[1]:
            put(client, aid, reg, key=x["options"][0]["key"])
        elif reg != flagged:
            put(client, aid, reg, text=key_of(reg))
    assert set_state(pool, aid) == "pending"
    with pool.connection() as c:
        (d,) = practice.disputes(c)
        assert practice.rule(c, d["id"], "key-right")["set_state"] == "failed"


def test_start_stops_an_attempt_open_from_before_sets(client, pool, practice_page) -> None:
    """The deploy window: an attempt with no set still open when the new code starts is
    stopped by the next start, as the schema stops it, and counts as no try."""
    with pool.connection() as c:
        dora = contributor(pool, "dora")["id"]
        old = c.execute(
            "INSERT INTO practice_attempt (contributor, book, page, n) "
            "VALUES (%s, 'tonatsoyts', %s, 1) RETURNING id",
            (dora, PAGE),
        ).fetchone()["id"]
    pkg = start(client)
    assert pkg["attempt"]["id"] != old and pkg["set"]["n"] == 1
    with pool.connection() as c:
        got = c.execute("SELECT state FROM practice_attempt WHERE id = %s", (old,)).fetchone()
    assert got["state"] == "stopped"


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


def test_the_admin_report_has_the_sets_the_new_errors_and_the_flags(
    client, pool, practice_page
) -> None:
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    bad = clean(pool, pkg)
    put(client, aid, bad, text=broken(bad))
    dispute(client, aid, bad)
    dora = contributor(pool, "dora")["id"]
    report = client.get(f"/api/admin/contributors/{dora}/practice", headers=as_("andy")).json()
    assert [(s["n"], s["state"]) for s in report["sets"]] == [(1, "active")]
    lid = f"p530.{REGS.index(bad) + 1:03d}"
    line = next(x for x in report["attempts"][0]["lines"] if x["line_id"] == lid)
    assert (line["new_errors"], line["disputed"], line["ruling"]) == (1, True, None)
    assert [d["line_id"] for d in report["disputes"]] == [lid]
    assert report["attempts"][0]["set"] == report["sets"][0]["id"]


def test_a_trust_change_stops_an_open_practice_page(client, pool, practice_page) -> None:
    aid = start(client)["attempt"]["id"]
    with pool.connection() as c:
        practice.set_trust(c, contributor(pool, "dora")["id"], "trained", "cli", book=TON)
        state = c.execute("SELECT state FROM practice_attempt WHERE id = %s", (aid,)).fetchone()
    assert state["state"] == "stopped" and set_state(pool, aid) == "stopped"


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
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, prefill_engine, "
            "prefill_raw, prefill, grp, readings) SELECT %s, book, page, line_id || 'b', ord, "
            "boundary, bbox, prefill_engine, prefill_raw, prefill, grp, '{}' FROM region "
            "WHERE region = %s",
            (succ, gone),
        )
        claims.retire_region(c, gone, succ)
    r = put(client, aid, gone, text=KEYS[gone])
    assert r.status_code == 409 and "replaced" in r.json()["detail"]
    pkg = start(client)  # the screen's reopen ends it: nothing is left to save
    assert pkg["attempt"] | {"set": None} == {
        "id": aid,
        "page": PAGE,
        "try": 1,
        "state": "ended",
        "set": None,
    }
    assert [x["region"] for x in pkg["lines"] if x["in_package"]] == REGS[:-1]
    assert contributor(pool, "dora")["trust"] == "trained"
    result = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert result["right"] == result["lines"] == len(LINES) - 1
    assert all(p["line_id"] != f"p{PAGE}.{len(LINES):03d}" for p in result["plants"])


def test_a_line_retired_after_the_attempt_ended_still_counts_in_its_result(
    client, pool, practice_page
) -> None:
    """The result reads the lines as they stood when the attempt ended (_COUNTED_AT): a
    new error fails the set 4 of 5, and retiring that line afterwards changes neither the
    count nor the outcome, which agree with the admin report."""
    pkg = start(client)
    aid = pkg["attempt"]["id"]
    bad = with_new_error(client, pool, pkg)
    before = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert before["set"]["state"] == "failed" and before["new_errors"] == 1
    assert (before["right"], before["lines"]) == (len(LINES) - 1, len(LINES))
    with pool.connection() as c:
        claims.retire_region(c, bad)
    after = client.get(f"/api/practice/{aid}/result", headers=as_("dora")).json()
    assert after == before
    dora = contributor(pool, "dora")["id"]
    report = client.get(f"/api/admin/contributors/{dora}/practice", headers=as_("andy")).json()
    lines = next(a for a in report["attempts"] if a["id"] == aid)["lines"]
    assert len(lines) == after["lines"]
    assert sum(1 for x in lines if x["correct"]) == after["right"]


def test_a_line_retired_before_its_save_ends_the_attempt_on_the_last_save(
    client, pool, practice_page
) -> None:
    aid = start(client)["attempt"]["id"]
    with pool.connection() as c:
        claims.retire_region(c, REGS[0])
    answers = [put(client, aid, reg, text=KEYS[reg]).json() for reg in REGS[1:]]
    assert [a["attempt"]["state"] for a in answers] == ["active"] * 3 + ["ended"]


def test_removing_an_untried_practice_page_returns_it_to_the_review(
    client, pool, practice_page, pg_url, monkeypatch, capsys
) -> None:
    def states() -> dict[int, str]:
        pages = client.get("/api/pages", headers=as_("alice")).json()
        return {p["page"]: p["state"] for p in pages}

    assert states()[PAGE] == "practice"
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["remove-practice", str(PAGE)])
    assert json.loads(capsys.readouterr().out) == {"page": PAGE, "keys": len(LINES)}
    # an ordinary page again: its lines are consensus with no audit number, so it has no
    # line to check this round (closed to a claim by number) until one is flagged
    assert states()[PAGE] == "closed"
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'flagged' WHERE page = %s", (PAGE,))
    assert states()[PAGE] == "free"
    with pool.connection() as c:
        assert practice.pages(c, TON) == []
        assert c.execute("SELECT count(*) AS n FROM practice_key").fetchone()["n"] == 0
    # no practice pages left: dora waits, as before any were loaded
    assert me(client)["state"] == "none"
    with pool.connection() as c, pytest.raises(NotFound):
        practice.remove(c, PAGE, TON)  # not a practice page any more


def test_a_practice_page_tried_or_in_an_open_set_is_not_removed(
    client, pool, practice_page, seeded
) -> None:
    more_pages(pool, seeded, 531)
    start(client)
    with pool.connection() as c, pytest.raises(Conflict, match="1 attempt.*history"):
        practice.remove(c, PAGE, TON)
    with pool.connection() as c, pytest.raises(Conflict, match="open practice set"):
        practice.remove(c, 531, TON)  # untried, but the second page of dora's set
    with pool.connection() as c:
        assert practice.pages(c, TON) == [PAGE, 531]


# ------------------------------------------------------------------ promoted pages


def _reviewed_521(client) -> None:
    """p521 done in pass A by alice: line 1 typed, line 2 marked illegible."""
    cid = client.post("/api/claims", json={"page": 521}, headers=as_("alice")).json()
    cid = cid["claim"]["id"]
    for n, (text, status) in enumerate((("Ա.", "done"), ("", "illegible")), 1):
        body = {"client_id": str(uuid.uuid4()), "text": text, "status": status}
        r = client.put(f"/api/claims/{cid}/lines/{region(521, n)}", json=body, headers=as_("alice"))
        assert r.status_code == 200, r.text


def _problems(c, page: int) -> list[str]:
    return cli.promote_practice(c, None, [page])[0]["problems"]


def test_promote_practice_writes_the_final_text_and_loads_once_rechecked(
    client, pool, practice_page, pg_url, monkeypatch, capsys
) -> None:
    _reviewed_521(client)
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["promote-practice", "--check"])
    checked = {e["page"]: e for e in map(json.loads, capsys.readouterr().out.splitlines())}
    assert checked == {  # the only page with a done pass-A claim
        521: {
            "page": 521,
            "lines": 2,
            "keys": 1,
            "left_out": {"illegible": 1},
            "problems": [],
            "written": None,
        }
    }
    folder = practice_page / "practice"
    assert not (folder / "page_521.json").exists()  # a check writes nothing
    cli.main(["promote-practice", "521", "--transcriptions", str(practice_page)])
    assert json.loads(capsys.readouterr().out)["written"] == str(folder / "page_521.json")
    text = (folder / "page_521.json").read_text(encoding="utf-8")
    assert text == jsonfmt.dumps(json.loads(text))  # the transcriptions' format, one per line
    recs = json.loads(text)
    assert recs[region(521, 1)] | {"at": None} == {
        "text": "Ա․",
        "status": "done",
        "at": None,
        "by": "promote-practice",
        "prefill": "Ա",
        "typed_as": "p521.001",
        "promoted": {"final_status": "single"},
    }
    assert recs[region(521, 2)]["status"] == "illegible" and recs[region(521, 2)]["text"] is None
    write_verify(folder, 521, recs)
    with pool.connection() as c, pytest.raises(SeedError, match="--rechecked"):
        cli.load_practice(c, practice_page, [521], add=True)
    with pool.connection() as c:
        got = cli.load_practice(c, practice_page, [521], add=True, rechecked="each line on the scan")
        page = c.execute("SELECT * FROM practice_page WHERE page = 521").fetchone()
        keys = [r["region"] for r in c.execute("SELECT region FROM practice_key WHERE page = 521")]
    assert got == {"pages": 1, "keys": 1, "left_out": 1}
    assert (page["source"], page["ord"]) == ("promoted", 1)
    assert page["rechecked"]["note"] == "each line on the scan"
    assert keys == [region(521, 1)]
    with pool.connection() as c:  # a promoted page is a practice page now
        assert _problems(c, 521) == ["already a practice page"]


def test_a_promoted_key_must_still_be_the_final_text(client, pool, practice_page) -> None:
    _reviewed_521(client)
    with pool.connection() as c:
        cli.promote_practice(c, practice_page, [521])
    folder = practice_page / "practice"
    recs = json.loads((folder / "page_521.json").read_text())
    recs[region(521, 1)]["text"] = "Ա"  # not the line's final text
    (folder / "page_521.json").write_text(json.dumps(recs, ensure_ascii=False))
    write_verify(folder, 521, recs)
    with (
        pool.connection() as c,
        pytest.raises(SeedError, match="p521.001: key differs from the line's final text"),
    ):
        cli.load_practice(c, practice_page, [521], add=True, rechecked="checked")


def test_promote_practice_refuses_a_page_with_open_items_or_no_review(
    client, pool, practice_page
) -> None:
    with pool.connection() as c:
        assert _problems(c, 522) == ["no done pass-A claim"]
    _p520_with_items(client, pool)
    with pool.connection() as c:
        assert _problems(c, 520) == ["2 open adjudication item(s)", "p520.003: no final text"]


def _promoted_521(client, pool, practice_page) -> Path:
    """p521 reviewed, promoted and loaded; the practice folder."""
    _reviewed_521(client)
    with pool.connection() as c:
        cli.promote_practice(c, practice_page, [521])
    folder = practice_page / "practice"
    write_verify(folder, 521, json.loads((folder / "page_521.json").read_text()))
    with pool.connection() as c:
        cli.load_practice(c, practice_page, [521], add=True, rechecked="each line")
    return folder


def test_a_promoted_key_fixed_after_a_flag_reloads_and_can_be_ruled_fixed(
    client, pool, practice_page
) -> None:
    """#154 review: once a promoted page is a practice page its final text is its key, so
    a reload of a fixed key rests on the verdicts and --rechecked, not the final text;
    then key-fixed can be ruled. Here the set failed at once (the page's one line); the
    ruling re-scores it and it reopens."""
    folder = _promoted_521(client, pool, practice_page)
    with pool.connection() as c:  # PAGE practised already, so 521 is dora's next page
        c.execute("UPDATE practice_page SET ord = -1 WHERE page = 521")
    pkg = start(client)
    assert pkg["attempt"]["page"] == 521
    aid, reg = pkg["attempt"]["id"], region(521, 1)
    assert not put(client, aid, reg, text="Բ․").json()["feedback"]["correct"]
    assert dispute(client, aid, reg).status_code == 200
    recs = json.loads((folder / "page_521.json").read_text())
    recs[reg]["text"] = "Բ․"  # the fix
    (folder / "page_521.json").write_text(json.dumps(recs, ensure_ascii=False))
    write_verify(folder, 521, recs)
    assert set_state(pool, aid) == "failed"  # p521's one line: the page ended, the set failed
    with pool.connection() as c:
        assert cli.load_practice(c, practice_page, [521], add=True, rechecked="fixed")["keys"] == 1
        (d,) = practice.disputes(c)
        # failed before its second page began; re-scored, it reopens (maintainer, 2026-12-15)
        assert practice.rule(c, d["id"], "key-fixed")["set_state"] == "active"
    st = me(client)
    assert (st["state"], st["failed_sets"], st["next"], st["set"]["n"]) == ("todo", 0, PAGE, 1)


def test_load_practice_refuses_dropping_a_key_from_a_tried_page_and_mixed_records(
    client, pool, practice_page, seeded
) -> None:
    aid = start(client)["attempt"]["id"]
    put(client, aid, REGS[0], text=KEYS[REGS[0]])
    illegible = {"text": None, "status": "illegible", "prefill": None}
    root = key_files(seeded / "drop", records={REGS[1]: illegible})
    with (
        pool.connection() as c,
        pytest.raises(SeedError, match=re.escape("p530: 1 key(s) would be dropped")),
    ):
        cli.load_practice(c, root, [PAGE])
    mixed = {"text": KEYS[REGS[2]], "status": "done", "prefill": None, "promoted": {}}
    mixed["promoted"] = {"final_status": "single"}
    root = key_files(seeded / "mixed", records={REGS[2]: mixed})
    with (
        pool.connection() as c,
        pytest.raises(SeedError, match="p530: some records promoted and some typed"),
    ):
        cli.load_practice(c, root, [PAGE], rechecked="x")


def test_promote_practice_leaves_gold_out_and_refuses_a_typed_key_or_a_known_item(
    client, pool, practice_page
) -> None:
    _reviewed_521(client)
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, 'Ա')", (region(521, 1),))
        (got,) = cli.promote_practice(c, None, [521])
    assert (got["keys"], got["left_out"], got["problems"]) == (0, {"gold": 1, "illegible": 1}, [])
    (practice_page / "practice" / "page_521.json").write_text(
        json.dumps({region(521, 1): {"text": "Ա", "status": "done", "prefill": None}})
    )
    with pool.connection() as c:
        alice = contributor(pool, "alice")["id"]
        c.execute(
            "INSERT INTO known_item (region, contributor, type, at, original, planted) "
            "VALUES (%s, %s, 'confusable', '{}', 'Ա', 'Բ')",
            (region(521, 1), alice),
        )
        (got,) = cli.promote_practice(c, practice_page, [521])
    assert got["problems"] == ["1 unanswered known-answer item(s)", "page_521.json holds a key typed blank"]
    assert got["written"] is None


def test_promote_practice_writes_outside_this_repo_only(pool, practice_page) -> None:
    with pool.connection() as c, pytest.raises(SeedError, match="inside this public repo"):
        cli.promote_practice(c, Path(__file__).resolve().parents[2] / "data", [521])


# ------------------------------------------------------------------ the export and the bound


def test_keys_are_the_final_text_and_leave_the_groups(
    client, pool, practice_page, tmp_path
) -> None:
    from test_labeler_export import plan_file, run

    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))
        c.execute("UPDATE region SET grp = 'consensus' WHERE page = 520")
    all_right(client, start(client))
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
    assert tries[0]["state"] == "ended" and len(tries[0]["saves"]) == len(LINES)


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


def test_the_schema_stops_an_attempt_from_before_sets(client, pool, practice_page) -> None:
    """An attempt open when sets arrived (no set) is stopped by the schema, as no try,
    and an attempt from before that ended keeps its state (maintainer, 2026-12-15).
    Applying it again changes nothing. Its page, saved on, is practised."""
    aid = start(client)["attempt"]["id"]
    put(client, aid, REGS[0], text=KEYS[REGS[0]])
    with pool.connection() as c:
        c.execute("UPDATE practice_attempt SET set_id = NULL WHERE id = %s", (aid,))
        c.execute("DELETE FROM practice_set")
        c.execute(
            "INSERT INTO practice_attempt (contributor, book, page, n, state, ended_at) "
            "SELECT contributor, book, page, 0, 'failed', now() FROM practice_attempt "
            "WHERE id = %s",
            (aid,),
        )
        db.apply_schema(c)
        db.apply_schema(c)
        rows = c.execute("SELECT state, set_id FROM practice_attempt ORDER BY id").fetchall()
    assert [(r["state"], r["set_id"]) for r in rows] == [("stopped", None), ("failed", None)]
    assert me(client)["state"] == "waiting"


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
        # the rows added: R1's known_rate and G2's grown_share ("R1 design", Parts 1b
        # and 3), seeded where they are missing
        for added in (("known_rate", 0.1), ("grown_share", 0.5)):
            assert added in after["config"]
            after["config"].remove(added)
        assert {t: len(v) for t, v in after.items()} == {t: len(v) for t, v in before.items()}
        for t in tables:  # the book key adds a column at the end of page, region and claim
            if t != "contributor":
                assert [r[: len(b)] for r, b in zip(after[t], before[t])] == before[t], t
        andy = c.execute("SELECT * FROM contributor WHERE uid = 'andy'").fetchone()
        cols = [d.name for d in c.execute("SELECT * FROM contributor LIMIT 0").description]
        assert dict(zip(cols, andy))["trust"] == "trained"
        assert tuple(andy)[: len(before["contributor"][0])] == tuple(before["contributor"][0])
        c.execute("INSERT INTO contributor (uid, first_name) VALUES ('dora', 'Dora')")
        assert c.execute("SELECT trust FROM contributor WHERE uid = 'dora'").fetchone()[0] == (
            "practice"
        )
