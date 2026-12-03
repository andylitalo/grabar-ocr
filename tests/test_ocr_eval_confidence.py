"""Engine confidence records (dev/ocr_eval/confidence.py): CTC and hOCR decoding, the file."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

from dev.line_review import layout
from dev.ocr_eval import common, confidence

CHARSET = ["blank", "ա", "բ", "կ", "ձ", " "]
B, A, BB, K, DZ, SP = range(6)


def frames(*rows: dict[int, float]) -> np.ndarray:
    """One softmax row per frame: the given classes, the rest of the mass on blank."""
    out = np.zeros((len(rows), len(CHARSET)))
    for t, row in enumerate(rows):
        out[t, list(row)] = list(row.values())
        out[t, B] += 1 - sum(row.values())
    return out


def test_ctc_collapses_runs_and_drops_blanks_like_paddlex():
    probs = frames({A: 0.9}, {A: 0.6, BB: 0.1}, {}, {A: 0.8}, {K: 0.7, DZ: 0.25})
    rec = confidence.ctc_record(probs, CHARSET)
    assert rec["text"] == "աակ"  # a run of ա is one ա; a blank between two makes a second
    # p is the run's first frame, as PaddleX's conf_list takes it
    assert [c[:2] for c in rec["chars"]] == [["ա", 0.9], ["ա", 0.8], ["կ", 0.7]]
    assert rec["score"] == pytest.approx((0.9 + 0.8 + 0.7) / 3, abs=1e-4)


def test_ctc_runner_up_is_null_when_it_is_the_blank():
    rec = confidence.ctc_record(frames({K: 0.7, DZ: 0.25}, {A: 0.6}), CHARSET)
    assert rec["chars"][0][2:] == ["ձ", 0.25]
    assert rec["chars"][1][2:] == [None, 0.4]


def test_ctc_gaps_keep_the_letter_nearly_read():
    # ա, then a blank frame where բ reached 0.3, then կ; nothing before or after
    probs = frames({A: 0.9}, {BB: 0.3}, {K: 0.9})
    rec = confidence.ctc_record(probs, CHARSET)
    assert rec["text"] == "ակ"
    assert rec["gaps"] == [None, ["բ", 0.3], None]


def test_ctc_gaps_leave_out_the_neighbours_own_runs():
    # the blank frames by ա and կ carry ա fading and կ starting; բ is the only candidate
    probs = frames({A: 0.9}, {A: 0.4, BB: 0.1}, {K: 0.45}, {K: 0.9})
    rec = confidence.ctc_record(probs, CHARSET)
    assert rec["text"] == "ակ"
    assert rec["gaps"] == [None, ["բ", 0.1], None]
    # with nothing else in the gap, it is null, not the neighbour
    rec = confidence.ctc_record(frames({A: 0.9}, {A: 0.4}, {K: 0.9}), CHARSET)
    assert rec["gaps"] == [None, None, None]


def test_ctc_gap_below_the_floor_is_null():
    rec = confidence.ctc_record(frames({}, {A: 0.9}, {BB: 0.0005}), CHARSET)
    assert rec["gaps"] == [None, None]  # the leading blank frame is all blank


def test_ctc_empty_line():
    rec = confidence.ctc_record(frames({}, {}), CHARSET)
    assert rec == {"text": "", "score": 0.0, "chars": [], "gaps": [None]}


HOCR = """<div class='ocr_page'><span class='ocr_line'>
<span class='ocrx_word' id='word_1_1' title='bbox 1 1 9 9; x_wconf 90'>
 <span class='ocrx_cinfo' title='x_bboxes 1 1 4 9; x_conf 99.00985'>գ</span>
  <span class='ocrx_cinfo' id='lstm_choices_1_1_1'>
   <span class='ocrx_cinfo' id='choice_1_1_1' title='x_confs 91.8'>գ</span>
   <span class='ocrx_cinfo' id='choice_1_1_2' title='x_confs 81.48'>դ</span>
   <span class='ocrx_cinfo' id='choice_1_1_3' title='x_confs 0'>ա</span>
  </span>
 <span class='ocrx_cinfo' title='x_bboxes 5 1 9 9; x_conf 98.5'>կ</span>
