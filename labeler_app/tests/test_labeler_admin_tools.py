"""The admin's tools (docs/phase_12_hosted_labeler.md, "Contributors", the admin page):
opening a chosen page for pass A, and correcting a line, reviewed or not, by a report the
admin then decides (``adjudicate.admin_report``), through to the export's final text and
``promote-practice``; marking a line Not text (``claims.not_text``); a line id typed
without its book's prefix.

Every text here is made up for the tests; none is a practice page's real key."""

from __future__ import annotations

import json
import uuid

from grabar_shared import ids
from labeler_fixtures import as_, region
from test_labeler_practice import (  # noqa: F401 (practice_page: a fixture)
    PAGE,
    _reviewed_521,
    practice_page,
    write_verify,
)
from test_labeler_trust_per_book import CH, books, choose  # noqa: F401 (books: a fixture)

from labeler import adjudicate, cli
from labeler import export as ex

URL = "/api/admin/lines/{}/reports"
NOT_TEXT = "/api/admin/lines/{}/not-text"


def report(client, line_id: str, text: str, who: str = "andy"):
    return client.post(URL.format(line_id), json={"text": text}, headers=as_(who))


def decide(client, text: str, who: str = "andy") -> dict:
    """``who`` takes the next item and picks the option reading ``text``."""
    item = client.get("/api/pick/next", headers=as_(who)).json()["item"]
    assert item is not None
    (key,) = [o["key"] for o in item["options"] if o["text"] == text]
    body = {"client_id": str(uuid.uuid4()), "key": key}
    r = client.post(f"/api/pick/{item['id']}", json=body, headers=as_(who))
    assert r.status_code == 200, r.text
    return item


def final(pool, reg: str) -> dict:
    with pool.connection() as c:
        return ex.finals_of(ex.read_state(c))[reg]


# ------------------------------------------------------------------ a chosen page


def test_an_admin_finds_a_page_and_opens_a_free_one(client, practice_page) -> None:  # noqa: F811
    """Home's Open a page: the search gives each match's state, a free page opens through
    ``POST /api/claims {page}``, and a refusal carries the server's reason."""
    states = {p["page"]: p["state"] for p in client.get("/api/pages", headers=as_("andy")).json()}
    assert states[PAGE] == "practice" and states[521] == "free"
    (hit,) = client.get("/api/pages?q=517", headers=as_("andy")).json()  # printed 517
    assert hit["page"] == 521
    r = client.post("/api/claims", json={"page": PAGE}, headers=as_("andy"))
    assert (r.status_code, r.json()["detail"]) == (409, f"page {PAGE} is a practice page")
    r = client.post("/api/claims", json={"page": 521}, headers=as_("andy"))
    assert r.status_code == 200 and r.json()["claim"]["page"] == 521
    r = client.post("/api/claims", json={"page": 522}, headers=as_("andy"))
    assert (r.status_code, r.json()["detail"]) == (409, "finish or release page 521 first")
    r = client.post("/api/claims", json={"page": 521}, headers=as_("alice"))
    assert (r.status_code, r.json()["detail"]) == (409, "page 521 is being labeled")


# ------------------------------------------------------------------ correcting a done line


