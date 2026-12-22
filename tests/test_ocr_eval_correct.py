"""Tests for the corrector's image arms (dev.ocr_eval.correct: v4-all, image-only)."""

from __future__ import annotations

import json

from dev.ocr_eval import common, correct
from dev.ocr_eval.correct import ENGINES

TEXTS = {"k1": "Բշ. Ճաշու սաղ.", "k2": "Եւ առաւօտու օրհնութիւն", "k3": "Տէր թագաւորեաց"}


def _line(key: str, x0: float, x1: float, y: float) -> dict:
    return {"key": key, "bbox": [x0, y, x1, y + 20],
            "boundary": [[x0, y], [x1, y], [x1, y + 20], [x0, y + 20]]}


def test_v4_all_keeps_v4s_rules_and_images_every_line():
    assert correct.PROMPTS["v4-all"].startswith(correct.SYSTEM + correct.COMMON_ERRORS)
    assert "EVERY line follows" in correct.PROMPTS["v4-all"]
    assert correct.WITH_IMAGES["v4-all"] == ("line", True)
    assert correct.WITH_IMAGES["v4"] == ("line", False)  # v4 unchanged
    assert "v4-all" not in correct.NO_READINGS


def test_image_only_is_shown_no_engine_readings():
    prompt = correct.PROMPTS["image-only"]
    assert "OCR" not in prompt and "‖" not in prompt and "two readings" not in prompt
    assert correct.WITH_IMAGES["image-only"] == ("line", True)
    assert correct.NO_READINGS == {"image-only"}


def test_layout_lists_every_line_by_its_place_without_text():
    page_lines = [_line("k1", 100, 500, 0), _line("k2", 200, 400, 30), _line("k3", 100, 500, 60)]
    assert correct.layout_prompt(page_lines) == "1\t[0–100%]\n2\t[25–75%]\n3\t[0–100%]"


def test_every_line_is_imaged_only_when_asked(tmp_path, monkeypatch):
    from PIL import Image

    render = tmp_path / "page.png"
    Image.new("L", (600, 120), 255).save(render)
    monkeypatch.setattr(correct.storage, "render_path", lambda page: render)
    page_lines = [_line("k1", 100, 500, 0), _line("k2", 200, 400, 30), _line("k3", 100, 500, 60)]
    preds = {ENGINES[0]: dict(TEXTS), ENGINES[1]: {**TEXTS, "k2": "Եւ առաւաւտու օրհնութիւն"}}
    assert [n for n, _ in correct.page_images(1, page_lines, preds)] == [2]
    every = correct.page_images(1, page_lines, preds, "line", every=True)
    assert [n for n, _ in every] == [1, 2, 3]
    assert all(png.startswith(b"\x89PNG") for _, png in every)


def test_an_image_only_fallback_is_no_reading_never_the_ocr():
    """A shifted answer falls back; under image-only that line gets no reading, and the
    rejected answer is kept with its reason."""
    keys = list(TEXTS)
    preds = {e: dict(TEXTS) for e in ENGINES}
    answer = f"1\t{TEXTS['k1']}\n2\t{TEXTS['k3']}\n3\t{TEXTS['k3']}"  # line 2 holds line 3's text

    def call():
        return answer, {"in": 1, "out": 1, "served_by": "m"}

    corrected, reasons, _ = correct.correct_page(call, keys, preds, tries=1)
    assert reasons == {"k2": "shifted"} and corrected["k2"] == TEXTS["k2"]  # the OCR fallback
    corrected, reasons, _ = correct.correct_page(call, keys, preds, tries=1, keep_answer=True)
    assert correct.split_no_reading(corrected, reasons) == (
        {"k1": TEXTS["k1"], "k3": TEXTS["k3"]}, {"k2": {"reason": "shifted", "text": TEXTS["k3"]}})


def test_a_missing_line_is_no_reading_with_empty_text():
    preds = {e: dict(TEXTS) for e in ENGINES}
    corrected, reasons = correct.parse_reasons(f"1\t{TEXTS['k1']}", list(TEXTS), preds,
                                               keep_answer=True)
    assert correct.split_no_reading(corrected, reasons)[1] == {
        "k2": {"reason": "missing", "text": ""}, "k3": {"reason": "missing", "text": ""}}


