"""ceiling.score with a typed line the OCR engines have no prediction for (yet)."""

from __future__ import annotations

import json
import os
import signal
import threading
from contextlib import contextmanager
from typing import Iterator

import pytest

from dev.line_review import transcribe as tr
from dev.ocr_eval import ceiling, common


def by_region(R: dict[str, str], lines: dict) -> dict:
    """``lines`` by line id -> the region-keyed section a predictions file stores."""
    return {R[k]: v for k, v in lines.items()}


def pick(R: dict[str, str], k: str, stratum: str, **more) -> dict:
    return {"region": R[k], "id": k, "stratum": stratum, "page": 520, **more}


def test_score_skips_typed_lines_without_predictions(tmp_path, monkeypatch, test_layout):
    R = test_layout("p520.001", "p520.002")
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    (tmp_path / "reports").mkdir()
    pred_dir = tmp_path / "data" / "ocr_predictions" / "ceiling"
    pred_dir.mkdir(parents=True)
    # p520.002 was reshaped on verify: its predictions were dropped, then it was retyped
    for engine in ceiling.ENGINES:
        (pred_dir / f"{engine}.json").write_text(json.dumps({"lines": by_region(R, {"p520.001": "Ա"})}))
    (pred_dir / "corr-x.json").write_text(json.dumps(
        {"lines": by_region(R, {"p520.001": "Ա", "p520.002": "Բ"})}))
    tr.save_sample({"seed": "s", "population": {"agree": 10, "disagree": 0},
                    "quotas": {"agree": 2, "disagree": 0},
                    "picks": [pick(R, "p520.001", "agree"), pick(R, "p520.002", "agree")]}, "ceiling")
    for k, text in (("p520.001", "Ա"), ("p520.002", "Բ")):
        tr.save_line(k, text=text, status="done", task="ceiling")
    ceiling.score()  # used to raise KeyError on p520.002
    report = (tmp_path / "reports" / "phase11_ceiling.md").read_text()
    assert "1 more typed lines wait for the OCR engines to be re-run" in report


def test_a_rewrite_of_a_predictions_file_keeps_its_stale_section(tmp_path, monkeypatch, test_layout):
    from dev.ocr_eval import common
    R = test_layout("p520.001", "p520.002", "p520.003")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    stale = {"p520~line_002": [{"text": "Բ", "reason": "shape changed", "replaced_by": "p520.002", "at": "t"}]}
    (tmp_path / "corr-x.json").write_text(json.dumps({"lines": {R["p520.001"]: "Ա"}, "stale": stale}))
    common._write("corr-x", {}, {"p520.001": "Ա", "p520.003": "Գ"})  # line ids: stored by region
    rec = json.loads((tmp_path / "corr-x.json").read_text())
    assert rec["stale"] == stale and set(rec["lines"]) == {R["p520.001"], R["p520.003"]}
    assert common.by_id(rec["lines"]) == {"p520.001": "Ա", "p520.003": "Գ"}
    assert not list(tmp_path.glob(".*.tmp"))


def test_a_key_the_layout_does_not_have_is_refused(tmp_path, monkeypatch, test_layout):
    test_layout("p520.001")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    for key in ("p520~line_001", "p520.002"):
        with pytest.raises(common.UnknownLine):
            common._write("corr-x", {}, {key: "Ա"})
    assert not (tmp_path / "corr-x.json").exists()


def test_the_corrector_only_fills_lines_without_a_correction():
    from dev.ocr_eval.correct import missing_lines, new_lines
    out = {"p520.001": "kept", "p520.002": "kept"}
    assert missing_lines(["p520.001", "p520.002", "p520.003"], out) == ["p520.003"]
    assert new_lines({"p520.001": "new", "p520.003": "new"}, out) == {"p520.003": "new"}


def test_a_rewrite_never_deletes_a_prediction(tmp_path, monkeypatch, test_layout):
    """A rewrite that drops or replaces lines (--redo, a settings change) sets the old
    readings aside under ``stale``: paid corrector runs must not be lost (PR #9 lost the
    v2/v3/v5 and Gemini 4 corrections of pages 463-492 that way)."""
    R = test_layout("p520.001", "p520.002", "p520.003")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    migrated = [{"text": "Զ", "reason": "shape changed", "replaced_by": "p520.004", "at": "t"}]
    (tmp_path / "corr-x.json").write_text(json.dumps({
        "lines": {R["p520.001"]: "Ա", R["p520.002"]: "Բ", R["p520.003"]: "Գ"},
        "stale": {"p520~line_004": migrated}}))
    common._write("corr-x", {}, {"p520.001": "Ա", "p520.002": "Բբ"})
    rec = json.loads((tmp_path / "corr-x.json").read_text())
    assert rec["lines"] == {R["p520.001"]: "Ա", R["p520.002"]: "Բբ"}
    assert rec["stale"]["p520~line_004"] == migrated
    assert [(e["text"], e["reason"], e["replaced_by"]) for e in rec["stale"][R["p520.002"]]] == [
        ("Բ", "replaced on rewrite", R["p520.002"])]
    assert [(e["text"], e["reason"], e["replaced_by"]) for e in rec["stale"][R["p520.003"]]] == [
        ("Գ", "dropped on rewrite", None)]

    # writing again (e.g. the next incremental save) adds nothing twice
    common._write("corr-x", {}, {"p520.001": "Ա", "p520.002": "Բբ"})
    assert json.loads((tmp_path / "corr-x.json").read_text())["stale"] == rec["stale"]

    # a line predicted again with its old text is the line, not a stale copy of it
    common._write("corr-x", {}, {"p520.001": "Ա", "p520.002": "Բբ", "p520.003": "Գ"})
    rec = json.loads((tmp_path / "corr-x.json").read_text())
    assert R["p520.003"] not in rec["stale"] and rec["lines"][R["p520.003"]] == "Գ"


