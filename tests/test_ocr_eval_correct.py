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
    """A shifted answer falls back; under image-only that line gets no reading."""
    keys = list(TEXTS)
    preds = {e: dict(TEXTS) for e in ENGINES}
    answer = f"1\t{TEXTS['k1']}\n2\t{TEXTS['k3']}\n3\t{TEXTS['k3']}"  # line 2 holds line 3's text
    corrected, reasons, _ = correct.correct_page(
        lambda: (answer, {"in": 1, "out": 1, "served_by": "m"}), keys, preds, tries=1)
    assert reasons == {"k2": "shifted"} and corrected["k2"] == TEXTS["k2"]  # the OCR fallback
    assert correct.without_fallbacks(corrected, reasons) == {"k1": TEXTS["k1"], "k3": TEXTS["k3"]}


def test_a_line_with_no_reading_is_not_asked_again():
    out = {"k1": "x"}
    assert correct.missing_lines(["k1", "k2", "k3"], out) == ["k2", "k3"]
    assert correct.missing_lines(["k1", "k2", "k3"], out, {"k2": "too_far"}) == ["k3"]


def test_no_reading_is_saved_beside_the_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    common._write("corr-x", {}, {"k1": "Ա"}, no_reading={"k3": "too_far", "k2": "shifted"})
    rec = json.loads((tmp_path / "corr-x.json").read_text())
    assert rec["lines"] == {"k1": "Ա"}
    assert list(rec["no_reading"].items()) == [("k2", "shifted"), ("k3", "too_far")]
    common._write("corr-y", {}, {"k1": "Ա"})
    assert "no_reading" not in json.loads((tmp_path / "corr-y.json").read_text())