</span>
<span class='ocrx_word' id='word_1_2' title='bbox 12 1 20 9; x_wconf 70'>
 <span class='ocrx_cinfo' title='x_bboxes 12 1 20 9; x_conf 70.123'>։</span>
  <span class='ocrx_cinfo' id='lstm_choices_1_2_1'>
   <span class='ocrx_cinfo' id='choice_1_2_1' title='x_confs 60'>։</span>
  </span>
</span></span></div>"""


def test_hocr_words_chars_and_choices():
    rec = confidence.hocr_record(HOCR)
    assert rec["text"] == "գկ ։"
    assert rec["words"] == [["գկ", 90.0], ["։", 70.0]]
    assert rec["chars"] == [
        ["գ", 99.01, 91.8, "դ", 81.48],  # alt is on the choices' scale, beside choice_conf
        ["կ", 98.5, None, None, None],    # no choices block
        ["։", 70.12, 60.0, None, None],   # only itself among the choices
    ]


IDS = ("p500.001", "p500.002", "p500.003")


def lid(png) -> str:
    """The line id of a crop named by region, through the layout."""
    return layout.id_of(common.crop_region(png))


def ids(records: dict) -> set[str]:
    return {layout.id_of(r) for r in records}


@pytest.fixture
def ceiling_set(tmp_path, monkeypatch, test_layout):
    """Three lines of a temp layout, their crops named by region and an engine's
    predictions keyed by region. ``ceiling_set.region``: line id -> region."""
    monkeypatch.setattr(common, "CROPS_DIR", tmp_path / "crops")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path / "pred")
    region = test_layout(*IDS)
    for r in region.values():
        common.crop_path(r).parent.mkdir(parents=True, exist_ok=True)
        common.crop_path(r).write_bytes(b"")
    (tmp_path / "pred").mkdir()
    texts = {"p500.001": "ա", "p500.002": "բ  կ", "p500.003": "ձ"}
    (tmp_path / "pred" / "eng.json").write_text(json.dumps(
        {"lines": {region[i]: t for i, t in texts.items()}}), encoding="utf-8")
    return SimpleNamespace(root=tmp_path, region=region)


def test_run_writes_a_header_and_sorted_records_and_keeps_the_predictions(ceiling_set, capsys):
    before = (ceiling_set.root / "pred" / "eng.json").read_bytes()
    texts = {"p500.001": "ա", "p500.002": "բ կ", "p500.003": "կ"}
    confidence.run("eng", {"s": 1}, lambda png: {"text": texts[lid(png)]})
    rows = confidence.path("eng").read_text(encoding="utf-8").splitlines()
    assert json.loads(rows[0])["settings"] == {"s": 1}
    regions = [json.loads(r)["region"] for r in rows[1:]]
    assert regions == sorted(ceiling_set.region.values())
    assert (ceiling_set.root / "pred" / "eng.json").read_bytes() == before
    out = capsys.readouterr().out
    assert "2 of 3 records match" in out  # whitespace alone isn't a difference
    assert ceiling_set.region["p500.003"] in out


def test_run_keeps_records_with_the_same_settings_and_limits_to_keys(ceiling_set):
    calls = []

    def read(png):
        calls.append(lid(png))
        return {"text": "ա"}

    confidence.run("eng", {"s": 1}, read, keys=["p500.001"])
    confidence.run("eng", {"s": 1}, read, keys=["p500.001", "p500.002"])
    assert calls == ["p500.001", "p500.002"]
    confidence.run("eng", {"s": 2}, read, keys=["p500.001", "p500.002"])  # new settings
    assert calls[-2:] == ["p500.001", "p500.002"]  # read again
    assert ids(confidence.load("eng")[1]) == {"p500.001", "p500.002"}


def test_one_failing_line_does_not_lose_the_run(ceiling_set):
    def read(png):
        if lid(png) == "p500.002":
            raise ValueError("bad crop")
        return {"text": "ա"}

    confidence.run("eng", {"s": 1}, read)
    assert ids(confidence.load("eng")[1]) == {"p500.001", "p500.003"}


def test_redo_with_keys_rereads_only_those_and_keeps_the_rest(ceiling_set):
    confidence.run("eng", {"s": 1}, lambda png: {"text": "ա"})
    calls = []

    def read(png):
        calls.append(lid(png))
        return {"text": "բ"}

    confidence.run("eng", {"s": 1}, read, keys=["p500.002"], redo=True)
    assert calls == ["p500.002"]
    recs = confidence.load("eng")[1]
    assert ids(recs) == {"p500.001", "p500.002", "p500.003"}
    r = ceiling_set.region
    assert recs[r["p500.002"]]["text"] == "բ" and recs[r["p500.001"]]["text"] == "ա"


def test_keyed_run_with_new_settings_refuses_to_drop_other_records(ceiling_set):
    confidence.run("eng", {"s": 1}, lambda png: {"text": "ա"})
    with pytest.raises(SystemExit):
        confidence.run("eng", {"s": 2}, lambda png: {"text": "ա"}, keys=["p500.001"])
    assert len(confidence.load("eng")[1]) == 3


def test_a_new_format_is_read_again(ceiling_set, monkeypatch):
    confidence.run("eng", {"s": 1}, lambda png: {"text": "ա"})
    monkeypatch.setattr(confidence, "FORMAT", confidence.FORMAT + 1)
    calls = []
    confidence.run("eng", {"s": 1}, lambda png: calls.append(lid(png)) or {"text": "ա"})
    assert len(calls) == 3


def test_nothing_to_do_leaves_the_file_alone(ceiling_set):
    confidence.run("eng", {"s": 1}, lambda png: {"text": "ա"})
    before = confidence.path("eng").read_bytes()
    confidence.run("eng", {"s": 1}, lambda png: {"text": "ա"})
    assert confidence.path("eng").read_bytes() == before


def test_an_empty_file_loads_as_empty(ceiling_set):
    confidence.path("eng").parent.mkdir(parents=True)
    confidence.path("eng").write_text("\n", encoding="utf-8")
    assert confidence.load("eng") == ({}, {})


def test_a_record_with_no_prediction_is_a_mismatch(ceiling_set, capsys):
    confidence.run("eng", {"s": 1}, lambda png: {"text": "ա"}, keys=["p500.001"])
    (ceiling_set.root / "pred" / "eng.json").write_text(json.dumps({"lines": {}}), encoding="utf-8")
    assert confidence.mismatches("eng", confidence.load("eng")[1]) == [(ceiling_set.region["p500.001"], None, "ա")]
    confidence.report_mismatches("eng", confidence.load("eng")[1])
    assert "0 of 1 records match the predictions file; 1 have no line there" in capsys.readouterr().out


def test_keys_may_be_regions_and_unknown_keys_are_reported(ceiling_set, capsys):
    calls = []
    region = ceiling_set.region["p500.002"]
    confidence.run("eng", {"s": 1}, lambda png: calls.append(lid(png)) or {"text": "ա"},
                   keys=[region, "p500~line_009"])
    assert calls == ["p500.002"]
    assert set(confidence.load("eng")[1]) == {region}
    assert "1 keys are not lines of the layout" in capsys.readouterr().out


def test_committed_confidence_files_load_by_region():
    for f in sorted((common.REPO_ROOT / "data" / "ocr_predictions").glob("*/confidence/*.jsonl")):
        rows = [json.loads(s) for s in f.read_text(encoding="utf-8").splitlines()[1:] if s.strip()]
        assert rows and all(layout.is_region(r["region"]) and "key" not in r for r in rows), f
