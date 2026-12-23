"""GET /api/progress: the home page's dashboard (maintainer, 2026-12-06). Counts the
contributor may see, and for deciders the changes waiting; never a line's kind, plants,
gold, *u*, the readings or who made a change."""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from labeler_fixtures import as_, region

R1, R2, R3 = region(520, 1), region(520, 2), region(520, 3)
AGREED = "Չորս տէր։"
CHANGED = "Չորս Տէր։"
HIDDEN = ("audit", "flagged", "plant", "gold", "machine", "change", "report", "u_", "kind")


def _progress(client, who: str) -> dict:
    r = client.get("/api/progress", headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def _put(client, cid: int, reg: str, who: str, **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    r = client.put(f"/api/claims/{cid}/lines/{reg}", headers=as_(who), json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _role(pool, uid: str, role: str) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = %s WHERE uid = %s", (role, uid))


def _audit_change(client, pool, who: str = "alice") -> int:
    """p520's R1 an audit line (the others consensus, not drawn), changed by ``who`` on a
    page then done; the claim id."""
    with pool.connection() as c:
        c.execute("UPDATE region SET prefill = %s WHERE region = %s", (AGREED, R1))
        c.execute(
            "UPDATE region SET grp = 'consensus', u_audit = CASE WHEN region = %s THEN 0.01 "
            "ELSE 0.9 END WHERE page = 520",
            (R1,),
        )
    cid = client.post("/api/claims", json={"page": 520}, headers=as_(who)).json()["claim"]["id"]
    assert _put(client, cid, R1, who, text=CHANGED)["claim_state"] == "done"
    return cid


def test_a_new_contributor_sees_zeros_and_the_books_pages(client) -> None:
    assert _progress(client, "carol") == {
        "mine": {"pages_done": 0, "lines_saved": 0},
        "current": None,
        "book": {"id": "tonatsoyts", "pages_done": 0, "pages": 3, "total": 3},  # all flagged
        "decide": None,  # not a decider
        "finished": [],
    }


def test_the_page_in_progress_counts_its_package_lines_saved(client) -> None:
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    cid = pkg["claim"]["id"]
    _put(client, cid, R1, "alice", text="Սկիզբն")
    _put(client, cid, R1, "alice", text="Սկիզբն աւետա-")  # the same line again
    p = _progress(client, "alice")
    assert p["current"] == {
        "book": "tonatsoyts", "page": 520, "page_number": "516", "saved": 1, "lines": 3
    }
    assert p["mine"] == {"pages_done": 0, "lines_saved": 1}
    _put(client, cid, R2, "alice", text="Ս. Ղուկ.")
    _put(client, cid, R3, "alice", text="", status="illegible")
    p = _progress(client, "alice")
    assert p["current"] is None
    assert p["mine"] == {"pages_done": 1, "lines_saved": 3}
    assert p["book"] == {"id": "tonatsoyts", "pages_done": 1, "pages": 3, "total": 3}
    assert _progress(client, "bob")["book"] == {"id": "tonatsoyts", "pages_done": 1, "pages": 3, "total": 3}


def test_the_book_counts_only_pages_with_a_package(client, pool) -> None:
    with pool.connection() as c:  # p521's lines agreed on and not drawn for the audit
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE page = 521")
    book = _progress(client, "alice")["book"]
    assert (book["pages"], book["total"]) == (2, 3)  # p521 is still loaded, nothing to label


def test_a_decider_sees_how_many_changes_wait_and_no_line(client, pool) -> None:
    _audit_change(client, pool)
    _role(pool, "bob", "trusted")
    _role(pool, "alice", "trusted")
    bob = _progress(client, "bob")
    assert bob["decide"] == {
        "count": 1,  # no line named (orchestrator, 2026-12-11: checks stay blind)
        "checks": {"found": 0, "of": 0},  # known-answer items answered ("R1 design")
    }
    shown = json.dumps(bob)
    assert not any(w in shown for w in HIDDEN), shown
    assert AGREED not in shown and CHANGED not in shown and "Alice" not in shown
    assert _progress(client, "alice")["decide"] == {  # her own change
        "count": 0, "checks": {"found": 0, "of": 0}
    }
    with pool.connection() as c:  # the preview takes no lease
        assert c.execute("SELECT count(*) AS n FROM pick_lease").fetchone()["n"] == 0


def test_an_item_leased_to_someone_else_isnt_counted(client, pool) -> None:
    _audit_change(client, pool)
    _role(pool, "bob", "trusted")
    _role(pool, "carol", "admin")
    item = client.get("/api/pick/next", headers=as_("bob")).json()["item"]
    assert item is not None
    assert _progress(client, "carol")["decide"]["count"] == 0
    assert _progress(client, "bob")["decide"]["count"] == 1  # his own lease
    with pool.connection() as c:
        c.execute("UPDATE pick_lease SET until = now() - interval '1 second'")
    assert _progress(client, "carol")["decide"]["count"] == 1


def test_every_finished_page_is_listed_the_closed_ones_too(client, pool) -> None:
    """Home's Results reopens the reveal of any page I finished (maintainer, 2026-12-07):
    every done claim of mine, the latest first; a page past pass B or released is listed
    too, not editable, and its reveal still loads."""
    a = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()["claim"]["id"]
    _put(client, a, region(522, 1), "alice", text="Գ")
    b = client.post("/api/claims", json={"page": 521}, headers=as_("alice")).json()["claim"]["id"]
    _put(client, b, region(521, 1), "alice", text="Ա")
    _put(client, b, region(521, 2), "alice", text="Բ")
    c_ = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()["claim"]
    _put(client, c_["id"], R1, "alice", text="Սկիզբն")  # in progress: not finished
    finished = _progress(client, "alice")["finished"]
    # when each was finished (home's "finished today, 12:15 PM"), the latest first
    ended = [datetime.fromisoformat(e.pop("ended_at")) for e in finished]
    assert ended == sorted(ended, reverse=True) and all(t.tzinfo for t in ended)
    assert finished == [
        {"id": b, "book": "tonatsoyts", "page": 521, "page_number": "517", "editable": True},
        {"id": a, "book": "tonatsoyts", "page": 522, "page_number": "518", "editable": True},
    ]
    with pool.connection() as c:
        at = c.execute("SELECT ended_at FROM claim WHERE id = %s", (b,)).fetchone()["ended_at"]
    assert ended[0] == at
    with pool.connection() as c:  # pass B starts on p522
        c.execute(
            "INSERT INTO claim (book, page, pass, contributor, lease_until) "
            "SELECT 'tonatsoyts', 522, 'B', id, now() + interval '1 day' FROM contributor "
            "WHERE uid = 'bob'"
        )
        c.execute("INSERT INTO release (name, kind, book, pages) "
                  "VALUES ('r-test', 'release', 'tonatsoyts', '{521}')")
    finished = _progress(client, "alice")["finished"]
    assert [(e["id"], e["editable"]) for e in finished] == [(b, False), (a, False)]
    for e in finished:  # read-only, but its reveal still shows
        r = client.get(f"/api/claims/{e['id']}/reveal", headers=as_("alice"))
        assert r.status_code == 200, r.text
    assert _progress(client, "bob")["finished"] == []


def test_home_lists_every_correctable_page_and_the_latest_closed_ones(
    client, pool, monkeypatch
) -> None:
    """The closed pages are capped (claims.FINISHED_SHOWN), the latest first; a page I can
    still correct is always listed, however old, so it stays reachable from home.
    ``mine.pages_done`` still counts every page I finished, so home says how many aren't
    listed."""
    from labeler import claims

    monkeypatch.setattr(claims, "FINISHED_SHOWN", 1)
    old = client.post("/api/claims", json={"page": 522}, headers=as_("alice")).json()
    old = old["claim"]["id"]
    _put(client, old, region(522, 1), "alice", text="Գ")
    mid = client.post("/api/claims", json={"page": 521}, headers=as_("alice")).json()
    mid = mid["claim"]["id"]
    _put(client, mid, region(521, 1), "alice", text="Ա")
    _put(client, mid, region(521, 2), "alice", text="Բ")
    new = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    new = new["claim"]["id"]
    _put(client, new, R1, "alice", text="Սկիզբն")
    _put(client, new, R2, "alice", text="Ս. Ղուկ.")
    _put(client, new, R3, "alice", text="", status="illegible")
    with pool.connection() as c:  # p521 and p520 closed: pass B on one, a release on the other
        c.execute(
            "INSERT INTO claim (book, page, pass, contributor, lease_until) "
            "SELECT 'tonatsoyts', 521, 'B', id, now() + interval '1 day' FROM contributor "
            "WHERE uid = 'bob'"
        )
        c.execute("INSERT INTO release (name, kind, book, pages) "
                  "VALUES ('r-test', 'release', 'tonatsoyts', '{520}')")
    p = _progress(client, "alice")
    assert [(e["id"], e["page"], e["editable"]) for e in p["finished"]] == [
        (new, 520, False),  # the latest closed page
        (old, 522, True),  # the oldest, still correctable
    ]
    assert p["mine"]["pages_done"] == 3  # one page (p521) isn't listed
    monkeypatch.setattr(claims, "FINISHED_SHOWN", 0)
    assert [e["id"] for e in _progress(client, "alice")["finished"]] == [old]
