"""The save race (``labeler.claims``, module docstring): a save racing a re-verify (a
region retired) or a release can't land on a dead region or a lost claim, and two
people claiming at once never get the same page."""

from __future__ import annotations

import threading
import time
import uuid

import pytest
from labeler_fixtures import region

from labeler import claims
from labeler.errors import Conflict

LINE = region(520, 1)


def _me(pool, uid: str) -> dict:
    with pool.connection() as c:
        return c.execute("SELECT * FROM contributor WHERE uid = %s", (uid,)).fetchone()


def _claim(pool, me: dict, page: int = 520) -> int:
    with pool.connection() as c:
        return claims.claim(c, me, page)["id"]


def _save_in_thread(pool, me: dict, cid: int) -> tuple[threading.Thread, dict]:
    out: dict = {}

    def run() -> None:
        try:
            with pool.connection() as c:
                out["record"] = claims.save(
                    c, me, cid, LINE, client_id=str(uuid.uuid4()), text="Ա", status="done"
                )
        except Exception as e:  # noqa: BLE001 (the test inspects it)
            out["error"] = e

    t = threading.Thread(target=run)
    t.start()
    return t, out


def _blocked(t: threading.Thread) -> bool:
    time.sleep(0.3)
    return t.is_alive()


def test_a_save_waits_for_a_retire_and_is_refused(pool, seeded) -> None:
    me = _me(pool, "alice")
    cid = _claim(pool, me)
    with pool.connection() as c:  # the re-verify holds the region's lock ...
        claims.retire_region(c, LINE)
        t, out = _save_in_thread(pool, me, cid)
        assert _blocked(t)  # ... so the save waits on it
    t.join(5)  # the retire commits; the save sees a dead region
    assert isinstance(out.get("error"), Conflict)
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM submission").fetchone()["n"] == 0


def test_a_retire_waits_for_a_save_which_stays_on_the_old_region(pool, seeded) -> None:
    me = _me(pool, "alice")
    cid = _claim(pool, me)
    done = threading.Event()
    with pool.connection() as c:  # the save holds the region's lock ...
        claims.save(c, me, cid, LINE, client_id=str(uuid.uuid4()), text="Ա", status="done")

        def retire() -> None:
            with pool.connection() as c2:
                claims.retire_region(c2, LINE)
            done.set()

        t = threading.Thread(target=retire)
        t.start()
        assert _blocked(t)  # ... so the retire waits on it
    t.join(5)
    assert done.is_set()
    with pool.connection() as c:
        row = c.execute(
            "SELECT s.region, r.state FROM submission s " "JOIN region r USING (region)"
        ).fetchone()
    assert row == {"region": LINE, "state": "retired"}


def test_a_save_waits_for_a_release_and_is_refused(pool, seeded) -> None:
    me = _me(pool, "alice")
    cid = _claim(pool, me)
    with pool.connection() as c:
        claims.release(c, me, cid)
        t, out = _save_in_thread(pool, me, cid)
        assert _blocked(t)
    t.join(5)
    assert isinstance(out.get("error"), Conflict)


@pytest.mark.parametrize("page", [None, 520])
def test_two_claims_at_once_never_share_a_page(pool, seeded, page) -> None:
    people = [_me(pool, uid) for uid in ("alice", "bob", "carol")]
    barrier = threading.Barrier(len(people))
    got: dict = {}

    def run(me: dict) -> None:
        barrier.wait()
        try:
            with pool.connection() as c:
                got[me["uid"]] = claims.claim(c, me, page)["page"]
        except Conflict:
            got[me["uid"]] = None
        except Exception as e:  # noqa: BLE001
            got[me["uid"]] = e

    threads = [threading.Thread(target=run, args=(me,)) for me in people]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    pages = [p for p in got.values() if p is not None]
    assert all(isinstance(p, int) for p in pages), got
    assert len(pages) == len(set(pages))
    assert len(pages) == (3 if page is None else 1)


def test_one_person_claiming_twice_at_once_holds_one_page(pool, seeded) -> None:
    me = _me(pool, "alice")
    barrier = threading.Barrier(2)
    got: list = []

    def run() -> None:
        barrier.wait()
        try:
            with pool.connection() as c:
                got.append(claims.claim(c, me)["page"])
        except Conflict:
            got.append(None)
        except Exception as e:  # noqa: BLE001
            got.append(e)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert all(g is None or isinstance(g, int) for g in got), got
    with pool.connection() as c:
        n = c.execute("SELECT count(*) AS n FROM claim WHERE state = 'active'").fetchone()["n"]
    assert n == 1


def test_a_save_waits_for_a_lapse_and_is_refused(pool, seeded) -> None:
    me = _me(pool, "alice")
    cid = _claim(pool, me)
    with pool.connection() as c:  # the lease runs out and the claim lapses ...
        c.execute(
            "UPDATE claim SET lease_until = now() - interval '1 second' WHERE id = %s", (cid,)
        )
        claims.lapse_expired(c)
        t, out = _save_in_thread(pool, me, cid)
        assert _blocked(t)  # ... while the save waits on the claim's lock
    t.join(5)
    assert isinstance(out.get("error"), Conflict)
    assert "lapsed" in str(out["error"])


def test_a_practice_start_waits_for_a_removal_and_is_refused(pool, seeded) -> None:
    """``practice.remove`` locks the practice page first: a start on it at the same moment
    waits on the lock, then is refused, 409, rather than failing on the gone page."""
    from labeler import practice

    with pool.connection() as c:
        c.execute("INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 522, 0)")
        c.execute(
            "INSERT INTO practice_key (region, book, page, answer, raw, source, verified) "
            "VALUES (%s, 'tonatsoyts', 522, 'Գ', 'Գ', 'practice/page_522.json', '{}')",
            (region(522, 1),),
        )
        c.execute("UPDATE contributor SET trust = 'practice' WHERE uid = 'alice'")
    me = _me(pool, "alice")
    out: dict = {}

    def run() -> None:
        try:
            with pool.connection() as c:
                out["attempt"] = practice.start(c, me)
        except Exception as e:  # noqa: BLE001 (the test inspects it)
            out["error"] = e

    with pool.connection() as c:  # the removal holds the page's lock ...
        practice.remove(c, 522, "tonatsoyts")
        t = threading.Thread(target=run)
        t.start()
        assert _blocked(t)  # ... so the start waits on it
    t.join(5)  # the removal commits; the start finds the page gone
    assert isinstance(out.get("error"), Conflict), out
    assert "practice pages changed" in str(out["error"])
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM practice_attempt").fetchone()["n"] == 0