def test_redo_of_a_runner_sets_the_earlier_run_aside(tmp_path, monkeypatch, test_layout):
    """``run(..., only_missing=False)`` saves partial results as it goes; the earlier
    run's readings survive every save."""
    R = _crops(tmp_path, monkeypatch, test_layout, ["p520.001", "p520.002"])
    (tmp_path / "eng.json").write_text(json.dumps({"settings": {"v": 1},
                                                   "lines": {R["p520.001"]: "old", R["p520.002"]: "Բ"}}))
    new = {R["p520.001"]: "new", R["p520.002"]: "Բ"}
    common.run("eng", {"v": 2}, lambda png: new[common.crop_region(png)], only_missing=False)
    rec = json.loads((tmp_path / "eng.json").read_text())
    assert rec["lines"] == new
    assert [e["text"] for e in rec["stale"][R["p520.001"]]] == ["old"] and R["p520.002"] not in rec["stale"]


def test_a_crop_named_by_line_id_is_never_read_as_a_region(tmp_path, monkeypatch, test_layout):
    """A crop exported before regions (``p520.001.png``) shows the line as it was then,
    maybe not the shape its id has now: the runners refuse a crops dir holding only those,
    and beside crops named by region they are ignored."""
    R = test_layout("p520.001")
    crops = tmp_path / "crops"
    crops.mkdir()
    for name in ("p520.001", "p520~line_009"):
        (crops / f"{name}.png").write_bytes(b"")
    monkeypatch.setattr(common, "CROPS_DIR", crops)
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    with pytest.raises(SystemExit, match="only crops named by line id"):
        common.run("eng", {}, lambda png: "Ա")
    assert not (tmp_path / "eng.json").exists()
    path = common.crop_path(R["p520.001"])
    path.parent.mkdir()
    path.write_bytes(b"")
    common.run("eng", {}, lambda png: common.crop_region(png))
    assert json.loads((tmp_path / "eng.json").read_text())["lines"] == {R["p520.001"]: R["p520.001"]}
    assert common.crop_paths(["p520.001"]) == [path]


def _crops(tmp_path, monkeypatch, test_layout, keys) -> dict[str, str]:
    """Crops of the lines ``keys``, named by region; {line id: region}."""
    R = test_layout(*keys)
    crops = tmp_path / "crops"
    monkeypatch.setattr(common, "CROPS_DIR", crops)
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    for k in keys:
        path = common.crop_path(R[k])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
    return R


def test_a_redo_saved_in_steps_labels_and_records_what_it_replaced(tmp_path, monkeypatch, test_layout):
    """A redo saves every 10 lines, so lines it hasn't reached are set aside as dropped at
    first; at the end each old reading is "replaced on rewrite" (or gone, if the new text
    is the same reading), with the run and settings that made it."""
    ids = [f"p520.{i:03d}" for i in range(1, 26)]
    R = _crops(tmp_path, monkeypatch, test_layout, ids)
    keys = sorted(R[i] for i in ids)
    old = {k: f"Ա{i}" for i, k in enumerate(keys)}
    (tmp_path / "eng.json").write_text(json.dumps(
        {"settings": {"v": 1}, "uniform_settings": True, "generated_at": "T1", "lines": old}))
    new = dict(old, **{keys[0]: "Բ0", keys[24]: "Բ24", keys[12]: " Ա12 "})  # 2 changed, 1 only spaced
    common.run("eng", {"v": 2}, lambda png: new[common.crop_region(png)], only_missing=False)
    rec = json.loads((tmp_path / "eng.json").read_text())
    assert rec["lines"] == new
    assert sorted(rec["stale"]) == [keys[0], keys[24]]
    sid = common.settings_id({"v": 1})
    for k in (keys[0], keys[24]):
        [e] = rec["stale"][k]
        assert (e["text"], e["reason"], e["replaced_by"], e["predicted_before"], e["settings"]) == (
            old[k], "replaced on rewrite", k, "T1", sid)
    assert rec["stale_settings"] == {sid: {"v": 1}}
    assert rec["uniform_settings"]  # a redo made every line with {"v": 2}


def test_settings_are_recorded_only_when_known(tmp_path, monkeypatch, test_layout):
    """A file that doesn't say all its lines came from its settings (made before the
    flag, or a corrector that kept corrections from a run with other settings) gives its
    set-aside readings no ``settings``: missing beats misleading."""
    R = test_layout("p520.001", "p520.002")
    a, b = R["p520.001"], R["p520.002"]
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    (tmp_path / "corr-x.json").write_text(json.dumps(
        {"settings": {"prompt": "old"}, "generated_at": "T1", "lines": {a: "Ա", b: "Բ"}}))
    common._write("corr-x", {"prompt": "new"}, {a: "Ա", b: "Բբ"})  # uniform not claimed
    rec = json.loads((tmp_path / "corr-x.json").read_text())
    [e] = rec["stale"][b]
    assert "settings" not in e and e["predicted_before"] == "T1"
    assert "stale_settings" not in rec and "uniform_settings" not in rec