def test_a_done_line_is_corrected_by_a_report_and_promote_practice_reads_it(
    client, pool, practice_page, monkeypatch, pg_url, capsys  # noqa: F811
) -> None:
    """Report, decide, the line's final text changes, and promote-practice reads the
    new text: a practice key fixed at its source before the page is promoted."""
    _reviewed_521(client)  # by alice; p521.001 saved as Ա․
    reg = region(521, 1)
    line = client.get("/api/admin/typos/lines/p521.001", headers=as_("andy")).json()
    assert (line["text"], line["status"]) == ("Ա․", "single")
    r = report(client, "p521.001", "Բ.")
    assert r.status_code == 200, r.text
    assert r.json() | {"id": 0, "at": ""} == {
        "line_id": "p521.001", "region": reg, "text": "Բ․", "id": 0, "at": "",
    }
    assert final(pool, reg)["text"] == "Ա․"  # a report alone changes nothing
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    cli.main(["promote-practice", "521", "--check"])
    assert json.loads(capsys.readouterr().out)["problems"] == ["1 open adjudication item(s)"]
    # the admin decides their own report, on the home page's decide count and pick screen
    assert client.get("/api/progress", headers=as_("andy")).json()["decide"]["count"] == 1
    item = decide(client, "Բ․")
    assert item["line_id"] == "p521.001"
    assert sorted(o["text"] for o in item["options"]) == ["Ա․", "Բ․"]
    assert final(pool, reg) == {"text": "Բ․", "status": "resolved"}
    with pool.connection() as c:
        d = c.execute("SELECT item, fix, stratum FROM decision").fetchone()
    assert d["item"].startswith("report:") and d["fix"] and d["stratum"] is None
    cli.main(["promote-practice", "521", "--check"])
    assert json.loads(capsys.readouterr().out)["problems"] == []
    with pool.connection() as c:
        (got,) = cli.promote_practice(c, practice_page, [521])
    assert got["problems"] == []
    folder = practice_page / "practice"  # a tmp folder: the made-up private checkout
    recs = json.loads((folder / "page_521.json").read_text())
    assert recs[reg]["text"] == "Բ․"
    assert recs[reg]["promoted"] == {"final_status": "resolved"}
    # rechecked (a made-up verify file, every line agree) and loaded: the corrected key
    # is accepted, as the line's final text it is
    write_verify(folder, 521, recs)
    with pool.connection() as c:
        got = cli.load_practice(c, practice_page, [521], add=True, rechecked="each line")
        key = c.execute("SELECT answer FROM practice_key WHERE region = %s", (reg,)).fetchone()
    assert got == {"pages": 1, "keys": 1, "left_out": 1}  # p521.002 marked illegible
    assert key["answer"] == "Բ․"
    assert final(pool, reg) == {"text": "Բ․", "status": "resolved"}


def test_an_admins_report_keeps_the_reports_checks(client, pool, practice_page) -> None:  # noqa: F811
    _reviewed_521(client)
    assert report(client, "p521.001", "Բ․", who="alice").status_code == 403  # admins only
    assert report(client, "p999.001", "Բ․").status_code == 404
    practice = (409, f"page {PAGE} is a practice page: correct its key instead")
    r = report(client, "p530.001", "Բ․")  # a practice key is its line's final text
    assert (r.status_code, r.json()["detail"]) == practice
    with pool.connection() as c:  # a line left out of the key (gold, or marked invalid)
        c.execute("DELETE FROM practice_key WHERE region = %s", (region(PAGE, 2),))
    r = report(client, "p530.002", "Բ․")
    assert (r.status_code, r.json()["detail"]) == practice
    assert report(client, "p521.001", "Ա.").status_code == 422  # the line's text already
    assert report(client, "p521.001", "Ա x").status_code == 422  # outside the allowlist
    assert report(client, "p521.001", "").status_code == 422
    assert report(client, "p521.001", "Ա" * 401).status_code == 422  # over the line cap
    assert report(client, "p521.001", "Բ․").status_code == 200
    r = report(client, "p521.001", "Բ.")  # the same correction, folded, is open
    assert (r.status_code, r.json()["detail"]) == (
        409, "this correction is already reported and waiting to be checked",
    )


def test_an_admin_decides_their_report_on_their_own_page_and_others_still_cant(
    client, pool, practice_page  # noqa: F811
) -> None:
    """An admin's correction report is a fix, never an audit find: the admin decides it on
    a page they reviewed themselves (maintainer, 2026-12-21). The exception is that alone:
    the admin's own audit change, and a report someone else filed on the admin's page,
    keep the rule, as a trusted labeler's own report does (``adjudicate._mine``)."""
    with pool.connection() as c:  # p521.001 an audit line: its change is an audit item
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = 0 WHERE region = %s", (region(521, 1),)
        )
    cid = client.post("/api/claims", json={"page": 521}, headers=as_("andy")).json()
    cid = cid["claim"]["id"]
    for n, text in ((1, "Բ"), (2, "Բ")):
        body = {"client_id": str(uuid.uuid4()), "text": text}
        r = client.put(f"/api/claims/{cid}/lines/{region(521, n)}", json=body, headers=as_("andy"))
        assert r.status_code == 200, r.text
    assert report(client, "p521.002", "Գ").status_code == 200
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
        audit, rep = adjudicate.items(c)
        bob = c.execute("SELECT * FROM contributor WHERE uid = 'bob'").fetchone()
        andy = c.execute("SELECT * FROM contributor WHERE uid = 'andy'").fetchone()
        assert audit["item"].startswith("audit:") and rep["item"].startswith("report:")
        assert audit["by"] == rep["by"] == andy["id"]
        # andy: his report only, never his own audit change
        assert [x["item"] for x in adjudicate._mine(c, andy)] == [rep["item"]]
        assert [x["item"] for x in adjudicate._mine(c, bob)] == [audit["item"], rep["item"]]
        # a report bob filed on andy's page: not andy's to decide, nor bob's own
        c.execute("UPDATE report SET contributor = %s", (bob["id"],))
        assert [x["item"] for x in adjudicate._mine(c, andy)] == []
        assert [x["item"] for x in adjudicate._mine(c, bob)] == [audit["item"]]
        c.execute("UPDATE report SET contributor = %s", (andy["id"],))
    decide(client, "Գ")
    assert final(pool, region(521, 2)) == {"text": "Գ", "status": "resolved"}