def test_a_reask_keeps_its_own_answer_for_a_line_still_falling_back():
    """Under keep_answer the re-ask's rejected text is kept; otherwise the OCR, as before."""
    keys = list(TEXTS)
    preds = {e: dict(TEXTS) for e in ENGINES}
    page = {"k1": TEXTS["k1"], "k2": "page's answer", "k3": TEXTS["k3"]}

    def ask(window):
        return "\n".join(f"{n}\t{TEXTS['k1'] if k == 'k2' else TEXTS[k]}"
                          for n, k in enumerate(window, 1)), {"in": 1, "out": 1}

    got, still, _ = correct.reask(ask, keys, preds, page, ["k2"], context=0, keep_answer=True)
    assert still == {"k2": "too_far"} and got["k2"] == TEXTS["k1"]
    got, still, _ = correct.reask(ask, keys, preds, page, ["k2"], context=0)
    assert still == {"k2": "too_far"} and got["k2"] == TEXTS["k2"]  # Paddle's reading


def test_a_line_with_no_reading_is_not_asked_again():
    out = {"k1": "x"}
    assert correct.missing_lines(["k1", "k2", "k3"], out) == ["k2", "k3"]
    assert correct.missing_lines(["k1", "k2", "k3"], out,
                                 {"k2": {"reason": "too_far", "text": "y"}}) == ["k3"]


def test_a_line_is_in_lines_or_no_reading_never_both():
    """A page sent again for its other lines doesn't add a reading over a no reading, nor
    replace an existing no reading."""
    out, no_reading = {"k1": "x"}, {"k2": {"reason": "too_far", "text": "y"}}
    assert correct.new_lines({"k1": "a", "k2": "b", "k3": "c"}, out, no_reading) == {"k3": "c"}
    page = {"k1": {"reason": "missing", "text": ""}, "k2": {"reason": "shifted", "text": "z"},
            "k4": {"reason": "missing", "text": ""}}
    assert correct.new_no_reading(page, no_reading, out) == {"k4": {"reason": "missing", "text": ""}}


def test_no_reading_is_saved_beside_the_lines(tmp_path, monkeypatch, test_layout):
    R = test_layout("p520.001", "p520.002", "p520.003")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    k2, k3 = {"reason": "shifted", "text": "Բ"}, {"reason": "too_far", "text": "Գ"}
    common._write("corr-x", {}, {"p520.001": "Ա"}, no_reading={"p520.003": k3, "p520.002": k2})
    rec = json.loads((tmp_path / "corr-x.json").read_text())
    assert rec["lines"] == {R["p520.001"]: "Ա"}
    assert rec["no_reading"] == {R["p520.002"]: k2, R["p520.003"]: k3}
    assert list(rec["no_reading"]) == sorted(rec["no_reading"])
    common._write("corr-y", {}, {"p520.001": "Ա"})
    assert "no_reading" not in json.loads((tmp_path / "corr-y.json").read_text())


class _Msg:
    def __init__(self, model: str, stop_reason: str = "end_turn"):
        from types import SimpleNamespace as NS
        self.model, self.stop_reason, self.stop_details = model, stop_reason, None
        self.content = [NS(type="text", text="1\tԱ")]
        self.usage = NS(input_tokens=1, output_tokens=1)


def _fake_anthropic(monkeypatch, msg: _Msg) -> list:
    import anthropic

    calls = []

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return msg

    class Client:
        def __init__(self, **kw):
            self.beta = type("B", (), {"messages": type("M", (), {
                "stream": staticmethod(lambda **kw: calls.append(kw) or Stream())})()})()

    monkeypatch.setattr(anthropic, "Anthropic", Client)
    return calls


