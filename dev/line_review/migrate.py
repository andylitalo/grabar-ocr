"""Follow re-verified lines: sample picks and typed text (docs/backlog/region_keyed_data.md).

Data is keyed by region (``layout.py``): a line whose shape didn't change keeps its region,
and its data is found through the layout with nothing moved; a reshaped, split or merged
line gets a new region with no data yet, and shows as untyped and un-OCR'd. Nothing is
renamed. Two things still follow a line the review changed, and ``repair`` does both:

- **Sample picks** say which line was sampled (``<task>/sample.json``: ``picks``, and
  ``selected``, the picks a rule chose). A pick whose region is no longer a line of the
  layout follows its line id: to the id's new region if the id is still live (reshaped),
  else, for a retired id, to the first live line in reading order among those it was
  superseded by, through every later split or merge (``superseded_by`` in the page's
  layout record), recording the region and id it left in ``moved_from``. A pick with no
  live successor (``line removed``), or one landing on a line already picked, goes to
  ``dropped``. A ``selected`` entry follows its pick, and goes when its pick is dropped.
- **Typed text of a changed line** (the stale prefill): a transcription whose region is no
  longer a line of the layout is set aside in ``<task>/stale/page_<N>.json`` as
  ``{region, typed_as, reason, replaced_by, at, record}``, the form the conversion wrote,
  with the line id that replaced it, kept as a prefill candidate for the retyping
  (nothing reads it yet). Tasks with a pick list (``transcribe.PICK_LIST``, the ``/pick``
  page) are left alone: their answers are about the region's own crop and readings,
  which stay as they are.

Readings and crops never move: they are of their region, which never changes.

Only pages whose layout record is current are followed: a page back under review
(``resumed_at``) still lists its earlier lines and is left until it is verified again.
Each task's pass holds the task's lock (``transcribe.locked``) from reading the layout,
its sample and page files to writing them, so it waits for the transcribe page and
``ceiling`` instead of saving over them. Every step is idempotent (an entry already set
aside isn't added again), so a repair that fails partway is run again; a second run
prints nothing.

    uv run python -m dev.line_review.migrate repair
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from . import jsonfmt, layout, storage
from . import transcribe as tr


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tasks() -> list[str]:
    root = tr.transcriptions_dir()
    return sorted(p.name for p in root.iterdir() if p.is_dir()) if root.exists() else []


def _stale_path(page: int, task: str) -> Path:
    return tr.transcriptions_dir() / task / "stale" / f"page_{page}.json"


class Pages:
    """The current layout pages, read once each. A page back under review (``resumed_at``)
    or not in the layout is not current: ``lines`` gives None for it."""

    def __init__(self) -> None:
        self._records: dict[int, dict | None] = {}
        self._lines: dict[int, dict[str, str]] = {}
        self._live: dict[int, set[str]] = {}

    def record(self, page: int) -> dict | None:
        if page not in self._records:
            rec = layout.page_record(page)
            current = rec is not None and not rec.get("resumed_at")
            self._records[page] = rec if current else None
            if current:  # from the record already read, as layout.lines builds it
                self._lines[page] = {ln["id"]: ln["region"] for ln in rec["lines"]}
                self._live[page] = set(self._lines[page].values())
        return self._records[page]

    def lines(self, page: int) -> dict[str, str] | None:
        """``{line id: region}`` in reading order, or None if the page isn't current."""
        return None if self.record(page) is None else self._lines[page]

    def is_live(self, region: str) -> bool | None:
        """Whether ``region`` is a line of its page now; None if the page isn't current."""
        page = layout.page_of(region)
        return None if self.record(page) is None else region in self._live[page]

    def successor(self, page: int, line_id: str | None) -> tuple[str | None, str | None, str]:
        """Where a line of ``page`` known by ``line_id`` went: (new id, its region, reason).
        The id itself if live (``shape changed``); else the first live line in reading
        order among those its retired id was superseded by, followed through every later
        split or merge (``line split or merged``); else, when every path ends at a line
        superseded by nothing, (None, None, ``line removed``)."""
        lines = self.lines(page) or {}
        if line_id in lines:
            return line_id, lines[line_id], "shape changed"
        retired = (self.record(page) or {}).get("retired", {})
        live, seen, todo = set(), set(), [line_id]
        while todo:
            i = todo.pop()
            if i in seen:
                continue
            seen.add(i)
            if i in lines:
                live.add(i)
            else:
                todo += retired.get(i, {}).get("superseded_by", [])
        first = next((i for i in lines if i in live), None)
        if first is None:
            return None, None, "line removed"
        return first, lines[first], "line split or merged"


