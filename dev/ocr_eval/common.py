"""Shared plumbing for the OCR engine runners. Stdlib only: every engine venv imports it.

    runs/ocr_eval/crops/<region>.png       written by export_crops.py (repo venv);
                                           p520/5ca6df5c851878ef.png (``crop_path``)
    data/ocr_predictions/<engine>.json     written by each run_*.py, read by score.py:
                                           {"lines": {region: text}, ...}

Predictions are keyed by region (docs/backlog/region_keyed_data.md): ``_write`` stores
every line under its region, resolving a line id through the layout
(``layout.lines(page)``), and ``by_id`` reads a section back as ``{line id: value}``
through the layout. ``stale`` keeps the keys it was set aside under (old ids among them).
Only crops named by region are read: a crop named by line id (``p520.013.png``, as
exported before regions) shows the line as it was when exported, which may not be the
shape its id has now, so the runners refuse it and ask for a re-export.

Pass ``--set ceiling`` to any runner to work on the ceiling set instead
(``runs/ocr_eval/ceiling_crops/`` -> ``data/ocr_predictions/ceiling/``; see ceiling.py).

Drop-cap lines (Phase 11, "Drop-cap lines"): the lines of the drop-cap list (``DROP_CAPS``)
also have a ``scaled`` crop beside their plain one, ``p520/<geometry>.scaled.png``
(``crop_path(region, "scaled")``, cut by ``export_crops --drop-caps``). A runner given
``--drop-caps`` reads a listed line from it, and records the list it used in its settings
(``drop_caps_settings``); without the flag every line is read from its plain crop.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import queue
import signal
import sys
import threading
import time
import unicodedata
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import FrameType
from typing import Any

import books
from dev.line_review import jsonfmt, layout

REPO_ROOT = books.root()  # the chosen book's data root (books/)
CODE_ROOT = books.CODE_ROOT  # this checkout: .env, tessdata, the git commit
CROPS_DIR = REPO_ROOT / "runs" / "ocr_eval" / "crops"
PREDICTIONS_DIR = REPO_ROOT / "data" / "ocr_predictions"
# The drop-cap lines of the layout and their capitals' boxes (experiments/drop_caps/sweep.py)
DROP_CAPS = REPO_ROOT / "data" / "drop_caps" / f"{layout.LAYOUT_ID}.jsonl"
# Listed lines read from their plain crop all the same: rule D's capital is found only in
# part (p547.045's broken Հ), so its scaled crop keeps the capital's other pieces in place
# and adds a stray stroke (checked by eye, 2026-12-03).
PLAIN_RULES = ("D",)
DROP_CAPS_CUT = Path(__file__).with_name("drop_caps.py")  # the cut (repo venv; not imported here)


# The book-wide run's line set (dev/ocr_eval/bookwide.py): every line of the book, so it
# reads the ceiling set's crops (``ceiling export`` cuts one for every line), and its
# predictions are scratch, published per page to the outputs bucket, never committed.
BOOK = "book"
BOOK_PREDICTIONS_DIR = REPO_ROOT / "runs" / "bookwide" / "predictions"


def use_set(name: str) -> None:
    """Point the runners at another line set ("testset" is the default; "ceiling"; "book",
    the book-wide run: the ceiling crops, predictions under ``runs/bookwide/``)."""
    global CROPS_DIR, PREDICTIONS_DIR
    if name == BOOK:
        CROPS_DIR = REPO_ROOT / "runs" / "ocr_eval" / "ceiling_crops"
        PREDICTIONS_DIR = BOOK_PREDICTIONS_DIR
    elif name != "testset":
        CROPS_DIR = REPO_ROOT / "runs" / "ocr_eval" / f"{name}_crops"
        PREDICTIONS_DIR = REPO_ROOT / "data" / "ocr_predictions" / name


class UnknownLine(ValueError):
    """A key that is neither a region nor a line id of the layout."""


def to_region(key: str, cache: dict | None = None) -> str:
    """The region data on ``key`` (a region, or a line id of the layout) is stored under."""
    region = layout.region_of(key, cache=cache)
    if region is None:
        raise UnknownLine(f"{key} is neither a region nor a line of layout {layout.LAYOUT_ID}")
    return region


def to_regions(section: dict, cache: dict | None = None) -> dict:
    """``section`` re-keyed by region (``to_region``); refuses two keys on one region."""
    cache = {} if cache is None else cache
    out: dict = {}
    for k, v in section.items():
        r = to_region(k, cache)
        if r in out and out[r] != v:
            raise UnknownLine(f"{k}: its region {r} is already keyed with another value")
        out[r] = v
    return out


def by_id(section: dict, cache: dict | None = None) -> dict:
    """A region-keyed section (``lines``, ``no_reading``) read through the layout:
    ``{line id: value}`` of every line of the layout whose region it has, in reading
    order. Regions no line of the layout has (an older shape) are left out."""
    cache = {} if cache is None else cache
    out = {}
    for page in sorted({layout.page_of(r) for r in section if layout.is_region(r)}):
        for i, r in layout.page_lines(page, cache=cache).items():
            if r in section:
                out[i] = section[r]
    return out


def crop_path(region: str, variant: str | None = None) -> Path:
    """Where the crop of ``region`` is exported: ``CROPS_DIR/p520/5ca6df5c851878ef.png``,
    or with ``variant`` (``"scaled"``, a drop-cap line's) ``…/5ca6df5c851878ef.scaled.png``."""
    return CROPS_DIR / (f"{region}.{variant}.png" if variant else f"{region}.png")


def drop_cap_entries() -> dict[str, dict]:
    """The lines of the drop-cap list (``DROP_CAPS``) read from a ``scaled`` crop,
    ``{region: record}``: every one but those of ``PLAIN_RULES``."""
    rows = DROP_CAPS.read_text(encoding="utf-8").splitlines()[1:]  # after the header
    return {r["region"]: r for r in (json.loads(x) for x in rows if x.strip())
            if r["rule"] not in PLAIN_RULES}


def drop_caps_settings() -> dict:
    """What a run that reads drop-cap lines from their ``scaled`` crop adds to its settings:
    the crop, the list it took the lines from, the rules read from the plain crop
    (``PLAIN_RULES``) and the cut (``drop_caps.py``): sha256s, first 12 hex characters. A
    change to the list or to the code that cuts the crop changes the settings id."""
    return {"crop": "scaled",
            "list_sha256": hashlib.sha256(DROP_CAPS.read_bytes()).hexdigest()[:12],
            "plain_rules": list(PLAIN_RULES),
            "cut_sha256": hashlib.sha256(DROP_CAPS_CUT.read_bytes()).hexdigest()[:12]}


def drop_cap_crops(regions) -> dict[str, Path]:
    """``{region: scaled crop}`` for each of ``regions`` on the drop-cap list. Exits if one
    of them has no ``scaled`` crop: export them first (``export_crops --drop-caps``)."""
    listed = drop_cap_entries()
    out = {r: crop_path(r, "scaled") for r in regions if r in listed}
    missing = sorted(r for r, p in out.items() if not p.exists())
    if missing:
        sys.exit(f"{len(missing)} drop-cap lines have no scaled crop in {CROPS_DIR} "
                 f"(e.g. {', '.join(missing[:3])}): run `uv run python -m dev.ocr_eval.export_crops "
                 "--set <set> --drop-caps` first")
    return out


def crop_region(png: Path) -> str | None:
    """The region a crop shows, from its path (``p520/<geometry>.png``); None for any
    other name. A crop named by line id isn't read as a region: its image is the line as
    it was when exported, and the line may have been reshaped since."""
    named = f"{png.parent.name}/{png.stem}"
    return named if layout.is_region(named) else None


def crop_paths(keys: list[str] | None = None) -> list[Path]:
    """Exported crops (named by region), optionally limited to the lines ``keys``
    (regions or line ids), in path order. Exits if the crops dir holds only crops named
    by line id or baseline key: re-export them by region."""
    paths = sorted(p for p in CROPS_DIR.glob("p*/*.png") if crop_region(p))
    if not paths:
        old = any(CROPS_DIR.glob("p*.png"))
        sys.exit(f"No crops named by region in {CROPS_DIR}"
                 + (" (only crops named by line id, which may show an older shape of the line)"
                    if old else "") + ": export them first (`common.crop_path`)")
    if keys is None:
        return paths
    cache: dict = {}
    want = {layout.region_of(k, cache=cache) for k in keys} - {None}
    return [p for p in paths if crop_region(p) in want]


def load_predictions(engine: str) -> dict:
    """The predictions file of ``engine`` as stored: ``lines`` and ``no_reading`` keyed by
    region (``by_id`` reads them by line id)."""
    path = PREDICTIONS_DIR / f"{engine}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def run(engine: str, settings: dict, recognize, *, only_missing: bool = True,
        workers: int = 1, drop_caps: bool = False) -> None:
    """Call ``recognize(png_path) -> str`` on every crop and write the predictions file,
    each reading under the crop's region (``crop_region``).

    With ``only_missing`` (default), lines already predicted with the same settings are
    kept, so new picks can be added without re-running the whole set. ``workers`` > 1
    runs lines concurrently (for API engines, where each call mostly waits).

    A line whose ``recognize`` raises gets no reading (the next run asks again) and is
    recorded in the file's ``failures`` (``{region: reason}``, the last error), until a run
    reads it.

    ``drop_caps``: read the drop-cap list's lines (``drop_cap_entries``) from their ``scaled`` crop
    (``drop_cap_crops``), and add ``drop_caps_settings`` to ``settings`` under
    ``drop_caps``.
    """
    if drop_caps:
        settings = {**settings, "drop_caps": drop_caps_settings()}
    try:
        with lock(PREDICTIONS_DIR / f"{engine}.json"):
            _run(engine, settings, recognize, only_missing, workers, drop_caps)
    except Busy as e:
        sys.exit(str(e))


