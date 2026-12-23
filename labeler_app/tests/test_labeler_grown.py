"""Grown checks, G1 (docs/phase_12_hosted_labeler.md, "R1 design", Part 3; maintainer,
2026-12-23): the lines whose admin's pass-A save matched none of the readings shown,
written to the private transcriptions to be checked on their crops, and loaded once
verified. The texts here are made up."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from grabar_shared import jsonfmt
from grabar_shared import practice as pv
from grabar_shared.text import fold
from labeler_fixtures import as_, region
from test_labeler_trusted import _sql

from labeler import cli, db, grown, known
from labeler.bundle import SeedError

ANSWER = fold("Եւ ասէ ցնոսա զայս։")
W1 = fold("Եւ ասե ցնոսա զայս։")  # one letter from the answer
W2 = fold("Եվ ասէ ցնոսա զայս։")
W3 = fold("Եվ ասե ցնոսա զայա։")  # farthest
ONE = fold("Որ էր ՚ի սկզբանէ։")  # p520.002's only reading, wrong
ONE_ANSWER = fold("Որ էր ՚ի սկզբանէն։")
R1, R2, R3 = region(520, 1), region(520, 2), region(520, 3)


def _save(client, cid: int, reg: str, who: str, **body) -> dict:
    body = {"client_id": str(uuid.uuid4()), **body}
    r = client.put(f"/api/claims/{cid}/lines/{reg}", json=body, headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def _claim(client, page: int, who: str) -> int:
    r = client.post("/api/claims", json={"page": page}, headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()["claim"]["id"]


@pytest.fixture
def reviewed(client, pool) -> None:
    """p520 done in pass A by alice, an admin: line 1 shown three wrong readings and typed
    right (it qualifies), line 2 shown its one wrong reading and typed right (one wrong
    reading: no item), line 3 shown nothing and typed. p521 done by bob, not an admin:
    line 1 typed off its prefill, line 2 picked."""
    _sql(pool, "UPDATE contributor SET role = 'admin' WHERE uid = 'alice'")
    readings = {
        R1: (W1, {"trio": {"argon": W1, "opus": W2, "gpt": W1}, "engines": {"t": W3}}),
        R2: (ONE, {"trio": {"argon": ONE}, "engines": {"t": ONE}}),
    }
    for reg, (prefill, r) in readings.items():
        _sql(pool, "UPDATE region SET prefill = %s, readings = %s WHERE region = %s",
             prefill, json.dumps(r), reg)
    cid = _claim(client, 520, "alice")
    _save(client, cid, R1, "alice", text=ANSWER)
    _save(client, cid, R2, "alice", text=ONE_ANSWER)
    assert _save(client, cid, R3, "alice", text="Գ")["claim_state"] == "done"
    cid = _claim(client, 521, "bob")
    _save(client, cid, region(521, 1), "bob", text="Գ")
    pkg = client.get(f"/api/claims/{cid}", headers=as_("bob")).json()
    line = next(x for x in pkg["lines"] if x["region"] == region(521, 2))
    _save(client, cid, region(521, 2), "bob", key=line["options"][0]["key"])


def _candidates(pool) -> dict[str, list[str]]:
    with pool.connection() as c:
        return {e["line_id"]: e["problems"] for e in grown.candidates(c, "tonatsoyts")}


def test_the_n_nearest_wrong_readings_distinct_and_the_first_on_a_tie() -> None:
    r = {"trio": {"a": W1, "b": W2, "c": W1, "d": ANSWER}, "engines": {"t": W3, "u": None}}
    assert known.wrong_readings(r, ANSWER, 2) == [W1, W2]
    assert known.wrong_readings(r, ANSWER, 5) == [W1, W2, W3]
    assert known.wrong_reading(r, ANSWER) == W1
    assert known.wrong_readings({"trio": {"a": ANSWER}}, ANSWER, 2) == []


def test_what_was_shown_is_the_options_with_their_plant_undone_or_every_reading() -> None:
    save = {"options": [{"key": "k1", "text": "Աբգ"}, {"key": "k2", "text": "Աբդ"}],
            "plant_at": {"k1": 1, "k2": 1}, "original": "բ", "planted": "պ"}
    planted = {**save, "options": [{"key": "k1", "text": "Ապգ"}, {"key": "k2", "text": "Ապդ"}]}
    assert grown._shown(planted, {}) == ["Աբգ", "Աբդ"]
    assert grown._shown({**save, "plant_at": None, "planted": None}, {}) == ["Աբգ", "Աբդ"]
    blank = {"options": [], "plant_at": None, "original": None, "planted": None}
    assert grown._shown(blank, {"trio": {"a": "Ա"}, "engines": {"t": "Բ", "u": None}}) == [
        "Ա", "Բ"]


def test_which_lines_qualify_and_why_the_rest_dont(client, pool, reviewed) -> None:
    assert _candidates(pool) == {
        "p520.001": [],
        "p520.002": ["fewer than two distinct wrong readings"],
        "p520.003": ["fewer than two distinct wrong readings"],
        "p521.001": ["not an admin's save", "fewer than two distinct wrong readings"],
    }  # p521.002 was picked: a reading shown
    _sql(pool, "INSERT INTO gold (region, answer) VALUES (%s, %s)", R1, ANSWER)
    (sub,) = _sql(pool, "SELECT max(id) AS id FROM submission WHERE region = %s", R1)
    _sql(pool, "INSERT INTO typo_mark (submission, n, word, count, printed, intended, "
         "intended_raw) VALUES (%s, 0, 0, 1, 'Եւ', 'Եվ', 'Եվ')", sub["id"])
    _sql(pool, "INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 520, 0)")
    assert _candidates(pool)["p520.001"] == ["gold", "on a practice page", "a typo mark"]


def test_grow_checks_check_prints_ids_and_reasons_never_text(
    client, pool, reviewed, pg_url, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["grow-checks", "--check"])
    out = capsys.readouterr().out
    *lines, total = [json.loads(x) for x in out.splitlines()]
    assert total == {"candidates": 4, "qualify": 1, "written": []}
    assert lines[0] == {"page": 520, "line_id": "p520.001", "problems": []}
    for text in (ANSWER, ONE_ANSWER, W1, "Գ"):
        assert text not in out


def _write(pool, transcriptions: Path) -> list[str]:
    with pool.connection() as c:
        return grown.write(c, transcriptions, cli.REPO, "tonatsoyts")[1]


def _verify(folder: Path, page: int, recs: dict, verdict: str = "agree") -> None:
    rows = [pv.header(page)] + [
        {"region": reg, "key_sha256": pv.key_version(rec["text"]), "verdict": verdict,
         "note": "" if verdict == "agree" else "why", "at": "2026-12-23T10:00:00+00:00"}
        for reg, rec in recs.items()
    ]
    (folder / f"verify_{page}.jsonl").write_text(jsonfmt.jsonl(rows), encoding="utf-8")


def _load(pool, transcriptions: Path) -> dict:
    with pool.connection() as c:
        return grown.load(c, transcriptions, cli.REPO, "tonatsoyts")


def test_the_qualifying_lines_are_written_verified_and_loaded(
    client, pool, reviewed, tmp_path
) -> None:
    root = tmp_path / "transcriptions"
    root.mkdir()
    folder = root / "grown"
    assert _write(pool, root) == [str(folder / "page_520.json")]  # p520 only
    text = (folder / "page_520.json").read_text(encoding="utf-8")
    assert text == jsonfmt.dumps(json.loads(text))  # the transcriptions' format
    recs = json.loads(text)
    (sub,) = _sql(pool, "SELECT max(id) AS id FROM submission WHERE region = %s", R1)
    assert list(recs) == [R1] and recs[R1] | {"at": None} == {
        "text": ANSWER, "status": "done", "at": None, "by": "grow-checks", "prefill": W1,
        "typed_as": "p520.001", "grown": {"submission": sub["id"], "final_status": "single"},
    }
    with pytest.raises(SeedError, match="no verify_520.jsonl"):
        _load(pool, root)
    _verify(folder, 520, recs, "unsure")
    with pytest.raises(SeedError, match=r"p520.001: not verified \(unsure\)"):
        _load(pool, root)
    _verify(folder, 520, recs)
    assert _load(pool, root) == {"pages": 1, "answers": 1, "withdrawn": 0}
    (row,) = _sql(pool, "SELECT * FROM grown_answer")
    assert (row["region"], row["book"], row["page"], row["answer"], row["raw"]) == (
        R1, "tonatsoyts", 520, ANSWER, ANSWER)
    assert (row["submission"], row["source"], row["withdrawn"]) == (
        sub["id"], "grown/page_520.json", None)
    assert row["verified"]["verdict"] == "agree"
    assert _load(pool, root)["answers"] == 1  # loading again: the same row
    assert len(_sql(pool, "SELECT * FROM grown_answer")) == 1


def test_a_record_retyped_or_no_longer_qualifying_is_refused(
    client, pool, reviewed, tmp_path
) -> None:
    root = tmp_path / "t"
    root.mkdir()
    _write(pool, root)
    folder = root / "grown"
    recs = json.loads((folder / "page_520.json").read_text(encoding="utf-8"))
    recs[R1]["text"] = W2  # not the line's final text
    (folder / "page_520.json").write_text(json.dumps(recs, ensure_ascii=False))
    _verify(folder, 520, recs)
    with pytest.raises(SeedError, match="p520.001: differs from the line's final text"):
        _load(pool, root)
    _write(pool, root)
    recs = json.loads((folder / "page_520.json").read_text(encoding="utf-8"))
    _verify(folder, 520, recs)
    _sql(pool, "INSERT INTO gold (region, answer) VALUES (%s, %s)", R1, ANSWER)
    with pytest.raises(SeedError, match=r"p520.001: no longer qualifies \(gold\)"):
        _load(pool, root)
    assert _sql(pool, "SELECT * FROM grown_answer") == []


@pytest.mark.parametrize("why", ["changed", "practice"])
def test_a_loaded_line_that_stops_qualifying_is_withdrawn_and_kept(
    client, pool, reviewed, tmp_path, why
) -> None:
    root = tmp_path / "t"
    root.mkdir()
    _write(pool, root)
    folder = root / "grown"
    _verify(folder, 520, json.loads((folder / "page_520.json").read_text(encoding="utf-8")))
    _load(pool, root)
    if why == "practice":
        _sql(pool, "INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 520, 0)")
    else:
        _sql(pool, "INSERT INTO gold (region, answer) VALUES (%s, %s)", R1, ANSWER)
    assert _write(pool, root) == [str(folder / "page_520.json")]  # emptied
    assert json.loads((folder / "page_520.json").read_text()) == {}
    assert _load(pool, root) == {"pages": 0, "answers": 0, "withdrawn": 1}
    (row,) = _sql(pool, "SELECT * FROM grown_answer")
    assert row["withdrawn"] == why and row["withdrawn_at"] is not None
    _sql(pool, "UPDATE grown_answer SET withdrawn = 'wrong'")
    assert _load(pool, root)["withdrawn"] == 0  # withdrawn once; 'wrong' stays


def test_the_answers_stay_outside_this_repo(pool) -> None:
    inside = Path(__file__).resolve().parents[2] / "data"
    with pool.connection() as c, pytest.raises(SeedError, match="inside this public repo"):
        grown.write(c, inside, cli.REPO, "tonatsoyts")
    with pool.connection() as c, pytest.raises(SeedError, match="inside this public repo"):
        grown.load(c, inside, cli.REPO, "tonatsoyts")


def test_the_schema_applies_again_over_grown_answers(client, pool, reviewed, tmp_path) -> None:
    root = tmp_path / "t"
    root.mkdir()
    _write(pool, root)
    folder = root / "grown"
    _verify(folder, 520, json.loads((folder / "page_520.json").read_text(encoding="utf-8")))
    _load(pool, root)
    with pool.connection() as c:
        db.apply_schema(c)
    assert len(_sql(pool, "SELECT * FROM grown_answer")) == 1
