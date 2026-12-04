"""
Tests for following re-verified lines (dev.line_review.migrate): sample picks follow their
line id to its new region, typed text of a changed line is set aside in ``stale/``, nothing
is renamed, and every write holds the task's lock.
"""

from __future__ import annotations

import fcntl
import json
import os
import threading
import time

import pytest

from dev.line_review import layout, migrate
from dev.line_review import transcribe as tr

PAGE = 520


def box(y: int) -> list[list[float]]:
    return [[100.0, float(y)], [900.0, float(y)], [900.0, y + 40.0], [100.0, y + 40.0]]


def region(y: int) -> str:
    return layout.region_id(PAGE, box(y))


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    monkeypatch.setattr(layout, "LAYOUT_DIR", tmp_path / "layout")
    (tmp_path / "transcriptions").mkdir()
    (tmp_path / "layout").mkdir()
    return tmp_path


def lay(lines: list[tuple[str, int]], retired: dict | None = None, page: int = PAGE,
        **fields) -> None:
    """Write the layout page: (line id, y) in reading order."""
    rec = {"page": page, "lines": [{"id": i, "region": layout.region_id(page, box(y)),
                                    "boundary": box(y)} for i, y in lines],
           "retired": retired or {}, **fields}
    (layout.LAYOUT_DIR / f"page_{page}.json").write_text(json.dumps(rec))


def typed(line_id: str, y: int, text: str, task: str = "ceiling", at: str = "t") -> None:
    """A transcription on the region of ``line_id`` at ``y``, written as save_line does."""
    records = tr.load_page(PAGE, task)
    records[region(y)] = {"text": text, "status": "done", "at": at, "by": "maintainer",
                          "prefill": None, "typed_as": line_id}
    tr._write_page(PAGE, task, records)


def pick(line_id: str, y: int) -> dict:
    return {"region": region(y), "id": line_id, "stratum": "agree", "page": PAGE}


def stale(dirs, task: str = "ceiling") -> list[dict]:
    return json.loads((dirs / "transcriptions" / task / "stale" / f"page_{PAGE}.json").read_text())


def snapshot(root) -> dict:
    return {p: p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file() and p.name != ".lock"}


def test_unchanged_layout_changes_no_file(dirs):
    lay([("p520.001", 100), ("p520.002", 200)])
    typed("p520.001", 100, "Ա")
    tr.save_sample({"picks": [pick("p520.001", 100), pick("p520.002", 200)],
                    "selected": [{"region": region(200), "id": "p520.002", "reason": "rule"}]},
                   "ceiling")
    before = snapshot(dirs)
    assert migrate.repair() == {}
    assert snapshot(dirs) == before


def test_a_reshaped_line_takes_its_pick_and_sets_its_text_aside(dirs):
    typed("p520.001", 100, "Ա")
    typed("p520.002", 200, "Բ")
    tr.save_sample({"picks": [pick("p520.001", 100), pick("p520.002", 200)],
                    "selected": [{"region": region(200), "id": "p520.002", "reason": "rule"}]},
                   "ceiling")
    lay([("p520.001", 100), ("p520.002", 205)])  # re-verified: p520.002 reshaped

    summary = migrate.repair()

    assert summary == {"ceiling": {"picks": {"moved": 1, "dropped": 0}, "set aside": {PAGE: 1}}}
    sample = tr.load_sample("ceiling")
    assert sample["picks"][0] == pick("p520.001", 100)  # unchanged: nothing moves
    assert sample["picks"][1] == {**pick("p520.002", 205),
                                  "moved_from": {"region": region(200), "id": "p520.002"}}
    assert sample["selected"] == [{"region": region(205), "id": "p520.002", "reason": "rule"}]
    assert "dropped" not in sample  # written only when a pick is dropped
    assert set(tr.load_page(PAGE, "ceiling")) == {region(100)}
    [entry] = stale(dirs)
    assert {k: entry[k] for k in ("region", "typed_as", "reason", "replaced_by")} == {
        "region": region(200), "typed_as": "p520.002", "reason": "shape changed",
        "replaced_by": "p520.002"}
    assert entry["record"] == {"text": "Բ", "status": "done", "at": "t", "by": "maintainer",
                               "prefill": None}
    assert tr.load_line("p520.002", "ceiling") is None  # untyped on its new shape

    before = snapshot(dirs)
    assert migrate.repair() == {}  # idempotent
    assert snapshot(dirs) == before