def _run(engine: str, settings: dict, recognize, only_missing: bool, workers: int,
         drop_caps: bool = False) -> None:
    old = load_predictions(engine)
    keep = old.get("lines", {}) if only_missing and old.get("settings") == settings else {}
    # kept lines come from a run with these same settings; whether *all* of the file's
    # lines did is only known if the old file said so
    uniform = not keep or bool(old.get("uniform_settings"))
    lines = dict(keep)
    crops = {crop_region(p): p for p in crop_paths()}
    if drop_caps:
        scaled = drop_cap_crops(crops)
        crops.update(scaled)
        print(f"{engine}: {len(scaled)} drop-cap lines read from their scaled crop")
    # a failure is kept while its line still has a crop to ask about, with the same settings
    same = only_missing and old.get("settings") == settings
    failures = {r: why for r, why in old.get("failures", {}).items()
                if r in crops and r not in keep} if same else {}
    todo = [(r, p) for r, p in crops.items() if r not in keep]
    print(f"{engine}: {len(todo)} to predict, {len(keep)} kept")
    start = time.time()
    done = 0

    def handle(item: tuple[str, Path], fut) -> None:
        nonlocal done
        done += 1
        region, png = item
        try:
            lines[region] = fut.result()
            failures.pop(region, None)
        except Exception as e:  # one bad line shouldn't lose the run
            print(f"  {region} ({png.name}): {type(e).__name__}: {e}", flush=True)
            failures[region] = f"{type(e).__name__}: {str(e)[:200]}"
        if done % 10 == 0 or done == len(todo):
            print(f"  {done}/{len(todo)} ({(time.time() - start) / done:.1f} s/line)", flush=True)
            _write(engine, settings, lines, uniform=uniform, failures=failures)

    interrupted = True  # until drain returns: a second Ctrl-C still saves what was collected
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            interrupted = drain(pool, lambda item: recognize(item[1]), todo, handle)
    finally:
        _write(engine, settings, lines, uniform=uniform, failures=failures)
        if failures:
            print(f"{engine}: {len(failures)} lines have no reading (``failures``); "
                  "run again to ask for them", flush=True)
    if interrupted:
        sys.exit(130)


