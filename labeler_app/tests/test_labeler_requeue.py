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
from psycopg.rows import dict_row
from grabar_shared.text import fold
from labeler_fixtures import as_
from test_labeler_book_cli import plan_file
from test_labeler_export import done_page_520
from test_labeler_trust_per_book import (  # noqa: F401 (books: a fixture)
    AGREED,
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

from labeler import admin, adjudicate, claims, cli, db, grown, practice, requeue, typo_review
from labeler import export as ex
from labeler.errors import Invalid, NotFound

REPO = Path(__file__).resolve().parents[2]
TYPED = "Չորս տէրն։"  # a change of Dora's on p540's first line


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
    stay in her own record (``PERSON_PLANTS``, the plant-miss window), and the page is
    served first, to someone else."""
    dora = _id(pool, "dora")
    person = (f"SELECT w.* FROM {claims.PERSON_PLANTS} w WHERE w.contributor = %s "
              "ORDER BY w.claim, w.region")
    assert {s for s, _ in finals(pool, 540)} == {"single"}
    with pool.connection() as c:
        rate = adjudicate.plant_counts(c, book=CH)
        mine = c.execute(person, (dora,)).fetchall()
        window = claims.recent_plants(c, dora)
    assert sum(n for _, n in rate.values()) == 4
    assert len(mine) == 4 and sorted(window) == [False, False, False, True]
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    for page in (540, 541):
        assert {s for s, _ in finals(pool, page)} == {"machine"}
    with pool.connection() as c:
        st = ex.read_state(c, CH)
        assert not {ch(p, n) for p in (540, 541) for n in (1, 2)} & (set(st.subs) | set(st.package))
        assert sum(n for _, n in adjudicate.plant_counts(c, book=CH).values()) == 0
        assert c.execute(person, (dora,)).fetchall() == mine  # her own record keeps them
        assert claims.recent_plants(c, dora) == window
    choose(client, "alice", CH)
    r = client.post("/api/claims", json={}, headers=as_("alice"))
    assert r.status_code == 200 and r.json()["claim"]["page"] == 540, r.text
    assert r.json()["claim"]["id"] not in {q for q in _requeued(pool)}  # a fresh claim


def _requeued(pool) -> list[int]:
    with pool.connection() as c:
        return [r["claim"] for r in c.execute("SELECT claim FROM requeue ORDER BY claim")]


def _trained(pool, uid: str = "dora") -> None:
    with pool.connection() as c:
        practice.set_trust(c, _id(pool, uid), "trained", "cli", book=CH)


def test_the_person_never_gets_a_requeued_page_back(client, pool, failed, pg_url,
                                                    monkeypatch, capsys) -> None:
    """Trained again, Dora is refused p540 by number (it would resume her requeued claim
    and count her work again), and her next free page is another; a second run is
    still a no-op."""
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    _trained(pool)
    choose(client, "dora", CH)
    r = client.post("/api/claims", json={"page": 540}, headers=as_("dora"))
    assert r.status_code == 409 and "sent back from you" in r.json()["detail"], r.text
    assert states(pool) == {540: "requeued", 541: "requeued"}
    assert page_states(client, "dora") == {540: "closed", 541: "closed", 542: "free",
                                           543: "free"}
    r = client.post("/api/claims", json={}, headers=as_("dora"))
    assert r.status_code == 200 and r.json()["claim"]["page"] not in (540, 541), r.text
    pages, _ = run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy",
                   "--execute")
    assert [p["outcome"] for p in pages] == ["already requeued"] * 2


def _known(pool, page: int, uid: str) -> None:
    """A known-answer item of ``uid``'s, answered, on ``page``'s first line."""
    with pool.connection() as c:
        c.execute(
            "INSERT INTO known_item (region, contributor, type, at, original, planted, "
            "answered_at) VALUES (%s, %s, 'x', '{}', 'a', 'b', now())",
            (ch(page, 1), _id(pool, uid)),
        )


def done_count(client, who: str) -> int:
    """The book's pages done, as ``who``'s dashboard counts them."""
    return client.get("/api/progress", headers=as_(who)).json()["book"]["pages_done"]


def seen(client, who: str, page: int) -> tuple:
    """``who``'s page search entry for ``page`` and their claim of it by number, the
    page's own number taken out."""
    (entry,) = [p for p in client.get(f"/api/pages?q={page}", headers=as_(who)).json()
                if p["page"] == page]
    r = client.post("/api/claims", json={"page": page}, headers=as_(who))
    own = {k: v for k, v in entry.items() if k not in ("page", "page_number", "section_titles")}
    return own, r.status_code, r.json()["detail"].replace(str(page), "N")


DONE = ({"book": CH, "state": "done"}, 409, "page N is done")


def test_a_page_with_my_check_looks_done_to_me(client, pool, failed, pg_url, monkeypatch,
                                               capsys) -> None:
    """A requeue frees p540, which holds a known-answer item of Alice's (a trusted
    labeler): it is never served to her (``claims.CHECKED_PAGE``), and to her it looks as
    it did while its pass A was done. Every answer the API gives her about it is the one it
    gives about p542, which Bob has really done, her dashboard counts it done, and so
    while Bob labels it; to Bob it is free. Her other refusals keep their first reason's
    words: p543, its gold not typed and nothing to check, "isn't ready yet"; p541, once
    it has nothing to check, "has no lines to check in this round"."""
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'alice'")
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, NULL)", (ch(543, 1),))
        c.execute("UPDATE region SET grp = 'consensus', u_audit = NULL WHERE book = %s "
                  "AND page = 543", (CH,))
    _known(pool, 540, "alice")
    for who in ("alice", "bob"):
        choose(client, who, CH)
    assert done_count(client, "alice") == done_count(client, "bob") == 2  # 540, 541
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    assert (done_count(client, "alice"), done_count(client, "bob")) == (1, 0)  # 540 to her
    assert page_states(client, "bob")[540] == "free"
    work(client, "bob", 542, caught=1)
    r = client.post("/api/claims", json={}, headers=as_("alice"))
    assert r.status_code == 200 and r.json()["claim"]["page"] == 541, r.text
    client.post(f"/api/claims/{r.json()['claim']['id']}/release", headers=as_("alice"))
    assert seen(client, "alice", 540) == seen(client, "alice", 542) == DONE
    assert page_states(client, "alice") == {540: "done", 541: "free", 542: "done",
                                            543: "closed"}
    r = client.post("/api/claims", json={"page": 543}, headers=as_("alice"))
    assert r.status_code == 409 and r.json()["detail"] == "page 543 isn't ready yet", r.text
    choose(client, "dora", CH)
    assert page_states(client, "dora") == {540: "closed", 541: "closed", 542: "done",
                                           543: "closed"}  # no reason given
    assert all("why" not in p for p in client.get("/api/pages", headers=as_("dora")).json())
    r = client.post("/api/claims", json={"page": 540}, headers=as_("bob"))
    assert r.status_code == 200, r.text  # someone else, who now holds it
    assert page_states(client, "bob")[540] == "claimed"
    assert seen(client, "alice", 540) == DONE and done_count(client, "alice") == 2
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = NULL WHERE book = %s "
                  "AND page = 541", (CH,))
    r = client.post("/api/claims", json={"page": 541}, headers=as_("alice"))
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "page 541 has no lines to check in this round"
    assert page_states(client, "alice")[541] == "closed"