def test_a_split_line_hands_its_pick_to_its_first_successor(dirs):
    tr.save_sample({"picks": [pick("p520.002", 200)]}, "ceiling")
    typed("p520.002", 200, "Բ")
    # p520.002 split into p520.003 (top) and p520.004; superseded_by isn't in reading order
    lay([("p520.001", 100), ("p520.003", 190), ("p520.004", 230)],
        retired={"p520.002": {"superseded_by": ["p520.004", "p520.003"]}})
    migrate.repair()
    [p] = tr.load_sample("ceiling")["picks"]
    assert (p["id"], p["region"], p["moved_from"]) == (
        "p520.003", region(190), {"region": region(200), "id": "p520.002"})
    [entry] = stale(dirs)
    assert (entry["reason"], entry["replaced_by"]) == ("line split or merged", "p520.003")


def test_a_removed_line_drops_its_pick(dirs):
    tr.save_sample({"picks": [pick("p520.002", 200)]}, "ceiling")
    typed("p520.002", 200, "Բ")
    lay([("p520.001", 100)], retired={"p520.002": {"superseded_by": []}})
    assert migrate.repair()["ceiling"]["picks"] == {"moved": 0, "dropped": 1}
    sample = tr.load_sample("ceiling")
    assert sample["picks"] == []
    [d] = sample["dropped"]
    assert d["id"] == "p520.002" and d["reason"] == "line removed"
    [entry] = stale(dirs)
    assert (entry["reason"], entry["replaced_by"]) == ("line removed", None)


def test_two_picks_merged_into_one_line_keep_one_pick(dirs):
    tr.save_sample({"picks": [pick("p520.001", 100), pick("p520.002", 200)]}, "ceiling")
    lay([("p520.003", 150)], retired={"p520.001": {"superseded_by": ["p520.003"]},
                                      "p520.002": {"superseded_by": ["p520.003"]}})
    migrate.repair()
    sample = tr.load_sample("ceiling")
    assert [p["id"] for p in sample["picks"]] == ["p520.003"]
    [d] = sample["dropped"]
    assert d["id"] == "p520.002" and "onto p520.003, already picked" in d["reason"]


def test_a_pick_moving_onto_a_picked_line_is_dropped(dirs):
    tr.save_sample({"picks": [pick("p520.001", 100), pick("p520.002", 200)]}, "ceiling")
    lay([("p520.001", 100)], retired={"p520.002": {"superseded_by": ["p520.001"]}})
    migrate.repair()
    sample = tr.load_sample("ceiling")
    assert sample["picks"] == [pick("p520.001", 100)]
    assert [d["id"] for d in sample["dropped"]] == ["p520.002"]


def test_a_page_back_under_review_is_left_until_verified_again(dirs):
    typed("p520.002", 200, "Բ")
    tr.save_sample({"picks": [pick("p520.002", 200)]}, "ceiling")
    lay([("p520.002", 205)], resumed_at="t")
    before = snapshot(dirs)
    assert migrate.repair() == {}
    assert snapshot(dirs) == before


def test_a_retry_does_not_set_a_record_aside_twice(dirs, monkeypatch):
    typed("p520.002", 200, "Բ")
    lay([("p520.002", 205)])
    real = tr._write_page

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(tr, "_write_page", fail)
    with pytest.raises(OSError):
        migrate.repair()  # the stale file is written, the page isn't
    monkeypatch.setattr(tr, "_write_page", real)
    migrate.repair()
    assert len(stale(dirs)) == 1 and tr.load_page(PAGE, "ceiling") == {}


def test_a_pick_list_task_keeps_its_answers_on_their_regions(dirs):
    (dirs / "transcriptions" / "gpt-check").mkdir()
    (dirs / "transcriptions" / "gpt-check" / "lines.jsonl").write_text(
        json.dumps({"region": region(200)}) + "\n")
    typed("p520.002", 200, "Բ", task="gpt-check")
    lay([("p520.002", 205)])
    before = snapshot(dirs)
    assert migrate.repair() == {}
    assert snapshot(dirs) == before


