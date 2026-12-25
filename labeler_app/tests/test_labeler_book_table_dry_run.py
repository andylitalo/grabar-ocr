"""The book table's dry run (``labeler_app/deploy/book_table_dry_run.py``): it refuses
live, by its URL and by what the server is, and a copy migrated already; on a copy of the
live schema holding both books' work it passes every check, PRACTICE-PAUSE's paused
attempt state and index among them; a change that loses a row or an index, or keeps a
book's name in a constraint, fails it. The exports' comparison needs each
book's real audit plan, so here it is skipped, and the run exits 3, never 0."""

from __future__ import annotations

import subprocess
from pathlib import Path
from urllib.parse import urlparse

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


def test_a_copy_of_live_passes(pg_url: str, tmp_path: Path, capsys) -> None:
    _copy(pg_url)
    assert dry.run(pg_url, tmp_path, export_too=False) == dry.SKIPPED
    out = capsys.readouterr().out
    assert "FAIL" not in out and "ok    chashots:* keys kept" in out
    assert "ok    every table's rows kept" in out
    assert "ok    added: tables ['book'], columns ['region.prefix']" in out
    assert "ok    second apply makes nothing again" in out
    assert "ok    region's checks: as before, the id's shape alone" in out
    assert "ok    no constraint or default names a book but the two kept" in out
    # PRACTICE-PAUSE rides this migration (BA-11)
    assert "ok    every index kept" in out
    assert ("ok    added indexes: book_id_prefix_key, book_pkey, book_prefix_key, "
            "practice_attempt_one_paused_per_book") in out
    assert "ok    a practice attempt may be paused" in out
    assert "SKIP  exports the same after as before (--no-export)" in out
    before = (tmp_path / "constraints_before.tsv").read_text(encoding="utf-8")
    after = (tmp_path / "constraints_after.tsv").read_text(encoding="utf-8")
    assert "region\tregion_book_check\t" in before and "region_book_check" not in after
    assert "region\tregion_book_prefix_fkey\tFOREIGN KEY (book, prefix)" in after


def test_a_lost_row_fails(pg_url: str, tmp_path: Path, capsys, monkeypatch) -> None:
    _copy(pg_url)
    apply = dry.db.apply_schema

    def lossy(c: psycopg.Connection) -> None:
        apply(c)
        c.execute("DELETE FROM config WHERE key = 'chashots:seed'")

    monkeypatch.setattr(dry.db, "apply_schema", lossy)
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    out = capsys.readouterr().out
    assert "FAIL  config kept" in out and "FAIL  chashots:* keys kept" in out
    assert "FAIL  every table's rows kept" in out and '"config"' in out  # named by table


def test_a_book_named_in_a_constraint_fails(
    pg_url: str, tmp_path: Path, capsys, monkeypatch
) -> None:
    _copy(pg_url)
    apply = dry.db.apply_schema

    def naming(c: psycopg.Connection) -> None:
        apply(c)
        if not c.execute("SELECT 1 FROM pg_constraint WHERE conname = 'region_ch'").fetchone():
            c.execute("ALTER TABLE region ADD CONSTRAINT region_ch CHECK (region <> 'ch:p1/x')")

    monkeypatch.setattr(dry.db, "apply_schema", naming)
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    out = capsys.readouterr().out
    assert "FAIL  region's checks" in out and "region.region_ch" in out


def test_an_old_shape_region_check_under_another_name_fails(
    pg_url: str, tmp_path: Path, capsys
) -> None:
    """A check of the old shape, naming the Ճաշոց's prefix in its pattern, left on region
    under another name before and after: the set of region's checks is the same, but the
    search for a book's prefix finds it."""
    _copy(pg_url)
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("ALTER TABLE region ADD CONSTRAINT region_old CHECK "
                  "(region ~ '^((ch):)?p[1-9][0-9]*/[0-9a-f]{16}$')")
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    out = capsys.readouterr().out
    assert "FAIL  no constraint or default names a book" in out and "region.region_old" in out


def test_a_failed_apply_fails(pg_url: str, tmp_path: Path, capsys, monkeypatch) -> None:
    _copy(pg_url)

    def broken(c: psycopg.Connection) -> None:
        c.execute("SELECT 1 FROM no_such_table")

    monkeypatch.setattr(dry.db, "apply_schema", broken)
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    assert "FAIL  schema applied: UndefinedTable" in capsys.readouterr().out


def test_a_copy_migrated_already_is_refused(pg_url: str, tmp_path: Path) -> None:
    _copy(pg_url)
    with psycopg.connect(pg_url, autocommit=True) as c:
        dry.db.apply_schema(c)
    with pytest.raises(dry.Refused, match="already has a book table"):
        dry.run(pg_url, tmp_path, export_too=False)


def test_a_cloud_sql_server_is_refused_whatever_its_url(pg_url: str, tmp_path: Path) -> None:
    """A server with Cloud SQL's role, or one of its settings, is refused once connected,
    though its URL looked local (a proxy on another port, a PGHOST, a service)."""
    _copy(pg_url)
    db_name = urlparse(pg_url).path.lstrip("/") or "postgres"
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("CREATE ROLE cloudsqlsuperuser")
    try:
        with pytest.raises(dry.Refused, match="role cloudsqlsuperuser"):
            dry.run(pg_url, tmp_path, export_too=False)
    finally:
        with psycopg.connect(pg_url, autocommit=True) as c:
            c.execute("DROP ROLE cloudsqlsuperuser")
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute(f'ALTER DATABASE "{db_name}" SET cloudsql.iam_authentication = \'on\'')
    try:
        with pytest.raises(dry.Refused, match="cloudsql.iam_authentication"):
            dry.run(pg_url, tmp_path, export_too=False)
    finally:
        with psycopg.connect(pg_url, autocommit=True) as c:
            c.execute(f'ALTER DATABASE "{db_name}" RESET cloudsql.iam_authentication')


