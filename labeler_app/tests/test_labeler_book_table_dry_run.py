"""The book table's dry run (``labeler_app/deploy/book_table_dry_run.py``): it refuses
live, and on a copy of the live schema holding both books' work it passes every check,
the exports the same after as before; a change that loses a row fails it."""

from __future__ import annotations

import subprocess
from pathlib import Path

import psycopg
import pytest
from labeler_app.deploy import book_table_dry_run as dry
from test_labeler_book_table import LIVE, _live_work


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u@127.0.0.1:5434/labeler",
        "postgresql://u@localhost/labeler?port=5434",
        "postgresql://u@/labeler?host=/cloudsql/proj:region:labeler",
        "postgresql://u@10.0.0.3:5432/labeler",
        "postgresql://u@db.example.org/labeler",
    ],
)
def test_it_refuses_live(url: str) -> None:
    with pytest.raises(dry.Refused):
        dry.refuse_live(url)


def test_it_takes_a_local_copy() -> None:
    for url in ("postgresql://u@localhost:5432/copy", "postgresql://u@/copy?host=/tmp/pg"):
        dry.refuse_live(url)


def _copy(pg_url: str) -> None:
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.execute(LIVE.read_text(encoding="utf-8"))
        _live_work(c)


def test_a_copy_of_live_passes(pg_url: str, capsys) -> None:
    _copy(pg_url)
    assert dry.run(pg_url) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "ok    chashots:* keys kept" in out
    assert "ok    every table's rows kept" in out
    assert "ok    added: tables ['book'], columns ['region.prefix']" in out
    assert "ok    second apply makes nothing again" in out


def test_a_lost_row_fails(pg_url: str, capsys, monkeypatch) -> None:
    _copy(pg_url)
    apply = dry.db.apply_schema

    def lossy(c: psycopg.Connection) -> None:
        apply(c)
        c.execute("DELETE FROM config WHERE key = 'chashots:seed'")

    monkeypatch.setattr(dry.db, "apply_schema", lossy)
    assert dry.run(pg_url) == 1
    out = capsys.readouterr().out
    assert "FAIL  config kept" in out and "FAIL  chashots:* keys kept" in out
    assert "FAIL  every table's rows kept" in out and '"config"' in out  # named by table


def test_a_book_the_registry_doesnt_name_stops_it(pg_url: str, capsys) -> None:
    _copy(pg_url)
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("INSERT INTO page (book, page, layout, width, height, image) "
                  "VALUES ('gone', 1, 'x', 1, 1, 'i.png')")
    assert dry.run(pg_url) == 1
    assert "gone" in capsys.readouterr().out


def test_differing_names_every_file_not_the_same(tmp_path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    for root in (a, b):
        (root / "sub").mkdir(parents=True)
        (root / "same.txt").write_text("x")
    (a / "sub" / "changed.json").write_text("1")
    (b / "sub" / "changed.json").write_text("2")
    (a / "only_a.md").write_text("")
    assert dry.differing(a, b) == ["only_a.md", "sub/changed.json"]
    assert dry.differing(a, a) == []


def test_the_cloud_sql_column_settings_are_left_out() -> None:
    sql = (
        "CREATE TABLE t (a int);\n"
        "ALTER TABLE ONLY public.region ALTER COLUMN readings SET (pg_attver=2);\n"
        "ALTER TABLE ONLY public.t ALTER COLUMN a SET DEFAULT 1;\n"
    )
    assert dry.ATTVER.sub("", sql) == (
        "CREATE TABLE t (a int);\nALTER TABLE ONLY public.t ALTER COLUMN a SET DEFAULT 1;\n"
    )


def test_a_dump_is_restored_into_a_new_copy_and_passes(pg_url: str, tmp_path: Path,
                                                       capsys) -> None:
    """``--dump``: live's dump (here, a copy of the live schema's) restored into a new
    local Postgres under ``--out``, then the dry run on it; the database dumped is left
    as it was."""
    import pgserver

    _copy(pg_url)
    pgbin = next(Path(pgserver.__file__).parent.rglob("bin/pg_dump")).parent
    dump = tmp_path / "live.dump"
    subprocess.run([str(pgbin / "pg_dump"), "-Fc", "--no-owner", "--no-privileges",
                    "-f", str(dump), pg_url], check=True)
    out = tmp_path / "run"
    try:
        with pytest.raises(SystemExit) as done:
            dry.main(["--dump", str(dump), "--out", str(out)])
        assert done.value.code == 0
    finally:
        pgserver.get_server(out / "pg", cleanup_mode="stop").cleanup()
    printed = capsys.readouterr().out
    assert "restored" in printed and "FAIL" not in printed
    with psycopg.connect(pg_url) as c:
        assert c.execute("SELECT to_regclass('public.book')").fetchone()[0] is None
