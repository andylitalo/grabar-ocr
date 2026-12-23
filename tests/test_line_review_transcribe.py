"""
Tests for the Phase 10 OCR test set (dev.line_review.transcribe, dev.line_review.crops):
stratified, append-only sampling from verified lines; transcription storage; line crops.
"""

from __future__ import annotations

import json

import pytest
from PIL import Image

from dev.line_review import crops, layout
from dev.line_review import transcribe as tr


def vline(lid: str, box: list[float], initial: str | None = None) -> dict:
    x1, y1, x2, y2 = box
    boundary = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    return {"id": lid, "order": 0, "region": layout.region_id(layout.page_of(lid), boundary),
            "boundary": boundary, "bbox": box, "initial": initial}


def verified(page: int, lines: list[dict]) -> dict:
    return {"page": page, "lines": lines}


def body_page(page: int, n: int) -> dict:
    return verified(page, [vline(f"p{page}.{i:03d}", [100, 100 * i, 900, 100 * i + 50])
                           for i in range(1, n + 1)])


# --- strata ---------------------------------------------------------------------------


def test_strata_by_volume_display_and_drop_cap():
    page = verified(500, [
        vline("p500.001", [100, 100, 900, 150]),
        vline("p500.002", [100, 200, 900, 250]),
        vline("p500.003", [100, 300, 900, 380]),             # 80 px vs median 50: display
        vline("p500.004", [100, 400, 900, 450], initial="Ա"),
    ])
    pool = {l["id"]: l["stratum"] for l in tr.candidates([page])}
    assert pool == {"p500.001": "vol1-body", "p500.002": "vol1-body",
                    "p500.003": "display", "p500.004": "drop-cap"}
    assert tr.candidates([body_page(600, 2)])[0]["stratum"] == "vol2-body"


def test_paschal_table_is_excluded():
    assert tr.candidates([body_page(641, 3)]) == []


# --- sampling -------------------------------------------------------------------------


QUOTAS = {"vol1-body": 3, "vol2-body": 2, "display": 1, "drop-cap": 1}
WIDE = {name: 100 for name in QUOTAS}  # no page cap: these tests are about ranking


def test_top_up_fills_quotas_with_lowest_ranked_lines():
    sample = tr.top_up(tr.new_sample(seed="s", quotas=QUOTAS, per_page=WIDE), tr.candidates([body_page(500, 10)]))
    picked = [p["id"] for p in sample["picks"]]
    assert len(picked) == 3 and all(p["stratum"] == "vol1-body" for p in sample["picks"])
    ranked = sorted((f"p500.{i:03d}" for i in range(1, 11)), key=lambda i: tr.rank("s", i))
    assert picked == ranked[:3]


def test_picks_are_stable_as_the_pool_grows():
    first = tr.top_up(tr.new_sample(seed="s", quotas=QUOTAS, per_page=WIDE), tr.candidates([body_page(500, 4)]))
    grown = tr.top_up(first, tr.candidates([body_page(500, 4), body_page(501, 40), body_page(600, 5)]))
    assert grown["picks"][:3] == first["picks"]
    assert sum(p["stratum"] == "vol2-body" for p in grown["picks"]) == 2


def test_retired_picks_are_reported_not_dropped():
    sample = tr.top_up(tr.new_sample(seed="s", quotas=QUOTAS, per_page=WIDE), tr.candidates([body_page(500, 4)]))
    gone = sample["picks"][0]["id"]
    still = [l for l in body_page(500, 4)["lines"] if l["id"] != gone]
    pool = tr.candidates([verified(500, still)])
    assert tr.missing_picks(sample, pool) == [gone]
    assert len(tr.top_up(sample, pool)["picks"]) == 3  # the retired pick still counts


def test_picks_name_their_region_and_a_reshaped_pick_is_missing():
    sample = tr.top_up(tr.new_sample(seed="s", quotas=QUOTAS, per_page=WIDE), tr.candidates([body_page(500, 4)]))
    regions = {ln["id"]: ln["region"] for ln in body_page(500, 4)["lines"]}
    assert all(p["region"] == regions[p["id"]] for p in sample["picks"])
    moved = sample["picks"][0]["id"]
    reshaped = [vline(ln["id"], [ln["bbox"][0], ln["bbox"][1] + 2, ln["bbox"][2], ln["bbox"][3]])
                if ln["id"] == moved else ln for ln in body_page(500, 4)["lines"]]
    pool = tr.candidates([verified(500, reshaped)])
    assert tr.missing_picks(sample, pool) == [moved]  # same id, new shape: its text stays behind
    assert tr.top_up(sample, pool)["picks"] == sample["picks"]  # and it isn't picked again


def test_recheck_queue_is_deterministic_and_capped():
    sample = tr.top_up(tr.new_sample(seed="s", quotas={"vol1-body": 200}, per_page={"vol1-body": 200}),
                       tr.candidates([body_page(500, 200)]))
    q = tr.recheck_ids(sample, every=10, cap=5)
    assert q == tr.recheck_ids(sample, every=10, cap=5)
    assert len(q) == 5 and set(q) <= {p["id"] for p in sample["picks"]}


