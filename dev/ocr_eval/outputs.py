"""Book-wide OCR outputs: page files in a GCS bucket, tracked by a committed manifest.

The design, and why, is in docs/backlog/region_keyed_data.md, "Book-wide outputs: GCS and
a manifest". In short:

    gs://<bucket>/<layout>/<engine>/<settings id>/page_<N>/<sha256[:16]>.jsonl
                                    one page of one engine's readings (a header line,
                                    then one {"region", "text"} per line); never changed
    data/ocr_outputs/manifest.jsonl one record per published page file, append-only:
                                    path, sha256, layout, engine, settings id, page, lines,
                                    generated_at, commit, supersedes
    data/ocr_outputs/settings.jsonl settings id -> the engine settings (``common.settings_id``)
    runs/ocr_outputs/<path>         the local copy (gitignored)

A writer (``Outputs.publish``) writes the page locally, uploads it, then appends its
manifest record. A reader (``Outputs.read``) fetches a record's file and refuses it unless
its sha256 is the manifest's. Nothing is deleted or overwritten: an object path is its
content's hash and uploads are create-only, and a newer record for the same
(layout, engine, page) *supersedes* the older one, which stays listed and readable.

Not wired into the runners, ``score``, ``correct`` or ``ceiling`` yet: that is step 5 of the
region-keyed migration.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from dev.ocr_eval import common

BUCKET = "grabar-ocr-outputs"  # in project grabar-ocr, us-central1
OUTPUTS_DIR = common.REPO_ROOT / "data" / "ocr_outputs"
CACHE_DIR = common.REPO_ROOT / "runs" / "ocr_outputs"

MANIFEST_FORMAT = "grabar-ocr outputs manifest"
SETTINGS_FORMAT = "grabar-ocr outputs settings"
PAGE_FORMAT = "grabar-ocr outputs page"
VERSION = 1

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")  # a layout id or engine: one path segment


class IntegrityError(RuntimeError):
    """A file's bytes are not the ones its manifest record names."""


class AlreadyExists(RuntimeError):
    """A create-only upload found an object at that path."""


# ---------------------------------------------------------------------------- buckets


class Bucket(Protocol):
    url: str  # gs://name or file:///path: written in the manifest header

    def create(self, path: str, data: bytes) -> None:
        """Store ``data`` at ``path``; raise ``AlreadyExists`` if an object is there."""

    def get(self, path: str) -> bytes:
        """The object at ``path``; ``FileNotFoundError`` if there is none."""


