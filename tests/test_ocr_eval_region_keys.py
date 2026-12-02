"""The one-time move from line ids to regions (dev/ocr_eval/region_keys.py), on tmp dirs."""

from __future__ import annotations

import json

import pytest

from dev.line_review import layout
from dev.line_review import transcribe as tr
from dev.ocr_eval import ceiling
from dev.ocr_eval import region_keys as rk

B1 = [[10.0, 10.0], [200.0, 10.0], [200.0, 40.4], [10.0, 40.0]]
B2 = [[10.0, 50.0], [200.0, 50.0], [200.0, 80.0], [10.0, 80.0]]
B_OLD = [[10.0, 50.0], [190.0, 50.0], [190.0, 80.0], [10.0, 80.0]]  # p520.002 before an edit
RENDER = {"width": 1000, "height": 1500}
R1, R2, R_OLD = (layout.region_id(520, b) for b in (B1, B2, B_OLD))
STALE = {"p520~line_002": [{"text": "Բ", "reason": "shape changed", "replaced_by": "p520.002",
                            "at": "t", "predicted_before": "t0", "settings": "abc"}]}


def _dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.fixture
def tree(tmp_path):
    lay, pred, trs = tmp_path / "verified_lines", tmp_path / "ocr_predictions", tmp_path / "transcriptions"
    _dump(lay / "page_520.json", {"page": 520, "render": RENDER, "lines": [
        {"id": "p520.001", "order": 1, "region": R1, "boundary": B1},
        {"id": "p520.002", "order": 2, "region": R2, "boundary": B2}]})
    for e in ceiling.ENGINES:
        _dump(pred / "ceiling" / f"{e}.json",
              {"engine": e, "settings": {}, "lines": {"p520.001": "Ա", "p520.002": "Բ"}})
    _dump(pred / "ceiling" / "corr-x.json", {"engine": "corr-x", "settings": {"p": 1},
                                             "lines": {"p520.001": "Ա", "p520.002": "Գ"},
                                             "stale": STALE, "stale_settings": {"abc": {"p": 0}}})
    _dump(pred / "testset-engine.json", {"engine": "e", "lines": {"p520.001": "Ա"}})
    conf = pred / "ceiling" / "confidence" / "tess-calfa-n.jsonl"
    conf.parent.mkdir()
    conf.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [
        {"engine": "tess-calfa-n", "format": 1},
        {"key": "p520.001", "text": "Ա", "chars": [["Ա", 99.0]]},
        {"key": "p520.002", "text": "Ք", "chars": []}]), encoding="utf-8")  # read another crop
    _dump(trs / "ceiling" / "page_520.json", {
        "p520.001": {"text": "Ա", "status": "done", "at": "t", "by": "m", "prefill": None,
                     "geometry": tr.geometry({"boundary": B1})},
        "p520.002": {"text": "Բ", "status": "done", "at": "t", "by": "m", "prefill": None,
                     "geometry": tr.geometry({"boundary": B2})}})
    _dump(trs / "ceiling" / "stale" / "page_520.json", [
        {"id": "p520.002", "reason": "shape changed", "replaced_by": "p520.002", "at": "t",
         "record": {"text": "Բ", "status": "done", "at": "t0", "by": "m", "prefill": None,
                    "geometry": tr.geometry({"boundary": B_OLD})}},
        {"id": "p520~line_002", "reason": "replaced on verify", "replaced_by": "p520.002", "at": "t",
         "record": {"text": "Բ", "status": "done", "at": "t0", "by": "m", "prefill": None,
                    "geometry": tr.geometry({"boundary": B_OLD})}}])
    _dump(trs / "ceiling" / "sample.json", {"seed": "s", "population": {"agree": 6, "disagree": 4},
                                            "picks": [{"id": "p520.001", "stratum": "agree", "page": 520},
                                                      {"id": "p520.002", "stratum": "disagree", "page": 520}]})
    # the store: the layout, and B_OLD, the shape p520.002 had when it was first typed
    rk.build_regions(trs, lay, shapes=lambda page: [B_OLD])
    return {"pred_root": pred, "tr_root": trs, "layout_dir": lay}


def test_region_ids_keep_every_coordinate():
    """A region hashes the boundary as stored; only the id-keyed transcriptions' fingerprint
    (transcribe.geometry) rounds to whole pixels."""
    b1_rounded = [[10, 10], [200, 10], [200, 40], [10, 40]]
    assert layout.region_id(520, B1) != layout.region_id(520, b1_rounded)
    assert tr.geometry({"boundary": B1}) == tr.geometry({"boundary": b1_rounded})
    assert layout.region_id(520, b1_rounded) == layout.region_id(520, [[float(x), float(y)] for x, y in b1_rounded])