def test_only_a_material_change_is_set_aside():
    """Spacing and Unicode composition score the same everywhere; folded punctuation
    doesn't (the test set's raw column), so it counts."""
    old = {"settings": {}, "lines": {"a": "Եբր.", "b": "ա  բ", "c": "ե\u0582", "d": "Եբր."}}
    stale, _ = common.set_aside(old, {"a": "Եբր.", "b": "ա բ", "c": "ե\u0582 ", "d": "Եբր․"})
    assert list(stale) == ["d"]


def test_an_older_crops_reading_survives_a_matching_new_reading():
    """A reading set aside before the line was re-cut read another crop: a new reading of
    the current crop that matches it is a different prediction, so both are kept
    (2026-11-23: 20 v4 readings on pp.464-491 were dropped this way)."""
    older = [{"text": "Ա", "reason": "replaced on rewrite", "replaced_by": "a", "at": "t1"},
             {"text": "Բ", "reason": "shape changed", "replaced_by": "a", "at": "t2"}]
    old = {"settings": {}, "lines": {}, "stale": {"a": older}}
    stale, _ = common.set_aside(old, {"a": "Ա"})
    assert stale["a"] == older
    # Within one crop, a rewrite that restores the reading still cancels its entry.
    current = older + [{"text": "Գ", "reason": "replaced on rewrite", "replaced_by": "a", "at": "t3"}]
    stale, _ = common.set_aside({**old, "stale": {"a": current}}, {"a": "Գ"})
    assert stale["a"] == older