# --- transcription storage ---------------------------------------------------------------


@pytest.fixture
def tmp_dirs(tmp_path, monkeypatch, test_layout):
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "t")
    test_layout("p457.023", "p457.024", "p457.025")
    return tmp_path


def test_save_and_load_a_transcription(tmp_dirs, test_layout):
    region = test_layout()["p457.023"]
    tr.save_line("p457.023", text="Աւետարան", status="done", by="maintainer")
    rec = tr.load_line("p457.023")
    assert rec["text"] == "Աւետարան" and rec["status"] == "done"
    assert rec["by"] == "maintainer" and rec["prefill"] is None  # typed blank
    page = json.loads((tmp_dirs / "t" / "testset" / "page_457.json").read_text())
    assert list(page) == [region] and page[region]["typed_as"] == "p457.023"
    assert "geometry" not in page[region]  # the region holds the shape
    assert tr.load_line(region) == rec


def test_a_line_reshaped_since_it_was_typed_shows_as_untyped(tmp_dirs, test_layout):
    old = test_layout()["p457.023"]
    tr.save_line(old, text="Աւետարան", status="done")
    new = test_layout("p457.023", shift=3)["p457.023"]
    assert new != old and tr.load_line("p457.023") is None
    assert tr.load_line(old)["typed_as"] == "p457.023"  # kept on its own region
    with pytest.raises(ValueError, match="not a line of layout"):
        tr.save_line(old, text="Ա", status="done")  # typed on a shape the layout no longer has


def test_only_lines_of_the_layout_are_typed(tmp_dirs):
    for key in ("p520~line_013", "p457.099"):
        assert tr.load_line(key) is None
        with pytest.raises(ValueError, match="not a line of layout"):
            tr.save_line(key, text="Ա", status="done")


def test_tasks_are_kept_apart(tmp_dirs):
    tr.save_line("p457.023", text="Աւետարան", status="done")
    tr.save_line("p457.023", text="Աւետարան", status="done", task="corrections",
                 prefill={"engine": "paddle-calfa-tiny", "text": "Աետարան"})
    assert tr.load_line("p457.023")["prefill"] is None
    assert tr.load_line("p457.023", task="corrections")["prefill"]["engine"] == "paddle-calfa-tiny"


def test_recheck_is_stored_beside_the_first_pass(tmp_dirs):
    tr.save_line("p457.023", text="Աւետարան", status="done")
    tr.save_recheck("p457.023", text="Աւետարան։")
    rec = tr.load_line("p457.023")
    assert rec["text"] == "Աւետարան" and rec["recheck"]["text"] == "Աւետարան։"


def test_unknown_status_is_rejected(tmp_dirs):
    with pytest.raises(ValueError):
        tr.save_line("p457.023", text="", status="maybe")


# --- crops ------------------------------------------------------------------------------


def test_crop_whitens_ink_outside_the_polygon():
    page = Image.new("L", (300, 200), 0)  # all ink
    tri = {"boundary": [[50, 50], [250, 50], [50, 150]], "bbox": [50, 50, 250, 150]}
    img = crops.line_crop(page, tri, pad=0)
    assert img.size == (200, 100)
    assert img.getpixel((10, 10)) == 0        # inside the triangle: ink kept
    assert img.getpixel((190, 90)) == 255     # outside it: whitened


def test_picks_per_page_are_capped_so_the_sample_spreads():
    sample = tr.top_up(tr.new_sample(seed="s", quotas={"vol1-body": 50}, per_page={"vol1-body": 4}),
                       tr.candidates([body_page(500, 30), body_page(501, 30)]))
    assert len(sample["picks"]) == 8
    later = tr.top_up(sample, tr.candidates([body_page(500, 30), body_page(501, 30),
                                             body_page(502, 30)]))
    assert len(later["picks"]) == 12 and later["picks"][:8] == sample["picks"]


def test_each_stratum_has_its_own_page_cap():
    lines = [vline(f"p500.{i:03d}", [100, 100 * i, 900, 100 * i + 50]) for i in range(1, 10)]
    lines.append(vline("p500.010", [100, 1000, 900, 1050], initial="Ա"))
    # body filling its own cap doesn't stop the page's drop-cap line getting in
    sample = tr.top_up(tr.new_sample(seed="s", quotas={"vol1-body": 10, "drop-cap": 1},
                                     per_page={"vol1-body": 4, "drop-cap": 1}),
                       tr.candidates([verified(500, lines)]))
    assert "p500.010" in [p["id"] for p in sample["picks"]]


# --- ceiling set: baseline keys and reuse of test-set transcriptions --------------------


def test_page_of_accepts_baseline_keys_and_regions():
    assert tr.page_of("p457.023") == 457
    assert tr.page_of("p457/5ca6df5c851878ef") == 457
    assert tr.page_of("p520~line_013") == 520
    assert tr.page_of("p520~line_013/2") == 520