def test_layout_lines_in_reading_order(tree):
    assert layout.lines(520, tree["layout_dir"]) == [("p520.001", R1), ("p520.002", R2)]
    assert layout.lines(999, tree["layout_dir"]) == []


def test_convert_renames_only(tree):
    rk.convert(**tree)
    pred, trs = tree["pred_root"], tree["tr_root"]
    corr = json.loads((pred / "ceiling" / "corr-x.json").read_text())
    assert corr["lines"] == {R1: "Ա", R2: "Գ"}
    assert corr["stale"] == STALE and corr["stale_settings"] == {"abc": {"p": 0}}
    assert corr["settings"] == {"p": 1} and list(corr) == ["engine", "settings", "lines", "stale", "stale_settings"]
    assert json.loads((pred / "testset-engine.json").read_text())["lines"] == {R1: "Ա"}
    page = json.loads((trs / "ceiling" / "page_520.json").read_text())
    assert page[R2] == {"text": "Բ", "status": "done", "at": "t", "by": "m", "prefill": None,
                        "typed_as": "p520.002"}
    stale = json.loads((trs / "ceiling" / "stale" / "page_520.json").read_text())
    assert stale[0]["region"] == R_OLD and stale[0]["typed_as"] == "p520.002"
    assert "geometry" not in stale[0]["record"] and stale[0]["record"]["text"] == "Բ"
    assert stale[1]["region"] == R_OLD and stale[1]["typed_as"] == "p520~line_002"  # a baseline key
    picks = json.loads((trs / "ceiling" / "sample.json").read_text())["picks"]
    assert picks[1] == {"region": R2, "id": "p520.002", "stratum": "disagree", "page": 520}
    conf = [json.loads(s) for s in (pred / "ceiling" / "confidence" / "tess-calfa-n.jsonl").read_text().splitlines()]
    assert conf[1:] == [{"region": R1, "text": "Ա", "chars": [["Ա", 99.0]]}]  # the mismatch is dropped


def test_converted_files_have_one_record_per_line(tree):
    rk.convert(**tree)
    text = (tree["pred_root"] / "ceiling" / "corr-x.json").read_text()
    assert {f'  "{R1}": "Ա"', f'  "{R2}": "Գ"'} == {l.rstrip(",") for l in text.splitlines()[4:6]}
    assert any(line.startswith('  "p520~line_002": [{"text": "Բ"') for line in text.splitlines())
    assert len((tree["tr_root"] / "ceiling" / "page_520.json").read_text().splitlines()) == 4


def test_a_second_convert_changes_nothing(tree):
    rk.convert(**tree)
    before = {p: p.read_bytes() for p in tree["pred_root"].parent.rglob("*") if p.is_file()}
    rk.convert(**tree)
    assert before == {p: p.read_bytes() for p in tree["pred_root"].parent.rglob("*") if p.is_file()}


def test_refuses_a_key_with_no_region_and_writes_nothing(tree):
    path = tree["pred_root"] / "ceiling" / "corr-x.json"
    rec = json.loads(path.read_text())
    rec["lines"]["p520.009"] = "Դ"
    _dump(path, rec)
    before = path.read_text()
    with pytest.raises(rk.Refused, match="p520.009"):
        rk.convert(**tree)
    assert path.read_text() == before
    assert "p520.001" in (tree["tr_root"] / "ceiling" / "page_520.json").read_text()


def test_refuses_two_keys_on_one_region_with_different_values(tree):
    path = tree["tr_root"] / "ceiling" / "page_520.json"
    page = json.loads(path.read_text())
    page["p520.003"] = {**page["p520.001"], "text": "Ե"}  # typed on p520.001's exact shape
    _dump(path, page)
    with pytest.raises(rk.Refused, match="both map to"):
        rk.convert(**tree)


