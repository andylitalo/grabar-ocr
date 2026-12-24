"""The working snapshot (``GET /api/admin/snapshot``; labeler.snapshot; maintainer,
2026-12-15): the export's final text, read only, as a text file or JSON lines, for admins
only. Contributors get none for now."""

from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from labeler_fixtures import as_, region
from test_labeler_export import P1, P2, R1, R2, R3, _audit_page, claim, put, set_config

from labeler import snapshot as snap
from labeler.app import create_app
from labeler.config import Settings

R522 = region(522, 1)
KEY = "Գայ"  # a made-up key for the fixture's practice page
URL = "/api/admin/snapshot"


@pytest.fixture
def admin(pool, seeded: Path) -> None:
    with pool.connection() as c:
        c.execute("UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")


@pytest.fixture
def fresh(client, pool, seeded: Path) -> TestClient:
    """An app that doesn't reuse snapshots: every download takes a new one."""
    settings = Settings(
        database_url="unused", auth="dev", images_dir=seeded, rate_limits=False, snapshot_ttl=0
    )
    return TestClient(create_app(settings, pool=pool))


def _practice_page(pool) -> None:
    with pool.connection() as c:
        c.execute("INSERT INTO practice_page (book, page, ord) VALUES ('tonatsoyts', 522, 0)")
        c.execute(
            "INSERT INTO practice_key (region, book, page, answer, raw, source, verified) "
            "VALUES (%s, 'tonatsoyts', 522, %s, %s, 'practice/page_522.json', '{}')",
            (R522, KEY, KEY),
        )


def get(client, who: str = "carol", fmt: str = "txt"):
    return client.get(URL, params={"format": fmt}, headers=as_(who))


def jsonl(client) -> tuple[dict, dict[str, dict]]:
    r = get(client, fmt="jsonl")
    assert r.status_code == 200, r.text
    head, *rows = (json.loads(ln) for ln in r.text.splitlines())
    return head, {row["line_id"]: row for row in rows}


def _done_page_521(client) -> None:
    cid = claim(client, "alice", 521)["claim"]["id"]
    assert put(client, cid, region(521, 1), text="Աբ").status_code == 200
    assert put(client, cid, region(521, 2), text="Բ").status_code == 200


# ------------------------------------------------------------------ who may download


def test_the_snapshot_is_for_admins_only(client, admin) -> None:
    assert get(client, "alice").status_code == 403  # a trained contributor
    assert get(client, "nobody").status_code == 403
    assert get(client).status_code == 200


def test_the_admin_check_holds_on_a_warm_cache(client, admin) -> None:
    """A snapshot already taken for an admin is never served to anyone else."""
    assert P1 in get(client).text
    for r in (get(client, "alice"), client.get(URL, params={"format": "txt"})):
        assert r.status_code in (401, 403) and P1 not in r.text, (r.status_code, r.text)
    assert get(client, "alice", "csv").status_code == 403  # the admin check comes first


def test_contributors_have_no_snapshot_route(client, admin) -> None:
    """For now (maintainer, 2026-12-15): a contributor's file would point to the plants
    and give away the known-answer checks' answers."""
    assert not any(getattr(r, "path", "") == "/api/snapshot" for r in client.app.routes)
    assert client.get("/api/snapshot", headers=as_("alice")).status_code in (404, 405)


def test_an_unknown_format_is_refused(client, admin) -> None:
    assert get(client, fmt="csv").status_code == 422


# ------------------------------------------------------------------ the files


def test_both_files_are_downloads_named_by_date_with_the_header(client, admin) -> None:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    for fmt in ("txt", "jsonl"):
        r = get(client, fmt=fmt)
        assert r.status_code == 200, r.text
        name = f"grabar-ocr-snapshot-{today}.{fmt}"
        assert r.headers["content-disposition"] == f'attachment; filename="{name}"'
        assert r.headers["cache-control"] == "no-store"
        first = r.text.splitlines()[0]
        assert re.search(
            r"[Ww]orking snapshot as of \d{4}-\d\d-\d\d \d\d:\d\d:\d\d UTC, "
            r"not a release, not certified\.",
            first,
        ), first


def test_the_text_file_is_pages_in_order_under_their_printed_numbers(client, admin) -> None:
    r = get(client)
    body = r.text.split("\n\n", 1)[1]
    assert body == (
        f"== Page 520 (printed 516) ==\n\n{P1}\n{P2}\n\n\n"
        "== Page 521 (printed 517) ==\n\nԱ\nԲ\n\n"
        "== Page 522 (printed 518) ==\n\nԳ\n"
    )
    assert r.text.splitlines()[1].startswith("Code: commit ")  # a checkout: its commit
    assert "machine" not in r.text  # no status in the text file