def test_a_page_with_my_grown_check_looks_done_to_me(client, pool, failed, pg_url,
                                                     monkeypatch, capsys) -> None:
    """A grown check goes through the same condition (``CHECKED_PAGE``): p541, freed by
    the requeue, is done to Alice, while p540, which holds no check of hers, is free to
    her."""
    with pool.connection() as c:
        sub = c.execute(
            "SELECT s.id FROM submission s JOIN claim c ON c.id = s.claim WHERE c.book = %s "
            "AND s.region = %s ORDER BY s.id DESC LIMIT 1", (CH, ch(541, 1)),
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO grown_answer (region, book, page, answer, raw, submission, source, "
            "verified) VALUES (%s, %s, 541, 'x', 'x', %s, 't', '{}')", (ch(541, 1), CH, sub),
        )
        c.execute("INSERT INTO grown_item (region, contributor) VALUES (%s, %s)",
                  (ch(541, 1), _id(pool, "alice")))
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    choose(client, "alice", CH)
    assert done_count(client, "alice") == 1
    assert seen(client, "alice", 541) == DONE
    assert page_states(client, "alice")[540] == "free"


def test_an_admin_is_told_why_a_page_is_closed(client, pool, failed, pg_url, monkeypatch,
                                               capsys) -> None:
    """Open a page, for admins: a page closed to them says why, every reason, a check of
    theirs included (checks aren't hidden from admins), and their claim by number is
    refused with the same reasons; their dashboard counts no check page done."""
    _known(pool, 540, "andy")
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, NULL)", (ch(543, 1),))
        c.execute("UPDATE region SET grp = 'consensus', u_audit = NULL WHERE book = %s "
                  "AND page IN (542, 543)", (CH,))
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    choose(client, "andy", CH)

    def why(who: str) -> dict[int, tuple]:
        return {p["page"]: (p["state"], p.get("why"))
                for p in client.get("/api/pages", headers=as_(who)).json()
                if p["page"] in (540, 541, 542, 543)}

    assert why("andy") == {
        540: ("closed", ["a check of yours is on it"]),
        541: ("free", None),
        542: ("closed", ["nothing to check this round"]),
        543: ("closed", ["its gold lines aren't typed yet", "nothing to check this round"]),
    }
    for page, detail in (
        (540, "a check of yours is on it"),
        (543, "its gold lines aren't typed yet; nothing to check this round"),
    ):
        r = client.post("/api/claims", json={"page": page}, headers=as_("andy"))
        assert r.status_code == 409 and r.json()["detail"] == (
            f"page {page} isn't open to you: {detail}"
        ), r.text
    assert done_count(client, "andy") == 0
    with pool.connection() as c:  # an admin whose work was requeued is told that too
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'dora'")
    assert why("dora")[541] == ("closed", ["requeued from you"])