def test_the_call_reads_its_settings_from_call_settings(monkeypatch):
    calls = _fake_anthropic(monkeypatch, _Msg("claude-opus-5-5"))
    assert correct.call_anthropic("claude-opus-5-5", "x")[0] == "1\tԱ"
    cfg = correct.CALL_SETTINGS["anthropic"]
    assert calls[0]["max_tokens"] == cfg["max_tokens"]
    assert calls[0]["output_config"] == {"effort": cfg["effort"]}
    assert calls[0]["extra_body"] == {"fallbacks": cfg["fallbacks"]}


def test_an_answer_from_a_fallback_model_is_declined_and_not_retried(monkeypatch):
    calls = _fake_anthropic(monkeypatch, _Msg("claude-opus-5"))
    monkeypatch.setattr(correct.time, "sleep", lambda s: None)
    try:
        correct.with_retries(lambda: correct.call_anthropic("claude-opus-5-5", "x"))
        raise AssertionError("not declined")
    except correct.Declined as e:
        assert "claude-opus-5" in str(e)
    assert len(calls) == 1  # asked once: another try would be declined (and billed) again


def test_a_raw_answer_is_saved_per_request(tmp_path):
    import itertools

    seq = itertools.count(1)
    correct.save_reply(tmp_path / "run", seq, 520, ["k1", "k2"], "1\tԱ\n2\tԲ", {"in": 3, "out": 2})
    correct.save_reply(tmp_path / "run", seq, 520, ["k2"], "1\tԲ", {"in": 1, "out": 1})
    files = sorted((tmp_path / "run").iterdir())
    assert [f.name for f in files] == ["p520-00001.json", "p520-00002.json"]
    rec = json.loads(files[0].read_text())
    assert rec["keys"] == ["k1", "k2"] and rec["text"] == "1\tԱ\n2\tԲ" and rec["usage"]["in"] == 3


def test_usage_log_entries_append(tmp_path, monkeypatch):
    (tmp_path / "reports").mkdir()
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    per_page = {520: {"before": {}, "after": {}}}
    meter = correct.Meter()
    meter.add({"in": 1, "out": 2, "served_by": "m"})
    correct._log_usage("corr-a", per_page, False, meter)
    correct._log_usage("corr-b", per_page, False, meter)
    runs = json.loads((tmp_path / "reports" / "phase11_correction_usage.json").read_text())
    assert [r["engine"] for r in runs] == ["corr-a", "corr-b"]


def PRED(root):
    return root / "data" / "ocr_predictions" / "ceiling"


PAGE_520 = dict(zip(("p520.001", "p520.002", "p520.003"), TEXTS.values()))


def _isolate(tmp_path, monkeypatch) -> None:
    """runs/, reports/ and the ceiling set under ``tmp_path``; the module globals that
    ``common.use_set`` rewrites are restored after the test."""
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(common, "CROPS_DIR", tmp_path / "runs" / "ocr_eval" / "ceiling_crops")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", PRED(tmp_path))  # where use_set("ceiling") points


def _fake_run(tmp_path, monkeypatch, test_layout, answer, argv=("--model", "opus-5.5"),
              texts=PAGE_520):
    """Run ``correct.main`` on a temp layout of ``texts``'s lines (both engines reading
    them so, every line picked and typed), with ``answer(prompt, images) -> text`` standing
    in for the provider. Returns ``(regions, calls)``."""
    import sys

    R = test_layout(*texts)
    _isolate(tmp_path, monkeypatch)
    (tmp_path / "reports").mkdir(exist_ok=True)
    for e in ENGINES:
        common._write(e, {}, texts)
    monkeypatch.setattr(correct.tr, "load_sample",
                        lambda task: {"picks": [{"id": i, "page": int(i[1:4])} for i in texts]})
    monkeypatch.setattr(correct, "reference", lambda key: "typed")
    calls = []

    def call(model, prompt, system, images):
        calls.append(prompt)
        return answer(prompt, images), {"in": 10, "out": 5, "served_by": model}

    monkeypatch.setitem(correct.CALL, "anthropic", call)
    monkeypatch.setattr(sys, "argv", ["correct", *argv])
    correct.main()
    return R, calls