def test_check_readings(tree, tmp_path):
    inv = tmp_path / "inventory.jsonl"
    assert rk.inventory(tree["pred_root"], inv) == 2 * 2 + 2 + 1 + 1  # engines, corr lines + stale, testset
    rk.convert(**tree)
    assert rk.check_readings(tree["pred_root"], inv, tree["layout_dir"]) == []
    path = tree["pred_root"] / "ceiling" / "corr-x.json"
    rec = json.loads(path.read_text())
    rec["lines"][R2] = "Ե"
    rec["stale"]["p520~line_002"][0]["settings"] = "other"
    _dump(path, rec)
    problems = rk.check_readings(tree["pred_root"], inv, tree["layout_dir"])
    assert len(problems) == 2 and "p520.002" in problems[0] and "stale" in problems[1]


def test_inventory_refuses_converted_files(tree, tmp_path):
    rk.convert(**tree)
    with pytest.raises(rk.Refused, match="already region-keyed"):
        rk.inventory(tree["pred_root"], tmp_path / "inv.jsonl")


def test_check_score_matches_the_report_scored_by_id(tree, tmp_path):
    preds = {p.stem: json.loads(p.read_text())["lines"]
             for p in sorted((tree["pred_root"] / "ceiling").glob("*.json"))}
    preds = {e: preds[e] for e in ceiling.ENGINES} | preds
    typed = json.loads((tree["tr_root"] / "ceiling" / "page_520.json").read_text())
    smp = json.loads((tree["tr_root"] / "ceiling" / "sample.json").read_text())
    out, _ = ceiling.report(preds, smp, lambda k: typed[k]["text"])
    ref = tmp_path / "ref.md"
    ref.write_text("\n".join(out) + "\n")
    rk.convert(**tree)
    assert rk.check_score(**tree, reference=ref) == []
    page = tree["tr_root"] / "ceiling" / "page_520.json"
    page.write_text(page.read_text().replace('"Բ"', '"Ե"'))
    assert rk.check_score(**tree, reference=ref)  # a changed reference text shows


def test_check_readings_catches_an_added_reading(tree, tmp_path):
    inv = tmp_path / "inventory.jsonl"
    rk.inventory(tree["pred_root"], inv)
    rk.convert(**tree)
    path = tree["pred_root"] / "ceiling" / "corr-x.json"
    rec = json.loads(path.read_text())
    rec["lines"]["p520/00000000deadbeef"] = "Դ"  # a reading under a region no key had
    _dump(path, rec)
    problems = rk.check_readings(tree["pred_root"], inv, tree["layout_dir"])
    assert problems == ["ceiling/corr-x.json: 2 lines readings before, 3 now"]


def test_refuses_a_transcription_with_no_geometry(tree):
    path = tree["tr_root"] / "ceiling" / "page_520.json"
    page = json.loads(path.read_text())
    del page["p520.001"]["geometry"]
    _dump(path, page)
    with pytest.raises(rk.Refused, match="p520.001 has no geometry"):
        rk.convert(**tree)


def test_refuses_a_stale_transcription_with_no_geometry(tree):
    path = tree["tr_root"] / "ceiling" / "stale" / "page_520.json"
    stale = json.loads(path.read_text())
    del stale[0]["record"]["geometry"]
    _dump(path, stale)
    with pytest.raises(rk.Refused, match="stale p520.002 has no geometry"):
        rk.convert(**tree)


def test_refuses_a_layout_with_two_lines_on_one_region(tree):
    path = tree["layout_dir"] / "page_520.json"
    rec = json.loads(path.read_text())
    rec["lines"][1]["region"] = R1
    _dump(path, rec)
    with pytest.raises(rk.Refused, match="two lines with one region"):
        rk.convert(**tree)


def test_confidence_matches_by_region_whichever_file_was_converted_first(tree):
    """A predictions file converted before its confidence file (the mixed state) keeps the
    matching records instead of dropping them all."""
    conf = tree["pred_root"] / "ceiling" / "confidence" / "tess-calfa-n.jsonl"
    before = conf.read_text()
    rk.convert(**tree)
    conf.write_text(before)  # the confidence file is id-keyed again; its predictions aren't
    stats = rk.convert(**tree)
    assert stats["confidence kept"] == 1 and stats["confidence dropped"] == 1
    rows = [json.loads(s) for s in conf.read_text().splitlines()]
    assert rows[1:] == [{"region": R1, "text": "Ա", "chars": [["Ա", 99.0]]}]