class _NotSent(Exception):
    """Raised in place of a call a worker took from the queue after Ctrl-C: never made."""


DRAIN_POLL = 0.1  # seconds: how soon drain's main thread acts on a Ctrl-C it has counted


def drain(pool, fn, items, handle) -> bool:
    """Submit ``fn(item)`` to ``pool`` for each of ``items`` and call ``handle(item,
    future)`` as each completes; True if interrupted.

    On Ctrl-C (even while submitting) the calls not started yet are never sent (a paid API
    bills every call), and the ones already in flight are still collected, so what they cost
    isn't thrown away; a second Ctrl-C abandons those (``KeyboardInterrupt``). The caller
    saves, then exits. An ignored SIGINT (``SIG_IGN``) stays ignored.

    Ctrl-C only counts a press here; nothing is raised into the main thread. A
    ``KeyboardInterrupt`` lands at whatever bytecode the main thread is on: inside
    ``pool.submit`` it can leave a call queued that no one cancels, sent and its result
    lost, or break the pool's own lock, and then every queued call is sent (#181). Instead
    each worker checks for a press under ``gate`` before it calls ``fn``, so no call starts
    once the handler has run (it runs when the main thread next executes bytecode), and the
    main thread acts on the press within ``DRAIN_POLL`` seconds."""
    items = list(items)
    gate, started, handled = threading.Lock(), set(), set()  # indexes into items
    presses, closed = 0, False

    def on_sigint(signum: int, frame: FrameType | None) -> None:
        nonlocal presses
        presses += 1

    def call(k: int) -> Any:
        with gate:
            if presses or closed:
                raise _NotSent
            started.add(k)
        return fn(items[k])

    def collect(fut: Future) -> None:
        k = futures[fut]
        if k in started:  # a call that was made, not one refused or cancelled
            handle(items[k], fut)
            handled.add(k)

    # queue.Queue, not SimpleQueue: on 3.12 a signal near the end of SimpleQueue.get's
    # timeout leaves it waiting with no timeout, and a second Ctrl-C goes unseen
    futures, done, previous = {}, queue.Queue(), None
    try:
        try:
            if signal.getsignal(signal.SIGINT) != signal.SIG_IGN:
                previous = signal.signal(signal.SIGINT, on_sigint)
                if previous is None:  # set outside Python: restore Python's own
                    previous = signal.default_int_handler
        except ValueError:  # not the main thread, which alone gets Ctrl-C
            pass
        for k in range(len(items)):
            if presses:
                break
            fut = pool.submit(call, k)
            futures[fut] = k
            fut.add_done_callback(done.put)
        left, noticed = len(futures), False
        while left:
            try:
                collect(done.get(timeout=DRAIN_POLL))
                left -= 1
            except queue.Empty:
                pass
            if presses and not noticed:
                noticed = True
                for fut in futures:
                    fut.cancel()
                with gate:  # from here on no call starts, so these counts are final
                    not_sent, in_flight = len(items) - len(started), len(started) - len(handled)
                print(f"\ninterrupted: {not_sent} not sent; collecting the {in_flight} in flight "
                      "(Ctrl-C again to abandon them)", flush=True)
            if presses > 1:
                while True:  # what has already come back is collected, not abandoned
                    try:
                        collect(done.get_nowait())
                    except queue.Empty:
                        break
                lost = len(started) - len(handled)
                print(f"\nWARNING: abandoned {lost} calls in flight: they were sent (and are "
                      "billed), but their results are not saved. Exiting once they return.",
                      flush=True)
                raise KeyboardInterrupt
        return presses > 0
    finally:
        with gate:  # leaving early (an error in handle, say): send nothing more either
            closed = True
        for fut in futures:
            fut.cancel()
        if previous is not None:
            signal.signal(signal.SIGINT, previous)