def test_a_run_writes_corrections_by_region_and_saves_the_raw_answer(tmp_path, monkeypatch,
                                                                     test_layout):
    answer = "1\tԲշ. Ճաշու սաղ.\n2\tԵւ առաւօտու օրհնութիւն\n3\tՏէր թագաւորեաց"
    R, calls = _fake_run(tmp_path, monkeypatch, test_layout, lambda p, i: answer)
    rec = json.loads((PRED(tmp_path) / "corr-opus-5.5.json").read_text())
    assert rec["lines"] == {R[i]: t for i, t in zip(R, TEXTS.values())}
    (raw,) = (tmp_path / "runs" / "correct" / "corr-opus-5.5").glob("*/p520-*.json")
    raw = json.loads(raw.read_text())
    assert raw["keys"] == list(R.values()) and raw["ids"] == list(R) and raw["text"] == answer
    # done: a second run sends nothing
    R, calls = _fake_run(tmp_path, monkeypatch, test_layout, lambda p, i: answer)
    assert calls == []


# --- the drift guard: patterns of look-alike rows ------------------------------------------

CODES = {"k1": "ԱՁ. Տէր ողորմեա", "k2": "ԲՁ. Տէր ողորմեա", "k3": "ԳՁ. Տէր ողորմեա",
         "k4": "ԴՁ. Տէր ողորմեա", "k5": "Փառք Հօր"}


def _codes(**rows):
    preds = {e: dict(CODES) for e in ENGINES}
    order = [rows.get(k, CODES[k]) for k in CODES]
    return "\n".join(f"{n}\t{t}" for n, t in enumerate(order, 1)), list(CODES), preds


def test_two_look_alike_rows_swapped_fall_back():
    answer, keys, preds = _codes(k2=CODES["k3"], k3=CODES["k2"])
    out, reasons = correct.parse_reasons(answer, keys, preds)
    assert reasons == {"k2": "swapped", "k3": "swapped"}
    assert out["k2"] == CODES["k2"]  # the OCR, not the other line's text


def test_a_run_of_look_alike_rows_shifted_by_one_falls_back():
    # rows 1-3 each hold the next line's text: a row dropped, the rest renumbered, and the
    # last code line repeated so the count still matches
    answer, keys, preds = _codes(k1=CODES["k2"], k2=CODES["k3"], k3=CODES["k4"])
    _, reasons = correct.parse_reasons(answer, keys, preds)
    assert reasons == {"k1": "shifted", "k2": "shifted", "k3": "shifted"}


def test_one_row_like_its_neighbour_is_a_correction_and_passes():
    answer, keys, preds = _codes(k2=CODES["k3"])  # ԲՁ. read as ԳՁ.: a fix, or a slip, not a pattern
    out, reasons = correct.parse_reasons(answer, keys, preds)
    assert reasons == {} and out["k2"] == CODES["k3"]


def test_identical_refrains_are_not_a_pattern():
    preds = {e: {"k1": "Տէր ողորմեա", "k2": "Տէր ողորմեա", "k3": "Տէր ողորմեա"} for e in ENGINES}
    answer = "1\tՏէր ողորմեա\n2\tՏէր ողորմեա\n3\tՏէր ողորմեա"
    assert correct.parse_reasons(answer, ["k1", "k2", "k3"], preds)[1] == {}


def test_misnumbered_rows_are_aligned_by_edit_distance():
    preds = {e: dict(CODES) for e in ENGINES}
    keys = list(CODES)
    # k3's row dropped and the rest renumbered 1..4; a stray number repeated
    answer = "\n".join(f"{n}\t{CODES[k]}" for n, k in enumerate(["k1", "k2", "k4", "k5"], 1))
    out, reasons = correct.parse_reasons(answer, keys, preds)
    assert reasons == {"k3": "missing"} and out["k4"] == CODES["k4"] and out["k5"] == CODES["k5"]
    answer = "1\tԱՁ. Տէր ողորմեա\n2\tԲՁ. Տէր ողորմեա\n2\tԳՁ. Տէր ողորմեա\n4\tԴՁ. Տէր ողորմեա\n5\tՓառք Հօր"
    assert correct.parse_reasons(answer, keys, preds)[1] == {}