def test_repair_waits_for_the_task_lock(dirs):
    """Another writer (here: another open file of the lock, as another process would hold
    it) holds ceiling's lock and types a second line, since reshaped; repair reads the
    task's files only once the lock is released, so it sets both aside, not only the one
    it would have read before."""
    typed("p520.002", 200, "Բ")
    lay([("p520.002", 205)])  # both earlier shapes, 200 and 300, are gone
    fd = os.open(dirs / "transcriptions" / "ceiling" / ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    done = threading.Event()
    worker = threading.Thread(target=lambda: (migrate.repair(), done.set()), daemon=True)
    try:
        worker.start()
        time.sleep(0.3)
        assert not done.is_set()
        typed("p520.003", 300, "Գ", at="t2")  # written under the lock
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    worker.join(5)
    assert done.is_set()
    assert tr.load_page(PAGE, "ceiling") == {}
    assert sorted(e["region"] for e in stale(dirs)) == sorted([region(200), region(300)])


def test_a_retired_id_whose_successors_are_all_gone_is_removed(dirs):
    """Every path through ``superseded_by`` ends at a line superseded by nothing (a dead
    end): no live successor, so the line counts as removed."""
    tr.save_sample({"picks": [pick("p520.002", 200)]}, "ceiling")
    lay([("p520.001", 100)], retired={"p520.002": {"superseded_by": ["p520.009"]},
                                      "p520.009": {"superseded_by": []}})
    migrate.repair()
    sample = tr.load_sample("ceiling")
    assert sample["picks"] == [] and [(d["id"], d["reason"]) for d in sample["dropped"]] == [
        ("p520.002", "line removed")]


def test_a_pick_on_a_page_missing_from_the_layout_stays(dirs):
    tr.save_sample({"picks": [pick("p520.002", 200)]}, "ceiling")
    typed("p520.002", 200, "Բ")
    lay([("p521.001", 100)], page=521)  # p520 has no layout page
    before = snapshot(dirs)
    assert migrate.repair() == {}
    assert snapshot(dirs) == before


def test_a_selected_entry_follows_its_pick_through_a_split(dirs):
    tr.save_sample({"picks": [pick("p520.001", 100), pick("p520.002", 200)],
                    "selected": [{"region": region(100), "id": "p520.001", "reason": "rule"},
                                 {"region": region(200), "id": "p520.002", "reason": "rule"}]},
                   "ceiling")
    lay([("p520.001", 100), ("p520.003", 190), ("p520.004", 230)],
        retired={"p520.002": {"superseded_by": ["p520.003", "p520.004"]}})
    migrate.repair()
    assert tr.load_sample("ceiling")["selected"] == [
        {"region": region(100), "id": "p520.001", "reason": "rule"},
        {"region": region(190), "id": "p520.003", "reason": "rule"}]


def test_each_task_reads_the_layout_under_its_own_lock(dirs, monkeypatch):
    """A page re-verified while an earlier task's pass runs is seen as it is now by the
    next task, not as the earlier pass read it."""
    tr.save_sample({"picks": [pick("p520.001", 100)]}, "ceiling")
    typed("p520.002", 200, "Բ", task="testset")
    lay([("p520.001", 100), ("p520.002", 200)])
    real = migrate.follow_picks

    def follow_then_reverify(task, pages):
        out = real(task, pages)
        if task == "ceiling":  # p520.002 reshaped while ceiling's pass holds its lock
            lay([("p520.001", 100), ("p520.002", 205)])
        return out

    monkeypatch.setattr(migrate, "follow_picks", follow_then_reverify)
    assert migrate.repair() == {"testset": {"set aside": {PAGE: 1}}}
    assert tr.load_page(PAGE, "testset") == {}
    assert [e["region"] for e in stale(dirs, "testset")] == [region(200)]


def test_a_pick_follows_a_line_split_twice(dirs):
    """Re-verified twice before a repair: p520.002 split into .003 and .004, then .003 into
    .005 and .006. ``mint_ids`` leaves the first retirement as it was, so the pick walks
    ``superseded_by`` through both and lands on the first live line in reading order."""
    tr.save_sample({"picks": [pick("p520.002", 200)]}, "ceiling")
    typed("p520.002", 200, "Բ")
    lay([("p520.005", 180), ("p520.006", 195), ("p520.004", 230)],
        retired={"p520.002": {"superseded_by": ["p520.003", "p520.004"]},
                 "p520.003": {"superseded_by": ["p520.005", "p520.006"]}})
    migrate.repair()
    [p] = tr.load_sample("ceiling")["picks"]
    assert (p["id"], p["region"]) == ("p520.005", region(180))
    [entry] = stale(dirs)
    assert (entry["reason"], entry["replaced_by"]) == ("line split or merged", "p520.005")


def test_a_dropped_pick_takes_its_selected_entry_with_it(dirs):
    tr.save_sample({"picks": [pick("p520.001", 100), pick("p520.002", 200)],
                    "selected": [{"region": region(100), "id": "p520.001", "reason": "rule"},
                                 {"region": region(200), "id": "p520.002", "reason": "rule"}]},
                   "ceiling")
    lay([("p520.001", 100)], retired={"p520.002": {"superseded_by": []}})
    migrate.repair()
    sample = tr.load_sample("ceiling")
    assert [d["id"] for d in sample["dropped"]] == ["p520.002"]
    assert sample["selected"] == [{"region": region(100), "id": "p520.001", "reason": "rule"}]