class Busy(RuntimeError):
    """Another process is working on this predictions file."""


_held: dict[Path, list] = {}  # path -> [fd, depth]


def _acquire(path: Path) -> Path:
    path = Path(path).resolve()
    if path in _held:
        _held[path][1] += 1
        return path
    lock_path = path.with_name(f".{path.name}.lock")  # not a *.json: git ignores it
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        holder = os.pread(fd, 300, 0).decode("utf-8", "replace").strip()
        os.close(fd)
        raise Busy(f"{path.name} is in use by {holder or 'another process'}: "
                   "wait for it to finish (or stop it) and run this again") from None
    os.ftruncate(fd, 0)
    os.pwrite(fd, (f"pid {os.getpid()} since "
                   f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} "
                   f"({' '.join(sys.argv)[:200]})").encode("utf-8"), 0)
    _held[path] = [fd, 1]
    return path


def _release(path: Path) -> None:
    held = _held[path]
    held[1] -= 1
    if not held[1]:
        del _held[path]
        os.ftruncate(held[0], 0)
        fcntl.flock(held[0], fcntl.LOCK_UN)
        os.close(held[0])


@contextmanager
def lock(path: Path):
    """Hold the predictions file ``path`` for one writer while a run (or ``outputs.publish``) works on
    it: a second shell on the same file stops with ``Busy`` instead of saving over the
    first one's work. Re-entrant within a process. The OS frees it when the process ends,
    however it ends (``kill -9`` too), so no stale lock is ever left behind."""
    held = _acquire(path)
    try:
        yield
    finally:
        _release(held)


