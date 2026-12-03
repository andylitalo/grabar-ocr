"""Book-wide outputs (dev/ocr_eval/outputs.py): bucket + committed manifest, in tmp dirs."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from dev.line_review import layout
from dev.ocr_eval import common, outputs
from dev.ocr_eval.outputs import AlreadyExists, GCSBucket, IntegrityError, LocalBucket, Outputs

SETTINGS = {"model": "paddle-calfa-tiny", "dpi": 300}
LINES = {"p520/5ca6df5c851878ef": "Տէր ողորմեա", "p520/0123456789abcdef": "Ալէլուիա"}
P521 = {"p521/fedcba9876543210": "Փառք"}


@pytest.fixture(autouse=True)
def review_layout(tmp_path: Path, monkeypatch) -> None:
    """Pages 520 and 521 of layout review-2026 in a temp dir, holding the regions above
    (``layout.lines`` reads only ``id`` and ``region``)."""
    root = tmp_path / "layout"
    root.mkdir()
    monkeypatch.setattr(layout, "LAYOUT_DIR", root)
    for page, regions in ((520, LINES), (521, P521)):
        lines = [{"id": f"p{page}.{n:03d}", "region": r} for n, r in enumerate(regions, 1)]
        (root / f"page_{page}.json").write_text(json.dumps({"page": page, "lines": lines}))


@pytest.fixture
def out(tmp_path: Path) -> Outputs:
    return Outputs(LocalBucket(tmp_path / "bucket"), tmp_path / "data", tmp_path / "cache",
                   commit=lambda: ("c0ffee", False))


def publish(out: Outputs, lines=LINES, settings=SETTINGS, page=520, engine="paddle-calfa-tiny"):
    return out.publish(layout="review-2026", engine=engine, settings=settings, page=page,
                       lines=lines)


def test_publish_writes_locally_uploads_and_appends_a_record(out, tmp_path):
    rec = publish(out)
    sid = common.settings_id(SETTINGS)
    assert rec.path.startswith(f"review-2026/paddle-calfa-tiny/{sid}/page_520/")
    assert rec.path.endswith(f"{rec.sha256[:16]}.jsonl")
    uploaded = (tmp_path / "bucket" / rec.path).read_bytes()
    assert uploaded == (tmp_path / "cache" / rec.path).read_bytes()
    assert (rec.lines, rec.commit, rec.dirty, rec.supersedes) == (2, "c0ffee", False, None)
    # one record per line, after a header naming the bucket
    head, *rows = (tmp_path / "data" / "manifest.jsonl").read_text().splitlines()
    assert json.loads(head) == {"format": outputs.MANIFEST_FORMAT, "version": 1,
                                "bucket": out.bucket.url}
    assert [json.loads(r)["path"] for r in rows] == [rec.path]
    assert out.settings_table() == {sid: SETTINGS}
    header, lines = out.read(rec)
    assert lines == LINES and header["settings"] == SETTINGS and header["page"] == 520


def test_page_file_is_one_record_per_line_and_deterministic():
    data = outputs.page_bytes("review-2026", "e", SETTINGS, 520, LINES)
    rows = data.decode().splitlines()
    assert len(rows) == 1 + len(LINES)
    assert [json.loads(r)["region"] for r in rows[1:]] == sorted(LINES)
    reordered = dict(reversed(LINES.items()))
    assert outputs.page_bytes("review-2026", "e", SETTINGS, 520, reordered) == data


def test_same_readings_again_add_nothing(out):
    first = publish(out)
    assert publish(out) == first
    assert len(out.records()) == 1


def test_new_readings_supersede_and_the_old_file_stays(out, tmp_path):
    old = publish(out)
    new = publish(out, lines={**LINES, "p520/0123456789abcdef": "Ալելուիա"})
    assert new.supersedes == old.path
    assert out.current("review-2026", "paddle-calfa-tiny", 520) == new
    assert out.history("review-2026", "paddle-calfa-tiny", 520) == [old, new]
    assert (tmp_path / "bucket" / old.path).exists()
    assert out.read(old)[1] == LINES  # superseded, still readable
    assert out.verify() == []


def test_current_can_ask_for_one_settings_id(out):
    a = publish(out)
    b = publish(out, settings={**SETTINGS, "dpi": 600})
    assert out.current("review-2026", "paddle-calfa-tiny", 520) == b
    assert out.current("review-2026", "paddle-calfa-tiny", 520, settings=a.settings) == a
    assert len(out.settings_table()) == 2


def test_back_to_earlier_readings_reuses_the_object(out):
    a = publish(out)
    publish(out, lines={"p520/5ca6df5c851878ef": "x"})
    again = publish(out)
    assert again.path == a.path and again.supersedes != a.path
    assert len(out.records()) == 3 and out.verify() == []


def test_reader_refuses_a_changed_bucket_object(out, tmp_path):
    rec = publish(out)
    (tmp_path / "cache" / rec.path).unlink()
    obj = tmp_path / "bucket" / rec.path
    obj.chmod(0o644)
    obj.write_bytes(obj.read_bytes().replace("ողորմեա".encode(), "ողորմէա".encode()))
    with pytest.raises(IntegrityError, match="refusing"):
        out.read(rec)
    assert not (tmp_path / "cache" / rec.path).exists()  # a bad download isn't kept


def test_reader_refuses_a_changed_local_copy(out, tmp_path):
    rec = publish(out)
    (tmp_path / "cache" / rec.path).write_bytes(b"{}\n")
    with pytest.raises(IntegrityError, match="local copy"):
        out.read(rec)
    assert any("refusing" in p for p in out.verify())


def test_reader_refuses_a_changed_manifest(out, tmp_path):
    publish(out)
    m = tmp_path / "data" / "manifest.jsonl"
    head, row = m.read_text().splitlines()
    row = json.loads(row)
    row["sha256"] = "0" * 64
    m.write_text(head + "\n" + json.dumps(row) + "\n")
    with pytest.raises(IntegrityError):
        out.read(out.records()[0])


def test_missing_object_is_reported(out, tmp_path):
    rec = publish(out)
    (tmp_path / "cache" / rec.path).unlink()
    (tmp_path / "bucket" / rec.path).unlink()
    assert any("No such file" in p or rec.path in p for p in out.verify())


def test_local_bucket_is_create_only(tmp_path):
    b = LocalBucket(tmp_path)
    b.create("a/b.jsonl", b"1")
    with pytest.raises(AlreadyExists):
        b.create("a/b.jsonl", b"2")
    assert b.get("a/b.jsonl") == b"1"


def test_upload_of_a_path_holding_other_bytes_is_refused(out, tmp_path):
    rec = publish(out)
    other = Outputs(out.bucket, tmp_path / "data2", tmp_path / "cache2", commit=out._commit)
    obj = tmp_path / "bucket" / rec.path
    obj.chmod(0o644)
    obj.write_bytes(b"not it\n")
    with pytest.raises(IntegrityError):
        publish(other)
    assert other.records() == []  # no record for a file that isn't there


def test_manifest_of_another_bucket_is_refused(out, tmp_path):
    publish(out)
    other = Outputs(LocalBucket(tmp_path / "elsewhere"), tmp_path / "data", tmp_path / "cache")
    with pytest.raises(ValueError, match="tracks"):
        other.records()
    with pytest.raises(ValueError, match="tracks"):
        publish(other)


def test_names_must_be_one_path_segment(out):
    with pytest.raises(ValueError, match="path segment"):
        publish(out, engine="../x")


def test_one_writer_per_layout_and_engine(out, tmp_path):
    common.hold(tmp_path / "cache" / "review-2026" / "paddle-calfa-tiny")  # this process
    code = textwrap.dedent(f"""
        from pathlib import Path
        from dev.ocr_eval import common
        from dev.ocr_eval.outputs import LocalBucket, Outputs
        o = Outputs(LocalBucket(Path({str(tmp_path / 'bucket')!r})),
                    Path({str(tmp_path / 'data')!r}), Path({str(tmp_path / 'cache')!r}),
                    commit=lambda: ("c", False))
        try:
            o.publish(layout="review-2026", engine="paddle-calfa-tiny", settings={{}}, page=1,
                      lines={{}})
        except common.Busy as e:
            print("busy", e)
    """)
    r = subprocess.run([sys.executable, "-c", code], cwd=common.REPO_ROOT, capture_output=True,
                       text=True, check=True)
    assert r.stdout.startswith("busy review-2026/paddle-calfa-tiny")


def test_engines_append_to_one_manifest_at_once(tmp_path):
    code = textwrap.dedent(f"""
        import sys
        from pathlib import Path
        from dev.ocr_eval.outputs import LocalBucket, Outputs
        o = Outputs(LocalBucket(Path({str(tmp_path / 'bucket')!r})),
                    Path({str(tmp_path / 'data')!r}), Path({str(tmp_path / 'cache')!r}),
                    commit=lambda: ("c", False))
        for page in range(20):
            o.publish(layout="L", engine=sys.argv[1], settings={{"e": sys.argv[1]}}, page=page,
                      lines={{f"p{{page}}/{{page:016x}}": sys.argv[1]}})
    """)
    procs = [subprocess.Popen([sys.executable, "-c", code, f"e{i}"], cwd=common.REPO_ROOT)
             for i in range(4)]
    assert all(p.wait() == 0 for p in procs)
    o = Outputs(LocalBucket(tmp_path / "bucket"), tmp_path / "data", tmp_path / "cache")
    assert len(o.records()) == 80 and len(o.settings_table()) == 4
    assert o.verify() == []


class FakeResponse:
    def __init__(self, status: int, content: bytes = b"") -> None:
        self.status_code, self.content = status, content

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    def __init__(self, status: int, content: bytes = b"") -> None:
        self.calls, self.status, self.content = [], status, content

    def post(self, url, **kw):
        self.calls.append(("post", url, kw))
        return FakeResponse(self.status)

    def get(self, url, **kw):
        self.calls.append(("get", url, kw))
        return FakeResponse(self.status, self.content)


def test_gcs_upload_is_create_only():
    s = FakeSession(200)
    GCSBucket("b", session=s).create("L/e/s/page_1/ab.jsonl", b"x")
    _, url, kw = s.calls[0]
    assert url == "https://storage.googleapis.com/upload/storage/v1/b/b/o"
    assert kw["params"] == {"uploadType": "media", "name": "L/e/s/page_1/ab.jsonl",
                            "ifGenerationMatch": "0"}
    with pytest.raises(AlreadyExists):
        GCSBucket("b", session=FakeSession(412)).create("p", b"x")


def test_gcs_get_quotes_the_path_and_maps_404():
    s = FakeSession(200, b"data")
    assert GCSBucket("b", session=s).get("L/e+r/page_1/ab.jsonl") == b"data"
    assert s.calls[0][1].endswith("/o/L%2Fe%2Br%2Fpage_1%2Fab.jsonl")
    with pytest.raises(FileNotFoundError):
        GCSBucket("b", session=FakeSession(404)).get("p")


def test_bucket_from_url(tmp_path):
    assert isinstance(outputs.bucket_from_url("gs://grabar-ocr-outputs"), GCSBucket)
    assert outputs.bucket_from_url(tmp_path.as_uri()).root == tmp_path.resolve()
    with pytest.raises(ValueError):
        outputs.bucket_from_url("s3://x")


def test_a_store_sees_another_writers_appends(out, tmp_path):
    a = publish(out)
    assert out.current("review-2026", "paddle-calfa-tiny", 520) == a  # index now cached
    other = Outputs(out.bucket, tmp_path / "data", tmp_path / "cache2", commit=out._commit)
    b = publish(other, lines={"p520/5ca6df5c851878ef": "x"})
    c = publish(other, lines=P521, engine="tess-calfa-n", page=521)
    assert out.current("review-2026", "paddle-calfa-tiny", 520) == b
    assert out.current("review-2026", "tess-calfa-n", 521) == c
    assert out.read(b)[1] == {"p520/5ca6df5c851878ef": "x"}  # downloaded into its own cache


class FlakyBucket(LocalBucket):
    """A bucket whose uploads fail while ``down`` (an expired login, no network)."""

    down = False

    def create(self, path: str, data: bytes) -> None:
        if self.down:
            raise ConnectionError("login expired")
        super().create(path, data)


@pytest.fixture
def flaky(tmp_path: Path) -> Outputs:
    return Outputs(FlakyBucket(tmp_path / "bucket"), tmp_path / "data", tmp_path / "cache",
                   commit=lambda: ("c0ffee", False))


def test_failed_upload_is_queued_and_the_run_goes_on(flaky, tmp_path, capsys):
    first = publish(flaky)
    flaky.bucket.down = True
    assert publish(flaky, lines={"p520/5ca6df5c851878ef": "b"}) is None
    assert "queued for `outputs push`" in capsys.readouterr().err
    flaky.bucket.down = False
    # the same page queues behind it, even with the bucket back; other pages go straight up
    assert publish(flaky, lines={"p520/5ca6df5c851878ef": "c"}) is None
    other = publish(flaky, lines=P521, page=521)
    assert other is not None
    assert [r.path for r in flaky.records()] == [first.path, other.path]  # no record yet
    assert len(flaky.pending()) == 2
    assert publish(flaky, lines={"p520/5ca6df5c851878ef": "c"}) is None  # already queued
    assert len(flaky.pending()) == 2

    sent, problems = flaky.push()
    assert (sent, problems, flaky.pending()) == (2, [], [])
    b, c = flaky.history("review-2026", "paddle-calfa-tiny", 520)[1:]
    assert (b.supersedes, c.supersedes) == (first.path, b.path)
    assert flaky.read(c)[1] == {"p520/5ca6df5c851878ef": "c"}
    assert flaky.verify() == []


def test_push_keeps_what_still_fails_in_order(flaky):
    flaky.bucket.down = True
    publish(flaky)
    publish(flaky, lines={"p520/5ca6df5c851878ef": "b"})
    sent, problems = flaky.push()
    assert sent == 0 and len(problems) == 1  # the second waits behind the first
    assert len(flaky.pending()) == 2 and flaky.records() == []
    flaky.bucket.down = False
    assert flaky.push() == (2, [])
    a, b = flaky.history("review-2026", "paddle-calfa-tiny", 520)
    assert (a.supersedes, b.supersedes) == (None, a.path)


def test_push_refuses_a_changed_queued_copy(flaky, tmp_path):
    flaky.bucket.down = True
    publish(flaky)
    entry = flaky.pending()[0]
    (tmp_path / "cache" / entry["path"]).write_bytes(b"x\n")
    flaky.bucket.down = False
    sent, problems = flaky.push()
    assert sent == 0 and "IntegrityError" in problems[0] and flaky.records() == []


def test_git_commit_counts_new_files_but_not_the_outputs_or_ignored(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / ".gitignore").write_text("runs/\n")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "scratch.txt").write_text("x")
    (tmp_path / "data" / "ocr_outputs").mkdir(parents=True)
    (tmp_path / "data" / "ocr_outputs" / "manifest.jsonl").write_text("{}\n")
    assert outputs.git_commit(tmp_path)[1] is False
    (tmp_path / "new_module.py").write_text("")  # untracked code a runner may import
    assert outputs.git_commit(tmp_path)[1] is True


def test_line_ids_are_published_by_region(out):
    rec = publish(out, lines={"p520.001": "x", "p520/0123456789abcdef": "y"})
    assert out.read(rec)[1] == {"p520/5ca6df5c851878ef": "x", "p520/0123456789abcdef": "y"}


@pytest.mark.parametrize("lines", [
    {"p520/ffffffffffffffff": "a region no line of the layout has"},
    {"p520.009": "a line id the layout lacks"},
    {"p520~line_001": "a baseline key"},
    {"p521/fedcba9876543210": "a line of another page"},
])
def test_keys_not_lines_of_the_page_are_refused(out, lines, tmp_path):
    with pytest.raises(ValueError):
        publish(out, lines=lines)
    assert out.records() == [] and not (tmp_path / "bucket").exists()


def test_another_layout_takes_any_region_of_the_page(out):
    rec = out.publish(layout="model-2027", engine="e", settings={}, page=520,
                      lines={"p520/ffffffffffffffff": "x"})
    assert rec.lines == 1
    for bad in ({"p520.001": "x"}, {"p521/fedcba9876543210": "x"}):
        with pytest.raises(ValueError):
            out.publish(layout="model-2027", engine="e", settings={}, page=520, lines=bad)