def test_ceiling_reuses_test_set_transcriptions_of_verified_lines(tmp_dirs):
    tr.save_line("p457.023", text="Աւետարան", status="done")
    assert tr.effective_line("p457.023", "ceiling")["text"] == "Աւետարան"
    tr.save_line("p457.023", text="Աւետարան։", status="done", task="ceiling")
    assert tr.effective_line("p457.023", "ceiling")["text"] == "Աւետարան։"  # its own wins
    assert tr.effective_line("p520~line_013", "ceiling") is None


def test_missing_private_checkout_refuses_instead_of_seeing_no_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "absent" / "transcriptions")
    with pytest.raises(FileNotFoundError, match="GRABAR_OCR_PRIVATE"):
        tr.load_sample("ceiling")
    with pytest.raises(FileNotFoundError):
        tr.save_sample(tr.new_sample(), "ceiling")
    with pytest.raises(FileNotFoundError):
        with tr.locked("ceiling"):  # no lock file made outside the checkout either
            pass
    assert not (tmp_path / "absent").exists()  # nothing written outside the checkout


def test_private_root_relative_path_is_taken_from_the_repo_root(monkeypatch):
    import importlib
    monkeypatch.setenv("GRABAR_OCR_PRIVATE", "some/checkout")
    try:
        assert importlib.reload(tr).PRIVATE_ROOT == tr.REPO_ROOT / "some" / "checkout"
    finally:
        monkeypatch.delenv("GRABAR_OCR_PRIVATE")
        importlib.reload(tr)


def test_effective_line_reads_each_page_file_once_with_a_cache(tmp_dirs, monkeypatch):
    for i in (3, 4, 5):
        tr.save_line(f"p457.02{i}", text="Ա", status="done")
    reads = []
    real = tr.load_page
    monkeypatch.setattr(tr, "load_page", lambda *a: (reads.append(a), real(*a))[1])
    cache = {}
    for i in (3, 4, 5):
        assert tr.effective_line(f"p457.02{i}", "ceiling", cache)["text"] == "Ա"
    assert len(reads) == 2  # page 457 for ceiling (empty) and for the test set, once each


# --- the transcribe endpoints: a save names the region the line was shown with ------


def test_a_save_on_a_line_reshaped_since_it_was_shown_is_refused(tmp_dirs, test_layout, monkeypatch):
    from fastapi.testclient import TestClient

    from dev.line_review import app as app_mod

    monkeypatch.setattr(app_mod, "_line", lambda key: ({"bbox": [0, 0, 1, 1]}, []))
    client = TestClient(app_mod.app)
    shown = test_layout()["p457.023"]
    test_layout("p457.023", shift=3)  # re-verified while the page was open
    r = client.put("/api/transcribe/lines/p457.023", json={"text": "Ա", "region": shown})
    assert r.status_code == 409 and "reload" in r.json()["detail"]
    assert tr.load_page(457) == {}
    now = test_layout()["p457.023"]
    r = client.put("/api/transcribe/lines/p457.023", json={"text": "Ա", "region": now})
    assert r.status_code == 200 and tr.load_line(now)["text"] == "Ա"
    assert client.put("/api/transcribe/lines/p457.023/recheck",
                      json={"text": "Ա", "region": shown}).status_code == 409


# --- the task lock ------------------------------------------------------------------------


def test_the_task_lock_excludes_another_process(tmp_path, monkeypatch):
    import fcntl
    import os

    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path)

    def try_lock() -> bool:  # as another process would: its own open file, non-blocking
        fd = os.open(tmp_path / "testset" / ".lock", os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
        finally:
            os.close(fd)

    with tr.locked():
        with tr.locked():  # re-entrant: a writer inside a locked read-modify-write
            assert not try_lock()
        assert not try_lock()
    assert try_lock()


def test_writers_in_two_processes_lose_no_update(tmp_path):
    import subprocess
    import sys

    script = (
        "import sys; from pathlib import Path\n"
        "from dev.line_review import transcribe as tr\n"
        "tr.TRANSCRIPTIONS_DIR = Path(sys.argv[1])\n"
        "for _ in range(40):\n"
        "    with tr.locked('ceiling'):\n"
        "        s = tr.load_sample('ceiling'); s['n'] = s.get('n', 0) + 1; tr.save_sample(s, 'ceiling')\n")
    procs = [subprocess.Popen([sys.executable, "-c", script, str(tmp_path)], cwd=tr.REPO_ROOT)
             for _ in range(2)]
    assert all(p.wait(timeout=60) == 0 for p in procs)
    assert json.loads((tmp_path / "ceiling" / "sample.json").read_text())["n"] == 80


def test_top_up_refuses_a_stratum_its_quotas_dont_name():
    """Another book's body strata (the Ճաշոց's part1-body) aren't in the Տօնացոյց's
    quotas: its lines could never be picked, so the top-up refuses instead of quietly
    leaving them out."""
    pool = [{"id": "p101.001", "region": "p101/" + "0" * 16, "page": 101,
             "stratum": "part1-body"}]
    with pytest.raises(ValueError, match="part1-body"):
        tr.top_up(tr.new_sample(seed="s"), pool)