def hold(path: Path) -> None:
    """``lock`` for the rest of the process (a command-line tool's whole run)."""
    _acquire(path)


def _write(engine: str, settings: dict, lines: dict, *, uniform: bool = False,
           no_reading: dict[str, dict] | None = None, fallback: dict[str, str] | None = None,
           failures: dict[str, str] | None = None) -> None:
    """Save a predictions file. ``uniform``: every one of ``lines`` was predicted with
    ``settings`` (the caller knows; the default, False, claims nothing). Only then do the
    readings later set aside from this file say which settings made them. ``no_reading``:
    ``{key: {"reason", "text"}}`` of lines the engine was asked for and gave no usable
    reading, with the answer it rejected (kept out of ``lines``, so scorers skip them;
    written only when non-empty). ``fallback``: ``{key: {"reason", "asked"}}`` of lines of ``lines``
    that hold the OCR reading in place of a corrector's answer (``correct.py``).
    ``failures``: ``{key: reason}`` of lines whose call failed and that have no reading
    (``run``). Each is written only when non-empty.

    Keys of every section are regions or line ids of the layout, stored by region
    (``to_regions``); any other key is refused (``UnknownLine``)."""
    cache: dict = {}
    lines = to_regions(lines, cache)
    no_reading = to_regions(no_reading or {}, cache)
    fallback = to_regions(fallback or {}, cache)
    failures = to_regions(failures or {}, cache)
    PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
    rec = {"engine": engine, "settings": settings}
    if uniform:
        rec["uniform_settings"] = True
    rec["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if no_reading:
        rec["no_reading"] = dict(sorted(no_reading.items()))
    if fallback:
        rec["fallback"] = dict(sorted(fallback.items()))
    if failures:
        rec["failures"] = dict(sorted(failures.items()))
    rec["lines"] = dict(sorted(lines.items()))
    # Atomic (temp file + rename): a run killed mid-write must not leave a truncated file,
    # which every later reader (score, ceiling, correct) would fail on.
    path = PREDICTIONS_DIR / f"{engine}.json"
    with lock(path):
        stale, stale_settings = set_aside(load_predictions(engine), rec["lines"])
        if stale:
            rec["stale"] = stale
        if stale_settings:
            rec["stale_settings"] = stale_settings
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(jsonfmt.dumps(rec, expand=jsonfmt.PREDICTIONS), encoding="utf-8")
        os.replace(tmp, path)


REWRITE_REASONS = ("dropped on rewrite", "replaced on rewrite")


def reading(text: str) -> str:
    """A prediction as the strictest score compares it (``score.normalize(fold=False)``,
    the test set's raw column: NFC, whitespace collapsed). Two texts equal here score the
    same everywhere, so a rewrite that changes only this much isn't a new reading."""
    return " ".join(unicodedata.normalize("NFC", text).split())


def settings_id(settings) -> str:
    return hashlib.sha256(json.dumps(settings, sort_keys=True, ensure_ascii=False)
                          .encode("utf-8")).hexdigest()[:12]


def stale_entry(old: dict, text: str, reason: str, replaced_by, at: str, known: dict) -> dict:
    """A ``stale`` entry for ``text``, a line of the predictions file ``old``.
    ``predicted_before``: the file's last save before the
    line was set aside (the reading is at least that old). ``settings``: an id into
    ``stale_settings`` (``known`` gets it), only if the file says all its lines were made
    with its settings (``uniform_settings``); otherwise left out, not guessed."""
    entry = {"text": text, "reason": reason, "replaced_by": replaced_by, "at": at}
    if old.get("generated_at"):
        entry["predicted_before"] = old["generated_at"]
    if old.get("uniform_settings"):
        sid = settings_id(old.get("settings"))
        entry["settings"] = sid
        known[sid] = old.get("settings")
    return entry


def current_crop(entries: list[dict]) -> int:
    """Index of a line's first ``stale`` entry for its current crop: the one after its
    last set-aside for any reason but a rewrite (``shape changed`` and the like, written by
    the id-keyed ``migrate repair`` before the region migration), or 0 if it has none."""
    return max((i + 1 for i, e in enumerate(entries) if e["reason"] not in REWRITE_REASONS),
               default=0)


def set_aside(old: dict, lines: dict) -> tuple[dict, dict]:
    """The ``stale`` and ``stale_settings`` sections for a rewrite of ``old`` (a
    predictions file) with ``lines``.

    No reading is ever deleted: these files hold paid, nondeterministic runs that the
    committed scores were measured on. A rewrite keeps the old ``stale`` section as it is
    (among it, lines the layout review reshaped, which the id-keyed ``migrate repair`` set
    aside before the region migration; since then a reshaped line is a new region, and
    ``migrate`` no longer touches predictions)
    and adds every old line the new ``lines`` drop, or replace with a materially different
    text (``reading``), in the same ``{key: [{text, reason, replaced_by, at}]}`` form.
    Entries also carry ``predicted_before`` and, when known, ``settings`` (``stale_entry``).

    A run saves as it goes, so a line it hasn't reached yet is first set aside as
    dropped; once the run writes it, the entry becomes "replaced on rewrite", or goes
    if the new text is the same reading (nothing is lost: it is the line).

    That applies only to readings of the line's current crop. Entries up to the line's
    last set-aside for another reason (``shape changed`` and the like) read an older crop, so a new
    reading that matches one is a different prediction, and both are kept."""
    stale = {k: [dict(e) for e in v] for k, v in old.get("stale", {}).items()}
    known = dict(old.get("stale_settings", {}))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for key, text in old.get("lines", {}).items():
        if key in lines and (lines[key] == text or reading(lines[key]) == reading(text)):
            continue
        entries = stale.get(key, [])
        if any(reading(e["text"]) == reading(text) for e in entries[current_crop(entries):]):
            continue
        dropped = key not in lines
        stale.setdefault(key, []).append(stale_entry(
            old, text, REWRITE_REASONS[0] if dropped else REWRITE_REASONS[1],
            None if dropped else key, now, known))
    for key in list(stale):
        cut = current_crop(stale[key])
        kept = stale[key][:cut]  # older crops' readings: never cancelled by a new one
        for e in stale[key][cut:]:
            if e["reason"] in REWRITE_REASONS and key in lines:
                if lines[key] == e["text"] or reading(lines[key]) == reading(e["text"]):
                    continue
                if e["reason"] == REWRITE_REASONS[0]:
                    e = {**e, "reason": REWRITE_REASONS[1], "replaced_by": key}
            kept.append(e)
        if kept:
            stale[key] = kept
        else:
            del stale[key]
    used = {e.get("settings") for v in stale.values() for e in v}
    return dict(sorted(stale.items())), {s: v for s, v in sorted(known.items()) if s in used}


def add_set_arg(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--set", default="testset", help="line set: testset (default), ceiling, or book (the book-wide run)")


def add_drop_caps_arg(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--drop-caps", action="store_true",
                    help="read the drop-cap list's lines from their scaled crop "
                         "(export_crops --drop-caps), recorded in the settings")


def args(description: str) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--redo", action="store_true", help="re-predict every line")
    add_set_arg(ap)
    a = ap.parse_args()
    use_set(a.set)
    return a