def test_a_report_is_weighed_against_the_lines_latest_decision(
    client, pool, practice_page  # noqa: F811
) -> None:
    """The current text a report is checked and shown against is the line's latest
    decision, as the export's final text takes it, not the save it overruled."""
    _reviewed_521(client)
    reg = region(521, 1)
    assert report(client, "p521.001", "Բ․").status_code == 200
    decide(client, "Բ․")
    with pool.connection() as c:
        assert adjudicate._current(c, reg) == "Բ․"
    assert report(client, "p521.001", "Բ․").status_code == 422  # the line's text already
    assert report(client, "p521.001", "Ա․").status_code == 200  # back to the save's text
    with pool.connection() as c:
        (it,) = adjudicate.items(c)
    assert it["options"] == [("Բ․", "current"), ("Ա․", "report")]
    decide(client, "Ա․")
    assert final(pool, reg) == {"text": "Ա․", "status": "resolved"}


def test_the_admin_report_needs_the_agreement(client, pool, practice_page) -> None:  # noqa: F811
    """The admin's report records work, so it asks for the agreement, as the routes that
    save do (``export._work_before_acceptance`` counts work before it)."""
    _reviewed_521(client)
    with pool.connection() as c:
        c.execute(
            "DELETE FROM agreement_acceptance WHERE contributor = "
            "(SELECT id FROM contributor WHERE uid = 'andy')"
        )
    r = report(client, "p521.001", "Բ․")
    assert (r.status_code, r.json().get("code")) == (403, "agreement-required")


def test_a_typo_in_the_print_is_reported_as_printed_and_judged_a_typo(
    client, pool, practice_page  # noqa: F811
) -> None:
    """A line whose print has a typo (the text rules' example: ճոնաւորութիւն printed,
    ճգնաւորութիւն meant): the report gives the printed letters, the decision makes them
    the final text and so the promoted key, and the maintainer's ``typo`` verdict records
    the typo without changing the text."""
    _reviewed_521(client)
    reg, printed, meant = region(521, 1), "ճոնաւորութիւն", "ճգնաւորութիւն"
    assert report(client, "p521.001", printed).status_code == 200
    decide(client, printed)
    body = {
        "line_id": "p521.001", "text": printed, "word": 0, "printed": printed,
        "intended": meant, "verdict": "typo", "class": "inconsequential",
    }
    r = client.post("/api/admin/typos", json=body, headers=as_("andy"))
    assert r.status_code == 200, r.text
    assert (r.json()["decision"], r.json()["intended"]) == (False, meant)
    assert final(pool, reg) == {"text": printed, "status": "resolved"}
    (row,) = client.get("/api/admin/typos", headers=as_("andy")).json()
    assert (row["printed"], row["verdict"]["verdict"], row["verdict"]["intended"]) == (
        printed, "typo", meant,
    )
    with pool.connection() as c:
        cli.promote_practice(c, practice_page, [521])
    recs = json.loads((practice_page / "practice" / "page_521.json").read_text())
    assert recs[reg]["text"] == printed


def test_an_admins_own_reports_come_first_on_their_pick_screen(
    client, pool, practice_page  # noqa: F811
) -> None:
    """An admin's own open correction reports come before older items in their
    ``next_item`` (orchestrator, 2026-12-21), after a lease they hold; everyone else's
    order is unchanged."""
    with pool.connection() as c:  # p522.001 an audit line: alice's change is an item
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = 0 WHERE region = %s", (region(522, 1),)
        )
    cid = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()
    body = {"client_id": str(uuid.uuid4()), "text": "Դ"}
    r = client.put(
        f"/api/claims/{cid['claim']['id']}/lines/{region(522, 1)}", json=body, headers=as_("alice")
    )
    assert r.status_code == 200, r.text
    _reviewed_521(client)
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    # bob, a trusted labeler, leases the audit item first and lets it run out
    first = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    assert first["line_id"] == "p522.001"
    with pool.connection() as c:
        c.execute("UPDATE pick_lease SET until = now() - interval '1 minute'")
    assert report(client, "p521.001", "Բ․").status_code == 200  # opened after the audit item
    assert decide(client, "Բ․")["line_id"] == "p521.001"  # andy: his report first
    assert decide(client, "Դ")["line_id"] == "p522.001"  # then the queue's order
    assert client.get("/api/pick/next", headers=as_("andy")).json() == {"item": None}