def page_states(client, who: str) -> dict[int, str]:
    """The Ճաշոց's real pages as ``who``'s page search shows them."""
    return {p["page"]: p["state"] for p in client.get("/api/pages", headers=as_(who)).json()
            if p["page"] in (540, 541, 542, 543)}


def test_the_current_text_is_never_a_requeued_or_released_save(
    client, pool, books, pg_url, monkeypatch, capsys  # noqa: F811
) -> None:
    """``adjudicate._current`` (what a report or a decider's "current" option reads) takes
    only done claims' saves: after the requeue, p540's first line is the machine's again,
    so reporting Dora's text back is a real correction; a released claim's save (Alice's,
    on p541, one line of two saved) was never current either."""
    provisional(client)
    r = client.post("/api/claims", json={"page": 540}, headers=as_("dora"))
    cid = r.json()["claim"]["id"]
    for ln in r.json()["lines"]:
        body = {"text": TYPED} if ln["region"] == ch(540, 1) else {
            "key": ln["options"][0]["key"]}
        r = client.put(f"/api/claims/{cid}/lines/{ln['region']}", headers=as_("dora"),
                       json={**body, "client_id": str(uuid.uuid4())})
        assert r.status_code == 200, r.text
    work(client, "dora", 541, caught=0)
    (a,) = alerts(pool, requeue.FAILED)
    with pool.connection() as c:
        assert adjudicate._current(c, ch(540, 1)) == fold(TYPED)
    run(monkeypatch, pg_url, capsys, "--alert", str(a["id"]), "--by", "andy", "--execute")
    with pool.connection() as c:
        assert adjudicate._current(c, ch(540, 1)) == claims.machine(AGREED)
        # a report of her text is a real correction, not "the line's text already" (the
        # admin's route refuses a page not done, as a requeued one is: _file directly)
        andy = c.execute("SELECT * FROM contributor WHERE uid = 'andy'").fetchone()
        assert adjudicate._file(c, andy, cid, ch(540, 1), TYPED)["text"] == fold(TYPED)
    choose(client, "alice", CH)
    r = client.post("/api/claims", json={"page": 541}, headers=as_("alice"))
    ln = r.json()["lines"][0]
    r2 = client.put(f"/api/claims/{r.json()['claim']['id']}/lines/{ln['region']}",
                    headers=as_("alice"), json={"text": TYPED, "client_id": str(uuid.uuid4())})
    assert r2.status_code == 200, r2.text
    rel = client.post(f"/api/claims/{r.json()['claim']['id']}/release", headers=as_("alice"))
    assert rel.status_code == 200, rel.text
    with pool.connection() as c:
        assert adjudicate._current(c, ln["region"]) == claims.machine(AGREED)


