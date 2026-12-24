"""Requeuing the pages a failed provisional check lists (``labeler.requeue``,
``labeler.cli requeue-provisional``; docs/backlog/second_book.md, section 4 and step 5):
the dry run and ``--execute``, a second run, pages others built on, what the export and
the catch rate read after, the Տօնացոյց's export, and the schema.

The Ճաշոց here is ``test_labeler_trust_per_book``'s ``books``: made-up lines, no real
ones. Dora, trained on the Տօնացոյց, passes the Ճաշոց's one-page set and fails her check
on pp.540 and 541."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import psycopg
import pytest
from labeler_fixtures import as_
from test_labeler_export import done_page_520, plan_file
from test_labeler_trust_per_book import (  # noqa: F401 (books: a fixture)
    CH,
    TON,
    _id,
    alerts,
    books,
    ch,
    choose,
    provisional,
    work,
)

from labeler import adjudicate, cli, db, requeue
from labeler import export as ex
from labeler.errors import Invalid, NotFound

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def failed(client, pool, books) -> int:  # noqa: F811
    """Dora's failed check, pp.540 and 541 listed: its alert's id."""
    provisional(client)
    work(client, "dora", 540, caught=0)
    work(client, "dora", 541, caught=1)
    (a,) = alerts(pool, requeue.FAILED)
    assert [p["page"] for p in a["detail"]["pages"]] == [540, 541]
    return a["id"]


def run(monkeypatch, pg_url: str, capsys, *args: str) -> tuple[list[dict], dict]:
    """``requeue-provisional`` on the command line: its page lines and its summary."""
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["requeue-provisional", *args])
    *pages, summary = (json.loads(ln) for ln in capsys.readouterr().out.splitlines())
    return pages, summary


def states(pool) -> dict[int, str]:
    """Dora's Ճաշոց claims' states by page, released ones left out."""
    with pool.connection() as c:
        return {
            r["page"]: r["state"]
            for r in c.execute(
                "SELECT c.page, c.state FROM claim c JOIN contributor k ON k.id = c.contributor "
                "WHERE k.uid = 'dora' AND c.book = %s AND c.state <> 'released'",
                (CH,),
            )
        }


def finals(pool, page: int) -> list[tuple[str, str]]:
    with pool.connection() as c:
        st = ex.read_state(c, CH)
        out = ex.finals_of(st)
        return [(out[r["region"]]["status"], out[r["region"]]["text"])
                for r in st.regions if r["page"] == page]


def test_a_dry_run_changes_nothing_and_execute_requeues(
    client, pool, failed, pg_url: str, monkeypatch, capsys
) -> None:
    pages, summary = run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy")
    assert [(p["page"], p["page_number"], p["pass"], p["outcome"]) for p in pages] == [
        (540, "534", "A", "to requeue"), (541, "535", "A", "to requeue"),
    ]
    assert all(p["open_items"] == 0 and p["open_reports"] == 0 for p in pages)
    assert summary["dry_run"] and summary["executed"] is False
    assert (summary["alerts"], summary["book"], summary["counts"]) == (
        [failed], CH, {"to requeue": 2},
    )
    assert states(pool) == {540: "done", 541: "done"}
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM requeue").fetchone()["n"] == 0

    pages, summary = run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy",
                         "--note", "failed check", "--execute")
    assert [p["outcome"] for p in pages] == ["requeued", "requeued"]
    assert "dry_run" not in summary and summary["counts"] == {"requeued": 2}
    assert states(pool) == {540: "requeued", 541: "requeued"}
    with pool.connection() as c:
        rows = c.execute("SELECT r.*, c.page FROM requeue r JOIN claim c ON c.id = r.claim "
                         "ORDER BY c.page").fetchall()
        assert [(r["page"], r["alert"], r["admin"], r["note"]) for r in rows] == [
            (540, failed, _id(pool, "andy"), "failed check"),
            (541, failed, _id(pool, "andy"), "failed check"),
        ]
        assert all(p["requeued_at"] is not None for p in c.execute(
            "SELECT requeued_at FROM page WHERE book = %s AND page IN (540, 541)", (CH,)))
        # her saves and plants stay recorded
        assert c.execute("SELECT count(*) AS n FROM submission s JOIN claim c ON c.id = s.claim "
                         "WHERE c.state = 'requeued'").fetchone()["n"] == 4
        assert c.execute("SELECT count(*) AS n FROM plant p JOIN claim c ON c.id = p.claim "
                         "WHERE c.state = 'requeued'").fetchone()["n"] == 4


def test_a_second_run_changes_nothing(client, pool, failed, pg_url, monkeypatch, capsys) -> None:
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    with pool.connection() as c:
        before = (c.execute("SELECT * FROM requeue ORDER BY id").fetchall(),
                  c.execute("SELECT page, requeued_at FROM page ORDER BY book, page").fetchall())
    for args in (("--alert", str(failed)), ("--contributor", "dora", "--book", CH)):
        pages, summary = run(monkeypatch, pg_url, capsys, *args, "--by", "andy", "--execute")
        assert [p["outcome"] for p in pages] == ["already requeued"] * 2
        assert summary["counts"] == {"already requeued": 2}
    with pool.connection() as c:
        assert (c.execute("SELECT * FROM requeue ORDER BY id").fetchall(),
                c.execute("SELECT page, requeued_at FROM page ORDER BY book, page").fetchall()
                ) == before


def test_a_page_someone_built_on_is_refused(client, pool, failed, pg_url, monkeypatch,
                                             capsys) -> None:
    """A pass-B claim on p540, a decision on a line of p541: both refused and listed,
    nothing written. By contributor and book, which finds the same alert."""
    with pool.connection() as c:
        c.execute("INSERT INTO claim (book, page, pass, contributor, lease_until) "
                  "VALUES (%s, 540, 'B', %s, now() + interval '1 hour')", (CH, _id(pool, "carol")))
        c.execute(
            "INSERT INTO decision (client_id, item, region, contributor, choice, text, "
            "raw_text, fix) VALUES (%s, 'report:0', %s, %s, 'typed', 'x', 'x', false)",
            (str(uuid.uuid4()), ch(541, 1), _id(pool, "alice")),
        )
    pages, summary = run(monkeypatch, pg_url, capsys, "--contributor", "dora", "--book", CH,
                         "--by", "andy", "--execute")
    assert [(p["page"], p["outcome"], p["reasons"]) for p in pages] == [
        (540, "refused", ["pass B has started on it"]),
        (541, "refused", ["1 decision on its lines"]),
    ]
    assert summary["alerts"] == [failed] and summary["counts"] == {"refused": 2}
    assert states(pool) == {540: "done", 541: "done"}
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM requeue").fetchone()["n"] == 0
        c.execute("INSERT INTO release (name, kind, book, pages) VALUES ('r1', 'release', %s, "
                  "'{540}')", (CH,))
        c.execute("DELETE FROM claim WHERE pass = 'B'")
        c.execute("DELETE FROM decision")
        got = requeue.requeue(c, by=_id(pool, "andy"), alert=failed)
    assert [(p["page"], p["outcome"], p.get("reasons")) for p in got["pages"]] == [
        (540, "refused", ["published in release r1"]), (541, "to requeue", None),
    ]


def test_after_a_requeue_the_page_is_free_and_her_work_counts_nowhere(
    client, pool, failed, pg_url, monkeypatch, capsys
) -> None:
    """Her lines read as the machine's again, her plants leave the book's catch rate but
    stay in her own record, and the page is served first, to someone else."""
    assert {s for s, _ in finals(pool, 540)} == {"single"}
    with pool.connection() as c:
        rate = adjudicate.plant_counts(c, book=CH)
        mine = c.execute("SELECT count(*) AS n FROM plant p JOIN claim c ON c.id = p.claim "
                         "WHERE c.contributor = %s", (_id(pool, "dora"),)).fetchone()["n"]
    assert sum(n for _, n in rate.values()) == 4
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    for page in (540, 541):
        assert {s for s, _ in finals(pool, page)} == {"machine"}
    with pool.connection() as c:
        st = ex.read_state(c, CH)
        assert {s["claim_state"] for s in st.subs[ch(540, 1)]} == {"requeued"}  # still read
        assert not {ch(p, n) for p in (540, 541) for n in (1, 2)} & set(st.package)
        assert sum(n for _, n in adjudicate.plant_counts(c, book=CH).values()) == 0
        assert c.execute(
            "SELECT count(*) AS n FROM (SELECT * FROM plant) w JOIN claim c ON c.id = w.claim "
            "WHERE c.contributor = %s", (_id(pool, "dora"),)
        ).fetchone()["n"] == mine
    choose(client, "alice", CH)
    r = client.post("/api/claims", json={}, headers=as_("alice"))
    assert r.status_code == 200 and r.json()["claim"]["page"] == 540, r.text


def test_the_tonatsoyts_export_is_unchanged(client, pool, failed, tmp_path: Path, pg_url,
                                            monkeypatch, capsys) -> None:
    """A done Տօնացոյց page, exported before and after the Ճաշոց's requeue: the same
    bytes, file by file."""
    done_page_520(client, pool)
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path))

    def export(name: str) -> dict[str, bytes]:
        out, private = tmp_path / name / "out", tmp_path / name / "private"
        with pool.connection() as c:
            ex.export(c, out, private, tmp_path / "plan.json", repo=REPO, book=TON)
        return {str(f.relative_to(tmp_path / name)): f.read_bytes()
                for f in sorted((tmp_path / name).rglob("*")) if f.is_file()}

    before = export("before")
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    after = export("after")
    assert after == before and any(k.startswith("out/page_520") for k in before)


def test_what_is_refused_before_anything_is_read(client, pool, failed) -> None:
    andy, dora = _id(pool, "andy"), _id(pool, "dora")
    with pool.connection() as c:
        with pytest.raises(Invalid, match="run by an admin"):
            requeue.requeue(c, by=dora, alert=failed)
        with pytest.raises(Invalid, match="name a failed check's alert"):
            requeue.requeue(c, by=andy, alert=failed, contributor=dora, book=CH)
        with pytest.raises(Invalid, match="name a failed check's alert"):
            requeue.requeue(c, by=andy)
        with pytest.raises(NotFound, match="no alert 999"):
            requeue.requeue(c, by=andy, alert=999)
        with pytest.raises(Invalid, match=f"about {CH}, not {TON}"):
            requeue.requeue(c, by=andy, alert=failed, book=TON)
        with pytest.raises(NotFound, match="no 'provisional check failed' alert"):
            requeue.requeue(c, by=andy, contributor=dora, book=TON)
        other = c.execute("INSERT INTO alert (kind, contributor, book) VALUES "
                          "('plant misses', %s, %s) RETURNING id", (dora, CH)).fetchone()["id"]
        with pytest.raises(Invalid, match="a 'plant misses' alert"):
            requeue.requeue(c, by=andy, alert=other)


def test_the_schema_widens_the_claim_state_once(pool, seeded) -> None:
    """A second application keeps the widened check (the same constraint, not made
    again), and a claim takes ``requeued``."""
    with pool.connection() as c:
        oid = c.execute("SELECT oid::int AS o FROM pg_constraint "
                        "WHERE conname = 'claim_state_check'").fetchone()["o"]
        db.apply_schema(c)
        assert c.execute("SELECT oid::int AS o FROM pg_constraint "
                         "WHERE conname = 'claim_state_check'").fetchone()["o"] == oid
        assert "'requeued'" in c.execute(
            "SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
            "WHERE conname = 'claim_state_check'").fetchone()["d"]
        add = ("INSERT INTO claim (book, page, pass, contributor, state, lease_until) "
               "SELECT %s, 520, 'A', id, %s, now() FROM contributor WHERE uid = 'alice'")
        c.execute(add, (TON, "requeued"))
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(add, (TON, "gone"))


def test_the_items_opened_from_her_saves_close(
    client, pool, books, pg_url, monkeypatch, capsys  # noqa: F811
) -> None:
    """p540's first line an audit line, which Dora changes: an open adjudication item,
    counted by the dry run, gone once the page is requeued."""
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0 WHERE region = %s",
                  (ch(540, 1),))
    provisional(client)
    r = client.post("/api/claims", json={"page": 540}, headers=as_("dora"))
    cid = r.json()["claim"]["id"]
    for i, ln in enumerate(r.json()["lines"]):
        body = {"text": "Չորս տէրն։"} if ln["region"] == ch(540, 1) else {
            "key": ln["options"][0]["key"]}
        r = client.put(f"/api/claims/{cid}/lines/{ln['region']}", headers=as_("dora"),
                       json={**body, "client_id": str(uuid.uuid4())})
        assert r.status_code == 200, r.text
    work(client, "dora", 541, caught=0)
    (a,) = alerts(pool, requeue.FAILED)
    with pool.connection() as c:
        assert [it["page"] for it in adjudicate.items(c) if it["book"] == CH] == [540]
    pages, _ = run(monkeypatch, pg_url, capsys, "--alert", str(a["id"]), "--by", "andy")
    assert [p["open_items"] for p in pages] == [1, 0]
    run(monkeypatch, pg_url, capsys, "--alert", str(a["id"]), "--by", "andy", "--execute")
    with pool.connection() as c:
        assert [it for it in adjudicate.items(c) if it["book"] == CH] == []