# ------------------------------------------------------------------ a page not reviewed yet


def test_a_line_on_a_page_nobody_reviewed_is_corrected_and_a_later_save_keeps_it(
    client, pool, practice_page  # noqa: F811
) -> None:
    """An admin corrects a line before anyone reviews its page (maintainer, 2026-12-25):
    the report sits under no claim, the admin decides it, and a later save alone leaves
    the decision as the line's final text."""
    reg = region(522, 1)
    r = report(client, "p522.001", "Բ․")
    assert r.status_code == 200, r.text
    with pool.connection() as c:
        assert c.execute("SELECT claim FROM report").fetchone()["claim"] is None
    decide(client, "Բ․")
    assert final(pool, reg) == {"text": "Բ․", "status": "resolved"}
    cid = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()
    cid = cid["claim"]["id"]
    body = {"client_id": str(uuid.uuid4()), "text": "Դ"}
    r = client.put(f"/api/claims/{cid}/lines/{reg}", json=body, headers=as_("alice"))
    assert r.status_code == 200, r.text
    with pool.connection() as c:
        assert adjudicate.items(c) == []  # a flagged line: its save makes no item
    assert final(pool, reg) == {"text": "Բ․", "status": "resolved"}


def test_a_later_audit_change_on_a_corrected_line_offers_the_correction(
    client, pool, practice_page  # noqa: F811
) -> None:
    """On an audit line the admin corrected before its review, the reviewer's change is
    still an audit item, so the find counts, and it offers the decided text beside the
    machine text and the change: deciding for the correction keeps it."""
    reg = region(522, 1)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0 WHERE region = %s", (reg,))
    assert report(client, "p522.001", "Բ․").status_code == 200
    decide(client, "Բ․")
    cid = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()
    cid = cid["claim"]["id"]
    body = {"client_id": str(uuid.uuid4()), "text": "Դ"}
    r = client.put(f"/api/claims/{cid}/lines/{reg}", json=body, headers=as_("alice"))
    assert r.status_code == 200, r.text
    with pool.connection() as c:
        (it,) = adjudicate.items(c)
    assert it["item"].startswith("audit:") and not it["fix"]
    assert it["options"] == [("Գ", "machine"), ("Դ", "change"), ("Բ․", "decided")]
    decide(client, "Բ․")
    assert final(pool, reg) == {"text": "Բ․", "status": "resolved"}
    with pool.connection() as c:
        d = c.execute("SELECT choice, fix FROM decision ORDER BY id DESC LIMIT 1").fetchone()
    assert (d["choice"], d["fix"]) == ("decided", False)  # an audit find: the machine was wrong


def test_the_audit_items_lease_written_before_the_decision_is_written_again(
    client, pool, practice_page  # noqa: F811
) -> None:
    """The page is reviewed before the admin decides their report: the audit item's lease,
    written with two options while the report waited, offers the decided text once the
    report is decided, and a decision on the stale lease is refused."""
    reg = region(522, 1)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0 WHERE region = %s", (reg,))
    assert report(client, "p522.001", "Բ․").status_code == 200
    cid = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()
    cid = cid["claim"]["id"]
    body = {"client_id": str(uuid.uuid4()), "text": "Դ"}
    assert client.put(f"/api/claims/{cid}/lines/{reg}", json=body, headers=as_("alice")).status_code == 200
    decide(client, "Բ․")  # his own report first; the audit item's lease written meanwhile
    with pool.connection() as c:
        (old,) = c.execute(
            "SELECT token, options FROM pick_lease WHERE item LIKE 'audit:%%'"
        ).fetchall()
    assert sorted(o["text"] for o in old["options"]) == ["Գ", "Դ"]
    # held as it was shown, before the decision: a decision on it is refused
    with pool.connection() as c:
        c.execute(
            "UPDATE pick_lease SET contributor = (SELECT id FROM contributor WHERE uid = 'andy'), "
            "until = now() + interval '5 minutes' WHERE token = %s",
            (old["token"],),
        )
    r = client.post(f"/api/pick/{old['token']}", json={
        "client_id": str(uuid.uuid4()), "key": old["options"][0]["key"]}, headers=as_("andy"))
    assert (r.status_code, r.json()["detail"]) == (
        409, "this item changed since it was shown: take the next one",
    )
    item = decide(client, "Բ․")  # taken again: written with the decided text
    assert sorted(o["text"] for o in item["options"]) == ["Բ․", "Գ", "Դ"]
    assert final(pool, reg) == {"text": "Բ․", "status": "resolved"}