# --- the usage log: every billed call counts ----------------------------------------------


class APITimeoutError(Exception):
    """Named like the providers' timeout errors."""


def test_a_failed_page_still_counts_its_billed_calls(tmp_path, monkeypatch, test_layout):
    """A refusal bills, then raises: its page fails, but its tokens are logged; a timed-out
    call is counted as unmetered; both pages are retried next run."""
    monkeypatch.setattr(correct.time, "sleep", lambda s: None)
    answer = "1\tԲշ. Ճաշու սաղ.\n2\tԵւ առաւօտու օրհնութիւն\n3\tՏէր թագաւորեաց"
    tries = iter([correct.Declined("refused", {"in": 7, "out": 3, "served_by": "m"})])

    def answer_or_raise(prompt, images):
        if prompt == "1\tՓառք Հօր":  # page 521: refused (billed), then timed out
            raise next(tries, None) or APITimeoutError("read timed out")
        return answer

    _fake_run(tmp_path, monkeypatch, test_layout, answer_or_raise,
              texts={**PAGE_520, "p521.001": "Փառք Հօր"})
    (run,) = json.loads((tmp_path / "reports" / "phase11_correction_usage.json").read_text())
    assert (run["in"], run["out"], run["calls"]) == (17, 8, 2)  # page 520's call + the refusal
    assert run["pages"] == 1 and run["pages_failed"] == 1 and run["unmetered_calls"] == 0
    # next run: page 521 is asked again, and its timed-out tries are counted unmetered
    _fake_run(tmp_path, monkeypatch, test_layout, answer_or_raise,
              texts={**PAGE_520, "p521.001": "Փառք Հօր"})
    run = json.loads((tmp_path / "reports" / "phase11_correction_usage.json").read_text())[-1]
    assert (run["calls"], run["unmetered_calls"], run["pages_failed"]) == (0, 3, 1)


# --- fallback lines: recorded, and asked again when misaligned ----------------------------


def test_a_fallback_is_recorded_and_a_misaligned_one_asked_again():
    out, nr, fb = {"k1": "old"}, {}, {}
    # page 1: k2 misaligned, k3 too far; both hold the OCR
    correct.merge_page({"k1": "new", "k2": "ocr2", "k3": "ocr3"}, {},
                       {"k2": "shifted", "k3": "too_far"}, out, nr, fb, keep_answer=False)
    assert out == {"k1": "old", "k2": "ocr2", "k3": "ocr3"}  # an existing correction stays
    assert fb == {"k2": {"reason": "shifted", "asked": 1}, "k3": {"reason": "too_far", "asked": 1}}
    assert correct.missing_lines(["k1", "k2", "k3"], out, nr, fb) == ["k2"]
    # asked again and answered: the answer replaces the OCR
    correct.merge_page({"k2": "fixed", "k3": "other"}, {}, {}, out, nr, fb, keep_answer=False)
    assert out["k2"] == "fixed" and list(fb) == ["k3"] and out["k3"] == "ocr3"


def test_a_line_misaligned_every_time_is_asked_max_asked_times_then_reviewed():
    out, nr, fb = {}, {}, {}
    correct.merge_page({"k1": "ocr"}, {}, {"k1": "shifted"}, out, nr, fb, keep_answer=False)
    for asked in range(2, correct.MAX_ASKED + 1):
        assert correct.missing_lines(["k1"], out, nr, fb) == ["k1"]
        correct.merge_page({"k1": "ocr"}, {}, {"k1": "missing"}, out, nr, fb, keep_answer=False)
        assert fb["k1"] == {"reason": "missing", "asked": asked} and out["k1"] == "ocr"
    assert correct.missing_lines(["k1"], out, nr, fb) == []
    assert correct.needs_review(fb["k1"])