def test_a_typo_verdict_refuses_and_a_decision_before_the_claim_does_not(
    client, pool, failed
) -> None:
    andy = _id(pool, "andy")
    with pool.connection() as c:
        c.execute("INSERT INTO typo_verdict (region, text, word, count, printed, intended, "
                  "verdict, class, admin) VALUES (%s, 'x', 0, 1, 'a', 'b', 'typo', "
                  "'inconsequential', %s)", (ch(541, 1), andy))
        c.execute(
            "INSERT INTO decision (client_id, item, region, contributor, choice, text, "
            "raw_text, fix, at) VALUES (%s, 'report:0', %s, %s, 'typed', 'x', 'x', false, "
            "now() - interval '1 day')", (str(uuid.uuid4()), ch(540, 1), andy))
        got = requeue.requeue(c, by=andy, alert=failed)
    assert [(p["outcome"], p.get("reasons")) for p in got["pages"]] == [
        ("to requeue", None), ("refused", ["1 typo verdict on its lines"]),
    ]


def test_a_held_item_of_hers_is_refused_once_requeued(
    client, pool, books, pg_url, monkeypatch, capsys  # noqa: F811
) -> None:
    """Alice holds the item opened from Dora's change on an audit line; once the page is
    requeued, her decision is refused (409) and nothing is decided."""
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0 WHERE region = %s",
                  (ch(540, 1),))
        c.execute("UPDATE config SET value = '0' WHERE key IN ('known_rate', 'grown_share')")
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'alice'")
    provisional(client)
    r = client.post("/api/claims", json={"page": 540}, headers=as_("dora"))
    cid = r.json()["claim"]["id"]
    for ln in r.json()["lines"]:
        body = {"text": TYPED} if ln["region"] == ch(540, 1) else {
            "key": ln["options"][0]["key"]}
        client.put(f"/api/claims/{cid}/lines/{ln['region']}", headers=as_("dora"),
                   json={**body, "client_id": str(uuid.uuid4())})
    work(client, "dora", 541, caught=0)
    (a,) = alerts(pool, requeue.FAILED)
    choose(client, "alice", CH)
    item = client.get("/api/pick/next", headers=as_("alice")).json()["item"]
    assert item is not None
    run(monkeypatch, pg_url, capsys, "--alert", str(a["id"]), "--by", "andy", "--execute")
    r = client.post(f"/api/pick/{item['id']}", headers=as_("alice"),
                    json={"key": item["options"][0]["key"], "client_id": str(uuid.uuid4())})
    assert r.status_code == 409 and "changed since it was shown" in r.json()["detail"], r.text
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM decision").fetchone()["n"] == 0


def test_the_admin_counts_and_queue_after_a_requeue(client, pool, failed, pg_url,
                                                    monkeypatch, capsys) -> None:
    """Dora's row counts her pages requeued, no longer done; a save of hers marked bad
    crop leaves the admin's queue, and a grown answer from a requeued save stops being
    its line's text (``grown.UNCHANGED``)."""
    dora = _id(pool, "dora")
    with pool.connection() as c:
        sub = c.execute(
            "SELECT s.id FROM submission s JOIN claim c ON c.id = s.claim WHERE c.page = 540 "
            "AND c.book = %s AND s.region = %s ORDER BY s.id DESC LIMIT 1", (CH, ch(540, 1)),
        ).fetchone()["id"]
        c.execute("UPDATE submission SET status = 'bad-crop' WHERE id = %s", (sub,))
        c.execute(
            "INSERT INTO grown_answer (region, book, page, answer, raw, submission, source, "
            "verified) VALUES (%s, %s, 540, 'x', 'x', %s, 't', '{}')", (ch(540, 1), CH, sub),
        )
        unchanged = f"SELECT count(*) AS n FROM grown_answer g WHERE {grown.UNCHANGED}"
        assert c.execute(unchanged).fetchone()["n"] == 1
        assert [q["region"] for q in claims.admin_queue(c, CH)] == [ch(540, 1)]
        row = next(k for k in admin.contributors(c, [], CH) if k["id"] == dora)
        assert (row["pages_done"], row["requeued"]) == (2, 0)
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--execute")
    with pool.connection() as c:
        row = next(k for k in admin.contributors(c, [], CH) if k["id"] == dora)
        assert (row["pages_done"], row["requeued"]) == (0, 2)
        assert claims.admin_queue(c, CH) == []
        assert c.execute(unchanged).fetchone()["n"] == 0


