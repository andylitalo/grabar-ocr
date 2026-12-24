"""The book table's dry run (``labeler_app/deploy/book_table_dry_run.py``): it refuses
live, and on a copy of the live schema holding both books' work it passes every check,
the exports the same after as before; a change that loses a row fails it."""

from __future__ import annotations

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