def test_an_image_only_misaligned_no_reading_is_asked_again():
    out, fb = {}, {}
    nr = {"k1": {"reason": "shifted", "text": "x"}, "k2": {"reason": "too_far", "text": "y"},
          "k3": {"reason": "shifted", "text": "w"}}
    assert correct.missing_lines(["k1", "k2", "k3"], out, nr, fb) == ["k1", "k3"]
    correct.merge_page({"k1": "read"}, {"k2": {"reason": "too_far", "text": "z"},
                                        "k3": {"reason": "missing", "text": ""}},
                       {"k2": "too_far", "k3": "missing"}, out, nr, fb, keep_answer=True)
    assert out == {"k1": "read"} and fb == {}
    assert nr == {"k2": {"reason": "too_far", "text": "y"},
                  "k3": {"reason": "missing", "text": "", "asked": 2}}


def test_a_run_records_fallbacks_and_the_next_retries_them(tmp_path, monkeypatch, test_layout):
    t = list(PAGE_520.values())
    # every request drops row 2 (renumbered): line 2 falls back misaligned, every time
    dropped = f"1\t{t[0]}\n2\t{t[2]}"
    R, calls = _fake_run(tmp_path, monkeypatch, test_layout, lambda p, i: dropped)
    rec = json.loads((PRED(tmp_path) / "corr-opus-5.5.json").read_text())
    r2 = R["p520.002"]
    assert rec["fallback"] == {r2: {"reason": "missing", "asked": 1}} and rec["lines"][r2] == t[1]
    good = "\n".join(f"{n}\t{x}" for n, x in enumerate(t, 1))
    R, calls = _fake_run(tmp_path, monkeypatch, test_layout, lambda p, i: good)
    rec = json.loads((PRED(tmp_path) / "corr-opus-5.5.json").read_text())
    assert len(calls) == 1 and "fallback" not in rec


def test_a_rewritten_heading_in_a_misnumbered_answer_is_too_far_not_missing():
    """Rows numbered from 0 go through ``align_rows``; the heading both engines garbled
    (``Ձ``) and the model rewrote stays on its line, as when numbered 1..N."""
    preds = {e: {"k0": "Ձ", "k1": CODES["k1"], "k2": CODES["k2"]} for e in ENGINES}
    keys = ["k0", "k1", "k2"]
    heading = "Շաբաթ, տօն է սրբոյն Գրիգորի Լուսաւորչին"
    for first in (0, 1):
        answer = "\n".join(f"{first + n}\t{t}" for n, t in enumerate([heading, CODES["k1"], CODES["k2"]]))
        assert correct.parse_reasons(answer, keys, preds)[1] == {"k0": "too_far"}, first


def test_the_log_counts_only_fallbacks_of_lines_the_run_asked_for(tmp_path, monkeypatch, test_layout):
    t = list(PAGE_520.values())
    log = tmp_path / "reports" / "phase11_correction_usage.json"
    R, _ = _fake_run(tmp_path, monkeypatch, test_layout, lambda p, i: f"1\t{t[0]}\n2\t{t[2]}")
    first = json.loads(log.read_text())[-1]
    assert first["fallback_keys"] == {R["p520.002"]: "missing"} and first["needs_review"] == []
    # resent for line 2 only: line 1, settled, now comes back rewritten too far: not logged
    heading = "Շաբաթ, տօն է սրբոյն Գրիգորի Լուսաւորչին մեծի"
    _fake_run(tmp_path, monkeypatch, test_layout, lambda p, i: f"1\t{heading}\n2\t{t[1]}\n3\t{t[2]}")
    second = json.loads(log.read_text())[-1]
    assert second["fallback_lines"] == 0 and second["fallback_keys"] == {} and second["needs_review"] == []
    rec = json.loads((PRED(tmp_path) / "corr-opus-5.5.json").read_text())
    assert rec["lines"][R["p520.001"]] == t[0] and "fallback" not in rec


# --- replaying the guard over saved answers -------------------------------------------------