def test_no_reading_is_renamed_inventoried_and_checked(tree, tmp_path):
    path = tree["pred_root"] / "ceiling" / "corr-img.json"
    _dump(path, {"engine": "corr-img", "no_reading": {"p520.002": {"reason": "empty", "text": ""}},
                 "lines": {"p520.001": "Ա"}})
    inv = tmp_path / "inventory.jsonl"
    rk.inventory(tree["pred_root"], inv)
    rk.convert(**tree)
    rec = json.loads(path.read_text())
    assert rec == {"engine": "corr-img", "no_reading": {R2: {"reason": "empty", "text": ""}},
                   "lines": {R1: "Ա"}}
    assert rk.check_readings(tree["pred_root"], inv, tree["layout_dir"]) == []
    rec["no_reading"] = {}
    _dump(path, rec)
    problems = rk.check_readings(tree["pred_root"], inv, tree["layout_dir"])
    assert problems[0].startswith("ceiling/corr-img.json: no_reading p520.002 was")
    assert "1 no_reading readings before, 0 now" in problems[1]


def test_regions_stores_the_layout_and_every_typed_on_shape(tree):
    assert set(layout.regions(520)) == {R1, R2, R_OLD}
    assert layout.regions(520)[R_OLD] == B_OLD
    assert rk.build_regions(tree["tr_root"], tree["layout_dir"], shapes=lambda page: [B_OLD])[
        "regions added"] == 0  # a second run adds nothing


def test_regions_refuses_a_shape_found_nowhere_and_writes_nothing(tree, tmp_path):
    store = tmp_path / "other-store"
    with pytest.raises(rk.Refused, match="found nowhere"):
        rk.build_regions(tree["tr_root"], tree["layout_dir"], store, shapes=lambda page: [])
    assert not store.exists()


def test_regions_refuses_two_shapes_with_one_rounded_hash(tree, tmp_path):
    near = [[10.0, 50.0], [190.2, 50.0], [190.0, 80.0], [10.0, 80.0]]  # B_OLD to 0.2 px
    with pytest.raises(rk.Refused, match="2 shapes round to it"):
        rk.build_regions(tree["tr_root"], tree["layout_dir"], tmp_path / "s",
                         shapes=lambda page: [B_OLD, near])


def test_convert_refuses_a_transcription_whose_shape_isnt_stored(tree, tmp_path):
    with pytest.raises(rk.Refused, match="not in the region store"):
        rk.convert(**tree, regions_dir=tmp_path / "empty")


def test_the_store_is_append_only(tmp_path):
    store = tmp_path / "regions"
    assert layout.add_regions(520, RENDER, [B1, B2], store) == 2
    assert layout.add_regions(520, RENDER, [B1, B_OLD], store) == 1
    assert list(layout.regions(520, store)) == sorted([R1, R2, R_OLD])
    with pytest.raises(layout.RegionError, match="render"):
        layout.add_regions(520, {"width": 2000, "height": 3000}, [B1], store)


def test_check_regions(tree, tmp_path):
    rk.convert(**tree)
    assert rk.check_regions(tree["pred_root"], tree["tr_root"], tree["layout_dir"]) == []
    problems = rk.check_regions(tree["pred_root"], tree["tr_root"], tree["layout_dir"], tmp_path / "empty")
    assert any(f"{R_OLD} is not in the region store" in p for p in problems)


def test_check_score_counts_no_reading_through_the_layout(tree, tmp_path):
    """A corrector's ``no_reading`` lines score wrong by id and, after the conversion,
    through the layout; losing one changes the report."""
    path = tree["pred_root"] / "ceiling" / "corr-img.json"
    _dump(path, {"engine": "corr-img", "no_reading": {"p520.002": {"reason": "empty", "text": ""}},
                 "lines": {"p520.001": "Ա"}})
    files = {p.stem: json.loads(p.read_text()) for p in sorted((tree["pred_root"] / "ceiling").glob("*.json"))}
    preds = {e: files[e]["lines"] for e in ceiling.ENGINES} | {n: r["lines"] for n, r in files.items()}
    no_reading = {n: r.get("no_reading", {}) for n, r in files.items()}
    typed = json.loads((tree["tr_root"] / "ceiling" / "page_520.json").read_text())
    smp = json.loads((tree["tr_root"] / "ceiling" / "sample.json").read_text())
    out, _ = ceiling.report(preds, smp, lambda k: typed[k]["text"], no_reading)
    assert any("`corr-img` | 1/2 + 1 no reading" in line for line in out)
    ref = tmp_path / "ref.md"
    ref.write_text("\n".join(out) + "\n")
    rk.convert(**tree)
    assert rk.check_score(**tree, reference=ref) == []
    rec = json.loads(path.read_text())
    rec["no_reading"] = {}
    _dump(path, rec)
    assert rk.check_score(**tree, reference=ref)