def test_a_book_the_registry_doesnt_name_stops_it(pg_url: str, tmp_path: Path, capsys) -> None:
    _copy(pg_url)
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("INSERT INTO page (book, page, layout, width, height, image) "
                  "VALUES ('gone', 1, 'x', 1, 1, 'i.png')")
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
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
    assert "".join(dry.strip_attver(sql.splitlines(keepends=True))) == (
        "CREATE TABLE t (a int);\nALTER TABLE ONLY public.t ALTER COLUMN a SET DEFAULT 1;\n"
    )
    assert dry.strip_attver.left_out == 1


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
            dry.main(["--dump", str(dump), "--out", str(out), "--no-export"])
        assert done.value.code == dry.SKIPPED
    finally:
        pgserver.get_server(out / "pg", cleanup_mode="stop").cleanup()
    printed = capsys.readouterr().out
    assert "restored" in printed and "FAIL" not in printed
    assert not list(out.glob("*.sql"))  # no plain-text copy of the dump left on disk
    assert (out / "restore.log").exists()
    with psycopg.connect(pg_url) as c:
        assert c.execute("SELECT to_regclass('public.book')").fetchone()[0] is None


def test_it_names_pgservers_own_pg_dump(capsys) -> None:
    """The dump is taken with pgserver's pg_dump (16.2), whose archives its pg_restore reads."""
    pytest.importorskip("pgserver")  # the dev extra's, on Python 3.12
    dry.main(["--pg-bin"])
    assert (Path(capsys.readouterr().out.strip()) / "pg_dump").exists()


def test_an_apply_over_the_bound_points_to_the_trigger_fallback(
    pg_url: str, tmp_path: Path, capsys, monkeypatch
) -> None:
    """Over 5 s on the copy (maintainer, 2026-12-24), the run fails and says to take the
    plan's trigger fallback; here the bound is set below any apply's time."""
    assert dry.SLOW == 5.0
    _copy(pg_url)
    monkeypatch.setattr(dry, "SLOW", 0.0)
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    out = capsys.readouterr().out
    assert "FAIL  schema applied in" in out and "take the plan's trigger fallback" in out


def test_a_lost_index_fails(pg_url: str, tmp_path: Path, capsys, monkeypatch) -> None:
    _copy(pg_url)
    real = dry.db.apply_schema

    def lose_index(c, *a, **k):
        real(c, *a, **k)
        c.execute("DROP INDEX IF EXISTS practice_save_attempt")

    monkeypatch.setattr(dry.db, "apply_schema", lose_index)
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    assert "FAIL  every index kept: practice_save_attempt" in capsys.readouterr().out


def _apply_then(monkeypatch, sql: str) -> None:
    """The schema applied, then ``sql``, on each apply the dry run makes."""
    real = dry.db.apply_schema

    def then(c, *a, **k):
        real(c, *a, **k)
        c.execute(sql)

    monkeypatch.setattr(dry.db, "apply_schema", then)


def test_an_index_added_beyond_the_plan_fails(
    pg_url: str, tmp_path: Path, capsys, monkeypatch
) -> None:
    _copy(pg_url)
    _apply_then(monkeypatch, "CREATE INDEX IF NOT EXISTS stray ON region (page)")
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    out = capsys.readouterr().out
    assert "FAIL  added indexes: book_id_prefix_key, book_pkey, book_prefix_key, " in out
    assert '"got": ["book_id_prefix_key", "book_pkey", "book_prefix_key", ' in out
    assert "stray" in out.split("FAIL  added indexes")[1].splitlines()[0]


def test_the_paused_index_written_otherwise_fails(
    pg_url: str, tmp_path: Path, capsys, monkeypatch
) -> None:
    _copy(pg_url)
    _apply_then(monkeypatch, "DROP INDEX practice_attempt_one_paused_per_book; "
                "CREATE UNIQUE INDEX practice_attempt_one_paused_per_book ON practice_attempt "
                "(contributor) WHERE state = 'paused'")
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    line = next(x for x in capsys.readouterr().out.splitlines() if "added indexes" in x)
    assert line.startswith("FAIL") and "USING btree (contributor) WHERE" in line


def test_a_state_check_without_paused_fails(
    pg_url: str, tmp_path: Path, capsys, monkeypatch
) -> None:
    _copy(pg_url)
    _apply_then(monkeypatch, "ALTER TABLE practice_attempt DROP CONSTRAINT "
                "practice_attempt_state_check; ALTER TABLE practice_attempt ADD CONSTRAINT "
                "practice_attempt_state_check CHECK (state IN ('active', 'ended', 'passed', "
                "'failed', 'stopped'))")
    assert dry.run(pg_url, tmp_path, export_too=False) == 1
    assert "FAIL  a practice attempt may be paused: CHECK" in capsys.readouterr().out