def test_replay_lists_accepted_lines_the_guard_now_rejects(tmp_path, monkeypatch, test_layout):
    ids = [f"p520.00{n}" for n in range(1, 6)]
    R = test_layout(*ids)
    _isolate(tmp_path, monkeypatch)
    for e in ENGINES:
        common._write(e, {}, dict(zip(ids, CODES.values())))
    swapped = [CODES["k1"], CODES["k3"], CODES["k2"], CODES["k4"], CODES["k5"]]
    answer = "\n".join(f"{n}\t{x}" for n, x in enumerate(swapped, 1))
    # the file kept the swapped rows (the old guard accepted them), except line 4's
    lines = dict(zip(ids, swapped))
    lines[ids[3]] = "ԴՁ. other"
    common._write("corr-x", {}, lines)
    runs = tmp_path / "runs"
    (runs / "corr-x" / "r1").mkdir(parents=True)
    (runs / "corr-x" / "r1" / "p520-00001.json").write_text(json.dumps(
        {"page": 520, "keys": ids, "text": answer}))                      # saved before: line ids
    (runs / "corr-x" / "r1" / "p520-00002.json").write_text(json.dumps(
        {"page": 520, "keys": list(R.values()), "ids": ids, "text": answer}))  # regions
    (runs / "corr-x" / "r1" / "p520-00003.json").write_text(json.dumps(
        {"page": 520, "keys": ["p520.009"], "text": "1\tx"}))           # a line since retired
    (runs / "corr-none" / "r1").mkdir(parents=True)                      # no predictions file

    rejected, counts = correct.replay(runs)
    assert sorted((x["id"], x["reason"]) for x in rejected) == [(ids[1], "swapped"), (ids[2], "swapped")]
    assert {x["reply"] for x in rejected} == {"corr-x/r1/p520-00001.json"}  # once per line
    assert counts["answers"] == 2 and counts["answers naming a line no longer in the layout"] == 1
    assert counts["engines without a predictions file"] == 1
    assert counts["old guard rejects"] == 0 and counts["new guard rejects"] == 4
    assert counts["rejected by the old guard only"] == 0
    assert counts["accepted lines replayed"] == 8  # 4 kept lines x 2 answers; line 4 not kept


def test_accepted_before_is_the_numbered_guard():
    preds = {e: dict(CODES) for e in ENGINES}
    keys = list(CODES)
    answer = "1\tԱՁ. Տէր ողորմեա\n2\tA: x ‖ B: y\n4\tՓառք Հօր\n5\tՓառք Հօր"
    # row 3 missing, row 2 echoed, row 4 holds line 5's text (drifted): only 1 and 5 pass
    assert correct._accepted_before(answer, keys, preds) == {"k1": CODES["k1"], "k5": CODES["k5"]}


# --- Gemini: image resolution, the served model, batch jobs --------------------------------


class _Usage:
    prompt_token_count, candidates_token_count, thoughts_token_count = 100, 20, 5


class _Resp:
    def __init__(self, model_version: str, text: str = "1\tա") -> None:
        self.usage_metadata, self.model_version, self.text = _Usage(), model_version, text


def test_image_res_sets_each_line_images_resolution_only_when_asked():
    contents, config = correct.gemini_request("rows", "sys", [(1, b"png1"), (3, b"png3")], "low")
    assert contents[0] == "rows" and contents[1] == "Line 1" and contents[3] == "Line 3"
    assert {p.media_resolution.level.value for p in (contents[2], contents[4])} == {"MEDIA_RESOLUTION_LOW"}
    assert config.system_instruction == "sys"
    plain, _ = correct.gemini_request("rows", "sys", [(1, b"png1")])
    assert plain[2].media_resolution is None  # unset: the model's default


def test_a_gemini_answer_from_another_model_is_declined_but_billed():
    text, usage = correct.gemini_answer(_Resp("gemini-4-carbon"), "gemini-4-carbon")
    assert text == "1\tա" and usage == {"in": 100, "out": 25, "thoughts": 5,
                                         "served_by": "gemini-4-carbon"}
    try:
        correct.gemini_answer(_Resp("gemini-4-carbon"), "gemini-4-argon")
        raise AssertionError("not declined")
    except correct.Declined as e:
        assert e.usage["in"] == 100 and "gemini-4-carbon" in str(e)