# ------------------------------------------------------------------ Not text


def not_text(client, line_id: str, who: str = "andy"):
    return client.post(NOT_TEXT.format(line_id), headers=as_(who))


def test_a_line_marked_not_text_leaves_the_layout(client, pool, practice_page) -> None:  # noqa: F811
    """Not text retires the line with no successor: it is no live line any more, the
    export keeps it with no final text, and a later claim of its page leaves it out."""
    reg = region(520, 3)
    r = not_text(client, "p520.003")
    assert r.status_code == 200, r.text
    assert r.json() | {"retired_at": ""} == {"line_id": "p520.003", "region": reg, "retired_at": ""}
    with pool.connection() as c:
        row = c.execute("SELECT state, successor FROM region WHERE region = %s", (reg,)).fetchone()
        assert (row["state"], row["successor"]) == ("retired", None)
        assert reg not in ex.finals_of(ex.read_state(c))
    assert client.get("/api/admin/typos/lines/p520.003", headers=as_("andy")).status_code == 404
    assert not_text(client, "p520.003").status_code == 404  # already out
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    assert reg not in {ln["region"] for ln in pkg["lines"]}


def test_not_text_is_for_admins_and_refuses_a_key_or_a_gold_line(
    client, pool, practice_page  # noqa: F811
) -> None:
    assert not_text(client, "p522.001", who="alice").status_code == 403
    assert not_text(client, "p999.001").status_code == 404
    r = not_text(client, "p530.001")
    assert (r.status_code, r.json()["detail"]) == (
        409, f"page {PAGE} is a practice page: its key is its final text",
    )
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, 'Ա')", (region(522, 1),))
    r = not_text(client, "p522.001")
    assert (r.status_code, r.json()["detail"]) == (
        409, "p522.001 is a gold line: its answer is typed text",
    )
    _reviewed_521(client)  # p521.001 saved by alice: a grown check's answer grown from it
    with pool.connection() as c:
        c.execute(
            "INSERT INTO grown_answer (region, book, page, answer, raw, submission, source, "
            "verified) SELECT region, 'tonatsoyts', 521, 'Ա․', 'Ա․', id, 'grown/page_521.json', "
            "'{}' FROM submission WHERE region = %s",
            (region(521, 1),),
        )
    r = not_text(client, "p521.001")
    assert (r.status_code, r.json()["detail"]) == (
        409, "p521.001 is a grown check's answer: its answer is typed text",
    )


def test_not_text_waits_for_a_page_being_labeled_and_for_an_open_change(
    client, pool, practice_page  # noqa: F811
) -> None:
    """A page someone holds would keep the line in their package, and an open change on
    the line would vanish undecided: both are refused until they are done."""
    cid = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    cid = cid["claim"]["id"]
    r = not_text(client, "p520.003")
    assert (r.status_code, r.json()["detail"]) == (
        409, "page 520 is being labeled: mark it once the page is done",
    )
    assert client.post(f"/api/claims/{cid}/release", headers=as_("alice")).status_code == 200
    assert report(client, "p520.003", "Բ").status_code == 200
    r = not_text(client, "p520.003")
    assert (r.status_code, r.json()["detail"]) == (
        409, "p520.003 has a change waiting for a decision: decide it first",
    )


# ------------------------------------------------------------------ the id as typed


def test_an_unprefixed_id_names_a_line_of_the_chosen_book(client, pool, books) -> None:  # noqa: F811
    """``p540.001`` is the Ճաշոց's line while the admin works on the Ճաշոց, and the
    Տօնացոյց's once the Տօնացոյց is chosen again; a prefixed id stands as it is."""
    choose(client, "andy", CH)
    lid = ids.line_id(CH, 540, 1)
    for typed in ("p540.001", lid):
        r = client.get(f"/api/admin/typos/lines/{typed}", headers=as_("andy"))
        assert (r.status_code, r.json()["line_id"]) == (200, lid)
    assert report(client, "p540.001", "Բ").json()["line_id"] == lid
    assert not_text(client, "p541.002").json()["line_id"] == ids.line_id(CH, 541, 2)
    choose(client, "andy", "tonatsoyts")
    assert client.get("/api/admin/typos/lines/p540.001", headers=as_("andy")).status_code == 404
    assert client.get(f"/api/admin/typos/lines/{lid}", headers=as_("andy")).status_code == 200
