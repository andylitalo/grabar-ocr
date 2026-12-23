"""A real Postgres for the labeler's tests: ``LABELER_TEST_DATABASE_URL`` (a throwaway
database: every test drops and recreates its ``public`` schema), else a local server from
the ``pgserver`` package, else the tests skip."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from labeler import db
from labeler.app import create_app
from labeler.config import Settings
from labeler_fixtures import PAGES, PEOPLE, agree, region


@pytest.fixture(scope="session")
def pg_url() -> Iterator[str]:
    url = os.environ.get("LABELER_TEST_DATABASE_URL")
    if url:
        _refuse_unless_throwaway(url)
        yield url
        return
    pgserver = pytest.importorskip(
        "pgserver", reason="no pgserver and no LABELER_TEST_DATABASE_URL"
    )
    # a short path: the server's socket lives in it, and socket paths are capped at ~100
    data = tempfile.mkdtemp(prefix="lblpg")
    server = pgserver.get_server(data, cleanup_mode="stop")
    yield server.get_uri()
    server.cleanup()
    shutil.rmtree(data, ignore_errors=True)


def _refuse_unless_throwaway(url: str) -> None:
    """Every test drops the database's ``public`` schema: refuse a database whose name
    doesn't end in ``_test``, or the app's own (``LABELER_DATABASE_URL``)."""
    if url == os.environ.get("LABELER_DATABASE_URL"):
        pytest.fail("LABELER_TEST_DATABASE_URL is LABELER_DATABASE_URL: refusing to wipe it")
    with psycopg.connect(url) as c:
        name = c.execute("SELECT current_database()").fetchone()[0]
    if not name.endswith("_test"):
        pytest.fail(
            f"LABELER_TEST_DATABASE_URL names database {name!r}: the tests wipe it, "
            "so its name must end in _test"
        )


@pytest.fixture
def pool(pg_url: str):
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        db.apply_schema(c)
    p = db.pool(pg_url, min_size=1, max_size=10)
    yield p
    p.close()


@pytest.fixture
def seeded(pool, tmp_path: Path) -> Path:
    """Three pages, three contributors and a page image per page; the images dir."""
    from grabar_shared.text import fold

    with pool.connection() as c:
        for i, page in enumerate(PAGES):
            c.execute(
                "INSERT INTO page (book, page, page_number, layout, width, height, "
                "section_titles, image, priority) VALUES ('tonatsoyts', %s, %s, 'review-2026', "
                "100, 100, %s, %s, %s)",
                (page, str(page - 4), json.dumps([f"Title {page}"]), f"page_{page}/render.png", -i),
            )
            for n, text in enumerate(PAGES[page], 1):
                box = [[0, 10 * n], [100, 10 * n], [100, 10 * n + 9], [0, 10 * n + 9]]
                c.execute(
                    "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox, "
                    "prefill_engine, prefill_raw, prefill) VALUES "
                    "(%s, 'tonatsoyts', %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        region(page, n),
                        page,
                        f"p{page}.{n:03d}",
                        n,
                        json.dumps(box),
                        json.dumps([0, 10 * n, 100, 10 * n + 9]),
                        None if text is None else "argon",
                        text,
                        None if text is None else fold(text),
                    ),
                )
            img = tmp_path / f"page_{page}" / "render.png"
            img.parent.mkdir()
            img.write_bytes(b"\x89PNG fake")
        # slice 1's tests: every line is flagged (the default group) and none is planted
        c.execute("UPDATE config SET value = '0' WHERE key IN ('plant_rate', 'plant_rate_single')")
        for uid in PEOPLE:  # trained: past the practice pages, as the tests of real work need
            c.execute(
                "INSERT INTO contributor (uid, first_name, trust) VALUES (%s, %s, 'trained')",
                (uid, uid.title()),
            )
            # on the Ճաշոց too: trust is per book (labeler.practice.trust_of)
            c.execute(
                "INSERT INTO book_trust (contributor, book, trust) "
                "SELECT id, 'chashots', 'trained' FROM contributor WHERE uid = %s",
                (uid,),
            )
            agree(c, uid)  # past the agreement too (test_labeler_agreement tests the gate)
    return tmp_path


@pytest.fixture
def client(pool, seeded: Path, monkeypatch) -> TestClient:
    monkeypatch.delenv("K_SERVICE", raising=False)
    settings = Settings(database_url="unused", auth="dev", images_dir=seeded, rate_limits=False)
    return TestClient(create_app(settings, pool=pool))