def test_batch_jobs_are_cut_by_image_bytes_in_order():
    from dev.ocr_eval import gemini_batch

    reqs = [(p, [], None) for p in range(1, 6)]
    size = {1: 6, 2: 4, 3: 25, 4: 5, 5: 5}
    jobs = gemini_batch.chunks(reqs, lambda r: size[r[0]], limit=10)
    assert [[p for p, *_ in j] for j in jobs] == [[1, 2], [3], [4, 5]]  # 3 alone: over the limit


def test_batch_answers_keep_order_and_say_why_a_page_has_none():
    from types import SimpleNamespace as NS

    from dev.ocr_eval import gemini_batch

    ok, other = _Resp("gemini-4-carbon", "1\tok"), _Resp("gemini-4-argon-x")
    job = NS(state=NS(name="JOB_STATE_SUCCEEDED"), dest=NS(inlined_responses=[
        NS(response=ok, error=None), NS(response=None, error="quota"), NS(response=other, error=None)]))
    jobs = [{"name": "j1", "pages": [10, 11, 12, 13]}]  # 13: no response at all
    got, missing, billed = gemini_batch.answers(
        jobs, {"j1": job}, lambda r: correct.gemini_answer(r, "gemini-4-carbon"))
    assert got[10][0] == "1\tok" and got[10][1]["batch"] is True
    assert set(missing) == {11, 12, 13} and "quota" in missing[11] and "Declined" in missing[12]
    assert billed == [{"in": 100, "out": 25, "thoughts": 5, "served_by": "gemini-4-argon-x",
                       "batch": True}]


def _gemini_run(tmp_path, monkeypatch, test_layout, batch_answer, answer):
    """``_fake_run`` on a Gemini model with ``--batch``: ``batch_answer`` is p.520's first
    ask's answer (from its batch job), ``answer`` every standard call's."""
    calls = []

    def fake_batch(model, pages, build, system, image_res, run_dir, resume, label, meter):
        u = {"in": 10, "out": 5, "served_by": model, "batch": True}
        meter.add(u)
        return {p: (batch_answer, u) for p in pages}

    def call(model, prompt, system, images, image_res=None):
        calls.append(image_res)
        return answer, {"in": 10, "out": 5, "served_by": model}

    monkeypatch.setattr(correct, "batch_first_asks", fake_batch)
    monkeypatch.setattr(correct, "call_gemini", call)
    R, _ = _fake_run(tmp_path, monkeypatch, test_layout, lambda p, i: "",
                     argv=("--model", "gemini-4-carbon", "--batch", "--image-res", "low"))
    return R, calls


def test_a_batch_answer_is_the_pages_first_ask(tmp_path, monkeypatch, test_layout):
    answer = "1\tԲշ. Ճաշու սաղ.\n2\tԵւ առաւօտու օրհնութիւն\n3\tՏէր թագաւորեաց"
    R, calls = _gemini_run(tmp_path, monkeypatch, test_layout, answer, answer)
    assert calls == []  # nothing asked the standard way
    rec = json.loads((PRED(tmp_path) / "corr-gemini-4-carbon-lowres.json").read_text())
    assert rec["lines"] == {R[i]: t for i, t in zip(R, TEXTS.values())}
    assert rec["settings"]["image_res"] == "low"
    (log,) = json.loads((tmp_path / "reports" / "phase11_correction_usage.json").read_text())
    assert log["batch_in"] == 10 and log["in"] == 10


def test_a_misaligned_batch_answer_is_retried_the_standard_way(tmp_path, monkeypatch, test_layout):
    good = "1\tԲշ. Ճաշու սաղ.\n2\tԵւ առաւօտու օրհնութիւն\n3\tՏէր թագաւորեաց"
    R, calls = _gemini_run(tmp_path, monkeypatch, test_layout, "1\tԲշ. Ճաշու սաղ.", good)
    assert calls == ["low"]  # one retry, at the run's image resolution
    rec = json.loads((PRED(tmp_path) / "corr-gemini-4-carbon-lowres.json").read_text())
    assert rec["lines"] == {R[i]: t for i, t in zip(R, TEXTS.values())}