def test_the_jsonl_is_one_record_per_line_in_reading_order(client, admin) -> None:
    head, rows = jsonl(client)
    assert head["format"] == snap.FORMAT and head["version"] == snap.VERSION
    assert set(head) == {"format", "version", "note", "as_of", "code"}
    assert list(rows) == ["p520.001", "p520.002", "p520.003", "p521.001", "p521.002", "p522.001"]
    assert rows["p520.001"] == {"page": 520, "line_id": "p520.001", "text": P1, "status": "machine"}
    assert rows["p520.003"]["text"] is None  # a line with no reading


def test_a_done_page_shows_its_saves(client, admin) -> None:
    cid = claim(client, "alice", 520)["claim"]["id"]
    for reg, t in ((R1, "Սկիզբն աւետա"), (R2, P2), (R3, "Ա")):
        assert put(client, cid, reg, text=t).status_code == 200
    _, rows = jsonl(client)
    assert rows["p520.001"] == {
        "page": 520,
        "line_id": "p520.001",
        "text": "Սկիզբն աւետա",
        "status": "single",
    }


def test_practice_pages_carry_their_keys(client, pool, admin) -> None:
    _practice_page(pool)
    _, rows = jsonl(client)
    assert rows["p522.001"] == {
        "page": 522,
        "line_id": "p522.001",
        "text": KEY,
        "status": "resolved",
    }
    assert KEY in get(client).text


# ------------------------------------------------------------------ as the export reads it


def test_an_unconfirmed_audit_change_is_held_back(client, pool, admin) -> None:
    _audit_page(client, pool, "Սկիզբն աւետայ")
    _, rows = jsonl(client)
    assert rows["p520.001"]["text"] == P1 and rows["p520.001"]["status"] == "machine"
    assert "Սկիզբն աւետայ" not in get(client).text


def test_a_missed_plant_is_reverted(client, pool, admin) -> None:
    set_config(pool, plant_rate_single=1.0)
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
    pkg = claim(client, "alice", 520)
    (opt,) = next(ln for ln in pkg["lines"] if ln["region"] == R1)["options"]
    assert opt["text"] != P1  # planted
    assert put(client, pkg["claim"]["id"], R1, key=opt["key"]).json()["claim_state"] == "done"
    _, rows = jsonl(client)
    assert rows["p520.001"]["text"] == P1 and rows["p520.001"]["status"] == "single"
    for fmt in ("txt", "jsonl"):
        assert opt["text"] not in get(client, fmt=fmt).text


# ------------------------------------------------------------------ read only, reused


def test_a_snapshot_writes_nothing_and_never_blocks_a_save(client, pool, admin) -> None:
    """A snapshot's transaction, held open, doesn't hold up a save; the save isn't in
    it; and no release is recorded."""
    cid = claim(client, "alice", 520)["claim"]["id"]
    with pool.connection() as c:
        s = snap.take(c)  # its transaction still open
        done = threading.Event()

        def save() -> None:
            assert put(client, cid, R1, text="Սկիզբն աւետա").status_code == 200
            done.set()

        t = threading.Thread(target=save)
        t.start()
        assert done.wait(10), "the save waited for the snapshot"
        t.join()
        level = c.execute("SHOW transaction_isolation").fetchone()["transaction_isolation"]
        ro = c.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"]
        assert (level, ro) == ("repeatable read", "on")
        # the save is committed, and the snapshot doesn't see it
        assert c.execute("SELECT count(*) AS n FROM submission").fetchone()["n"] == 0
        with pytest.raises(Exception, match="read-only"):
            c.execute("INSERT INTO release (name, kind, book, pages) "
                      "VALUES ('x', 'draft', 'tonatsoyts', '{}')")
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM submission").fetchone()["n"] == 1
    assert next(ln for ln in s.lines if ln.line_id == "p520.001").text == P1
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM release").fetchone()["n"] == 0


def test_a_snapshot_is_reused_within_its_ttl(client, admin) -> None:
    head, _ = jsonl(client)
    _done_page_521(client)
    again, rows = jsonl(client)
    assert again["as_of"] == head["as_of"] and rows["p521.001"]["text"] == "Ա"


def test_a_snapshot_past_its_ttl_is_taken_again(fresh, admin) -> None:
    _, rows = jsonl(fresh)
    assert rows["p521.001"]["text"] == "Ա"
    _done_page_521(fresh)
    _, rows = jsonl(fresh)
    assert rows["p521.001"] == {
        "page": 521,
        "line_id": "p521.001",
        "text": "Աբ",
        "status": "single",
    }


def test_a_chashots_heading_names_the_part_of_its_printed_number(pool, seeded: Path) -> None:
    """The Ճաշոց's two paginations both start at 1 (maintainer, 2026-12-23)."""
    from test_labeler_book_cli import CH, load_ch

    with pool.connection() as c:
        load_ch(c, 101, 1)
        load_ch(c, 520, 1)
    with pool.connection() as c:
        text = snap._txt(snap.take(c, book=CH))
    assert "== Page 101 (Part 1, printed 95) ==" in text
    assert "== Page 520 (Part 2, printed 514) ==" in text