def test_the_chashots_export_keeps_her_saves_private(client, pool, failed, tmp_path: Path,
                                                     pg_url, monkeypatch, capsys) -> None:
    """After the requeue, the Ճաշոց's public page files hold none of Dora's saves; the
    private export has them (``requeued_saves.jsonl``), the requeues (``requeue.jsonl``)
    and each plant's and audit line's claim state."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path / "plan.json", "chashots-2026"), CH)
    run(monkeypatch, pg_url, capsys, "--alert", str(failed), "--by", "andy", "--note", "n",
        "--execute")
    out, private = tmp_path / "out", tmp_path / "private"
    with pool.connection() as c:
        ex.export(c, out, private, tmp_path / "plan.json", repo=REPO, book=CH)
        public = c.execute("SELECT public_id FROM contributor WHERE uid = 'dora'").fetchone()
    for page in (540, 541):
        _, *rows = jsonl(out / f"page_{page}.jsonl")
        assert [r["submissions"] for r in rows] == [[], []]
        assert {r["final"]["status"] for r in rows} == {"machine"}
    _, *saves = jsonl(private / "requeued_saves.jsonl")
    assert [(s["page"], s["contributor"]) for s in saves] == (
        [(540, public["public_id"])] * 2 + [(541, public["public_id"])] * 2
    )
    _, *rq = jsonl(private / "requeue.jsonl")
    assert [(q["page"], q["pass"], q["alert"], q["note"]) for q in rq] == [
        (540, "A", failed, "n"), (541, "A", failed, "n"),
    ]
    _, *planted = jsonl(private / "plants.jsonl")
    assert {p["state"] for p in planted if p["page"] in (540, 541)} == {"requeued"}
    _, *audit = jsonl(private / "audit.jsonl")
    assert all(r["state"] in ("done", "requeued", "released") for r in audit)


def jsonl(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()]


def test_the_tonatsoyts_export_is_unchanged(client, pool, failed, tmp_path: Path, pg_url,
                                            monkeypatch, capsys) -> None:
    """A done Տօնացոյց page, exported before and after the Ճաշոց's requeue: the same
    bytes, file by file."""
    done_page_520(client, pool)
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path / "plan.json"))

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
    for name in ("requeue.jsonl", "requeued_saves.jsonl"):  # a header, no record
        assert len(after[f"private/{name}"].splitlines()) == 1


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
        body = {"text": TYPED} if ln["region"] == ch(540, 1) else {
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


def test_a_typo_verdict_in_flight_holds_the_requeue(client, pool, failed, pg_url) -> None:
    """A verdict on p541's line takes its page shared (``typo_review.judge``): a requeue
    waits for it (here: times out), and once it is committed, refuses the page."""
    andy = {"id": _id(pool, "andy")}
    with pool.connection() as c:  # the line id, as the typo queue names it
        line = c.execute("SELECT line_id FROM region WHERE region = %s",
                         (ch(541, 1),)).fetchone()["line_id"]
    with psycopg.connect(pg_url, row_factory=dict_row) as judging:
        typo_review.judge(judging, andy, line_id=line, text=fold(AGREED), word=0,
                          printed=fold(AGREED).split()[0], intended="Չորք",
                          verdict="not-typo")
        with psycopg.connect(pg_url, row_factory=dict_row) as c:
            c.execute("SET lock_timeout = '300ms'")
            with pytest.raises(psycopg.errors.LockNotAvailable):
                requeue.requeue(c, by=andy["id"], alert=failed)
        judging.commit()
    with pool.connection() as c:
        got = requeue.requeue(c, by=andy["id"], alert=failed)
    assert [(p["outcome"], p.get("reasons")) for p in got["pages"]] == [
        ("to requeue", None), ("refused", ["1 typo verdict on its lines"]),
    ]