def test_region_ids_ignore_the_sign_of_zero():
    assert layout.geometry([[-0.0, 10.0], [200.0, -0.0]]) == layout.geometry([[0, 10], [200, 0.0]])


def test_the_store_takes_a_boundary_again_in_any_form(tmp_path):
    store = tmp_path / "regions"
    assert layout.add_regions(520, RENDER, [B1], store) == 1
    as_tuples = tuple(tuple(int(c) if c == int(c) else c for c in pt) for pt in B1)
    assert layout.add_regions(520, RENDER, [as_tuples], store) == 0
    assert layout.regions(520, store) == {R1: B1}


def test_the_store_refuses_another_boundary_under_a_stored_id(tmp_path):
    store = tmp_path / "regions"
    layout.add_regions(520, RENDER, [B1], store)
    path = store / "page_520.json"
    rec = json.loads(path.read_text())
    rec["regions"][R1] = B2  # a store edited by hand
    path.write_text(json.dumps(rec))
    with pytest.raises(layout.RegionError, match="another boundary"):
        layout.add_regions(520, RENDER, [B1], store)


def test_sample_selected_and_pick_lists_are_keyed_by_region(tree):
    """``selected`` (picks a rule chose) gets regions like ``picks``; ``dropped`` keeps its
    ids (removed lines); a pick task's ``lines.jsonl`` moves ``key`` to ``region``."""
    trs = tree["tr_root"]
    smp = json.loads((trs / "ceiling" / "sample.json").read_text())
    smp["dropped"] = [{"id": "p520.009", "reason": "line removed", "at": "t"}]
    smp["selected"] = [{"id": "p520.002", "reason": "veto", "at": "t"}]
    _dump(trs / "ceiling" / "sample.json", smp)
    pick = trs / "gpt-check" / "lines.jsonl"
    pick.parent.mkdir()
    pick.write_text(json.dumps({"key": "p520.002", "page": 520, "reading_1": "Բ", "reading_2": "Գ",
                                "typed_in_ceiling": False}, ensure_ascii=False) + "\n")
    stats = rk.convert(**tree)
    assert stats["selected"] == 1 and stats["pick-list lines"] == 1
    smp = json.loads((trs / "ceiling" / "sample.json").read_text())
    assert smp["selected"] == [{"region": R2, "id": "p520.002", "reason": "veto", "at": "t"}]
    assert smp["dropped"] == [{"id": "p520.009", "reason": "line removed", "at": "t"}]
    assert [p["id"] for p in ceiling.random_picks(smp)] == ["p520.001"]  # still by id
    assert [json.loads(s) for s in pick.read_text().splitlines()] == [
        {"region": R2, "page": 520, "reading_1": "Բ", "reading_2": "Գ", "typed_in_ceiling": False}]
    before = {p: p.read_bytes() for p in trs.rglob("*") if p.is_file()}
    rk.convert(**tree)
    assert before == {p: p.read_bytes() for p in trs.rglob("*") if p.is_file()}


def test_check_regions_covers_selected_and_pick_lists(tmp_path):
    trs, lay = tmp_path / "transcriptions", tmp_path / "verified_lines"
    _dump(lay / "page_520.json", {"page": 520, "render": RENDER, "lines": []})
    _dump(trs / "ceiling" / "sample.json", {"picks": [], "selected": [{"region": R1, "id": "p520.001"}]})
    (trs / "gpt-check").mkdir()
    (trs / "gpt-check" / "lines.jsonl").write_text(json.dumps({"region": R2, "page": 520}) + "\n")
    problems = rk.check_regions(tmp_path / "ocr_predictions", trs, lay, tmp_path / "empty")
    assert any(f"ceiling/sample.json selected: {R1} is not in the region store" in p for p in problems)
    assert any(f"gpt-check/lines.jsonl: {R2} is not in the region store" in p for p in problems)


def test_refuses_a_pick_list_line_with_no_region(tree):
    pick = tree["tr_root"] / "gpt-check" / "lines.jsonl"
    pick.parent.mkdir()
    pick.write_text(json.dumps({"key": "p520.009", "page": 520}) + "\n")
    with pytest.raises(rk.Refused, match="gpt-check/lines.jsonl: p520.009"):
        rk.convert(**tree)
    assert "p520.001" in (tree["pred_root"] / "ceiling" / "corr-x.json").read_text()