@contextmanager
def _sigint(handler) -> Iterator[None]:
    """SIGINT handled by ``handler`` inside the block, then as before."""
    previous = signal.signal(signal.SIGINT, handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


@pytest.fixture
def ctrl_c() -> Iterator[None]:
    """Ctrl-C as at a terminal (Python's own handler), even when pytest was started with
    SIGINT ignored, as a job started with ``&`` from a script is: ``drain`` leaves that be."""
    with _sigint(signal.default_int_handler):
        yield


def _said(monkeypatch, *phrases: str) -> dict[str, threading.Event]:
    """An event per phrase, set once ``common`` prints it. A call waits on one to stay in
    flight until ``drain`` has acted on a Ctrl-C (it prints as it does), where a sleep only
    hoped it had, and lost the bet under load (#181)."""
    events = {p: threading.Event() for p in phrases}

    def print_(*args, **kwargs) -> None:
        print(*args, **kwargs)
        for phrase, event in events.items():
            if phrase in " ".join(map(str, args)):
                event.set()

    monkeypatch.setattr(common, "print", print_, raising=False)
    return events


def test_drain_cancels_unsent_calls_and_keeps_the_ones_in_flight(ctrl_c, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    said = _said(monkeypatch, "interrupted:")
    calls, got = [], []

    def call(i):
        calls.append(i)
        if i == 2:
            os.kill(os.getpid(), signal.SIGINT)
            assert said["interrupted:"].wait(10)  # still in flight when drain stops the rest
        return i

    with ThreadPoolExecutor(max_workers=1) as pool:
        interrupted = common.drain(pool, call, range(20), lambda i, f: got.append(f.result()))
    assert interrupted and calls == [0, 1, 2] and sorted(got) == [0, 1, 2]


def test_ctrl_c_in_the_main_thread_lets_handle_finish(ctrl_c):
    """Ctrl-C raises nothing into the main thread, whatever it is doing: raised inside
    ``pool.submit`` it could leave a call queued that nothing cancels (sent, and its result
    lost) or break the pool's lock; here, inside ``handle``, it would cut a save short."""
    from concurrent.futures import ThreadPoolExecutor
    calls, got, before = [], [], signal.getsignal(signal.SIGINT)

    def handle(i, fut) -> None:
        if i == 0:
            os.kill(os.getpid(), signal.SIGINT)
        got.append(fut.result())  # a KeyboardInterrupt would have been raised before this

    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            interrupted = common.drain(pool, lambda i: calls.append(i) or i, range(20), handle)
        except KeyboardInterrupt:  # caught, or it would stop the whole test session
            pytest.fail("Ctrl-C raised a KeyboardInterrupt into the main thread")
    assert interrupted and 0 in got and sorted(got) == calls == list(range(len(calls)))
    assert signal.getsignal(signal.SIGINT) == before  # put back


def test_ctrl_c_while_submitting_sends_nothing_more(ctrl_c, monkeypatch):
    """#181's own case: a KeyboardInterrupt raised inside ``pool.submit``, after it had
    queued an item, left drain no future to cancel, so that call was sent after the press
    and its result lost (old drain: calls [0, 4], 4 never handled)."""
    from concurrent.futures import ThreadPoolExecutor
    said = _said(monkeypatch, "interrupted:")
    calls, got, first = [], [], threading.Event()

    class Pool(ThreadPoolExecutor):
        queued = 0

        def submit(self, fn, /, *args, **kwargs):
            fut = super().submit(fn, *args, **kwargs)
            self.queued += 1
            if self.queued == 5:  # the first call in flight, four more queued: Ctrl-C
                assert first.wait(10)
                os.kill(os.getpid(), signal.SIGINT)
            return fut

    def call(i):
        calls.append(i)
        first.set()
        assert said["interrupted:"].wait(10)  # in flight until drain has acted
        return i

    with Pool(max_workers=1) as pool:
        try:
            interrupted = common.drain(pool, call, range(20), lambda i, f: got.append(f.result()))
        except KeyboardInterrupt:  # caught, or it would stop the whole test session
            pytest.fail("Ctrl-C raised a KeyboardInterrupt into the main thread")
    assert interrupted and calls == [0] and got == [0]


def test_an_ignored_ctrl_c_stays_ignored():
    """SIGINT set to ``SIG_IGN`` (a job started with ``&`` from a script) is left alone, as
    Python itself does: a SIGINT then stops nothing, and every call is sent and collected."""
    from concurrent.futures import ThreadPoolExecutor
    calls, got = [], []

    def call(i):
        calls.append(i)
        if i == 2:
            os.kill(os.getpid(), signal.SIGINT)
        return i

    with _sigint(signal.SIG_IGN), ThreadPoolExecutor(max_workers=1) as pool:
        interrupted = common.drain(pool, call, range(20), lambda i, f: got.append(f.result()))
        assert signal.getsignal(signal.SIGINT) == signal.SIG_IGN
    assert not interrupted and calls == sorted(got) == list(range(20))


def test_drain_sends_nothing_more_when_handle_fails():
    from concurrent.futures import ThreadPoolExecutor
    calls, started, release = [], threading.Event(), threading.Event()

    def call(i):
        calls.append(i)
        if i == 1:
            started.set()
            release.wait(10)  # in flight while handle(0) fails
        return i

    def handle(i, fut) -> None:
        started.wait(10)
        raise OSError("disk full")

    with pytest.raises(OSError), ThreadPoolExecutor(max_workers=1) as pool:
        try:
            common.drain(pool, call, range(20), handle)
        finally:
            release.set()
    assert calls == [0, 1]


def test_ctrl_c_during_a_run_saves_what_was_predicted(tmp_path, monkeypatch, test_layout, ctrl_c):
    _crops(tmp_path, monkeypatch, test_layout, [f"p520.{i:03d}" for i in range(1, 21)])
    said = _said(monkeypatch, "interrupted:")
    calls = []

    def recognize(png):
        calls.append(common.crop_region(png))
        if len(calls) == 3:
            os.kill(os.getpid(), signal.SIGINT)
            assert said["interrupted:"].wait(10)
        return "Ա"

    with pytest.raises(SystemExit) as exit_:
        common.run("eng", {}, recognize, workers=1)
    assert exit_.value.code == 130 and len(calls) == 3
    assert json.loads((tmp_path / "eng.json").read_text())["lines"] == {k: "Ա" for k in calls}


def test_a_second_ctrl_c_warns_and_still_saves_what_was_collected(tmp_path, monkeypatch, test_layout, capsys,
                                                                  ctrl_c):
    _crops(tmp_path, monkeypatch, test_layout, [f"p520.{i:03d}" for i in range(1, 21)])
    said = _said(monkeypatch, "interrupted:", "WARNING: abandoned")
    calls = []

    def recognize(png):
        calls.append(common.crop_region(png))
        if len(calls) == 3:  # Ctrl-C; then, while this call is still in flight, Ctrl-C again
            os.kill(os.getpid(), signal.SIGINT)
            assert said["interrupted:"].wait(10)
            os.kill(os.getpid(), signal.SIGINT)
            assert said["WARNING: abandoned"].wait(10)
        return "Ա"

    with pytest.raises(KeyboardInterrupt):
        common.run("eng", {}, recognize, workers=1)
    out = capsys.readouterr().out
    assert "17 not sent" in out and "WARNING: abandoned 1 calls in flight" in out
    assert json.loads((tmp_path / "eng.json").read_text())["lines"] == {k: "Ա" for k in calls[:2]}


def test_a_second_process_cannot_write_the_same_file(tmp_path):
    import subprocess
    import sys
    path = tmp_path / "eng.json"
    probe = ("import sys; from dev.ocr_eval import common\n"
             "try:\n    common.hold(sys.argv[1])\nexcept common.Busy as e:\n    sys.exit(f'busy: {e}')")
    with common.lock(path):
        with common.lock(path):  # re-entrant in the process that holds it
            pass
        r = subprocess.run([sys.executable, "-c", probe, str(path)], capture_output=True, text=True)
        assert r.returncode == 1 and "busy" in r.stderr and f"pid {os.getpid()}" in r.stderr
    r = subprocess.run([sys.executable, "-c", probe, str(path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr  # released


def test_restrata_resorts_the_drawn_picks_and_a_second_run_changes_nothing(tmp_path, monkeypatch, capsys,
                                                                          test_layout):
    """After the engines re-read reshaped lines, ``restrata`` moves each pick to its
    current stratum and recounts the population, keeping the picks themselves."""
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    pred_dir = tmp_path / "data" / "ocr_predictions" / "ceiling"
    pred_dir.mkdir(parents=True)
    # p520.001 now agrees (drawn as a disagreement); p520.002 now disagrees (drawn agreeing);
    # p520.003 is unchanged; p520.004 agrees after normalization (doubled space); p520.005 isn't picked
    tess = {"p520.001": "Ա", "p520.002": "Բ", "p520.003": "Գ", "p520.004": "Դ  Ե", "p520.005": "Զ"}
    paddle = {"p520.001": "Ա", "p520.002": "Չ", "p520.003": "Գ", "p520.004": "Դ Ե", "p520.005": "Ձ"}
    R = test_layout(*tess)
    for engine, lines_ in zip(ceiling.ENGINES, (tess, paddle)):
        (pred_dir / f"{engine}.json").write_text(json.dumps({"lines": by_region(R, lines_)}))
    picks = [pick(R, "p520.001", "disagree", was="p520~line_001"),
             pick(R, "p520.002", "agree"), pick(R, "p520.003", "agree")]
    drawn = {"seed": "s", "engines": list(ceiling.ENGINES), "population": {"agree": 7, "disagree": 3},
             "quotas": {"disagree": 1, "agree": 2}, "made_at": "T", "picks": picks}
    tr.save_sample(drawn, "ceiling")
    tr.save_line("p520.002", text="Բ", status="done", task="ceiling")

    ceiling.restrata()
    smp = tr.load_sample("ceiling")
    assert smp["population"] == {"agree": 3, "disagree": 2}
    assert [(p["id"], p["stratum"]) for p in smp["picks"]] == [
        ("p520.001", "agree"), ("p520.002", "disagree"), ("p520.003", "agree")]
    assert smp["picks"][0]["was"] == "p520~line_001"  # picks keep every other field
    assert {k: v for k, v in smp.items() if k not in ("picks", "population")} == {
        k: v for k, v in drawn.items() if k not in ("picks", "population")}
    out = capsys.readouterr().out
    assert "p520.002: agree -> disagree (typed)" in out and "2 of 3 picks changed" in out

    before = tr.sample_path("ceiling").read_bytes()
    ceiling.restrata()
    assert tr.sample_path("ceiling").read_bytes() == before
    assert "unchanged" in capsys.readouterr().out



def test_restrata_holds_the_lock_from_load_to_save(tmp_path, monkeypatch, test_layout):
    """The sample is read and written under one hold of the ceiling lock, so a pick typed
    or added between them isn't overwritten."""
    import contextlib

    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    pred_dir = tmp_path / "data" / "ocr_predictions" / "ceiling"
    pred_dir.mkdir(parents=True)
    R = test_layout("p520.001")
    for engine, text in zip(ceiling.ENGINES, ("Ա", "Չ")):
        (pred_dir / f"{engine}.json").write_text(json.dumps({"lines": {R["p520.001"]: text}}))
    tr.save_sample({"seed": "s", "engines": list(ceiling.ENGINES), "population": {"agree": 1, "disagree": 0},
                    "quotas": {}, "made_at": "T", "picks": [pick(R, "p520.001", "agree")]}, "ceiling")
    events, depth = [], [0]
    real_locked, real_load, real_save = tr.locked, tr.load_sample, tr.save_sample

    @contextlib.contextmanager
    def locked(task=tr.TESTSET):
        with real_locked(task):
            depth[0] += 1
            try:
                yield
            finally:
                depth[0] -= 1

    monkeypatch.setattr(tr, "locked", locked)
    monkeypatch.setattr(tr, "load_sample", lambda *a: (events.append(("load", depth[0])), real_load(*a))[1])
    monkeypatch.setattr(tr, "save_sample", lambda *a: (events.append(("save", depth[0])), real_save(*a))[1])
    ceiling.restrata()
    assert events == [("load", 1), ("save", 1)]

def test_restrata_refuses_a_pick_the_engines_have_not_read(tmp_path, monkeypatch, test_layout):
    R = test_layout("p520.001", "p520.002")
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    pred_dir = tmp_path / "data" / "ocr_predictions" / "ceiling"
    pred_dir.mkdir(parents=True)
    for engine in ceiling.ENGINES:
        (pred_dir / f"{engine}.json").write_text(json.dumps({"lines": by_region(R, {"p520.001": "Ա"})}))
    tr.save_sample({"seed": "s", "population": {"agree": 1, "disagree": 0},
                    "quotas": {"agree": 2, "disagree": 0},
                    "picks": [pick(R, "p520.001", "agree"), pick(R, "p520.002", "agree")]}, "ceiling")
    before = tr.sample_path("ceiling").read_bytes()
    with pytest.raises(SystemExit, match="p520.002"):
        ceiling.restrata()
    assert tr.sample_path("ceiling").read_bytes() == before


def test_an_engines_interval_does_not_move_when_another_file_is_added(tmp_path, monkeypatch, test_layout):
    """The bootstrap used to share one generator across rows, so adding a corrector's
    predictions shifted every later row's 95% interval."""
    monkeypatch.setattr(ceiling, "BOOTSTRAP", 400)
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    (tmp_path / "reports").mkdir()
    pred_dir = tmp_path / "data" / "ocr_predictions" / "ceiling"
    pred_dir.mkdir(parents=True)
    ids = [f"p520.{i:03d}" for i in range(1, 61)]  # enough lines for the intervals to differ
    R = test_layout(*ids)
    ref = {k: "ԱԲԳԴԵԶԷԸԹԺԻԼ"[i % 12] for i, k in enumerate(ids)}
    tess = by_region(R, {k: ("Ս" if i % 3 == 0 else t) for i, (k, t) in enumerate(ref.items())})
    paddle = by_region(R, {k: ("Ս" if i % 4 == 0 else t) for i, (k, t) in enumerate(ref.items())})
    for engine, lines_ in zip(ceiling.ENGINES, (tess, paddle)):
        (pred_dir / f"{engine}.json").write_text(json.dumps({"lines": lines_}))
    picks = [pick(R, k, "agree" if tess[R[k]] == paddle[R[k]] else "disagree") for k in ids]
    tr.save_sample({"seed": "s", "population": {"agree": 60, "disagree": 40},
                    "quotas": {"agree": 30, "disagree": 30}, "picks": picks}, "ceiling")
    for k, text in ref.items():
        tr.save_line(k, text=text, status="done", task="ceiling")

    def rows() -> dict[str, str]:
        ceiling.score()
        report = (tmp_path / "reports" / "phase11_ceiling.md").read_text().split("\n## ")[0]
        return {line.split("`")[1]: line for line in report.splitlines() if line.startswith("| `")}

    (pred_dir / "corr-b.json").write_text(json.dumps({"lines": tess}))
    before = rows()
    for name in ("corr-a1", "corr-a2", "corr-a3"):  # read before corr-b
        (pred_dir / f"{name}.json").write_text(json.dumps({"lines": paddle}))
    after = rows()
    assert "corr-a1" in after and before["corr-b"].split("|")[6].strip() != "–"
    assert {e: after[e] for e in before} == before  # corr-b is read after corr-a


def _ceiling_set(tmp_path, monkeypatch, test_layout, ref: dict[str, str], strata: dict[str, str],
                 population: dict[str, int]):
    """A tmp ceiling set: both OCR engines read every line as typed; returns the
    predictions dir and a function that scores and returns {engine: report row cells}.
    Write predictions files by line id with ``write``; they are stored by region."""
    R = test_layout(*ref)
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "transcriptions")
    (tmp_path / "reports").mkdir()
    pred_dir = tmp_path / "data" / "ocr_predictions" / "ceiling"
    pred_dir.mkdir(parents=True)
    for engine in ceiling.ENGINES:
        (pred_dir / f"{engine}.json").write_text(json.dumps({"lines": by_region(R, ref)}))
    picks = [pick(R, k, strata[k]) for k in ref]
    tr.save_sample({"seed": "s", "population": population,
                    "quotas": {s: sum(v == s for v in strata.values()) for s in population},
                    "picks": picks}, "ceiling")
    for k, text in ref.items():
        tr.save_line(k, text=text, status="done", task="ceiling")

    def rows() -> dict[str, list[str]]:
        ceiling.score()
        report = (tmp_path / "reports" / "phase11_ceiling.md").read_text().split("\n## ")[0]  # main table
        return {line.split("`")[1]: [c.strip() for c in line.split("|")[2:-1]]
                for line in report.splitlines() if line.startswith("| `")}

    def write(name: str, lines: dict, no_reading: dict | None = None,
              fallback: dict | None = None) -> None:
        rec = {"lines": by_region(R, lines)}
        if no_reading is not None:
            rec["no_reading"] = by_region(R, no_reading)
        if fallback is not None:
            rec["fallback"] = by_region(R, fallback)
        (pred_dir / f"{name}.json").write_text(json.dumps(rec))

    return write, rows


def test_a_no_reading_line_counts_wrong_and_an_absent_line_is_left_out(tmp_path, monkeypatch, test_layout):
    """An image-only corrector's ``no_reading`` lines were asked for and not answered:
    wrong. A line the corrector never ran on stays out of its rate; coverage shows both."""
    ids = [f"p520.{i:03d}" for i in range(1, 9)]
    ref = dict(zip(ids, "ԱԲԳԴԵԶԷԸ"))
    write, rows = _ceiling_set(tmp_path, monkeypatch, test_layout, ref, {k: "agree" for k in ids},
                               {"agree": 100, "disagree": 0})
    answered = {k: ref[k] for k in ids[:5]}  # all right
    write("corr-img", answered, {ids[5]: {"reason": "drift", "text": "Ս"}})  # ids[6:] never run
    write("corr-partial", answered)
    write("corr-full", {k: ref[k] for k in ids[:7]}, {ids[7]: {"reason": "drift", "text": "Ս"}})
    got = rows()
    # coverage, wrong on disagree, wrong on agree, error-free, interval, per error, broke
    assert got["corr-img"][:4] == ["5/8 + 1 no reading", "0/0", "1/6", "**83.3%**"]
    assert got["corr-img"][6] == "1"  # the engines agreed and were right: broken
    assert got["corr-partial"][:4] == ["5/8", "0/0", "0/5", "**100.0%**"]
    assert got["tess-calfa-n"][0] == "8/8"

    # The common-lines table: only engines that cover every typed line (a no-reading
    # line counts as covered), with the same cells less coverage.
    report = (tmp_path / "reports" / "phase11_ceiling.md").read_text()
    common_part = report.split("## On the lines every engine covers")[1].split("\n## ")[0]
    table = {line.split("`")[1]: [c.strip() for c in line.split("|")[2:-1]]
             for line in common_part.splitlines() if line.startswith("| `")}
    assert set(table) == {"corr-full", *ceiling.ENGINES}
    assert got["corr-full"][0] == "7/8 + 1 no reading" and table["corr-full"] == got["corr-full"][1:]
    assert "Left out: `corr-img`, `corr-partial`" in common_part


def test_fallback_lines_are_scored_on_the_ocr_they_hold_and_reported_apart(tmp_path, monkeypatch,
                                                                            test_layout):
    """A corrector's ``fallback`` lines hold the OCR in place of its answer: scored on that
    text, counted apart from the answered lines in coverage, and listed in their own
    section. Without any ``fallback`` section the report has no such section."""
    ids = [f"p520.{i:03d}" for i in range(1, 7)]
    ref = dict(zip(ids, "ԱԲԳԴԵԶ"))
    write, rows = _ceiling_set(tmp_path, monkeypatch, test_layout, ref, {k: "agree" for k in ids},
                               {"agree": 100, "disagree": 0})
    write("corr", {k: ref[k] for k in ids})
    got = rows()
    report = (tmp_path / "reports" / "phase11_ceiling.md").read_text()
    assert got["corr"][:4] == ["6/6", "0/0", "0/6", "**100.0%**"]
    assert "## Fallback lines" not in report

    # ids[4] kept a wrong OCR, ids[5] a right one; p520.007, a line of the book nobody
    # typed, fell back too: counted among the engine's fallback lines, not scored.
    untyped = "p520.007"
    R = test_layout(untyped)
    lines = {**{k: ref[k] for k in ids}, ids[4]: "Ս", untyped: "Է"}
    fb = {ids[4]: {"reason": "too_far", "asked": 1}, ids[5]: {"reason": "missing", "asked": 2},
          untyped: {"reason": "echoed", "asked": 1}}
    pred_dir = tmp_path / "data" / "ocr_predictions" / "ceiling"
    (pred_dir / "corr.json").write_text(json.dumps({"lines": by_region(R, lines),
                                                    "fallback": by_region(R, fb)}))
    write("corr-other", {k: ref[k] for k in ids})
    # One fallback line and one no-reading line: both counted apart in coverage.
    write("corr-mixed", {k: ref[k] for k in ids[:5]},
          no_reading={ids[5]: {"reason": "too_far", "text": "Ս"}},
          fallback={ids[4]: {"reason": "too_far", "asked": 1}})
    got = rows()
    # coverage, wrong on disagree, wrong on agree, error-free, interval, per error, broke
    assert got["corr"][:4] == ["4/6 + 2 fallback", "0/0", "1/6", "**83.3%**"]
    assert got["corr-other"][0] == "6/6"
    assert got["corr-mixed"][:4] == ["4/6 + 1 fallback + 1 no reading", "0/0", "1/6", "**83.3%**"]
    report = (tmp_path / "reports" / "phase11_ceiling.md").read_text()
    section = report.split("## Fallback lines")[1].split("\n## ")[0]
    assert "| `corr` | 3 | 2 | 1 |" in section
    assert "| `corr-mixed` | 1 | 1 | 0 |" in section
    assert "corr-other" not in section
    assert untyped not in section  # only typed lines are listed
    assert f"- `corr` `{ids[4]}` (too_far, asked 1): wrong, ref `Ե`, holds `Ս`" in section
    assert f"- `corr` `{ids[5]}` (missing, asked 2): right" in section


def test_the_bootstrap_is_paired_and_seeded(tmp_path, monkeypatch, test_layout):
    """One set of resamples, drawn once per score from the seed alone, scores every
    engine: two engines with the same readings get the same interval, whatever their
    names, and a second run writes the same table."""
    monkeypatch.setattr(ceiling, "BOOTSTRAP", 300)
    ids = [f"p520.{i:03d}" for i in range(1, 41)]
    ref = {k: "ԱԲԳԴԵԶԷԸԹԺԻԼ"[i % 12] for i, k in enumerate(ids)}
    strata = {k: "disagree" if i % 2 else "agree" for i, k in enumerate(ids)}
    write, rows = _ceiling_set(tmp_path, monkeypatch, test_layout, ref, strata,
                               {"agree": 60, "disagree": 40})
    noisy = {k: ("Ս" if i % 5 == 0 else t) for i, (k, t) in enumerate(ref.items())}
    for name in ("corr-a", "corr-zz"):
        write(name, noisy)

    draws = []
    real = ceiling._resamples
    monkeypatch.setattr(ceiling, "_resamples", lambda *a: draws.append(a) or real(*a))
    first = rows()
    assert len(draws) == 1  # one draw for all engines
    assert first["corr-a"][4] == first["corr-zz"][4] != "–"
    assert first["corr-a"][4].split("–")[0] != first["corr-a"][4].split("–")[1]
    assert rows() == first

    typed = {k: (strata[k], ref[k]) for k in ids}
    assert real(typed, 50) == real(typed, 50)
    for rs in real(typed, 50):  # each stratum resampled at its own size, from its own lines
        assert all(len(rs[s]) == sum(v == s for v in strata.values()) for s in rs)
        assert all(strata[k] == s for s, ks in rs.items() for k in ks)


def test_an_engine_missing_from_a_resampled_stratum_is_noted_or_has_no_interval(tmp_path, monkeypatch,
                                                                                 test_layout):
    """A resample can hold none of a sparse engine's lines in a stratum. Such resamples are
    left out and noted; past MAX_SKIPPED of them the interval would be too narrow to show.
    A no-reading line on the disagree stratum counts wrong there too."""
    ids = [f"p520.{i:03d}" for i in range(1, 21)]
    ref = {k: "ԱԲԳԴԵԶԷԸԹԺ"[i % 10] for i, k in enumerate(ids)}
    strata = {k: "disagree" if i < 10 else "agree" for i, k in enumerate(ids)}
    write, rows = _ceiling_set(tmp_path, monkeypatch, test_layout, ref, strata,
                               {"agree": 60, "disagree": 40})
    agree = {k: ref[k] for k in ids[10:]}
    # 1 of 10 disagreements: (9/10)^10 ≈ 35% of resamples miss it, so no interval
    write("corr-one", {ids[0]: ref[ids[0]], **agree})
    # 3 of 10, one a no reading: (7/10)^10 ≈ 3% are missed, so an interval and a note
    write("corr-three", {ids[0]: ref[ids[0]], ids[1]: ref[ids[1]], **agree},
          {ids[2]: {"reason": "drift", "text": "Ս"}})
    got = rows()
    report = (tmp_path / "reports" / "phase11_ceiling.md").read_text()
    assert got["corr-one"][3] == "**100.0%**" and got["corr-one"][4] == "–"
    assert "- `corr-one`: " in report and "too many to show an interval." in report
    assert got["corr-three"][:2] == ["12/20 + 1 no reading", "1/3"]
    assert got["corr-three"][4] != "–"
    [note] = [line for line in report.splitlines() if line.startswith("- `corr-three`:")]
    skipped = int(note.split(": ")[1].split(" of ")[0])
    assert 0 < skipped <= ceiling.MAX_SKIPPED * ceiling.BOOTSTRAP and "leaves them out" in note
    assert "- `corr-a" not in report and "- `tess" not in report  # full coverage: no note


def test_selected_picks_are_left_out_of_the_random_sample():
    smp = {"picks": [{"id": "p457.001"}, {"id": "p457.002"}, {"id": "p458.003"}],
           "selected": [{"id": "p457.002", "reason": "a rule chose it", "at": "2026-12-02"}]}
    assert [p["id"] for p in ceiling.random_picks(smp)] == ["p457.001", "p458.003"]
    assert len(ceiling.random_picks({"picks": smp["picks"]})) == 3


def test_a_line_whose_call_fails_is_recorded_and_asked_again(tmp_path, monkeypatch, test_layout):
    """A failed call stores no reading (never ``""``) and records the line in ``failures``;
    the next run asks for it again, and a reading clears it."""
    R = _crops(tmp_path, monkeypatch, test_layout, ["p520.001", "p520.002"])
    bad = R["p520.002"]

    def flaky(png):
        if common.crop_region(png) == bad:
            raise RuntimeError("empty reply")
        return "Ա"

    common.run("eng", {}, flaky)
    rec = json.loads((tmp_path / "eng.json").read_text())
    assert rec["lines"] == {R["p520.001"]: "Ա"}
    assert rec["failures"] == {bad: "RuntimeError: empty reply"}
    asked = []
    common.run("eng", {}, lambda png: asked.append(common.crop_region(png)) or "Բ")
    rec = json.loads((tmp_path / "eng.json").read_text())
    assert asked == [bad] and rec["lines"][bad] == "Բ" and "failures" not in rec


def test_fallback_and_failures_are_stored_by_region(tmp_path, monkeypatch, test_layout):
    R = test_layout("p520.001", "p520.002")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    common._write("corr-x", {}, {"p520.001": "Ա"}, fallback={"p520.001": {"reason": "shifted", "asked": 1}},
                  failures={"p520.002": "Timeout"})
    text = (tmp_path / "corr-x.json").read_text()
    rec = json.loads(text)
    assert rec["fallback"] == {R["p520.001"]: {"reason": "shifted", "asked": 1}} and rec["failures"] == {R["p520.002"]: "Timeout"}
    assert f'\n  "{R["p520.001"]}": {{"reason": "shifted", "asked": 1}}' in text  # one per line


def test_a_failure_whose_crop_is_gone_is_dropped(tmp_path, monkeypatch, test_layout):
    R = _crops(tmp_path, monkeypatch, test_layout, ["p520.001"])
    (tmp_path / "eng.json").write_text(json.dumps(
        {"settings": {}, "lines": {}, "failures": {"p520/0000000000000000": "Timeout"}}))
    common.run("eng", {}, lambda png: "Ա")
    rec = json.loads((tmp_path / "eng.json").read_text())
    assert rec["lines"] == {R["p520.001"]: "Ա"} and "failures" not in rec