class LocalBucket:
    """A directory standing in for the bucket (tests, and a dry run with no cloud)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.url = self.root.as_uri()

    def create(self, path: str, data: bytes) -> None:
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        except FileExistsError:
            raise AlreadyExists(path) from None
        with os.fdopen(fd, "wb") as f:
            f.write(data)

    def get(self, path: str) -> bytes:
        return (self.root / path).read_bytes()


class GCSBucket:
    """The bucket, through the GCS JSON API with Application Default Credentials.

    On the Mac those are the maintainer's gcloud login impersonating the outputs service
    account (no key file; see the doc). Uses google-auth and requests, which are already
    dependencies; no Cloud Storage client library."""

    API = "https://storage.googleapis.com"

    def __init__(self, name: str, session=None) -> None:
        self.name = name
        self.url = f"gs://{name}"
        self._session = session

    @property
    def session(self):
        if self._session is None:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession

            creds, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/devstorage.read_write"])
            self._session = AuthorizedSession(creds)
        return self._session

    def create(self, path: str, data: bytes) -> None:
        # ifGenerationMatch=0: succeed only if no live object has this name
        r = self.session.post(
            f"{self.API}/upload/storage/v1/b/{self.name}/o",
            params={"uploadType": "media", "name": path, "ifGenerationMatch": "0"},
            data=data, headers={"Content-Type": "application/x-ndjson"}, timeout=60)
        if r.status_code == 412:
            raise AlreadyExists(path)
        r.raise_for_status()

    def get(self, path: str) -> bytes:
        r = self.session.get(f"{self.API}/storage/v1/b/{self.name}/o/{quote(path, safe='')}",
                             params={"alt": "media"}, timeout=60)
        if r.status_code == 404:
            raise FileNotFoundError(f"{self.url}/{path}")
        r.raise_for_status()
        return r.content


def bucket_from_url(url: str) -> Bucket:
    if url.startswith("gs://"):
        return GCSBucket(url.removeprefix("gs://").strip("/"))
    if url.startswith("file://"):
        return LocalBucket(Path(url.removeprefix("file://")))
    raise ValueError(f"bucket must be gs://name or file:///path, not {url!r}")


# ---------------------------------------------------------------------------- records


@dataclass(frozen=True)
class Record:
    """One line of the manifest: one published page file."""

    path: str
    sha256: str
    bytes: int
    layout: str
    engine: str
    settings: str  # an id into settings.jsonl
    page: int
    lines: int
    generated_at: str
    commit: str
    dirty: bool  # the working tree had uncommitted code changes
    supersedes: str | None  # the path this one replaced as current, if any

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.layout, self.engine, self.page)


def page_bytes(layout: str, engine: str, settings: dict, page: int, lines: dict[str, str],
               header: dict | None = None) -> bytes:
    """A page file: a header line, then one ``{"region", "text"}`` per line, by region.

    Deterministic (no timestamp), so the same readings always hash to the same path."""
    head = {"format": PAGE_FORMAT, "version": VERSION, "layout": layout, "engine": engine,
            "settings_id": common.settings_id(settings), "settings": settings, "page": page,
            **(header or {})}
    rows = [json.dumps(head, ensure_ascii=False, sort_keys=True)]
    rows += [json.dumps({"region": r, "text": lines[r]}, ensure_ascii=False)
             for r in sorted(lines)]
    return ("\n".join(rows) + "\n").encode("utf-8")


def parse_page(data: bytes) -> tuple[dict, dict[str, str]]:
    """``(header, {region: text})`` of a page file."""
    rows = [json.loads(s) for s in data.decode("utf-8").splitlines() if s]
    head, body = rows[0], rows[1:]
    if head.get("format") != PAGE_FORMAT or head.get("version") != VERSION:
        raise ValueError(f"not a version-{VERSION} page file: {head}")
    return head, {row["region"]: row["text"] for row in body}


def git_commit(repo: Path = common.REPO_ROOT) -> tuple[str, bool]:
    """HEAD and whether code differs from it (the outputs' own files don't count)."""
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    status = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no", "--",
         ".", ":(exclude)data/ocr_outputs"],
        check=True, capture_output=True, text=True).stdout
    return head, bool(status.strip())


@contextmanager
def _appending(path: Path) -> Iterator:
    """Append to ``path`` under an exclusive lock, waiting for other appenders (two
    engines' runs share the manifest; each line is written whole, then flushed)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield f
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


_parsed: dict[Path, tuple[str, tuple[dict | None, list[dict]]]] = {}  # path -> (text, rows)


def _read_jsonl(path: Path, fmt: str, text: str | None = None) -> tuple[dict | None, list[dict]]:
    """Header and rows of a manifest or settings table. Reads under a shared lock, so an
    appender's half-written line is never seen (``text``: already read under its lock).
    A run publishes thousands of pages, so when the file only grew since the last read,
    only the new lines are parsed."""
    if text is not None:
        return _parse_jsonl(path, fmt, text)
    try:
        with open(path, encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_SH)
            text = f.read()
    except FileNotFoundError:
        return None, []
    seen, (head, rows) = _parsed.get(path, ("", (None, [])))
    if not (seen and text.startswith(seen)):  # first read, or not just appended to
        head, rows = _parse_jsonl(path, fmt, text)
    elif len(text) > len(seen):
        rows = rows + [json.loads(s) for s in text[len(seen):].splitlines() if s]
    _parsed[path] = (text, (head, rows))
    return head, rows


def _parse_jsonl(path: Path, fmt: str, text: str) -> tuple[dict | None, list[dict]]:
    if not text:
        return None, []
    rows = [json.loads(s) for s in text.splitlines() if s]
    if not rows or rows[0].get("format") != fmt:
        raise ValueError(f"{path}: first line is not a {fmt!r} header")
    if rows[0].get("version") != VERSION:
        raise ValueError(f"{path}: version {rows[0].get('version')}, expected {VERSION}")
    return rows[0], rows[1:]


# ---------------------------------------------------------------------------- the store


class Outputs:
    """The bucket, the manifest and settings table that track it, and the local copy."""

    def __init__(self, bucket: Bucket, outputs_dir: Path = OUTPUTS_DIR,
                 cache_dir: Path = CACHE_DIR,
                 commit: Callable[[], tuple[str, bool]] = git_commit) -> None:
        self.bucket = bucket
        self.manifest_path = Path(outputs_dir) / "manifest.jsonl"
        self.settings_path = Path(outputs_dir) / "settings.jsonl"
        self.cache_dir = Path(cache_dir)
        self._commit = commit
        self._code: tuple[str, bool] | None = None  # read at the first publish
        self._index: tuple[list | None, dict] = (None, {})  # manifest rows -> by key

    @classmethod
    def from_env(cls) -> Outputs:
        """``OCR_OUTPUTS_BUCKET`` (default gs://grabar-ocr-outputs) and
        ``OCR_OUTPUTS_DIR`` (default data/ocr_outputs) point a dry run elsewhere."""
        return cls(bucket_from_url(os.environ.get("OCR_OUTPUTS_BUCKET", f"gs://{BUCKET}")),
                   Path(os.environ.get("OCR_OUTPUTS_DIR", OUTPUTS_DIR)),
                   Path(os.environ.get("OCR_OUTPUTS_CACHE", CACHE_DIR)))

    # -- reading the manifest

    def records(self) -> list[Record]:
        return [Record(**row) for row in self._rows()]

    def _rows(self) -> list[dict]:
        head, rows = _read_jsonl(self.manifest_path, MANIFEST_FORMAT)
        if head is not None and head.get("bucket") != self.bucket.url:
            raise ValueError(f"{self.manifest_path} tracks {head.get('bucket')}, "
                             f"not {self.bucket.url}")
        return rows

    def _by_key(self) -> dict[tuple, list[Record]]:
        """The records by (layout, engine, page), extended in place when the manifest only
        grew (``_read_jsonl`` then returns the old rows plus the new ones)."""
        rows = self._rows()
        old, index = self._index
        n = len(old) if old is not None else 0
        if old is None or len(rows) < n or (n and rows[n - 1] is not old[n - 1]):
            index, n = {}, 0
        if old is not rows:
            for row in rows[n:]:
                rec = Record(**row)
                index.setdefault(rec.key, []).append(rec)
            self._index = (rows, index)
        return index

    def settings_table(self) -> dict[str, dict]:
        _, rows = _read_jsonl(self.settings_path, SETTINGS_FORMAT)
        return {row["id"]: row["settings"] for row in rows}

    def history(self, layout: str, engine: str, page: int) -> list[Record]:
        """Every record of one page of one engine, oldest first; the last is current."""
        return list(self._by_key().get((layout, engine, page), []))

    def current(self, layout: str, engine: str, page: int,
                settings: str | None = None) -> Record | None:
        """The newest record for the page (with ``settings``, the newest made with them)."""
        recs = [r for r in self.history(layout, engine, page)
                if settings is None or r.settings == settings]
        return recs[-1] if recs else None

    def pages(self, layout: str, engine: str) -> list[int]:
        return sorted({r.page for r in self.records() if r.layout == layout
                       and r.engine == engine})

    # -- reading files

    def fetch(self, rec: Record) -> Path:
        """The local copy of ``rec``'s file, downloaded if missing; verified either way."""
        local = self.cache_dir / rec.path
        if local.exists():
            self._check(local.read_bytes(), rec, f"local copy {local}")
            return local
        data = self.bucket.get(rec.path)
        self._check(data, rec, f"{self.bucket.url}/{rec.path}")
        _write_atomic(local, data)
        return local

    def read(self, rec: Record) -> tuple[dict, dict[str, str]]:
        """``(header, {region: text})`` of ``rec``'s file, refused unless its sha256 matches."""
        data = self.fetch(rec).read_bytes()
        self._check(data, rec, str(self.cache_dir / rec.path))  # unchanged since fetch
        return parse_page(data)

    @staticmethod
    def _check(data: bytes, rec: Record, where: str) -> None:
        got = hashlib.sha256(data).hexdigest()
        if got != rec.sha256:
            raise IntegrityError(f"{where}: sha256 {got[:16]}…, but the manifest says "
                                 f"{rec.sha256[:16]}…; refusing to read it")

    # -- writing

    def publish(self, *, layout: str, engine: str, settings: dict, page: int,
                lines: dict[str, str], header: dict | None = None) -> Record:
        """Write one page of ``engine``'s readings locally, upload it, and append its
        manifest record. Returns the current record; if it already holds exactly these
        readings, nothing is written and that record is returned.

        One writer per (layout, engine) at a time: ``common.lock`` on the engine's local
        folder, as a predictions file is locked today (a runner can ``common.hold`` it for
        its whole run). The manifest itself takes any number of appenders."""
        for name in (layout, engine):
            if not _NAME.match(name):
                raise ValueError(f"{name!r}: a layout id or engine must be one path segment")
        data = page_bytes(layout, engine, settings, page, lines, header)
        sha = hashlib.sha256(data).hexdigest()
        sid = common.settings_id(settings)
        path = f"{layout}/{engine}/{sid}/page_{page}/{sha[:16]}.jsonl"
        try:
            with common.lock(self.cache_dir / layout / engine):
                return self._publish(layout, engine, settings, sid, page, lines, data, sha,
                                     path)
        except common.Busy as e:
            raise common.Busy(f"{layout}/{engine}: {e}") from None

    def _publish(self, layout, engine, settings, sid, page, lines, data, sha, path) -> Record:
        prev = self.current(layout, engine, page)
        if prev is not None and prev.sha256 == sha:
            return prev
        _write_atomic(self.cache_dir / path, data)  # 1. locally
        try:  # 2. upload
            self.bucket.create(path, data)
        except AlreadyExists:  # the same bytes published before (e.g. an A -> B -> A run)
            self._check(self.bucket.get(path), _stub(path, sha), f"{self.bucket.url}/{path}")
        self._add_settings(sid, settings)
        if self._code is None:  # once per process, not per page
            self._code = self._commit()
        commit, dirty = self._code
        rec = Record(path=path, sha256=sha, bytes=len(data), layout=layout, engine=engine,
                     settings=sid, page=page, lines=len(lines),
                     generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
                     commit=commit, dirty=dirty, supersedes=prev.path if prev else None)
        self._append(self.manifest_path, MANIFEST_FORMAT, {"bucket": self.bucket.url},
                     asdict(rec))  # 3. the manifest, last: a record means the file is there
        return rec

    def _add_settings(self, sid: str, settings: dict) -> None:
        known = self.settings_table()
        if sid in known:
            if known[sid] != settings:  # a 48-bit collision, or a hand-edited table
                raise IntegrityError(f"settings id {sid} is already other settings")
            return
        self._append(self.settings_path, SETTINGS_FORMAT, {},
                     {"id": sid, "settings": settings})

    def _append(self, path: Path, fmt: str, head: dict, row: dict) -> None:
        with _appending(path) as f:
            f.seek(0)
            text = f.read()  # under the lock: no other appender is mid-line
            if not text:
                f.write(json.dumps({"format": fmt, "version": VERSION, **head},
                                   ensure_ascii=False) + "\n")
            else:  # the header only: the rest needn't be parsed to append
                h, _ = _read_jsonl(path, fmt, text.split("\n", 1)[0])
                if any(h.get(k) != v for k, v in head.items()):
                    raise ValueError(f"{path} header {h} doesn't match {head}")
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    # -- checking everything

    def verify(self, download: bool = True) -> list[str]:
        """Problems with the manifest: unknown settings ids, a path that isn't its hash,
        a broken supersedes chain, and (``download``) a file missing or not matching."""
        problems = []
        settings = self.settings_table()
        last: dict[tuple, str] = {}
        for rec in self.records():
            if rec.settings not in settings:
                problems.append(f"{rec.path}: settings {rec.settings} not in the table")
            if not rec.path.endswith(f"/{rec.sha256[:16]}.jsonl"):
                problems.append(f"{rec.path}: path doesn't match sha256 {rec.sha256[:16]}")
            if rec.supersedes != last.get(rec.key):
                problems.append(f"{rec.path}: supersedes {rec.supersedes}, but the current "
                                f"file was {last.get(rec.key)}")
            last[rec.key] = rec.path
            if download:
                try:
                    head, lines = self.read(rec)
                except (IntegrityError, FileNotFoundError) as e:
                    problems.append(str(e))
                    continue
                if (head["layout"], head["engine"], head["page"]) != rec.key or \
                        head["settings_id"] != rec.settings or len(lines) != rec.lines:
                    problems.append(f"{rec.path}: header or line count differs from the record")
        return problems


def _stub(path: str, sha: str) -> Record:
    return Record(path=path, sha256=sha, bytes=0, layout="", engine="", settings="", page=0,
                  lines=0, generated_at="", commit="", dirty=False, supersedes=None)


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="current pages per layout and engine")
    v = sub.add_parser("verify", help="check every manifest record (downloads each file)")
    v.add_argument("--no-download", action="store_true", help="check the manifest only")
    p = sub.add_parser("pull", help="download the current files of a layout and engine")
    p.add_argument("layout")
    p.add_argument("engine")
    a = ap.parse_args(argv)
    out = Outputs.from_env()

    if a.cmd == "list":
        cur: dict[tuple, Record] = {}
        for rec in out.records():
            cur[rec.key] = rec
        counts: dict[tuple, list[int]] = {}
        for (layout, engine, _), rec in cur.items():
            c = counts.setdefault((layout, engine), [0, 0])
            c[0] += 1
            c[1] += rec.lines
        for (layout, engine), (pages, lines) in sorted(counts.items()):
            print(f"{layout}  {engine}: {pages} pages, {lines} lines")
    elif a.cmd == "verify":
        problems = out.verify(download=not a.no_download)
        for line in problems:
            print(line)
        n = len(out.records())
        print(f"{n} records, {len(problems)} problems")
        sys.exit(1 if problems else 0)
    elif a.cmd == "pull":
        pages = out.pages(a.layout, a.engine)
        for page in pages:
            out.fetch(out.current(a.layout, a.engine, page))
        print(f"{len(pages)} pages in {out.cache_dir / a.layout / a.engine}")


if __name__ == "__main__":
    main()
