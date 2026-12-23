"""Line transcriptions keyed by region (Phase 10, docs/phase_10_ocr_test_set.md;
docs/backlog/region_keyed_data.md).

Two parts, both general beyond the test set:

- **Transcriptions** live per *task* in ``<private>/transcriptions/<task>/page_<N>.json``
  (``<private>``: the ``grabar-ocr-private`` checkout, ``PRIVATE_ROOT`` below):
  ``{region: {text, status, at, by, prefill, typed_as, recheck?}}``: keyed by the region
  that was typed (``layout.region_id``), with the line id it was typed as. A line is
  looked up through the layout (``layout.lines(page)``), so a line reshaped since it was
  typed has a new region and shows as untyped. The test set is task ``testset`` and is
  typed blank (``prefill`` None). A later task where contributors correct OCR
  predictions uses the same records with ``prefill = {engine, text}``.
- **The test-set sample**: a stratified, append-only pick of verified lines
  (``<private>/transcriptions/testset/sample.json``), topped up as more pages are verified.
  Each pick names its region and the line id it was picked as.
- **The practice keys** (task ``practice``; docs/phase_12_hosted_labeler.md, "Practice
  pages"): every line of the two practice pages, typed blank. Their sample isn't stored:
  ``practice_sample`` lists the pages' lines as the layout has them now.

Every write to a task's files (page files and sample) holds the task's lock
(``locked``): an exclusive ``fcntl.flock`` on ``<task>/.lock``, so the app and a
command-line tool (``ceiling sample``) never save over each other's read-modify-write.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import statistics
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import books

from . import jsonfmt, layout, storage

REPO_ROOT = books.root()  # the chosen book's data root (books/)
# Answers (ceiling, test set, stale, sample picks, pick lists) are kept out of this public
# repo, in the private repo ``grabar-ocr-private`` cloned beside it
# (docs/phase_12_hosted_labeler.md, "Where the data lives"): the Տօնացոյց's at its top,
# another book's in its ``books/<id>/``. ``GRABAR_OCR_PRIVATE`` names another checkout of
# it; a relative path is taken from this checkout's root.
_BOOK = books.current()
_CHECKOUT = books.CODE_ROOT / Path(os.environ.get("GRABAR_OCR_PRIVATE")
                                   or books.CODE_ROOT.parent / "grabar-ocr-private").expanduser()
PRIVATE_ROOT = _CHECKOUT if _BOOK.id == books.DEFAULT else _CHECKOUT / "books" / _BOOK.id
TRANSCRIPTIONS_DIR = PRIVATE_ROOT / "transcriptions"


def transcriptions_dir() -> Path:
    """``TRANSCRIPTIONS_DIR``, refusing when the private checkout isn't there: without it
    every tool would see no answers, and a write would quietly start a new tree outside
    this repo (a fresh ceiling sample, an empty score report)."""
    if not TRANSCRIPTIONS_DIR.parent.is_dir():
        raise FileNotFoundError(
            f"no private checkout at {TRANSCRIPTIONS_DIR.parent}: clone grabar-ocr-private "
            "beside this repo, or set GRABAR_OCR_PRIVATE to a checkout of it")
    return TRANSCRIPTIONS_DIR
TESTSET = "testset"
PRACTICE = "practice"
_RULES = books.rules()  # the chosen book's (books/<id>.py)
PRACTICE_PAGES = _RULES.PRACTICE_PAGES  # the book's, typed blank

STATUSES = ("done", "illegible", "bad-crop")
EXCLUDED_PAGES = _RULES.EXCLUDED_PAGES  # the Տօնացոյց's Paschal table: cells, not lines
DISPLAY_RATIO = 1.4         # line height / page median height for display type
# The test set's quotas (Phase 10, the Տօնացոյց's ``testset`` task): its body strata are
# named by its volumes (``volume`` in books/tonatsoyts.py).
QUOTAS = {"vol1-body": 110, "vol2-body": 110, "display": 50, "drop-cap": 30}
# Max picks per stratum per page, so each stratum spreads through the book as pages are
# verified instead of filling from the first pages (or one stratum crowding out another).
PER_PAGE = {"vol1-body": 2, "vol2-body": 2, "display": 1, "drop-cap": 1}
SEED = "phase10-2026-10-04"
RECHECK_EVERY, RECHECK_CAP = 10, 30


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- the task lock -------------------------------------------------------------------

_guard = threading.Lock()
_thread_locks: dict[Path, threading.RLock] = {}
_held: dict[Path, list] = {}  # lock path -> [fd, depth], for the thread holding it


@contextmanager
def locked(task: str = TESTSET) -> Iterator[None]:
    """Hold ``task``'s lock for a read-modify-write of its files. Exclusive across
    processes (``fcntl.flock`` on ``<task>/.lock`` in the private checkout, which its git
    ignores) and threads, and re-entrant within a thread. Writers wait for each other: each
    holds it for one page or sample write. The OS frees it when the process ends, however
    it ends. Refuses, as ``transcriptions_dir`` does, when the private checkout is missing."""
    path = (transcriptions_dir() / task / ".lock").resolve()
    with _guard:
        thread_lock = _thread_locks.setdefault(path, threading.RLock())
    with thread_lock:
        held = _held.get(path)
        if held is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
            except BaseException:
                os.close(fd)
                raise
            held = _held[path] = [fd, 0]
        held[1] += 1
        try:
            yield
        finally:
            held[1] -= 1
            if not held[1]:
                del _held[path]
                fcntl.flock(held[0], fcntl.LOCK_UN)
                os.close(held[0])


def page_of(key: str) -> int:
    """``p457.023`` -> 457; also regions, ``p520/5ca6df5c851878ef``, and baseline keys,
    ``p520~line_013`` -> 520."""
    return layout.page_of(key)


# --- sample ----------------------------------------------------------------------


def stratum(line: dict, page: int, median_height: float) -> str:
    if line.get("initial"):
        return "drop-cap"
    if line["bbox"][3] - line["bbox"][1] >= DISPLAY_RATIO * median_height:
        return "display"
    return f"{_RULES.volume(page)}-body"


def candidates(verified_pages: list[dict]) -> list[dict]:
    """Every verified line eligible for the sample, with its stratum."""
    out = []
    for rec in verified_pages:
        page = rec["page"]
        if page in EXCLUDED_PAGES or not rec["lines"]:
            continue
        median = statistics.median(l["bbox"][3] - l["bbox"][1] for l in rec["lines"])
        out += [{"id": l["id"], "region": l["region"], "page": page,
                 "stratum": stratum(l, page, median)} for l in rec["lines"]]
    return out


def rank(seed: str, line_id: str) -> str:
    return hashlib.sha256(f"{seed}:{line_id}".encode()).hexdigest()


def new_sample(seed: str = SEED, quotas: dict | None = None, per_page: dict | None = None) -> dict:
    return {"seed": seed, "quotas": dict(quotas or QUOTAS),
            "per_page": dict(per_page or PER_PAGE), "picks": []}


def top_up(sample: dict, pool: list[dict]) -> dict:
    """Fill each stratum's unfilled quota with its lowest-ranked unpicked lines.

    Append-only: existing picks never move here, even if their line has since been
    retired or reshaped (``missing_picks`` reports those until ``migrate repair`` moves
    them). Ranked by line id, as the first picks were; each new pick names its region
    and its id. Refuses a pool with a stratum the quotas don't name: its lines could never
    be picked (the test set's quotas are the Տօնացոյց's; another book's body strata are
    named by its own volumes).
    """
    unnamed = sorted({c["stratum"] for c in pool} - set(sample["quotas"]))
    if unnamed:
        raise ValueError(f"the sample's quotas name no stratum {unnamed}: give this book "
                         "its own quotas before topping up its test set")
    picks = list(sample["picks"])
    taken = {p["id"] for p in picks}
    caps = sample.get("per_page", PER_PAGE)
    used: dict[tuple[str, int], int] = {}
    for p in picks:
        used[p["stratum"], p["page"]] = used.get((p["stratum"], p["page"]), 0) + 1
    for name, quota in sample["quotas"].items():
        need = quota - sum(p["stratum"] == name for p in picks)
        fresh = sorted((c for c in pool if c["stratum"] == name and c["id"] not in taken),
                       key=lambda c: rank(sample["seed"], c["id"]))
        for c in fresh:
            if need <= 0:
                break
            if used.get((name, c["page"]), 0) >= caps.get(name, 1):
                continue
            picks.append({"region": c["region"], "id": c["id"], "stratum": name, "page": c["page"]})
            taken.add(c["id"])
            used[name, c["page"]] = used.get((name, c["page"]), 0) + 1
            need -= 1
    return {**sample, "picks": picks}


def missing_picks(sample: dict, pool: list[dict]) -> list[str]:
    """Ids of picks whose region is no longer a line of ``pool``: the line was reshaped,
    split or merged on re-verification, and ``migrate repair`` hasn't moved the pick yet
    (its typed text stays on the old region until then). Pass the
    whole layout as ``pool``, pages back under review included, or their picks show as
    missing."""
    live = {c["region"] for c in pool}
    return [p["id"] for p in sample["picks"] if p["region"] not in live]


def practice_sample(pages: tuple[int, ...] | None = None) -> dict:
    """The practice task's sample: every line of the practice pages in the layout, in
    reading order, with its stratum (as the test set's, for the counts the page shows).
    Made from the layout each time, so a page re-verified since shows its new lines.
    ``quotas`` and ``population`` are each stratum's count of lines. Raises ValueError
    when a practice page isn't in the layout."""
    pages = tuple(pages or PRACTICE_PAGES)
    records = [layout.page_record(p) for p in pages]
    if None in records:
        missing = [p for p, rec in zip(pages, records) if rec is None]
        raise ValueError(f"practice page(s) {missing} not in layout {layout.LAYOUT_ID}")
    picks = [{"region": c["region"], "id": c["id"], "stratum": c["stratum"], "page": c["page"]}
             for c in candidates(records)]
    counts: dict[str, int] = {}
    for p in picks:
        counts[p["stratum"]] = counts.get(p["stratum"], 0) + 1
    return {"seed": None, "pages": list(pages), "quotas": counts, "population": dict(counts),
            "picks": picks}


def recheck_ids(sample: dict, every: int = RECHECK_EVERY, cap: int = RECHECK_CAP) -> list[str]:
    """Picks queued for the blind second pass: about 1 in ``every``, at most ``cap``."""
    chosen = [p["id"] for p in sample["picks"]
              if int(rank(sample["seed"] + ":recheck", p["id"]), 16) % every == 0]
    return chosen[:cap]


PICK_LIST = "lines.jsonl"  # a /pick task's list of regions to ask about (app.py)


def pick_list_path(task: str) -> Path:
    """``task``'s pick list; a task that has one is a ``/pick`` task."""
    return transcriptions_dir() / task / PICK_LIST


def pick_tasks() -> list[str]:
    """The tasks with a pick list (``/pick`` tasks)."""
    root = transcriptions_dir()
    return sorted(p.parent.name for p in root.glob(f"*/{PICK_LIST}"))


def sample_path(task: str = TESTSET) -> Path:
    return transcriptions_dir() / task / "sample.json"


def load_sample(task: str = TESTSET) -> dict:
    path = sample_path(task)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else new_sample()


def save_sample(sample: dict, task: str = TESTSET) -> None:
    """Write the sample, under the task's lock. A caller that read it to change it holds
    ``locked(task)`` across the read and this write."""
    with locked(task):
        storage.write_atomic(sample_path(task), jsonfmt.dumps(sample, expand=jsonfmt.SAMPLE))


# --- transcriptions --------------------------------------------------------------


def _page_path(page: int, task: str) -> Path:
    return transcriptions_dir() / task / f"page_{page}.json"


def load_page(page: int, task: str = TESTSET) -> dict:
    path = _page_path(page, task)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_page(page: int, task: str, records: dict) -> None:
    storage.write_atomic(_page_path(page, task), jsonfmt.dumps(dict(sorted(records.items()))))


def region_of(key: str, cache: dict | None = None) -> str | None:
    """The region a transcription of ``key`` is stored under: a region as it is, a line id
    through the layout; None if the layout has no such line (a baseline key, a retired id).
    ``cache``: as ``load_line``'s (it also holds the layout pages read)."""
    return layout.region_of(key, cache=None if cache is None else cache.setdefault("layout", {}))


def load_line(key: str, task: str = TESTSET, cache: dict | None = None) -> dict | None:
    """The transcription of ``key`` (a line id of the layout, or a region) for ``task``.
    ``cache``: (page, task) -> records, shared across calls to read each page file once."""
    region = region_of(key, cache)
    if region is None:
        return None
    where = (page_of(region), task)
    if cache is None:
        return load_page(*where).get(region)
    if where not in cache:
        cache[where] = load_page(*where)
    return cache[where].get(region)


def effective_line(key: str, task: str, cache: dict | None = None) -> dict | None:
    """``key``'s transcription for ``task``: its own, else one already typed for the test
    set on the same region, so no line is typed twice. Not for the practice keys: a key
    is the whole page, typed for it, so each of its lines is in the key's own files."""
    rec = load_line(key, task, cache)
    if rec is None and task not in (TESTSET, PRACTICE):
        rec = load_line(key, TESTSET, cache)
    return rec


def geometry(line: dict) -> str:
    """Fingerprint of the line shape a transcription was typed against, rounded to whole
    pixels (unlike a region id, ``layout.geometry``). The id-keyed transcriptions stored
    it, and the migration matched each to its exact shape with it (``region_keys``).
    Region-keyed records don't store it: their region holds the shape."""
    pts = [[round(x), round(y)] for x, y in line["boundary"]]
    return hashlib.sha256(json.dumps(pts).encode()).hexdigest()[:16]


def _typed_region(key: str) -> tuple[str, str]:
    """(region, line id) of a line of the layout to type, by line id or region."""
    region = region_of(key)
    line_id = layout.id_of(region) if region else None
    if line_id is None:
        raise ValueError(f"{key} is not a line of layout {layout.LAYOUT_ID}")
    return region, line_id


def save_line(key: str, *, text: str, status: str, task: str = TESTSET,
              by: str = "maintainer", prefill: dict | None = None,
              geometry: str | None = None, fields: dict | None = None) -> dict:
    """Store one line's transcription under its region (replacing an earlier one, keeping
    its recheck), with the line id it was typed as (``typed_as``). ``key``: a line of the
    layout, by line id or by region. Pass the region the page showed: a line reshaped
    since has a new region, and its old one is refused (not a line of the layout).
    ``geometry`` (the id-keyed callers' shape fingerprint) is accepted and not stored:
    the region holds the shape. ``fields``: more to store on the record, in the same
    write (the pick task's ``choice``)."""
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {STATUSES}")
    region, line_id = _typed_region(key)
    page = page_of(region)
    with locked(task):
        records = load_page(page, task)
        rec = {"text": text, "status": status, "at": _now(), "by": by, "prefill": prefill,
               "typed_as": line_id, **(fields or {})}
        if "recheck" in records.get(region, {}):
            rec["recheck"] = records[region]["recheck"]
        records[region] = rec
        _write_page(page, task, records)
    return rec


def save_recheck(key: str, *, text: str, task: str = TESTSET, by: str = "maintainer") -> dict:
    """Store the blind second pass for a line already transcribed (by line id or region)."""
    region, line_id = _typed_region(key)
    page = page_of(region)
    with locked(task):
        records = load_page(page, task)
        if region not in records:
            raise ValueError(f"{line_id} has no first transcription to recheck")
        records[region]["recheck"] = {"text": text, "at": _now(), "by": by}
        _write_page(page, task, records)
    return records[region]