def follow_picks(task: str, pages: Pages) -> dict[str, int]:
    """Move ``task``'s sample picks on regions the layout no longer has to their line's
    successor (or to ``dropped``); the numbers moved and dropped. Call holding
    ``tr.locked(task)``."""
    if not tr.sample_path(task).exists():
        return {}
    sample = tr.load_sample(task)
    gone = {p["region"] for p in sample["picks"] if pages.is_live(p["region"]) is False}
    if not gone:
        return {}
    taken = {p["region"] for p in sample["picks"] if p["region"] not in gone}
    picks, dropped, moved_to, lost = [], list(sample.get("dropped", [])), {}, set()
    for p in sample["picks"]:
        if p["region"] not in gone:
            picks.append(p)
            continue
        new_id, new_region, why = pages.successor(layout.page_of(p["region"]), p["id"])
        if new_region is None or new_region in taken:
            if new_region is not None:
                why = f"{why}, onto {new_id}, already picked"
            dropped.append({**p, "reason": why, "at": _now()})
            lost.add(p["region"])
            continue
        taken.add(new_region)
        moved_to[p["region"]] = (new_region, new_id)
        picks.append({**p, "region": new_region, "id": new_id,
                      "moved_from": {"region": p["region"], "id": p["id"]}})
    sample["picks"] = picks
    if dropped:
        sample["dropped"] = dropped
    if sample.get("selected"):
        sample["selected"] = [
            {**s, "region": moved_to[s["region"]][0], "id": moved_to[s["region"]][1]}
            if s.get("region") in moved_to else s
            for s in sample["selected"] if s.get("region") not in lost]
    tr.save_sample(sample, task)
    return {"moved": len(moved_to), "dropped": len(lost)}


def set_aside(task: str, page: int, pages: Pages) -> int:
    """Set aside ``task``'s transcriptions on ``page`` whose region the layout no longer
    has, in ``stale/`` (a prefill candidate for retyping; nothing reads it yet); the number
    set aside. Call holding ``tr.locked(task)``."""
    lines = pages.lines(page)
    if lines is None:
        return 0
    records = tr.load_page(page, task)
    gone = [r for r in records if not pages.is_live(r)]
    if not gone:
        return 0
    entries = []
    for region in gone:
        record = dict(records.pop(region))
        typed_as = record.pop("typed_as", None)
        new_id, _, why = pages.successor(page, typed_as)
        entries.append({"region": region, "typed_as": typed_as, "reason": why,
                        "replaced_by": new_id, "at": _now(), "record": record})
    # The stale file first, then the page. If the page write then fails, a retry finds the
    # records again: skip those already set aside (same region, same typing).
    path = _stale_path(page, task)
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    seen = {(s.get("region"), s["record"].get("at")) for s in old}
    new = [e for e in entries if (e["region"], e["record"].get("at")) not in seen]
    if new:
        storage.write_atomic(path, jsonfmt.dumps(old + new))
    tr._write_page(page, task, records)
    return len(gone)


def _typed_pages(task: str) -> list[int]:
    return sorted(int(p.stem.split("_")[1])
                  for p in (tr.transcriptions_dir() / task).glob("page_*.json"))


def repair() -> dict[str, dict]:
    """Follow every task's picks and set aside typed text of lines the layout no longer
    has; returns (and prints) what changed, per task. Idempotent: run it after
    re-verifying pages, and again after a failure, until it prints nothing."""
    summary = {}
    for task in _tasks():
        with tr.locked(task):
            # Read the layout under the lock, once per task: a page re-verified while an
            # earlier task's pass held its lock is seen as it is now.
            pages = Pages()
            picks = follow_picks(task, pages)
            stale = {} if tr.pick_list_path(task).exists() else {
                page: n for page in _typed_pages(task) if (n := set_aside(task, page, pages))}
        if picks or stale:
            summary[task] = {**({"picks": picks} if picks else {}),
                             **({"set aside": stale} if stale else {})}
            print(f"{task}: {summary[task]}")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["repair"])
    ap.parse_args()
    repair()


if __name__ == "__main__":
    main()
